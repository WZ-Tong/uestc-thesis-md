"""Rebase local Markdown destinations between manuscript and export files."""
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from word_media import image_path


PROTECTED = (
    r"^ {0,3}(?P<fence>`{3,}|~{3,})[^\n]*\n(?s:.*?)(?:^ {0,3}(?P=fence)[`~]*[ \t]*$|\Z)"
    r"|(?s:<!--.*?-->)|(?P<ticks>`+)(?!`)(?s:.*?)(?<!`)(?P=ticks)(?!`)"
)
DESTINATION = r"<[^<>\n]+>|(?:\\[()]|[^\s()<>]|\([^\s()]*\))+"
TOKENS = re.compile(
    PROTECTED
    + r"|(?P<inline>(?<!\\)(?P<image>!)?\[[^\]\n]*\]\([ \t]*)"
    + rf"(?P<target>{DESTINATION})(?=[ \t\)])"
    + r"|(?P<definition>^ {0,3}\[(?!\^)[^\]\n]+\]:[ \t]*)"
    + rf"(?P<ref>{DESTINATION})",
    re.M,
)


def source_base(manifest, source):
    """All relative destinations start at the Markdown file that declares them."""
    if manifest.get("source_link_base", "source") != "source":
        raise ValueError("分章内的相对链接须以当前文件为基准，source_link_base 只允许 source")
    return source.parent


def rebase(text, origin, destination, image_root):
    """Move standard local link destinations. Leave code, URLs and fragments intact."""
    origin, destination, image_root = map(Path, (origin, destination, image_root))
    if origin == destination:
        return text

    def replace(match):
        token = match["target"] or match["ref"]
        if not token:
            return match[0]
        angled = token.startswith("<")
        addr = token[1:-1] if angled else token
        # Preserve destination spelling, including escapes, titles, queries and fragments.
        if addr.startswith(("/", "#", "?")) or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", addr):
            return match[0]
        suffix_at = re.search(r"[?#]", addr)
        path = addr[:suffix_at.start()] if suffix_at else addr
        suffix = addr[len(path):]
        if match["image"]:
            tail = re.sub(r"^(?:\.\./|\./)+", "", path)
            image_path(None, tail)
            if suffix:
                raise ValueError("图片路径不能带查询或片段 " + addr)
        absolute = Path(os.path.abspath(origin / path))
        if match["image"]:
            if not absolute.is_relative_to(image_root):
                raise ValueError("图片路径越过合稿目录 " + addr)
            # Validate the full route below the trusted image root, including junctions.
            image_path(image_root, absolute.relative_to(image_root).as_posix())
        moved = Path(os.path.relpath(absolute, destination)).as_posix()
        if path.endswith("/") and moved != ".":
            moved += "/"
        moved += suffix
        return (match["inline"] or match["definition"]) + (f"<{moved}>" if angled else moved)

    return TOKENS.sub(replace, text)
