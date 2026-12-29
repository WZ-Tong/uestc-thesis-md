"""Borderless fixed-width native Word grids. One independent inline picture per panel."""
from math import ceil
from unicodedata import east_asian_width
from word_parts import child,paragraph,text
from word_media import image_path,measured,insert_image
from panel_schema import PANEL_TABLE

def grid_plan(group,limit):
    total=round(limit*1440/25.4)
    half=round(2*1440/25.4)
    rows=[]
    stops={0,total}
    for row in group.rows:
        units=sum(w for w,_ in row)
        free=total-2*half*(len(row)-1)
        if free<=0: raise ValueError('图组宽度不足')
        done=start=0
        cells=[]
        for i,(w,indices) in enumerate(row):
            done+=w
            left=half if i else 0
            right=half if i<len(row)-1 else 0
            end=round(free*done/units)+2*half*i+right
            # The nearest twip can exceed the nominal width by a fraction of a millimetre.
            available=min((end-start-left-right)*25.4/1440,(limit-4*(len(row)-1))*w/units)
            if available<20: raise ValueError('分图栏宽小于20毫米 F'+group.number)
            cells.append((start,end,left,right,indices,available))
            stops.add(end)
            start=end
        rows.append(cells)
    return total,sorted(stops),rows

def prepare_group(g,image_dir,max_mm,crops=None):
    """Shared by a chapter-only dimensions check and the writer. No document I/O."""
    maxw,maxh=max_mm
    crops=crops or {}
    total,stops,rows=grid_plan(g,maxw)
    sources={}
    fixed={}
    panel_widths={}
    for row in rows:
        for *_,indices,width in row:
            for ix in indices:
                subtitle,addr=g.panels[ix]
                path=image_path(image_dir,addr) if addr else None
                if image_dir is not None and addr and path is None:
                    raise ValueError('分图文件未找到 F'+g.number+' '+addr)
                sources[ix]=(path,measured(path,[width,100000],crops.get(addr)) if path else None)
                panel_widths[ix]=width
                # Include in-cell title lines, spacing, picture baseline and planned empty slots.
                em=sum(1.0 if east_asian_width(c) in ('F','W') else .62 for c in subtitle)
                lines=max(1,ceil(em*10.5*25.4/72*1.08/width))
                fixed[ix]=3.6+5.2*lines+(0 if path else 6)
    def height(k):
        return sum(max(sum(fixed[ix]+(sources[ix][1][1][1]*k if sources[ix][0] else 0)
            for ix in col[4]) for col in row) for row in rows)
    if height(0)>=maxh: raise ValueError('分题过多无法容纳图幅 F'+g.number)
    scale=1.
    if height(1)>maxh:
        lo,hi=0.,1.
        for _ in range(40):
            mid=(lo+hi)/2
            if height(mid)>maxh: hi=mid
            else: lo=mid
        scale=lo
    if scale<.25: raise ValueError('图组需缩小到四分之一以下，请拆分 F'+g.number)
    panels=[]
    for i,(title,addr) in enumerate(g.panels):
        path,item=sources[i]
        entry={'title':title,'source':addr,'cell_mm':round(panel_widths[i],4)}
        if path:
            x,y=item[1]
            if addr in crops: entry['crop']=crops[addr]
            entry.update(status='embedded',kind=path.suffix.lower()[1:],
                         width_mm=round(round(x*scale*36000)/36000,4),
                         height_mm=round(round(y*scale*36000)/36000,4))
        else:
            entry['status']='missing' if image_dir else 'placeholder'
        panels.append(entry)
    report={'layout':g.layout,'height_budget_mm':round(height(scale),3),
            'scale_for_height':round(scale,5),'panels':panels}
    return total,stops,rows,sources,scale,report

def emit_group(doc,g):
    total,stops,rows,sources,scale,report=prepare_group(g,doc.image_dir,doc.width_height,doc.crops)
    table=child(doc.body,'tbl')
    pr=child(table,'tblPr')
    child(pr,'tblW',w=total,type='dxa')
    child(pr,'jc',val='center')
    border=child(pr,'tblBorders')
    for k in ('top','left','bottom','right','insideH','insideV'): child(border,k,val='nil')
    child(pr,'tblLayout',type='fixed')
    outer=child(pr,'tblCellMar')
    for k in ('top','left','bottom','right'): child(outer,k,w=0,type='dxa')
    child(pr,'tblCaption',val=PANEL_TABLE+g.number)
    grid=child(table,'tblGrid')
    for a,b in zip(stops,stops[1:]): child(grid,'gridCol',w=b-a)
    for row in rows:
        tr=child(table,'tr')
        child(child(tr,'trPr'),'cantSplit')
        for start,end,left,right,indices,width in row:
            cell=child(tr,'tc')
            spec=child(cell,'tcPr')
            child(spec,'tcW',w=end-start,type='dxa')
            span=stops.index(end)-stops.index(start)
            if span>1: child(spec,'gridSpan',val=span)
            margin=child(spec,'tcMar')
            for k,v in [('top',0),('left',left),('bottom',0),('right',right)]: child(margin,k,w=v,type='dxa')
            child(spec,'vAlign',val='center')
            for ix in indices:
                title,addr=g.panels[ix]
                path,item=sources[ix]
                if path:
                    data,(x,y)=item
                    doc.last_id+=1
                    p=paragraph(cell,'FigurePanel')
                    from section_refs import visible
                    actual=insert_image(p,doc.pkg,path,doc.last_id,visible(title),(width,doc.width_height[1]),
                        prepared=(data,(x*scale,y*scale)),crop=doc.crops.get(addr))
                    if any(report['panels'][ix][k]!=v for k,v in actual.items()):
                        raise ValueError('分图预检与导出尺寸不同 F'+g.number)
                else:
                    text(paragraph(cell,'PanelPending'),'【待补】')
                doc.inline(paragraph(cell,'PanelCaption'),title)
    n=sum(item['status']=='embedded' for item in report['panels'])
    doc.image_status[g.number]=('embedded' if n==len(report['panels']) else 'partial' if n else
                                'missing' if doc.image_dir else 'placeholder')
    doc.panel_layout[g.number]=report
    doc.caption('图',g.number,g.title)

