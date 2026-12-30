"""独立于导出器，按WordprocessingML和电子科技大学硕士论文规范检查成稿。全程只读输入。"""
from word_notes import LABEL
from collections import Counter
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as X
import argparse
import json
import word_config as wc
import os
import posixpath
import re
from panel_schema import PANEL_TABLE

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
# Extract prose and math independently of the builder. An escaped dollar is literal.
CODE_OR_MATH = r'\x60[^\x60]+\x60|\\\\(?=\\*\$)|\\\$|\$(?:\\.|[^$\\])+\$'

def cli_inputs(parser, with_source=False):
    """Each project supplies the names and locations of its inputs and outputs."""
    parser.add_argument('--config',type=Path,default=os.environ.get('THESIS_CONFIG'))
    parser.add_argument('--docx',type=Path,default=os.environ.get('THESIS_DOCX'))
    if with_source:
        parser.add_argument('--source',type=Path,default=os.environ.get('THESIS_DRAFT'))
        parser.add_argument('--assembly',type=Path,help='该版本的章节引用装配报告')
    parser.add_argument('--out',type=Path)
    a=parser.parse_args()
    if not a.config:
        parser.error('请指定--config或THESIS_CONFIG')
    a.config=a.config.expanduser().resolve()
    from word_media import load_crops
    config=wc.load(a.config)
    config['figure_crops']=load_crops(a.config,config)
    from docx_name import from_draft
    try:
        draft=getattr(a, 'source', None)
        if draft is None and os.environ.get('THESIS_DRAFT'):
            draft=Path(os.environ['THESIS_DRAFT'])
        a.docx=a.docx or from_draft(a.config.parent,config['paths'],draft)
    except ValueError as exc:
        parser.error(str(exc))
    for key,path_key in [('docx','docx'),('out','audit_dir')]+([('source','draft')] if with_source else []):
        path=getattr(a,key) or a.config.parent/config['paths'][path_key]
        setattr(a,key,path.expanduser().resolve())
    a.effective_config_sha256=wc.fingerprint(config)
    if wc.input_paths(a.config) & {a.out/name for name in ('word_audit.json','page_risk.json')}:
        parser.error('报告不能覆盖配置')
    return a,config


def text(n):
    return ''.join(x.text or '' for x in n.iter(W+'t'))


def attr(n, key='val'):
    return n.get(W+key, '') if n is not None else ''


def val(n, path, key='val'):
    return attr(n.find('/'.join(W+k for k in path.split('/'))), key)


def plain(s):
    return re.sub(r'\s+', '', s)


def norm_formula(formula):
    """Compare the TeX subset with visible Office Math text, independently of the writer."""
    symbols = {
        'Delta': 'Δ', 'cap': '∩', 'cdot': '·', 'ell': 'ℓ', 'pi': 'π', 'land': '∧',
        'lor': '∨', 'le': '≤', 'leq': '≤', 'ge': '≥', 'geq': '≥', 'oplus': '⊕',
        'times': '×', 'min': 'min', 'int': '∫', 'in': '∈', 'approx': '≈',
        'pm': '±', 'delta': 'δ', 'mu': 'µ', 'Omega': 'Ω', 'cdots': '⋯',
        'ldots': '…', 'infty': '∞',
    }
    # Structural commands and grouping braces are not m:t text. Escaped braces are.
    structural = {'mathrm', 'text', 'operatorname', 'frac', 'binom', 'big', 'left',
                  'right', 'qquad', 'quad'}
    def token(match):
        value = match[0]
        if value.startswith(('\\tag{', '\\begin{', '\\end{')):
            return ''
        if value.startswith(('\\mathrm{', '\\text{', '\\operatorname{')):
            return value.partition('{')[2][:-1]
        if value.startswith('\\'):
            name = value[1:]
            if name in structural or name in {'\\', ' ', ',', ':', ';'}:
                return ''
            if name in {'{', '}', '_', '&', '%', '$', '#'}:
                return name
            if name in symbols:
                return symbols[name]
            raise ValueError('公式核对不支持此命令 '+value)
        return '−' if value == '-' else ''
    pattern = (r'\\(?:tag|begin|end)\{[^{}]*\}'
               r'|\\(?:mathrm|text|operatorname)\{[^{}]*\}'
               r'|\\(?:[a-zA-Z]+|.)|[-_^{}&]')
    return plain(re.sub(pattern, token, formula))


def split_sections(body):
    blocks = []
    for x in body:
        if x.tag == W+'sectPr':
            yield blocks, x
        else:
            blocks.append(x)
            sp = x.find(W+'pPr/'+W+'sectPr')
            if sp is not None:
                yield blocks, sp
                blocks = []


def fields(root):
    stack = []
    for x in root.iter():
        if x.tag == W+'fldChar':
            kind = attr(x, 'fldCharType')
            if kind == 'begin':
                stack.append(['', None])
            elif kind == 'separate' and stack and stack[-1][1] is None:
                stack[-1][1] = ''
            elif kind == 'end' and stack and stack[-1][1] is not None:
                code, cache = stack.pop()
                yield code.strip(), cache
            else:
                raise ValueError(f'域分隔不匹配 {kind}')
        elif x.tag == W+'instrText':
            if not stack or stack[-1][1] is not None:
                raise ValueError('域指令不在起始与分隔标记之间')
            stack[-1][0] += x.text or ''
        elif x.tag == W+'t' and stack and stack[-1][1] is not None:
            stack[-1][1] += x.text or ''
    if stack:
        raise ValueError('复杂域未结束')


def native_citations(body, notes, expected, codes):
    """Require bare Word markers, one exact source bookmark per note and native repeat fields."""
    if notes.find('.//'+W+'hyperlink') is not None or notes.find('.//'+W+'bookmarkStart') is not None:
        return False
    for link in body.iter(W+'hyperlink'):
        if (attr(link,'anchor').startswith(('_BibNote','_RefNote'))
                or link.find('.//'+W+'endnoteReference') is not None
                or any('NOTEREF' in (t.text or '') for t in link.iter(W+'instrText'))):
            return False
    native=[]
    for p in body.iter(W+'p'):
        for j,run in enumerate(p):
            mark=run.find(W+'endnoteReference')
            if mark is None:
                continue
            n=attr(mark,'id')
            if (run.tag!=W+'r' or attr(mark,'customMarkFollows') or text(run)
                    or j==0 or j+1>=len(p)):
                return False
            start,end=p[j-1],p[j+1]
            if (start.tag!=W+'bookmarkStart' or attr(start,'name')!='_RefNote'+n
                    or end.tag!=W+'bookmarkEnd' or not attr(start,'id')
                    or attr(start,'id')!=attr(end,'id')):
                return False
            native.append(n)
    if native!=list(map(str,expected)):
        return False
    for note in notes:
        if attr(note,'id') in ('-1','0'):
            continue
        p=note.find(W+'p')
        if p is None or len(p)<4:
            return False
        left,mark,right=p[1:4]
        if (text(left)!='[' or mark.tag!=W+'r' or mark.find(W+'endnoteRef') is None
                or text(mark) or text(right)!=']'):
            return False
    for code,value in codes:
        tokens=code.split()
        if (value not in native or tokens[:2]!=['NOTEREF','_RefNote'+value]
                or r'\f' not in tokens or r'\h' not in tokens):
            return False
    return True


def ordinal_cn(n):
    """Render ordinary positional chapter numbers independently from the exporter."""
    digits='零一二三四五六七八九'
    if not 1<=n<=999:
        raise ValueError('章序需介于1和999之间')
    h,t,d=n//100,(n//10)%10,n%10
    head=digits[h]+'百' if h else ''
    mid=('' if t==1 and not h else digits[t])+'十' if t else ('零' if h and d else '')
    return head+mid+(digits[d] if d else '')


def seq_fields(node):
    return [(' '.join(code.split()),cached) for code,cached in fields(node) if code.startswith('SEQ ')]


class Audit:
    def __init__(self, docx, source, config, assembly=None):
        from figure_notes import without_notes
        self.config=config
        self.labels=labels=config['sections']
        self.indices={labels[k] for k in ('toc','figure_list','table_list') if k in labels['front_order']}
        original=source.read_text(encoding='utf-8-sig')
        from section_refs import load,restore
        links=load(source,assembly)
        restore(original,links)  # Bind each ordered span to the plain, fingerprinted manuscript.
        self.heading_refs=['Sec_'+n.replace('.','_') for _,n in links]
        from word_chart import chart_specs
        specs=chart_specs(original,base=source.parent, chart_style=config.get('chart_style','auto'))
        self.md,editorial=without_notes(original)
        self.logs = []
        self.data = dict(docx=docx.name, sha256=sha256(docx.read_bytes()).hexdigest(),
                         source=source.name, source_sha256=sha256(source.read_bytes()).hexdigest(),
                         checks=self.logs, warnings=[], citations=[], expanded=[])
        with ZipFile(docx) as z:
            names = z.namelist()
            self.check('ZIP部件名称唯一及CRC', z.testzip() is None and len(names)==len(set(names)), len(names))
            self.parts = parts = {n:X.fromstring(z.read(n)) for n in names if n.endswith(('.rels','.xml'))}
            self.check('所有XML部件均可解析', True, len(parts))
            types = parts['[Content_Types].xml']
            ext = {i.get('Extension') for i in types if i.get('Extension')}
            ov = {i.get('PartName','').lstrip('/'):i.get('ContentType') for i in types if i.get('PartName')}
            self.check('内容类型及尾注声明', all(n in ov or n.split('.')[-1] in ext for n in names if n!='[Content_Types].xml')
                       and ov.get('word/endnotes.xml','').endswith('.endnotes+xml'))
            broken=[]
            for n,rels in parts.items():
                if not n.endswith('.rels'):
                    continue
                targets={}
                home = posixpath.dirname(posixpath.dirname(n))
                for rel in rels:
                    target = posixpath.normpath(posixpath.join(home,rel.get('Target'))).lstrip('/')
                    ident = rel.get('Id')
                    if ident in targets or target not in names or rel.get('TargetMode')=='External':
                        broken.append([n,ident,target])
                    targets[ident]=target
                if n=='word/_rels/document.xml.rels':
                    self.rids=targets
                    self.check('原生尾注关系', any(rel.get('Type','')==R[1:-1]+'/endnotes' and targets[rel.get('Id')]=='word/endnotes.xml' for rel in rels))
                if n!='_rels/.rels':
                    src=parts[posixpath.join(home,posixpath.basename(n)[:-5])]
                    for node in src.iter():
                        for k,v in node.attrib.items():
                            if k.startswith(R) and v not in targets:
                                broken.append([n,node.tag,v])
            self.check('包内关系闭合且无外部依赖', not broken, broken)
        self.body=parts['word/document.xml'].find(W+'body')
        self.data['figure_notes']=len(editorial)
        seen=re.findall(r'^<!-- 素材 F([A-Z0-9]+-\d+)｜.+? -->$',original,re.M)
        figure_numbers=re.findall(r'^(?:> \*\*|!\[|\*\*)图([A-Z0-9]+-\d+)',self.md,re.M)
        leaks=[p for p,t in parts.items() if p.startswith('word/') and
               re.search(r'素材 F[A-Z0-9]+-\d+｜作用：',''.join(t.itertext()))]
        self.check('图件说明与稿内图号对应，正文与其他Word部件不含编辑注释',
                   all(k in figure_numbers and k in seen for k in editorial) and not leaks,
                   dict(count=len(editorial),leaks=leaks))
        self.secs=list(split_sections(self.body))
        self.settings=parts['word/settings.xml']
        self.styles={attr(s,'styleId'):s for s in parts['word/styles.xml'].findall(W+'style')}
        self.instr=list(fields(self.body))
        self.visible=re.sub(r'^\x60{3}.*?^\x60{3}.*?$','',self.md,flags=re.M|re.S)
        self.headings=re.findall(r'^# (.+)$',self.visible,re.M)
        self.chapters=[i for i,name in enumerate(self.headings) if i and re.match(labels['chapter_pattern'],name)]
        self.first=self.chapters[0]
        for n,i in enumerate(self.chapters,1):
            raw=self.headings[i]
            m=re.match(labels['chapter_pattern'],raw)
            if m[1] not in (str(n),ordinal_cn(n)):
                raise ValueError('源文件章序与实际顺序不符 '+raw)
            self.headings[i]=raw[:m.start(1)]+ordinal_cn(n)+raw[m.end(1):]
        self.appendices=[name for name in self.headings[1:] if re.match(labels['appendix_pattern'],name)]
        self.titles=re.findall(r'^#{1,2} (.+)$',self.visible.split('\n# ',1)[0],re.M)
        self.skip={0}|{i for i,name in enumerate(self.headings) if name in self.indices}
        self.tabs=[n for blocks,_ in self.secs[1:] for n in blocks if n.tag==W+'tbl'
                   and not val(n,'tblPr/tblCaption').startswith(PANEL_TABLE)]
        from media_audit import inspect_media
        self.data['artwork']=inspect_media(docx,source,self.body,self.md,self.rids,config,specs)
        chart_check='、原生图表与内嵌工作簿' if self.data['artwork'].get('native_charts') else ''
        self.check('内嵌图片原始字节、关系、尺寸、分图布局、分题及矢量后备'+chart_check,
                   not self.data['artwork']['errors'],self.data['artwork']['errors'])

    def check(self, name, ok, detail=None):
        self.logs.append(dict(item=name,passed=bool(ok),detail=detail))

    def structural(self):
        st=self.settings
        self.check('Word兼容级别15，不强制打开即更新域',val(st,'updateFields') in ('','false','0') and
                   (st.find(W+'updateFields') is None or val(st,'updateFields') in ('false','0','off')) and
                   not any(attr(n,'dirty') in ('true','1') for e in self.parts.values() for n in e.iter(W+'fldChar')) and
                   any(attr(x,'name')=='compatibilityMode' and attr(x)=='15' for x in st.iter(W+'compatSetting')))
        self.check('域结果显示且目录缓存未隐藏',
                   (st.find(W+'showFieldCodes') is None or val(st,'showFieldCodes') in ('false','0','off')) and
                   all(not any(e.tag in (W+'vanish',W+'webHidden') and attr(e) not in ('0','false','off')
                       for e in p.iter()) for p in self.body.iter(W+'p')
                       if val(p,'pPr/pStyle').startswith(('TOC','TableofFigures'))))
        styles=set()
        for n,e in self.parts.items():
            if not n.startswith('word/'):
                continue
            for node in e.iter():
                if node.tag in {W+'pStyle',W+'rStyle',W+'tblStyle',W+'basedOn',W+'next'}:
                    styles.add(attr(node))
        self.check('样式引用均有定义', styles<=self.styles.keys(), sorted(styles-self.styles.keys()))
        self.check('正文末尾节及分节数量', self.body[-1].tag==W+'sectPr' and len(self.secs)==len(self.headings)==len(list(self.body.iter(W+'sectPr'))), len(self.secs))
        order='headerReference footerReference footnotePr endnotePr type pgSz pgMar paperSrc pgBorders lnNumType pgNumType cols formProt vAlign noEndnote titlePg textDirection bidi rtlGutter docGrid printerSettings sectPrChange'.split()
        errors=[]
        for i,(blocks,sec) in enumerate(self.secs):
            tags=[e.tag.split('}')[-1] for e in sec]
            if tags!=sorted(tags,key=order.index) or len(set(tags[4:]))!=len(tags[4:]):
                errors.append([i,tags])
            if any(val(sec,'pgMar',key)!=v for key,v in dict(top='1701',bottom='1701',left='1701',right='1701',header='1134',footer='1134').items()) or [val(sec,'pgSz',a) for a in ['w','h']]!=['11906','16838']:
                errors.append([i,'纸张或边距'])
            if val(sec,'type') not in ('','nextPage') or sec.find(W+'titlePg') is not None:
                errors.append([i,'不应强制奇数页或启用独立首页'])
        self.check('各节A4、四边30mm、眉脚20mm、分节属性顺序及下一页', not errors, errors)
        blocks=self.secs[0][0]
        s=''.join(text(x) for x in blocks)
        tpl=self.config['template']
        tables=[b for b in blocks if b.tag==W+'tbl']
        professional = 'degree_category_zh' in self.config['cover']
        field = 'professional_field' in self.config['cover']
        # Match labels, not user text that may itself mention a degree type.
        def label(page, row, cell):
            if len(tables) < page:
                return ''
            rows = tables[page - 1].findall(W+'tr')
            if len(rows) < row:
                return ''
            cells = rows[row - 1].findall(W+'tc')
            return text(cells[cell - 1]) if len(cells) >= cell else ''
        kind = '专业学位类别' if professional else '学科专业'
        heading = ('专业学位硕士学位论文MASTER THESIS FOR PROFESSIONAL DEGREE'
                   if professional else '硕士学位论文MASTER THESIS')
        self.check('封面学位类型与中文扉页的类别、领域一致',
                   label(1, 2, 1) == heading and label(1, 8, 2) == label(2, 15, 3) == kind
                   and label(2, 16, 1) == ('专业学位领域' if field else '提交论文日期'))
        slots=tpl['slots']
        pages={slot['page'] for slot in slots}
        active={};bad=[]
        for slot in slots:
            k=slot['key']
            tbl=tables[slot['page']-1]
            row=tbl.findall(W+'tr')[slot['row']-1]
            cell=row.findall(W+'tc')[slot['cell']-1]
            ps=cell.findall(W+'p')
            p=ps[slot['paragraph']-1] if slot['paragraph']<=len(ps) else None
            active.setdefault((slot['page'],k),[]).append(text(p) if p is not None else '')
        titles={'zh':('title_zh','title_zh_line2'),'en':('title_en_1','title_en_2')}
        counts={}
        for title,(lang,(first_key,last_key)) in zip(self.titles,titles.items()):
            represented=[p for p in pages if (p,first_key) in active]
            counts[lang]=sum(''.join(active[p,first_key]+active.get((p,last_key),[]))==title for p in represented)
            if not represented or counts[lang]!=len(represented):
                bad.append(lang)
        self.data['cover_title_matches']=counts
        self.check('封面及扉页的中英文题名、声明页和校徽',len(self.titles)==len(titles) and len(tables)==len(pages)
                   and not bad and all(marker in s for marker in tpl['declaration_anchors']) and
                   sum(1 for x in blocks for br in x.iter(W+'br') if attr(br,'type')=='page')==len(pages) and
                   sum(len(list(x.iter(W+'drawing'))) for x in blocks)==1 and any(n.startswith('word/media/') for n in self.rids.values()))
        marker=tpl['placeholder']
        vals={k:v.strip() or marker for k,v in self.config['cover'].items()}
        vals.update({k:v.format_map(vals) for k,v in tpl['computed'].items()})
        for (pg,k),got in active.items():
            if k=='discipline_en_line1':
                tail=active.get((pg,'discipline_en_line2'))
                if tail is None or ''.join(got+tail)!=vals['discipline_en']:
                    bad.append('discipline_en')
            elif k in vals and any(printed!=vals[k] for printed in got):
                bad.append(k)
        self.check('各封面栏位与配置相同，已移除说明气泡及绑定控件',not bad and
                   not any(i.tag.endswith('}AlternateContent') or i.tag==W+'sdt' for i in self.body.iter()),bad)
        self.data['cover_pending_positions']=sum(raw.count(marker) for entry in active.values() for raw in entry)
        self.data['cover_pending_fields']=[k for k in tpl['required_fields'] if not self.config['cover'].get(k,'').strip()
            or any(t in self.config['cover'][k] for t in tpl['unfilled_tokens'])]
        self.data['warnings'] += ['封面及扉页仍有待填字段，须与学籍、导师、日期等逐项核对。'] if self.data['cover_pending_positions'] else []
        self.check('偶奇页分离开关', st.find(W+'evenAndOddHeaders') is not None and val(st,'evenAndOddHeaders') not in ('0','false'))
        first=self.first
        mismatch=[]
        style_headers=[]
        log=[]
        for i,(blocks,sec) in enumerate(self.secs):
            hs={attr(r,'type'):self.parts[self.rids[r.get(R+'id')]] for r in sec.findall(W+'headerReference')}
            fs={attr(r,'type'):self.parts[self.rids[r.get(R+'id')]] for r in sec.findall(W+'footerReference')}
            fmt=val(sec,'pgNumType','fmt')
            start=val(sec,'pgNumType','start')
            name=self.headings[i]
            log.append(dict(section=name,odd=text(hs['default']) if hs else '',even=text(hs['even']) if hs else '',
                            fmt=fmt,start=start,delay=sec.find(W+'noEndnote') is not None))
            if not i:
                if hs or fs or start or fmt:
                    mismatch.append('封面或声明含眉脚或页码')
                continue
            even=name if i<first else self.config['even_header']
            if i in self.chapters or name in self.appendices:
                style_headers.append([name,list(fields(hs['default']))])
            if set(hs)!=set(fs) or set(hs)!={'default','even'} or plain(text(hs['default']))!=plain(name) or plain(text(hs['even']))!=plain(even):
                mismatch.append([name,'页眉或继承'])
            if any(val(h,'p/pPr/pStyle')!='Header' for h in hs.values()) or any(val(f,'p/pPr/pStyle')!='Footer' or [c.split()[0] for c,_ in fields(f)]!=['PAGE'] for f in fs.values()):
                mismatch.append([name,'页眉或页脚样式、PAGE域'])
            if fmt!=('upperRoman' if i<first else 'decimal') or start!=('1' if i in (1,first) else ''):
                mismatch.append([name,'页码及续编'])
        self.data['sections']=log
        self.check('各章及附录奇页页眉引用本章一级标题，缓存与源标题一致',
            all([c for c,_ in items]==[r'STYLEREF 1 \n','STYLEREF 1'] and
                plain(''.join(v for _,v in items))==plain(name)
                for name,items in style_headers),len(style_headers))
        self.data['header_counts']=dict(positions=sum(int(bool(r[side])) for r in log for side in ('odd','even')),
            unique_parts=len({x.get(R+'id') for x in self.body.iter(W+'headerReference')}))
        self.check('逐节逐面核对页眉、页脚PAGE、罗马与阿拉伯编号续排', not mismatch, mismatch)
        number=Counter(c.split()[0] for c,_ in self.instr)
        self.data['fields']=number
        patterns=[rf'TOC .*\\o\s+"1-{int(self.config["toc_depth"])}"']
        for k,letter in [('figure_list','图'),('table_list','表')]:
            if self.labels[k] in self.indices:
                patterns.append(r'TOC .*\\c\s+"?'+re.escape(self.config['numbering']['captions'][letter])+r'"?$')
        self.check('复杂域成对，目录级数及图表目录与配置一致',number['TOC']==len(self.indices) and
                   all(any(re.search(p,c) for c,_ in self.instr) for p in patterns),number)
        self.check('脚注与尾注分离，说明性脚注每页重排',val(st,'footnotePr/numFmt')=='decimalEnclosedCircleChinese' and val(st,'footnotePr/numRestart')=='eachPage' and
                   sorted(attr(e,'id') for e in self.body.iter(W+'footnoteReference'))==sorted(attr(e,'id') for e in self.parts['word/footnotes.xml'] if int(attr(e,'id'))>0))

    def endnotes(self):
        # 不依赖生成器映射，逐条从Markdown顺序重建序号和复引关系。
        keys={}; orig={}; groups=[]; repeated=Counter()
        fenced=False
        for ln,line in enumerate(self.md.splitlines(),1):
            if line.strip().startswith(chr(96)*3):
                fenced=not fenced
                continue
            if fenced:
                continue
            m=re.fullmatch(r'\[\^('+LABEL+r')\]: (.+)',line)
            if m:
                if m[1] in orig:
                    raise ValueError('重复文献键 '+m[1])
                orig[m[1]]=m[2].strip()
                continue
            for token in re.findall(r'(?:\[\^'+LABEL+r'\])+',re.sub(CODE_OR_MATH, '',line)):
                g=[]
                for k in re.findall(LABEL,token):
                    n=keys.setdefault(k,len(keys)+1)
                    repeated[n]+=1
                    g.append(n)
                groups.append(sorted(g))
        self.check('文献及引文键集合相同', bool(keys) and keys.keys()==orig.keys(),len(keys))
        ep=self.settings.find(W+'endnotePr')
        self.check('文档级节末尾注、十进制、从1连续编号',
                   [val(ep,k) for k in ('pos','numFmt','numStart','numRestart')]==['sectEnd','decimal','1','continuous'])
        refs=self.headings.index(self.labels['references'])
        dat=self.data['sections']
        ch=self.first
        self.check('第一章至致谢延后尾注，参考文献节承接，附录没有新增尾注',
                   all(row['delay']==(ch<=i<refs) for i,row in enumerate(dat)) and
                   all(not any(list(b.iter(W+'endnoteReference')) for b in blocks) for blocks,_ in self.secs[refs:]) and
                   plain(''.join(text(b) for b in self.secs[refs][0]))==plain(self.labels['references']) and
                   not list(self.body.iter(W+'suppressEndnotes')))
        notes=self.parts['word/endnotes.xml']
        actual=[int(attr(n,'id')) for n in self.body.iter(W+'endnoteReference')]
        expected=list(range(1,len(keys)+1))
        self.check('每篇只有一个原生尾注，首引顺序、标识和条目顺序均一致',
                   actual==expected and [int(attr(n,'id')) for n in notes]==[-1,0]+expected and
                   [attr(n,'id') for n in ep.findall(W+'endnote')]==['-1','0'])
        codes=[(c,v) for c,v in self.instr if c.startswith('NOTEREF ')]
        self.check('首引与题录均为原生尾注标记，复引按首引书签取号，无额外超链接',
                   native_citations(self.body,notes,expected,codes),len(codes))
        observed=[]; expanded=[]; ok=True
        for p in self.body.iter(W+'p'):
            res=''
            for r in p.iter(W+'r'):
                if val(r,'rPr/rStyle')=='EndnoteReference':
                    ok &= val(r,'rPr/vertAlign')=='superscript' and r.find(W+'rPr/'+W+'vanish') is None
                    res+=text(r)+attr(r.find(W+'endnoteReference'),'id')
            if not res:
                continue
            if not re.fullmatch(r'(?:\[\d+(?:-\d+)?(?:, \d+(?:-\d+)?)*\])+',res):
                ok=False
            for cluster in re.findall(r'\[([^\]]+)\]',res):
                nums=[]
                for pair in cluster.split(', '):
                    a,b=[int(x) for x in (pair.split('-') if '-' in pair else [pair,pair])]
                    nums+=range(a,b+1)
                observed.append(nums)
                if any(int(y)==int(x)+1 for x,y in re.findall(r'(\d+), (\d+)',cluster)):
                    expanded.append('['+cluster+']')
        self.data['expanded']=expanded
        self.data['groups']=len(groups)
        self.data['citations_total']=sum(map(len,groups))
        self.check('方括号、序号、连字符及分隔符上标，逐组还原与原文一致',
                   ok and observed==groups, dict(groups=len(observed),expanded=expanded))
        failures=[]
        field_count=Counter(int(v) for _,v in codes)
        for k,n in keys.items():
            note=notes[n+1]
            if (text(note)!='[]'+orig[k] or len(list(note.iter(W+'endnoteRef')))!=1 or
                    val(note,'p/pPr/pStyle')!='EndnoteText' or len(list(note.iter(W+'tab')))!=1):
                failures.append(k)
            self.data['citations'].append(dict(key=k,number=n,repeated=repeated[n]-1,
                                               noteref=field_count[n],title=orig[k]))
        self.check('尾注著录与Markdown定义逐字相符，编号为原生标记加方括号',not failures,failures)
        if expanded:
            self.data['warnings'].append('少数连续组保留逐号表示，以保证中间首次引用的尾注标记可见。')

    def typography(self):
        s=self.styles
        def test(sid,fs,align,pre=0,post=0,indent=0,font='宋体',single=False):
            e=s[sid]
            return (val(e,'pPr/jc')==align and val(e,'rPr/sz')==str(fs) and
                    val(e,'rPr/rFonts','ascii')=='Times New Roman' and val(e,'rPr/rFonts','eastAsia')==font and
                    val(e,'pPr/ind','firstLineChars')==str(indent) and
                    [val(e,'pPr/spacing',key) for key in ('before','after','line','lineRule')]==
                    [str(pre*20),str(post*20),'240' if single else '400','auto' if single else 'exact'])
        self.check('正文及中英摘要小四、首行2字符、两端对齐、固定20磅，附录五号',
                   all(test(i,24,'both',indent=200) for i in ('Normal','AbstractZH','AbstractEN')) and
                   (not self.appendices or test('AppendixBody',21,'both',indent=200)))
        words={}; kw_ok=True
        for lang in ('zh','en'):
            k='Key'+lang.upper()
            tag=self.labels['keywords_'+lang]
            idx=self.headings.index(self.labels['abstract_'+lang])
            ps=[p for p in self.secs[idx][0] if val(p,'pPr/pStyle')==k]
            source=self.visible.split('\n# '+self.labels['abstract_'+lang]+'\n',1)[1].split('\n# ',1)[0].strip().splitlines()[-1]
            raw=text(ps[0]) if len(ps)==1 else ''
            words[lang]=[w.strip() for w in re.split('[;；]',raw.removeprefix(tag))]
            kw_ok &= (val(s[k],'pPr/spacing','before')=='400' and int(val(s[k],'pPr/ind','hanging'))>0 and
                      source.startswith('**'+tag+'**') and raw.startswith(tag) and
                      plain(raw)==plain(source.replace('**','')) and all(words[lang]))
        self.data['keyword_counts']={k:len(v) for k,v in words.items()}
        self.check('中英文关键词与摘要末行一致、数目匹配、空一行且悬挂',kw_ok and
                   3<=len(words['zh'])==len(words['en'])<=5,self.data['keyword_counts'])
        self.check('前置标题及标题1至4的黑体字号、对齐、段距、级别',
                   test('FrontTitle',30,'center',24,18,font='黑体') and
                   all(test(f'Heading{i}',fs,'center' if i==1 else 'left',before,after,font='黑体') and
                       val(s[f'Heading{i}'],'pPr/outlineLvl')==str(i-1)
                       for i,(fs,before,after) in enumerate(((30,24,18),(28,18,6),(28,12,6),(24,12,6)),1)))
        self.check('标题1至4直接格式清零左缩进与首行缩进',all(
            val(p,'pPr/ind',k)=='0' for p in self.body.iter(W+'p')
            if val(p,'pPr/pStyle') in {f'Heading{i}' for i in range(1,5)}
            for k in ('left','leftChars','firstLine','firstLineChars')))
        specs=[(0,''),(840,432),(1464,600),(1464,768)]
        self.check('一级目录齐左、下级悬挂、点引导符、右制表位和字体行距',all(
            val(s[f'TOC{i}'],'pPr/ind','left')==str(left) and
            val(s[f'TOC{i}'],'pPr/ind','hanging')==str(hang) and
            (i!=1 or val(s['TOC1'],'pPr/ind','firstLine')=='0') and
            [[attr(tab,k) for k in ('pos','val','leader')]
             for tab in s[f'TOC{i}'].findall(W+'pPr/'+W+'tabs/'+W+'tab')]==[['8494','right','middleDot']] and
            val(s[f'TOC{i}'],'pPr/spacing','line')=='400' and val(s[f'TOC{i}'],'pPr/spacing','lineRule')=='exact' and
            val(s[f'TOC{i}'],'rPr/sz')=='24' and
            val(s[f'TOC{i}'],'rPr/rFonts','eastAsia')==('黑体' if i==1 else '宋体')
            for i,(left,hang) in enumerate(specs,1)))
        self.check('五号页眉0.75磅单横线、小五页码，均居中无缩进',test('Header',21,'center') and test('Footer',18,'center') and
                   val(s['Header'],'pPr/pBdr/bottom')=='single' and val(s['Header'],'pPr/pBdr/bottom','sz')=='6')
        self.check('图表题注及图片行五号单倍行距、居中无首行缩进、段前后间距',
                   test('FigureCaption',21,'center',6,12,single=True) and test('TableCaption',21,'center',12,6,single=True)
                   and test('FigurePlaceholder',21,'center',6,0,single=True)
                   and test('TableText',21,'center',single=True) and test('TableHeader',21,'center',single=True))
        no_indent=('left','leftChars','firstLine','firstLineChars','hanging','hangingChars')
        checked=Counter()
        invalid=[]
        for p in self.body.iter(W+'p'):
            sid=val(p,'pPr/pStyle')
            if sid not in ('FigurePlaceholder','FigurePanel','FigureCaption','PanelCaption','PanelPending','TableCaption'):
                continue
            checked[sid]+=1
            if (val(s[sid],'pPr/jc')!='center' or val(p,'pPr/jc') not in ('','center') or
                any(val(q,'pPr/ind',k) not in ('','0') for q in (s[sid],p) for k in no_indent) or
                any(e.tag==W+'tab' for e in p.iter()) or
                (sid=='PanelCaption' and (val(s[sid],'rPr/sz')!='21' or
                   any(c.startswith('SEQ ') for c,_ in fields(p))))):
                invalid.append([sid,text(p)[:36]])
        self.data['caption_styles']=checked
        self.check('逐段核对图题、分题、表题和行内图的居中与零缩进，分题不另编号',
                   not invalid and checked['PanelCaption']==self.data['artwork']['panels'],
                   dict(counts=checked,errors=invalid[:8]))
        self.check('公式单倍行距、居中及右对齐制表位',test('Equation',24,'left',6,6,single=True) and
                   [attr(k) for k in s['Equation'].iter(W+'tab')]==['center','right'])
        e=s['EndnoteText']
        self.check('尾注编号基线，五号、悬挂、两端对齐、段内不分页',
                   val(e,'rPr/sz')=='21' and val(e,'rPr/vertAlign')=='baseline' and val(e,'pPr/jc')=='both' and
                   e.find(W+'pPr/'+W+'keepLines') is not None and
                   val(e,'pPr/ind','hanging')==val(e,'pPr/ind','left')==val(e,'pPr/tabs/tab','pos')!='')

    @staticmethod
    def number_span(p,name,expected,cached):
        capture=None
        part=X.Element(W+'p')
        for node in p:
            if node.tag==W+'bookmarkStart' and attr(node,'name')==name:
                capture=attr(node,'id')
            elif capture is not None:
                if node.tag==W+'bookmarkEnd' and attr(node,'id')==capture:
                    try:
                        return text(part)==cached and seq_fields(part)==expected
                    except ValueError:
                        return False
                part.append(node)
        return False

    def numbering(self):
        roots=(self.body,self.parts['word/endnotes.xml'])
        starts=[b for root in roots for b in root.iter(W+'bookmarkStart')]
        names={attr(b,'id'):attr(b,'name') for b in starts}
        ends=[attr(e,'id') for root in roots for e in root.iter(W+'bookmarkEnd')]
        self.check('书签名和标识唯一，起止配对',len(names)==len(set(names.values()))==len(starts)
                   and sorted(names)==sorted(ends),len(names))
        wanted={}
        for kind,pat in [('Fig',r'^(?:> \*\*|!\[|\*\*)图([A-Z0-9]+-\d+)'),('Tab',r'^\*\*表([A-Z0-9]+-\d+)'),('Eq',r'\\tag\{([A-Z0-9]+-\d+)\}')]:
            for num in re.findall(pat,self.md,re.M):
                wanted[kind+'_'+num.replace('-','_')]=num
        actual={}
        fail=[]
        scope={}
        dynamic=[]
        counters=Counter()
        headings={}
        targets=set(self.heading_refs)
        ids=self.config['numbering']
        self.labels_by_p={}
        numbering=self.parts['word/numbering.xml']
        styles={attr(st,'styleId'):st for st in self.parts['word/styles.xml']}
        lists={attr(n,'numId'):val(n,'abstractNumId') for n in numbering.findall(W+'num')}
        for n in (['1','2'] if self.appendices else ['1']):
            specs=numbering.findall(f"{W}abstractNum[@{W}abstractNumId='{n}']/{W}lvl")
            if lists.get(n)!=n or len(specs)!=4:
                dynamic.append(['多级列表',n])
            for i,spec in enumerate(specs):
                fmt='chineseCountingThousand' if n=='1' else 'upperLetter'
                label=('第%1章' if n=='1' else '附录%1') if not i else '.'.join('%'+str(j+1) for j in range(i+1))
                style='Heading'+str(i+1)
                if (attr(spec,'ilvl')!=str(i) or val(spec,'start')!='1' or
                        val(spec,'numFmt')!=('decimal' if i else fmt) or val(spec,'lvlText')!=label or
                        (spec.find(W+'isLgl') is not None)!=bool(i and n=='1') or
                        (n=='1' and (val(spec,'pStyle')!=style or
                         val(styles[style],'pPr/numPr/ilvl')!=str(i) or val(styles[style],'pPr/numPr/numId')!=n))):
                    dynamic.append([n,style,label])
        for i,(blocks,_) in enumerate(self.secs):
            title=self.headings[i]
            is_app=title in self.appendices
            if i not in self.chapters and not is_app:
                for p in blocks:
                    if val(p,'pPr/pStyle').startswith('Heading') and val(p,'pPr/numPr/numId')!='0':
                        dynamic.append([text(p),'无编号标题'])
                continue
            pos=(self.appendices.index(title) if is_app else self.chapters.index(i))+1
            kind='appendix' if is_app else 'chapter'
            prefix=chr(64+pos) if is_app else str(pos)
            printed=prefix if is_app else ordinal_cn(pos)
            sections=[0]*5
            serial=Counter()
            for p in blocks:
                style=val(p,'pPr/pStyle')
                if style in ('FigureCaption','TableCaption','Equation'):
                    serial[style]+=1
                    scope[p]=(prefix,serial[style])
                    counters[kind+'_prefix']+=1
                    continue
                if not re.fullmatch(r'Heading[1-4]',style):
                    continue
                level=int(style[-1])
                counters[style]+=1
                if level==1:
                    lead=re.match(self.labels[kind+'_pattern'],title)[0].rstrip()
                else:
                    sections[level]+=1
                    sections[level+1:]=[0]*(4-level)
                    lead=prefix+''.join('.'+str(t) for t in sections[2:level+1])
                self.labels_by_p[p]=lead+' '
                name='Sec_'+(prefix if level==1 else lead.replace('.','_'))
                if name in targets:
                    cached=printed if level==1 else lead
                    if self.number_span(p,name,[],text(p)):
                        headings[name]=cached
                if (list(fields(p)) or not text(p).strip() or
                     val(p,'pPr/numPr/numId')!=('2' if is_app else '1') or
                     val(p,'pPr/numPr/ilvl')!=str(level-1) or any(t<1 for t in sections[2:level+1])):
                    dynamic.append([text(p),style])
        actual_refs=[code.split()[1] for code,_ in self.instr if code.startswith('REF Sec_')]
        self.check('章节书签覆盖原生列表标题，逐条核对装配稿与章节REF的顺序',
                   set(headings)==targets=={k for k in names.values() if k.startswith('Sec_')}
                   and actual_refs==self.heading_refs,
                   dict(expected=len(self.heading_refs),fields=len(actual_refs),targets=len(headings)))
        self.data['dynamic_numbers']=counters
        self.check('中文章序、附录字母与节号按实际顺序递增，父级编号只读复用',not dynamic,dynamic[:5])
        for p in self.body.iter(W+'p'):
            style=val(p,'pPr/pStyle')
            if style not in ('FigureCaption','TableCaption','Equation'):
                continue
            start=next((b for b in p.iter(W+'bookmarkStart') if attr(b,'name') in wanted),None)
            if start is None:
                fail.append(text(p)[:50])
                continue
            name=attr(start,'name')
            num=wanted[name]
            captured=None
            for node in p:
                if node is start:
                    captured=''
                if node.tag==W+'bookmarkEnd' and attr(node,'id')==attr(start,'id'):
                    break
                if captured is not None:
                    captured+=text(node)
            actual[name]=captured
            typ=ids['captions'][{'Fig':'图','Tab':'表','Eq':'式'}[name.split('_')[0]]]
            seqs=seq_fields(p)
            chapter,serial=scope.get(p,('',0))
            expected=[('SEQ '+typ+r' \s 1 \* ARABIC',str(serial))]
            codes=[(' '.join(c.split()),v) for c,v in fields(p) if c.startswith(('IF ','STYLEREF '))]
            conversion=[]
            if chapter.isdigit():
                last=max(len(self.chapters),10)
                for a in range(1,last+1,10):
                    b=min(last,a+9)
                    conversion.extend([(r'STYLEREF 1 \s','')]*(b-a+1))
                    for k in range(b,a-1,-1):
                        code=f'IF = "{ordinal_cn(k)}" "{k}"'+(' ""' if k==b else '')
                        conversion.append((code,chapter if k==a and a<=int(chapter)<=b else ''))
            else:
                conversion=[(r'STYLEREF 1 \s',chapter)]
            if (seqs!=expected or codes!=conversion or num!=f'{chapter}-{serial}' or
                    val(p,'pPr/ind','firstLineChars') not in ('','0')):
                fail.append(name)
        count=len(wanted)
        self.check('题注与公式复用章号或附录号，分章重置序号，数字书签覆盖完整编号',
                   wanted==actual and not fail and self.data['fields']['SEQ']==count,
                   dict(errors=fail,diff=sorted(set(wanted.items())^set(actual.items()))[:10]))
        refs=Counter()
        fail=[]
        for code,v in self.instr:
            if code.startswith('REF '):
                t=code.split()[1]
                refs[t]+=1
                switches=[r'\n',r'\t',r'\h'] if t.startswith('Sec_') else [r'\h']
                if wanted.get(t,headings.get(t))!=v or code.split()[2:]!=switches:
                    fail.append(t)
            if code.startswith('PAGEREF ') and code.split()[1] not in names.values():
                fail.append(code)
        self.check('REF目标、缓存与题注一致，目录链接无悬空目标',
                   not fail and all(attr(h,'anchor') in names.values() for h in self.body.iter(W+'hyperlink')),fail)
        self.data['unreferenced']=sorted(wanted.keys()-refs.keys())
        if self.data['unreferenced']:
            self.data['warnings'].append('未在其他段落找到显式REF的题注或公式编号有'+', '.join(self.data['unreferenced'])+'。')
        self.data['labels']=Counter(k.split('_')[0] for k in wanted)
        front=[self.headings[i] for i,(blocks,_) in enumerate(self.secs) if 0<i<self.first for b in blocks if b.tag==W+'tbl']
        self.data['table_counts']=dict(total=len(self.tabs),numbered=self.data['labels']['Tab'],front=front)
        self.check('题注表与前置表数量合计一致',len(self.tabs)==len(front)+self.data['labels']['Tab'],self.data['table_counts'])
        invalid=[]
        for i,table in enumerate(self.tabs):
            rows=table.findall(W+'tr')
            grid=[int(attr(c,'w')) for c in table.find(W+'tblGrid')]
            bd=table.find(W+'tblPr/'+W+'tblBorders')
            if (sum(grid)>8505 or any(val(bd,k)!='single' or val(bd,k,'sz')!='12' for k in ('top','bottom')) or
                    any(val(bd,k) not in ('nil','none','') for k in ('left','right','insideH','insideV')) or
                    val(table,'tblPr/jc')!='center'):
                invalid.append([i+1,'边框、对齐或列宽'])
            if not rows or rows[0].find(W+'trPr/'+W+'tblHeader') is None:
                invalid.append([i+1,'无重复表头'])
            for j,row in enumerate(rows):
                cells=row.findall(W+'tc')
                if len(cells)!=len(grid) or any(val(c,'tcPr/vAlign')!='center' for c in cells):
                    invalid.append([i+1,j+1,'列数或垂直居中'])
                if j==0 and any(val(c,'tcPr/tcBorders/bottom','sz')!='6' or val(c,'tcPr/tcBorders/bottom')!='single' for c in cells):
                    invalid.append([i+1,'表头下边线'])
        self.check('三线表上下1.5磅、表头下0.75磅、单元格垂直居中、宽度及重复表头',not invalid,dict(count=len(self.tabs),errors=invalid[:10]))

    def source(self):
        # 从源稿独立提取每个段落和每个单元格。题名、自动目录及尾注另行检查。
        expected=[]; head=[]; skip=True; forms=[]
        def normalized(s):
            return plain(s.replace('（','(').replace('）',')'))
        def push(t):
            def clean(m):
                if m[0].startswith(chr(96)):
                    return m[0][1:-1]
                if m[0] == r'\$':
                    return '$'
                if m[0] == '\\\\':
                    return m[0]
                if m[0].startswith('$'):
                    forms.append(m[0][1:-1])
                return ''
            t=re.sub(CODE_OR_MATH+r'|\[\^(?:'+LABEL+r'|\d+)\]|\*\*',clean,t)
            if normalized(t):
                expected.append(normalized(t))
        image_rows=[p for p in self.body.iter(W+'p') if val(p,'pPr/pStyle')=='FigurePlaceholder']
        panel_rows=[p for p in self.body.iter(W+'p') if val(p,'pPr/pStyle') in ('FigurePanel','PanelPending')]
        panel_count=group_count=0
        i_img=0
        lines=self.md.splitlines()+['']
        in_block=False
        section=-1
        for idx,line in enumerate(lines[:-1]):
            line=line.strip()
            if line.startswith(chr(96)*3):
                in_block=not in_block
                continue
            if in_block:
                if line:
                    expected.append(normalized(line))
                continue
            if line.startswith('# '):
                section+=1
                skip=section in self.skip
            if skip or not line or re.match(r'^\[\^[^]]+\]:',line):
                continue
            if line.startswith('#'):
                level,title=line.split(' ',1)
                if level=='#' and section in self.chapters:
                    title=self.headings[section]
                if section>=self.first:
                    head.append((len(level),normalized(title)))
                push(title)
            elif line.startswith('|'):
                if not re.match(r'^\|\s*:?-+',line):
                    for cell in line.strip('|').split('|'):
                        push(cell)
            elif line.startswith('<!-- 分图 '):
                group_count+=1
            elif line.startswith('**图'):
                push(line[2:-2])
            elif line.startswith(('![（','![(')):
                caption=re.fullmatch(r'!\[([^\]]+)\]\([^()]*\)',line)[1]
                if val(panel_rows[panel_count],'pPr/pStyle')=='PanelPending': push('【待补】')
                push(caption)
                panel_count+=1
            elif line.startswith('![图'):
                num,cap,addr = re.fullmatch(r'!\[(图[A-Z0-9]+-\d+)\s+([^\]]+)\]\(([^()]*)\)',line).groups()
                note = re.fullmatch(r'<!--\s*待绘[：:]\s*(.*?)\s*-->',lines[idx+1].strip())
                if image_rows[i_img].find('.//'+W+'drawing') is None:
                    push((note and note[1]) or cap)
                elif not addr.strip():
                    raise ValueError('缺少图片源地址 '+num)
                i_img+=1
                push(num+cap)
            elif re.fullmatch(r'<!--\s*待绘[：:]\s*(.*?)\s*-->',line):
                continue
            elif line.startswith('$$'):
                forms.append(line.strip('$'))
                push('('+re.search(r'\\tag\{(.+?)\}',line)[1]+')')
            else:
                push(line.removeprefix('> '))
        actual=[]; headings=[]; math=[]
        for i,(blocks,_) in enumerate(self.secs):
            if i in self.skip:
                continue
            for b in blocks:
                for p in b.iter(W+'p'):
                    st=val(p,'pPr/pStyle')
                    s=normalized(''.join(text(x) for x in p.findall(W+'r') if val(x,'rPr/rStyle')!='EndnoteReference'))
                    if st.startswith('Heading'):
                        s=normalized(self.labels_by_p.get(p,'')+s)
                        headings.append((int(st[-1]),s))
                    if st=='FigurePlaceholder':
                        s=s.removeprefix(self.labels['figure_placeholder'])
                    if s:
                        actual.append(s)
                    for f in p.iter(M+'oMath'):
                        math.append(plain(''.join(t.text or '' for t in f.iter(M+'t'))))
        self.check('章节、附录及结尾标题顺序和级别逐项相符',head==headings,
                   dict(count=len(headings),diff=list(set(head)^set(headings))[:10]))
        t=self.data['title_counts']=dict(outline=len(re.findall(r'^#{1,4} ',self.visible,re.M)),
             titles=len(self.titles),front=sum(val(p,'pPr/pStyle')=='FrontTitle' for p in self.body.iter(W+'p')),
             main=len(headings),chapters=len(self.chapters),appendices=len(self.appendices),
             toc=sum(level<=self.config['toc_depth'] for level,name in headings))
        toc_i=self.headings.index(self.labels['toc'])
        targets={attr(b,'name'):self.labels_by_p.get(p,'')+text(p) for p in self.body.iter(W+'p') for b in p.iter(W+'bookmarkStart')
                 if attr(b,'name').startswith('_Toc')}
        pages={}; mismatches=[]; anchors=[]
        by_section={}
        links=[]
        for i in range(1,self.first):
            if self.headings[i] not in self.indices:
                continue
            by_section[self.headings[i]]=[]
            for p in self.secs[i][0]:
                for x in p.iter(W+'hyperlink'):
                    anchor=attr(x,'anchor')
                    anchors.append(anchor)
                    by_section[self.headings[i]].append(anchor)
                    nested=list(fields(x))
                    title=text(x)
                    if nested:
                        code,page=nested[0]
                        if (len(nested)!=1 or code.split()[:2]!=['PAGEREF',anchor] or not re.fullmatch('[1-9][0-9]*',page)
                             or not title.endswith(page) or len(list(x.iter(W+'tab')))!=1):
                            mismatches.append(anchor)
                        pages[anchor]=page
                        title=title.removesuffix(page)
                    if targets.get(anchor)!=title:
                        mismatches.append(anchor)
                    if i==toc_i:
                        links.append(normalized(title))
        self.data['index_counts']=dict(links=len(anchors),page_fields=len(pages),missing_pages=len(anchors)-len(pages))
        self.data['directory_entries']={k:len(v) for k,v in by_section.items()}
        expect_lists={}
        for key,prefix in (('figure_list','_TocFig_'),('table_list','_TocTab_')):
            label=self.labels[key]
            if label in self.indices:
                expect_lists[label]=[k for k in targets if k.startswith(prefix)]
        self.check('图目录及表目录只含父题，缓存目标与各章题注一一对应且顺序相符',
                   all(by_section.get(label)==values for label,values in expect_lists.items()),
                   self.data['directory_entries'])
        self.check('目录书签独立于图表数字引用，链接、标题与页码域一致',
                   not mismatches and len(set(anchors))==len(anchors) and
                   len(pages)==sum(c.startswith('PAGEREF ') for c,v in self.instr),mismatches[:10])
        self.check('完整提纲、前置部分、标题样式与目录缓存',t['outline']==t['titles']+t['front']+t['main']
                   and links==[name for level,name in headings if level<=self.config['toc_depth']]
                   and self.headings[1:self.first]==[self.labels[k] for k in self.labels['front_order']],t)
        structural=self.data['structural_sections']=[]
        problems=[]
        for rule in self.config.get('structural_sections',[]):
            chapter=rule['chapter']
            if not 1<=chapter<=len(self.chapters):
                problems.append([chapter,'未找到对应章'])
                continue
            blocks=self.secs[self.chapters[chapter-1]][0]
            starts=[k for k,p in enumerate(blocks) if val(p,'pPr/pStyle')=='Heading2']
            labels=[re.sub(r'^\d+\.\d+\s+','',text(blocks[k])) for k in starts]
            previous=-1
            for title in rule['titles']:
                if labels.count(title)!=1 or labels.index(title)<=previous:
                    problems.append([chapter,title,'标题缺少、重复或次序错误'])
                    continue
                previous=labels.index(title)
                begin=starts[previous]
                stop=starts[previous+1] if previous+1<len(starts) else len(blocks)
                count=sum(1 for p in blocks[begin+1:stop] if p.tag==W+'p' and
                          val(p,'pPr/pStyle') in ('','Normal') and text(p).strip())
                hit=self.labels_by_p.get(blocks[begin],'')+text(blocks[begin])
                structural.append(dict(title=hit,paragraphs=count))
                if not count or (self.config['toc_depth']>=2 and normalized(hit) not in links):
                    problems.append([chapter,title,'缺少独立正文或目录项'])
            if rule.get('last') and previous!=len(starts)-1:
                problems.append([chapter,'章末指定栏目位置不符'])
        if self.config.get('structural_sections'):
            self.check('配置指定的结构栏目独立成节，正文非空、顺序及目录相符',not problems,problems)
        self.check('父题计数与单图及分图组一致，分图逐项对应且绘图标识无重复',
                   i_img==len(image_rows) and i_img+group_count==self.data['labels']['Fig'] and
                   panel_count==len(panel_rows) and
                   len({e.get('id') for e in self.body.iter() if e.tag.endswith('}docPr')})==len(list(self.body.iter(W+'drawing'))),
                   dict(figures=i_img+group_count,groups=group_count,panels=panel_count,
                        inline=sum(p.find('.//'+W+'drawing') is not None for p in image_rows+panel_rows)))
        self.check('段落和单元格文字顺序对照，排除空白、Markdown标记和括号全半角，公式和引文另验',
                   expected==actual,dict(expected=len(expected),actual=len(actual),
                                         missing=[s[:60] for s in list((Counter(expected)-Counter(actual)).elements())[:5]],
                                         extra=[s[:60] for s in list((Counter(actual)-Counter(expected)).elements())[:5]]))
        formulae=[norm_formula(f) for f in forms]
        self.check('逐个Office Math核对符号及操作数顺序，不评估数学推导或视觉布局',formulae==math,
                   dict(expected=len(formulae),actual=len(math),diff=[(a,b) for a,b in zip(formulae,math) if a!=b][:5]))
        selected='\n'.join(block for i,block in enumerate(re.split(r'^# .+$',self.visible,flags=re.M)[1:]) if i not in self.skip)
        source_refs=re.sub(r'^\$\$.*?\$\$\s*$|'+CODE_OR_MATH, '',selected,flags=re.M)
        source_refs=re.sub(r'^(?:> \*\*|!\[|\*\*)图[A-Z0-9]+-\d+|^\*\*表[A-Z0-9]+-\d+|^\[\^.*$', '',source_refs,flags=re.M)
        source_refs=re.sub(r'^<!--.*?-->\s*$','',source_refs,flags=re.M)
        source_refs=re.sub(r'^(!\[[^\]]+\])\([^()]*\)$',r'\1',source_refs,flags=re.M)
        need=Counter(({'图':'Fig','表':'Tab','式':'Eq'}[k]+'_'+n.replace('-','_'))
                     for k,n in re.findall(r'([图表]|式(?=[(（]))[(（]?([A-Z0-9]+-\d+)',source_refs))
        need.update(self.heading_refs)
        found=Counter(c.split()[1] for c,v in self.instr if c.startswith('REF '))
        self.check('正文、附录及表格内引用编号与REF域逐目标对照',need==found,
                   dict(matches=sum(need.values()),fields=self.data['fields']['REF'],missing=need-found,extra=found-need))
        from media_audit import sources
        grouped=sources(self.md)
        references=re.findall(r'图([A-Z0-9]+-\d+)[（(]([a-z])[）)]',source_refs)
        invalid=[(k,v) for k,v in references if k not in grouped or not grouped[k]['grid'] or
                 ord(v)-ord('a')>=len(grouped[k]['assets'])]
        self.data['panel_references']=dict(count=len(references),unresolved=invalid)
        self.check('逐项核对正文显式分图字母及父题号',not invalid,self.data['panel_references'])
        # Prose may cite external manuals as well as thesis sections. Flag uncertain targets
        # for a human reviewer without rewriting references or treating them as Word REF fields.
        titles=dict(re.findall(r'^#{2,4} ((?:[A-Z]|\d+)(?:\.\d+)+)\s+(.+)$',self.visible,re.M))
        pointers=[]
        for match in re.finditer(r'第((?:[A-Z]|\d+)(?:\.\d+)+)节',source_refs):
            sample=source_refs[max(0,match.start()-16):match.end()+36].replace('\n',' ')
            pointers.append(dict(number=match[1],target=titles.get(match[1]),context=sample))
        self.data['section_mentions']=pointers
        unmatched=sorted({item['number'] for item in pointers if not item['target']})
        if unmatched:
            self.data['warnings'].append('普通文字中出现未匹配本稿小标题的节号'+
                '、'.join(unmatched)+'。可能是外部资料章节，详见section_mentions中的上下文。')


    def write(self,out):
        d=self.data
        d['ok']=all(row['passed'] for row in self.logs)
        d['warnings'] += [
            '未执行渲染、Word打开或更新域。检查目录标题与书签的对应关系，不推算页数。',
            '字体实际安装、封面换行、中文摘要是否限一页、图表题注跨行缩进、跨页续表及页眉实际位置需要目视复核。',
            '封面至声明单面，摘要到缩略词表按部分分别起纸。前置部分若为奇数页，须在印刷时留空背面，避免Word插空白页影响罗马编号。正文起双面续排。',
            '插图占位及待补内容需完成后另行验收。脚本不验证文献真实性、实验数据、推导结论或学籍信息。',
            '对照针对生成器支持的Markdown语法，未执行完整ECMA架构验证。'
        ]
        out.mkdir(exist_ok=True,parents=True)
        (out/'word_audit.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        t=d['title_counts']; tables=d['table_counts']; headers=d['header_counts']
        charts=d['artwork'].get('native_charts',0)
        objects=f'个图形对象，其中可编辑图表{charts}个' if charts else '个图片对象'
        rows=['# 硕士论文Word独立核验','',
              '仅进行离线结构和内容对照，尚未在Word中目视检查。'+
              f'共{len(self.logs)}项，其中{sum(r["passed"] for r in self.logs)}项通过。','',
              '稿件SHA-256为'+d['source_sha256']+'。','', 'Word文件SHA-256为'+d['sha256']+'。','',
              f'完整Markdown提纲有{t["outline"]}项，包含中英文题名{t["titles"]}项、前置标题{t["front"]}项和Word标题1至4共{t["main"]}项。正文共{t["chapters"]}章，含{t["appendices"]}份附录。按{self.config["toc_depth"]}级显示的正文目录有{t["toc"]}项。','',
              f'中文关键词{d["keyword_counts"]["zh"]}个，英文关键词{d["keyword_counts"]["en"]}个。共有{len(d["sections"])}节，奇偶页眉共引用{headers["positions"]}次，使用{headers["unique_parts"]}个独立页眉部件。封面与扉页待填位置共{d["cover_pending_positions"]}处。','',
              f'封面后共有{tables["total"]}张表，其中{tables["numbered"]}张带编号。前置部分另有{len(tables["front"])}张表（{"、".join(tables["front"])}）。','',
              f'主目录、图目录和表目录共{d["index_counts"]["links"]}个跳转链接。','',
              f'Markdown含{d["figure_notes"]}条图件素材说明。转换时保留图件、待绘要求与题注，独立检查另行核对编辑注释是否误入Word。','',
              f'编号图共{d["labels"]["Fig"]}幅，其中分图组{d["artwork"]["groups"]}幅，含{d["artwork"]["panels"]}个分题。实际嵌入{d["artwork"]["embedded"]}{objects}。无框布局表与兼容用EMF不另计作论文表格或插图。','',
              f'正文及附录中有{len(d["section_mentions"])}处文字形式的节号指代，已列出对应标题与上下文，供改动章节后核对。匹配编号不等同于语义一致。','',
              '校方规范所附示例中，目录第1至3级的左缩进与悬挂缩进分别为840/840、840/432、1464/600，单位为二十分之一磅。相减后首行分别距左边界0、20.4、43.2磅。第4级为预留样式。正文标题单独设零缩进。','',
              '## 编号的来源','',
              f'已核对{d["fields"]["SEQ"]}个SEQ域。正文{d["dynamic_numbers"]["chapter_prefix"]}处图表式编号复用本章序号，附录{d["dynamic_numbers"]["appendix_prefix"]}处复用附录字母。每类序号在一级标题后重新起算。','',
              '正文章节使用同一套多级列表。题注读取一级标题序号，通过条件域转换中文章号。校验覆盖列表、转换域、缓存与书签，未调用Word刷新域。','',
              '## 待核实与限制',''] + ['- '+w for w in d['warnings']]
        if d['structural_sections']:
            rows+=['','## 独立结构栏目','',
                   '按本稿配置核对独立二级标题和对应正文。完整栏目为'+
                   '、'.join(item['title'] for item in d['structural_sections'])+'。']
        rows+=['','## 引文顺序','',
               f'按正文首现编排{len(d["citations"])}条原生尾注，{d["groups"]}处共{d["citations_total"]}篇次，复引域{d["fields"]["NOTEREF"]}个。'
               '连续引文区间中的重复引用按实际篇次统计，域数只计可见端点。',
               '', '连续首引保留逐号书写的组为'+('、'.join(d['expanded']) if d['expanded'] else '零')+'。','',
               '|源键|Word编号|复引次数|NOTEREF域|','|---|---:|---:|---:|']
        rows.extend(f'|{n["key"]}|[{n["number"]}]|{n["repeated"]}|{n["noteref"]}|' for n in d['citations'])
        rows+=['','## 分节','',
               '首引只置于正文。实际节属性采用[w:noEndnote](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.noendnote?view=openxml-3.0.1)，文档级位置用[sectEnd](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.endnotepositionvalues?view=openxml-3.0.1)。'
               '按[Word节末尾注规则](https://learn.microsoft.com/en-us/office/vba/api/word.pagesetup.suppressendnotes)，延后至下一个允许显示的节。附录仅可使用已有尾注的交叉引用。','',
               '|节|奇页|偶页|页码|延后尾注|','|---|---|---|---|---|']
        for r in d['sections']:
            rows.append(f'|{r["section"]}|{r["odd"]}|{r["even"]}|{r["fmt"] or "无"}{r["start"] or ("续排" if r["fmt"] else "")}|{"是" if r["delay"] else "否"}|')
        rows+=['','## 核验记录','',
               '格式依据为项目保存的《电子科技大学研究生学位论文撰写规范》（适用于中国学生），重点核对表2-2和第2.10、2.12、3.4节。详细结果见[word_audit.json](word_audit.json)。','',
               '|核验项|结果|','|---|---|']
        rows.extend(f'|{n["item"]}|{"通过" if n["passed"] else "失败"}|' for n in self.logs)
        (out/'WORD_AUDIT.md').write_text('\n'.join(rows)+'\n',encoding='utf-8')
        for row in self.logs:
            if not row['passed']:
                print('FAIL',row['item'],row['detail'])
        print('PASS' if d['ok'] else 'FAIL',len(self.logs),'checks',d['fields'])
        return int(not d['ok'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    a,config=cli_inputs(parser,with_source=True)
    if a.source.resolve() in [(a.out/f).resolve() for f in ('WORD_AUDIT.md','word_audit.json')]:
        parser.error('报告不能覆盖输入')
    if a.assembly and a.assembly.resolve() in [(a.out/f).resolve() for f in ('WORD_AUDIT.md','word_audit.json')]:
        parser.error('报告不能覆盖章节装配记录')
    audit=Audit(a.docx,a.source,config,a.assembly)
    audit.data['config_sha256']=sha256(a.config.read_bytes()).hexdigest()
    audit.data['effective_config_sha256']=a.effective_config_sha256
    audit.structural()
    audit.typography()
    audit.endnotes()
    audit.numbering()
    audit.source()
    return audit.write(a.out)


if __name__=='__main__':
    raise SystemExit(main())

