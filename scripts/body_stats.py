"""Count prose in numbered chapters. Read Word pagination only when expressly requested."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import argparse
import json
import word_config as wc
import os
import re
import xml.etree.ElementTree as ET

from audit_word import W, M, attr, val, split_sections, text, plain

HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002fa1f]')
LATIN = re.compile(r'[a-zA-Z0-9]+(?:[.\-][a-zA-Z0-9]+)*')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def prose(p):
    # Ignore the superscript citation group and inline formula objects.
    return ''.join(text(r) for r in p.iter(W+'r') if val(r,'rPr/rStyle')!='EndnoteReference')


def toc_page(p):
    """Require a PAGEREF result inside the TOC hyperlink, not a numeric title suffix."""
    for h in p.iter(W+'hyperlink'):
        anchor=attr(h,'anchor')
        head=[]; code=[]; result=[]; phase='head'
        for n in h.iter():
            if n.tag==W+'fldChar':
                phase={'begin':'code','separate':'result','end':'end'}.get(attr(n,'fldCharType'),'invalid')
            elif phase=='head' and n.tag==W+'t':
                head.append(n.text or '')
            elif phase=='code' and n.tag==W+'instrText':
                code.append(n.text or '')
            elif phase=='result' and n.tag==W+'t':
                result.append(n.text or '')
        num=''.join(result).strip()
        if phase=='end' and ''.join(code).split()[:2]==['PAGEREF',anchor] and num.isdecimal():
            return ''.join(head).strip(),int(num),anchor
    return None


def inspect(path,labels,with_pages=False):
    with ZipFile(path) as z:
        doc=ET.fromstring(z.read('word/document.xml'))
        props=ET.fromstring(z.read('docProps/app.xml')) if with_pages and 'docProps/app.xml' in z.namelist() else []
        app=next((e.text for e in props if e.tag.endswith('}Application')),None)
    sections=list(split_sections(doc.find(W+'body')))
    names=[text(blocks[0]).strip() for blocks,_ in sections]
    from word_numbering import chinese_number
    chapter=0
    for i,(blocks,_) in enumerate(sections):
        if val(blocks[0],'pPr/pStyle')=='Heading1' and val(blocks[0],'pPr/numPr/numId')=='1':
            chapter+=1
            names[i]=f'第{chinese_number(chapter)}章 '+names[i]
    idx=[i for i,title in enumerate(names) if i and re.match(labels['chapter_pattern'],title)]
    if not idx:
        raise ValueError('没有与配置匹配的正文章标题')
    end=names.index(labels['acknowledgements'])
    if idx!=list(range(idx[0],end)):
        raise ValueError('正文章节与致谢之间存在其他节，不能安全推算正文页数')
    first=idx[0]
    if with_pages and val(sections[first][1],'pgNumType','start')!='1':
        raise ValueError('第一章未显式从第1页开始编号')
    rows=[]
    for i in idx:
        blocks,sec=sections[i]
        paras=[p for b in blocks for p in b.iter(W+'p')]
        normals=[p for p in blocks if p.tag==W+'p' and val(p,'pPr/pStyle') in ('','Normal')]
        strings=[prose(p) for p in normals]
        prose_count=sum(len(HAN.findall(t)) for t in strings)
        full=[''.join((n.text or '').replace('−','-').replace('ℓ','l') if n.tag==M+'t' else n.text or ''
                      for n in p.iter() if n.tag in (W+'t',M+'t')) for p in paras]
        rows.append(dict(title=names[i],prose_han=prose_count,
            mixed_units=prose_count+sum(len(LATIN.findall(t)) for t in strings),
            chapter_han=sum(len(HAN.findall(text(p))) for p in paras),
            content_sha256=sha256('\n'.join(full).encode()).hexdigest()))
        if with_pages:
            rows[-1]['breaks']=sum(len(list(b.iter(W+'lastRenderedPageBreak'))) for b in blocks)
    if not with_pages:
        return dict(file=path.name,sha256=digest(path),chapters=rows,
            **{k:sum(r[k] for r in rows) for k in ('prose_han','mixed_units','chapter_han')})
    index=names.index(labels['toc'])
    entries=[t for p in sections[index][0] if val(p,'pPr/pStyle')=='TOC1' and (t:=toc_page(p))]
    lookup={plain(t):(page,key) for t,page,key in entries}
    targets=idx+[end]
    starts=[lookup.get(plain(names[i]),(None,None))[0] for i in targets]
    anchors=[lookup.get(plain(names[i]),(None,None))[1] in {attr(b,'name') for b in sections[i][0][0].iter(W+'bookmarkStart')} for i in targets]
    pnums=[sections[i][1] for i in targets]
    check=dict(first_chapter_starts_at_one=starts[0]==1,acknowledgements_page_present=bool(starts[-1]),
          unique_anchors=all(anchors) and len(lookup)==len(entries),
          increasing_pages=all(starts) and all(b>a for a,b in zip(starts,starts[1:])),
          numbered_continuously=all(val(sec,'pgNumType','fmt') in ('','decimal') and
             val(sec,'type') in ('','nextPage') and (k==0 or not val(sec,'pgNumType','start')) for k,sec in enumerate(pnums)),
          saved_breaks_match=all(starts) and all(row['breaks']==b-a for row,a,b in zip(rows,starts,starts[1:])),
          word_provenance=bool(app and 'Word' in app))
    valid=all(check.values())
    if valid:
        for row,a,b in zip(rows,starts,starts[1:]):
            row.update(first_page=a,last_page=b-1,pages=b-a)
    # Independently restart at every section, as the endnotes story has no body page breaks.
    table_pages={}; gaps={}; index_pages={}
    for blocks,_ in sections[1:first]:
        for p in blocks:
            if (t:=toc_page(p)):
                index_pages[t[2]]=t[1]
    if valid:
        for i in range(first,len(names)):
            start=lookup.get(plain(names[i]),(None,None))[0]
            if not start:
                continue
            page=start-1
            for block in sections[i][0]:
                caption=re.match(r'^表([A-Z0-9]+)-([0-9]+)\s',text(block)) if block.tag==W+'p' else None
                for node in block.iter():
                    if node.tag==W+'lastRenderedPageBreak':
                        page+=1
                    elif caption and node.tag==W+'t' and (node.text or '').strip():
                        table_pages['_TocTab_'+'_'.join(caption.groups())]=page
                        caption=None
            nxt=lookup.get(plain(names[i+1]),(None,None))[0] if i+1<len(names) else None
            if nxt and nxt!=page+1:
                gaps[names[i]]=nxt-page-1
    return dict(file=path.name,sha256=digest(path),chapters=rows,application=app,
                table_pages=table_pages,section_gaps=gaps,index_pages=index_pages,
                checks=check,start_pages=starts,cache_valid=valid,pages=starts[-1]-starts[0] if valid else None,
                **{k:sum(r[k] for r in rows) for k in ('prose_han','mixed_units','chapter_han')})


def counts_report(d):
    cur=d['current']
    rows=cur['chapters']
    lines=['# 正文字数','',
        f'{rows[0]["title"]}至{rows[-1]["title"]}共{cur["prose_han"]:,}个正文汉字。仅统计各章普通段落，排除标题、题注、图表、独立公式、独立待补块和引文标号。正文中说明试验限制的句子保留。封面、前置部分、致谢、参考文献、附录及成果均不计入。','']
    previous=d.get('previous')
    if previous:
        lines+=[f'与{previous["file"]}相比，正文汉字变化{cur["prose_han"]-previous["prose_han"]:+,}。','']
    lines+=['|章节|正文汉字|','|---|---:|']
    lines.extend(f'|{row["title"]}|{row["prose_han"]:,}|' for row in rows)
    lines+=['',f'统计文件为{cur["file"]}。详细指纹与辅助口径见[统计数据](body_stats.json)。混合计数另计拉丁字母与数字串，章内总计另含标题、图表及占位文字。以上均与Word内置字数的计算方法不同。','']
    return '\n'.join(lines)


def report(d):
    cur=d['current']
    prior=d.get('saved')
    cached=d.get('reference')
    ok=cur['cache_valid']
    lines=['# 论文正文字数与页码','',
           f'仅统计{cur["chapters"][0]["title"]}至{cur["chapters"][-1]["title"]}，不含封面、前置页、致谢、参考文献、附录和在读成果。','',
           f'正文段落{cur["prose_han"]:,}个汉字，汉字加英文、数字组合约{cur["mixed_units"]:,}个计数单位。章内含标题、表文、图表题注、独立待补块及图片占位共{cur["chapter_han"]:,}个汉字。','',
           '**当前稿页数** '+(f'{cur["pages"]}页，来自本文件已保存的Word缓存。' if ok else '未核验。当前文件没有通过交叉核对的Word分页记录，不能用其他版本或估算值填报。'),'',
           '统计文件为'+cur['file']+'。已读到'+str(len(cur['index_pages']))+'个带页码的目录链接，正文共'+str(sum(r['breaks'] for r in cur['chapters']))+'个已保存分页标记。','']
    if cached:
        lines+=['**页码依据** '+cached['file']+'，首章第'+str(cached['start_pages'][0])+'页，致谢第'+str(cached['start_pages'][-1])+'页。正文共'+str(cached['pages'])+'页，已与逐章分页标记核对。'+
                ('' if ok else '该页数只代表先前保存的版本。'),'']
    if prior:
        lines+=['与用户保存稿的章节文字及公式符号对照'+('一致。' if d['saved_text_matches'] else '有差异，历史页数不可沿用。')+'仅在比对时将公式中的−与-、ℓ与l视为对应字形。文字相符也不保证版式相同。','']
        if prior.get('table_pages'):
            lines+=[f'从已保存稿每一节的目录起始页分别复算表题所在页，{len(prior["table_pages"])}张表与当前表目录'+('逐项相符。' if d['table_pages_match'] else '未能完全对上，需核查。')+
                    ''.join(f'{k}节后相邻目录页码与正文分页标记相差{v}页。' for k,v in prior['section_gaps'].items())+'尾注另行排版，跨节重新定位。','']
    if d.get('snapshot_warning'):
        lines+=['**页码提醒** '+d['snapshot_warning'],'']
    if 'previous' in d:
        prev=d['previous']
        same=[r['content_sha256'] for r in cur['chapters']]==[r['content_sha256'] for r in prev['chapters']]
        lines+=[f'与前一份导出稿（{prev["file"]}）相比，正文段落汉字数变化{cur["prose_han"]-prev["prose_han"]:+,}。'+
                ('章节可见文字与公式一致。' if same else '正文内容已变更，旧稿页码失效。'),'']
    lines+=['|章节|正文汉字|混合计数|章内全部汉字|'+('当前稿' if ok else '已保存稿参考')+'页段|页数|','|---|---:|---:|---:|---:|---:|']
    savedrows={r['title']:r for r in cached['chapters']} if cached else {}
    for r in cur['chapters']:
        p=savedrows.get(r['title'])
        span=f'{p["first_page"]}–{p["last_page"]}' if p else '待核验'
        lines.append(f'|{r["title"]}|{r["prose_han"]:,}|{r["mixed_units"]:,}|{r["chapter_han"]:,}|{span}|{p["pages"] if p else "—"}|')
    lines+=['','## 口径与限制','',
        '- 正文汉字只统计各章直接排入正文的普通段落，不包含标题、表格和题注、独立待补段、图片占位、公式对象或引用标号。正文中自然说明局限的句子保留。',
        '- 混合计数在正文汉字数上再加连续拉丁字母和数字串，串内的小数点、连字符不分词。该口径与Word字数统计不同。',
        '- 逐章页数取相邻章起始页之差，末章取致谢起始页与末章起始页之差。核对目录超链接内的PAGEREF结果、章书签、从1连续编号和逐章分页标记。未采用整份文档的总页数。只读取已保存的文件，不调用排版程序。',
        '- 当前文件修改后必须重新核对页码来源。没有新保存的Word分页证据时，仅可报告历史页数并注明版本。详细断言和文件指纹见[统计数据](body_stats.json)。']
    return '\n'.join(lines)+'\n'


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for arg,key in [('config','THESIS_CONFIG'),('docx','THESIS_DOCX'),('previous-docx','THESIS_PREVIOUS_DOCX')]:
        ap.add_argument('--'+arg,type=Path,default=os.environ.get(key))
    ap.add_argument('--saved-docx',type=Path,help='显式启用保存稿的页码对照')
    ap.add_argument('--with-pages',action='store_true',help='另行读取已保存分页证据')
    ap.add_argument('--out',type=Path)
    a=ap.parse_args()
    if not a.config:
        ap.error('需要--config或THESIS_CONFIG')
    cfg=wc.load(a.config)
    base=a.config.resolve().parent
    from docx_name import from_draft
    try:
        draft=Path(os.environ["THESIS_DRAFT"]) if os.environ.get("THESIS_DRAFT") else None
        current=a.docx or from_draft(base,cfg["paths"],draft)
    except ValueError as exc:
        ap.error(str(exc))
    out=a.out or base/cfg['paths']['audit_dir']
    if a.with_pages and not a.saved_docx and os.environ.get('THESIS_SAVED_DOCX'):
        a.saved_docx=Path(os.environ['THESIS_SAVED_DOCX'])
    with_pages=bool(a.with_pages or a.saved_docx)
    d={'current':inspect(current,cfg['sections'],with_pages)}
    cur=d['current']
    if a.previous_docx:
        d['previous']=inspect(a.previous_docx,cfg['sections'])
    snapshot=out/'body_snapshot.json'
    targets={p.resolve() for p in (snapshot,out/'body_stats.json',out/'BODY_STATS.md')}
    if any(p and p.resolve() in targets for p in (*wc.input_paths(a.config),current,a.previous_docx,a.saved_docx)):
        ap.error('统计输出不能覆盖输入')
    out.mkdir(exist_ok=True,parents=True)
    if not with_pages:
        (out/'body_stats.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        (out/'BODY_STATS.md').write_text(counts_report(d),encoding='utf8')
        print(cur['prose_han'],'Han')
        return
    cache=base/cfg['paths']['page_cache']
    def bind():
        return dict(export_sha256=cur['sha256'],page_cache_sha256=digest(cache) if cache.is_file() else None)
    if a.saved_docx:
        d['saved']=inspect(a.saved_docx,cfg['sections'],True)
    elif snapshot.is_file() and not cur['cache_valid']:
        try:
            data=json.loads(snapshot.read_text('utf8'))
            evidence=data['evidence']
            if data['digest']!=sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest() or evidence['binding']!=bind():
                raise ValueError('正文导出文件、缓存或快照发生变化')
            d['saved']=evidence['saved']
            d['snapshot_reused']=True
        except (OSError,ValueError,KeyError,TypeError) as exc:
            d['snapshot_warning']=str(exc)+'，未沿用历史页数。'
    if 'saved' in d:
        prev=d['saved']
        d['saved_text_matches']=[r['content_sha256'] for r in cur['chapters']]==[r['content_sha256'] for r in prev['chapters']]
        d['table_pages_match']=prev['table_pages']=={k:v for k,v in cur['index_pages'].items() if k.startswith('_TocTab_')}
        if a.saved_docx and prev['cache_valid'] and d['saved_text_matches'] and cur['start_pages']==prev['start_pages']:
            evidence=dict(binding=bind(),saved={k:v for k,v in prev.items() if k!='index_pages'})
            snap=dict(evidence=evidence,digest=sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest())
            snapshot.write_text(json.dumps(snap,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    for k in ['current','saved']:
        if d.get(k,{}).get('cache_valid'):
            d['reference']={t:d[k][t] for t in ['file','sha256','pages','start_pages','chapters']}
            break
    (out/'body_stats.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    (out/'BODY_STATS.md').write_text(report(d),encoding='utf8')
    print(cur['prose_han'],'Han;',cur['mixed_units'],'mixed units; verified pages:',cur['pages'],
          'available cache:',d.get('reference',{}).get('pages'))


if __name__=='__main__':
    main()

