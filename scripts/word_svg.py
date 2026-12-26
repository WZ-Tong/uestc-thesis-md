"""Restricted, self-contained SVG. Encode the same primitives as EMF vector records.
No graphics API, image renderer, font installation, external resources or bitmap paths.
"""
import re
import math
from struct import pack
from xml.etree import ElementTree as ET

SVG="{http://www.w3.org/2000/svg}"
COMMON='fill stroke stroke-width stroke-linejoin stroke-linecap stroke-dasharray'
ATTRS={
    'svg':'width height viewBox', 'g':'', 'title':'', 'desc':'',
    'rect':'x y width height fill-opacity '+COMMON, 'line':'x1 y1 x2 y2 '+COMMON,
    'path':'d fill-rule fill-opacity stroke-opacity stroke-miterlimit '+COMMON,
    'circle':'cx cy r '+COMMON, 'ellipse':'cx cy rx ry '+COMMON,
    'polyline':'points '+COMMON, 'polygon':'points '+COMMON,
    'text':'x y fill font-size font-family font-weight text-anchor',
}
HEX=re.compile(r'#[0-9a-fA-F]{6}')
NUM=re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')

def scalar(s):
    if not NUM.fullmatch(s) or not math.isfinite(v:=float(s)) or abs(v)>100000:
        raise ValueError('SVG数值非法 '+s[:25])
    return v

def values(s):
    return [scalar(x) for x in re.split('[, \t\r\n]+',s.strip())]

def mm(s):
    unit=re.fullmatch('(.+?)(mm|cm|in|pt|px)?',s or '')
    if not unit: raise ValueError('SVG缺少宽高')
    return scalar(unit[1])*{'mm':1,'cm':10,'pt':25.4/72,'in':25.4,'px':25.4/96,None:25.4/96}[unit[2]]

def color(s):
    if s=='none': return None
    if m:=re.fullmatch(r'rgb\(\s*([\d.]+)%\s*,\s*([\d.]+)%\s*,\s*([\d.]+)%\s*\)',s):
        channels=[scalar(x) for x in m.groups()]
        if any(not 0<=x<=100 for x in channels): raise ValueError('SVG百分比颜色超范围')
        return int.from_bytes(bytes(math.floor(x*255/100+.5) for x in channels),'little')
    if not HEX.fullmatch(s): raise ValueError('SVG颜色须为#rrggbb、百分比RGB或none '+s[:40])
    return int.from_bytes(bytes.fromhex(s[1:]),'little')

def straight_path(node,fill):
    """One explicit absolute M/L subpath. Cairo may end Z with a move back to the start."""
    tokens=node.get('d','').split()
    if not 6<=len(tokens)<=150004 or tokens[0]!='M': raise ValueError('SVG路径起点或长度不符')
    points=[(scalar(tokens[1]),scalar(tokens[2]))]
    i=3
    while i+2<len(tokens) and tokens[i]=='L':
        points.append((scalar(tokens[i+1]),scalar(tokens[i+2])))
        i+=3
    if len(points)<2: raise ValueError('SVG路径无直线段')
    if i==len(tokens):
        if fill is not None: raise ValueError('开放路径必须声明fill=none')
        return 'polyline',points
    if tokens[i]!='Z' or len(points)<3:
        raise ValueError('SVG仅支持显式绝对直线和单闭合多边形')
    tail=tokens[i+1:]
    if tail and (len(tail)!=3 or tail[0]!='M' or (scalar(tail[1]),scalar(tail[2]))!=points[0]):
        raise ValueError('闭合后的移动须指向起点，不能附加其他子路径')
    return 'polygon',points

def css_extent(data):
    """Call only on validated static SVG. A px/unitless view scales to the available cell."""
    root=ET.fromstring(data)
    return all(v.endswith('px') or NUM.fullmatch(v) for v in (root.get('width',''),root.get('height','')))

def parse(data):
    if len(data)>8*1024*1024: raise ValueError('SVG过大')
    src=data.decode('utf-8-sig')
    if ('<!' in src or '\0' in src or '<?' in re.sub(r'^<\?xml\s+[^?]*\?>','',src)
            or re.search(r'encoding\s*=\s*["\'](?!utf-8["\'])',src,re.I)):
        raise ValueError('SVG只接受UTF-8及静态图元，不得含DTD、外部声明或处理指令')
    try: root=ET.fromstring(src)
    except ET.ParseError as exc: raise ValueError('SVG解析失败') from exc
    if root.tag!=SVG+'svg': raise ValueError('SVG根或命名空间错误')
    dims=(mm(root.get('width')),mm(root.get('height')))
    view=values(root.get('viewBox',''))
    if (len(view)!=4 or min(view[2:])<=0 or not 0.1<=min(dims)<=max(dims)<=2000 or
        abs(view[2]/view[3]*dims[1]/dims[0]-1)>.002):
        raise ValueError('SVG画布尺寸缺失或与viewBox比例不符')
    x0,y0,w,h=view
    shapes=[];ids=set()
    for node in root.iter():
        tag=node.tag.removeprefix(SVG)
        if (not node.tag.startswith(SVG) or tag not in ATTRS or (tag=='svg' and node is not root) or
            node.attrib.keys()-set(ATTRS[tag].split())-{'id'} or len(node) and tag not in ('svg','g')):
            raise ValueError('SVG不支持嵌图、脚本、链接、样式表、变换及未列明图元 '+tag)
        if any(re.search(r'url\s*\(|@import|(?:data|javascript|file|https?):|[\\;{}]',v,re.I) for v in node.attrib.values()):
            raise ValueError('SVG含非本地图形数据')
        if 'id' in node.attrib:
            val=node.attrib['id']
            if val in ids: raise ValueError('SVG的id重复 '+val)
            ids.add(val)
        if ((node.tail or '').strip() or tag not in ('title','desc','text') and (node.text or '').strip()):
            raise ValueError('意外的SVG文本节点')
        if tag in ('svg','g','title','desc'): continue
        def at(k,default='0'): return scalar(node.get(k,default))
        fill=color(node.get('fill','#000000'))
        stroke=color(node.get('stroke','none'))
        width=at('stroke-width','1')
        if width<0: raise ValueError('SVG线宽不能为负')
        if width==0: stroke=None
        if any(at(k,'1')!=1 for k in ('fill-opacity','stroke-opacity')):
            raise ValueError('不支持透明或叠层SVG，须选用不透明单层原件')
        if tag=='path':
            if (node.get('fill-rule','nonzero')!='nonzero' or at('stroke-miterlimit','10')!=10 or
                (fill is None and stroke is None)):
                raise ValueError('SVG路径填充规则、折角限制或描边不支持')
            tag,xy=straight_path(node,fill)
        elif tag in ('polyline','polygon'):
            pairs=values(node.get('points',''))
            if len(pairs)%2 or not (4 if tag=='polyline' else 6)<=len(pairs)<=100000:
                raise ValueError('SVG点集不完整')
            xy=list(zip(pairs[::2],pairs[1::2]))
            if tag=='polyline' and fill is not None and len(xy)>2:
                raise ValueError('折线应明示fill=none')
        elif tag=='line':
            xy=[(at('x1'),at('y1')),(at('x2'),at('y2'))]
        elif tag=='text':
            xy=[(at('x'),at('y'))]
            if (not node.text or not node.text.strip() or len(node.text)>1024 or not 0<at('font-size')<=5000 or
                fill is None or node.get('text-anchor','start') not in ('middle','start','end') or
                node.get('font-weight','400') not in ('400','700','normal','bold')):
                raise ValueError('SVG文字、字号、颜色、字重或定位不符')
        else:
            if tag=='rect':
                x,y=at('x'),at('y')
                a=w if node.get('width')=='100%' else at('width')
                b=h if node.get('height')=='100%' else at('height')
            else:
                a=2*at('r' if tag=='circle' else 'rx')
                b=2*at('r' if tag=='circle' else 'ry')
                x,y=at('cx')-a/2,at('cy')-b/2
            if min(a,b)<=0: raise ValueError('SVG图元尺寸必须为正')
            # VPR paints a solid white page extending 10% on each side. Only this
            # single backdrop may exceed the viewport. Source bytes remain intact.
            if (not shapes and tag=='rect' and fill==0xffffff and stroke is None
                    and node is root[0] and 'stroke' not in node.attrib
                    and all(math.isclose(q,r,abs_tol=1e-7) for q,r in
                        zip((x,y,a,b),(x0-w/10,y0-h/10,w*1.2,h*1.2)))):
                x,y,a,b=x0,y0,w,h
            xy=[(x,y),(x+a,y+b)]
        if any(not (x0-1e-7<=x<=x0+w+1e-7 and y0-1e-7<=y<=y0+h+1e-7) for x,y in xy):
            raise ValueError(f'SVG图元坐标或文字定位点越过画布 {tag} {xy[:2]}')
        shapes.append((tag,node,xy,fill,stroke,width))
    if not 0<len(shapes)<50000: raise ValueError('SVG无可用图元或图元过多')
    return dims,view,shapes

def vectors(data):
    """Use 1/256 CSS px for native pixel viewports, otherwise 1/100 mm."""
    dims,(x0,y0,w,h),items=parse(data)
    fw,fh=[round(x*100) for x in dims]
    width,height=fw,fh
    device=(10000,10000,100,100)
    if (css_extent(data) and w.is_integer() and h.is_integer() and
            all(math.isclose(n*25.4/96,m) for n,m in zip((w,h),dims))):
        # Native Cairo line vertices are on a 1/256 unit grid. Preserve that grid
        # and the exact 5:3 dash ratio instead of quantizing to whole frame units.
        width,height=int(w)*256,int(h)*256
        device=(96*256*10,96*256*10,254,254)
    rect=(0,0,width-1,height-1)
    scale=width/w
    def d(x): return max(1,round(x*scale))
    records=[]; objects={}
    def add(kind,payload):
        payload+=b'\0'*(-len(payload)%4)
        records.append(pack('<II',kind,len(payload)+8)+payload)
    def u(kind,*nums): add(kind,pack('<'+'I'*len(nums),*nums))
    def select(kind,payload):
        key=kind,payload
        if key not in objects:
            handle=len(objects)+1
            if handle>=65534: raise ValueError('EMF对象过多')
            objects[key]=handle
            add(kind,pack('<I',handle)+payload)
        u(37,objects[key])
    u(18,1)  # transparent background
    u(19,2)  # nonzero winding
    for tag,node,xy,fill,stroke,sw in items:
        points=[(round((x-x0)*scale),round((y-y0)*height/h)) for x,y in xy]
        if tag=='text':
            name=node.get('font-family','DengXian').split(',')[0].strip(" '\"")
            face=name.encode('utf-16le')
            if not name or len(face)>62: raise ValueError('SVG字体名无效')
            weight=700 if node.get('font-weight') in ('bold','700') else 400
            font=pack('<5i8B64s',-d(scalar(node.get('font-size'))),0,0,0,weight,0,0,0,1,0,0,0,0,face)
            select(82,font.ljust(320,b'\0'))
            u(22,24|{'middle':6,'end':2,'start':0}[node.get('text-anchor','start')])
            u(24,fill)
            string=node.text.encode('utf-16le')
            # Native UTF-16 text, baseline and font advance. No glyph rasterization.
            add(84,pack('<4iIff2i3I4iI',*rect,2,1.0,1.0,*points[0],len(string)//2,76,0,*rect,0)+string)
            continue
        if stroke is None:
            u(37,0x80000008)  # NULL_PEN
        else:
            dash=values(node.get('stroke-dasharray')) if 'stroke-dasharray' in node.attrib else []
            if dash and (min(dash)<=0 or len(dash)>16): raise ValueError('SVG虚线节距异常')
            if len(dash)%2: dash*=2
            cap={'round':0,'square':256,'butt':512}.get(node.get('stroke-linecap','butt'))
            join={'round':0,'bevel':4096,'miter':8192}.get(node.get('stroke-linejoin','miter'))
            if cap is None or join is None: raise ValueError('SVG线端或折角格式有误')
            style=65536|cap|join|(7 if dash else 0)
            offset=52+len(dash)*4
            select(95,pack('<10I'+'I'*len(dash),offset,0,offset,0,style,d(sw),0,stroke,0,len(dash),*map(d,dash)))
        if fill is None: u(37,0x80000005)  # NULL_BRUSH
        else: select(39,pack('<III',0,fill,0))
        if tag in ('rect','ellipse','circle'):
            add(43 if tag=='rect' else 42,pack('<4i',*points[0],*points[1]))
        else:
            add(3 if tag=='polygon' else 4,pack('<4iI',*rect,len(points))+b''.join(pack('<ii',*p) for p in points))
    u(14,0,16,20)
    payload=b''.join(records)
    header=pack('<II8i4IHH3I4i',1,88,*rect,0,0,fw,fh,0x464d4520,65536,
        88+len(payload),len(records)+1,len(objects)+1,0,0,0,0,*device)
    return header+payload

