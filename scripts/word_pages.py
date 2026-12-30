"""Import only numeric page evidence from a saved Word file. No layout engine or third-party services."""
from collections import Counter
from hashlib import sha256
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from word_parts import WQ as w, MQ as m


def source_media(name):
    # Word may replace the vector compatibility fallback when saving.
    return name.startswith("word/media/") and name.lower().endswith((".svg",".png",".jpg",".jpeg"))


def fingerprint(obj):
    payload=json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    return sha256(payload.encode("utf8")).hexdigest()


def attr(el,key="val",default=""):
    return el.get(w+key,default) if el is not None else default


def sty(node):
    return attr(node.find(w+"pPr/"+w+"pStyle")) or "Normal"


def visible(node):
    # Word normalizes OMML glyphs to their base characters on save.
    parts=[]
    stack=[]
    for x in node.iter():
        if x.tag==w+"fldChar":
            op=attr(x,"fldCharType")
            if op=="begin": stack.append(False)
            elif op=="separate" and stack: stack[-1]=True
            elif op=="end" and stack: stack.pop()
        if x.tag in (w+"t",m+"t") and all(stack):
            s=x.text or ""
            parts.append(s.replace("−","-").replace("ℓ","l") if x.tag==m+"t" else s)
    return "".join(parts)


def body_parts(document):
    children=list(document.find(w+"body"))
    i=next(i for i,e in enumerate(children) if sty(e)=="Heading1")
    return children[:i],children[i:]


def core_shape(core,styles):
    """Normalize Word's style IDs, dropped zero properties, and run splits, not text edits."""
    styles_by_id={attr(e,"styleId"):e for e in styles.iter(w+"style")}
    names={sid:attr(e.find(w+"name")).casefold() for sid,e in styles_by_id.items()}
    byname={names[sid]:e for sid,e in styles_by_id.items()}
    defaults=styles.find(w+"docDefaults/"+w+"pPrDefault")
    def get(xmlnode,path,k="val",default="0"):
        return attr(xmlnode.find("/".join(w+t for t in path.split("/"))),k,default)
    # Word may drop a direct spacing attribute equal to the style. Resolve each
    # attribute separately: an explicit zero overrides a nonzero inherited value.
    def spacing(p):
        chain=[]
        sid=sty(p)
        while sid:
            style=styles_by_id[sid]
            if style in chain: raise ValueError("段落样式继承成环")
            chain.append(style)
            sid=attr(style.find(w+"basedOn"))
        values={w+"before":"0",w+"after":"0",w+"line":"240",w+"lineRule":"auto"}
        for node in (defaults,*reversed(chain),p):
            if node is not None:
                spec=node.find(w+"pPr/"+w+"spacing")
                if spec is not None: values.update(spec.attrib)
        return tuple(sorted(values.items()))
    paragraphs=[]
    sections=[]
    tables=[]
    used=set()
    for part in core:
        if part.tag==w+"tbl":
            tables.append(([attr(node,"w") for node in part.iter(w+"gridCol")],
                           [attr(node) for node in part.iter(w+"trHeight")]))
        for sec in part.iter(w+"sectPr"):
            sections.append(tuple([get(sec,"pgSz",k) for k in ("w","h")]+
                                  [get(sec,"pgMar",k) for k in ("left","right","top","bottom","header","footer")]+
                                  [get(sec,"pgNumType","start"),get(sec,"pgNumType","fmt","decimal")]))
        for p in part.iter(w+"p"):
            name=names[sty(p)]
            used.add(name)
            pp=p.find(w+"pPr")
            keep=pp.find(w+"keepNext") if pp is not None else None
            paraspec=spacing(p)
            ind=tuple(get(p,"pPr/ind",k) for k in ("left","firstLine","hanging","leftChars","firstLineChars","hangingChars"))
            if any(e.tag in {w+"sz",w+"spacing",w+"position",w+"vanish"} for r in p.iter(w+"r") for props in r.findall(w+"rPr") for e in props):
                raise ValueError("正文存在影响分页的直接字符格式")
            if any(n.tag in (w+"br",w+"del",w+"ins",w+"moveFrom",w+"moveTo") for n in p.iter()):
                raise ValueError("正文存在手工分页或未接受的修订")
            paragraphs.append((name,visible(p),paraspec,ind,
                               None if keep is None else attr(keep,default="1"),
                               len(list(p.iter(w+"endnoteReference"))),
                               len(list(p.iter(w+"tab")))-sum(1 for tabs in p.iter(w+"tabs") for _ in tabs),
                               len(list(p.iter(m+"oMath")))))
    for special in ("EndnoteText","FootnoteText"):
        if special in names: used.add(names[special])
    styles_used=[]
    for name in sorted(used):
        e=byname[name]
        if not name or name=="no spacing": continue
        fonts=tuple(get(e,"rPr/rFonts",fam,get(styles,"docDefaults/rPrDefault/rPr/rFonts",fam,"")) for fam in ("eastAsia","ascii","hAnsi"))
        keep=tuple(e.find(w+"pPr/"+w+k) is not None for k in ("keepLines","keepNext","pageBreakBefore"))
        styles_used.append((name,fonts,keep,get(e,"rPr/sz",default=get(styles,"docDefaults/rPrDefault/rPr/sz",default="24")),
            tuple(get(e,"pPr/spacing",k,"240" if k=="line" else "0") for k in ("line","before","after")),get(e,"pPr/spacing","lineRule","auto"),
            tuple(get(e,"pPr/ind",k) for k in ("left","firstLine","hanging"))))
    visuals=[(e.get("cx"),e.get("cy")) for p in core for e in p.iter() if e.tag.endswith("}extent")]
    return dict(visuals=visuals,paragraphs=paragraphs,sections=sections,tables=tables,styles=styles_used)


def read_pages(saved,doc,parts,targets):
    with zipfile.ZipFile(saved) as z:
        other=ET.fromstring(z.read("word/document.xml"))
        saved_styles=ET.fromstring(z.read("word/styles.xml"))
        saved_notes=ET.fromstring(z.read("word/endnotes.xml"))
        saved_media=Counter(sha256(z.read(name)).digest() for name in z.namelist() if source_media(name))
    current_media=Counter(sha256(data).digest() for name,data in parts.items() if source_media(name))
    if current_media-saved_media:
        raise ValueError("已保存稿的原图缺失或已变化")
    front,now=body_parts(doc)
    prefix,old=body_parts(other)
    if len(now)!=len(old): raise ValueError("已保存稿与当前正文块数不同")
    def front_text(blocks,styles):
        directory_styles={attr(e,"styleId") for e in styles.iter(w+"style")
                          if re.fullmatch(r"toc \d+|table of figures",attr(e.find(w+"name")).casefold())}
        return [visible(block) for block in blocks if sty(block) not in directory_styles and visible(block)]
    current_styles=ET.fromstring(parts["word/styles.xml"])
    if front_text(front,current_styles)!=front_text(prefix,saved_styles):
        raise ValueError("封面或前置文字与已保存稿不符")
    if visible(saved_notes)!=visible(ET.fromstring(parts["word/endnotes.xml"])):
        raise ValueError("尾注内容不匹配")
    a=core_shape(now,current_styles)
    b=core_shape(old,saved_styles)
    for key in a:
        if a[key]!=b[key]:
            n=next((j for j,(v,t) in enumerate(zip(a[key],b[key]),1) if v!=t),0)
            raise ValueError(f"已保存正文的文字、版面或结构不匹配 {key} #{n}")
    # Imported pages must point to the exact saved title. Never import external links or field code.
    direct={}
    for p in prefix:
        for link in p.iter(w+"hyperlink"):
            code="".join(t.text or "" for t in link.iter(w+"instrText"))
            if "PAGEREF" not in code: continue
            anchor=attr(link,"anchor")
            if not anchor or not re.search(r"\bPAGEREF\s+"+re.escape(anchor)+r"(?=\s|$)",code):
                raise ValueError("目录域指向与链接不一致")
            before=[]
            after=[]
            sink=before
            for el in link.iter():
                if el.tag==w+"tab": sink=after
                if el.tag==w+"t": sink.append(el.text or "")
            n="".join(after)
            if not re.fullmatch(r"[1-9]\d*",n): continue
            if anchor in direct: raise ValueError("目录书签重复")
            direct[anchor]=("".join(before),int(n))
    cursor=0
    indexed=[]
    matched=set()
    for original,current in zip(old,now):
        anchors=[attr(e,"name") for e in current.iter(w+"bookmarkStart") if attr(e,"name") in targets]
        breaks=list(original.iter(w+"lastRenderedPageBreak"))
        if anchors:
            if len(anchors)!=1: raise ValueError("同一题名存在多个跳转目标")
            key=anchors[0]
            # Native list labels appear in the TOC but not the paragraph text.
            if visible(original)!=visible(current): raise ValueError("题名内容发生差异")
            if visible(current)!=targets[key] and not (sty(current).startswith("Heading")
                    and targets[key].endswith(" "+visible(current))):
                raise ValueError("目录目标与原文不符")
            saved_anchors=[attr(e,"name") for e in original.iter(w+"bookmarkStart") if attr(e,"name") in direct]
            pg=None
            if saved_anchors:
                if len(saved_anchors)!=1 or saved_anchors[0] in matched:
                    raise ValueError("同一目录域重复指向题名 "+key)
                anchor=saved_anchors[0]
                matched.add(anchor)
                label,pg=direct[anchor]
                if label!=targets[key]: raise ValueError("目录与实际题名不符 "+key)
            position=cursor
            for e in original.iter():
                if e.tag==w+"lastRenderedPageBreak": position+=1
                if e.tag==w+"t" and e.text: break
            indexed.append((key,pg,position,len(breaks)>position-cursor))
        cursor+=len(breaks)
    if not cursor: raise ValueError("未发现Word保存的分页标记")
    if len(indexed)!=len(targets): raise ValueError("标题或题注书签未全部定位")
    if not indexed or indexed[0][1]!=1: raise ValueError("第一章未从第1页起排")
    if not len(matched)==len(direct): raise ValueError("存在无法定位到当前稿件的目录页码")
    known=[r for r in indexed if r[1] is not None]
    if any(a[1]>b[1] for a,b in zip(known,known[1:])):
        raise ValueError("已保存目录页码与正文顺序不一致")
    # Word may omit a rendered break at the start of a kept-together block.
    # A complete set of directly matched PAGEREF results needs no interpolation.
    if len(known)==len(indexed):
        return {key:{"page":pg,"source":"PAGEREF"} for key,pg,_,_ in known}
    pages={}
    for i,(key,pg,pos,ambiguous) in enumerate(indexed):
        if pg is not None:
            pages[key]={"page":pg,"source":"PAGEREF"}
            continue
        if ambiguous: continue
        prev=next((r for r in reversed(indexed[:i]) if r[1] is not None),None)
        nxt=next((r for r in indexed[i+1:] if r[1] is not None),None)
        if prev is None or nxt is None: continue
        left=prev[1]+pos-prev[2]
        right=nxt[1]+pos-nxt[2]
        if prev[1]<=left==right<=nxt[1]:
            pages[key]={"page":left,"source":"same_page" if prev[1]==nxt[1] else "lastRenderedPageBreak",
                        "anchors":[prev[0],nxt[0]],"offsets":[pos-prev[2],pos-nxt[2]]}
    # The endnote story may add pages absent from the main text stream. Only allow a positive gap
    # at that explicit section boundary. Interpolation across it has already been rejected above.
    refkey=next((k for part in now if part.find(w+"pPr/"+w+"sectPr") is not None and sty(part)=="Heading1"
                 for k in [attr(part.find(w+"bookmarkStart"),"name")]),None)
    for a,b in zip(known,known[1:]):
        delta=b[1]-a[1]-(b[2]-a[2])
        if delta and (delta<0 or a[0]!=refkey): raise ValueError("页码与保存的分页位置矛盾 "+a[0])
    return pages


def load_pages(doc,parts,targets,path,saved=None):
    signature=fingerprint(dict(
        document=sha256(ET.tostring(doc)).hexdigest(),targets=targets,
        components={k:sha256(v).hexdigest() for k,v in parts.items()
                    if k in {"word/styles.xml","word/settings.xml","word/endnotes.xml","word/footnotes.xml"}
                    or k.startswith(("word/header","word/footer","word/media/"))}))
    result={"layout_sha256":signature,"targets":len(targets),"status":"matched","warnings":[]}
    if saved:
        try:
            pages=read_pages(saved,doc,parts,targets)
        except (OSError,ValueError,KeyError,TypeError,AttributeError,StopIteration,ET.ParseError,zipfile.BadZipFile) as exc:
            result.update(status="fallback",missing=sorted(targets),summary={})
            result["warnings"].append(f"所选Word分页证据无法复用（{exc}）。保留文字目录，未更改旧缓存。")
            return {},result,None
        payload={"layout_sha256":signature,"entries":pages}
        cache={**payload,"payload_sha256":fingerprint(payload)}
    else:
        cache=None
        try:
            if not path.is_file(): raise ValueError("未提供Word分页缓存")
            data=json.loads(path.read_text(encoding="utf-8-sig"))
            check=data.pop("payload_sha256")
            if fingerprint(data)!=check: raise ValueError("分页缓存校验失败")
            if signature!=data["layout_sha256"]: raise ValueError("正文、标题、尾注或版面条件已变化")
            pages=data["entries"]
            if not isinstance(pages,dict) or not pages.keys()<=targets.keys(): raise ValueError("缓存目录项不匹配")
            for entry in pages.values():
                if type(entry["page"])!=int or entry["page"]<1 or entry["source"] not in {"PAGEREF","lastRenderedPageBreak","same_page"}:
                    raise ValueError("缓存页码格式有误")
        except (OSError,ValueError,KeyError,TypeError,AttributeError) as e:
            pages={}
            result["status"]="fallback"
            result["warnings"].append(f"{e}。保留可跳转目录，不写未经核实的页码。请在Word中更新全部目录并保存后重新提取。")
    result["summary"]=dict(Counter(row["source"] for row in pages.values()))
    result["missing"]=sorted(set(targets)-set(pages))
    if result["missing"] and pages:
        result["status"]="partial"
        result["warnings"].append("下列页码缺少一致的Word证据，已留空 "+", ".join(result["missing"]))
    return pages,result,cache
