"""预估模板字段所需行数。利用原表格可用宽度和字号，无排版引擎时仅作静态预检。"""
import xml.etree.ElementTree as ET
import math
import unicodedata

W="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SPACE="{http://www.w3.org/XML/1998/namespace}space"


def em_width(s):
    # Conservative Times New Roman bold widths; Chinese ideographs take one em.
    def em(c):
        if unicodedata.east_asian_width(c) in {"F","W"}: return 1
        if unicodedata.combining(c): return 0
        if c==" ": return .25
        if c in "ilI.,;:!|'": return .30
        if c in "()[]ftjr-": return .38
        if c in "MWmw": return .90
        if c.isupper(): return .73
        if c.isdigit(): return .50
        return .56
    return sum(em(c) for c in s)


def split_pair(value,limit,override="auto"):
    if override!="auto":
        if not override: return value,""
        if override not in value or value.startswith(override): raise ValueError("请更新题名换行参数")
        i=value.index(override)
        return value[:i],value[i:]
    if em_width(value)<=limit or len(value)<2: return value,""
    cumulative=[0]
    for c in value: cumulative.append(cumulative[-1]+em_width(c))
    def rank(i):
        a,b=cumulative[i],cumulative[-1]-cumulative[i]
        # Prefer existing spaces and semantic boundaries; never split a Latin word if avoidable.
        bad=not value[i-1].isspace()
        between_word=(value[i-1].isascii() and value[i].isascii() and value[i-1].isalnum() and value[i].isalnum())
        return (max(0,max(a,b)-limit),between_word,value[i].isspace(),bad,abs(a-b))
    cut=min(range(1,len(value)),key=rank)
    return value[:cut],value[cut:]


def unwrap(parent):
    for item in list(parent):
        unwrap(item)
        if item.tag==W+"sdt":
            # Keep native cell / run contents. Remove all template data binding, glossary and stale calendar data.
            node=item.find(W+"sdtContent")
            if node is None: raise ValueError("模板控件无内容")
            at=list(parent).index(item)
            parent.remove(item)
            for e in reversed(node): parent.insert(at,e)


def property_node(pp,name,before=()):
    tag=W+name
    current=pp.find(tag)
    if current is not None: return current
    item=ET.Element(tag)
    pp.insert(next((i for i,c in enumerate(pp) if c.tag in {W+n for n in before}),len(pp)),item)
    return item


def fill_cover(elements,config,zh,en):
    tpl=config["template"]
    page_width=config["layout"]["page_width"]-2*config["layout"]["margin"]
    lookup={(i["page"],i["row"],i["cell"],i["paragraph"]):i["key"] for i in tpl["slots"]}
    if len(lookup)!=len(tpl["slots"]): raise ValueError("封面字段坐标重复")
    info={"method":"按模板单元格宽度和字号估算，使用配置指定的宽度余量，非Word实测。","fields":[],
          "warnings":[],"overflow":[],"reclaimed_blank_twips":{}}
    slots=[]
    for page,t in enumerate([e for e in elements if e.tag==W+"tbl"],1):
        unwrap(t)
        rows=t.findall(W+"tr")
        for i,row in enumerate(rows):
            for j,cell in enumerate(row.findall(W+"tc"),1):
                width=cell.find(W+"tcPr/"+W+"tcW")
                points=int(width.get(W+"w"))/20
                if width.get(W+"type")=="pct": points*=page_width/5000
                for k,para in enumerate(cell.findall(W+"p"),1):
                    key=lookup.get((page,i+1,j,k))
                    if not key: continue
                    size=para.find(W+"r/"+W+"rPr/"+W+"sz")
                    fs=int(size.get(W+"val"))/2 if size is not None else 12
                    slots.append((page,i,key,para,fs,points))
    missing=set(lookup.values())-{s[2] for s in slots}
    if missing or len(slots)!=len(lookup): raise ValueError(f"模板字段未匹配 {missing}")
    def limit(key):
        return min(tpl["width_safety"]*pts/fs for _,_,k,_,fs,pts in slots if k==key)
    values={k:v.strip() or tpl["placeholder"] for k,v in config["cover"].items()}
    if any(any(c in v for c in "\r\n\t") for v in values.values()):
        raise ValueError("封面配置不接受制表符或手工换行，分行请使用对应字段")
    for key,pattern in tpl["computed"].items(): values[key]=pattern.format_map(values)
    values["discipline_en_2"]=config["cover"]["discipline_en_2"].strip()
    if not values["discipline_en_2"]:
        values["discipline_en_1"],values["discipline_en_2"]=split_pair(values["discipline_en_1"],limit("discipline_en_1"))
    for lang,title,key1,key2 in (("zh",zh,"title_zh","title_zh_line2"),("en",en,"title_en_1","title_en_2")):
        values[key1],values[key2]=split_pair(title,min(limit(key1),limit(key2)),
                                              config["title_break_before"].get(lang,"auto"))
        info[lang+"_title_lines"]=[values[k] for k in (key1,key2) if values[k]]
    if len("".join(zh.split()))>tpl["title_max_chars"]: info["warnings"].append("中文题名字符数超出建议限制，请按学校要求核对")
    growth={}
    for page,i,key,p,fs,points in slots:
        value=values[key]
        capacity=tpl["width_safety"]*points/fs
        line_width=em_width(value)
        lines=max(1,math.ceil(line_width/capacity))
        long_word=max([em_width(token) for token in value.split() if token.isascii()]+[0])>capacity
        allowed=1 if key.startswith(("title_","discipline_en_")) else 2
        height=round(fs*25)
        target=f"{page}.{i+1} {key}"
        if lines>allowed or long_word:
            info["overflow"].append(target)
            info["warnings"].append(f"{target} 超出预留空间或单词过长，已保留完整内容")
        elif lines>1: info["warnings"].append(f"{target} 预计折行，请核对相邻栏及下划线")
        if lines>1:
            growth[page,i]=max(growth.get((page,i),0),(lines-1)*height)
        info["fields"].append({"page":page,"row":i+1,"key":key,"font_pt":fs,
                               "cell_width_pt":round(points,2),"capacity_em":round(capacity,2),
                               "estimated_em":round(line_width,2),"estimated_lines":lines})
        pp=p.find(W+"pPr")
        if key!="udc_label":
            for ind in list(pp.findall(W+"ind")): pp.remove(ind)
            property_node(pp,"jc",("rPr",)).set(W+"val","center")
            if lines>1:
                prop=property_node(pp,"spacing",("ind","jc","rPr"))
                prop.set(W+"line",str(height))
                prop.set(W+"lineRule","atLeast")
            # Keep the original table width and font. Let Word wrap long fields inside their own cells.
        for ix,t in enumerate(p.iter(W+"t")):
            t.text=value if ix==0 else ""
            t.set(SPACE,"preserve")
    for table in (e for e in elements if e.tag==W+"tbl"):
        for cell in table.iter(W+"tc"):
            lines=cell.findall(W+"p")
            # Remove unused continuation paragraphs only within title cells. Retain the actual table grid.
            if len(lines)==2 and lines[-1] in [p for _,_,key,p,_,_ in slots
                      if key in ("title_zh_line2","title_en_2") and not values[key]]:
                cell.remove(lines[-1])
                valign=cell.find(W+"tcPr/"+W+"vAlign")
                if valign is not None: valign.set(W+"val","center")
            if len(lines)==1 and lines[0] in [p for _,_,key,p,_,_ in slots
                      if key in ("title_zh_line2","discipline_en_2") and not values[key]]:
                border=cell.find(W+"tcPr/"+W+"tcBorders/"+W+"bottom")
                if border is not None: border.set(W+"val","nil")
    for page,table in enumerate([e for e in elements if e.tag==W+"tbl"],1):
        rows=table.findall(W+"tr")
        wanted=sum(amount for (pg,_),amount in growth.items() if page==pg)
        spare=wanted
        for number in tpl["spacer_rows"][str(page)]:
            idx=number-1
            if not spare: break
            current=rows[idx]
            if any((t.text or '').strip() for t in current.iter(W+"t")): continue
            trh=current.find(W+"trPr/"+W+"trHeight")
            old=int(trh.get(W+"val"))
            reclaimed=min(spare,max(0,old-340))
            trh.set(W+"val",str(old-reclaimed))
            spare-=reclaimed
        info["reclaimed_blank_twips"][str(page)]=wanted-spare
        if spare>0: info["warnings"].append(f"第{page}页预计需额外{spare/20:.1f}磅，须复核是否跨页")
        if spare>500: info["overflow"].append(f"第{page}页垂直空间")
    return info

