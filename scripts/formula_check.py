"""Validate mathematical notation in source Markdown without creating documents."""
import re
from xml.etree import ElementTree as ET

from labels import NAME, NUMBER
from markdown_paths import TOKENS
from word_parts import M, W, OmmlParser


# Leave a non-whitespace token for inline code, links and escaped currency.
# This keeps delimiters separated and distinguishes a paragraph from a display.
OTHER = '\ufffc'
DEFAULT = {'toc': '目录', 'figure_list': '图目录', 'table_list': '表目录', 'references': '参考文献'}
PATH = re.compile(
    r'(?:https?://|ftp://|www\.|file:/+|[A-Za-z]:[\\/]|\\\\[a-zA-Z0-9_.-]+\\'
    r'|(?<![\w.])(?:\.{1,2}|~)?/|(?<![\w.])(?:[\w.-]+/)+(?=[^/\s，。；]*\.[a-zA-Z]))'
    r'[^\s<>"，。！？、；：）》】|]*', re.I)
REL = re.compile(r'[=＝≈≠≤≥≦≧≃≅]')
COMMAND = re.compile(r'(?<!\\)\\(?:[A-Za-z]+|[()[\]])')
TAG = re.compile(r'\\tag\s*(?![a-zA-Z])')
DISPLAY = re.compile(r'\\tag\{(?:'+NUMBER+r'|(?![0-9]+-[0-9]+\})'+NAME+r')\}\s*$')
DEFINITION = re.compile(r'^\[(?:\d+|\^[^\]]+)\]:?\s')
BLOCK_HELP = r'独立公式须单独一行，分章写作 $$ a=b \tag{结果} $$，合稿使用数字编号'
INLINE_HELP = '行内公式请把两端和关系符一起放入 $...$，如 $a=b$'


def _visible(text):
    """Hide comments/code and Markdown destinations without changing line numbers."""
    parts = []
    start = 0
    for match in TOKENS.finditer(text):
        if match['target'] or match['ref']:
            begin, end = match.span('target' if match['target'] else 'ref')
        else:
            begin, end = match.span()
        parts.append(text[start:begin])
        if not match[0].startswith('<!--'):
            parts.append(OTHER)
        parts.append('\n' * text.count('\n', begin, end))
        start = end
    return ''.join(parts) + text[start:]


def _valid(expr):
    try:
        xml = OmmlParser(expr).parse()
        root = ET.fromstring(f'<m:oMath xmlns:m="{M}" xmlns:w="{W}">{xml}</m:oMath>')
    except (ValueError, IndexError, ET.ParseError, RecursionError):
        return False
    # The parser allows an absent final argument, e.g. a fraction without a denominator.
    for el in root.iter():
        if el.tag.rsplit('}', 1)[-1] in ('oMath', 'num', 'den', 'sub', 'sup', 'e'):
            if not ''.join(el.itertext()).strip():
                return False
    return True


def _dollars(line):
    for match in re.finditer(r'(\\*)(\$+)', line):
        # An odd backslash escapes the first dollar only.
        a = match.start(2) + len(match[1]) % 2
        if a < match.end():
            yield a, match.end()


def _paths(line):
    # Never mask TeX inside math: a cases row separator may look like a UNC path.
    if line.startswith('$$'):
        return line
    parts = []
    end = 0
    for match in PATH.finditer(line):
        before = line[end:match.start()]
        if sum(b-a for a,b in _dollars(before)) % 2:
            continue
        parts.extend((before, OTHER))
        end = match.end()
    return ''.join(parts) + line[end:]


def _line(line, table=False):
    marks = list(_dollars(line))
    if any(b-a != 1 for a,b in marks):
        if len(marks) != 2 or marks != [(0,2), (len(line)-2,len(line))] or table:
            return 'math-display', BLOCK_HELP
        body = line[2:-2]
        tag = DISPLAY.search(body)
        if not tag or len(TAG.findall(body)) != 1:
            return 'math-tag', BLOCK_HELP
        expr = body[:tag.start()].strip()
        if not expr or not _valid(expr):
            return 'math-expression', '独立公式为空或语法不受支持，请检查命令、参数与花括号'
        return None
    if len(marks) % 2:
        return 'math-delimiter', r'行内公式须在同一行成对使用 $，普通美元符号写作 \$'
    prose = []
    start = 0
    for (a,_), (b,end) in zip(marks[::2],marks[1::2]):
        expr = line[a+1:b].strip()
        if TAG.search(expr):
            return 'math-inline-tag', '行内公式不能使用编号。' + BLOCK_HELP
        if not expr or not _valid(expr):
            return 'math-expression', '行内公式为空或语法不受支持，请检查命令、参数与花括号'
        if not table and a == 0 and end == len(line):
            return 'math-standalone', BLOCK_HELP
        prose.extend((line[start:a], OTHER))
        start = end
    prose = ''.join(prose) + line[start:]
    if REL.search(prose):
        return 'math-bare', INLINE_HELP
    if COMMAND.search(prose):
        return 'math-command', '正文中的 LaTeX 命令请放入 $...$，代码示例请用反引号'
    return None


def issues(text, labels=None):
    """Yield (one-based original line, stable code, repair hint), never source text."""
    skip = {(labels or {}).get(k, v) for k, v in DEFAULT.items()}
    ignored = False
    for number, raw in enumerate(_visible(text).splitlines(), 1):
        line = raw.strip()
        if line.startswith('# '):
            ignored = line[2:].strip() in skip
        if not line or ignored or line.startswith('#') or DEFINITION.match(line):
            continue
        line = _paths(line)
        table = line.startswith('|') and line.endswith('|')
        for part in (re.split(r'(?<!\\)\|', line) if table else [line]):
            error = _line(part.strip(), table)
            if error:
                yield number, *error
                break


def validate(text, source='', labels=None):
    """Stop at the first issue. Only the caller-supplied source label is displayed."""
    for line, code, message in issues(text, labels):
        raise ValueError(f'{source} 第{line}行 [{code}] {message}'.lstrip())
