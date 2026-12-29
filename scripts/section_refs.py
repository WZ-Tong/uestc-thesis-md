"""Resolve chapter, section and appendix references, keeping literal prose separate."""
from collections import defaultdict
from hashlib import sha256
import json
import re

from labels import LabelError, NAME, OPAQUE
from overview import parse_overview, _TITLE_NUMBER
from word_numbering import chinese_number


class SectionError(LabelError):
    def __init__(self, source, line, reason):
        self.reason = reason
        super().__init__(source, line, reason)


# Only the known editorial notes are live. Other comments are opaque.
NUM = r'(?:[1-9]\d{0,2}|[A-Z])(?:\.[1-9]\d*){0,3}'
CN = r'[一二三四五六七八九十百零〇]+'
ITEM = '(?:' + NUM + '|' + CN + ')'
JOIN = r'[ \t]*(?:至|到|和|及|与|、|～|~|—|-)[ \t]*(?:第|附录)?'
LITERAL = (r'第[ \t]*' + ITEM + '(?:' + JOIN + ITEM + r')*[ \t]*[章节](?!点|约|能|奏|拍)'
           r'|(?<![A-Za-z0-9.])[1-9]\d{0,2}(?:\.\d+){1,3}[ \t]*节(?!点|约|能|奏|拍)'
           r'|附录[ \t]*[A-Z](?:\.\d+)*(?:' + JOIN + r'[A-Z](?:\.\d+)*)*(?![a-zA-Z0-9])')
EDITOR = re.compile(r'<!--[ \t]*(?:overview[ \t]*:|plan[ \t]*:|素材 |待绘[：:])')
ANCHOR = re.compile(r'<!--[ \t]*anchor:[ \t]*(' + NAME + r')[ \t]*-->')
EXTERNAL = re.compile(r'(?:标准|规范|手册|指南|文献|条款|》|ISO\b|IEC\b|GB(?:/T)?\s*\d)[^。；\n]{0,44}$', re.I)
SCAN = re.compile(
    r'(?P<opaque>^\$\$[^\n]*|\[\^ref-[^\]\n]+\]:[^\n]*|https?://[^\s<>，。；]+|' + OPAQUE + r')'
    r'|(?P<comment><!--(?s:.*?)(?:-->|\Z))'
    r'|(?P<kind>附录|章|节)\{(?:(?P<name>[^{}\n]*)\})?'
    r'|(?P<literal>' + LITERAL + ')', re.M)
OPEN, CLOSE = '\ue000', '\ue001'
MARK = re.compile(OPEN + '(' + NUM + ')' + CLOSE)


def display(number):
    """Return text before, within and after the REF field."""
    if number[0].isalpha():
        return '附录', number, ''
    if '.' in number:
        return '第', number, '节'
    return '第', chinese_number(int(number)), '章'


def kind_of(number):
    return '附录' if number[0].isalpha() else '节' if '.' in number else '章'


def bookmark(number):
    return 'Sec_' + number.replace('.', '_')


def tokens(text, editorial=False):
    """Provide original offsets even for live text inside the supported notes."""
    for m in SCAN.finditer(text):
        if m['opaque']:
            continue
        if m['literal'] and re.match(r'^#{1,6}[ \t]+$', text[text.rfind('\n',0,m.start())+1:m.start()]):
            continue
        if m['comment'] and EDITOR.match(m[0]):
            for offset, token, _ in tokens(m[0][4:-3], True):
                yield m.start()+4+offset, token, True
        elif not m['comment'] or re.match(r'<!--\s*anchor\b', m[0], re.I):
            yield m.start(), m, editorial


class Headings:
    def __init__(self, rows):
        self.names = defaultdict(set)
        self.targets = {}
        self.keys = {}
        self.aliases = {}
        for prefix, source, text in rows:
            lines = text.splitlines()
            entries = parse_overview(text, source)[1]
            by_line = {r['start']: r for r in entries}
            for offset, m, _ in tokens(text):
                if not m['comment']:
                    continue
                line = text.count('\n',0,offset)+1
                match = ANCHOR.fullmatch(lines[line-1].strip())
                if not match or line-1 not in by_line:
                    raise SectionError(source,line,'anchor 须紧跟标题独占一行，使用 <!-- anchor: 稳定键 -->')
                key = match[1]
                if key in self.aliases or re.fullmatch(NUM, key):
                    raise SectionError(source,line,'anchor 重复或与显示号混淆')
                self.aliases[key] = (source,line)
                by_line[line-1]['anchor'] = key
            for row in entries:
                n = row['number']
                line = row['start']
                if not re.fullmatch(NUM, n) or n.split('.')[0] != prefix or n.count('.')+1 != row['level']:
                    if row.get('anchor'):
                        raise SectionError(source,line,'anchor 仅支持本章或附录中的规范编号标题')
                    continue
                name = _TITLE_NUMBER.sub('', row['title']).strip()
                alias = row.get('anchor')
                if not name or n in self.targets:
                    raise SectionError(source,line,'标题缺少名称或显示编号重复')
                self.targets[n] = (source,line)
                self.keys[n] = alias or name
                for k in [name, alias]:
                    if k:
                        self.names[kind_of(n),k].add(n)
        for key,(source,line) in self.aliases.items():
            if any(len(values)>1 for (kind,name),values in self.names.items() if name==key):
                raise SectionError(source,line,'anchor 与其他标题重名，请更换唯一键')

    def resolve(self, token, partial):
        name = token['name']
        if not name or name.strip()!=name:
            return None,'章节标识为空、格式错误或未闭合'
        matches = self.names.get((token['kind'],name),set())
        if not matches:
            return None,None if partial else '章节目标不存在、类型不符或未启用'
        if len(matches)>1:
            return None,'章节标题重名，请给目标标题添加唯一 anchor 并按键引用'
        return next(iter(matches)),None

    def render(self, text, source='', *, partial=False, trace=False):
        pieces, pos = [], 0
        for start,m,note in tokens(text):
            if m['literal']:
                continue
            line = text.count('\n',0,start)+1
            if m['comment']:
                # Keep a blank line for source diagnostics.
                value = ''
            else:
                number,issue = self.resolve(m,partial)
                if issue:
                    raise SectionError(source,line,issue)
                if not number:
                    continue
                before,inner,after = display(number)
                if not note:
                    begin = text.rfind('\n',0,start)+1
                    if re.match(r'#{1,6}\s|\[\^',text[begin:]):
                        raise SectionError(source,line,'标题、脚注和文献定义中不支持章节域')
                    if trace:
                        inner = OPEN + number + CLOSE
                value = before+inner+after
            pieces.extend([text[pos:start],value])
            pos = start + len(m[0])
        return ''.join(pieces)+text[pos:]

    def preview(self, text, *, partial=False):
        for start,m,note in tokens(text):
            if m['comment']:
                continue
            row = dict(line=text.count('\n',0,start)+1, column=start-text.rfind('\n',0,start), editorial=note)
            if m['kind']:
                n,issue = self.resolve(m,partial)
                if issue:
                    yield dict(row,status='error',message=issue)
                elif n:
                    yield dict(row,status='linked',display=''.join(display(n)),number=n)
                else:
                    yield dict(row,status='deferred',message='目标位于当前核对范围外或未定义')
                continue
            raw = re.sub('[ \t]','',m[0])
            row.update(literal=m[0])
            if EXTERNAL.search(text[max(0,start-56):start]):
                yield dict(row,status='external',message='疑似外部条款，保留原文并人工核对')
                continue
            if re.search(JOIN,raw):
                yield dict(row,status='combined',message='并列或范围引用请人工改句，逐个引用完整章节')
                continue
            from overview import _number
            n = _number(raw) if raw.endswith('章') else raw.removeprefix('第')[:-1] if raw.endswith('节') else raw[2:]
            if raw.endswith('节') and '.' not in n:
                n = ''
            key = self.keys.get(n,'')
            if not key:
                yield dict(row,status='unknown',message='未找到对应标题，请核对本稿范围或外部出处')
            elif len(self.names[kind_of(n),key])!=1 or re.search(r'[{}]',key):
                yield dict(row,status='ambiguous',message='请先给目标标题添加唯一 anchor')
            else:
                yield dict(row,status='manual',replacement=kind_of(n)+'{'+key+'}',display=''.join(display(n)))


def visible(text):
    return MARK.sub(lambda m: display(m[1])[1], text)


def finish(text):
    """Make a clean draft and record only the source-marked occurrences."""
    entries, out, pos, length = [], [], 0, 0
    for m in MARK.finditer(text):
        middle = display(m[1])[1]
        chunk = text[pos:m.start()]
        length += len(chunk)
        entries.append([length,m[1]])
        out.extend([chunk,middle])
        length += len(middle)
        pos = m.end()
    out.append(text[pos:])
    return ''.join(out), entries


def load(draft, assembly):
    if not assembly:
        return []
    data = json.loads(assembly.read_text(encoding='utf-8-sig'))
    if data.get('sha256') != sha256(draft.read_bytes()).hexdigest():
        raise ValueError('章节引用装配报告与合稿指纹不符')
    return data.get('section_refs', [])


def restore(text, entries):
    """Recover in-memory tokens only at exact, ordered offsets in this edition."""
    if not isinstance(entries,list) or OPEN in text or CLOSE in text:
        raise ValueError('章节引用映射无效或存在内部保留字符')
    pieces, pos = [], 0
    for row in entries:
        if (not isinstance(row,list) or len(row)!=2 or type(row[0]) is not int
                or not isinstance(row[1],str) or not re.fullmatch(NUM,row[1])):
            raise ValueError('章节引用记录格式无效')
        offset, n = row
        a,b,c = display(n)
        if offset < pos+len(a) or text[offset-len(a):offset+len(b)+len(c)] != a+b+c:
            raise ValueError('章节引用记录与合稿显示值不符')
        pieces.extend([text[pos:offset], OPEN+n+CLOSE])
        pos = offset+len(b)
    return ''.join(pieces)+text[pos:]
