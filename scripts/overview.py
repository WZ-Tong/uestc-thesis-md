"""按清单提取正文与附录的标题、概述和写作提示。"""
import argparse
from bisect import bisect_right
import html
import json
from pathlib import Path, PureWindowsPath
import re
import unicodedata


# Tokenize in source order. Code spans and fenced blocks take precedence over
# markup inside them. For a heading consume only its prefix to catch inline notes.
_TOKEN = re.compile(
    r"^ {0,3}(?P<fence>`{3,}|~{3,})[^\n]*\n(?s:.*?)(?:^ {0,3}(?P=fence)[`~]*[ \t]*\r?$|\Z)"
    r"|(?<!`)(?P<ticks>`+)(?!`)(?s:.*?)(?<!`)(?P=ticks)(?!`)"
    r"|^(?P<heading>#{1,6})[ \t]+"
    r"|(?P<comment><!--|<!-?(?=[ \t]*/?(?:overview|plan)\b))",
    re.M,
)
_RESERVED = re.compile(r"<!-*\s*/?(?:overview|plan)(?![a-z0-9_])", re.I)
_OPEN = re.compile(r"<!--[ \t]*(overview|plan)[ \t]*:")


def _number(title):
    if m := re.match(r"第([〇零一二三四五六七八九十百0-9]+)章", title):
        value = m[1]
        if value.isdecimal():
            return value
        result = digit = 0
        for ch in value.replace("〇", "零"):
            if ch in "十百":
                result += (digit or 1) * (10 if ch == "十" else 100)
                digit = 0
            else:
                digit = digit * 10 + "零一二三四五六七八九".index(ch)
        return str(result + digit)
    m = re.match(r"(?:附录[ \t]*)?((?:[A-Z]|\d+)(?:\.\d+)*)(?:\s|$)", title)
    return m[1] if m else ""


def parse_overview(text, source=""):
    """Return (unannotated text, flat sections). Ranges are inclusive source lines."""
    offsets = [0] + [m.end() for m in re.finditer("\n", text)]
    sections, stack, parts = [], [], []
    pos = keep = 0

    def close(level, end):
        while stack and stack[-1]["level"] >= level:
            stack.pop()["end"] = end

    while match := _TOKEN.search(text, pos):
        pos = match.end()
        start = match.start()
        line = bisect_right(offsets, start)
        if match["heading"]:
            stop = text.find("\n", pos)
            title = text[pos:stop if stop >= 0 else None].strip()
            level = len(match["heading"])
            close(level, line - 1)
            section = dict(source=str(source), level=level, title=title, number=_number(title),
                           start=line, end=None, notes=[])
            sections.append(section)
            stack.append(section)
        elif match["comment"]:
            finish = text.find("-->", pos)
            if not _RESERVED.match(text, start):
                if finish != -1:
                    pos = finish + 3
                    if _RESERVED.search(text, match.end(), finish):
                        raise ValueError(f"{source} 第{line}行 注释不能嵌套概述或计划")
                continue
            tag = _OPEN.match(text, start)
            prefix = f"{source} 第{line}行 overview/plan "
            if not tag or finish == -1:
                raise ValueError(prefix + "格式错误或未闭合")
            if not stack:
                raise ValueError(prefix + "须位于标题之后")
            if "<!--" in text[tag.end():finish]:
                raise ValueError(prefix + "不能嵌套注释")
            end = bisect_right(offsets, finish)
            pos = offsets[end] if end < len(offsets) else len(text)
            first = offsets[line - 1]
            if text[first:start].strip() or text[finish + 3:pos].strip():
                raise ValueError(prefix + "须独占行")
            value = text[tag.end():finish].strip()
            if value:
                stack[-1]["notes"].append(dict(kind=tag[1], text=value, start=line, end=end))
            elif tag[1] == "plan":
                raise ValueError(prefix + "内容为空")
            # An empty overview is a missing summary. Strip its markup, not the heading.
            parts.append(text[keep:first])
            keep = pos
    close(1, len(offsets) - int(offsets[-1] == len(text)))
    return "".join(parts) + text[keep:], sections


_TITLE_NUMBER = re.compile(r"^(?:第[〇零一二三四五六七八九十百0-9]+章|(?:附录\s*)?(?:[A-Z]|\d+)(?:\.\d+)*(?=\s))\s*")
_PLACEHOLDER = re.compile(
    r"(?:todo|tbd|xxx+|待(?:补(?:充|写)?|撰?写|填(?:写)?|完善|定|添加)|暂无(?:概述)?|未(?:写|填写|补充)|占位(?:符|文本)?)"
    r"|(?:请)?(?:在此|这里|此处)?(?:填写|填入|写入|补充)?(?:本章|本节|该节|此节)?"
    r"(?:内容)?(?:概述|概要|小结|摘要)(?:内容|待补充?|待填写)?"
    r"|(?:本章|本节)?(?:主要)?(?:介绍|阐述|说明)(?:了)?(?:xxx+|某某)?"
)


def overview_status(row) -> str:
    """Advisory only. One substantive overview suffices, irrespective of length or plans."""
    def compact(value):
        value = unicodedata.normalize("NFKC", value).casefold()
        return re.sub(r"\s+", "", value).strip("。.!?、:;…_~-—()【】[]<>《》“”")

    title = unicodedata.normalize("NFKC", row["title"])
    titles = {compact(title), compact(_TITLE_NUMBER.sub("", title))}
    state = "missing"
    for note in row["notes"]:
        if note["kind"] != "overview" or not note["text"].strip():
            continue
        text = compact(note["text"])
        if text and (text in titles or re.sub(r"^本[章节](?:主要)?(?:介绍|阐述|说明)了?", "", text) in titles):
            state = "repeated_title"
        elif not text or _PLACEHOLDER.fullmatch(text):
            if state == "missing":
                state = "placeholder"
        else:
            return "ok"
    return state


def _overview_issues(model):
    issues = []
    for row in model["sections"]:
        if row["kind"] not in ("chapter", "appendix"):
            continue
        reason = overview_status(dict(title=row["title"],
                                      notes=[dict(kind="overview", text=t) for t in row["overview"]]))
        if reason != "ok":
            issues.append(dict(title=row["title"], source=row["source"], line=row["start"], reason=reason))
    return issues


def strip_overview(text, source=""):
    """Remove editorial directives only. Never write this return value to a chapter."""
    return parse_overview(text, source)[0]


def _path(root, name):
    if not isinstance(name, str) or not name or PureWindowsPath(name).anchor or ":" in name:
        raise ValueError(f"清单需要相对文件名 {name!r}")
    if ".." in PureWindowsPath(name).parts:
        raise ValueError(f"路径越过稿件目录 {name}")
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"路径越过稿件目录 {name}")
    return path


def _sources(manifest, data=None):
    root = manifest.parent
    if data is None:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    reserved = {manifest}
    selected = {}
    for item in data["body"]:
        path = _path(root, item["file"])
        if path in reserved:
            raise ValueError("清单重复使用同一路径 " + item["file"])
        reserved.add(path)
        if item["kind"] in ("chapter", "appendix"):
            if path.suffix.lower() != ".md":
                raise ValueError("分章必须是 Markdown 文件")
            selected[path] = item["kind"]
    for entry in [data.get("title"), data.get("config"),
                  *(item.get("file") for item in data.get("front", {}).values())]:
        if entry:
            path = _path(root, entry)
            if path in selected:
                raise ValueError("分章路径与前置材料冲突 " + entry)
            reserved.add(path)
    return selected, reserved


def _collect(root, sources, *, complete=True):
    sections = []
    import labels
    texts = [(kind, path.relative_to(root).as_posix(), path.read_text(encoding="utf-8-sig"))
             for path, kind in sources.items()]
    if not complete:
        from build_scope import filter_text
        texts = [(kind, name, filter_text(text, name)) for kind, name, text in texts]
    index = labels.Index(labels.sections(texts))
    for _, name, text in texts:
        _, rows = parse_overview(index.render(text, name), name)
        if not rows or rows[0]["level"] != 1:
            raise ValueError(name + " 缺少一级标题")
        sections.extend(rows)
    return sections


def load_sections(manifest_path):
    """Read only chapter and appendix Markdown sources listed in the manifest."""
    path = Path(manifest_path).expanduser().resolve()
    return _collect(path.parent, _sources(path)[0])


def select_sections(rows, section=None, query=None):
    if section:
        hits = [row for row in rows if section in (row["number"], row["title"])]
        if len(hits) != 1:
            raise ValueError("章节不存在或不唯一 " + section)
        target = hits[0]
        rows = [row for row in rows if row["source"] == target["source"]
                and target["start"] <= row["start"] <= target["end"]]
    if query:
        rows = [row for row in rows if any(query.casefold() in value.casefold()
                for value in [row["title"], *(n["text"] for n in row["notes"])])]
    return rows


def _plain(value):
    # Do not turn excerpts into active links, embedded images, or raw HTML.
    return re.sub(r"([\\`*_\[\]~|])", r"\\\1", html.escape(" ".join(value.split()), quote=False))


def daily_manifest(root, data):
    """Use only public section names, without loading layout, templates or optional inputs."""
    from build_scope import FRONT, select
    from private_export import Refusal, decode, ordinary, read

    cfg = None
    path = root / "word_config.json"
    if data.get("config") == path.name and data.get("outline", {}).get("front"):
        try:
            if ordinary(path, missing=True) is not None:
                sections = decode(read(path, private=True)).get("sections", {})
                cfg = {"sections": {key: sections[key] for key in (*FRONT, "toc")
                                    if isinstance(sections.get(key), str)}}
        except Refusal:
            raise ValueError("自定义栏目名须来自普通的公开 word_config.json。") from None
    return select(data, cfg=cfg)


def outline_view(options, *, levels=None, overview_levels=None):
    """Select original heading levels and their introductions independently."""
    if not isinstance(options, dict):
        raise ValueError("outline 须为对象")

    def checked(key, override):
        values = options.get(key, list(range(1, 7))) if override is None else override
        if (not isinstance(values, list) or any(type(i) is not int or not 1 <= i <= 6 for i in values)
                or len(set(values)) != len(values) or (key == "levels" and not values)):
            raise ValueError(f"outline.{key} 须为不重复的1至6整数数组，标题层级不能为空")
        return sorted(values)

    headings = checked("levels", levels)
    descriptions = checked("overview_levels", overview_levels)
    return dict(levels=headings, overview_levels=[i for i in headings if i in descriptions])


def _level_list(value):
    if not re.fullmatch(r"[1-6](?:\s*,\s*[1-6])*", value):
        raise argparse.ArgumentTypeError("请用半角逗号分隔标题级别，例如 1,2,3")
    return [int(n) for n in value.split(",")]


def outline(manifest_path, *, complete=False, levels=None, overview_levels=None):
    return _project_outline(manifest_path, complete=complete, levels=levels,
                            overview_levels=overview_levels)[0]


def _project_outline(manifest_path, *, complete, levels, overview_levels):
    """Build a reader outline from public headings and summaries, never manuscript paragraphs."""
    path = Path(manifest_path).resolve()
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    options = data.get("outline", {})
    if not isinstance(options, dict):
        raise ValueError("outline 须为对象")
    if not isinstance(options.get("front", []), list):
        raise ValueError("outline.front 须为标题和概述列表")
    if not complete:
        data = daily_manifest(path.parent, data)
        options = data.get("outline", {})
    view = outline_view(options, levels=levels, overview_levels=overview_levels)
    sources, _ = _sources(path, data)
    kinds = {p.relative_to(path.parent).as_posix(): kind for p,kind in sources.items()}
    rows = _collect(path.parent, sources, complete=complete)

    def public(value):
        if not isinstance(value, str) or not value.strip() or "<!--" in value:
            raise ValueError("提纲须用非空文字，不得包含注释")
        return _plain(value)

    def supplemental(group):
        entries = options.get(group, [])
        if not isinstance(entries, list):
            raise ValueError("outline." + group + " 须为标题和概述列表")
        for row in entries:
            heading = row.get("heading") if isinstance(row, dict) else None
            match = re.fullmatch(r"(#{1,6})[ \t]+([^\r\n]+)", heading) if isinstance(heading,str) else None
            if not match:
                raise ValueError("outline." + group + " 须提供 Markdown 标题")
            level = len(match[1])
            if level in view["levels"]:
                yield match[1] + " " + public(match[2])
                if level in view["overview_levels"]:
                    yield public(row.get("summary"))

    def body(kind):
        for row in rows:
            if kinds[row["source"]] != kind or row["level"] not in view["levels"]:
                continue
            yield "#" * row["level"] + " " + public(row["title"])
            if row["level"] not in view["overview_levels"]:
                continue
            summaries = [public(note["text"]) for note in row["notes"] if note["kind"] == "overview"]
            yield from summaries or ["概述待补。"]

    change = public(options.get("change", "本版未提供变动说明。"))
    parts = ["> **与上版的区别**　" + change, *supplemental("front"), *body("chapter"),
             *supplemental("back"), *body("appendix"), *supplemental("end")]
    if len(parts) == 1:
        raise ValueError("本版没有匹配的标题层级，请调整提纲层级")
    return "\n\n".join(parts) + "\n", view


def _range(item):
    start, end = item["start"], item["end"]
    return f"第 {start} 行" if start == end else f"第 {start}–{end} 行"


def markdown(rows):
    if not rows:
        return "未找到匹配的标题或标注。\n"
    lines = []
    for row in rows:
        ticks = "`" * (1 + max(map(len, re.findall(r"`+", row["source"])), default=0))
        lines += ["#" * row["level"] + " " + _plain(row["title"]), "",
                  f'{ticks}{row["source"]}{ticks} · {_range(row)}', ""]
        if not any(note["kind"] == "overview" for note in row["notes"]):
            lines.append("- 概述未标注")
        for note in row["notes"]:
            label = "概述" if note["kind"] == "overview" else "写作提示"
            lines.append(f'- {label}（{_range(note)}） {_plain(note["text"])}')
        lines.append("")
    return "\n".join(lines)


def build_overview(manifest, *, complete=False, levels=None, overview_levels=None):
    """Snapshot public notes from the working files, independent of Git and the Word build."""
    from hashlib import sha256
    from private_export import Refusal, encode, explicit, ordinary, read, require, write
    from section_notes import collect
    from build_scope import HIDDEN

    try:
        path = explicit(str(Path(manifest).expanduser()))
        require(path.name == "manifest.json", "请指定工程根目录的 manifest.json。")
        root = path.parent
        # collect validates public source folders and rejects links before reading.
        model = collect(root, complete=complete)
        text, view = _project_outline(path, complete=complete, levels=levels,
                                      overview_levels=overview_levels)
        require(model == collect(root, complete=complete), "读取期间概述有变化，请重试。")
        files = {"outline.md": text.encode("utf8"), "notes.json": encode(model)}
        digest = sha256()
        for name, data in files.items():
            digest.update(name.encode())
            digest.update(sha256(data).digest())
        folder = root / "build" / "overview" / digest.hexdigest()[:12]
        for parent in (root / "build", folder.parent):
            if ordinary(parent, missing=True) is None:
                parent.mkdir()
            ordinary(parent)
            require(parent.is_dir(), "概览输出目录被占用。")
        if ordinary(folder, missing=True) is None:
            folder.mkdir()
            for name, data in files.items():
                ordinary(folder)
                write(folder / name, data)
            status = "created"
        else:
            status = "reused"
        message = ("已有概览被修改、目录不完整或含其他文件。请先另存并移走该目录再重试，"
                   "也可去掉 --build 直接查阅。")
        try:
            ordinary(folder)
            require(folder.is_dir() and {p.name for p in folder.iterdir()} == set(files)
                    and all(read(folder / name, private=True) == data for name, data in files.items()), message)
        except (Refusal, OSError):
            raise ValueError(message) from None
        dest = folder.relative_to(root).as_posix()
        shown = [row for row in model["sections"] if row["level"] in view["levels"]]
        return dict(ok=True, status=status, sections=len(model["sections"]),
                    outline_view=view, outline_sections=len(shown),
                    hidden_sections=[] if complete else list(HIDDEN),
                    scope_notice=("完整提纲未按默认规则隐藏章节。" if complete else
                                  "本次提纲未包含"+"、".join(HIDDEN)+"。完整提纲请用 --complete。"),
                    overview_issues=_overview_issues(model),
                    outline=dest+"/outline.md", notes=dest+"/notes.json")
    except Refusal as exc:
        raise ValueError(str(exc)) from None


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--manifest", type=Path, required=True, help="显式指定当前稿件的清单路径")
    cli.add_argument("--section", help="章节编号或完整标题，含子节")
    cli.add_argument("--query", help="在标题、概述与写作提示中检索")
    cli.add_argument("--output", type=Path, help="稿件目录内的新文件，默认输出至终端")
    cli.add_argument("--json", action="store_true", help="输出带原文行号的 JSON 数组")
    cli.add_argument("--build", action="store_true", help="从工作稿生成公开提纲和可检索的概述快照")
    cli.add_argument("--complete", action="store_true", help="与 --build 同用，保留完整稿的前置栏目和附录")
    headings = cli.add_mutually_exclusive_group()
    headings.add_argument("--depth", type=int, choices=range(1,7), help="提纲保留一级到指定级别的标题")
    headings.add_argument("--levels", type=_level_list, help="提纲只保留指定标题级别，如 1,3")
    content = cli.add_mutually_exclusive_group()
    content.add_argument("--headings-only", dest="overview_levels", action="store_const",
                         const=[], help="不导出标题下的导读")
    content.add_argument("--with-overview", dest="overview_levels", action="store_const",
                         const=list(range(1,7)), help="所有选中层级均导出导读")
    content.add_argument("--overview-levels", type=_level_list, help="仅在指定标题下导出导读，如 1,2")
    args = cli.parse_args(argv)
    if args.depth is not None:
        args.levels = list(range(1,args.depth+1))
    if not args.build and (args.levels is not None or args.overview_levels is not None):
        cli.error("提纲层级和导读选项须与 --build 同用")
    if args.complete and not args.build:
        cli.error("--complete 仅与 --build 同用。查询原稿可直接用 --section 或 --query。")
    if args.build and any(x is not None for x in (args.output, args.section, args.query)):
        cli.error("--build 不能与 --section、--query 或 --output 同用")
    try:
        if args.build:
            print(json.dumps(build_overview(args.manifest, complete=args.complete,
                                            levels=args.levels, overview_levels=args.overview_levels), ensure_ascii=False))
            return
        manifest = args.manifest.expanduser().resolve()
        root = manifest.parent
        paths, reserved = _sources(manifest)
        rows = select_sections(_collect(root, paths), args.section, args.query)
        result = json.dumps(rows, ensure_ascii=False, indent=2) + "\n" if args.json else markdown(rows)
        if args.output is None:
            print(result, end="")
        else:
            candidate = root / args.output
            if not candidate.is_relative_to(root) or ".." in PureWindowsPath(args.output).parts:
                raise ValueError("输出路径越过稿件目录")
            out = candidate.resolve()
            if (not out.is_relative_to(root) or out in reserved
                    or ":" in str(out.relative_to(root))):
                raise ValueError("输出须为稿件目录内的新文件，不能写入源文件")
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(result)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
