"""Offline checks for this skill's distribution. No project or profile arguments."""
import argparse
from hashlib import sha256
import json
import word_config as wc
from pathlib import Path
import posixpath
import re
import stat
from urllib.parse import unquote

from markdown_paths import DESTINATION, PROTECTED
from word_media import dimensions
from private_export import Refusal, decode, validate_example


ROOT = Path(__file__).resolve().parents[1]
GALLERY = "assets/screenshots/"
PUBLIC_DIRS = {"agents", "assets", "references", "scripts"}
# Only the university originals at these exact paths may be inspected.
TEMPLATE_DIR = "assets/templates/"
ORIGINALS = frozenset({
    "uestc-master-cover.docx", "uestc-professional-master-cover.docx", "uestc-thesis-guidelines-zh.docx",
})
ORIGINAL_PATHS = {TEMPLATE_DIR + n for n in ORIGINALS}
PRIVATE_SUFFIXES = {".doc", ".docx", ".docm", ".dotx", ".dotm", ".pdf", ".pem", ".key", ".pfx"}
PRIVATE_TEXT = re.compile(
    r"(?i)(?:[a-z]:[/\\]+(?:users|documents and settings)[/\\]+|/(?:users|home)/)[\w.-]+[/\\]"
    r"|-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----"
    r"|(?:password|access_token|api_key)['\"]?\s*[:=]\s*['\"]?[\w-]{10,}"
    r"|https?://[^\s/]+:[^\s/]+@"
)
# Match an image before its surrounding link in [![caption](image)](download).
LINK = re.compile(
    r"(?:(?P<image>(?<!\\)!\[[^\]\n]*)?\]\(\s*|^ {0,3}\[(?!\^)[^\]]+\]:\s*)"
    rf"(?P<target>{DESTINATION})(?=[\s)]|$)"
)
HTML_ATTR = re.compile(r"""(?i)<(a|img)\b[^>]*?\s(href|src|id|name)=["']([^"']+)["']""")
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.+)")


def markdown(text):
    """Ignore comments and code examples while retaining source line numbers."""
    def mask(match):
        return ("code" if match["ticks"] else "") + "\n" * match[0].count("\n")

    raw = text.splitlines()
    anchors, links = set(), []
    for line, row in enumerate(re.sub(PROTECTED, mask, text, flags=re.M).splitlines(), 1):
        heading = HEADING.match(row) and HEADING.match(raw[line - 1])
        if heading:
            title = re.sub(r"\s+#+\s*$|<!--.*?-->", "", heading[1]).strip()
            title = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", title)
            slug = re.sub(r"[^\w\s-]", "", title.lower()).replace(" ", "-")
            key, number = slug, 0
            while key in anchors:
                number += 1
                key = f"{slug}-{number}"
            anchors.add(key)
        for match in LINK.finditer(row):
            links.append((line, match["target"].strip("<>"), bool(match["image"])))
        for tag, attr, value in HTML_ATTR.findall(row):
            if attr.lower() in {"id", "name"}:
                anchors.add(value)
            else:
                links.append((line, value, tag.lower() == "img"))
    return anchors, links


def inventory(root, error):
    """Index package-relative names. Never follow filesystem links or read private artifacts."""
    files, dirs = {}, {"."}
    pending = [root]
    while pending:
        folder = pending.pop()
        try:
            children = sorted(folder.iterdir())
        except OSError:
            error(folder.relative_to(root).as_posix(), 1, "io", "无法列出分发目录")
            continue
        for path in children:
            name, suffix = path.name.lower(), path.suffix.lower()
            rel = path.relative_to(root).as_posix()
            if name in {".git", "__pycache__"}:
                continue
            if (name in {"profile.json", ".uestc", ".env"} or name.startswith((".env.", ".work-", "export-"))
                    or (suffix in PRIVATE_SUFFIXES and rel not in ORIGINAL_PATHS)):
                location = folder / ("*" + suffix if suffix in PRIVATE_SUFFIXES else name.split("-")[0])
                error(location.relative_to(root).as_posix(), 1, "private-file",
                      "移出个人档案、凭据、未登记模板或成品文件，未读取内容")
                continue
            try:
                info = path.lstat()
            except OSError:
                error(rel, 1, "io", "无法读取文件属性")
                continue
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                error(rel, 1, "filesystem-link", "分发目录不得包含符号链接或联接")
            elif stat.S_ISDIR(info.st_mode):
                if folder == root and name not in PUBLIC_DIRS:
                    continue
                if folder == root / "assets" and name not in {"starter", "demo", "screenshots", "project", "word", "templates"}:
                    continue
                dirs.add(rel)
                pending.append(path)
            elif stat.S_ISREG(info.st_mode):
                if info.st_nlink > 1:
                    error(rel, 1, "filesystem-link", "请使用独立文件，未读取硬链接")
                else:
                    files[rel] = path
    return files, dirs


def check_originals(files, error):
    # Check the package being audited. Never open a path supplied by metadata.
    index = TEMPLATE_DIR + "metadata.json"
    try:
        entries = decode(files[index].read_bytes())["files"]
        names = [entry["name"] for entry in entries]
        if len(names) != len(ORIGINALS) or set(names) != ORIGINALS:
            raise ValueError
        pins = decode(files["assets/word/template.json"].read_bytes())["template"]["sha256"]
        pro = decode(files["assets/word/professional.json"].read_bytes())["professional"]
        pins = {**pins, pro["cover_file"]: pro["sha256"]}
        if set(pins) != ORIGINALS:
            raise ValueError
    except (OSError, KeyError, ValueError, TypeError, Refusal, RecursionError):
        error(index, 1, "template-index", "核对三份校方原件索引与版式预设中的文件名和指纹")
        return
    for name in sorted(ORIGINALS):
        rel = TEMPLATE_DIR + name
        try:
            path = files[rel]
            if path.stat().st_size > wc.LIMIT or sha256(path.read_bytes()).hexdigest() != pins[name]:
                raise ValueError
        except (KeyError, OSError, ValueError):
            error(rel, 1, "template-original", "缺少校方原件或指纹不匹配，请核对来源和版本")


ENTRY_ROUTES = {
    "agent-start": "status.py", "agent-writing": "review.py", "agent-delivery": "checkpoint.py",
    "query": "query.py", "overview": "overview.py", "migration": "migrate_project.py",
    "getting-started": "project.py", "markdown": "check_sections.py", "figures": "check_figures.py",
    "library": "reference_library.py", "evidence": "check_evidence.py", "maintenance": "check_skill.py",
}


def check_entry(text, links, files, error):
    """Keep runtime details in guides. Check that each task links to its tool on the same row."""
    if len(text.splitlines()) > 40 or len(text) > 1600:
        error("SKILL.md", 1, "entry-size", "入口超过40行或1600字符，将详细步骤移到任务指引")
    if "## 按任务查阅" not in text and not ({"scripts/query.py", "references/query.md"} & files.keys()):
        return
    intro = text.partition("## 按任务查阅")[0]
    if not all(item in intro for item in ("必读", "references/agent-delivery.md#导出与答复",
                                           "hidden_sections", "逐项", "--complete")):
        error("SKILL.md", 1, "delivery-entry", "任务表前须提醒按回执逐项报告隐藏内容并链接交付要求")
    rows = text.splitlines()
    destinations = {link for _, link, _ in links}
    for guide, script in ENTRY_ROUTES.items():
        matches = [rows[n-1] for n, link, _ in links if link.partition("#")[0] == f"references/{guide}.md"
                   and rows[n-1].startswith("|") and f"`{script}`" in rows[n-1]]
        if not matches:
            error("SKILL.md", 1, "entry-route", f"任务表须将 {guide}.md 与 {script} 列在同一行")
        elif guide.startswith("agent-") and not any("必读" in row for row in matches):
            error("SKILL.md", 1, "entry-required", f"请注明何时必读 {guide}.md")
    if "references/agent-writing.md#写稿遇到缺图缺数据或缺文献" not in destinations:
        error("SKILL.md", 1, "placeholder-entry", "入口须直达缺图、数据及文献留位示例")
    for script in sorted(set(re.findall(r"\b([a-z_]+\.py)\b", text))):
        if "scripts/" + script not in files:
            error("SKILL.md", 1, "entry-script", f"入口引用的脚本不存在 {script}")


def check_guide(name, text, error):
    # Read the already-scanned public documentation, never import the package being checked.
    if name == "references/query.md":
        modes = {"overview", "outline", "section", "stats", "figures", "tables",
                 "equations", "citations", "pending"}
        rows = "\n".join(line for line in text.splitlines() if line.startswith("|"))
        if ("scripts/query.py --root" not in text
                or not modes.issubset(re.findall(r"`([a-z]+)(?=[ `])", rows))):
            error(name, 1, "query-guide", "查询指南须包含调用方式和九种查询模式")
    if name == "references/overview.md" and not re.search(r"overview\.py --manifest [^\n]+ --build", text):
        error(name, 1, "overview-guide", "概述指南缺少快照命令")


def check(root):
    errors, docs, images = [], {}, set()
    stats = dict(documents=0, local_links=0, anchors=0, screenshots=0, embedded=0)

    def error(file, line, code, message):
        errors.append(dict(file=file, line=line, code=code, message=message))

    files, dirs = inventory(root, error)
    if "scripts/word_config.py" in files or TEMPLATE_DIR.rstrip("/") in dirs:
        check_originals(files, error)
    for name in ("SKILL.md", "README.md"):
        if name not in files:
            error(name, 1, "entry", "缺少技能入口文件")

    shots = {name for name in files if name.startswith(GALLERY) and name.lower().endswith(".png")}
    if not shots:
        error(GALLERY, 1, "gallery", "未找到可展示的 PNG 截图")
    for name, path in sorted(files.items()):
        try:
            if name in shots:
                try:
                    if min(dimensions(path.read_bytes(), ".png")) <= 0:
                        raise ValueError
                except ValueError:
                    error(name, 1, "png", "检查 PNG 尺寸、区块顺序与校验码，必要时重新截图")
                continue
            if name.startswith(GALLERY):
                error(name, 1, "gallery", "截图目录仅收录 PNG 文件")
                continue
            template = name.startswith("assets/project/") and path.suffix.lower() == ".in"
            if not template and path.suffix.lower() not in {".md", ".yaml", ".yml", ".json", ".svg", ".html", ".py"}:
                continue
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            error(name, 1, "io", "无法读取文件，请检查权限和文本编码")
            continue
        for number, row in enumerate(text.splitlines(), 1):
            if PRIVATE_TEXT.search(unquote(row)):
                error(name, number, "private-text", "移除本机用户目录、凭据或私钥标记")
        if path.suffix.lower() == ".md":
            docs[name] = markdown(text)
            check_guide(name, text, error)
        if name == "SKILL.md":
            check_entry(text, docs[name][1], files, error)
        if name == "references/agent-writing.md" and "scripts/check_project.py" in files:
            if not (re.search(r"(?m)^!\[图\{[^}\n]+\}[^\n]+\]\(\)\n<!-- 待绘：[^\n]+ -->", text)
                    and "> 【待补】" in text and "library.md" in text
                    and re.search(r"scripts/check_project\.py +--manifest\b", text)):
                error(name, 1, "placeholder-guide", "写作指引须包含空图及待绘说明、待补行、题录指引和整稿检查命令")
        if name == "assets/starter/word_config.json":
            try:
                raw = json.loads(text)
                if "preset" in raw:
                    for item in wc.PRESET_FILES:
                        location = "assets/word/" + item
                        if location not in files:
                            error(location, 1, "preset", "缺少 Word 预设文件")
                    if wc.dependencies(raw):
                        raise ValueError
                fields = wc.expand(raw, path.parent)["cover"]
                if not isinstance(fields, dict) or any(fields.values()):
                    error(name, 1, "cover", "起步配置的 cover 字段应全部留空")
            except (ValueError, KeyError, TypeError):
                error(name, 1, "cover", "无法核对起步配置的 cover 字段")

    example, template = "assets/profile.example.json", "assets/word/template.json"
    if template in files or example in files or "scripts/private_export.py" in files:
        try:
            expected = decode(files[template].read_bytes())["template"]["cover_fields"]
            if not isinstance(expected, dict) or expected.get("discipline_en") is not True:
                raise ValueError
            validate_example(decode(files[example].read_bytes()), expected)
        except (OSError, ValueError, KeyError, TypeError, Refusal, RecursionError):
            error(example, 1, "profile-example", "请核对英文专业必填项、虚构题名及模板封面字段顺序，每个值均须以【示例】开头并填写内容")

    for name, (_, links) in docs.items():
        for line, target, image in links:
            if re.match(r"(?i)^(?:https?://|mailto:)", target):
                continue
            stats["local_links"] += 1
            addr, _, anchor = target.partition("#")
            anchor = unquote(anchor)
            path = unquote(addr.partition("?")[0])
            dest = posixpath.normpath(posixpath.join(posixpath.dirname(name), path)) if path else name
            if (path.startswith("/") or "\\" in path or ":" in path or "\0" in path
                    or dest == ".." or dest.startswith("../")):
                error(name, line, "unsafe-link", "链接须使用技能目录内的相对路径")
            elif dest not in files and (image or dest not in dirs):
                error(name, line, "missing-link", "找不到本地目标，请检查路径及大小写")
            else:
                if image and name == "README.md":
                    images.add(dest)
                if anchor:
                    stats["anchors"] += 1
                    if dest not in docs or anchor not in docs[dest][0]:
                        error(name, line, "anchor", "核对目标标题或显式锚点")
    for name in sorted(shots - images):
        error(name, 1, "unlisted", "请在首页以内嵌图片展示，或移出截图目录")
    stats.update(documents=len(docs), screenshots=len(shots), embedded=len(shots & images))
    return dict(ok=not errors, stats=stats, errors=errors)


def main(argv=None):
    parser = argparse.ArgumentParser(description="只读检查技能分发目录中的文档、截图与隐私风险")
    parser.add_argument("--json", action="store_true", help="向标准输出写入 JSON")
    args = parser.parse_args(argv)
    report = check(ROOT)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for item in report["errors"]:
            print("{file}:{line} [{code}] {message}".format(**item))
        print("文档 {documents}，本地链接 {local_links}，锚点引用 {anchors}，"
              "首页截图 {embedded}/{screenshots}".format(**report["stats"]),
              f"问题 {len(report['errors'])}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
