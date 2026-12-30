"""Word原生参考文献尾注。稳定键与Word序号分离，NOTEREF按首引取号，链接定位尾注条目。"""
import re
from xml.etree import ElementTree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
SPACE = '{http://www.w3.org/XML/1998/namespace}space'
SLUG = r'[A-Za-z\u3400-\u9fff][A-Za-z0-9_\u3400-\u9fff-]*'
IDENTIFIER = r'(?:'+SLUG+r'|[0-9]+)'
LABEL = r'ref-'+IDENTIFIER
CITATIONS = r'(?:\[\^'+LABEL+r'\])+'
KEY = r'\[\^('+LABEL+r')\]'
DEF = re.compile('^'+KEY+r':\s+(.+)$')


def add(parent, tag, **attrs):
    return ET.SubElement(parent, W+tag, {W+k: str(v) for k, v in attrs.items()})


def put(run, s, tag='t'):
    t = add(run, tag)
    if s != s.strip():
        t.set(SPACE, 'preserve')
    t.text = s


def mark_run(p):
    r = add(p, 'r')
    rp = add(r, 'rPr')
    add(rp, 'rStyle', val='EndnoteReference')
    add(rp, 'vertAlign', val='superscript')
    return r


def repeat(p, n):
    # NOTEREF 必须从正文首引取号。导航单独指向尾注，避免域的 \h 回跳首引。
    p = add(p, 'hyperlink', anchor=f'_BibNote{n}', history=1)
    add(mark_run(p), 'fldChar', fldCharType='begin')
    put(mark_run(p), rf' NOTEREF _RefNote{n} \f \* MERGEFORMAT ', 'instrText')
    add(mark_run(p), 'fldChar', fldCharType='separate')
    put(mark_run(p), str(n))
    add(mark_run(p), 'fldChar', fldCharType='end')


class Notes:
    """只允许单行定义。附录可再次引用，新增首引需先在正文介绍。"""
    def __init__(self, md, config):
        labels = config['sections']
        self.typography = config['typography']
        chapter = re.compile(labels['chapter_pattern'])
        self.defs, self.mapping, self.seen = {}, {}, set()
        self.groups, self.emitted, self.uncompressed = [], [], []
        in_refs = after_refs = in_body = fenced = False
        for i, raw in enumerate(md.splitlines(), 1):
            line = raw.strip()
            if line.startswith(chr(96)*3):
                fenced=not fenced
                continue
            if fenced:
                continue
            if line == '# '+labels['references']:
                in_refs = True
                continue
            if line.startswith('# '):
                if in_refs:
                    in_refs, after_refs = False, True
                if chapter.match(line[2:]):
                    in_body = True
            if not line:
                continue
            m = DEF.fullmatch(line)
            if m:
                key, item = m.groups()
                if not in_refs or key in self.defs or (key[4:].isdecimal() and int(key[4:]) < 1) or not item.strip():
                    raise ValueError(f'第{i}行尾注定义位置、键值或重复有误 {key}')
                self.defs[key] = item.strip()
                continue
            if in_refs:
                raise ValueError(f'第{i}行参考文献区域只接受独立单行定义')
            line=re.sub(r'\x60[^\x60]+\x60|\$[^$]+\$', '', line)
            if '[^ref-' not in line:
                continue
            if not in_body or line.startswith('#') or '[^ref-' in re.sub(CITATIONS, '', line):
                raise ValueError(f'第{i}行引用标记位置或语法有误')
            for group in re.findall(CITATIONS, line):
                self.groups.append(group)
                keys = re.findall(KEY, group)
                if len(set(keys)) != len(keys):
                    raise ValueError(f'第{i}行单处引用含重复项 {group}')
                for key in keys:
                    if after_refs and key not in self.mapping:
                        raise ValueError(f'第{i}行 {key} 首次出现在参考文献之后，请先在正文引入')
                    self.mapping.setdefault(key, len(self.mapping)+1)
        if not self.mapping or self.mapping.keys() != self.defs.keys():
            diff = sorted(self.mapping.keys() ^ self.defs.keys())
            raise ValueError(f'文献与引用非一一对应，未引用或未定义 {diff}')
        if len(self.mapping) > 32767:
            raise ValueError('尾注数超出Word支持范围')

    def cite(self, p, whole_token):
        self.emitted.append(whole_token)
        keys = re.findall(KEY, whole_token)
        nums = sorted(self.mapping[k] for k in keys)
        put(mark_run(p), '[')
        a = 0
        while a < len(nums):
            b = a
            while b+1 < len(nums) and nums[b+1] == nums[b]+1:
                b += 1
            if a:
                put(mark_run(p), ', ')
            # 中间号若含首引，不能隐藏真实尾注锚点，否则Word可能跳过条目。
            expand = any(n not in self.seen for n in nums[a+1:b])
            if expand:
                self.uncompressed.append(nums[a:b+1])
            for j in range(a, b+1):
                if a < j < b and not expand:
                    continue
                if j != a:
                    put(mark_run(p), ', ' if expand else '-')
                n = nums[j]
                if n in self.seen:
                    repeat(p, n)
                else:
                    if n != len(self.seen)+1:
                        raise ValueError('尾注首引顺序与Markdown不一致')
                    self.seen.add(n)
                    add(p, 'bookmarkStart', id=500000+n, name=f'_RefNote{n}')
                    link = add(p, 'hyperlink', anchor=f'_BibNote{n}', history=1)
                    add(mark_run(link), 'endnoteReference', id=n)
                    add(p, 'bookmarkEnd', id=500000+n)
            a = b+1
        put(mark_run(p), ']')

    def styles(self, styles):
        opts = self.typography['endnotes']
        western, eastern = self.typography['latin'],self.typography['east_asia']
        hanging = opts['hanging_twips']
        style = add(styles, 'style', type='character', styleId='EndnoteReference')
        add(style, 'name', val='endnote reference')
        rp = add(style, 'rPr')
        add(rp, 'rFonts', ascii=western, hAnsi=western, eastAsia=eastern)
        add(rp, 'vertAlign', val='superscript')
        style = add(styles, 'style', type='paragraph', styleId='EndnoteText')
        add(style, 'name', val='endnote text')
        # 独立段落样式，避免继承Normal的首行缩进。
        pp = add(style, 'pPr')
        add(pp, 'keepLines')
        add(add(pp, 'tabs'), 'tab', val='left', pos=hanging)
        add(pp, 'snapToGrid', val=0)
        add(pp, 'spacing', before=0, after=0, line=opts['line_twips'], lineRule=opts['line_rule'])
        add(pp, 'ind', left=hanging, hanging=hanging)
        add(pp, 'jc', val='both')
        rp = add(style, 'rPr')
        add(rp, 'rFonts', ascii=western, hAnsi=western, eastAsia=eastern)
        add(rp, 'sz', val=opts['half_pt'])
        add(rp, 'szCs', val=opts['half_pt'])
        add(rp, 'vertAlign', val='baseline')

    @staticmethod
    def settings(settings):
        ep = add(settings, 'endnotePr')
        add(ep, 'pos', val='sectEnd')
        add(ep, 'numFmt', val='decimal')
        add(ep, 'numStart', val=1)
        add(ep, 'numRestart', val='continuous')
        for n in [-1, 0]:
            add(ep, 'endnote', id=n)

    @staticmethod
    def section(sectPr, is_before_bibliography):
        # CT_SectPr中endnotePr位于footnotePr之后、type之前，noEndnote位于cols之后。
        i = sum(c.tag in {W+'headerReference', W+'footerReference', W+'footnotePr'} for c in sectPr)
        ep = ET.Element(W+'endnotePr')
        add(ep, 'numFmt', val='decimal')
        sectPr.insert(i, ep)
        if is_before_bibliography:
            add(sectPr, 'noEndnote')

    def xml(self):
        if self.emitted != self.groups or len(self.seen) != len(self.mapping):
            raise ValueError('存在未输出、重复或顺序与源稿不符的尾注组')
        doc = ET.Element(W+'endnotes')
        # 参考文献已单独成节，无需页底尾注横线和跨页续线。
        for n, kind in [(-1, 'separator'), (0, 'continuationSeparator')]:
            p = add(add(doc, 'endnote', id=n, type=kind), 'p')
            pp = add(p, 'pPr')
            add(pp, 'spacing', before=0, after=0, line=1, lineRule='exact')
            add(pp, 'ind', firstLine=0, firstLineChars=0)
        for key, n in self.mapping.items():
            p = add(add(doc, 'endnote', id=n), 'p')
            add(add(p, 'pPr'), 'pStyle', val='EndnoteText')
            add(p, 'bookmarkStart', id=600000+n, name=f'_BibNote{n}')
            put(add(p, 'r'), '[')
            r = add(p, 'r')
            add(add(r, 'rPr'), 'vertAlign', val='baseline')
            add(r, 'endnoteRef')
            put(add(p, 'r'), ']')
            add(p, 'bookmarkEnd', id=600000+n)
            add(add(p, 'r'), 'tab')
            put(add(p, 'r'), self.defs[key])
        return ET.tostring(doc, encoding='utf-8', xml_declaration=True)
