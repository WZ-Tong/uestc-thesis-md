"""Create an editable overview, preserve human edits and capture review feedback locally."""
import argparse
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
from urllib.parse import quote
from uuid import uuid4

from labels import Index, sections
from overview import _plain, parse_overview
from private_export import Refusal, decode, encode, explicit, ordinary, read, relative, require, write

OVERVIEW = "source/overview.md"
FEEDBACK = "source/feedback.md"
BASE = "build/notes-base.md"
RECEIPT = "build/notes-base.json"
MANIFEST = "manifest.json"
MESSAGES = {
    "missing": "尚无可编辑概览。",
    "current": "概览与生成基线一致。",
    "edited": "概览有手改，请先收集意见，不会自动覆盖。",
    "unverified": "概览基线缺失或校验失败，请保留原件并人工比对。",
    "pending": "有待处理意见，保留概览与反馈原件。",
    "invalid": "概览路径或文件异常，请检查链接、权限及文件类型。",
}


def digest(data):
    return sha256(data).hexdigest()


def source_path(name, kind=None):
    path = relative(name)
    parents = {"chapter": "chapters", "appendix": "appendices"}
    names = [parents[kind]] if kind else list(parents.values())
    require(path.suffix.lower() == ".md" and not path.name.startswith(".")
            and any(path.parent in (Path(folder), Path("source") / folder) for folder in names),
            "只读取正文与附录目录下的公开 Markdown 分章。")
    return path


def stamp(path):
    info = ordinary(path)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return [info.st_size, info.st_mtime_ns]


def collect(root):
    """Read only the manifest, chapters and appendices. Never inspect private sections."""
    stamps = {}

    def load(name):
        path = root / name
        stamps[name] = stamp(path)
        data = read(path, private=True)
        require(stamps[name] == stamp(path), "读取期间源文件已变化，请重试。")
        return data

    raw = load(MANIFEST)
    manifest = decode(raw)
    meta = manifest.get("outline", {})
    require(isinstance(meta, dict))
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
        rows.append((kind, name, load(name).decode("utf-8-sig").replace("\r\n", "\n")))
    require(rows, "清单中没有正文或附录。")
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
    config = raw.decode("utf-8-sig")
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
            "sections":[row for group in groups.values() for row in group]}, stamps


def markdown(model, *, editable):
    parts = ["> **与上版的区别**　" + _plain(model["change"])]
    if editable:
        parts.append("> 可在各节的“批注”处写意见，也可直接修改概述或计划。改动不会自动写回分章。")
    else:
        parts.append("> 本页保留该次提交的概述和计划。相对链接指向工作目录，行号以当次提交为准。")
    for row in model["sections"]:
        source = row["source"]
        href = (source[7:] if source.startswith("source/") else "../"+source) if editable else "../../"+source
        line = row["start"]
        parts += ["#"*row["level"]+" "+_plain(row["title"]),
                  f"[{_plain(source)} · 第{line}行]({quote(href, safe='/')}#L{line})"]
        for field, label in (("overview","概述"), ("plan","计划")):
            parts.extend("**"+label+"**　"+_plain(text) for text in row[field])
            if editable and not row[field]:
                parts.append("**"+label+"**")
        if editable:
            parts.append("**批注**")
    return ("\n\n".join(parts)+"\n").encode("utf-8")


def documents(root):
    """Checkpoint outputs depend only on staged committed sources, never a working review."""
    model, _ = collect(explicit(str(root)))
    return {"notes.md":markdown(model, editable=False), "notes.json":encode(model)}


def optional(path):
    try:
        return read(path, private=True)
    except FileNotFoundError:
        return None


def snapshot(root):
    return {name:optional(root/name) for name in (OVERVIEW, BASE, RECEIPT, FEEDBACK)}


def describe(root, files):
    current = files[OVERVIEW]
    feedback = files[FEEDBACK] is not None
    edited = changed = None
    name = "missing"
    if current is not None:
        name = "unverified"
        if files[BASE] is not None and files[RECEIPT] is not None:
            try:
                receipt = decode(files[RECEIPT])
                sources = receipt["sources"]
                require(receipt["schema"] == "thesis-notes-base/1" and MANIFEST in sources
                        and receipt["sha256"] == digest(files[BASE]))
                # Compare file stamps only. Never open manuscript sources from status.
                changed = False
                for path, value in sources.items():
                    src = root / (path if path == MANIFEST else source_path(path))
                    try:
                        changed |= value != stamp(src)
                    except FileNotFoundError:
                        changed = True
                edited = current != files[BASE]
                name = "edited" if edited else "current"
            except (KeyError, ValueError, TypeError, AttributeError, Refusal):
                changed = None
    if feedback:
        name = "pending"
    message = MESSAGES[name]
    if changed:
        message += " 分章或清单时间戳有变化，请核对。"
    return dict(state=name, edited=edited, feedback=feedback, source_changed=changed,
                overview=OVERVIEW, message=message)


def state(root):
    """Short, privacy-safe local status without reading the manifest or chapter text."""
    try:
        root = explicit(str(root))
        return describe(root, snapshot(root))
    except (OSError, Refusal, ValueError):
        return dict(state="invalid", edited=None, feedback=False, source_changed=None,
                    overview=OVERVIEW, message=MESSAGES["invalid"])


def directory(path):
    if ordinary(path, missing=True) is None:
        path.mkdir()
    require(stat.S_ISDIR(ordinary(path).st_mode))


def install(root, files, *, approved=False):
    from migrate_labels import replace_file
    model, stamps = collect(root)
    page = markdown(model, editable=True)
    receipt = encode(dict(schema="thesis-notes-base/1",sha256=digest(page),sources=stamps))
    outputs = {OVERVIEW:page, BASE:page, RECEIPT:receipt}
    directory(root/"source")
    directory(root/"build")
    require(snapshot(root)==files, "概览或反馈在生成期间有变化，未刷新。")
    require(approved or describe(root,files)["state"] in ("current","missing"))
    refreshed = False
    for name, data in outputs.items():
        if data == files[name]:
            continue
        target = root/name
        if files[name] is None:
            write(target,data)
        else:
            temp = target.with_name(".notes-"+uuid4().hex+".tmp")
            write(temp,data)
            try:
                require(read(target,private=True)==files[name], "原件已变化，未覆盖。")
                replace_file(temp,target)
            finally:
                temp.unlink(missing_ok=True)
        refreshed = True
    return refreshed


def refresh(root):
    """Refresh only a missing or verifiably untouched overview. Never edit chapters."""
    root = explicit(str(root))
    before = state(root)
    if before["state"] not in ("missing","current"):
        return dict(before,refreshed=False)
    files = snapshot(root)
    changed = install(root,files)
    return dict(state(root), refreshed=changed)


def feedback_text(base, current):
    before = base.decode("utf-8-sig").splitlines()
    after = current.decode("utf-8-sig").splitlines()

    def heading(lines, n):
        return next((x.lstrip("# ").strip() for x in reversed(lines[:n+1])
                     if re.match(r"^#{1,6} ",x)), "概览开头")

    def block(lines):
        if not lines:
            return "（无）"
        text = "\n".join(lines)
        fence = "~" * (1+max([2]+[len(s) for s in re.findall("~+",text)]))
        return fence+"text\n"+text+"\n"+fence

    chunks = ["# 待处理意见",
              "以下是可编辑概览相对生成基线的修改。请逐项核对当前分章，确认处理完毕后再归档。",
              f"<!-- notes-base-sha256 {digest(base)} -->",
              f"<!-- overview-sha256 {digest(current)} -->"]
    n = 0
    for op, i, j, a, b in SequenceMatcher(None,before,after,autojunk=False).get_opcodes():
        if op == "equal":
            continue
        n += 1
        old, new = heading(before,i), heading(after,a)
        title = new if op=="insert" else old
        if op=="replace" and old != new:
            title += " → "+new
        chunks.extend([f"## {n}　"+_plain(title),f"**修改前**　基线第{i+1}行", block(before[i:j]),
                       f"**修改后**　概览第{a+1}行", block(after[a:b])])
    if not n:
        chunks.append("仅文件编码标记、换行符或末尾换行发生变化。")
    return ("\n\n".join(chunks)+"\n").encode("utf8"), n


def capture(root):
    """Record only the edited passages, preserving the overview and both baseline files."""
    root = explicit(str(root))
    files = snapshot(root)
    result = describe(root, files)
    require(not result["feedback"], "已有待处理意见，不覆盖。")
    require(result["state"]=="edited", "没有可核对的改动，或缺少可信基线。")
    content, count = feedback_text(files[BASE],files[OVERVIEW])
    require(snapshot(root)==files, "收集期间概览或基线有变化，请重试。")
    write(root/FEEDBACK,content)
    return dict(state(root), captured=count, output=FEEDBACK)


def archive(root, *, confirm_handled=False):
    """Keep exact original files before retiring a handled review. No chapter writes."""
    require(confirm_handled, "须先确认当前意见和概览修改已经处理。")
    root = explicit(str(root))
    files = snapshot(root)
    before = describe(root,files)
    require(before["state"] in ("edited","unverified","pending"), "没有需要归档的意见。")
    directory(root/"build")
    folder = root/"build/notes-archive"
    directory(folder)
    dest = folder/uuid4().hex
    dest.mkdir()
    for name,data in files.items():
        if data is not None and name != FEEDBACK:
            target = dest/Path(name).name
            write(target,data)
            require(read(target,private=True)==data)
    # Keep feedback in place until regeneration succeeds. Never overwrite a new feedback file.
    changed = install(root,files,approved=True)
    if files[FEEDBACK] is not None:
        source = root/FEEDBACK
        require(read(source,private=True)==files[FEEDBACK], "反馈已变动，已保留待处理文件。")
        source.rename(dest/source.name)
    return dict(state(root), archived=dest.relative_to(root).as_posix(),refreshed=changed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    actions = parser.add_subparsers(dest="action",required=True)
    for name in ("status","refresh","capture","archive"):
        action = actions.add_parser(name,allow_abbrev=False)
        action.add_argument("--root",required=True)
        action.add_argument("--json",action="store_true")
        if name=="archive":
            action.add_argument("--confirm-handled",action="store_true",required=True)
    args=parser.parse_args(argv)
    try:
        if args.action=="archive":
            result=archive(args.root,confirm_handled=args.confirm_handled)
        else:
            result={"status":state,"capture":capture,"refresh":refresh}[args.action](args.root)
        result["ok"] = result["state"]!="invalid"
    except (OSError, ValueError, Refusal, KeyError, TypeError, AttributeError, IndexError) as error:
        result=dict(ok=False,message=str(error) if isinstance(error,Refusal) else "请核对概览路径、基线与公开分章。")
    if args.json:
        print(json.dumps(result,ensure_ascii=False))
    else:
        print(result["message"])
        for key in ("output","archived"):
            if key in result:
                print(result[key])
    return 0 if result["ok"] else 1


if __name__=="__main__":
    raise SystemExit(main())
