"""逐节统计分章 Markdown 中普通段落的汉字和段数。默认只输出 JSON。"""
import argparse
from collections import Counter
import csv
from functools import lru_cache
from hashlib import sha256
import html
from io import StringIO
import json
import os
from pathlib import Path
import re
import sys
import unicodedata

import labels as refs
from assemble_md import split_source_notes
from body_stats import HAN, LATIN
from build_word import INLINE
from word_notes import KEY, LABEL
from markdown_paths import DESTINATION, PROTECTED
from editions import MARK, project, select_editions
from overview import overview_status, parse_overview
from private_export import Refusal, decode, explicit, ordinary, read, relative


PROSE = ("prose_han", "paragraphs", "mixed_units")
EXTRA = dict(figures="图", figures_pending="空图位", tables="表", equations="编号公式",
             citations="引文", unique_citations="去重文献", stubs="待补行")
METRICS = (*PROSE, *EXTRA)
HIDDEN = re.compile(PROTECTED + r"|^[ \t]*\[\^[^\]\n]+\]:[^\n]*$", re.M)
NON_CITATION = re.compile(r"\$\$[^\n]*?\$\$|\$(?:\\.|[^$\n])+\$|"
                          rf"\]\([ \t]*(?:{DESTINATION})\)")
CITE = re.compile(r"(?<!\\)" + KEY)
GROUPS = ("chapter", "appendix")
DEFAULTS = Path(__file__).resolve().parents[1] / "assets/chapter-stats.json"


def combine(values):
    counts = dict.fromkeys(METRICS, 0)
    keys = set()
    for item in values:
        keys.update(item["_keys"])
        for key in METRICS:
            if key != "unique_citations":
                counts[key] += item[key]
    return dict(counts, unique_citations=len(keys), _keys=keys)


def difference(left, right):
    return {key: left[key] - right[key] for key in METRICS}


def _inline(match):
    """Mirror Builder.inline for text runs, omitting citation and math objects."""
    token = match[0]
    if token.startswith(("$", "[^")):
        return ""
    if token.startswith("`"):
        return token[1:-1]
    if token.startswith("**"):
        return INLINE.sub(_inline, token[2:-2])
    return token


@lru_cache(maxsize=1)
def _defaults():
    return decode(DEFAULTS.read_bytes())


def count_prose(lines, table_note=None, captions=None):
    """Count only paragraphs that map to Normal (AppendixBody is tallied separately)."""
    labels = captions or {}
    table_note = table_note or labels.get("table_note") or _defaults()["table_note"]
    figure = labels.get("figure") or _defaults()["figure"]
    table = labels.get("table") or _defaults()["table"]
    skip = ("#", "|", ">", "![", "$$", "- ", table_note, "**" + figure, "**" + table)
    counts = dict.fromkeys(PROSE, 0)
    code = None
    comment = False
    for raw in lines:
        line = raw.strip()
        if code:
            if re.fullmatch(re.escape(code[0]) + "{" + str(len(code)) + ",}", line):
                code = None
            continue
        if comment:
            comment = "-->" not in line
            continue
        if fence := re.match(r"^(`{3,}|~{3,})", line):
            code = fence[1]
            continue
        if line.startswith("<!--"):
            comment = "-->" not in line
            continue
        if (not line or line.startswith(skip)
                or re.match(r"^\[\^(?:"+LABEL+r"|\d+)\]:", line)):
            continue
        prose = INLINE.sub(_inline, line)
        n = len(HAN.findall(prose))
        counts["prose_han"] += n
        counts["mixed_units"] += n + len(LATIN.findall(prose))
        counts["paragraphs"] += 1
    if code or comment:
        raise ValueError("存在未闭合的代码块或注释")
    return counts


def _measure(lines, table_note, captions):
    counts = count_prose(lines, table_note, captions)
    # Count parent captions after label resolution and edition selection. Code,
    # comment bodies, bibliography declarations and panel images are not figures.
    text = HIDDEN.sub(lambda m: " " + "\n"*m[0].count("\n"), "\n".join(lines))
    labels = captions or {}
    for kind, canonical in (("figure", "图"), ("table", "表")):
        name = labels.get(kind) or canonical
        if name != canonical:
            text = re.sub(r"^([ \t]*(?:!\[|\*\*))" + re.escape(name), r"\1"+canonical, text, flags=re.M)
    objects = Counter()
    rows = text.splitlines()
    pending = 0
    for number, kind, _, _, panels in refs.definitions(text):
        objects[kind] += 1
        if kind == "图":
            images = rows[number-1-panels:number-1] if panels else [rows[number-1]]
            pending += any(re.search(r"\]\(\s*\)$", image.strip()) is not None for image in images)
    stubs = sum(bool(re.match(r"^>\s*【待补】", row.strip())) for row in rows)
    cites = CITE.findall(NON_CITATION.sub(" ", text))
    keys = set(cites)
    return dict(counts, figures=objects["图"], figures_pending=pending, stubs=stubs,
                tables=objects["表"], equations=objects["式"],
                citations=len(cites), unique_citations=len(keys), _keys=keys)


def _edition_rows(clean, headings, include, table_note, captions):
    projected = project(clean, include, "分章")
    refs.require_resolved(projected, "分章")
    _, visible = parse_overview(projected)
    if [(r["level"], r["title"]) for r in visible] != [(r["level"], r["title"]) for r in headings]:
        raise ValueError("版本条件改变了标题结构")
    lines = projected.splitlines()
    starts = [r["start"] - 1 for r in visible] + [len(lines)]
    return [_measure(lines[start + 1:stop], table_note, captions)
            for start, stop in zip(starts, starts[1:])]


def _inputs(data, with_appendix):
    # Reserve all declared paths without opening the title, front or back matter.
    excluded = [data.get("title"), data.get("config")]
    excluded.extend(item.get("file") for item in data.get("front", {}).values())
    used = {relative(name) for name in excluded if name}
    selected = []
    for entry in data["body"]:
        path = relative(entry["file"])
        kind = entry["kind"]
        if path in used:
            raise ValueError("清单包含重复的文件路径")
        used.add(path)
        if kind == "chapter" or (kind == "appendix" and with_appendix):
            if path.suffix.lower() != ".md":
                raise ValueError("分章必须是 Markdown 文件")
            selected.append((kind, path))
    return selected


def _without_comments(match):
    # Ignore sample captions and references inside comments before indexing
    # objects. Keep code opaque and preserve edition directives until projection.
    text = match[0]
    from section_refs import ANCHOR
    if text.startswith("<!--") and not MARK.fullmatch(text) and not ANCHOR.fullmatch(text):
        return "\n"*text.count("\n")
    return text


def _chapter(payload, clean, heads, kind, path, ordinal, editions, table_note, captions):
    name = path.as_posix()
    if (not heads or heads[0]["level"] != 1 or not clean.lstrip().startswith("# ")
            or any(h["level"] == 1 for h in heads[1:])):
        raise ValueError(f"{name} 需要一个一级标题")
    active = {k: v for k, v in editions.items() if kind == "chapter" or v}
    # The full and shortened texts are projections of the same source positions.
    try:
        variants = {flag: _edition_rows(clean, heads, flag, table_note, captions)
                    for flag in set(active.values())}
    except ValueError:
        raise ValueError(f"{name} 请检查版本条件、标题或代码块，必要时先统计完整版") from None
    stack, nodes = [], []
    for i, head in enumerate(heads):
        while stack and stack[-1]["level"] >= head["level"]:
            stack.pop()
        parent = stack[-1] if stack else None
        ident = f"{kind}-{ordinal}-{i + 1}"
        node = {key: head[key] for key in ("source", "level", "number", "title", "start", "end")}
        node["overview_status"] = overview_status(head)
        node.update(id=ident, parent=parent["id"] if parent else None, kind=kind, editions={})
        for key, flag in active.items():
            direct = variants[flag][i]
            node["editions"][key] = dict(direct=direct, total=direct.copy())
        stack.append(node)
        nodes.append(node)
    index = {node["id"]: node for node in nodes}
    for node in reversed(nodes):
        if node["parent"]:
            for key, measures in node["editions"].items():
                parent = index[node["parent"]]["editions"][key]
                parent["total"] = combine([parent["total"], measures["total"]])
    return nodes, sha256(payload).hexdigest()


def _select(nodes, section):
    if not section:
        return nodes
    hits = [n for n in nodes if section in (n["id"], n["title"], n["number"])]
    if len(hits) != 1:
        raise ValueError("章节不存在或不唯一，可改用节点 id")
    head = hits[0]
    head["parent"] = None
    return [n for n in nodes if n["source"] == head["source"]
            and head["start"] <= n["start"] <= head["end"]]


def report(manifest, editions=None, section=None, table_note=None, all_editions=False):
    manifest = explicit(str(manifest))
    if manifest.suffix.lower() != ".json" or table_note == "":
        raise ValueError("请指定清单 JSON 和有效的表注前缀")
    data = decode(read(manifest, private=True))
    config = data.get("editions")
    selected = select_editions(config, editions, all_editions)
    versions = {key: config[key]["include_appendices"] for key in selected}
    captions = data.get("captions")
    counts, nodes, hashes = Counter(), [], {}
    include = any(versions.values())
    inputs = _inputs(data, include)
    files = {path: read(manifest.parent / path, private=True) for _, path in inputs}
    sources, headings = [], {}
    for kind, path in inputs:
        text, _ = split_source_notes(files[path].decode("utf-8-sig"))
        clean, headings[path] = parse_overview(text, path.as_posix())
        sources.append((kind, path, re.sub(PROTECTED, _without_comments, clean, flags=re.M)))
    index = refs.Index(refs.sections(sources))
    for kind, path, text in sources:
        raw = index.render(text, path, partial=not include)
        counts[kind] += 1
        heads = headings[path]
        for head in heads:
            head["title"] = index.render(head["title"], path, partial=not include)
        items, digest = _chapter(files[path], raw, heads, kind, path, counts[kind], versions, table_note, captions)
        nodes.extend(items)
        hashes[path.as_posix()] = digest
    nodes = _select(nodes, section)
    if not nodes:
        raise ValueError("未找到可统计的正文或附录")
    summary = {}
    for key, flag in versions.items():
        summary[key] = {kind: combine(n["editions"][key]["direct"] for n in nodes if n["kind"] == kind)
                        for kind in GROUPS if kind == "chapter" or flag}
        summary[key]["combined"] = combine(summary[key].values())
    # Keep citation identities private to aggregation. Equal editions can share
    # direct counts, so remove the temporary set only after all totals are ready.
    for groups in summary.values():
        for row in groups.values():
            row.pop("_keys")
    for node in nodes:
        for modes in node["editions"].values():
            for row in modes.values():
                row.pop("_keys", None)
    result = dict(schema="chapter-stats/1", editions=versions, summary=summary,
                  heading_counts={group: dict(sorted(Counter(n["level"] for n in nodes if n["kind"] == group).items()))
                                  for group in GROUPS},
                  section=nodes[0]["id"] if section else None,
                  source_sha256={n["source"]: hashes[n["source"]] for n in nodes}, nodes=nodes)
    if len(versions) == 2:
        a, b = versions
        result["comparison"] = dict(left=a, right=b, chapter=difference(
            summary[a]["chapter"], summary[b]["chapter"]))
        for n in nodes:
            if len(n["editions"]) == 2:
                n["delta"] = {mode: difference(n["editions"][a][mode], n["editions"][b][mode])
                              for mode in ("direct", "total")}
    return result


def _rows(data):
    for key, include in data["editions"].items():
        for n in data["nodes"]:
            if key not in n["editions"]:
                continue
            row = dict(edition=key, include_appendices=include)
            row.update((k, n[k]) for k in ("kind", "id", "parent", "level", "number", "title", "overview_status"))
            for mode in ("direct", "total"):
                row.update((mode + "_" + k, v) for k, v in n["editions"][key][mode].items())
            row.update((k, n[k]) for k in ("source", "start", "end"))
            yield row


def _csv_cell(value):
    if isinstance(value, str):
        normalized = unicodedata.normalize("NFKC", value)
        if re.match(r"[\s\ufeff\x00-\x1f]*[=+\-@]", normalized) or value.startswith(("\t", "\r", "\n")):
            return "'" + value
    return value


def _md_cell(value):
    text = " ".join(str(value if value is not None else "").splitlines())
    return re.sub(r"([\\`*_\[\]~|])", r"\\\1", html.escape(text, quote=False))


def _edition_labels(data):
    """Name by content, preserving the declared order when editions share a type."""
    versions = data["editions"]
    counts = Counter(versions.values())
    seen = Counter()
    labels = {}
    for key, flag in versions.items():
        name = "完整版" if flag else "无附录版"
        seen[flag] += 1
        labels[key] = f"{name} {seen[flag]}" if counts[flag] > 1 else name
    return labels


def _comparison_text(data, labels):
    if len(labels) != 2 or not any(n["kind"] == "chapter" for n in data["nodes"]):
        return ""
    a, b = labels
    diff = data["summary"][a]["chapter"]["prose_han"] - data["summary"][b]["chapter"]["prose_han"]
    if not diff:
        return "两版正文汉字数相同。"
    more, less = (a, b) if diff > 0 else (b, a)
    return f"{labels[more]}的正文比{labels[less]}多 {abs(diff):,} 个汉字。"


def serialize(data, format="json"):
    if format == "json":
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if format == "csv":
        output = StringIO()
        writer = csv.writer(output, lineterminator="\n")
        for i, row in enumerate(_rows(data)):
            if not i:
                writer.writerow(row)
            writer.writerow(map(_csv_cell, row.values()))
        return output.getvalue()
    if format == "md":
        lines = DEFAULTS.with_suffix(".md").read_text(encoding="utf8").splitlines()
        template = lines.pop()
        lines[-2] += " 概述状态 |" + "".join(f" {name} |" for name in EXTRA.values())
        lines[-1] += " --- |" + " ---: |"*len(EXTRA)
        template += " {overview_status} |" + "".join(
            " {direct_"+key+"} / {total_"+key+"} |" for key in EXTRA)
        lines[2:2] = ["新增统计均按「直属 / 累计」列出。"
                      "图位计入父图，任一分图地址为空时记一个空图位。去重文献数不能跨节相加。", ""]
        states = {"ok":"已写", "missing":"缺失", "placeholder":"占位", "repeated_title":"重复标题"}
        labels = _edition_labels(data)
        if comparison := _comparison_text(data, labels):
            lines[2:2] = [comparison, ""]
        for row in _rows(data):
            row["edition"] = labels[row["edition"]]
            row["overview_status"] = states[row["overview_status"]]
            row["kind"] = "正文" if row["kind"] == "chapter" else "附录"
            lines.append(template.format_map({k: _md_cell(v) for k, v in row.items()}))
        return "\n".join(lines) + "\n"
    raise ValueError("未知统计格式")


def check_outputs(root, dest, source, cfg):
    """Protect every edition's declared outputs, including unselected editions."""
    reserved = [source.get('config'), source.get('title'), *source.get('outputs', {}).values()]
    for item in (*source.get('front', {}).values(), *source.get('body', [])):
        reserved.append(item.get('file'))
    for spec in source['editions'].values():
        reserved.extend(spec.get(key) for key in ('draft', 'docx', 'audit_dir'))
        reserved.extend(spec.get('outputs', {}).values())
    if cfg is not None:
        from editions import profiles
        reserved.extend(spec['docx'] for spec in profiles(source, cfg, root=root).values())
        reserved.extend(path for key, path in cfg['paths'].items()
                        if key not in ('project_root', 'template_dir'))
    for value in reserved:
        if value is not None:
            path = root / relative(value)
            if dest.is_relative_to(path) or path.is_relative_to(dest):
                raise ValueError('统计目录与稿件或版本输出路径冲突')


def preflight(root, directory, source=None, cfg=None):
    """Resolve an unused report directory without creating files or folders."""
    root = Path(root).absolute()
    arg = Path(directory)
    if arg.is_absolute():
        if not arg.is_relative_to(root):
            raise ValueError("报告目录不得越过清单目录")
        arg = arg.relative_to(root)
    if not arg.parts:
        raise ValueError("请使用新的报告目录")
    dest = root / relative(arg.as_posix())
    # Validate every existing ancestor before creating even an intermediate folder.
    for parent in reversed(dest.parents):
        if parent == root or root in parent.parents:
            if ordinary(parent, missing=True) is None:
                break
            if not parent.is_dir():
                raise ValueError("报告目录的上级路径不是目录")
    if os.path.lexists(dest):
        raise ValueError("报告目录已存在，请使用新的目录")
    if source is not None:
        check_outputs(root, dest, source, cfg)
    return dest


def publish(root, directory, data, format=None):
    dest = preflight(root, directory)
    outputs = {"chapters.json": serialize(data)}
    extra = [format] if isinstance(format, str) else format or []
    for extension in dict.fromkeys(extra):
        if extension != "json":
            outputs["chapters." + extension] = serialize(data, extension)
    dest.mkdir(parents=True, exist_ok=False)
    for filename, text in outputs.items():
        encoding = "utf-8-sig" if filename.endswith(".csv") else "utf8"
        with (dest / filename).open("x", encoding=encoding, newline="\n") as stream:
            stream.write(text)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--manifest", required=True, help="显式指定清单路径")
    options = cli.add_mutually_exclusive_group()
    options.add_argument("--edition", action="append", help="按清单的版本名选择，可重复")
    options.add_argument("--all-editions", action="store_true", help="统计全部版本，默认只统计唯一含附录版")
    cli.add_argument("--format", choices=("json", "csv", "md"), action="append",
                     help="默认输出 JSON，写目录时可重复指定附加格式")
    cli.add_argument("--section", help="仅统计指定编号、完整标题或节点 id 及其子树")
    cli.add_argument("--table-note", help="覆盖清单中的表注前缀")
    cli.add_argument("--out-dir", help="清单目录内尚不存在的报告目录")
    args = cli.parse_args(argv)
    formats = args.format or ["json"]
    if not args.out_dir and len(formats) != 1:
        cli.error("多种格式需指定 --out-dir")
    try:
        manifest = explicit(args.manifest)
        data = report(manifest, args.edition, args.section, args.table_note, args.all_editions)
        if args.out_dir:
            dest = preflight(manifest.parent, args.out_dir, decode(read(manifest, private=True)))
            publish(manifest.parent, dest, data, formats)
        else:
            sys.stdout.write(serialize(data, formats[0]))
    except (OSError, TypeError, KeyError, AttributeError, Refusal, UnicodeError, json.JSONDecodeError):
        cli.error("请检查清单、分章、编码及路径，不允许越界或链接")
    except ValueError as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
