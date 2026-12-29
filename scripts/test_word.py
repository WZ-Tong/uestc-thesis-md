"""No-render tests on a temporary copy. Test data and report paths come from the selected profile."""
import argparse
from hashlib import sha256
from collections import Counter
import json
import word_config as wc
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
import zipfile
import build_word
from figure_notes import comment, without_notes
from word_numbering import chinese_number
from build_word import w, digest, read, xmltext, configured_paths, load_config
from word_media import image_path, dimensions
from media_audit import sources


def copy_referenced_images(md,folder,destination,*,chart_style='auto'):
    """Copy only explicitly referenced local images. Count actual uses, including repeated paths."""
    from word_chart import chart_parts,chart_specs
    specs=chart_specs(md,base=folder,chart_style=chart_style)
    originals=Counter()
    charts=Counter()
    unique={}
    for number,figure in sources(without_notes(md)[0]).items():
        for _,addr in figure['assets']:
            if not addr: continue
            path=image_path(folder,addr)
            if path is None: continue
            target=destination/addr
            if target not in unique:
                target.parent.mkdir(parents=True,exist_ok=True)
                data=path.read_bytes()
                with target.open('xb') as stream: stream.write(data)
                unique[target]=sha256(data).hexdigest()
            if number in specs:
                main=chart_parts(specs[number],1)['word/charts/chart1.xml']
                charts[sha256(main).hexdigest()]+=1
            else:
                originals[unique[target]]+=1
    return originals,charts


def style_of(p):
    label=p.find(w+"pPr/"+w+"pStyle")
    return label.get(w+"val") if label is not None else ""


def cover_cell(doc,page,row,cell):
    table=doc.find(w+'body').findall(w+'tbl')[page-1]
    tc=table.findall(w+'tr')[row-1].findall(w+'tc')[cell-1]
    return xmltext(tc.find(w+'p'))


def check_sequences(doc,cfg,check):
    """Evaluate only the emitted SEQ subset, ignoring the cached results while calculating."""
    from collections import defaultdict
    from copy import deepcopy
    def seq_codes(p):
        return [i.text.strip() for i in p.iter(w+"instrText") if i.text.strip().startswith("SEQ ")]
    def simulate(paras,match_cache):
        counts=defaultdict(int)
        generation=defaultdict(int)
        resets={}
        answers=[]
        for p in paras:
            st=style_of(p)
            if st.startswith("Heading"):
                for level in range(int(st[7:]),5):
                    generation[level]+=1
            out=[]
            for instruction in seq_codes(p):
                opts=instruction.split()
                assert opts[-2]=="\\*"
                ident=opts[1]
                advance=opts[2:-2]
                if advance==["\\c"]:
                    if not counts[ident]: raise ValueError("SEQ重复取值前无主序列 "+ident)
                elif not advance:
                    counts[ident]+=1
                elif len(advance)==2 and advance[0]=="\\s":
                    level=int(advance[1])
                    if resets.get(ident)!=generation[level]:
                        counts[ident]=0
                        resets[ident]=generation[level]
                    counts[ident]+=1
                else: raise ValueError("非预期的域开关 "+instruction)
                n=counts[ident]
                out.append({"ALPHABETIC":lambda:chr(64+n),"ARABIC":lambda:str(n),
                            "CHINESENUM3":lambda:chinese_number(n)}[opts[-1]]())
            if not out: continue
            answers.append(out)
            if match_cache:
                cached=[]
                active=False
                for r in p.iter(w+"r"):
                    instr=r.find(w+"instrText")
                    if instr is not None:
                        active=instr.text.strip().startswith("SEQ ")
                    if active and r.find(w+"t") is not None:
                        cached.append(xmltext(r))
                        active=False
                if cached!=out: raise ValueError(f"SEQ缓存不一致 {out} {cached} {xmltext(p)}")
        return answers
    body=list(doc.find(w+"body"))
    seq=cfg["numbering"]
    checks=simulate(body,True)
    check("seq_cache_recomputed",bool(checks))
    starts=[p for p in body if any(i.startswith("SEQ "+seq["chapter"]+" ") and "\\c" not in i
                                   for i in seq_codes(p))]
    check("chapter_fields",bool(starts))
    caps=[p for p in body if style_of(p) in ("FigureCaption","TableCaption","Equation")
          and any(i.startswith("SEQ "+seq["chapter"]+" ") for i in seq_codes(p))]
    # Simulate a move and insertion in Word XML, without rewriting caches or invoking Word.
    if len(starts)>1:
        a,b=starts[-2:]
        for st in {style_of(p) for p in caps}:
            cap=next(p for p in caps if style_of(p)==st)
            values=simulate([b,deepcopy(cap),cap,a,deepcopy(cap)],False)
            check("moved_chapter_new_first_"+st,values==[["一"],["1","1"],["1","2"],["二"],["2","1"]])
    app=[p for p in body if any(i.startswith("SEQ "+seq["appendix"]+" ") and "\\c" not in i
                                for i in seq_codes(p))]
    appcaps=[p for p in body if style_of(p) in ("FigureCaption","TableCaption","Equation")
             and any(i.startswith("SEQ "+seq["appendix"]+" ") for i in seq_codes(p))]
    if len(app)>1 and appcaps and starts:
        vals=simulate([starts[-1],app[-1],appcaps[0],appcaps[0],app[0],appcaps[0]],False)
        check("separate_appendix_reset",vals==[["一"],["A"],["A","1"],["A","2"],["B"],["B","1"]])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root',type=Path,default=os.getenv("THESIS_PROJECT_ROOT"))
    parser.add_argument('--from-draft',type=Path,default=os.getenv("THESIS_DRAFT"))
    parser.add_argument('--assembly',type=Path)
    parser.add_argument('--config',type=Path,default=os.getenv("THESIS_CONFIG"))
    parser.add_argument('--json',type=Path)
    parser.add_argument('--with-pages',action='store_true',help='另行测试显式导入的目录缓存')
    a=parser.parse_args()
    try:
        a.config,cfg=load_config(a.config)
        paths=configured_paths(a.config,cfg,a.project_root,draft=a.from_draft)
    except (ValueError,KeyError,OSError) as e:
        parser.error(str(e))
    a.from_draft=a.from_draft or paths["draft"]
    a.json=a.json or paths["test_report"]
    if a.json.suffix.lower()!='.json' or a.json.resolve() in {*wc.input_paths(a.config),a.from_draft.resolve()}:
        parser.error('测试记录需要单独的JSON路径')
    from labels import bind_widths
    bind_widths(cfg, a.from_draft, a.assembly)
    md=read(a.from_draft)
    results={}
    cases=cfg['tests']
    labels=cfg["sections"]
    tpl=cfg["template"]
    unit=cases["word_token"]
    token=cases["english_token"]
    def check(name,cond):
        if not cond: raise ValueError(name)
        results[name]=True
    a.json.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=a.json.parent) as tmp:
        d=Path(tmp)
        cfg["cover"]={k:"" for k in cfg["cover"]}
        cfg["cover"].update(author=unit*2,student_id=token,supervisor_name=unit*3,supervisor_title=unit,
                            supervisor_en="Prof. Ming Ouyang",discipline_en="Electronic Science and Technology")
        cfg["toc_depth"]=max(int(k[7:]) for k in cfg["typography"]["paragraph_styles"] if re.fullmatch("Heading[0-9]+",k))
        cfg["title_break_before"]={k:"auto" for k in cfg["title_break_before"]}
        file=d/a.config.name
        scratch=d/'manuscript'
        scratch.mkdir()
        source=scratch/a.from_draft.name
        originals,charts=copy_referenced_images(md,a.from_draft.parent,scratch,
                                                chart_style=cfg.get('chart_style','auto'))
        out=d/paths["docx"].name
        report=d/paths["build_report"].name
        optional_cache=None
        def run(*opts,expect=True):
            file.write_text(json.dumps(cfg),encoding='utf8')
            cmd=[sys.executable,"-B","-X","utf8",str(Path(build_word.__file__).resolve()),
                 "--project-root",str(paths["project_root"]),"--config",str(file),"--from-draft",str(source),
                 "--json",str(report),"--out",str(out),*opts]
            if optional_cache is not None:
                cmd.extend(["--page-cache",str(optional_cache)])
            result=subprocess.run(cmd,capture_output=True,encoding="utf8")
            if (result.returncode==0)!=expect: raise ValueError(result.stdout+result.stderr)
            return json.loads(read(report))
        template=paths["template_dir"]/tpl["cover_file"]
        with zipfile.ZipFile(template) as z: logo=z.read(tpl["logo_part"])
        prefix='fixture'
        while (scratch/prefix).exists(): prefix+='_'
        (scratch/prefix).mkdir()
        addr=prefix+'/'+Path(tpl["logo_part"]).name
        missing=prefix+'/missing-'+Path(tpl["logo_part"]).name
        (scratch/addr).write_bytes(logo)
        # Add a chapter dynamically. Avoid relying on any existing image, caption or chapter title.
        previous=[name for name in re.findall(r'^# (.+)$',md,re.M) if re.match(labels["chapter_pattern"],name)]
        number=len(previous)+1
        added=cases["chapter_prefix"].format(number=chinese_number(number))+unit
        labels_for_images=[f"{number}-{i}" for i in range(1,4)]
        samples=[f"![图{n}　{cases['caption']}]({path})" for n,path in zip(labels_for_images,[addr,missing,''])]
        samples[0]+="\n<!-- 待绘："+cases['placeholder']+" -->"
        check('figure_note_fenced_example_preserved',without_notes("~~~\n<!-- 素材 F -->\n~~~")[0]=="~~~\n<!-- 素材 F -->\n~~~")
        material=dict(purpose=unit+'[^ref-987654]图99-9',focus=unit,source=token,panels=unit,limit=unit)
        editor=comment(labels_for_images[0],material)
        samples[0]+="\n"+editor
        samples[1]+="\n"+comment(labels_for_images[1],material)
        marker="# "+labels['acknowledgements']+"\n"
        insert=["# "+added,"、".join('图'+n for n in labels_for_images),*samples]
        changed=md.replace(marker,"\n\n".join(insert)+"\n\n"+marker,1)
        new_keyword=unit+token
        changed=re.sub(r'(\*\*'+re.escape(labels['keywords_zh'])+r'\*\*\s*)[^；\n]+',
                       lambda mo:mo[1]+new_keyword,changed,count=1)
        changed=re.sub(r'^## .+$','## '+token,changed,count=1,flags=re.M)
        source.write_text(changed,encoding="utf8")
        r=run()
        with zipfile.ZipFile(out) as z:
            doc=ET.fromstring(z.read("word/document.xml"))
            check("no_default_embedding",len([n for n in z.namelist() if n.startswith("word/media/")])==1)
        check("new_chapter",added in xmltext(doc))
        check("chinese_tens_and_hundreds",all(chinese_number(i)==v for i,v in
              [(1,"一"),(10,"十"),(11,"十一"),(21,"二十一"),(103,"一百零三"),(110,"一百一十")]))
        check_sequences(doc,cfg,check)
        check("native_material_with_and_without_hint",not any('素材 F' in n for n in doc.itertext()) and
              r['figure_notes']==len(without_notes(md)[1])+2)
        baseline=digest(out)
        # Keep chart directives when testing removal of unrelated material notes.
        from figure_notes import scan
        lines,pending,notes=scan(changed)
        plain=''.join(line for i,line in enumerate(lines) if pending.get(i) not in notes)
        source.write_text(plain,encoding="utf8")
        check("material_does_not_affect_word",run()["figure_notes"]==0 and digest(out)==baseline)
        source.write_text(changed,encoding="utf8")
        check("directory_text_only",r["pagination"]["status"]=="disabled" and not r["fields"].get("PAGEREF") and not r["pagination"]["warnings"])
        check("no_open_update",not any(w+"dirty" in n.attrib for n in doc.iter()))
        check("direct_heading_indent",all(pr.find(w+"ind").get(w+"firstLineChars")=="0" and
              pr.find(w+"ind").get(w+"left")=="0" for pr in doc.iter(w+"pPr") if pr.find(w+"pStyle") is not None and
              pr.find(w+"pStyle").get(w+"val").startswith("Heading")))
        check("new_keyword",new_keyword in xmltext(doc))
        check("new_english_title",r["cover_layout"]["en_title_lines"]==[token])
        cover=cfg["cover"]
        check("cover_replacements",all(t in xmltext(doc) for k,t in cover.items() if t and k!="discipline_en"))
        check("english_discipline",cover_cell(doc,3,4,2)+cover_cell(doc,3,5,2)==cover["discipline_en"])
        check("supervisor_names",cover_cell(doc,1,11,3)==cover["supervisor_name"]+"　"+cover["supervisor_title"]
              and cover_cell(doc,2,9,2)==cover["supervisor_name"] and cover_cell(doc,2,9,3)==cover["supervisor_title"]
              and cover_cell(doc,3,8,2)==cover["supervisor_en"])
        check("toc_parameter",any(f'1-{cfg["toc_depth"]}' in e.text for e in doc.iter(w+'instrText')))
        check("image_hint",labels['figure_placeholder']+cases['placeholder'] in xmltext(doc))
        r=run("--embed-images")
        check("optional_embedding",[r["image_status"][n] for n in labels_for_images]==['embedded','missing','missing'])
        with zipfile.ZipFile(out) as z:
            names=[n for n in z.namelist() if n.startswith("word/media/figure") and not n.endswith('.emf')]
            embedded=Counter(sha256(z.read(n)).hexdigest() for n in names)
            check("byte_exact",embedded==originals+Counter([sha256(logo).hexdigest()]))
            if charts:
                actual=Counter(sha256(z.read(n)).hexdigest() for n in z.namelist()
                               if re.fullmatch(r'word/charts/chart[0-9]+[.]xml',n))
                check("editable_charts",charts==actual)
            check("svg_fallbacks",sum(n.endswith('.svg') for n in names)==
                  sum(n.endswith('.emf') for n in z.namelist()))
            doc=ET.fromstring(z.read("word/document.xml"))
            pic=next(x for x in reversed(list(doc.iter())) if x.get("descr","")==cases['caption'])
            inline=next(e for e in doc.iter() if pic in e)
            cx,cy=int(inline[0].get('cx')),int(inline[0].get('cy'))
            width,height=dimensions(logo,'.png')
            mx,my=cfg['image_max_mm']
            check("image_proportional",abs(cx*height-cy*width)<=max(width,height) and cx<=36000*mx and cy<=36000*my)
        # Rebuild two temporary sections in both orders. Replace the stable source IDs
        # and references together, while checking that field codes stay independent of IDs.
        def fixture(labels_in_order):
            chunks=[]
            for offset,tag in enumerate(labels_in_order):
                n=number+offset
                title=cases["chapter_prefix"].format(number=chinese_number(n))+tag
                chunks.extend(["# "+title,f"## {n}.1 {unit}",f"### {n}.1.1 {unit}",f"#### {n}.1.1.1 {unit}",
                               f"图{n}-1、表{n}-1、式（{n}-1）",f"![图{n}-1　{tag}]()",
                               f"**表{n}-1　{tag}**","| "+unit+" |\n| --- |\n| "+unit+" |",
                               rf"$$ a=b \tag{{{n}-1}} $$"])
            return md.replace(marker,"\n\n".join(chunks)+"\n\n"+marker,1)
        for serial,order in enumerate(((unit,token),(token,unit)),1):
            source.write_text(fixture(order),encoding="utf8")
            run()
            with zipfile.ZipFile(out) as z:
                probe=ET.fromstring(z.read("word/document.xml"))
                labels_now=[xmltext(p) for p in probe.iter(w+"p") if style_of(p)=="FigureCaption"]
                check("chapter_order_"+str(serial),all("图"+str(number+i)+"-1"+cfg["layout"]["caption_space"]+v
                      in labels_now for i,v in enumerate(order)))
                check_sequences(probe,cfg,check)
        before=digest(out)
        for i,bad in enumerate(cases['bad_paths']):
            try: image_path(d,bad)
            except ValueError: check(f"refuse_path_{i+1}",True)
            else: raise ValueError("非法图片路径未被拒绝")
        from word_notes import KEY
        refs=re.findall(KEY,without_notes(changed)[0])
        absent='ref-missing'
        while absent in refs:
            absent+='X'
        for label,damaged in [
            ('wrong_material_id',changed.replace(editor,comment(labels_for_images[-1],material),1)),
            ('duplicate_material',changed.replace(editor,editor+'\n'+editor,1)),
            ('orphan_material',changed.replace(editor,'\n'+editor,1)),
            ('malformed_material',changed.replace(editor,editor.replace('｜来源：','｜错误：'),1)),
            ("bad_section_number",fixture([unit]).replace(f"## {number}.1 ",f"## {number}.2 ",1)),
            ("bad_chapter_number",changed.replace("# "+added,"# "+cases["chapter_prefix"].format(number=number+1)+unit,1)),
            ('bad_ref',changed.replace('[^'+refs[0]+']','[^'+absent+']',1)),
            ('bad_figure',changed.replace('![图'+labels_for_images[0],'![图'+labels_for_images[-1])),
            ('bad_path',changed.replace('('+addr+')','('+cases['bad_paths'][0]+')'))]:
            source.write_text(damaged,encoding="utf8")
            fail=run('--embed-images',expect=False)
            check(label+"_preserves_good_output",fail["ok"] is False and digest(out)==before)
        check('source_unchanged',md==read(a.from_draft))
        check("no_template_calendar_attributes",not list(doc.iter(w+'sdt')) and not list(doc.iter(w+'date')))
        short_title=unit*3
        short=re.sub(r'^# .+','# '+short_title,md,count=1)
        source.write_text(short,encoding='utf8')
        check("incomplete_fields_rejected",bool(run('--require-cover',expect=False)['cover_pending_fields']))
        original=cfg['cover'].copy()
        for k in tpl['required_fields']:
            if not cfg['cover'][k]: cfg['cover'][k]=unit
        check("complete_fields_pass",run('--require-cover')['cover_fields_complete'])
        cfg['cover']=original
        r=run('--strict-cover')
        check('short_title_single',r['cover_layout']['zh_title_lines']==[short_title])
        capacity={key:min(int(f['capacity_em']) for f in r['cover_layout']['fields'] if f['key']==key)
                  for key in ("title_zh","author","college_zh","college_en")}
        capacity["discipline_en"]=min(int(f["capacity_em"]) for f in r["cover_layout"]["fields"]
                                      if f["key"] in ("discipline_en_line1","discipline_en_line2"))
        count=capacity["title_zh"]-2
        two=unit*count+cases["split_token"]+unit*(count-3)
        source.write_text(short.replace('# '+short_title+'\n','# '+two+'\n',1),encoding='utf8')
        r=run('--strict-cover')
        check('long_title_balanced',len(r['cover_layout']['zh_title_lines'])==2 and
              ''.join(r['cover_layout']['zh_title_lines'])==two)
        cfg['title_break_before']['zh']=cases["split_token"]
        r=run('--strict-cover')
        check('manual_title_override',r['cover_layout']['zh_title_lines'][1].startswith(cases["split_token"]))
        cfg['title_break_before']['zh']='auto'
        for k in capacity.keys()-{"title_zh"}: cfg['cover'][k]=unit*(capacity[k]+2)
        r=run('--strict-cover')
        check('long_fields',bool(r['cover_layout']['warnings']) and sum(r['cover_layout']['reclaimed_blank_twips'].values())>0)
        with zipfile.ZipFile(out) as z:
            extended=ET.fromstring(z.read("word/document.xml"))
            first,second=cover_cell(extended,3,4,2),cover_cell(extended,3,5,2)
            check("discipline_auto_wrap",bool(first and second) and first+second==cfg["cover"]["discipline_en"])
            view=xmltext(extended)
            check('no_truncation',all(cfg['cover'][k] in view for k in capacity.keys()-{"title_zh"}))
        before=digest(out)
        cfg['cover']['author']=unit*(capacity["author"]*8)
        r=run('--strict-cover',expect=False)
        check('oversize_protection',bool(r['cover_layout']['overflow']) and digest(out)==before)
        r=run()
        with zipfile.ZipFile(out) as z:
            check('oversize_warning_and_full_value',bool(r['cover_layout']['overflow']) and cfg['cover']['author'] in
                  xmltext(ET.fromstring(z.read("word/document.xml"))))
        cfg=load_config(a.config)[1]
        cache=d/paths["page_cache"].name
        cfg["paths"]["page_cache"]=str(cache)
        source.write_text(md,encoding="utf8")
        if a.with_pages and paths["page_cache"].is_file():
            optional_cache=cache
            cache.write_bytes(paths["page_cache"].read_bytes())
            base=run()
            if base["pagination"]["status"]=="matched":
                check("page_cache_roundtrip",base["fields"]["PAGEREF"]==base["pagination"]["targets"])
                with zipfile.ZipFile(out) as z:
                    doc=ET.fromstring(z.read("word/document.xml"))
                    check("manual_update_only",ET.fromstring(z.read("word/settings.xml")).find(w+"updateFields") is None)
                    links=list(doc.iter(w+"hyperlink"))
                    check("directory_tab_and_target",all(h.find(".//"+w+"tab") is not None and
                          h.get(w+"anchor") in "".join(t.text for t in h.iter(w+"instrText")) for h in links))
                    refs={x.text.split()[1] for x in doc.iter(w+"instrText") if x.text.strip().startswith("REF ")}
                    check("distinct_reference_bookmarks",not refs.intersection(h.get(w+"anchor") for h in links))
                cfg["layout"]["margin"]+=1
                check("margin_invalidates_pages",run()["pagination"]["status"]=="fallback")
                cfg["layout"]["margin"]-=1
                cfg["typography"]["paragraph_styles"]["Normal"]["fs"]=cfg["typography"]["paragraph_defaults"]["fs"]+1
                check("font_invalidates_pages",run()["pagination"]["status"]=="fallback")
                cfg=load_config(a.config)[1]
                cfg["paths"]["page_cache"]=str(cache)
                source.write_text(md.replace(marker,unit+"\n\n"+marker,1),encoding="utf8")
                check("body_invalidates_pages",run()["pagination"]["status"]=="fallback")
                source.write_text(md,encoding="utf8")
            wrong=json.loads(read(cache))
            wrong["payload_sha256"]=""
            cache.write_text(json.dumps(wrong),encoding="utf8")
            check("cache_corruption_fallback",run()["pagination"]["status"]=="fallback")
    a.json.parent.mkdir(exist_ok=True,parents=True)
    a.json.write_text(json.dumps(dict(ok=True,markdown_sha256=digest(a.from_draft),original_images=sum(originals.values())+sum(charts.values()),tests=results,
        emblem_sha256=sha256(logo).hexdigest()),indent=2)+"\n",encoding='utf8')
    print("PASS",len(results),"tests")


if __name__=="__main__":
    main()
