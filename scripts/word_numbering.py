"""Native Word outline numbering and chapter-relative captions. The manuscript IDs are checked against reading order before export."""
from __future__ import annotations
from collections import Counter
from contextlib import nullcontext
import re

from word_parts import WQ, XML_SPACE, ET, child, field, field_end, text


def chinese_number(number):
    """Cache the ordinary Chinese rendering used in chapter titles, without financial numerals."""
    if not 1 <= number < 1000:
        raise ValueError("中文章号支持1至999")
    digits = "零一二三四五六七八九"
    h, rest = divmod(number, 100)
    t, u = divmod(rest, 10)
    return ((digits[h] + "百" if h else "") +
            ("零" if h and not t and u else "") +
            ((digits[t] if h or t != 1 else "") + "十" if t else "") +
            (digits[u] if u else ""))


def outline(with_appendices):
    root = ET.Element(WQ+"numbering")
    lists = (1, 2) if with_appendices else (1,)
    for n in lists:
        abstract = child(root, "abstractNum", abstractNumId=n)
        child(abstract, "multiLevelType", val="multilevel")
        for level in range(4):
            spec = child(abstract, "lvl", ilvl=level)
            child(spec, "start", val=1)
            fmt = "chineseCountingThousand" if n == 1 else "upperLetter"
            child(spec, "numFmt", val="decimal" if level else fmt)
            if n == 1:
                child(spec, "pStyle", val=f"Heading{level+1}")
                if level:
                    child(spec, "isLgl")
            child(spec, "suff", val="space")
            label = "第%1章" if n == 1 else "附录%1"
            if level:
                label = ".".join(f"%{i+1}" for i in range(level+1))
            child(spec, "lvlText", val=label)
            child(spec, "lvlJc", val="left")
    for n in lists:
        child(child(root, "num", numId=n), "abstractNumId", val=n)
    return root


def chapter_field(p, number, total):
    r"""Word returns 一 even with STYLEREF 1 \s \* ARABIC. Convert the live label.
    Keep nesting bounded and cache only the displayed outer result. Adjacent
    groups are mutually exclusive. No SEQ state or hidden counter is involved.
    """
    def instruction(value):
        node = child(child(p, "r"), "instrText")
        node.set(XML_SPACE, "preserve")
        node.text = value

    for first in range(1, max(total, 10)+1, 10):
        last = min(first+9, max(total, 10))
        for i in range(first, last+1):
            child(child(p, "r"), "fldChar", fldCharType="begin")
            instruction(" IF ")
            field(p, r"STYLEREF 1 \s", "")
            instruction(f' = "{chinese_number(i)}" "{i}" ' + ('"" ' if i == last else ''))
        for i in range(last, first-1, -1):
            child(child(p, "r"), "fldChar", fldCharType="separate")
            if i == first and first <= number <= last:
                text(p, str(number))
            field_end(p)


class Numbering:
    def __init__(self, config, sections=()):
        self.cfg = cfg = config["numbering"]
        self.main = re.compile(config["sections"]["chapter_pattern"])
        self.appendix = re.compile(config["sections"]["appendix_pattern"])
        self.total = sum(bool(self.main.match(title)) for title, _ in sections)
        ids = list(cfg["captions"].values())
        if (len({item.casefold() for item in ids}) != len(ids)
            or any(not re.fullmatch(r"[^\W\d_]\w{0,39}", item) for item in ids)):
            raise ValueError("SEQ标识符必须唯一、以字母或汉字开头且不超过40字符")
        if self.main.groups != 1 or self.appendix.groups != 1:
            raise ValueError("请核对中文数字格式和章、附录序号捕获组")
        self.counts = Counter()
        self.scope = None
        self.key = None

    def begin(self, title):
        self.scope, self.key = None, None
        self.parts = []
        self.levels = Counter()
        for kind, pattern in (("chapter", self.main), ("appendix", self.appendix)):
            match = pattern.match(title)
            if not match:
                continue
            self.scope = kind
            self.counts[kind] += 1
            n = self.counts[kind]
            if kind == "chapter":
                self.key, self.display = str(n), chinese_number(n)
                allowed = (self.key, self.display)
            else:
                if n > 26:
                    raise ValueError("附录字母超出A至Z")
                self.key = self.display = chr(64+n)
                allowed = (self.key,)
            if match[1] not in allowed:
                raise ValueError(f"标题序号与位置不符，期望{self.display}，实际为{title}")
            self.parts = [self.key]
            return title[:match.start(1)] + self.display + title[match.end(1):]
        return title

    def heading(self, p, title, level, mark=None):
        num = child(p[0], "numPr")
        child(num, "ilvl", val=level-1)
        child(num, "numId", val={"chapter":1, "appendix":2, None:0}[self.scope])
        if not self.scope:
            text(p, title)
            return
        if level == 1:
            pattern = self.main if self.scope == "chapter" else self.appendix
            with mark(self.key) if mark else nullcontext():
                text(p, title[pattern.match(title).end():])
            return
        if level > len(self.parts) + 1:
            raise ValueError("小节标题缺上级 "+title)
        self.levels[level] += 1
        for deeper in range(level+1, 5):
            self.levels[deeper] = 0
        self.parts = self.parts[:level-1] + [str(self.levels[level])]
        expected = ".".join(self.parts)
        if not re.match(re.escape(expected)+r"\s+\S", title):
            raise ValueError(f"小节序号不连续，期望{expected}，实际为{title}")
        with mark(expected) if mark else nullcontext():
            text(p, title[len(expected):].lstrip())
        self.counts["level"+str(level)] += 1

    def caption(self, p, kind, index):
        if self.scope == "chapter":
            chapter_field(p, self.counts["chapter"], self.total)
        elif self.scope == "appendix":
            field(p, r"STYLEREF 1 \s", self.key)
        else:
            raise ValueError("题注须位于有序的章或附录中")
        self.counts["current"] += 1
        text(p, "-")
        seq = self.cfg["captions"][kind]
        field(p, rf"SEQ {seq} \s 1 \* ARABIC", index)
        self.counts["caption_"+kind] += 1

    def header(self, p, title):
        if match := self.main.match(title) or self.appendix.match(title):
            field(p, r"STYLEREF 1 \n", match[0].rstrip())
            text(p, " ")
            field(p, "STYLEREF 1", title[match.end():])
            self.counts["headers"] += 1
        else:
            text(p, title)
