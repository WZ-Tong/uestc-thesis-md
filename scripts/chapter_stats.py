"""逐节统计分章 Markdown 中普通段落的汉字和段数。默认只输出 JSON。"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from assemble_md import split_source_notes
from body_stats import HAN, LATIN
from build_word import INLINE
from editions import project
from overview import parse_overview
from private_export import Refusal, decode, explicit, ordinary, read, relative


METRICS = ("prose_han", "paragraphs", "mixed_units")
GROUPS = ("chapter", "appendix")
TEMPLATE = Path(__file__).resolve().parents[1] / "assets/chapter-stats.html"


def combine(values):
    counts = dict.fromkeys(METRICS, 0)
    for item in values:
        for key in METRICS:
            counts[key] += item[key]
    return counts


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


def count_prose(lines, table_note="注："):
    """Count only paragraphs that map to Normal (AppendixBody is tallied separately)."""
    counts = combine([])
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
        if (not line or line.startswith(("#", "|", ">", "![", "**图", "**表", "$$", "- ", table_note))
                or re.match(r"^\[\^(?:ref-)?\d+\]:", line)):
            continue
        prose = INLINE.sub(_inline, line)
        n = len(HAN.findall(prose))
        counts["prose_han"] += n
        counts["mixed_units"] += n + len(LATIN.findall(prose))
        counts["paragraphs"] += 1
    if code or comment:
        raise ValueError("存在未闭合的代码块或注释")
    return counts


def _edition_rows(clean, headings, include, table_note):
    projected = project(clean, include, "分章")
    _, visible = parse_overview(projected)
    if [(r["level"], r["title"]) for r in visible] != [(r["level"], r["title"]) for r in headings]:
        raise ValueError("版本条件改变了标题结构")
    lines = projected.splitlines()
    starts = [r["start"] - 1 for r in visible] + [len(lines)]
    return [count_prose(lines[start + 1:stop], table_note)
            for start, stop in zip(starts, starts[1:])]


def _editions(data, requested):
    config = data.get("editions", {"full": {"include_appendices": True}})
    names = requested or list(config)
    if not names or len(names) != len(set(names)):
        raise ValueError("请指定不重复的版本")
    result = {}
    for name in names:
        if name not in config or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,48}", name):
            raise ValueError("未知版本或版本名有误")
        flag = config[name]["include_appendices"]
        if type(flag) is not bool:
            raise ValueError("include_appendices 需要布尔值")
        result[name] = flag
    return result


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


def _chapter(root, kind, path, ordinal, editions, table_note):
    name = path.as_posix()
    payload = read(root / path, private=True)
    raw = split_source_notes(payload.decode("utf-8-sig"))[0]
    clean, heads = parse_overview(raw, name)
    if (not heads or heads[0]["level"] != 1 or not clean.lstrip().startswith("# ")
            or any(h["level"] == 1 for h in heads[1:])):
        raise ValueError(f"{name} 需要一个一级标题")
    active = {k: v for k, v in editions.items() if kind == "chapter" or v}
    # The full and shortened texts are projections of the same source positions.
    try:
        variants = {flag: _edition_rows(clean, heads, flag, table_note)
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


def report(manifest, editions=None, section=None, table_note="注："):
    manifest = explicit(str(manifest))
    if manifest.suffix.lower() != ".json" or not table_note:
        raise ValueError("请指定清单 JSON 和有效的表注前缀")
    data = decode(read(manifest, private=True))
    versions = _editions(data, editions)
    counts, nodes, hashes = Counter(), [], {}
    for kind, path in _inputs(data, any(versions.values())):
        counts[kind] += 1
        items, digest = _chapter(manifest.parent, kind, path, counts[kind], versions, table_note)
        nodes.extend(items)
        hashes[path.as_posix()] = digest
    nodes = _select(nodes, section)
    if not nodes:
        raise ValueError("未找到可统计的正文或附录")
    summary = {}
    for key, flag in versions.items():
        summary[key] = {kind: combine(n["editions"][key]["direct"] for n in nodes if n["kind"] == kind)
                        for kind in GROUPS if kind == "chapter" or flag}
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


def html_report(data):
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    return TEMPLATE.read_text(encoding="utf8").replace("%%CHAPTERS%%", payload)


def publish(root, directory, data):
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
    if dest.exists() or dest.is_symlink():
        raise ValueError("报告目录已存在，请使用新的目录")
    markup = html_report(data)
    dest.mkdir(parents=True, exist_ok=False)
    for filename, text in (("chapters.json", json.dumps(data, ensure_ascii=False, indent=2) + "\n"),
                           ("index.html", markup)):
        with (dest / filename).open("x", encoding="utf8", newline="\n") as stream:
            stream.write(text)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--manifest", required=True, help="显式指定清单路径")
    cli.add_argument("--edition", action="append", help="按清单的版本名选择，可重复")
    cli.add_argument("--section", help="仅统计指定编号、完整标题或节点 id 及其子树")
    cli.add_argument("--table-note", default="注：", help="表注前缀，默认使用起步配置")
    cli.add_argument("--out-dir", help="清单目录内尚不存在的报告目录")
    args = cli.parse_args(argv)
    try:
        manifest = explicit(args.manifest)
        data = report(manifest, args.edition, args.section, args.table_note)
        if args.out_dir:
            publish(manifest.parent, args.out_dir, data)
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))
    except (OSError, TypeError, KeyError, AttributeError, Refusal, UnicodeError, json.JSONDecodeError):
        cli.error("请检查清单、分章、编码及路径，不允许越界或链接")
    except ValueError as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
