"""Resolve opt-in title filenames without consulting Git or the user's home directory."""
from pathlib import Path
import re

from word_parts import physical_path


TOKEN = "{title}"


class TitleError(ValueError):
    """Keep diagnostics independent of potentially private titles."""

    def __init__(self):
        super().__init__("请核对题名文件首行和 DOCX 文件名。{title} 仅可用于文件名，"
                         "题名不可用、路径不安全或文件名过长时，请改用固定路径，如 build/thesis.docx。")


def read_title(path):
    try:
        source = physical_path(path)
        if source.is_file() and source.stat().st_nlink == 1:
            with source.open(encoding="utf-8-sig") as f:
                first = f.readline().rstrip("\r\n")
            if first.startswith("# "):
                return first[2:].strip()
    except (OSError, ValueError):
        pass
    raise TitleError()


def safe_relative(value):
    for part in value.split("/"):
        if (not part or part.rstrip(". ") != part or re.search(r'[\\:*?"<>|\x00-\x1f]', part)
                or part.casefold() in (".git", ".uestc", "profile.json")
                or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]",
                                part.split(".", 1)[0].rstrip(), re.I)):
            raise TitleError()
    return value


def docx_name(pattern, *, title=None, root=None, source=None):
    """Expand only an explicit token in a relative .docx basename. Keep literal paths unchanged."""
    if not isinstance(pattern, str) or TOKEN not in pattern:
        return pattern
    name = safe_relative(pattern).split("/")[-1]
    if (not name.lower().endswith(".docx") or pattern.count(TOKEN) != 1 or TOKEN not in name
            or "{" in pattern.replace(TOKEN, "") or "}" in pattern.replace(TOKEN, "")):
        raise TitleError()
    if title is None:
        if root is None or not isinstance(source, str) or not source.lower().endswith(".md"):
            raise TitleError()
        title = read_title(root / safe_relative(source))
    if not isinstance(title, str) or re.search(r"[\x00-\x1f\x7f]", title):
        raise TitleError()
    text = re.sub(r'[\\/:*?"<>|{}]+', "_", title).strip(" .")
    if not text.strip("_ ."):
        raise TitleError()
    value = safe_relative(pattern.replace(TOKEN, text))
    try:
        if len(Path(value).name.encode("utf8")) > 255:
            raise TitleError()
        if root is not None:
            physical_path(root / value)
    except (OSError, ValueError):
        raise TitleError() from None
    return value


def from_draft(root, paths, draft=None):
    """Only standalone commands use the merged draft to resolve a default output name."""
    value = paths["docx"]
    if TOKEN not in value:
        return root / value
    title = read_title(draft or root / safe_relative(paths["draft"]))
    return root / docx_name(value, title=title, root=root)
