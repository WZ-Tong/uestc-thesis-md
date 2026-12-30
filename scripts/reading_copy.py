"""Section-aware excerpts from verified uestc-thesis-md DOCX packages. No renderer."""
from collections import Counter
from copy import deepcopy
from io import BytesIO
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED

LABELS = {
    "cover":"封面与扉页", "declaration":"独创性声明与论文使用授权",
    "abstract_zh":"摘要", "abstract_en":"ABSTRACT", "directories":"目录、图目录与表目录",
    "symbols":"主要符号表", "abbreviations":"缩略词表", "chapters":"正文",
    "acknowledgements":"致谢", "references":"参考文献", "appendices":"附录",
    "achievements":"攻读硕士学位期间取得的成果",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
DOCUMENT = "word/document.xml"
RELS = "word/_rels/document.xml.rels"
CONTENT = "[Content_Types].xml"
CORE = "docProps/core.xml"
FIXED = {"_rels/.rels", DOCUMENT, RELS, CONTENT, CORE}
FRONT = {"abstract_zh","abstract_en","directories","symbols","abbreviations"}
MARK = "节选阅读稿"
STRUCTURE = "无法确认本工具的分节结构，请用已通过结构校验的原始 Word。"


class ReadingError(ValueError):
    """Only static public messages may reach the CLI."""


def check(condition, message=STRUCTURE):
    if not condition:
        raise ReadingError(message)


def xml(node):
    return ET.tostring(node, encoding="utf-8", xml_declaration=True)


def parse(data):
    check(b"<!" not in data and b"\0" not in data)
    return ET.fromstring(data)


def text(node):
    return "".join(s.text or "" for s in node.iter(W+"t")).strip()


def identify(first):
    style = first.find(W+"pPr/"+W+"pStyle")
    check(style is not None)
    title = text(first)
    num=first.find(W+"pPr/"+W+"numPr/"+W+"numId")
    list_id=num.get(W+"val") if num is not None else None
    fixed = {v:k for k,v in LABELS.items() if k not in
             ("cover","declaration","directories","chapters","appendices")}
    if title in ("目录","图目录","表目录"):
        key = "directories"
    elif list_id=="1" or re.match(r"^第[〇零一二三四五六七八九十百0-9]+章\s+",title):
        key = "chapters"
    elif list_id=="2" or re.match(r"^附录\s*[A-Z]\s+",title):
        key = "appendices"
    else:
        key = fixed.get(title)
    check(key and style.get(W+"val")==("FrontTitle" if key in FRONT else "Heading1"))
    return key


def split(body):
    """Represent each section with its own detached, original trailing properties."""
    result, nodes = [], []
    for child in list(body):
        last = child.tag == W+"sectPr"
        if last:
            check(child is body[-1])
            prop = child
        else:
            nodes.append(child)
            parent = child.find(W+"pPr")
            prop = None if parent is None else parent.find(W+"sectPr")
            if prop is None:
                continue
            parent.remove(prop)
        check(nodes and prop.find(W+"pgSz") is not None)
        if not last and not text(nodes[-1]) and nodes[-1].tag==W+"p":
            check(not list(nodes[-1].iter(W+"drawing")))
            nodes.pop()
        check(nodes)
        key = identify(nodes[0]) if result else "opening"
        result.append((key,nodes,prop))
        nodes = []
    check(len(result)>1 and body[-1].tag==W+"sectPr" and not nodes)
    check(body.find(".//"+W+"sectPr") is body[-1])
    cover = result[0][1]
    check(len(cover)==14 and [n.tag for n in cover[:7]]==[W+x for x in ("p","tbl","p","tbl","p","tbl","p")]
          and all(n.tag==W+"p" for n in cover[7:]) and text(cover[7])=="独创性声明"
          and text(cover[10])=="论文使用授权" and all(
              len(list(cover[i].iter(W+"br")))==1 and next(cover[i].iter(W+"br")).get(W+"type")=="page"
              for i in (2,4,6)) and not text(cover[6]),
          "封面与诚信声明的边界不匹配，未生成副本。")
    counts = Counter(key for key,_,_ in result)
    check(counts["chapters"] and counts["references"]==1)
    check(all(n==1 or key in ("chapters","appendices","directories") for key,n in counts.items()))
    return result


def notice():
    out = []
    for line,size in ((MARK+"（非提交稿）","38"),("本副本仅供选读，部分内容和目录已省略。","24"),
                      ("图表、公式和引文沿用原稿编号，所指内容可能不在本副本中。","24")):
        p = ET.Element(W+"p")
        pp = ET.SubElement(p,W+"pPr")
        ET.SubElement(pp,W+"spacing",{W+"before":"3000" if size=="38" else "360"})
        ET.SubElement(pp,W+"jc",{W+"val":"center"})
        run = ET.SubElement(p,W+"r")
        pr = ET.SubElement(run,W+"rPr")
        ET.SubElement(pr,W+"color",{W+"val":"85332F" if size=="38" else "303030"})
        ET.SubElement(pr,W+"sz",{W+"val":size})
        ET.SubElement(run,W+"t").text=line
        out.append(p)
    return out


def select(body, excluded):
    groups = split(body)
    _, cover, opening = groups[0]
    available = {key for key,_,_ in groups[1:]} | {"cover","declaration"}
    check(set(excluded)<=available, "原稿没有所选部分，请检查排除项。")
    remove = set(excluded) | (available & {"directories"})
    if "chapters" in remove:
        remove.add("references")
    kept = [(key,nodes,prop) for key,nodes,prop in groups[1:] if key not in remove]
    check(kept,"筛选后只余封面或声明，请至少保留一个可阅读的内容部分。")
    opening_nodes = (cover[:6 if "declaration" in remove else 7] if "cover" not in remove else [])
    if "declaration" not in remove:
        opening_nodes += cover[7:]
    output = [("notice",notice(),deepcopy(opening))]
    if opening_nodes:
        output.append(("opening",opening_nodes,opening))
    output.extend(kept)
    body[:] = []
    started = set()
    for i,(key,nodes,prop) in enumerate(output):
        page = prop.find(W+"pgNumType")
        if key not in ("opening","notice"):
            check(page is not None)
            kind = page.get(W+"fmt")
            check(kind in ("upperRoman","decimal"))
            if kind not in started:
                page.set(W+"start","1")
                started.add(kind)
        if "references" in remove:
            for node in list(prop.findall(W+"noEndnote")):
                prop.remove(node)
        body.extend(nodes)
        if i==len(output)-1:
            body.append(prop)
        elif key=="references":
            nodes[-1].find(W+"pPr").append(prop)
        else:
            p = ET.SubElement(body,W+"p")
            pp = ET.SubElement(p,W+"pPr")
            ET.SubElement(pp,W+"spacing",{W+"before":"0",W+"after":"0",W+"line":"1",W+"lineRule":"exact"})
            pp.append(prop)
    check(body[-1].tag==W+"sectPr" and len(list(body.iter(W+"sectPr")))==len(output))
    return remove, len(groups)-len(output)+1


def freeze(body, omit_notes):
    """Keep only displayed results. No references to dropped bookmarks can update in Word."""
    targets = {node.get(W+"name") for node in body.iter(W+"bookmarkStart")}
    refs = missing = 0
    for para in body.iter(W+"p"):
        # Unwrap only this exporter's internal citation links before freezing the runs.
        for i in reversed(range(len(para))):
            node = para[i]
            if (node.tag==W+"hyperlink" and R+"id" not in node.attrib and
                    re.fullmatch(r"_BibNote[1-9]\d*",node.get(W+"anchor",""))):
                check(all(r.tag in (W+"r",W+"bookmarkStart",W+"bookmarkEnd") for r in node))
                para[i:i+1] = list(node)
        phase = None
        # The exporter only caches the outer result of chapter conversions.
        # Drop instruction-only nested fields and reject any nested result text.
        depth = 0
        for node in para.iter():
            if node.tag==W+"fldChar":
                event=node.get(W+"fldCharType")
                if event=="begin":
                    depth+=1
                    if depth>1:
                        check(phase=="conversion")
                        continue
                elif event=="end":
                    depth-=1
                    if depth: continue
                elif depth>1: continue
            if depth>1:
                check(node.tag!=W+"t")
                continue
            if phase=="conversion" and node.tag==W+"instrText":
                check((node.text or "").strip().startswith("="))
                continue
            if phase=="conversion" and node.tag==W+"fldChar" and event=="separate":
                phase="shown"
                continue
            if node.tag==W+"fldChar":
                event = node.get(W+"fldCharType")
                if event=="begin" and phase is None:
                    phase = "instruction"
                elif event=="separate" and phase=="code":
                    phase = "value"
                elif event=="end" and phase=="shown":
                    phase = None
                else:
                    raise ReadingError("检测到嵌套域或缺失的域结果，不能安全保留编号。")
            elif node.tag==W+"instrText":
                words = (node.text or "").split()
                if phase=="instruction" and words==["IF"]:
                    phase="conversion"
                    refs+=1
                    continue
                check(phase=="instruction" and (words==["STYLEREF","1",r"\s"] or
                      (len(words)>=2 and words[0] in ("REF","SEQ","NOTEREF"))),
                      "节选中有不支持的活动域，未生成副本。")
                phase = "code"
                refs += 1
                if words[0] in ("REF","NOTEREF") and words[1] not in targets:
                    missing += 1
            elif node.tag==W+"t" and phase and (node.text or "").strip():
                check(phase in ("value","shown"))
                phase = "shown"
        check(phase is None,"域跨越段落，不能安全保留显示值。")
    strip = {W+x for x in ("fldChar","instrText","bookmarkStart","bookmarkEnd","lastRenderedPageBreak")}
    for parent in body.iter():
        for child in list(parent):
            if child.tag in strip:
                parent.remove(child)
            elif omit_notes and child.tag==W+"endnoteReference":
                number = child.get(W+"id")
                check(number and number.isdecimal())
                child.tag = W+"t"
                child.attrib.clear()
                child.text = number
    for tag in ("hyperlink","fldSimple","instrText","fldChar","altChunk","object","sdt","del","ins"):
        check(body.find(".//"+W+tag) is None,"节选中仍有活动链接、复合域或修订，未生成副本。")
    return refs,missing

def prune_notes(doc, notes, kind):
    wanted = [x.get(W+"id") for x in doc.iter(W+kind+"Reference")]
    check(len(set(wanted))==len(wanted))
    if kind=="endnote":
        check(wanted==[str(i+1) for i in range(len(wanted))],
              "节选会改变尾注顺序，请同时排除参考文献。")
    remaining = []
    for item in list(notes):
        ident = item.get(W+"id")
        check(item.tag==W+kind and ident)
        if ident in wanted:
            remaining.append(ident)
            if kind=="endnote":
                for p in item.iter(W+"p"):
                    for node in list(p):
                        if node.tag in (W+"bookmarkStart",W+"bookmarkEnd"):
                            p.remove(node)
                        elif node.tag==W+"hyperlink":
                            check(node.get(W+"anchor")=="_RefNote"+ident and R+"id" not in node.attrib
                                  and len(node)==1 and node.find(W+"r/"+W+"endnoteRef") is not None)
                            index = list(p).index(node)
                            p[index:index+1] = list(node)
        elif ident not in ("-1","0"):
            notes.remove(item)
    check(set(remaining)==set(wanted) and len(remaining)==len(wanted),"脚注或尾注没有对应的正文标记。")


CHART_DIR = ('word/charts/', 'word/embeddings/')
CHART_PART = re.compile(r'word/(?:charts/(?:chart[1-9][0-9]*\.xml|_rels/chart[1-9][0-9]*\.xml\.rels)|embeddings/data[1-9][0-9]*\.xlsx)')


def verified_charts(archive, doc):
    """Only keep self-contained chart triples reproducible by this exporter."""
    from word_chart import CHART, SHEET, REL, archived_chart_parts, read_options
    from media_audit import chart_layout, chart_ranges, chart_titles
    chart, sheet = ('{'+ns+'}' for ns in (CHART, SHEET))
    parts = {name for name in archive.namelist() if name.startswith(CHART_DIR)}
    links = [r for r in parse(archive.read(RELS)) if r.get('Type','').endswith('/chart')]
    references = list(doc.iter(chart+'chart'))
    if not (parts or links or references):
        return {}
    check(len(parts)==3*len(links) and len(links)==len(references))
    types = parse(archive.read(CONTENT))
    result = {}
    for rel in links:
        match = re.fullmatch(r'charts/chart([1-9][0-9]*)\.xml', rel.get('Target',''))
        check(match and rel.get('Type')==REL+'/chart' and rel.get('TargetMode') is None)
        rid = rel.get('Id')
        ident = int(match[1])
        check(rid==f'rChart{ident}' and rid not in result)
        check(sum(node.get(R+'id')==rid for node in references)==1)
        check(sum(v==rid for node in doc.iter() for k,v in node.attrib.items() if k.startswith(R))==1)
        main = 'word/'+match[0]
        workbook = f'word/embeddings/data{ident}.xlsx'
        link = f'word/charts/_rels/chart{ident}.xml.rels'
        check({main, workbook, link}<=parts)
        for path, kind in ((main, 'drawingml.chart+xml'), (workbook, 'spreadsheetml.sheet')):
            check([t.get('ContentType') for t in types if t.get('PartName')=='/'+path]==
                  ['application/vnd.openxmlformats-officedocument.'+kind])
        check([t.get('ContentType') for t in types if t.get('Extension')=='rels']==
              ['application/vnd.openxmlformats-package.relationships+xml'])
        # Never follow relationship targets or evaluate supplied spreadsheet formulas.
        plot = parse(archive.read(main))
        kind, entries = chart_layout(plot)
        n = len(entries)
        x_title,title = chart_titles(plot,kind)
        # Never infer the declared palette from the drawing being checked. Every stroke,
        # marker, sector, legend and hatch must match the regenerated chart byte for byte.
        check(title)
        options = read_options(plot)
        with ZipFile(BytesIO(archive.read(workbook))) as book:
            check(len(book.infolist())==6 and sum(i.file_size for i in book.infolist())<=64*1024**2)
            data = parse(book.read('xl/worksheets/sheet1.xml'))
        rows = data.findall(sheet+'sheetData/'+sheet+'row')
        check(2<=len(rows)<=32001 and (len(rows)-1)*n<=100000)
        headers = rows[0]
        check(len(headers) in (n+1,2*n+1) and all(len(row)==len(headers) for row in rows))
        names = [cell.findtext(sheet+'is/'+sheet+'t') for cell in headers[1:n+1]]
        category = sheet+'v' if kind=='scatter' else sheet+'is/'+sheet+'t'
        cats = [row[0].findtext(category) for row in rows[1:]]
        series = []
        for i,name in enumerate(names,1):
            values = []
            for row in rows[1:]:
                raw = row[i].findtext(sheet+'v')
                check(raw and len(raw)<=128)
                values.append(int(raw) if re.fullmatch(r'-?\d+',raw) else float(raw))
            series.append(dict(name=name,values=values))
        spec = dict(categories=cats,series=series,axis_title=title,
                    mode='values' if len(headers)==n+1 else 'relative_percent',
                    kind=kind, **options)
        if kind=='scatter':
            check(x_title and all(x and len(x)<=128 for x in cats))
            spec['x_title'] = x_title
        # Categories come from the full worksheet. A relative chart omits its baseline only in the plot.
        chart_ranges(plot,data,spec)
        expected = archived_chart_parts(spec,ident,plot)
        check(set(expected)=={main, workbook, link})
        check(all(archive.read(path)==contents for path,contents in expected.items()))
        result[rid] = set(expected)
    return result


def package(archive, doc, charts):
    parts = set(archive.namelist())
    rels = parse(archive.read(RELS))
    types = parse(archive.read(CONTENT))
    used = {value for node in doc.iter() for attr,value in node.attrib.items() if attr.startswith(R)}
    active = set()
    retained = set(FIXED)
    modified = {DOCUMENT:xml(doc)}
    removed_media = 0
    for rel in list(rels):
        kind = rel.get("Type","").split("/")[-1]
        target = rel.get("Target","")
        rid = rel.get("Id")
        path = "word/"+target
        check(rid and rid not in active and path in parts and rel.get("TargetMode") is None)
        active.add(rid)
        if kind=="chart":
            check(rid in charts)
            if rid not in used:
                rels.remove(rel)
                removed_media += 1
                continue
            retained.update(charts[rid])
        elif kind in ("header","footer","image"):
            check(re.fullmatch(r"media/[a-zA-Z0-9_-]+\.(?:png|jpg|jpeg|emf|svg)" if kind=="image"
                               else kind+r"\d+\.xml",target))
            if rid not in used:
                rels.remove(rel)
                removed_media += int(kind=="image")
                continue
            if kind=="header":
                header = parse(archive.read(path))
                t = header.find(".//"+W+"t")
                check(t is not None)
                t.text = MARK+"　"+(t.text or "")
                modified[path] = xml(header)
        else:
            check(kind in ("styles","settings","footnotes","endnotes","numbering") and target==kind+".xml")
            if kind in ("footnotes","endnotes"):
                notes = parse(archive.read(path))
                prune_notes(doc,notes,kind[:-1])
                modified[path]=xml(notes)
        retained.add(path)
    check(used<=active and any(p.startswith("word/header") for p in retained)
          and {"word/endnotes.xml","word/footnotes.xml","word/styles.xml","word/settings.xml"}<=retained,
          "节选的页眉、脚注或媒体关系不完整。")
    for item in list(types):
        if item.get("PartName") and item.get("PartName").lstrip("/") not in retained:
            types.remove(item)
    core = ET.Element("{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}coreProperties")
    ET.SubElement(core,"{http://purl.org/dc/elements/1.1/}title").text = MARK+"（非提交稿）"
    modified.update({CORE:xml(core), CONTENT:xml(types), RELS:xml(rels)})
    out = BytesIO()
    with ZipFile(out,"w",compression=ZIP_DEFLATED) as z:
        for name in sorted(retained):
            data = modified[name] if name in modified else archive.read(name)
            z.writestr(ZipInfo(name),data,compress_type=ZIP_DEFLATED)
    return out.getvalue(),removed_media


def transform(docx, exclude):
    """Return (standalone docx bytes, non-identifying report) for a verified local source."""
    check(isinstance(exclude,(list,tuple)) and exclude and all(isinstance(k,str) and k in LABELS for k in exclude)
          and len(set(exclude))==len(exclude), "请提供非空、不重复且受支持的节选排除项。")
    try:
        with ZipFile(BytesIO(docx)) as archive:
            names = set(archive.namelist())
            check(FIXED<=names and len(names)==len(archive.infolist())
                  and sum(i.file_size for i in archive.infolist())<=512*1024*1024
                  and all(n in FIXED or CHART_PART.fullmatch(n) or re.fullmatch(
                      r"word/(?:(?:header\d+|footer\d+|styles|settings|footnotes|endnotes|numbering)\.xml|media/[a-zA-Z0-9_.-]+)",n)
                          for n in names), "输入包包含额外部件或缺少核心部件，请使用已校验的原始 Word。")
            rootrels = parse(archive.read("_rels/.rels"))
            check(len(rootrels)==2 and {r.get("Target") for r in rootrels}=={DOCUMENT,CORE}
                  and not any(r.get("TargetMode") for r in rootrels))
            doc = parse(archive.read(DOCUMENT))
            body = doc.find(W+"body")
            check(body is not None and doc.tag==W+"document" and len(doc)==1)
            charts = verified_charts(archive,doc)
            remove, count = select(body,exclude)
            frozen, orphaned = freeze(body,"references" in remove)
            result, media = package(archive,doc,charts)
    except ReadingError:
        raise
    except (BadZipFile, OSError, KeyError, TypeError, ValueError, IndexError, RuntimeError, ET.ParseError, ArithmeticError):
        raise ReadingError("原始 Word 包损坏或格式不受支持，未生成副本。") from None
    warnings = ["仅供节选阅读，已省略目录并固定编号。未核实分页，保留段落可能提及省略的内容。"]
    if orphaned:
        warnings.append("部分交叉引用指向被排除的内容，仅保留原稿显示值。")
    if "references" in remove:
        warnings.append("参考文献已省略，保留引文按原稿序号显示。")
    return result,dict(excluded=list(exclude),automatic=[k for k in LABELS if k in remove and k not in exclude],
                       warnings=warnings,removed_sections=count,removed_media=media,
                       frozen_fields=frozen,omitted_targets=orphaned)
