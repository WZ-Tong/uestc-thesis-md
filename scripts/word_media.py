"""Read existing local image bytes and construct DrawingML. Never download, decode pixels or render."""
from pathlib import Path
from hashlib import sha256
import json
import math
import re
import stat
import struct
import xml.etree.ElementTree as ET
import zlib
from word_parts import A, PIC, WP, R, child
from word_svg import parse, vectors, css_extent

ASVG="http://schemas.microsoft.com/office/drawing/2016/SVG/main"
SVG_EXT="{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
ET.register_namespace("asvg",ASVG)

CHART="http://schemas.openxmlformats.org/drawingml/2006/chart"
ET.register_namespace("c",CHART)

CHART_FILES=(".csv",".xlsx")
MAX_BYTES=50*1024*1024


def reserved_name(name):
    """Reject Windows device names and forbidden characters on every host."""
    stem = name.partition(".")[0].rstrip(" ")
    return bool(re.search(r'[\\/:<>|?*"\x00-\x1f]', name) or
                re.fullmatch(r'(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])', stem, re.I))


def image_path(folder,addr):
    # Reject network paths, Windows device names, traversal and junctions before following them.
    parts=addr.split("/")
    if (not addr or any(c in addr for c in ':\\?#%') or
        any(n in ("",".","..") or n.rstrip(". ")!=n or reserved_name(n) for n in parts)):
        raise ValueError("仅接受稿件目录中的本地相对图片路径 "+addr)
    ext=Path(addr).suffix.lower()
    if ext not in (".png",".jpg",".jpeg",".svg",*CHART_FILES): raise ValueError("插图格式需SVG、PNG、JPEG或带图表标记的CSV、XLSX "+addr)
    if folder is None: return None
    base=Path(folder).resolve()
    p=base
    for name in parts:
        p=p/name
        try: st=p.lstat()
        except FileNotFoundError: return None
        tag=getattr(st,"st_reparse_tag",0)
        if stat.S_ISLNK(st.st_mode) or tag & 0x20000000:
            raise ValueError("图片地址不得经过链接或目录联接 "+addr)
        if not p.resolve().is_relative_to(base): raise ValueError("图片路径越界 "+addr)
        if getattr(st,"st_file_attributes",0)&(0x1000|0x40000|0x400000):
            raise ValueError("图片未保存在本地，请先下载 "+addr)
    if not stat.S_ISREG(st.st_mode) or st.st_size>MAX_BYTES:
        raise ValueError("图片须为不超过50MiB的普通文件 "+addr)
    return p


def dimensions(data,ext):
    if ext in CHART_FILES: return (150.,78.)  # direct data charts have no image dimensions
    if ext=='.svg': return parse(data)[0]  # physical mm, no raster sampling
    if ext=='.png':
        if data[:16]!=b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR' or len(data)<45: raise ValueError("PNG文件头错误")
        pos=8
        seen=False
        while pos<len(data):
            size=int.from_bytes(data[pos:pos+4],"big")
            tag=data[pos+4:pos+8]
            tail=pos+8+size
            if tail+4>len(data) or zlib.crc32(data[pos+4:tail])!=int.from_bytes(data[tail:tail+4],"big"):
                raise ValueError("PNG区块不完整")
            if tag==b'IDAT': seen=True
            if tag==b'IEND':
                if not seen or size or tail+4!=len(data): raise ValueError("PNG图区或末块错误")
                return struct.unpack(">II",data[16:24])
            pos=tail+4
        raise ValueError("缺失PNG图像区块")
    if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'): raise ValueError("JPEG文件头或结尾错误")
    pos=2
    while pos+8<len(data):
        if data[pos]!=255: break
        while pos<len(data) and data[pos]==255: pos+=1
        marker=data[pos]
        length=int.from_bytes(data[pos+1:pos+3],"big")
        if length<2 or pos+1+length>len(data): break
        if marker in (0xc0,0xc1,0xc2):
            h,width=struct.unpack(">HH",data[pos+4:pos+8])
            return width,h
        if marker==0xda: break
        pos+=1+length
    raise ValueError("JPEG帧尺寸不可读")


def load_crops(config_file, config):
    """Read optional PNG masks relative to the config. Keys use merged Markdown paths."""
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("裁边清单键重复 "+key)
            result[key] = value
        return result
    crops = config.get("figure_crops", {})
    if isinstance(crops, str):
        root = Path(config_file).resolve().parent
        if (not crops or "\\" in crops or ":" in crops or crops.startswith("/")
                or any(part in ("", ".", "..") for part in crops.split("/"))):
            raise ValueError("裁边清单须为配置目录内的相对路径")
        target = (root/crops).resolve()
        if not target.is_relative_to(root) or target.suffix.lower() != ".json" or target.stat().st_size > 2**22:
            raise ValueError("裁边清单越界、过大或格式有误")
        crops = json.loads(target.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(crops, dict):
        raise ValueError("裁边清单须按原图片地址索引")
    for addr, c in crops.items():
        image_path(None,addr)
        if (not addr.lower().endswith(".png") or not isinstance(c,dict)
                or set(c)-{"max_width_mm"} != {"sha256", *"ltrb"} or not isinstance(c["sha256"], str)
                or not re.fullmatch("[0-9a-f]{64}",c["sha256"])
                or any(type(c[k]) is not int or c[k] < 0 for k in "ltrb")
                or ("max_width_mm" in c and (type(c["max_width_mm"]) not in (int,float)
                    or not 0 < c["max_width_mm"] <= 10000 or not math.isfinite(c["max_width_mm"])))
                or (not any(c[k] for k in "ltrb") and "max_width_mm" not in c)
                or max(c["l"]+c["r"],c["t"]+c["b"]) >= 100000):
            raise ValueError("PNG 裁边参数有误 "+addr)
    return crops


def measured(image,max_mm,crop=None):
    with image.open('rb') as stream:
        data=stream.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES: raise ValueError("图片超过50MiB")
    ext=image.suffix.lower()
    width,height=dimensions(data,ext)
    if min(width,height)<=0 or width*height>150_000_000: raise ValueError("不合理的图片尺寸")
    if crop:
        if ext!=".png" or sha256(data).hexdigest()!=crop["sha256"]:
            raise ValueError("裁边清单与原件指纹不符 "+image.name)
        width *= (100000-crop["l"]-crop["r"])/100000
        height *= (100000-crop["t"]-crop["b"])/100000
        max_mm=(min(max_mm[0],crop.get("max_width_mm",max_mm[0])),max_mm[1])
    scale=min(max_mm[0]/width,max_mm[1]/height)
    if ext in CHART_FILES: scale=min(1,scale)
    elif ext!='.svg': scale=min(25.4/96,scale)
    elif not css_extent(data): scale=min(1,scale)
    return data,(width*scale,height*scale)

def insert_image(p,package,image,ident,description,max_mm,prepared=None,*,crop=None,spec=None):
    data,mm=prepared or measured(image,max_mm,crop)
    ext=image.suffix.lower()
    cx,cy=(str(round(n*36000)) for n in mm)
    if min(int(cx),int(cy))<1: raise ValueError("图片宽高比异常")
    report=dict(width_mm=round(int(cx)/36000,4),height_mm=round(int(cy)/36000,4),kind=ext[1:])
    if ext in CHART_FILES and spec is None:
        raise ValueError('CSV、XLSX 仅可用于带图表标记的单图')
    if spec is not None and (prepared is not None or ext not in ('.svg',*CHART_FILES) or crop):
        raise ValueError('原生图表只支持单张 SVG 或数据文件')
    def el(node,ns,tag,**attrs):
        return ET.SubElement(node,'{'+ns+'}'+tag,attrs)
    obj=el(child(child(p,'r'),'drawing'),WP,'inline',distT='0',distB='0',distL='0',distR='0')
    el(obj,WP,"extent",cx=cx,cy=cy)
    el(obj,WP,"docPr",id=str(ident),name=f"Figure {ident}",descr=description)
    el(el(obj,WP,"cNvGraphicFramePr"),A,"graphicFrameLocks",noChangeAspect="1")
    if spec is not None:
        graphic=el(el(obj,A,"graphic"),A,"graphicData",uri=CHART)
        el(graphic,CHART,"chart").set("{"+R+"}id",package.add_chart(spec,ident))
        report["native_chart"]=True
        return report
    rid=package.add(f'media/figure{ident}{ext}','image',data,f'rFigure{ident}')
    graphic=el(el(obj,A,"graphic"),A,"graphicData",uri=PIC)
    pic=el(graphic,PIC,"pic")
    nonvisual=el(pic,PIC,"nvPicPr")
    el(nonvisual,PIC,"cNvPr",id=str(ident),name=description)
    el(nonvisual,PIC,"cNvPicPr")
    fill=el(pic,PIC,"blipFill")
    blip=el(fill,A,"blip")
    if ext=='.svg':
        fallback=package.add(f'media/figure{ident}.emf','image',vectors(data),f'rVector{ident}')
        blip.set("{"+R+"}embed",fallback)
        svgel=el(el(blip,A,"extLst"),A,"ext",uri=SVG_EXT)
        el(svgel,ASVG,"svgBlip").set("{"+R+"}embed",rid)
    else:
        blip.set("{"+R+"}embed",rid)
    if crop:
        if ext!=".png" or sha256(data).hexdigest()!=crop["sha256"]:
            raise ValueError("裁边清单与嵌入图件不一致 "+image.name)
        if any(crop[k] for k in "ltrb"):
            el(fill,A,"srcRect",**{k:str(crop[k]) for k in "ltrb"})
    el(el(fill,A,"stretch"),A,"fillRect")
    shape=el(pic,PIC,"spPr")
    transform=el(shape,A,"xfrm")
    el(transform,A,"off",x='0',y='0')
    el(transform,A,"ext",cx=cx,cy=cy)
    el(el(shape,A,"prstGeom",prst="rect"),A,"avLst")
    if crop: report["crop"]=crop
    return report

