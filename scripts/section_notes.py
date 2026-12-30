"""Generate read-only section snapshots from the public inputs staged for a checkpoint."""
import json
from pathlib import Path
import re
from urllib.parse import quote

from labels import Index, sections
from overview import _plain, daily_manifest, parse_overview
from private_export import decode, encode, explicit, read, relative, require

MANIFEST = "manifest.json"


def source_path(name, kind):
    path = relative(name)
    folder = {"chapter": "chapters", "appendix": "appendices"}[kind]
    require(path.suffix.lower() == ".md" and not path.name.startswith(".")
            and path.parent in (Path(folder), Path("source") / folder),
            "只读取正文与附录目录下的公开 Markdown 分章。")
    return path


def public_sources(root, *, complete=False):
    """Read only the manifest, chapters and appendices. Never inspect private sections."""
    raw = read(root / MANIFEST, private=True)
    manifest = decode(raw)
    meta = manifest.get("outline", {})
    require(isinstance(meta, dict) and isinstance(meta.get("front", []), list))
    if not complete:
        from build_scope import filter_text
        manifest = daily_manifest(root, manifest)
    rows = []
    private = {relative(row["file"]) for row in manifest["body"]
               if row["kind"] not in ("chapter", "appendix")}
    private.update(relative(row["file"]) for row in manifest.get("front", {}).values() if "file" in row)
    if "title" in manifest:
        private.add(relative(manifest["title"]))
    for row in manifest["body"]:
        kind = row["kind"]
        if kind not in ("chapter", "appendix"):
            continue
        rel = source_path(row["file"], kind)
        require(rel not in private, "正文与其他分章路径冲突。")
        private.add(rel)
        name = rel.as_posix()
        text = read(root / rel, private=True).decode("utf-8-sig").replace("\r\n", "\n")
        rows.append((kind, name, text if complete else filter_text(text, name)))
    require(rows, "清单中没有正文或附录。")
    return raw, manifest, rows


def collect(root, *, complete=False, source_manifest=None):
    raw, manifest, rows = public_sources(root, complete=complete)
    meta = manifest.get("outline", {})
    index = Index(sections(rows))
    groups = {k: [] for k in ("front", "chapter", "back", "appendix", "end")}
    for kind, name, text in rows:
        _, entries = parse_overview(index.render(text, name), name)
        require(entries and entries[0]["level"] == 1)
        for row in entries:
            notes = row["notes"]
            groups[kind].append(dict(kind=kind, title=row["title"], level=row["level"],
                                     source=name, start=row["start"], end=row["end"],
                                     overview=[n["text"] for n in notes if n["kind"]=="overview"],
                                     plan=[n["text"] for n in notes if n["kind"]=="plan"]))
    # Checkpoint projections can reformat the manifest. Link back to the
    # original source lines, while retaining only visible, selected entries.
    config = (raw if source_manifest is None else source_manifest).decode("utf-8-sig")
    # Locate heading fields in the actual manifest, including escaped Unicode values.
    locations = {}
    for match in re.finditer(r'"heading"\s*:\s*("(?:[^"\\]|\\.)*")', config):
        locations.setdefault(json.loads(match[1]), []).append(config.count("\n",0,match.start())+1)
    for group in ("front", "back", "end"):
        entries = meta.get(group, [])
        require(isinstance(entries, list))
        for item in entries:
            heading = item["heading"]
            match = re.fullmatch(r"(#{1,6})[ \t]+([^\r\n]+)", heading)
            summary = item["summary"]
            require(match and isinstance(summary,str) and summary.strip() and "<!--" not in summary)
            plans = item.get("plan", [])
            require(isinstance(plans, list) and all(isinstance(s,str) and s.strip() and "<!--" not in s for s in plans))
            line = locations[heading].pop(0)
            groups[group].append(dict(kind=group, title=match[2], level=len(match[1]),
                                      source=MANIFEST, start=line, end=line,
                                      overview=[summary], plan=plans))
    change = meta.get("change","本版未提供变动说明。")
    require(isinstance(change, str) and change.strip() and "<!--" not in change)
    return {"schema":"thesis-notes/1", "change":change,
            "sections":[row for group in groups.values() for row in group]}


def legacy_markdown(model):
    """Reconstruct a historical notes.md only for a user-requested diff."""
    parts = ["> **与上版的区别**　" + _plain(model["change"]),
             "> 本页保留该次提交的概述和计划。相对链接指向工作目录，行号以当次提交为准。"]
    for row in model["sections"]:
        source = row["source"]
        href = "../../" + quote(source, safe="/")
        line = row["start"]
        parts += ["#" * row["level"] + " " + _plain(row["title"]),
                  f"[{_plain(source)} · 第{line}行]({href}#L{line})"]
        for field, label in (("overview", "概述"), ("plan", "计划")):
            parts.extend("**" + label + "**　" + _plain(text) for text in row[field])
    return ("\n\n".join(parts) + "\n").encode("utf-8")


def documents(root, *, complete=False, source_manifest=None):
    """The outline is the only new Markdown projection. Preserve plans and locations in JSON."""
    model = collect(explicit(str(root)), complete=complete, source_manifest=source_manifest)
    return {"notes.json": encode(model)}
