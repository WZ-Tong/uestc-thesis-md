"""Word SEQ numbering. The manuscript IDs are checked against reading order before export."""
from __future__ import annotations
from collections import Counter
from contextlib import nullcontext
import re

from word_parts import field, text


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


class Numbering:
    def __init__(self, config):
        self.cfg = cfg = config["numbering"]
        self.main = re.compile(config["sections"]["chapter_pattern"])
        self.appendix = re.compile(config["sections"]["appendix_pattern"])
        self.level_seq = {level: cfg["level_prefix"]+str(level) for level in range(2, 5)}
        ids = [cfg["chapter"], cfg["appendix"], *self.level_seq.values(), *cfg["captions"].values()]
        if (len({item.casefold() for item in ids}) != len(ids)
            or any(not re.fullmatch(r"[^\W\d_]\w{0,39}", item) for item in ids)):
            raise ValueError("SEQ标识符必须唯一、以字母或汉字开头且不超过40字符")
        if cfg["chapter_format"] != "CHINESENUM3" or self.main.groups != 1 or self.appendix.groups != 1:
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
                self.current_format, self.heading_format = "ARABIC", self.cfg["chapter_format"]
                allowed = (self.key, self.display)
            else:
                if n > 26:
                    raise ValueError("附录字母超出A至Z")
                self.key = self.display = chr(64+n)
                self.current_format = self.heading_format = "ALPHABETIC"
                allowed = (self.key,)
            if match[1] not in allowed:
                raise ValueError(f"标题序号与位置不符，期望{self.display}，实际为{title}")
            self.parts = [self.key]
            self.spans = match.span(1)
            self.title = title[:self.spans[0]] + self.display + title[self.spans[1]:]
            self.seq = self.cfg[kind]
            return self.title
        return title

    def current(self, p):
        if not self.scope:
            raise ValueError("题注须位于有序的章或附录中")
        field(p, rf"SEQ {self.seq} \c \* {self.current_format}", self.key)
        self.counts["current"] += 1

    def heading(self, p, title, level, mark=None):
        if not self.scope:
            text(p, title)
            return
        if level == 1:
            start, unused = self.spans
            text(p, title[:start])
            with mark(self.key) if mark else nullcontext():
                field(p, rf"SEQ {self.seq} \* {self.heading_format}", self.display)
            text(p, title[start + len(self.display):])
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
            self.current(p)
            for depth in range(2, level+1):
                text(p, ".")
                switch = r"\c" if depth < level else rf"\s {depth-1}"
                field(p, rf"SEQ {self.level_seq[depth]} {switch} \* ARABIC", self.parts[depth-1])
        text(p, title[len(expected):])
        self.counts["level"+str(level)] += 1

    def caption(self, p, kind, index):
        self.current(p)
        text(p, "-")
        seq = self.cfg["captions"][kind]
        field(p, rf"SEQ {seq} \s 1 \* ARABIC", index)
        self.counts["caption_"+kind] += 1

    def header(self, p, title):
        if self.main.match(title) or self.appendix.match(title):
            field(p, "STYLEREF 1", title)
            self.counts["headers"] += 1
        else:
            text(p, title)
