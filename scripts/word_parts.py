"""学校模板绑定及有限LaTeX到Office Math的转换，沿用并扩充项目早期转换器。"""
from __future__ import annotations
from io import BytesIO
from pathlib import Path
import stat
import xml.etree.ElementTree as ET
import zipfile

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
WP14 = "http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing"
W15 = "http://schemas.microsoft.com/office/word/2012/wordml"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"

NS_MAP = {
    "w": W, "r": R, "wp": WP, "a": A, "pic": PIC, "mc": MC,
    "w14": W14, "wp14": WP14, "w15": W15, "m": M,
}
for _prefix, _uri in NS_MAP.items():
    ET.register_namespace(_prefix, _uri)

WQ = "{%s}" % W
MCQ = "{%s}" % MC
MQ = "{%s}" % M

def esc(text: str) -> str:
    return (
        str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )




def m_run(text: str, italic: bool = True, east_asian: bool = False) -> str:
    """One OMML run.  Variables stay italic; numbers/operators are upright."""
    if east_asian:
        rpr = '<m:rPr><m:nor/></m:rPr>'
        font = ('<w:rPr><w:rFonts w:ascii="" '
                'w:hAnsi="" w:eastAsia=""/>'
                '<w:sz w:val="24"/><w:szCs w:val="24"/></w:rPr>')
    else:
        rpr = "" if italic else '<m:rPr><m:sty m:val="p"/></m:rPr>'
        font = ('<w:rPr><w:rFonts w:ascii="" '
                'w:hAnsi="" w:cs=""/>'
                '<w:sz w:val="24"/><w:szCs w:val="24"/></w:rPr>')
    space = ' xml:space="preserve"' if text != text.strip() else ""
    return "<m:r>%s%s<m:t%s>%s</m:t></m:r>" % (rpr, font, space, esc(text))


MATH_SYMBOLS = {
    "cap":"∩", "pi":"π", "ell":"ℓ", "int":"∫", "land":"∧", "lor":"∨", "oplus":"⊕",
    "times": "\u00d7", "cdot": "\u00b7", "approx": "\u2248",
    "le": "\u2264", "leq": "\u2264", "ge": "\u2265", "geq": "\u2265",
    "pm": "\u00b1", "Delta": "\u0394", "delta": "\u03b4",
    "mu": "\u00b5", "Omega": "\u03a9", "in": "\u2208",
    "cdots": "\u22ef", "ldots": "\u2026", "infty": "\u221e",
}


class OmmlParser:
    """Tiny LaTeX subset parser for the display equations used in this thesis.

    Supported: {groups}, _sub, ^sup, \\frac, \\mathrm/\\text, \\times, \\approx,
    \\Delta, \\mu, \\in, \\quad, \\  and escaped braces/percent.
    """

    def __init__(self, src: str):
        self.s = src
        self.i = 0

    def parse(self) -> str:
        nodes = self.seq(stop=None)
        self._skip()
        if self.i != len(self.s):
            raise ValueError("unparsed math at %r" % self.s[self.i:self.i + 20])
        return "".join(nodes)

    def _skip(self) -> None:
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def seq(self, stop: str | None) -> list[str]:
        nodes: list[str] = []
        while self.i < len(self.s):
            self._skip()
            if self.i >= len(self.s):
                break
            if self.s[self.i] == "}":
                if stop == "}":
                    break
                raise ValueError("unexpected } in %r" % self.s)
            nodes.append(self.atom())
        if stop == "}" and (self.i >= len(self.s) or self.s[self.i] != "}"):
            raise ValueError("missing } in %r" % self.s)
        return nodes

    def group(self) -> str:
        self._skip()
        if self.i >= len(self.s) or self.s[self.i] != "{":
            raise ValueError("expected { in %r" % self.s[self.i:])
        self.i += 1
        inner = "".join(self.seq("}"))
        self.i += 1
        return inner

    def argument(self) -> str:
        self._skip()
        if self.i < len(self.s) and self.s[self.i] == "{":
            return self.group()
        return self.base()

    def atom(self) -> str:
        base = self.base()
        sub = sup = None
        while True:
            self._skip()
            if self.i >= len(self.s) or self.s[self.i] not in "_^":
                break
            kind = self.s[self.i]
            self.i += 1
            script = self.argument()
            if kind == "_":
                sub = script
            else:
                sup = script
        if sub is not None and sup is not None:
            return ("<m:sSubSup><m:e>%s</m:e><m:sub>%s</m:sub>"
                    "<m:sup>%s</m:sup></m:sSubSup>" % (base, sub, sup))
        if sub is not None:
            return ("<m:sSub><m:e>%s</m:e><m:sub>%s</m:sub></m:sSub>"
                    % (base, sub))
        if sup is not None:
            return ("<m:sSup><m:e>%s</m:e><m:sup>%s</m:sup></m:sSup>"
                    % (base, sup))
        return base

    def base(self) -> str:
        self._skip()
        if self.i >= len(self.s):
            return ""
        c = self.s[self.i]
        if c == "{":
            return self.group()
        if c == "\\":
            return self.command()
        if c.isdigit():
            j = self.i
            while self.i < len(self.s) and (self.s[self.i].isdigit()
                                            or self.s[self.i] == "."):
                self.i += 1
            return m_run(self.s[j:self.i], italic=False)
        if ("A" <= c <= "Z") or ("a" <= c <= "z"):
            self.i += 1
            return m_run(c, italic=True)
        self.i += 1
        if c == "-":
            c = "\u2212"
        return m_run(c, italic=False)

    def command(self) -> str:
        self.i += 1  # backslash
        if self.i >= len(self.s):
            raise ValueError("dangling backslash")
        c = self.s[self.i]
        if not c.isalpha():
            self.i += 1
            if c == " ":
                return m_run("\u00a0", italic=False)
            if c in ",;:":
                return m_run("\u2009", italic=False)
            if c in "{}%$#&_":
                return m_run(c, italic=False)
            raise ValueError("unsupported escape \\%s" % c)
        j = self.i
        while self.i < len(self.s) and self.s[self.i].isalpha():
            self.i += 1
        name = self.s[j:self.i]
        if name == "binom":
            a,b=self.argument(),self.argument()
            return ('<m:d><m:e><m:f><m:fPr><m:type m:val="noBar"/></m:fPr>'
                    '<m:num>%s</m:num><m:den>%s</m:den></m:f></m:e></m:d>'%(a,b))
        if name == "begin" and self.s.startswith("{cases}",self.i):
            self.i += len("{cases}")
            end=self.s.index(r"\end{cases}",self.i)
            rows=self.s[self.i:end].split(r"\\")
            self.i=end+len(r"\end{cases}")
            matrix=[]
            for row in rows:
                if row.count("&")!=1: raise ValueError("cases requires two columns")
                cells="".join("<m:e>"+OmmlParser(c).parse()+"</m:e>" for c in row.split("&"))
                matrix.append("<m:mr>"+cells+"</m:mr>")
            return ('<m:d><m:dPr><m:begChr m:val="{"/><m:endChr m:val=""/></m:dPr><m:e>'
                    '<m:m><m:mPr><m:mcs><m:mc><m:mcPr><m:count m:val="2"/><m:mcJc m:val="left"/>'
                    '</m:mcPr></m:mc></m:mcs></m:mPr>'+"".join(matrix)+'</m:m></m:e></m:d>')
        if name=="min": return m_run("min",italic=False)
        if name=="qquad": return m_run("\u2003\u2003",italic=False)
        if name=="quad": return m_run("\u2003",italic=False)
        if name == "frac":
            num = self.argument()
            den = self.argument()
            return ("<m:f><m:fPr/><m:num>%s</m:num><m:den>%s</m:den></m:f>"
                    % (num, den))
        if name in ("mathrm", "text", "operatorname"):
            self._skip()
            if self.i >= len(self.s) or self.s[self.i] != "{":
                raise ValueError("\\%s needs a {group}" % name)
            self.i += 1
            start, depth = self.i, 1
            while self.i < len(self.s) and depth:
                if self.s[self.i] == "{":
                    depth += 1
                elif self.s[self.i] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                self.i += 1
            if depth:
                raise ValueError("unclosed \\%s group" % name)
            raw = self.s[start:self.i]
            self.i += 1
            return m_run(raw, italic=False,
                         east_asian=any("\u4e00" <= ch <= "\u9fff" for ch in raw))
        if name in ("left", "right", "big"):
            return ""
        if name in MATH_SYMBOLS:
            return m_run(MATH_SYMBOLS[name], italic=False)
        raise ValueError("unsupported math command \\%s" % name)

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def strip_alternate(root: ET.Element) -> None:
    """Remove every mc:AlternateContent subtree (anchored instruction shapes)."""
    parents = {child: parent for parent in root.iter() for child in parent}
    for el in list(root.iter()):
        if el.tag == MCQ + "AlternateContent" and el in parents:
            parents[el].remove(el)


def physical_path(path):
    """Check existing components before collapsing '..'. Keep missing-path errors at first use."""
    path = Path(path)
    if path.drive.startswith("\\\\") or (path.drive and not path.is_absolute()):
        raise ValueError("请使用本地配置和模板路径")
    path = Path.cwd() / path
    current = Path(path.anchor)
    for part in path.parts[1:]:
        if part == "..":
            current = current.parent
            continue
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("配置与模板路径不得经过符号链接或目录联接")
    return current


def cover_parts(raw, config, zh, en):
    from hashlib import sha256
    from word_cover import fill_cover
    tpl=config["template"]
    files, payloads = [], []
    for key in ("cover_file", "declaration_file"):
        name = tpl[key]
        if Path(name).name != name or Path(name).suffix.lower() != ".docx" or any(c in name for c in "\\:"):
            raise ValueError("模板文件名应为目录内的 DOCX 文件名")
        f = physical_path(Path(raw) / name)
        if not f.is_file():
            raise ValueError("缺少模板文件")
        data = f.read_bytes()
        if sha256(data).hexdigest() != tpl["sha256"][name].lower():
            raise ValueError(f"模板版本变化，请核对字段位置和页面范围后再更新指纹 {f.name}")
        files.append(f)
        payloads.append(BytesIO(data))
    with zipfile.ZipFile(payloads[0]) as archive:
        cover=list(ET.fromstring(archive.read('word/document.xml')).find(WQ+'body'))[slice(*tpl['cover_slice'])]
        logo=archive.read(tpl['logo_part'])
    with zipfile.ZipFile(payloads[1]) as archive:
        declaration=list(ET.fromstring(archive.read('word/document.xml')).find(WQ+'body'))[slice(*tpl['declaration_slice'])]
    tables=[e for e in cover if e.tag==WQ+"tbl"]
    for i,table in enumerate(tables,1):
        rows=table.findall(WQ+"tr")
        for row in tpl["skip_rows"][str(i)]: table.remove(rows[row-1])
    for e in cover+declaration:
        strip_alternate(e)
        for n in e.iter():
            for child in list(n):
                if child.tag in (WQ+"bookmarkStart",WQ+"bookmarkEnd",WQ+"lastRenderedPageBreak",WQ+"proofErr"):
                    n.remove(child)
            # Remove revision ids only, not public template typography.
            for a in list(n.attrib):
                if a.startswith(WQ+"rsid") or a.startswith("{"+W14+"}") or a.startswith("{"+WP14+"}"):
                    del n.attrib[a]
            if n.tag=="{"+A+"}blip": n.set("{"+R+"}embed","rLogo")
    cover_info=fill_cover(cover,config,zh,en)
    if len(tables)!=len(tpl["skip_rows"]) or len(declaration)!=tpl["declaration_slice"][1]-tpl["declaration_slice"][0]:
        raise ValueError("封面或声明结构变动")
    joined="".join(t.text or "" for e in cover+declaration for t in e.iter(WQ+"t"))
    if zh not in joined or en not in joined or any(token not in joined for token in tpl["declaration_anchors"]):
        raise ValueError("封面、扉页或声明缺失")
    if sum(len(list(e.iter(WQ+"br"))) for e in cover)!=len(tables)-1:
        raise ValueError("扉页分页点已变化")
    ET.SubElement(ET.SubElement(cover[-1],WQ+"r"),WQ+"br",{WQ+"type":"page"})
    return cover+declaration,logo,files,cover_info


def math_element(source,typo,size):
    equation=ET.fromstring(f'<m:oMath xmlns:w="{W}" xmlns:m="{M}">'+OmmlParser(source).parse()+'</m:oMath>')


    for f in equation.iter(WQ+"rFonts"):
        font=typo["latin"] if WQ+"eastAsia" in f.attrib else typo["math"]
        for k in f.attrib: f.set(k,typo["east_asia"] if k==WQ+"eastAsia" else font)
    for e in equation.iter():
        if e.tag in (WQ+"sz",WQ+"szCs"): e.set(WQ+"val",str(size))
    return equation


def child(parent, tag, **attrs):
    return ET.SubElement(parent,WQ+tag,{WQ+k:str(v) for k,v in attrs.items()})


def paragraph(parent, style):
    p=child(parent,"p")
    child(child(p,"pPr"),"pStyle",val=style)
    return p


def text(parent, value, bold=False):
    if not value: return
    r=child(parent,"r")
    if bold: child(child(r,"rPr"),"b")
    t=child(r,"t")
    t.set(XML_SPACE,"preserve")
    t.text=value


def tab(p):
    child(child(p,"r"),"tab")


def field_start(p,instr):
    child(child(p,"r"),"fldChar",fldCharType="begin")
    t=child(child(p,"r"),"instrText")
    t.set(XML_SPACE,"preserve")
    t.text=" "+instr+" "
    child(child(p,"r"),"fldChar",fldCharType="separate")


def field_end(p):
    child(child(p,"r"),"fldChar",fldCharType="end")


def field(p,instr,cache):
    field_start(p,instr)
    text(p,cache)
    field_end(p)


def styles(config, notes):
    root=ET.Element(WQ+"styles")
    typo=config["typography"]
    latin=typo["latin"]
    def typeface(r, size=typo["size_half_pt"], east=typo["east_asia"], bold=False):
        child(r,"rFonts",ascii=latin,hAnsi=latin,eastAsia=east,cs=latin)
        if bold: child(r,"b")
        child(r,"sz",val=size)
        child(r,"szCs",val=size)
    defaults=child(root,"docDefaults")
    rp=child(child(defaults,"rPrDefault"),"rPr")
    typeface(rp)
    child(rp,"lang",val="en-US",eastAsia="zh-CN")
    child(defaults,"pPrDefault")

    def style(sid,name=None,kind="paragraph",default=False):
        attrs={"type":kind,"styleId":sid}
        if default: attrs["default"]="1"
        st=child(root,"style",**attrs)
        child(st,"name",val=name or sid)
        return st

    def pstyle(sid,name,fs,align,before,after,heading,indent,level,east,single,keep,lines,tabs,left,hanging,bold,break_word):
        st=style(sid,name,default=(sid=="Normal"))
        if sid!="Normal": child(st,"next",val="Normal")
        child(st,"qFormat")
        pp=child(st,"pPr")
        if keep or heading: child(pp,"keepNext")
        if lines or heading: child(pp,"keepLines")
        child(pp,"widowControl")
        if sid in ("Heading1","Heading2","Heading3","Heading4"):
            num=child(pp,"numPr")
            child(num,"ilvl",val=int(sid[-1])-1)
            child(num,"numId",val=1)
        if sid=="Header": child(child(pp,"pBdr"),"bottom",val="single",sz=typo["header_rule_eighth_pt"],space="1",color="auto")
        if tabs:
            tt=child(pp,"tabs")
            for spec in tabs: child(tt,"tab",**spec)
        if break_word: child(pp,"wordWrap",val="0")
        child(pp,"autoSpaceDE",val="0")
        child(pp,"autoSpaceDN",val="0")
        child(pp,"snapToGrid",val="0")
        child(pp,"spacing",before=before*20,after=after*20,line=240 if single else 400,lineRule="auto" if single else "exact")
        # Word also treats a hanging indent as a tab stop. Short chapter titles
        # must go straight to the page-number tab, keeping their first-line origin.
        if sid=="TOC1" and hanging:
            left,hanging=left-hanging,0
        if hanging: child(pp,"ind",left=left,hanging=hanging)
        else: child(pp,"ind",left=left,firstLine=indent*fs*10,firstLineChars=indent*100)
        child(pp,"jc",val=align)
        if level is not None: child(pp,"outlineLvl",val=level)
        typeface(child(st,"rPr"),fs,east,bold)
    def apply(sid):
        pstyle(sid,**(typo["paragraph_defaults"]|typo["paragraph_styles"][sid]))
    apply("Normal")
    # The front-page tables originally use No Spacing. Do not let Normal's first-line indent enter them.
    aff=style("aff4","No Spacing")
    pp=child(aff,"pPr")
    child(pp,"topLinePunct")
    child(pp,"jc",val="both")
    style("DefaultParagraphFont","Default Paragraph Font","character",True)
    style("TableNormal","Normal Table","table",True)
    for sid in typo["paragraph_styles"]:
        if sid!="Normal" and not sid.startswith(("TOC","TableofFigures")): apply(sid)
    st=style("FootnoteReference","footnote reference","character")
    child(child(st,"rPr"),"vertAlign",val="superscript")
    for sid in typo["paragraph_styles"]:
        if sid.startswith(("TOC","TableofFigures")): apply(sid)
    notes.styles(root)
    return root



# CT_PPr / CT_RPr / CT_TblPr / CT_TcPr / CT_TrPr / CT_SectPr child sequences.
ORDER_RULES = {
    "pPr": ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr",
            "widowControl", "numPr", "suppressLineNumbers", "pBdr", "shd", "tabs",
            "suppressAutoHyphens", "kinsoku", "wordWrap", "overflowPunct",
            "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd",
            "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents",
            "suppressOverlap", "jc", "textDirection", "textAlignment",
            "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr",
            "sectPr", "pPrChange"],
    "rPr": ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps",
            "strike", "dstrike", "outline", "shadow", "emboss", "imprint",
            "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing",
            "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect",
            "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang",
            "eastAsianLayout", "specVanish", "oMath"],
    "tblPr": ["tblStyle", "tblpPr", "tblOverlap", "bidiVisual",
              "tblStyleRowBandSize", "tblStyleColBandSize", "tblW", "jc",
              "tblCellSpacing", "tblInd", "tblBorders", "shd", "tblLayout",
              "tblCellMar", "tblLook", "tblCaption", "tblDescription"],
    "tcPr": ["cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders",
             "shd", "noWrap", "tcMar", "textDirection", "tcFitText", "vAlign",
             "hideMark"],
    "trPr": ["cnfStyle", "divId", "gridBefore", "gridAfter", "wBefore", "wAfter",
             "cantSplit", "trHeight", "tblHeader", "tblCellSpacing", "jc", "hidden"],
    "sectPr": ["headerReference", "footerReference", "footnotePr", "endnotePr",
               "type", "pgSz", "pgMar", "paperSrc", "pgBorders", "lnNumType",
               "pgNumType", "cols", "formProt", "vAlign", "noEndnote", "titlePg",
               "textDirection", "bidi", "rtlGutter", "docGrid", "printerSettings"],
}


def order_violations(xml_docs: dict) -> list[str]:
    """Child elements must follow the CT_* sequence or Word may reject the part."""
    bad: list[str] = []
    for name, root in xml_docs.items():
        if not name.startswith("word/") or not name.endswith(".xml"):
            continue
        for parent, order in ORDER_RULES.items():
            idx = {n: i for i, n in enumerate(order)}
            for el in root.iter(WQ + parent):
                last, prev = -1, ""
                for child in el:
                    local = child.tag.split("}")[1] if "}" in child.tag else child.tag
                    if local not in idx:
                        bad.append("%s %s/unknown %s" % (name, parent, local))
                        continue
                    if idx[local] < last:
                        bad.append("%s %s: %s after %s" % (name, parent, local, prev))
                    last, prev = idx[local], local
    return bad

