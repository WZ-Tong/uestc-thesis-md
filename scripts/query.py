"""Read the current public manuscript with the same scope and identifiers as the outline."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path
import posixpath
import re
import sys

import chapter_stats as stats
import figure_notes
import labels
import overview
from assemble_md import split_source_notes
from build_scope import HIDDEN
from panel_schema import PANEL
from private_export import Refusal, explicit
from section_notes import collect, public_sources
from word_media import image_path

KINDS = {"figures": "图", "tables": "表", "equations": "式"}
MODES = ("overview", "outline", "section", "stats", *KINDS, "citations", "pending")


def asset(root, source, addr, title):
    row = dict(title=title, address=addr)
    if not addr:
        return dict(row, status="pending")
    # Normalize lexically first. Never stat arbitrary files, URLs or paths outside figures/.
    path = posixpath.normpath(posixpath.join(posixpath.dirname(source), addr))
    if not path.startswith("figures/"):
        return dict(row, status="unchecked")
    try:
        found = image_path(root, path)
    except (ValueError, OSError):
        return dict(row, status="unchecked")
    return dict(row, path=path, status="present" if found else "missing")


def figure(root, row, lines, n, panels, notes):
    images = []
    for text in lines[n-1-panels:n-1] if panels else [lines[n-1]]:
        text = text.strip()
        if panels:
            sub = PANEL.fullmatch(text)
            title, addr = sub.groups()
        else:
            title, addr = row["title"], text.rsplit("](", 1)[1][:-1]
        images.append(asset(root, row["source"], addr.strip(), title))
    row.update(images=images, pending=any(x["status"] == "pending" for x in images))
    if n < len(lines) and (hint := figure_notes.HINT.fullmatch(lines[n].strip())):
        row["hint"] = hint[1]
    if row["number"] in notes:
        row["material"] = notes[row["number"]]


def mask(match):
    return re.sub(r"[^\n]", " ", match[0])


def resources(root, chapters, mode, selected, ident):
    # A section filter selects definitions, not the locations that may refer to them.
    objects, refs, items = {}, {}, []
    for source, raw, rendered, heads in chapters:
        starts = [h["start"] for h in heads]

        def location(n):
            return dict(source=source, line=n, section=heads[bisect_right(starts, n)-1]["number"])

        visible = stats.HIDDEN.sub(mask, raw)
        if mode == "citations":
            for n, line in enumerate(stats.NON_CITATION.sub(mask, visible).splitlines(), 1):
                for key in stats.CITE.findall(line):
                    items.append(dict(location(n), key=key))
            continue
        lines = rendered.splitlines()
        notes = figure_notes.scan(rendered)[2] if mode in ("figures", "pending") else {}
        if mode == "pending":
            for n, line in enumerate(visible.splitlines(), 1):
                if re.match(r"^>\s*【待补】", line.strip()):
                    items.append(dict(location(n), kind="待补", text=lines[n-1].strip()))
        defined = set()
        for n, kind, key, _, panels in labels.definitions(visible):
            if kind != KINDS.get(mode, "图"):
                continue
            label = kind + key
            number, title = caption(lines[n-1], kind)
            if label in objects:
                raise ValueError("重复编号 " + label)
            defined.add((n, label))
            row = dict(location(n), kind=kind, key=label, number=number, title=title.strip())
            if kind == "图":
                figure(root, row, lines, n, panels, notes)
            objects[label] = row
            if mode != "pending" or row["pending"] or any(i["status"] == "missing" for i in row["images"]):
                items.append(row)
        for n, line in enumerate(visible.splitlines(), 1):
            for token in labels.TOKEN.finditer(line):
                if token["num"]:
                    label = token["old"][0] + token["num"]
                elif token["kind"] or token["bare"]:
                    label = (token["kind"] or token["bare"]) + "{" + (token["key"] or token["short"]) + "}"
                else:
                    continue
                if (n, label) in defined:
                    defined.remove((n, label))
                    continue
                ref = location(n)
                if label.startswith("图") and (suffix := labels.SUFFIX.match(line, token.end())):
                    ref["panel"] = suffix[1]
                refs.setdefault(label, []).append(ref)
    for key, row in objects.items():
        row["references"] = refs.get(key, [])
        row["reference_count"] = len(row["references"])
    if mode == "pending":
        order = {chapter[0]: i for i, chapter in enumerate(chapters)}
        items.sort(key=lambda x: (order[x["source"]], x["line"]))
    if selected:
        head = selected[0]
        items = [x for x in items if x["source"] == head["source"] and head["start"] <= x["line"] <= head["end"]]
    if ident:
        items = [x for x in items if ident in (x["key"], x["number"], x["kind"] + x["number"])]
        if len(items) != 1:
            raise ValueError("指定范围内未找到唯一编号或稳定键 " + ident)
    return items


def caption(line, kind):
    match = (labels.TAG if kind == "式" else labels.CAP).fullmatch(line.strip())
    if not match:
        raise ValueError("无法定位题注或公式")
    return (match[2], match[1]) if kind == "式" else (match[1], match[2])


def query(root, mode, *, complete=False, section=None, depth=6, ident=None, brief=False):
    root = explicit(str(root))
    result = dict(ok=True, scope="complete" if complete else "daily", query=mode,
                  hidden_sections=[] if complete else list(HIDDEN))
    if mode in ("outline", "overview", "section"):
        model = collect(root, complete=complete)
        rows = model["sections"]
        if section:
            rows = overview.select_sections([dict(r, number=overview._number(r["title"])) for r in rows
                                             if r["kind"] in labels.KINDS], section)
        items = [dict(row) for row in rows if row["level"] <= depth]
        if mode == "outline":
            for row in items:
                row.pop("plan")
                row.pop("overview")
        return dict(result, change=model["change"], count=len(items), items=items)

    _, manifest, sources = public_sources(root, complete=complete)
    rows = [(kind, name, split_source_notes(text)[0]) for kind, name, text in sources]
    registry = labels.Index(labels.sections(rows))
    chapters, nodes = [], []
    for kind, name, raw in rows:
        rendered = registry.render(raw, name)
        clean, heads = overview.parse_overview(rendered, name)
        if not heads or heads[0]["level"] != 1:
            raise ValueError(name + " 缺少章标题")
        chapters.append((name, raw, rendered, heads))
        if mode == "stats":
            clean = re.sub(stats.PROTECTED, stats._without_comments, clean, flags=re.M)
            current, _ = stats._chapter(raw.encode(), clean, heads, kind, Path(name), len(chapters),
                                        {"selected": complete}, None, manifest.get("captions"))
            nodes.extend(current)
    if mode == "stats":
        nodes = stats._select(nodes, section)
        items = []
        for node in nodes:
            counts = node.pop("editions")["selected"]
            for values in counts.values():
                values.pop("_keys", None)
            if node["level"] <= depth:
                items.append(dict(node, **counts))
    else:
        heads = [h for _, _, _, rows in chapters for h in rows]
        selected = overview.select_sections(heads, section) if section else None
        items = resources(root, chapters, mode, selected, ident)
        if brief:
            for row in items:
                for key in ("material", "references", "hint"):
                    row.pop(key, None)
                if "images" in row:
                    row["statuses"] = [image["status"] for image in row.pop("images")]
    return dict(result, count=len(items), items=items)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="含 manifest.json 的论文根目录")
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("target", nargs="?", help="section 模式的编号或完整标题")
    parser.add_argument("--section", help="按编号或完整标题选子树，仍读取当前范围所有公开章")
    parser.add_argument("--depth", type=int, choices=range(1, 7), help="保留到指定绝对标题层级")
    parser.add_argument("--id", help="对象编号或带图、表、式前缀的稳定键")
    parser.add_argument("--complete", action="store_true", help="也读附录和附录专用文字")
    parser.add_argument("--brief", action="store_true", help="图、表、式只列编号、题名、位置、引用次数及图片状态")
    parser.add_argument("--json", action="store_true", help="输出 JSON（默认）")
    args = parser.parse_args(argv)
    if (args.mode == "section") != bool(args.target) or (args.target and args.section):
        parser.error("section 后紧跟一个编号或完整标题，其他模式用 --section")
    if args.brief and args.mode not in KINDS:
        parser.error("--brief 仅适用于 figures、tables、equations")
    if args.id is not None and (args.mode not in KINDS or not args.id.strip()):
        parser.error("--id 仅适用于 figures、tables、equations，值不能为空")
    if args.depth and args.mode not in ("overview", "outline", "section", "stats"):
        parser.error("--depth 仅适用于概述、目录、章节定位和统计")
    try:
        data = query(args.root, args.mode, section=args.target or args.section,
                     depth=args.depth or 6, ident=args.id, complete=args.complete, brief=args.brief)
    except (Refusal, ValueError, OSError, KeyError, TypeError, IndexError) as exc:
        print(json.dumps(dict(ok=False, error=str(exc)), ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(data, ensure_ascii=False, indent=None if args.brief else 2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
