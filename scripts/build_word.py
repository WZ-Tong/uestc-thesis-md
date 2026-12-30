"""从项目Markdown全文新建硕士论文DOCX，不触发Word或渲染程序。"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager
import section_refs as sr
from hashlib import sha256
import json
import word_config as wc
import table_widths
import os
from pathlib import Path
import posixpath
import re
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
import zipfile
from word_parts import (WQ as w, R, W, M, child, paragraph, text, tab, field,
                        field_start, field_end, cover_parts, math_element, styles, physical_path)
from word_notes import Notes, CITATIONS
from word_numbering import Numbering, outline
from formula_check import validate as validate_formulas
from word_media import image_path, insert_image, load_crops
from panel_schema import group
from word_panels import emit_group

CT='http://schemas.openxmlformats.org/package/2006/content-types'
PKG='http://schemas.openxmlformats.org/package/2006/relationships'
NUM=r'(?:\d+|[A-Z])-\d+'
IMAGE=re.compile(r'!\[图('+NUM+r')\s+([^\]]+)\]\(([^()]*)\)')
HINT=re.compile(r'<!--\s*待绘[：:]\s*(.*?)\s*-->')
TBL=re.compile(r'\*\*表('+NUM+r')\s+(.+)\*\*')
EQ=re.compile(r'\$\$\s*(.*?)\s*\\tag\{('+NUM+r')\}\s*\$\$')
INLINE=re.compile('|'.join([CITATIONS,r'\x60[^\x60]+\x60',r'\\\\(?=\\*\$)|\\\$|\$(?:\\.|[^$\\])+\$',r'\*\*.+?\*\*',
    sr.MARK.pattern,r'[图表]'+NUM,r'式[（(]'+NUM+r'[）)]',r'\[\^\d+\]']))
NAMES={'图':'Fig','表':'Tab','式':'Eq'}
FN_DEF=re.compile(r'^\[\^(\d+)\]:\s+(.+)$',re.M)


def serialize(n):
    return ET.tostring(n,encoding='utf-8',xml_declaration=True)


def read(path):
    return path.read_text(encoding='utf-8-sig')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def xmltext(p):
    return ''.join(t.text or '' for t in p.iter(w+'t'))


def bookmark_name(kind,ref):
    return NAMES[kind]+'_'+ref.replace('-','_')


def split_sections(md,labels,front):
    items=re.split(r'^# (.+)\n',md,flags=re.M)
    if items[0].strip(): raise ValueError("合稿需要以一级中文题名开头")
    rows=list(zip(items[1::2],items[2::2]))
    zh,en=rows.pop(0)
    if not re.fullmatch(r'## [^\n]+',en.strip()): raise ValueError("需要单独的英文题名")
    names=[row[0] for row in rows]
    if names[:len(front)]!=front or not re.match(labels["chapter_pattern"],names[len(front)]):
        raise ValueError(f"前置结构或第一章有误 {names}")
    if len(set(names))!=len(names) or names.index(labels["references"])!=names.index(labels["acknowledgements"])+1:
        raise ValueError("一级标题重复或参考文献顺序有误")
    if names[-1]!=labels["achievements"]: raise ValueError("请检查结尾部分")
    return zh,en.strip()[3:],rows


def parse_table(lines):
    cells=[[c.strip() for c in row.strip()[1:-1].split("|")] for row in lines]
    if len(cells)<3 or len(set(map(len,cells)))!=1 or any(not re.fullmatch(r':?-{2,}:?',c) for c in cells[1]):
        raise ValueError(f"表格列数或分隔行异常 {lines[0]}")
    return cells[:1]+cells[2:]


def widths(rows,custom,width_twips,layout=None):
    def width(token):
        t=re.sub(CITATIONS,"[1]",token)
        t=re.sub(r'[\x60{}_$]','',t)
        return sum(1 if ord(c)<128 else 2 for c in t)
    if custom is not None:
        if len(custom)!=len(rows[0]) or min(custom)<=0: raise ValueError(f"列宽配置有误 {rows[0]}")
        weights=custom
    else:
        weights=[]
        for col in zip(*rows):
            sizes=sorted(map(width,col[1:]))
            target=max(width(col[0]),0.55*sizes[-1]+0.45*sizes[len(sizes)//2])
            weights.append(max(6,target)**0.74)
    values=[round(width_twips*n/sum(weights)) for n in weights]
    values[-1]+=width_twips-sum(values)
    if min(values)<336: raise ValueError(f"表格列宽小于一字及边距，请检查比例 {rows[0]}")
    return values if custom is not None else table_widths.fit(rows,values,layout or {})


def foot_properties(parent,global_settings=False):
    pr=child(parent,"footnotePr")
    child(pr,"numFmt",val="decimalEnclosedCircleChinese")
    child(pr,"numRestart",val="eachPage")
    if global_settings:
        for n in [-1,0]: child(pr,"footnote",id=n)


def settings(notes):
    s=ET.Element(w+"settings")
    child(s,"zoom",percent=100)
    child(s,"defaultTabStop",val=420)
    child(s,"evenAndOddHeaders")
    child(s,"characterSpacingControl",val="compressPunctuation")
    foot_properties(s,True)
    notes.settings(s)
    compat=child(s,"compat")
    child(compat,"compatSetting",name="compatibilityMode",uri="http://schemas.microsoft.com/office/word",val="15")
    child(s,"themeFontLang",val="en-US",eastAsia="zh-CN")
    return s


class Package:
    def __init__(self,title):
        self.parts={}
        self.ct=ET.Element('Types',xmlns=CT)
        self.rels=ET.Element('Relationships',xmlns=PKG)
        for ext,mime in [('rels','application/vnd.openxmlformats-package.relationships+xml'),
                         ('xml','application/xml'),('png','image/png'),('jpg','image/jpeg'),('jpeg','image/jpeg')]:
            ET.SubElement(self.ct,'Default',Extension=ext,ContentType=mime)
        self.override('word/document.xml','application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml')
        self.override('docProps/core.xml','application/vnd.openxmlformats-package.core-properties+xml')
        root_rel=ET.Element('Relationships',xmlns=PKG)
        ET.SubElement(root_rel,'Relationship',Id='rMain',Type=R+'/officeDocument',Target='word/document.xml')
        ET.SubElement(root_rel,'Relationship',Id='rProps',Type=PKG+'/metadata/core-properties',Target='docProps/core.xml')
        self.parts['_rels/.rels']=serialize(root_rel)
        cp=ET.Element('{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}coreProperties')
        ET.SubElement(cp,'{http://purl.org/dc/elements/1.1/}title').text=title
        self.parts['docProps/core.xml']=serialize(cp)

    def override(self,name,mime):
        ET.SubElement(self.ct,'Override',PartName='/'+name,ContentType=mime)

    def add(self,name,kind,obj,rid=None):
        rid=rid or 'r'+name.replace('.','')
        if any(x.get('Id')==rid for x in self.rels) or 'word/'+name in self.parts: raise ValueError("重复部件 "+name)
        ET.SubElement(self.rels,'Relationship',Id=rid,Type=R+'/'+kind,Target=name)
        self.parts['word/'+name]=obj if isinstance(obj,bytes) else serialize(obj)
        if name.endswith(('.svg','.emf')):
            self.override('word/'+name,'image/svg+xml' if name.endswith('.svg') else 'image/x-emf')
        if kind=='chart':
            self.override('word/'+name,'application/vnd.openxmlformats-officedocument.drawingml.chart+xml')
        elif kind!='image': self.override('word/'+name,f'application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}+xml')
        return rid

    def add_chart(self,spec,ident):
        from word_chart import chart_parts
        parts=chart_parts(spec,ident)
        main=f"word/charts/chart{ident}.xml"
        book=f"word/embeddings/data{ident}.xlsx"
        rel=f"word/charts/_rels/chart{ident}.xml.rels"
        if set(parts)!={main,book,rel} or self.parts.keys() & parts.keys():
            raise ValueError("原生图表部件不完整或名称重复")
        rid=self.add(main[5:],"chart",parts[main],f"rChart{ident}")
        self.parts[rel]=parts[rel]
        self.parts[book]=parts[book]
        self.override(book,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        return rid

    def save(self,path,document):
        self.parts['word/document.xml']=serialize(document)
        self.parts['word/_rels/document.xml.rels']=serialize(self.rels)
        self.parts['[Content_Types].xml']=serialize(self.ct)
        with zipfile.ZipFile(path,'w') as z:
            for name,contents in sorted(self.parts.items()):
                info=zipfile.ZipInfo(name)
                info.create_system=0
                z.writestr(info,contents,compress_type=zipfile.ZIP_DEFLATED)


class FormulaError(ValueError):
    """A safe diagnostic that does not need the manuscript or output path."""


class Builder:
    def __init__(self,md,config,raw,image_dir=None,*,section_refs=None):
        from figure_notes import without_notes
        from word_chart import chart_specs
        try:
            validate_formulas(md, "合稿", labels=config["sections"])
        except ValueError as error:
            raise FormulaError(str(error)) from None
        self.chart_specs=chart_specs(md,base=image_dir, chart_style=config.get('chart_style','auto'))
        entries=[] if section_refs is None else section_refs
        md=sr.restore(md,entries)
        self.heading_refs=Counter(sr.bookmark(k) for _,k in entries)
        md,self.figure_notes=without_notes(md)
        from editions import RESERVED
        if RESERVED.search(md):
            raise ValueError("合稿中仍有版本标记，请先用 assemble_md 处理")
        self.config=config
        self.labels=config["sections"]
        self.front=[self.labels[k] for k in self.labels["front_order"]]
        self.indices_by_label={self.labels[k]:typ for k,typ in (("toc",None),("figure_list","图"),("table_list","表"))}
        self.keywords=re.compile(r'\*\*('+ '|'.join(re.escape(self.labels[k]) for k in ("keywords_zh","keywords_en")) + r')\*\*\s*(.+)')
        self.layout=config["layout"]
        self.width=self.layout["page_width"]-2*self.layout["margin"]
        self.typography=config["typography"]
        self.zh,self.en,self.sections=split_sections(md,self.labels,self.front)
        self.notes=Notes(md,config)
        self.numbering=Numbering(config,self.sections)
        self.pkg=Package(self.zh)
        self.doc=ET.Element(w+"document")
        self.body=child(self.doc,"body")
        self.num=Counter()
        self.uses=Counter()
        self.headings=[]
        self.entries={"图":[],"表":[]}
        self.bookmarks=set()
        self.indices=[]
        self.anchor_id=0
        self.cover,self.logo,self.templates,self.cover_info=cover_parts(raw,config,self.zh,self.en)
        self.image_dir=image_dir
        self.crops=config.get("figure_crops",{})
        self.last_id=max([int(e.get('id')) for el in self.cover for e in el.iter() if e.tag.endswith('}docPr')]+[0])
        self.width_height=config["image_max_mm"]
        if len(self.width_height)!=2 or not all(0<n<=bound for n,bound in zip(self.width_height,self.layout["placeholder_image_limit_mm"])):
            raise ValueError("图片尺寸超出配置的版心上限")
        self.image_status={}
        self.panel_layout={}
        self.single_layout={}
        self.footnotes=ET.Element(w+"footnotes")
        self.foot_defs=dict(FN_DEF.findall(md))
        self.foot_used=set()
        for n,kind in [(-1,'separator'),(0,'continuationSeparator')]:
            p=paragraph(child(self.footnotes,"footnote",id=n,type=kind),"FootnoteText")
            child(child(p,"r"),kind)
        self.colspec={}
        self.longtables=[]
        self.table_heights={}
        self.headers={}
        self.footers={}

    def start(self,p,name):
        if name in self.bookmarks: raise ValueError("重复书签 "+name)
        self.bookmarks.add(name)
        self.anchor_id+=1
        child(p,"bookmarkStart",id=self.anchor_id,name=name)
        return self.anchor_id

    def end(self,p,identifier):
        child(p,"bookmarkEnd",id=identifier)

    def foot(self,p,key):
        if key in self.foot_used or key not in self.foot_defs or int(key)<=0:
            raise ValueError(f"脚注重复或缺少定义 {key}")
        self.foot_used.add(key)
        r=child(p,'r')
        child(child(r,'rPr'),'rStyle',val='FootnoteReference')
        child(r,'footnoteReference',id=key)
        fp=paragraph(child(self.footnotes,'footnote',id=key),'FootnoteText')
        r=child(fp,'r')
        child(child(r,'rPr'),'vertAlign',val='baseline')
        child(r,'footnoteRef')
        text(fp,' '+self.foot_defs[key])

    def inline(self,p,value,bold=False):
        start=0
        for mo in INLINE.finditer(value):
            text(p,value[start:mo.start()],bold)
            token=mo.group()
            if mark:=sr.MARK.fullmatch(token):
                target=sr.bookmark(mark[1])
                self.uses[target]+=1
                field(p,rf"REF {target} \n \t \h",sr.display(mark[1])[1])
            elif token.startswith("[^ref-"):
                self.notes.cite(p,token)
            elif token.startswith("[^"):
                self.foot(p,token[2:-1])
            elif token.startswith(chr(96)):
                text(p,token[1:-1],bold)
            elif token == r"\$":
                text(p, "$", bold)
            elif token == "\\\\":
                text(p, token, bold)
            elif token.startswith("$"):
                sid=p[0][0].get(w+"val")
                props=self.typography["paragraph_defaults"]|self.typography["paragraph_styles"][sid]
                p.append(math_element(token[1:-1],self.typography,props["fs"]))
            elif token.startswith("**"):
                self.inline(p,token[2:-2],True)
            else:
                kind=token[0]
                num=token[2:-1] if kind=='式' else token[1:]
                target=bookmark_name(kind,num)
                self.uses[target]+=1
                text(p,"式(" if kind=="式" else kind)
                field(p,rf"REF {target} \h",num)
                if kind=="式": text(p,")")
            start=mo.end()
        text(p,value[start:],bold)

    def label(self,p,kind,num):
        chapter,ordinary=num.split("-")
        if chapter!=self.chapter: raise ValueError(f"题注章节不符 {kind}{num} in {self.chapter}")
        self.num[(kind,chapter)]+=1
        if str(self.num[(kind,chapter)])!=ordinary: raise ValueError(f"题注序号不连续 {kind}{num}")
        bid=self.start(p,bookmark_name(kind,num))
        self.numbering.caption(p,kind,ordinary)
        self.end(p,bid)

    def caption(self,kind,num,title):
        sid='FigureCaption' if kind=='图' else 'TableCaption'
        p=paragraph(self.body,sid)
        anchor="_Toc"+bookmark_name(kind,num)
        ident=self.start(p,anchor)
        text(p,kind)
        self.label(p,kind,num)
        text(p,self.layout["caption_space"])
        self.inline(p,title)
        self.end(p,ident)
        self.entries[kind].append((anchor,kind+num+self.layout["caption_space"]+sr.visible(title)))

    def equation(self,formula,num):
        p=paragraph(self.body,"Equation")
        tab(p)
        p.append(math_element(formula,self.typography,self.typography["size_half_pt"]))
        tab(p)
        text(p,"(")
        self.label(p,"式",num)
        text(p,")")


    def table(self,rows,key):
        measured=[[sr.visible(cell) for cell in row] for row in rows]
        sizes=widths(measured,self.config["column_widths"].get(key),self.width,self.layout)
        self.colspec[key]=sizes
        tbl=child(self.body,"tbl")
        pr=child(tbl,"tblPr")
        child(pr,"tblW",w=self.width,type="dxa")
        child(pr,"jc",val="center")
        b=child(pr,"tblBorders")
        for side in ("top","left","bottom","right","insideH","insideV"):
            if side in ("top","bottom"): child(b,side,val="single",sz=self.layout["table_outer_eighth_pt"],color="000000")
            else: child(b,side,val="nil")
        child(pr,"tblLayout",type="fixed")
        margin=child(pr,"tblCellMar")
        for edge in ("top","left","bottom","right"):
            child(margin,edge,w=48 if edge in ("left","right") else 12,type="dxa")
        grid=child(tbl,"tblGrid")
        for size in sizes: child(grid,"gridCol",w=size)
        estimated=table_widths.estimate(measured,sizes,self.layout["min_row_height"])
        self.table_heights[key]=estimated
        # Reserve 760 twips for the caption and avoid forcing a block larger than one quarter-page.
        small=estimated<=self.layout["small_table_twips"] and len(rows)<=self.layout["small_table_rows"]
        if estimated>10500 or len(rows)>12: self.longtables.append(key)
        for i,row in enumerate(rows):
            tr=child(tbl,"tr")
            tp=child(tr,"trPr")
            child(tp,"cantSplit")
            child(tp,"trHeight",val=self.layout["min_row_height"],hRule="atLeast")
            if not i: child(tp,"tblHeader")
            for size,value in zip(sizes,row):
                tc=child(tr,"tc")
                pr=child(tc,"tcPr")
                child(pr,"tcW",w=size,type="dxa")
                if not i: child(child(pr,"tcBorders"),"bottom",val="single",sz=self.layout["table_inner_eighth_pt"],color="000000")
                child(pr,"vAlign",val="center")
                p=paragraph(tc,"TableHeader" if not i else "TableText")
                if i and i<len(rows)-1 and small: child(p[0],"keepNext")
                self.inline(p,value)

    def heading(self,title,level,adjacent=False):
        p=paragraph(self.body,"Heading"+str(level))
        name=f"_TocH{len(self.headings)+1}"
        mark=self.start(p,name)
        @contextmanager
        def mark_number(number):
            name=sr.bookmark(number)
            identifier=self.start(p,name) if name in self.heading_refs else None
            yield
            if identifier is not None:
                self.end(p,identifier)
        self.numbering.heading(p,title,level,mark_number)
        if adjacent: child(p[0],"spacing",before=0)
        child(p[0],"ind",left=0,leftChars=0,firstLine=0,firstLineChars=0)
        self.end(p,mark)
        self.headings.append((level,name,title))

    def populate_indices(self,pages):
        # Cached labels without fictitious page numbers. Word calculates actual pages on field update.
        for where,title in reversed(self.indices):
            pack=ET.Element("temp")
            if title==self.labels["toc"]:
                depth=self.config["toc_depth"]
                if depth not in (1,2,3,4): raise ValueError("目录级数应为1至4")
                code=rf'TOC \o "1-{depth}" \h \z \u'
                entries=[("TOC"+str(level),name,label) for level,name,label in self.headings if level<=depth]
            else:
                key=self.indices_by_label[title]
                seq=self.config["numbering"]["captions"][key]
                code=rf'TOC \h \z \c "{seq}"'
                entries=[("TableofFigures",name,label) for name,label in self.entries[key]]
            if not entries:
                field(paragraph(pack,"TableofFigures"),code,"")
            for i,(style,name,label) in enumerate(entries):
                p=paragraph(pack,style)
                if not i: field_start(p,code)
                link=child(p,"hyperlink",anchor=name,history=1)
                text(link,label)
                if name in pages:
                    tab(link)
                    field(link,rf"PAGEREF {name} \h",str(pages[name]["page"]))
                if i==len(entries)-1: field_end(p)
            for p in reversed(pack): self.body.insert(where,p)

    def header(self,title):
        if title not in self.headers:
            h=ET.Element(w+"hdr")
            self.numbering.header(paragraph(h,"Header"),title)
            self.headers[title]=self.pkg.add(f"header{len(self.headers)+1}.xml","header",h)
        return self.headers[title]

    def footer(self,front):
        if front not in self.footers:
            f=ET.Element(w+"ftr")
            field(paragraph(f,"Footer"),"PAGE","I" if front else "1")
            self.footers[front]=self.pkg.add(f"footer{len(self.footers)+1}.xml","footer",f)
        return self.footers[front]

    def end_section(self,title,first_main=False,last=False,suppress=False):
        if last: host=self.body
        elif title==self.labels["references"]:
            host=self.body[-1][0]
        else:
            p=paragraph(self.body,"aff4")
            host=p[0]
            child(host,"spacing",before=0,after=0,line=1,lineRule="exact")
            child(host,"ind",firstLine=0,firstLineChars=0)
        sec=child(host,"sectPr")
        front=title in self.front
        if title:
            for key,heading in (("default",title),("even",title if front else self.config["even_header"])):
                child(sec,"headerReference",type=key).set("{"+R+"}id",self.header(heading))
            for key in ("default","even"):
                child(sec,"footerReference",type=key).set("{"+R+"}id",self.footer(front))
        foot_properties(sec)
        child(sec,"type",val="nextPage")
        child(sec,"pgSz",w=self.layout["page_width"],h=self.layout["page_height"],code=9)
        margin=self.layout["margin"]
        child(sec,"pgMar",top=margin,right=margin,bottom=margin,left=margin,
              header=self.layout["header_offset"],footer=self.layout["footer_offset"],gutter=0)
        if title:
            num=child(sec,"pgNumType",fmt="upperRoman" if front else "decimal")
            if first_main or title==self.labels["abstract_zh"]: num.set(w+"start","1")
        child(sec,"cols",space=self.layout["column_spacing"])
        self.notes.section(sec,suppress)

    def content(self,title,body):
        lines=body.splitlines()
        was_heading=True
        i=0
        pending=None
        while i<len(lines):
            line=lines[i].strip()
            i+=1
            if not line or FN_DEF.fullmatch(line): continue
            if pending and not line.startswith('|'): raise ValueError("表题后缺表格 "+pending)
            if line.startswith("#"):
                mo=re.fullmatch(r'(#{2,4}) (.+)',line)
                if not mo: raise ValueError("仅支持四级标题 "+line)
                self.heading(mo[2],len(mo[1]),was_heading)
                was_heading=True
                continue
            was_heading=False
            if line.startswith(chr(96)*3):
                while i<len(lines) and not lines[i].startswith(chr(96)*3):
                    text(paragraph(self.body,"PlainBlock"),lines[i])
                    i+=1
                if i>=len(lines): raise ValueError("代码块缺少结束标记")
                i+=1
            elif line.startswith('|'):
                table=[line]
                while i<len(lines) and lines[i].startswith('|'):
                    table.append(lines[i])
                    i+=1
                if not pending and title not in self.front: raise ValueError("表格缺题注 "+line)
                self.table(parse_table(table),pending or title)
                pending=None
            elif mo:=TBL.fullmatch(line):
                self.caption("表",*mo.groups())
                pending="表"+mo[1]
            elif g:=group(lines,i-1):
                emit_group(self,g)
                i=g.stop
            elif mo:=IMAGE.fullmatch(line):
                number,label,addr=[s.strip() for s in mo.groups()]
                hint=""
                if i<len(lines) and (info:=HINT.fullmatch(lines[i].strip())):
                    hint=info[1]
                    i+=1
                if not label: raise ValueError("缺图题 "+number)
                p=paragraph(self.body,"FigurePlaceholder")
                local=image_path(self.image_dir,addr) if addr else None
                if self.image_dir is not None and number in self.chart_specs and not local:
                    raise ValueError('原生图表源文件缺失 '+number)
                if local:
                    self.last_id+=1
                    self.single_layout[number]=insert_image(p,self.pkg,local,self.last_id,sr.visible(label),self.width_height,
                                                           crop=self.crops.get(addr),spec=self.chart_specs.get(number))
                    self.image_status[number]="embedded"
                else:
                    self.inline(p,self.labels["figure_placeholder"]+sr.visible(hint or label))
                    self.image_status[number]="missing" if self.image_dir else "placeholder"
                self.caption("图",number,label)
            elif mo:=EQ.fullmatch(line):
                self.equation(*mo.groups())
            elif mo:=self.keywords.fullmatch(line):
                p=paragraph(self.body,"KeyZH" if title==self.labels["abstract_zh"] else "KeyEN")
                text(p,mo[1],True)
                tab(p)
                self.inline(p,mo[2])
            elif line.startswith("> "+self.labels["review_stub"]):
                self.inline(paragraph(self.body,"ReviewStub"),line[2:])
            elif line.startswith((">","$$","**表","**图","![","- ","<!--")):
                raise ValueError("未支持的Markdown格式 "+line[:60])
            else:
                style="AppendixBody" if re.match(self.labels["appendix_pattern"],title) else "Normal"
                if title==self.labels["abstract_zh"]: style="AbstractZH"
                if title==self.labels["abstract_en"]: style="AbstractEN"
                if line.startswith(self.labels["table_note"]): style="TableNote"
                after_table=self.body[-1].tag==w+"tbl"
                p=paragraph(self.body,style)
                if after_table: child(p[0],"spacing",before=self.layout["table_gap_twips"])
                self.inline(p,line)
        if pending: raise ValueError("缺表 "+pending)

    def build(self,path,cache_path,saved=None):
        self.body.extend(self.cover)
        self.end_section(None)
        main=0
        references=False
        for j,(title,body) in enumerate(self.sections):
            title=self.numbering.begin(title)
            self.chapter=self.numbering.key
            main=self.numbering.counts["chapter"]
            if title in self.front: text(paragraph(self.body,"FrontTitle"),title)
            else: self.heading(title,1)
            if title in self.indices_by_label:
                self.indices.append((len(self.body),title))
            elif title==self.labels["references"]:
                references=True
                self.body[-1][0].insert(1,ET.Element(w+"keepNext",{w+"val":"0"}))
            else:
                self.content(title,body)
            self.end_section(title,j==len(self.front),j==len(self.sections)-1,main>0 and not references)
        if self.foot_used!=set(self.foot_defs): raise ValueError("未使用脚注")
        if self.heading_refs!=Counter({k:v for k,v in self.uses.items() if k.startswith("Sec_")}):
            raise ValueError("章节引用数量与装配报告不符，请核对正文、表格与题注位置")
        if bad:=set(self.uses)-self.bookmarks: raise ValueError(f"交叉引用缺目标 {bad}")
        self.pkg.add("media/image1.png","image",self.logo,"rLogo")
        style_part=styles(self.config,self.notes)
        if not any(re.match(self.labels["appendix_pattern"],t) for t,_ in self.sections):
            for st in list(style_part):
                if st.get(w+"styleId")=="AppendixBody": style_part.remove(st)
        self.pkg.add("numbering.xml","numbering",outline(bool(self.numbering.counts["appendix"])))
        self.pkg.add("styles.xml","styles",style_part)
        self.pkg.add("settings.xml","settings",settings(self.notes))
        self.pkg.add("footnotes.xml","footnotes",self.footnotes)
        self.pkg.add("endnotes.xml","endnotes",self.notes.xml())
        targets={k:v for level,k,v in self.headings if level<=self.config["toc_depth"]}
        for group in self.entries.values(): targets.update(group)
        if cache_path is None:
            pages,self.export_cache={},None
            pagination={"status":"disabled","targets":len(targets),"warnings":[]}
        else:
            from word_pages import load_pages
            pages,pagination,self.export_cache=load_pages(self.doc,self.pkg.parts,targets,cache_path,saved)
        self.populate_indices(pages)
        self.pkg.save(path,self.doc)
        charts=sum(n.startswith("word/charts/chart") and n.endswith(".xml") for n in self.pkg.parts)
        return {"numbering":dict(self.numbering.counts),"figure_notes":len(self.figure_notes),"pagination":pagination,"templates":{p.name:digest(p) for p in self.templates},"headings":len(self.headings),
                "endnote_mapping":self.notes.mapping,"uncompressed":self.notes.uncompressed,
                "column_widths_twips":self.colspec,"long_tables":self.longtables,"image_status":self.image_status,
                "panel_layout":self.panel_layout,"single_layout":self.single_layout,
                "image_counts":{"captioned":len(self.entries["图"]),"groups":len(self.panel_layout),
                    "panels":sum(len(g["panels"]) for g in self.panel_layout.values()),
                    **({"native_charts":charts} if charts else {}),
                    "embedded":charts+sum(n.startswith('word/media/figure') and not n.endswith('.emf') for n in self.pkg.parts),
                    "vector_fallbacks":sum(n.endswith('.emf') for n in self.pkg.parts)},
                "table_height_estimates_twips":self.table_heights,
                "unreferenced_labels":sorted(n for n in self.bookmarks if not n.startswith('_') and n not in self.uses)}


def inspect_file(path,expected_parts):
    """Read the ZIP back, check properties and compare every part against the source reconstruction."""
    from word_parts import order_violations
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        if len(set(names))!=len(names) or archive.testzip(): raise ValueError('ZIP成员错误')
        data={n:archive.read(n) for n in names}
    xml={n:ET.fromstring(v) for n,v in data.items() if n.endswith(('.xml','.rels'))}
    checks={}
    def require(label,predicate,details=None):
        if not predicate: raise ValueError(f"{label} {details or ''}")
        checks[label]=True
    ct=xml['[Content_Types].xml']
    ext={n.get('Extension') for n in ct if n.tag.endswith('Default')}
    overrides={n.get('PartName')[1:] for n in ct if n.tag.endswith('Override')}
    require("content_types",all(n in overrides or n.split('.')[-1] in ext for n in names if n!='[Content_Types].xml'))
    targets=[posixpath.normpath(posixpath.join(posixpath.dirname(posixpath.dirname(name)),r.get('Target')))
             for name,root in xml.items() if name.endswith('.rels') for r in root]
    require("relationship_targets",all(n in data for n in targets))
    doc=xml["word/document.xml"]
    rel_ids={r.get("Id") for r in xml["word/_rels/document.xml.rels"]}
    require("relationship_sources",all(v in rel_ids for e in doc.iter() for k,v in e.attrib.items() if k.startswith('{'+R+'}')))
    violations=order_violations(xml)
    require("property_order",not violations,violations[:4])
    style_ids={e.get(w+'styleId') for e in xml["word/styles.xml"].iter(w+"style")}
    used={e.get(w+'val') for root in xml.values() for e in root.iter() if e.tag in [w+"pStyle",w+"rStyle",w+"tblStyle"]}
    require("style_links",not used-style_ids,used-style_ids)
    bookmarks={e.get(w+'name') for e in doc.iter(w+'bookmarkStart')}
    note_targets={e.get(w+'name') for e in xml['word/endnotes.xml'].iter(w+'bookmarkStart')}
    link_targets=bookmarks | note_targets
    require("toc_links",all(e.get(w+'anchor') in link_targets for e in doc.iter(w+'hyperlink')))
    codes=Counter()
    for root in xml.values():
        stack=[]
        for e in root.iter():
            if e.tag==w+'fldChar':
                flag=e.get(w+'fldCharType')
                if flag=='begin': stack.append(False)
                elif flag=='separate' and stack and not stack[-1]: stack[-1]=True
                elif flag=='end' and stack and stack[-1]: stack.pop()
                else: raise ValueError("域界不匹配")
            if e.tag==w+'instrText':
                tokens=e.text.split()
                if tokens[0]=="=": continue  # continuation of IF after the nested STYLEREF
                codes[tokens[0]]+=1
                if tokens[0] in ('REF','NOTEREF','PAGEREF') and tokens[1] not in bookmarks: raise ValueError("交叉引用失效 "+tokens[1])
        if stack: raise ValueError("未关闭域")
    require("fields",codes["TOC"]>0 and codes["PAGE"]>0)
    require('style_and_content_snapshot',data==expected_parts,
            sorted(n for n in set(data)|set(expected_parts) if data.get(n)!=expected_parts.get(n)))
    return {"checks":checks,"fields":dict(codes),"docx_sha256":digest(path),"bytes":path.stat().st_size,
            "sections":len(list(doc.iter(w+'sectPr'))),"math":len(list(doc.iter('{'+M+'}oMath'))),
            "parts":{n:{"bytes":len(v),"sha256":sha256(v).hexdigest()} for n,v in data.items()}}


def load_config(path):
    if not path: raise ValueError("请通过--config或THESIS_CONFIG指定配置文件")
    path=physical_path(Path(path).expanduser())
    cfg=wc.load(path)
    cfg["figure_crops"]=load_crops(path,cfg)
    return path,cfg


def configured_paths(path,config,project=None,*,draft=None,docx=None):
    """Paths in the profile are relative to the profile, except the directory below project_root."""
    source=config["paths"]
    paths={k:(path.parent/v).resolve() for k,v in source.items() if k not in ("template_dir","project_root","docx")}
    from docx_name import from_draft, TOKEN, TitleError
    if docx and TOKEN in docx.name:
        raise TitleError()
    if docx or "docx" in source:
        paths["docx"]=(docx or from_draft(path.parent,source,draft)).resolve()
    paths["project_root"]=physical_path(project if project is not None else path.parent/source["project_root"])
    if source["template_dir"] == "templates":
        from private_export import Refusal, template_dir
        try:
            paths["template_dir"]=template_dir(paths["project_root"], "templates")
        except Refusal as err:
            raise ValueError("模板路径须为普通目录，不得使用链接。") from err
    else:
        # Explicit standalone settings and private staging paths retain their own checks.
        paths["template_dir"]=physical_path(paths["project_root"]/source["template_dir"])
    return paths


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project-root",type=Path,default=os.getenv("THESIS_PROJECT_ROOT"))
    ap.add_argument("--from-draft",type=Path,default=os.getenv("THESIS_DRAFT"))
    ap.add_argument("--assembly",type=Path,help="本版装配报告（绑定章节引用和表格列宽）")
    ap.add_argument("--config",type=Path,default=os.getenv("THESIS_CONFIG"))
    ap.add_argument("--embed-images",action="store_true",help="仅加载已有的本地静态SVG、PNG或JPEG")
    ap.add_argument("--strict-cover",action="store_true",help="预计封面或扉页超出空间时不写入成品")
    ap.add_argument("--require-cover",action="store_true",help="要求配置内全部必填项已填，并启用严格容量预检")
    g=ap.add_mutually_exclusive_group()
    g.add_argument("--out",type=Path,default=os.getenv("THESIS_DOCX"))
    g.add_argument("--check",type=Path,help="只读检查指定DOCX，按当前源重建全部部件作比对")
    ap.add_argument("--json",type=Path)
    ap.add_argument("--page-cache",type=Path,help="已核实的分页缓存JSON")
    ap.add_argument("--pages-from",type=Path,help="只读导入用户已刷新、保存的Word目录和分页证据")
    ap.add_argument("--require-pages",action="store_true",help="使用分页缓存，缺少可核实的目录页码时不发布DOCX")
    a=ap.parse_args()
    try:
        a.config,config=load_config(a.config)
        inputs=wc.input_paths(a.config)
        effective=wc.fingerprint(config)
        from docx_name import TOKEN
        paths=configured_paths(a.config,config,a.project_root,draft=a.from_draft,docx=a.check or a.out)
        named=TOKEN in config["paths"]["docx"] and not (a.check or a.out)
        if named and paths["docx"].exists():
            ap.error("题名对应的 DOCX 已存在，请使用 --check 核对或指定新的输出路径。")
    except (ValueError,KeyError,OSError) as e:
        ap.error(str(e))
    a.from_draft=a.from_draft or paths["draft"]
    from labels import bind_widths
    try:
        bind_widths(config, a.from_draft, a.assembly)
    except (OSError, ValueError, KeyError) as e:
        ap.error(str(e))
    report=a.json or paths["check_report" if a.check else "build_report"]
    target=(a.check or a.out or paths["docx"]).resolve()
    raw=paths["template_dir"]
    page_cache=(a.page_cache or paths["page_cache"]).resolve() if a.page_cache or a.pages_from or a.require_pages else None
    if a.assembly and a.assembly.resolve() in {report.resolve(),page_cache,target}:
        ap.error("装配报告不可与输出重叠")
    if page_cache and (page_cache.suffix.lower()!=".json" or page_cache in {*inputs,report.resolve(),a.from_draft.resolve()}):
        ap.error("请为目录缓存指定独立的JSON文件")
    if a.pages_from and (a.check or a.pages_from.resolve() in {target,report.resolve(),page_cache} or a.pages_from.suffix.lower()!=".docx"):
        ap.error("仅生成时可导入只读Word源，且不得覆盖该源")
    if (target.suffix.lower()!=".docx" or report.suffix.lower()!=".json" or
        raw in target.parents or raw in report.resolve().parents or
        report.resolve() in {*inputs,a.from_draft.resolve()}):
        ap.error("禁止覆盖模板、配置或输入，输出必须为DOCX和JSON")
    result={"ok":False,"scope":"结构和源稿一致性校验。未经Word刷新、渲染或目视检查。",
            "file":target.name,"mode":"check" if a.check else "build"}
    try:
        if not a.check: target.parent.mkdir(exist_ok=True,parents=True)
        report.parent.mkdir(exist_ok=True,parents=True)
        with TemporaryDirectory(dir=report.parent if a.check else target.parent) as work:
            result.update(markdown_sha256=digest(a.from_draft),config_sha256=digest(a.config),effective_config_sha256=effective)
            builder=Builder(read(a.from_draft),config,raw,
                            a.from_draft.parent if a.embed_images else None,
                            section_refs=sr.load(a.from_draft,a.assembly))
            result["cover_layout"]=builder.cover_info
            pending=[k for k in config["template"]["required_fields"]
                     if not config["cover"][k].strip() or any(x in config["cover"][k] for x in config["template"]["unfilled_tokens"])]
            result["cover_pending_fields"]=pending
            result["cover_fields_complete"]=not pending
            if a.require_cover and pending:
                raise ValueError("请填写封面及扉页字段 "+", ".join(pending))
            for warning in builder.cover_info["warnings"]: print("WARNING",warning)
            if (a.strict_cover or a.require_cover) and builder.cover_info["overflow"]:
                raise ValueError("封面预检未通过 "+str(builder.cover_info["overflow"]))
            tmp=Path(work)/target.name
            result.update(builder.build(tmp,page_cache,a.pages_from))
            for msg in result["pagination"]["warnings"]: print("WARNING",msg)
            if a.require_pages and (result["pagination"]["status"]!="matched" or result["pagination"]["missing"]):
                raise ValueError("分页缓存缺失、已失效或不完整，未发布DOCX")
            result.update(inspect_file(target if a.check else tmp,builder.pkg.parts))
            if (result['markdown_sha256']!=digest(a.from_draft) or result['config_sha256']!=digest(a.config)
                    or wc.fingerprint(load_config(a.config)[1])!=effective):
                raise ValueError("生成期间输入发生变化，请重试")
            if not a.check:
                if builder.export_cache is not None:
                    page_cache.parent.mkdir(exist_ok=True,parents=True)
                    page_cache.write_text(json.dumps(builder.export_cache,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
                if named:
                    os.link(tmp,target)  # Never replace an existing title-based output.
                else:
                    os.replace(tmp,target)
            result["ok"]=True
    except FormulaError as error:
        ap.error(str(error))
    except Exception as e:
        result["error"]=str(e)
    report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding='utf-8')
    print("PASS" if result["ok"] else "FAIL",target,result.get("fields",{}),result.get("error",""))
    return 0 if result["ok"] else 1


if __name__=="__main__":
    raise SystemExit(main())

