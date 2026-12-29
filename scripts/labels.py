"""Resolve typed chapter labels in memory, before applying the legacy Markdown grammar."""
from collections import Counter
from hashlib import sha256
import json
import re

from markdown_paths import DESTINATION
from panel_schema import NUMBER, PANEL

NAME = r"(?!(?:[0-9]+|[A-Z])-[0-9]+(?:\Z|\}))[A-Za-z0-9_\u3400-\u9fff]+(?:-[A-Za-z0-9_\u3400-\u9fff]+)*"
CAP = re.compile(r"^(?:!\[图|\*\*[图表])(\{[^}\n]*\}|" + NUMBER + r")\s+(.+?)(?:\]\(.*\)|\*\*)$")
TAG = re.compile(r"^\$\$(.*?)\\tag\{([^{}]*)\}\s*\$\$$")
# Code, local or external link destinations, inline math and bibliography previews
# are opaque. Editorial comments are deliberately live, including overview and plan.
OPAQUE = (
    r"^ {0,3}(?P<fence>\x60{3,}|~{3,})[^\n]*\n(?s:.*?)(?:^ {0,3}(?P=fence)[\x60~]*[ \t]*\r?$|\Z)"
    r"|(?P<ticks>\x60+)(?!\x60)(?s:.*?)(?<!\x60)(?P=ticks)(?!\x60)"
    r"|(?<!\$)\$(?!\$)(?:\\.|[^$\n])+\$"
    r"|^<!-- 分章预览文献：由 assemble_md.py 维护 -->(?s:.*)\Z"
    rf"|(?:\]\([ \t]*|^ {{0,3}}\[(?!\^)[^\]\n]+\]:[ \t]*)(?:{DESTINATION})"
)
TOKEN = re.compile(
    r"(?P<keep>" + OPAQUE + r")"
    r"|(?P<marker><!-- (?:素材|分图) F)(?P<fig>\{[^}\n]*\}|" + NUMBER + r")"
    r"|(?P<tag>\\tag)\{(?P<tagname>[^}\n]*)\}"
    r"|(?P<kind>[图表式])\{(?P<key>[^}\n]*)\}"
    r"|\{(?P<bare>[图表式]):(?P<short>[^}\n]*)\}"
    r"|(?P<old>[图表][ \t　]*|式[ \t　]*[（(])(?P<num>" + NUMBER + r")"
    r"|(?P<broken>[图表式]\{|\{[图表式]:|<!-- (?:素材|分图) F\{)",
    re.M,
)
FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})")
SUFFIX = re.compile(r"[（(]([a-z])[）)]")
FOLLOW = re.compile(r"([、至及和与或～~—-])(" + NUMBER + r")")
KINDS = ("chapter", "appendix")


def sections(rows):
    """Yield ordinal prefixes for (kind, source, text) rows, in manifest order."""
    counts = Counter()
    for kind, source, text in rows:
        if kind in KINDS:
            counts[kind] += 1
            n = counts[kind]
            yield str(n) if kind == "chapter" else chr(64+n), source, text


def definitions(text):
    fence = None
    lines = text.splitlines()
    for i, raw in enumerate(lines):
        line = raw.strip()
        if fence:
            if re.fullmatch(re.escape(fence[0]) + "{" + str(len(fence)) + ",}", line):
                fence = None
            continue
        if match := FENCE.match(raw):
            fence = match[1]
        elif match := CAP.fullmatch(line):
            panels = 0
            if line.startswith("**图"):
                while i > panels and PANEL.fullmatch(lines[i-panels-1].strip()):
                    panels += 1
            yield i+1, line[2], match[1], match[2], panels
        elif match := TAG.fullmatch(line):
            key = match[2]
            yield i+1, "式", key if re.fullmatch(NUMBER, key) else "{"+key+"}", match[1], 0


class LabelError(ValueError):
    def __init__(self, source, line, message):
        self.source, self.line, self.message = source, line, message
        super().__init__(f"{source} 第{line}行 {message}")


class Index:
    def __init__(self, chapters):
        self.chapters = chapters = list(chapters)
        self._headings = None
        self.numbers = {}
        self.panels = {}
        self.types = set()
        legacy = {}
        for prefix, source, text in chapters:
            counts = Counter()
            for line, kind, key, title, panels in definitions(text):
                counts[kind] += 1
                if not key.startswith("{"):
                    legacy[kind] = source, line
                    continue
                label = kind + key
                if not re.fullmatch(NAME, key[1:-1]) or re.fullmatch(NUMBER, key[1:-1]):
                    raise LabelError(source, line, "标识格式错误或与数字编号混淆 " + label)
                if label in self.numbers:
                    raise LabelError(source, line, "重复标识 " + label)
                self.numbers[label] = f"{prefix}-{counts[kind]}"
                self.panels[label] = panels
                self.types.add(kind)
        for kind in self.types.intersection(legacy):
            raise LabelError(*legacy[kind], kind + "的题注不能混用数字和稳定标识")

    @property
    def headings(self):
        if self._headings is None:
            from section_refs import Headings
            self._headings = Headings(self.chapters)
        return self._headings

    def render(self, text, source="", *, partial=False, trace=False):
        """Partial scans leave other chapters unresolved. Full scans reject every missing key."""
        def replace(m):
            if m["keep"]:
                return m[0]
            def error(reason):
                raise LabelError(source, text.count("\n", 0, m.start())+1, reason)
            if m["broken"]:
                error("标识未闭合")
            if m["marker"]:
                kind, key = "图", m["fig"]
            elif m["tag"]:
                kind, key = "式", m["tagname"]
                if not re.fullmatch(NUMBER, key):
                    key = "{"+key+"}"
            elif m["num"]:
                kind, key = m["old"][0], m["num"]
            else:
                kind = m["kind"] or m["bare"]
                key = "{" + (m["key"] if m["kind"] else m["short"]) + "}"
            if not key.startswith("{"):
                if kind in self.types:
                    error("请用稳定标识替换手写编号 " + kind + key)
                return m[0]
            label = kind + key
            if label not in self.numbers:
                if partial:
                    return m[0]
                error("未定义标识 " + label)
            number = self.numbers[label]
            if m["tag"]:
                return r"\tag{" + number + "}"
            if m["marker"]:
                return m["marker"] + number
            if FOLLOW.match(text, m.end()):
                error("并列编号也须使用稳定标识")
            if m["bare"]:
                return number
            if kind == "图" and (sub := SUFFIX.match(text, m.end())):
                if ord(sub[1])-96 > self.panels[label]:
                    error("未定义分图 " + label + sub[0])
            return "式（"+number+"）" if kind == "式" else kind + number
        if re.search(r'(?:附录|章|节)\{|<!--\s*anchor\b', text, re.I):
            text = self.headings.render(text, source, partial=partial, trace=trace)
        return TOKEN.sub(replace, text)

    def records(self, records):
        result = {}
        for key, row in records.items():
            if not isinstance(row, dict) or any(not isinstance(v, str) for v in row.values()):
                raise ValueError("素材索引字段须为文本")
            if key.startswith("图{"):
                number = self.render(key, "素材索引")[1:]
            elif "图" in self.types:
                raise ValueError("素材索引须用图的稳定标识 " + key)
            else:
                number = key
            if number in result:
                raise ValueError("素材索引重复 " + key)
            result[number] = {k: self.render(v, key) for k,v in row.items()}
        return result


def local(text, source, prefix=None):
    """Single chapter mode never opens another file."""
    if prefix is None:
        from overview import _number
        prefix = _number(text.lstrip().split("\n", 1)[0].removeprefix("# ")) or "1"
    return Index([(prefix, source, text)]).render(text, source, partial=True)


def widths(values, mapping, include):
    result = {}
    for key, value in values.items():
        if key.startswith("表{"):
            if key not in mapping:
                if not include:
                    continue
                raise ValueError("表格列宽引用未定义标识 " + key)
            key = "表"+mapping[key]
        elif re.fullmatch("表"+NUMBER, key) and any(k.startswith("表{") for k in mapping):
            raise ValueError("表格列宽须用稳定标识 " + key)
        if key in result:
            raise ValueError("表格列宽重复 " + key)
        result[key] = value
    return result


def bind_widths(cfg, draft, assembly):
    if not any(k.startswith("表{") for k in cfg.get("column_widths", {})):
        return
    if not assembly:
        raise ValueError("稳定列宽须通过 export_editions.py 导出，或传 --assembly 指定本版装配报告")
    info = json.loads(assembly.read_text(encoding="utf-8-sig"))
    if info["sha256"] != sha256(draft.read_bytes()).hexdigest():
        raise ValueError("列宽映射与合稿指纹不符")
    cfg["column_widths"] = widths(cfg["column_widths"], info["label_numbers"], info["include_appendices"])


def require_resolved(text, source):
    from section_refs import tokens, SectionError
    for pos, token, _ in tokens(text):
        if token["kind"]:
            raise SectionError(source,text.count("\n",0,pos)+1,"章节目标不存在、类型不符或未启用")
    for m in TOKEN.finditer(text):
        if m["kind"] or m["bare"] or m["broken"]:
            raise LabelError(source, text.count("\n", 0, m.start())+1, "未定义标识 " + m[0])
