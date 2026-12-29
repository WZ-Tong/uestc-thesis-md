"""Preview or import a trusted, de-identified manuscript into an independent new repository."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from urllib.parse import quote

import word_config as wc
from check_project import Check
from markdown_paths import PROTECTED, TOKENS
from private_export import (EXAMPLE, Refusal, example_profile, decode, encode, explicit,
                            ordinary, read, relative, require, write)
from project import DEGREES, DEGREE_HELP, SKILL, git, repository, starter
from word_media import dimensions

BAD = (OSError, ValueError, AttributeError, TypeError, KeyError, IndexError, StopIteration, Refusal)
MEDIA = {".svg", ".png", ".jpg", ".jpeg"}
HIDDEN = {".git", ".uestc", "profile.json", "templates", ".agents"}
CHAPTER = re.compile(r"^# 第[〇零一二三四五六七八九十百0-9]+章[ \t]+\S")


def safe(value):
    path = relative(value)
    require(not any(part.casefold() in HIDDEN for part in path.parts))
    return path


def source_control(root):
    if ordinary(root / ".git", missing=True) is None:
        return None
    repository(root, empty=False)
    head = git(root, "rev-parse", "--verify", "--quiet", "HEAD", allowed=(0, 1)).strip()
    dirty = bool(git(root, "status", "--porcelain=v2", "-z", "--no-renames", "--ignore-submodules=all"))
    return dict(commit=head or None, uncommitted=dirty)


def split_draft(text):
    """Only top-level, explicit Chinese chapter headings form split boundaries."""
    masked = re.sub(PROTECTED, lambda m: " " + "\n"*m[0].count("\n"), text.replace("\r\n", "\n"), flags=re.M)
    lines = text.splitlines(keepends=True)
    starts = []
    for i, line in enumerate(masked.splitlines()):
        if re.match(r"^ {0,3}#(?:[ \t]|$)", line):
            require(CHAPTER.match(line), "发现正文以外或无法确定的一级标题，请另行映射后再迁移。")
            starts.append(i)
    require(starts and not "".join(lines[:starts[0]]).strip(),
            "请提供仅含正文、以“# 第一章 章名”等明确一级标题开始的 Markdown。")
    return ["".join(lines[a:b]) for a, b in zip(starts, starts[1:] + [len(lines)])]


class Import:
    def __init__(self, root):
        self.root = root
        self.info = dict(inputs={}, notices=[], images=0, chapters=0)
        self.locations = {}
        self.assets = {}
        self.docs = []

    def prepare(self, degree):
        self.files = starter(degree)
        self.info["degree"] = degree
        self.default = decode(self.files[Path("manifest.json")])
        self.options = wc.expand(decode(self.files[Path("word_config.json")]), self.root,
                                 read_bytes=lambda name: self.files[relative(name)])
        self.files[Path("references/metadata.json")] = encode(dict(records={}))

    def take(self, name):
        rel = safe(name)
        data = read(self.root / rel, private=True)
        key = rel.as_posix()
        value = sha256(data).hexdigest()
        require(self.info["inputs"].setdefault(key, value) == value, "迁移中输入已变，请重试。")
        return data

    def notice(self, text):
        if text not in self.info["notices"]:
            self.info["notices"].append(text)

    def mapping(self, name, group):
        source = safe(name)
        require(source.suffix.lower() == ".md" and source not in self.locations)
        dest = Path("source") / group / source.name
        require(dest not in self.files)
        self.files[dest] = b""
        self.locations[source] = dest
        self.docs.append((source, dest, self.take(name).decode("utf-8-sig")))
        return dest.as_posix()

    def manifest(self, name):
        m = decode(self.take(name))
        require(m.get("source_link_base", "source") == "source", "请确认分章相对链接的起点。")
        require(safe(m["config"]).suffix == ".json")
        cfg = wc.expand(decode(self.take(m["config"])), self.root, read_bytes=self.take)
        require(not any(cfg["cover"].values()), "请只使用已脱敏且封面字段留空的工程。")
        self.prepare(wc.degree_of(cfg))
        self.files = {p: data for p, data in self.files.items() if p.parts[0] != "source"}
        cfg["paths"] = self.options["paths"]
        m["config"] = "word_config.json"
        m["outputs"] = self.default["outputs"]
        if len(m.get("editions", {})) > 1:
            self.notice("新稿仅启用含附录稿。特殊版配置留在原工程。")
        m["editions"] = self.default["editions"]
        m["title"] = self.mapping(m["title"], "frontmatter")
        for row in m["front"].values():
            if "file" in row:
                row["file"] = self.mapping(row["file"], "frontmatter")
        for row in m["body"]:
            group = {"chapter": "chapters", "appendix": "appendices"}.get(row["kind"], "backmatter")
            row["file"] = self.mapping(row["file"], group)
        library = m.get("references_library")
        if library:
            require(safe(library).suffix == ".json")
            self.files[Path("references/metadata.json")] = self.take(library)
            m["references_library"] = "references/metadata.json"
        else:
            self.notice("原稿未声明文献库，保留分章内题录。请按文献迁移流程核对引用键。")
        available = []
        for item in ("figures/index.json", "materials/figures.json"):
            try:
                ordinary(self.root / item)
            except FileNotFoundError:
                continue
            available.append(item)
        require(len(available) < 2, "新旧图件说明并存，先确定权威版本。")
        if available:
            from figure_audit import collect_notes
            original = self.take(available[0])
            content = {dest: text.encode("utf-8") for _, dest, text in self.docs}
            try:
                same = decode(original) == collect_notes(m, content.__getitem__)
            except BAD:
                same = False
            if not same:
                self.files[Path("figures/index.json")] = original
                self.notice("旧图件说明与分章注释无法逐项对应，已保留原件 figures/index.json，请核对。")
        if isinstance(cfg.get("figure_crops"), str):
            require(safe(cfg["figure_crops"]).suffix == ".json")
            self.files[Path("figures/crops.json")] = self.take(cfg["figure_crops"])
            cfg["figure_crops"] = "figures/crops.json"
        self.options = cfg
        return m

    def single(self, name, degree):
        self.prepare(degree)
        m = self.default
        parts = split_draft(self.take(name).decode("utf-8-sig"))
        rows = []
        for i, text in enumerate(parts, 1):
            dest = Path(f"source/chapters/ch{i:02d}.md")
            rows.append(dict(kind="chapter", file=dest.as_posix(), toc=True))
            self.docs.append((Path(name), dest, text))
        m["body"] = rows + [r for r in m["body"] if r["kind"] not in ("chapter", "appendix")]
        for p in list(self.files):
            if p.parts[:2] == ("source", "appendices"):
                del self.files[p]
        for key, row in m["front"].items():
            if "file" not in row:
                continue
            title = self.options["sections"][key]
            self.files[Path(row["file"])] = ("# " + title + "\n\n【待填】\n").encode()
        self.notice("仅迁入正文。前置与后置为占位，文献库为空。题名、摘要、引文、图表与附录须核对。")
        return m

    def image(self, source):
        path = safe(source.as_posix())
        require(path.suffix.lower() in MEDIA)
        if path in self.assets:
            return self.assets[path]
        target = path if path.parts[0] == "figures" else Path("figures") / path
        require(target not in self.files)
        data = self.take(path.as_posix())
        try:
            dimensions(data, path.suffix.lower())
        except (ValueError, TypeError, KeyError):
            self.notice("部分图片不符合导出格式，已原样保留，须检查原始导出。")
        self.files[target] = data
        self.assets[path] = target
        self.info["images"] += 1
        return target

    def document(self, origin, dest, text):
        def replace(match):
            token = match["target"] or match["ref"]
            if not token:
                return match[0]
            angle = token.startswith("<")
            address = token[1:-1] if angle else token
            if not address or address.startswith(("#", "?")):
                return match[0]
            if re.match(r"^(?:https?://|mailto:)", address, re.I) and not match["image"]:
                return match[0]
            try:
                require(not address.startswith("/") and ":" not in address and "\\" not in address)
                link = re.split("[?#]", address, maxsplit=1)[0]
                old = origin.parent
                for component in link.split("/"):
                    if component == "..":
                        require(old != Path("."))
                        old = old.parent
                    elif component != ".":
                        old /= safe(component)
                new = self.locations.get(old)
                if match["image"] or old.suffix.lower() in MEDIA:
                    require(link == address)
                    new = self.image(old)
                require(new)
                value = Path(os.path.relpath(self.root / new, self.root / dest.parent)).as_posix()
                value += address[len(link):]
                return (match["inline"] or match["definition"]) + (f"<{value}>" if angle else value)
            except BAD:
                self.notice("未能映射的图片或链接保留原写法，未读取外部地址。请检查相对路径和文件授权。")
                return match[0]
        self.files[dest] = TOKENS.sub(replace, text).encode("utf8")

    def finish(self, manifest):
        chapters = [r["file"] for r in manifest["body"] if r["kind"] == "chapter"]
        require(chapters, "未找到正文章节。")
        self.info["chapters"] = len(chapters)
        for doc in self.docs:
            self.document(*doc)
        if self.info["mode"] == "manifest":
            try:
                ordinary(self.root / "figures/sources.json")
            except FileNotFoundError:
                pass
            else:
                raw = self.take("figures/sources.json")
                self.files[Path("figures/sources.json")] = raw
                for entry in decode(raw)["records"]:
                    if "editable" in entry:
                        pic = safe(entry["file"])
                        master = safe(entry["editable"]["file"])
                        require(pic in self.assets and pic.parts[0] == "figures" and
                                pic.suffix.lower() == ".svg" and master == pic.with_suffix(".drawio"))
                        source = self.take(master.as_posix())
                        require(sha256(source).hexdigest() == entry["editable"]["sha256"])
                        self.files[master] = source
        for field in ("config", "title"):
            safe(manifest[field])
        self.files[Path("manifest.json")] = encode(manifest)
        for name, value in wc.split(self.options).items():
            self.files[safe(name)] = encode(value)
        # The imported public configuration can have its own cover field names.
        self.files[EXAMPLE] = example_profile(self.options)
        self.notice("build/profile.example.json 仅含虚构值。填写个人档案时请替换所有【示例】值，可选项可留空。")
        self.files[Path("README.md")] = (
            "# 论文工作区\n\n## 接手\n\n[下一步](HANDOFF.md#下一步) · [迁移记录](MIGRATION.json) · "
            "[分章清单](manifest.json) · [题名](" + quote(manifest["title"]) + ") · "
            "[首章](" + quote(chapters[0]) + ") · [图件目录](figures/) · "
            "[文献库](references/metadata.json)\n").encode()
        self.files[Path("HANDOFF.md")] = (
            "# 写作交接\n\n## 下一步\n\n对照原稿和[迁移记录](MIGRATION.json)逐章核对正文、"
            "图片与引文。补齐未映射内容和本机模板。先检查脱敏范围，再决定是否提交和导出。\n"
            "\n## 小迭代记录\n\n- 已从授权工作副本迁入。原稿保留在原处。未提交、未导出。\n").encode()
        self.notice("未复制 Git 历史、配置钩子、个人档案、模板、文献附件、旧交付或未列入映射的材料。请保留原工程。")
        require(len({p.as_posix().casefold() for p in self.files}) == len(self.files))
        for path in self.files:
            require(not any(p in self.files for p in path.parents))


def local_pages(dst, importer, readme):
    """Initialize the new local index without reading chapters or touching the origin."""
    from build_index import publish
    pages = {}
    try:
        result = publish(dst)
        require(result["commits"] == 0)
    except BAD:
        importer.notice("版本索引未能初始化。请核对新稿 build 目录，保留已有文件后再检查。")
    else:
        pages.update(index=result["index"], data=result["data"], script=result["script"])
        readme += "\n[版本索引](build/index.html) · 初次克隆后用技能中的 build_index.py 恢复本机数据。\n".encode()
    importer.info["local_pages"] = pages
    write(dst / "README.md", readme)


def migrate(source, destination, apply=False, *, degree=None):
    src = explicit(str(source))
    dst = explicit(str(destination))
    ordinary(src)
    ordinary(dst.parent)
    require(ordinary(dst, missing=True) is None, "目标必须是尚不存在的目录。")
    src, dst = src.resolve(strict=True), dst.resolve()
    require(not dst.is_relative_to(SKILL) and not any((p / ".git").exists() for p in dst.parents),
            "请在安装目录及现有 Git 工作树外选择独立目标。")
    if src.is_dir():
        src = src / "manifest.json"
    root = src.parent
    raw = src.suffix.lower() == ".md"
    require(raw or src.name == "manifest.json", "仅接受工程根、manifest.json 或正文 Markdown。")
    require(not dst.is_relative_to(src if raw else root) and not root.is_relative_to(dst))
    require(not any(part.casefold() in HIDDEN for part in src.parts))
    if raw:
        require(degree in DEGREES, DEGREE_HELP)
    else:
        require(degree is None, "分章迁移沿用源清单指定的配置，请移除 --degree。")
    importer = Import(root)
    info = importer.info
    info.update(mode="body" if raw else "manifest", git=source_control(root), preflight=None)
    if info["git"] and info["git"]["uncommitted"]:
        importer.notice("源仓有未提交改动，迁入的是当前磁盘输入，不能视为该提交的完整快照。")
    manifest = importer.single(src.name, degree) if raw else importer.manifest(src.name)
    importer.finish(manifest)
    require(info["git"] == source_control(root), "源仓状态在迁移期间发生变化，请重试。")
    require(not any((root / name).is_relative_to(dst) for name in info["inputs"]))
    if apply:
        dst.mkdir()
        git(dst, "init", "--quiet", "--template=", ".")
        repository(dst, empty=True)
        (dst / "figures").mkdir()
        readme = importer.files.pop(Path("README.md"))
        for name, data in importer.files.items():
            target = dst / name
            require(target.is_relative_to(dst))
            target.parent.mkdir(parents=True, exist_ok=True)
            ordinary(target.parent)
            write(target, data)
        result = Check(dst / "manifest.json").result(False)
        info["preflight"] = {key: result[key] for key in ("errors", "warnings")}
        info["preflight"]["issues"] = [{k: item[k] for k in ("file", "line", "code", "level")}
                                      for item in result["issues"]]
        local_pages(dst, importer, readme)
        write(dst / "MIGRATION.json", encode(info))
    return dict(info, ok=True, written=apply)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--source", required=True)
    cli.add_argument("--dest", required=True)
    cli.add_argument("--degree", choices=DEGREES, help="仅单篇 Markdown 迁移必填。分章工程沿用源配置。" + DEGREE_HELP)
    cli.add_argument("--write", action="store_true")
    cli.add_argument("--json", action="store_true")
    args = cli.parse_args(argv)
    try:
        result = migrate(args.source, args.dest, args.write, degree=args.degree)
    except Refusal as exc:
        result = dict(ok=False, error=str(exc))
    except BAD:
        result = dict(ok=False, error="请检查授权范围、清单、正文一级标题、输入或目标路径。请保留原稿及可能的部分输出。")
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif not result["ok"]:
        print(result["error"])
    else:
        print("已写入新工程" if result["written"] else "只读预览，未运行目标预检",
              "模板", result["degree"], "正文章节", result["chapters"], "图件", result["images"])
        if result["git"]:
            print("源提交", result["git"]["commit"] or "暂无")
        for note in result["notices"]:
            print(note)
        if result.get("local_pages"):
            print("已生成", "、".join(result["local_pages"].values()))
        if result["preflight"]:
            print("目标预检错误 {errors}，警告 {warnings}。详见 MIGRATION.json。".format(**result["preflight"]))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
