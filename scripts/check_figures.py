"""Read-only figure size and vector check on selected MD chapters. No assembly or rendering."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
import re
from pathlib import Path
from figure_notes import BLOCK,without_notes
from panel_schema import group
from word_media import image_path,measured,load_crops
from word_panels import prepare_group
from word_svg import vectors
from media_audit import emf_records
from markdown_paths import rebase, source_base

def measured_figure(data,path):
    report={'sha256':sha256(data).hexdigest()}
    if path.suffix.lower()=='.svg':
        encoded=vectors(data)
        report['vector_check']=emf_records(encoded,data)
        report['emf_sha256']=sha256(encoded).hexdigest()
    return report

def chapter(path,image_dir,maximum,selection=None,*,origin=None,crops=None):
    crops=crops or {}
    raw=path.read_bytes()
    md,notes=without_notes(raw.decode('utf-8-sig'))
    if origin is not None:
        md=rebase(md,origin,image_dir,image_dir)
    lines=md.splitlines()
    reports={}
    i=0
    while i<len(lines):
        line=lines[i].strip()
        if line.startswith(('~~~',chr(96)*3)):
            fence=line[:3]
            i+=1
            while i<len(lines) and not lines[i].strip().startswith(fence): i+=1
            if i>=len(lines): raise ValueError('代码块缺少结束标记')
        if g:=group(lines,i):
            key=g.number
            i=g.stop
            if selection and key not in selection: continue
            _,_,_,sources,_,report=prepare_group(g,image_dir,maximum,crops)
            for ix,(p,item) in sources.items():
                entry=report['panels'][ix]
                if p:
                    entry['status']='ready'
                    entry.update(measured_figure(item[0],p))
            report.update(title=g.title,kind='group')
        elif match:=re.fullmatch(r'!\[图([\dA-Z]+-\d+)\s+([^\]]+)\]\(([^()]*)\)',line):
            i+=1
            key,title,addr=match.groups()
            if selection and key not in selection: continue
            report=dict(title=title,kind='single',source=addr,status='missing')
            if addr:
                p=image_path(image_dir,addr)
                if p is None: raise ValueError('缺少图件 F'+key+' '+addr)
                data,(x,y)=measured(p,maximum,crops.get(addr))
                if addr in crops: report["crop"]=crops[addr]
                report.update(status='ready',width_mm=round(round(x*36000)/36000,4),
                              height_mm=round(round(y*36000)/36000,4),
                              **measured_figure(data,p))
        elif match:=BLOCK.fullmatch(line):
            i+=1
            key=match[1]
            if selection and key not in selection: continue
            report=dict(title=match[2],kind='placeholder')
        else:
            if line.startswith(('![','**图','> **图')): raise ValueError('分图或图题未成组 '+line)
            i+=1
            continue
        report['note']=key in notes
        reports[key]=report
    return dict(chapter=path.name,sha256=sha256(raw).hexdigest(),figures=reports)

def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('md',type=Path,nargs='+')
    ap.add_argument('--config',type=Path,default=Path(__file__).resolve().parents[1]/'word_config.json')
    ap.add_argument('--manifest',type=Path,help='分章清单，默认取THESIS_MANIFEST或配置旁的manifest.json')
    ap.add_argument('--figure',action='append',default=[],help='可重复指定图号，如 2-7、F2-8')
    args=ap.parse_args()
    cfg=json.loads(args.config.read_text(encoding='utf-8-sig'))
    manifest_arg=args.manifest or os.environ.get('THESIS_MANIFEST')
    manifest_path=Path(manifest_arg).resolve() if manifest_arg else args.config.resolve().with_name('manifest.json')
    manifest=json.loads(manifest_path.read_text(encoding='utf-8-sig')) if manifest_arg or manifest_path.is_file() else {}
    draft=((manifest_path.parent if manifest else args.config.resolve().parent)/cfg['paths']['draft']).resolve()
    chosen={key.removeprefix('F') for key in args.figure}
    crops=load_crops(args.config,cfg)
    reports=[chapter(p,draft.parent,cfg['image_max_mm'],chosen,
                     origin=source_base(manifest,p.resolve(),draft),crops=crops) for p in args.md]
    keys=[k for report in reports for k in report['figures']]
    if len(keys)!=len(set(keys)): ap.error('分章中有重复图号')
    if chosen-set(keys): ap.error('指定图号未找到 '+str(sorted(chosen-set(keys))))
    print(json.dumps(dict(scope='分章图幅预检。仅检查尺寸与文件结构，未合并、输出或渲染。',chapters=reports),
                     ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()

