"""按DOCX节、段、行及表格的尺寸估算排版风险，无渲染、无Word调用。"""
import argparse
from hashlib import sha256
from pathlib import Path
import json
from math import ceil
from unicodedata import east_asian_width
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from audit_word import W, M, val, attr, text, split_sections, cli_inputs
from panel_schema import PANEL_TABLE


def em(s):
    """粗估字符所占字号倍数，不使用字体文件。"""
    return sum(1.0 if east_asian_width(c) in ('W','F') else
               .26 if c in " .:,'!ilIj|" else .79 if c in 'WMwm%' else
               .65 if c.isupper() else .50 for c in s)


def pt(x):
    return int(x or 0)/20


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    a,config=cli_inputs(cli)
    labels=config['sections']
    with ZipFile(a.docx) as z:
        body=ET.fromstring(z.read('word/document.xml')).find(W+'body')
        styles={attr(s,'styleId'):s for s in ET.fromstring(z.read('word/styles.xml')).findall(W+'style')}
    sections=list(split_sections(body))
    pg=sections[0][1]
    width=pt(val(pg,'pgSz','w'))-pt(val(pg,'pgMar','left'))-pt(val(pg,'pgMar','right'))
    height=pt(val(pg,'pgSz','h'))-pt(val(pg,'pgMar','top'))-pt(val(pg,'pgMar','bottom'))
    out={'docx_sha256':sha256(a.docx.read_bytes()).hexdigest(),'config_sha256':sha256(a.config.read_bytes()).hexdigest(),
         'effective_config_sha256':a.effective_config_sha256,'body_pt':[round(width,1),round(height,1)],
         'scope':'无渲染。字宽按字号、东西文字符类别和标点估算，仅作排版风险排序。'}
    def metrics(p,available=width,factor=1.0):
        sid=val(p,'pPr/pStyle') or 'Normal'
        st=styles[sid]
        def pick(k,f='val'):
            return val(p,k,f) or val(st,k,f)
        fs=int(val(p,'r/rPr/sz') or pick('rPr/sz') or pick('pPr/rPr/sz') or 24)/2
        pre,post=[pt(pick('pPr/spacing',k)) for k in ('before','after')]
        avail=max(1,available-pt(pick('pPr/ind','left'))-pt(pick('pPr/ind','right')))
        t=text(p)+''.join(x.text or '' for x in p.iter(M+'t'))
        if sid in ('KeyZH','KeyEN'):
            t=t.removeprefix(labels['keywords_'+sid[-2:].lower()])
        linear=(em(t)+len(list(p.iter(W+'endnoteReference'))))*fs*factor
        linear+=pt(pick('pPr/ind','firstLine'))
        n=max(1,ceil(linear/avail))
        exact=pick('pPr/spacing','lineRule')=='exact'
        line_height=pt(pick('pPr/spacing','line')) if exact else fs*1.25
        image=next((int(x.get('cy'))/12700 for x in p.iter() if x.tag.endswith('}extent') and x.get('cy')),0)
        h=max(n*line_height,image)+pre+post
        return dict(style=sid,size=fs,ratio=round(linear/avail,2),lines=n,pt=round(h,1),
                    exact=exact,spacing=round(line_height,1))
    def table_est(t,cover=False):
        widths=[pt(attr(x,'w')) for x in t.find(W+'tblGrid')]
        row_heights=[]
        problems=[]
        for r,row in enumerate(t.findall(W+'tr'),1):
            minimum=pt(val(row,'trPr/trHeight'))
            row_ht=minimum
            col=0
            for j,c in enumerate(row.findall(W+'tc'),1):
                span=int(val(c,'tcPr/gridSpan') or 1)
                usable=sum(widths[col:col+span])-(0 if cover else 4.8)
                col+=span
                size=0
                for p in c.findall(W+'p'):
                    if cover and not text(p).strip():
                        continue
                    m=metrics(p,usable,1.03)
                    size+=m['pt']
                    if cover and m['ratio']>.95:
                        problems.append(dict(row=r,column=j,relative_width=m['ratio'],lines=m['lines']))
                row_ht=max(row_ht,size+(0 if cover else 1.2))
            row_heights.append(round(row_ht,1))
        return dict(heights=row_heights,pt=round(sum(row_heights),1),near_limit=problems)
    covers=[(f'模板第{i}页',table_est(tbl,True)) for i,tbl in
            enumerate([x for x in sections[0][0] if x.tag==W+'tbl'],1)]
    out['cover_estimates']=dict(covers)
    out['abstract']={}
    for blocks,sec in sections[1:]:
        k=text(blocks[0])
        if k not in {labels['abstract_zh'],labels['abstract_en']}:
            continue
        paras=[p for p in blocks if text(p)]
        values=[]
        for scale in (1.0,1.08):
            values.append(round(sum(metrics(p,factor=scale)['pt'] for p in paras),1))
        out['abstract'][k]=dict(height=values,ratio=[round(h/height,2) for h in values])
    if len(out['abstract'])!=len({labels['abstract_zh'],labels['abstract_en']}):
        raise ValueError('摘要标题或配置不匹配')
    titles=[]; longtitles=[]; large=[]; fixed=[]; tables=[]; figs=[]; unnumbered=[]
    index_rows=[]; spans=[]
    for blocks,sec in sections[1:]:
        name=text(blocks[0])
        last=None
        for j,x in enumerate(blocks):
            if x.tag==W+'tbl':
                tab=table_est(x)
                if val(x,'tblPr/tblCaption').startswith(PANEL_TABLE):
                    last=x
                    continue
                cap=last if last is not None and val(last,'pPr/pStyle')=='TableCaption' else None
                label=text(cap).partition(config['layout']['caption_space'])[0] if cap is not None else name
                if cap is None:
                    unnumbered.append(name)
                hs=tab['heights']
                rows=x.findall(W+'tr')
                # 一旦某行不再与下段同页，后面的行可独立换页。
                count=1
                for row in rows[:-1]:
                    keep=all(val(p,'pPr/pStyle')=='TableHeader' or p.find(W+'pPr/'+W+'keepNext') is not None for p in row.iter(W+'p'))
                    if not keep:
                        break
                    count+=1
                h=metrics(cap)['pt'] if cap is not None else 0
                piece=sum(hs[:count])+h
                tables.append(dict(name=label,estimated_pt=round(tab['pt']+h,1),max_row_pt=max(hs),
                                   joined_rows=count,joined_pt=round(piece,1),rows=len(hs)))
                if piece>.25*height or max(hs)>.25*height:
                    large.append([label,round(max(piece,max(hs)),1)])
            elif x.tag==W+'p':
                m=metrics(x)
                sid=m['style']
                label=text(x)
                if sid.startswith(('TOC','TableofFigures')) and label:
                    # Reserve a page number and a short leader when cached page results are absent.
                    style=styles[sid]
                    tab=pt(val(style,'pPr/tabs/tab','pos')) or width
                    offset=pt(val(style,'pPr/ind','left'))-pt(val(style,'pPr/ind','hanging'))
                    reserve=m['size']*(2 if list(x.iter(W+'tab')) else 4)
                    ratio=em(label)*m['size']/max(1,tab-offset-reserve)
                    index_rows.append(dict(title=label,ratio=round(ratio,2)))
                if sid.startswith('Heading') and j+1<len(blocks):
                    end=j+1
                    while end<len(blocks) and val(blocks[end],'pPr/pStyle').startswith('Heading'):
                        end+=1
                    if end>j+1:
                        spans.append([label,end-j])
                if sid.startswith('Heading') or sid in ('FrontTitle','FigureCaption','TableCaption'):
                    titles.append(label)
                    if m['ratio']>=.94:
                        longtitles.append(dict(title=label,ratio=m['ratio']))
                if sid=='FigureCaption' and last is not None:
                    combined=m['pt']+(table_est(last)['pt'] if last.tag==W+'tbl' else metrics(last)['pt'])
                    short=label.partition(config['layout']['caption_space'])[0]
                    figs.append([short,round(combined,1)])
                    if combined>.25*height:
                        large.append([short,round(combined,1)])
                if m['exact'] and (m['size']*1.25>m['spacing'] or
                        any(e.tag in (M+'f',M+'m',M+'sSubSup') for f in x.iter(M+'oMath') for e in f.iter())) and label:
                    fixed.append(dict(section=name,lead=label[:25],size=m['size'],spacing=m['spacing']))
                if sid=='Equation' and m['ratio']>.83:
                    longtitles.append(dict(title='公式'+label,ratio=m['ratio']))
            last=x
    out.update(title_count=len(titles),width_flags=longtitles,joined_flags=large,fixed_line_flags=fixed,tables=tables,figures=figs,unnumbered=unnumbered)
    out.update(index_rows=len(index_rows),index_width_flags=[item for item in index_rows if item['ratio']>=.94],
               adjacent_titles=spans)
    longtables=[t['name'] for t in tables if t['estimated_pt']>height]
    highrows=[t['name'] for t in tables if t['max_row_pt']>height]
    def join(seq):
        return '、'.join(seq) or '无'
    lines=['# Word版面风险预估','',
        '本报告没有打开Word或渲染页面。估算量用于筛选复核点，不表示实际页数、分页位置或空白大小。','',
        '文档SHA-256为'+out['docx_sha256']+'。','',
        '按文件纸张和边距，正文版心约'+str(round(width,1))+'×'+str(round(height,1))+'磅。固定20磅时，纯正文每页至多约'+str(int(height/20))+'行。'
        '全角字符按1倍字号估宽，西文和标点按0.26至0.79倍。单倍行距按1.25倍字号估高，表格考虑网格列宽、左右内边距和行高下限。','',
        '## 封面、扉页与摘要','',
        '表内文字按约3%的宽度余量估算，行高取模板声明值与内容估计值中较大者。此处忽略校徽、签名线、分页段、纵向合并、字体回退和段距折叠。仅按行列定位，避免报告带出人员信息。','',
        '|部位|表格预计高度（磅）|宽度接近或超过可用空间的单元格|','|---|---:|---|']
    for name,t in covers:
        locations=join(f'第{p["row"]}行第{p["column"]}列（{p["relative_width"]:.0%}）' for p in t['near_limit'])
        lines.append(f'|{name}|{t["pt"]}|{locations}|')
    lines+=['','摘要估高计入标题、关键词、段前段后和首行缩进。第二列情形按当前估宽，第三列另增加8%，用于观察断行变化的影响。','',
            '|摘要|估计高度（磅）|增加8%字宽后（磅）|单页风险|','|---|---:|---:|---|']
    for k,v in out['abstract'].items():
        h1,h2=v['height']
        risk='可能超出' if h2>height else ('接近上限' if h2>.9*height else '未达预警值')
        lines.append(f'|{k}|{h1}|{h2}|{risk}|')
    lines+=['','## 标题、图表及行距','',
            '学校对硕士中文摘要明确提出一般不超过800字且最多1页。英文摘要按内容对应和另起一页核实，超出单页仅提示复查。','',
            f'- 各目录共{len(index_rows)}项，按首行缩进和页码制表位估算，接近满行的有{len(out["index_width_flags"])}项。缺页码时按4个字号宽度预留点线与页码。编号按域内当前显示值计算，章序重排后须重新核对。',
            f'- 连续两级或多级标题的起点共{len(spans)}处，检查标题组与后续首段能否同页。详情见JSON中的adjacent_titles。',
            f'- 封面和扉页之外共{len(tables)}张表，含{len(unnumbered)}张无编号表（{join(unnumbered)}）。图件及占位共{len(figs)}处。',
            f'- 检查{len(titles)}处标题和题注。达到行宽94%的标题或题注，以及超过行宽83%的公式共{len(longtitles)}项。'+(join(t['title'] for t in longtitles)+'。' if longtitles else '')+'图表题名若在Word中跨行，按学校要求改成两端对齐、左右各缩进4字符。',
            f'- 预计连题注超过整页的表共{len(longtables)}张。'+(join(longtables)+'。' if longtables else '')+'核对续表题注、表头重复及表下注释位置。',
            f'- 估计单行高于整页的表共{len(highrows)}张。'+(join(highrows)+'。' if highrows else '')+'此类行宜拆成多个逻辑行，再保留行内不分页。',
            '- 当首组需同页的表行、最大表行或图和图题合计超过版心高度的25%时，若恰逢页尾可能产生较大留白。'+('建议复核'+join(f'{k}（{h}磅）' for k,h in large)+'。' if large else '本次未发现超过该阈值的组合。'),
            '- 估计字号所需行高超过固定行距，或行内含分式、矩阵、上下标并列的段落共'+str(len(fixed))+'处。若公式上下被截，优先改为独立公式或局部单倍行距。',
            '- 启用实际图片后须重新检查。表格线宽、字号、对齐、题注位置的结构检查另见独立核验报告。',
            '', '所有表格、图片组合和风险点记录见[详细预估](page_risk.json)。']
    a.out.mkdir(exist_ok=True,parents=True)
    (a.out/'PAGE_RISK.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    (a.out/'page_risk.json').write_text(json.dumps(out,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print('Estimated only:',len(figs),'figures,',len(tables),'tables,',len(large),'possible gaps')


if __name__=='__main__':
    main()

