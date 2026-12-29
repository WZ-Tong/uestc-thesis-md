"""Read-only inspection of caption ownership, layout, image parts and EMF records."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import re
import struct

W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
A='{http://schemas.openxmlformats.org/drawingml/2006/main}'
WP='{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}'
SVG='{http://schemas.microsoft.com/office/drawing/2016/SVG/main}'
CHART='http://schemas.openxmlformats.org/drawingml/2006/chart'
CHART_REF='{'+CHART+'}chart'
SVG_ID='{96DAC541-7B7A-43D3-8B79-37D633B846F1}'

def field(p,path,name='val'):
    node=p.find('/'.join(W+x for x in path.split('/')))
    return node.get(W+name,'') if node is not None else ''

def require(ok,description):
    if not ok: raise ValueError(description)

def emf_records(data,source):
    """Check record boundaries, selected objects, labels and primitive counts without playback."""
    require(len(data)>88 and data[40:44]==b' EMF','EMF签名错误')
    size,count,slots=struct.unpack_from('<IIH',data,48)
    require(size==len(data) and slots>0,'EMF大小或句柄数量错误')
    _,_,fw,fh=struct.unpack_from('<4i',data,24)
    require(min(fw,fh)>0,'EMF物理尺寸错误')
    idx=0; handles=set(); types=[]; labels=[]; geometry=Counter()
    brushes={0x80000005:None};pens={0x80000008:None};paths=[]
    brush=pen=None
    while idx<len(data):
        k,n=struct.unpack_from('<II',data,idx)
        require(k in (1,3,4,14,18,19,22,24,37,39,42,43,82,84,95),'EMF出现非预期或非矢量记录')
        require(n>=8 and n%4==0 and idx+n<=len(data),'EMF记录错位')
        record=data[idx:idx+n]
        if k in (39,82,95):
            h=struct.unpack_from('<I',record,8)[0]
            require(h not in handles and 0<h<slots,'EMF句柄错误')
            handles.add(h)
            if k==39:
                require(n==24 and struct.unpack_from('<I',record,12)[0]==0,'EMF填充画刷格式有误')
                brushes[h]=struct.unpack_from('<I',record,16)[0]
            if k==95:
                require(struct.unpack_from('<I',record,16)[0]==0 and
                        struct.unpack_from('<I',record,24)[0]==0,'EMF画笔含位图')
                style,wide,solid,rgb,hatch,n_dash=struct.unpack_from('<6I',record,28)
                require(solid==0 and hatch==0 and n_dash<=32 and 52+4*n_dash==n,'EMF虚线记录无效')
                pens[h]=(style,wide,rgb,struct.unpack_from('<'+'I'*n_dash,record,52))
        if k==37:
            h=struct.unpack_from('<I',record,8)[0]
            require(h in handles or h in (0x80000008,0x80000005),'EMF对象未定义')
            if h in brushes: brush=brushes[h]
            if h in pens: pen=pens[h]
        if k in (3,4):
            point_count=struct.unpack_from('<I',record,24)[0]
            require(n==28+8*point_count,'EMF折线或多边形点数错误')
            paths.append((k,list(struct.iter_unpack('<ii',record[28:])),brush,pen))
        if k in (42,43):
            require(n==24,'EMF矩形或椭圆记录无效')
            paths.append((k,list(struct.iter_unpack('<ii',record[8:])),brush,pen))
        if k==84:
            length,off=struct.unpack_from('<II',record,44)
            require(76<=off and off+2*length<=len(record),'EMF文字偏移不符')
            labels.append(record[off:off+2*length].decode('utf-16le'))
        if k in (3,4,42,43,84): geometry[k]+=1
        types.append(k);idx+=n
    require(len(types)==count and types[0]==1 and types[-1]==14 and len(handles)+1==slots,'EMF首尾或总数错误')
    from word_svg import parse
    dims,view,items=parse(source)
    expected=Counter({'text':84,'line':4,'polyline':4,'polygon':3,'rect':43,'ellipse':42,'circle':42}[x[0]] for x in items)
    require(geometry==expected and labels==[item[1].text for item in items if item[0]=='text'],'EMF图元或文字与SVG不一致')
    require([fw,fh]==[round(v*100) for v in dims],'EMF画框与SVG不符')
    x0,y0,w,h=view
    x,y,right,bottom=struct.unpack_from('<4i',data,8)
    width_units,height_units=right+1,bottom+1
    dx,dy,mx,my=struct.unpack_from('<4i',data,72)
    require(x==0 and y==0 and min(dx,dy,mx,my,width_units,height_units)>0 and
            abs(width_units*mx/dx-fw/100)<=.005001 and abs(height_units*my/dy-fh/100)<=.005001,
            'EMF设备、坐标系与物理尺寸不符')
    def step(v): return max(1,round(v*(width_units/w)))
    ordered=[i for i in items if i[0]!='text']
    for (record,points,brush,pen),(tag,node,xy,fill,stroke,width) in zip(paths,ordered,strict=True):
        require(record=={'polygon':3,'polyline':4,'line':4,'rect':43,'ellipse':42,'circle':42}[tag] and
                brush==fill and points==[(round((x-x0)*(width_units/w)),round((y-y0)*height_units/h)) for x,y in xy],
                'EMF几何坐标、顺序或填充色与SVG不一致')
        expected_pen=None
        if stroke is not None:
            dash=[step(float(s)) for s in re.split(r'[,\s]+',node.get('stroke-dasharray','').strip()) if s]
            if len(dash)%2: dash*=2
            cap={'butt':2,'round':0,'square':1}[node.get('stroke-linecap','butt')]
            join={'miter':2,'round':0,'bevel':1}[node.get('stroke-linejoin','miter')]
            expected_pen=(0x10000+cap*256+join*4096+(7 if dash else 0),step(width),stroke,tuple(dash))
        require(pen==expected_pen,'EMF线色、宽度、线端、折角或虚线节距不一致')
    return dict(records=count,labels=len(labels),primitives=sum(geometry.values()),
                shape_checks=len(paths),dashed=sum(bool(p and p[3]) for _,_,_,p in paths))

def sources(md):
    result={};current=None
    for line in md.splitlines():
        line=line.strip()
        if m:=re.fullmatch(r'<!-- 分图 F([\dA-Z]+-\d+) (rows|cols)=([0-9,/]+)(?: widths=([0-9,]+))? -->',line):
            key,mode,fmt,widths=m.groups()
            if mode=='rows':
                grid=[[(int(w),1) for w in row.split(',')] for row in fmt.split('/')]
            else:
                counts=fmt.split(',')
                sizes=widths.split(',') if widths else ['1']*len(counts)
                grid=[[(int(w),int(n)) for w,n in zip(sizes,counts,strict=True)]]
            current=result[key]=dict(grid=grid,assets=[])
        elif m:=re.fullmatch(r'!\[图([\dA-Z]+-\d+)\s+([^\]]+)\]\((.*)\)',line):
            result[m[1]]=dict(grid=[],assets=[(m[2].strip(),m[3].strip())])
        elif current and (m:=re.fullmatch(r'!\[([^\]]+)\]\((.*)\)',line)):
            current['assets'].append((m[1].strip(),m[2].strip()))
        elif line.startswith('**图'): current=None
    return result

def check_grid(grid,expected,limit):
    require(field(grid,'tblPr/jc')=='center' and field(grid,'tblPr/tblLayout','type')=='fixed','图组非居中定宽')
    require(all(field(grid,'tblPr/tblBorders/'+k)=='nil' for k in ('left','top','bottom','right','insideV','insideH')),'图组边框未关闭')
    cols=[int(c.get(W+'w')) for c in grid.find(W+'tblGrid')]
    require(abs(sum(cols)*25.4/1440-limit)<.02 and min(cols)>0,'图组宽度超限')
    slots=[]
    for tr,row in zip(grid.findall(W+'tr'),expected,strict=True):
        require(tr.find(W+'trPr/'+W+'cantSplit') is not None,'分图行未防拆')
        ix=0
        for j,(tc,(weight,count)) in enumerate(zip(tr.findall(W+'tc'),row,strict=True)):
            span=int(field(tc,'tcPr/gridSpan') or '1')
            outer=int(field(tc,'tcPr/tcW','w'))
            require(field(tc,'tcPr/vAlign')=='center' and outer==sum(cols[ix:ix+span]),'分图单元格宽度或对齐有误')
            ix+=span
            left,right=[int(field(tc,'tcPr/tcMar/'+k,'w'))*25.4/1440 for k in ('left','right')]
            require(abs(left-(2 if j else 0))<.02 and abs(right-(2 if j<len(row)-1 else 0))<.02,'分图栏距有误')
            width=outer*25.4/1440-left-right
            require(abs(width-(limit-4*(len(row)-1))*weight/sum(k[0] for k in row))<.06,'分图宽度占比不符')
            ps=tc.findall(W+'p')
            require(len(ps)==2*count,'分图及分题段落数不符')
            for p,label in zip(ps[::2],ps[1::2]):
                require(field(p,'pPr/pStyle') in ('PanelPending','FigurePanel') and
                        field(label,'pPr/pStyle')=='PanelCaption' and not list(label.iter(W+'bookmarkStart')),'分图与分题样式或书签不符')
                slots.append((p,width))
        require(ix==len(cols),'分图网格未填满')
    return slots

def chart_layout(plot):
    """Recover one supported plot. Reject mixed plots or ambiguous directions."""
    c='{'+CHART+'}'
    areas=plot.findall(c+'chart/'+c+'plotArea')
    require(len(areas)==1,'原生图表绘图区不唯一')
    nodes=[node for node in areas[0] if node.tag.endswith('Chart')]
    require(len(nodes)==1,'原生图表类型不唯一')
    node=nodes[0]
    kinds={c+k+'Chart':k for k in ('bar','line','area','pie','doughnut','scatter')}
    kind=kinds.get(node.tag)
    require(kind is not None,'原生图表类型不支持')
    dirs=[d.get('val') for d in node.findall(c+'barDir')]
    groups=[g.get('val') for g in node.findall(c+'grouping')]
    if kind=='bar':
        require(dirs in (['bar'],['col']) and groups in (['clustered'],['stacked']),
                '原生图表方向或分组无效')
        kind='bar' if dirs==['bar'] else 'column'
        if groups==['stacked']:
            kind='stacked_'+kind
    else:
        require(not dirs and groups==(['standard'] if kind in ('line','area') else []),
                '原生图表方向或分组无效')
    if kind=='scatter':
        require([v.get('val') for v in node.findall(c+'scatterStyle')]==['marker'],
                '散点图须为独立数据点')
    series=node.findall(c+'ser')
    require(1<=len(series)<=255 and series==list(plot.iter(c+'ser')),'原生图表系列缺失或重复')
    if kind in ('pie','doughnut'):
        require(len(series)==1 and not areas[0].findall(c+'valAx') and not areas[0].findall(c+'catAx'),
                '饼图和圆环图须为不带坐标轴的单系列')
    return kind,series


def chart_titles(plot,kind):
    """For scatter, the first worksheet column is the numeric horizontal axis."""
    c='{'+CHART+'}'
    title=c+'title//'+A+'t'
    if kind in ('pie','doughnut'):
        return None,plot.findtext(c+'chart/'+title)
    axes=plot.findall(c+'chart/'+c+'plotArea/'+c+'valAx')
    if kind!='scatter':
        require(len(axes)==1,'数值轴缺失或重复')
        return None,axes[0].findtext(title)
    require(len(axes)==2,'散点图须有两个数值轴')
    labels={}
    for axis in axes:
        ids=axis.findall(c+'axId')
        require(len(ids)==1,'散点图坐标轴标识错误')
        labels[ids[0].get('val')]=axis.findtext(title)
    require(set(labels)=={'1','2'},'散点图横纵轴标识错误')
    return labels['1'],labels['2']


def chart_ranges(plot,sheet,spec):
    """Cross-check series against actual worksheet rows, including the unplotted baseline."""
    c='{'+CHART+'}'
    x='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    rows=sheet.findall(x+'sheetData/'+x+'row')
    kind,series=chart_layout(plot)
    require(kind==spec.get('kind','column'),'原生图表类型或方向与源稿不一致')
    from word_chart import _check, read_options
    _check(spec)
    options={'style':spec.get('style','print')}
    if 'colors' in spec:
        options['colors']=[v.upper() for v in spec['colors']]
    if 'patterns' in spec:
        options['patterns']=spec['patterns']
    require(read_options(plot)==options,'图表颜色、纹理或打印样式与源稿不一致')
    scatter=kind=='scatter'
    x_title,title=chart_titles(plot,kind)
    require(title==spec['axis_title'] and x_title==spec.get('x_title'),'图表标题或坐标轴名称与源稿不一致')
    n=len(spec['series'])
    relative=spec['mode']=='relative_percent'
    first=3 if relative else 2
    last=len(spec['categories'])+1
    require(first<=last==len(rows) and len(series)==n and
            all(len(row)==1+n*(1+relative) for row in rows),'原生图表与数据表行列数不符')
    if scatter:
        require(rows[0][0].findtext(x+'is/'+x+'t')==x_title and
                all(row[0].get('t','n')=='n' and row[0].find(x+'f') is None for row in rows[1:]),
                '散点图横坐标须为数值列且列名与横轴一致')
    categories=[row[0].findtext(x+'v' if scatter else x+'is/'+x+'t') for row in rows[1:]]
    require(categories==spec['categories'],'工作簿中的基准或分类与源数据不符')

    def verify(ref,kind,column,values):
        expected=f'Data!${column}${first}:${column}${last}'
        require(ref is not None and ref.findtext(c+'f')==expected,'原生图表引用了错误的工作表范围')
        cache=ref.find(c+kind+'Cache')
        require(cache is not None and cache.find(c+'ptCount') is not None,'图表缓存缺失')
        points=cache.findall(c+'pt')
        require(cache.find(c+'ptCount').get('val')==str(len(values)) and
                [(p.get('idx'),p.findtext(c+'v')) for p in points]==
                [(str(i),v) for i,v in enumerate(values)],'图表缓存点数、下标或数值与工作簿不符')

    for j,entry in enumerate(series,1):
        # Series names in legends are references too. Keep their cache bound to row 1.
        name_ref=entry.find(c+'tx/'+c+'strRef')
        heading=rows[0][j]
        label=spec['series'][j-1]['name']
        cell=heading.get('r','').removesuffix('1')
        require(re.fullmatch('[A-Z]+',cell) and heading.findtext(x+'is/'+x+'t')==label and
                name_ref is not None and name_ref.findtext(c+'f')==f'Data!${cell}$1' and
                [v.text for v in name_ref.findall(c+'strCache/'+c+'pt/'+c+'v')]==[label],
                '图表系列名称或图例引用与工作簿不一致')
        col=j+n if relative else j
        name=rows[0][col].get('r','').removesuffix('1')
        require(re.fullmatch('[A-Z]+',name),'图表工作簿列标无效')
        require([row[j].findtext(x+'v') for row in rows[1:]]==
                [str(v) for v in spec['series'][j-1]['values']],'工作簿原值与图表数据源不符')
        if relative:
            require(all(row[col].find(x+'f') is not None for row in rows[1:]),
                    '工作簿基准或相对变化率公式缺失')
        if scatter:
            verify(entry.find(c+'xVal/'+c+'numRef'),'num','A',categories)
        else:
            verify(entry.find(c+'cat/'+c+'strRef'),'str','A',categories[first-2:])
        verify(entry.find(c+('yVal' if scatter else 'val')+'/'+c+'numRef'),'num',name,
               [row[col].findtext(x+'v') for row in rows[first-1:]])
    return dict(workbook_data_rows=last-1,chart_first_row=first,chart_points_per_series=last-first+1)


def inspect_media(docx,source,body,md,targets,config,specs=None):
    from word_media import image_path,dimensions,measured,CHART_FILES
    from word_chart import chart_parts,chart_specs,color_warnings
    if specs is None: specs=chart_specs(md,base=source.parent, chart_style=config.get('chart_style','auto'))
    items=sources(md)
    groups=[k for k,v in items.items() if v['grid']]
    expected_media=set();rows=[];errors=[];seen=[]
    limit,max_h=config['image_max_mm']
    with ZipFile(docx) as archive:
        cts=ET.fromstring(archive.read('[Content_Types].xml'))
        bypart={s.get('PartName','').lstrip('/'):s.get('ContentType','') for s in cts}
        byext={s.get('Extension'):s.get('ContentType','') for s in cts}
        rels=ET.fromstring(archive.read('word/_rels/document.xml.rels'))
        images={r.get('Id') for r in rels if r.get('Type')==R[1:-1]+'/image'}
        regular={name for name in archive.namelist() if name.startswith('word/media/figure')}
        packaged={n for n in archive.namelist() if n.startswith(('word/charts/','word/embeddings/'))}
        chart_rels={r.get('Id') for r in rels if r.get('Type')==R[1:-1]+'/chart'}
        checked_parts=set()
        checked_rids=set()
        def check_chart(inline,spec,expected_mm):
            graphic=inline.find(A+'graphic/'+A+'graphicData')
            require(graphic is not None and graphic.get('uri')==CHART and
                    [child.tag for child in graphic]==[CHART_REF] and inline.find('.//'+A+'blip') is None,
                    '原生图表对象缺失或被图片替代')
            ident=int(inline.find(WP+'docPr').get('id'))
            rid=graphic[0].get(R+'id')
            main=f'word/charts/chart{ident}.xml'
            relation=f'word/charts/_rels/chart{ident}.xml.rels'
            book=f'word/embeddings/data{ident}.xlsx'
            links=[r for r in rels if r.get('Id')==rid]
            require(len(links)==1 and rid in chart_rels and rid not in checked_rids and
                    targets.get(rid)==main and links[0].get('Target')==main[5:] and
                    links[0].get('TargetMode','Internal')=='Internal','原生图表关系异常')
            checked_rids.add(rid)
            expected=chart_parts(spec,ident)
            for part,mime in [(main,'application/vnd.openxmlformats-officedocument.drawingml.chart+xml'),
                              (book,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                              (relation,'application/vnd.openxmlformats-package.relationships+xml')]:
                require(part in packaged and part not in checked_parts and
                        bypart.get(part,byext.get(part.rsplit('.',1)[1]))==mime,
                        '原生图表部件或内容类型错误 '+part)
                require(archive.read(part)==expected[part],'图表、关系或工作簿与源数据不符 '+part)
                checked_parts.add(part)
            require(inline.find(WP+'extent').attrib==dict(zip(('cx','cy'),(str(round(n*36000)) for n in expected_mm))),
                    '原生图表显示尺寸不符')
            with ZipFile(BytesIO(expected[book])) as embedded:
                sheet=ET.fromstring(embedded.read('xl/worksheets/sheet1.xml'))
            counts=chart_ranges(ET.fromstring(expected[main]),sheet,spec)
            return dict(native_chart=True,chart_part=main,workbook=book,**counts,
                        color_warnings=color_warnings(spec),
                        workbook_sha256=sha256(expected[book]).hexdigest())

        def read_part(rid,kind):
            name=targets[rid]
            expected='image/'+{'svg':'svg+xml','emf':'x-emf','jpg':'jpeg'}.get(kind,kind)
            require(rid in images and name not in expected_media and name in regular and name.endswith('.'+kind)
                and bypart.get(name,byext.get(kind))==expected,'图片部件、格式或关系异常')
            expected_media.add(name)
            return archive.read(name)
        for i,cap in enumerate(body):
            if field(cap,'pPr/pStyle')!='FigureCaption': continue
            key='?'
            try:
                key=re.match(r'图([0-9A-Z]+-\d+)',''.join(t.text or '' for t in cap.iter(W+'t')))[1]
                before=body[i-1];description=items[key]
                seen.append(key)
                if description['grid']:
                    require(field(before,'tblPr/tblCaption')=='Panels F'+key,'分图表与父题未相邻或编号不一致')
                    slots=check_grid(before,description['grid'],limit)
                else:
                    require(field(before,'pPr/pStyle')=='FigurePlaceholder','单图与题注未相邻')
                    slots=[(before,limit)]
                for j,((p,width),(subtitle,addr)) in enumerate(zip(slots,description['assets'],strict=True)):
                    label=key+(chr(97+j) if description['grid'] else '')
                    drawings=list(p.iter(W+'drawing'))
                    if not drawings:
                        require(not addr or not (regular or packaged),'缺少应嵌入的图片 '+label)
                        continue
                    require(len(drawings)==1 and addr,'未列入源稿的图片')
                    ext=Path(addr).suffix.lower()
                    local=image_path(source.parent,addr)
                    inline=drawings[0].find(WP+'inline')
                    require(inline is not None and inline.find(WP+'docPr').get('descr')==subtitle,'行内图描述不符')
                    detail={'item':label,'file':addr,'format':ext[1:]}
                    require(local is not None,'插图原件不存在')
                    data=local.read_bytes()
                    spec=specs.get(key)
                    require(ext not in CHART_FILES or spec is not None,'数据文件缺少原生图表标记')
                    size=inline.find(WP+'extent')
                    if spec is not None:
                        require(not description['grid'] and ext in ('.svg',*CHART_FILES),'原生图表须为单图')
                        expected_mm=measured(local,(limit,max_h))[1]
                        detail.update(check_chart(inline,spec,expected_mm))
                    else:
                        blip=inline.find('.//'+A+'blip')
                        require(blip is not None and inline.find('.//'+CHART_REF) is None,'图片对象缺失或类型异常')
                        base=blip.get(R+'embed')
                        svg=blip.find(A+'extLst/'+A+'ext/'+SVG+'svgBlip')
                        if ext=='.svg':
                            require(svg is not None and blip.find(A+'extLst/'+A+'ext').get('uri')==SVG_ID,'SVG扩展缺失或无效')
                            actual=read_part(svg.get(R+'embed'),'svg')
                            fallback=read_part(base,'emf')
                            detail['emf']=emf_records(fallback,actual)
                        else:
                            require(svg is None,'原图不应转成SVG')
                            actual=read_part(base,ext[1:])
                        require(data==actual,'插图与本地原件字节不同')
                        require(inline.find('.//'+A+'xfrm/'+A+'ext').attrib==size.attrib,'外框与内框尺寸不同')
                    cx,cy=[int(size.get(k)) for k in ('cx','cy')]
                    w,h=dimensions(data,ext)
                    mask=config.get('figure_crops',{}).get(addr)
                    rects=list(inline.iter(A+'srcRect'))
                    cropped=bool(mask and any(mask[k] for k in 'ltrb'))
                    require(len(rects)==int(cropped),'裁边标记缺失或多余')
                    if mask:
                        fill=inline.find('.//{http://schemas.openxmlformats.org/drawingml/2006/picture}blipFill')
                        require(ext=='.png' and sha256(data).hexdigest()==mask['sha256'],'裁边清单与原图不符')
                        if cropped:
                            require([el.tag for el in fill]==[A+'blip',A+'srcRect',A+'stretch'] and
                                    rects[0].attrib=={k:str(mask[k]) for k in 'ltrb'},'裁边清单与显示范围不一致')
                        width=min(width,mask.get('max_width_mm',width))
                        detail.update(crop=mask,original_pixels=[w,h],cropped=cropped)
                        w=w*(100000-mask['l']-mask['r'])/100000
                        h=h*(100000-mask['t']-mask['b'])/100000
                        detail['visible_pixels']=[round(w,5),round(h,5)]
                    require(min(cx,cy)>0 and cx<=width*36000+1 and cy<=max_h*36000+1 and
                            abs(cx*h-cy*w)<=max(w,h)+.01,'图幅超限或比例不符')
                    detail.update(sha256=sha256(data).hexdigest(),width_mm=round(cx/36000,4),height_mm=round(cy/36000,4))
                    rows.append(detail)
            except (ValueError,TypeError,IndexError,KeyError,AttributeError,struct.error,OSError) as err:
                errors.append(f'F{key} {err}')
        if checked_parts!=packaged or checked_rids!=chart_rels or len(list(body.iter(CHART_REF)))!=len(checked_rids):
            errors.append('图表、工作簿或关系未使用或重复')
        if expected_media!=regular: errors.append('额外或缺失图片部件 '+str(sorted(regular^expected_media)[:6]))
    if list(items)!=seen: errors.append('图题顺序或数量不符')
    if groups:
        with ZipFile(docx) as archive: styles=ET.fromstring(archive.read('word/styles.xml'))
        for sid in ('PanelCaption','FigurePanel','PanelPending'):
            style=styles.find(W+'style[@'+W+'styleId="'+sid+'"]')
            if (style is None or field(style,'pPr/jc')!='center' or style.find(W+'pPr/'+W+'keepNext') is None or
                    (sid=='PanelCaption' and field(style,'rPr/sz')!='21')):
                errors.append('分图样式无效 '+sid)
    return dict(figures=len(items),groups=len(groups),panels=sum(len(items[k]['assets']) for k in groups),
        embedded=len(rows),cropped=sum(r.get('cropped',False) for r in rows),
        limited=sum('max_width_mm' in r.get('crop',{}) for r in rows),
        by_format=Counter(r['format'] for r in rows),images=rows,errors=errors,
        **({'native_charts':len(checked_rids)} if checked_rids else {}))

