"""Panel grammar shared by Markdown assembly and OOXML export. No image I/O."""
from dataclasses import dataclass
import re

NUMBER=r'(?:[1-9][0-9]*|[A-Z])-[1-9][0-9]*'
START=re.compile(r'<!-- 分图 F('+NUMBER+r') (rows|cols)=([0-9,\/]+)(?: widths=([0-9,]+))? -->')
PANEL=re.compile(r'!\[((?:（[a-z]）|\([a-z]\))[^\]]+)\]\(([^()]*)\)')
CAPTION=re.compile(r'\*\*图('+NUMBER+r')\s+([^*|]+)\*\*')
PANEL_TABLE='Panels F'

@dataclass(frozen=True)
class Group:
    number: str
    title: str
    layout: str
    panels: tuple  # (subtitle, relative path)
    rows: tuple    # rows of (width weight, indices in cell)
    stop: int

def numbers(s):
    if not re.fullmatch(r'[1-9]\d{0,2}(?:,[1-9]\d{0,2}){0,2}',s):
        raise ValueError('每行须为一至三项正整数 '+s)
    return list(map(int,s.split(',')))

def group(lines,start,*,source_paths=False):
    raw=lines[start].strip()
    m=START.fullmatch(raw)
    if not m:
        if re.match(r'<!--\s*分图',raw):
            raise ValueError('分图布局标记有误 '+raw)
        return None
    key,mode,spec,weights=m.groups()
    rows=[]
    n=0
    if mode=='rows':
        if weights: raise ValueError('rows 在行内指定相对宽度 F'+key)
        for line in spec.split('/'):
            widths=numbers(line)
            rows.append(tuple((w,(n+i,)) for i,w in enumerate(widths)))
            n+=len(widths)
    else:
        counts=numbers(spec)
        widths=numbers(weights) if weights else [1]*len(counts)
        if len(counts)!=len(widths): raise ValueError('列宽和列数不符 F'+key)
        cells=[]
        for count,w in zip(counts,widths):
            cells.append((w,tuple(range(n,n+count))))
            n+=count
        rows.append(tuple(cells))
    if not 2<=n<=26 or start+n+1>=len(lines):
        raise ValueError('分图总数须为2至26且有对应图片与父题 F'+key)
    panels=[]; used=set()
    for i in range(n):
        row=lines[start+1+i].strip()
        sub=PANEL.fullmatch(row)
        letter=chr(97+i)
        if not sub or sub[1][1]!=letter or not sub[1][3:].strip() or '|' in sub[1]:
            raise ValueError(f'F{key} 应提供连续分题（{letter}） {row[:60]}')
        addr=sub[2].strip()
        if addr:
            from word_media import image_path
            image_path(None,re.sub(r'^(?:\.\./|\./)+','',addr) if source_paths else addr)
            if addr.casefold() in used: raise ValueError('组内图片地址重复 F'+key)
            used.add(addr.casefold())
        panels.append((sub[1].strip(),addr))
    title=CAPTION.fullmatch(lines[start+n+1].strip())
    if not title or key!=title[1] or not title[2].strip():
        raise ValueError('分图父题缺失或编号不符 F'+key)
    return Group(key,title[2].strip(),raw.split(' ',3)[3][:-4],tuple(panels),tuple(rows),start+n+2)

