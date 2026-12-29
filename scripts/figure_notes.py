"""Validate one adjacent editorial comment per figure. No image I/O or rendering."""
from pathlib import Path
from collections import OrderedDict
import argparse
import json
import word_config as wc
import os
import re
import shutil
from tempfile import TemporaryDirectory
from panel_schema import group


KEYS=('purpose','focus','panels','source','limit')
TAGS=('作用','看点','分图','来源','边界')
NUMBER=r'(?:[1-9][0-9]*|[A-Z])-[1-9][0-9]*'
IMAGE=re.compile(r'!\[图('+NUMBER+r')\s+([^\]]+)\]\([^()]*\)')
HINT=re.compile(r'<!--\s*待绘[：:]\s*(.*?)\s*-->')
NOTES=re.compile(r'<!-- 素材 F('+NUMBER+r')'+''.join('｜'+tag+'：([^｜\r\n]+)' for tag in TAGS)+r' -->')
FENCE=re.compile(r'^ {0,3}(\x60{3,}|~{3,})')


def comment(key, record):
    if not re.fullmatch(NUMBER,key) or not isinstance(record,dict) or set(record)!=set(KEYS):
        raise ValueError(f'图{key}的素材编号或字段与约定不符')
    values=[record[k] for k in KEYS]
    if any(not isinstance(x,str) or not x.strip() or x!=x.strip() or
           re.search(r'[\x00-\x1f\u0085\u2028\u2029<>｜]|--',x) for x in values):
        raise ValueError(f'图{key}素材字段为空、存在首尾空白或含有保留字符')
    return f'<!-- 素材 F{key}'+''.join(f'｜{tag}：{v}' for tag,v in zip(TAGS,values))+' -->'


def scan(md):
    """Return figure locations and values, respecting Markdown code fences."""
    lines=md.splitlines(keepends=True)
    pending={}
    notes=OrderedDict()
    keys=set()
    fence=None
    for i,raw in enumerate(lines):
        line=raw.strip()
        if fence:
            if re.fullmatch(re.escape(fence[0])+'{'+str(len(fence))+',}',line):
                fence=None
            continue
        if (m:=FENCE.match(raw)):
            fence=m[1]
            continue
        if panel_group:=group(lines,i,source_paths=True):
            key=panel_group.number
            if key in keys: raise ValueError('重复图号 '+key)
            keys.add(key)
            pending[panel_group.stop]=key
            continue
        if line.startswith('> **图'):
            raise ValueError(f'第{i+1}行请用 Markdown 图片语法，待绘图可留空地址')
        if m:=IMAGE.fullmatch(line):
            key=m[1]
            if key in keys:
                raise ValueError('重复图号 '+key)
            keys.add(key)
            pos=i+1
            if pos<len(lines) and HINT.fullmatch(lines[pos].strip()):
                pos+=1
            pending[pos]=key
        elif (m:=NOTES.fullmatch(line)):
            key=m[1]
            if pending.get(i)!=key or key in notes:
                raise ValueError(f'第{i+1}行素材F{key}与相邻图号不符、重复或未紧跟图件')
            data=dict(zip(KEYS,m.groups()[1:]))
            if comment(key,data)!=line or raw.rstrip('\r\n')!=line:
                raise ValueError('素材注释格式不规范 '+key)
            notes[key]=data
        elif re.match(r'^<!--\s*素材',line):
            raise ValueError(f'第{i+1}行素材注释缺少规定字段或格式有误')
    return lines,pending,notes


def without_notes(md):
    """Remove chart instructions and figure notes, leaving captions and fenced code intact."""
    from word_chart import strip_chart_markers
    lines,pending,notes=scan(strip_chart_markers(md))
    removed={i for i,key in pending.items() if key in notes}
    return ''.join(raw for i,raw in enumerate(lines) if i not in removed),notes


def annotated(md, records, *, rendered=None, labels=None):
    _,pending,notes=scan(rendered if rendered is not None else md)
    lines=md.splitlines(keepends=True)
    newline='\r\n' if '\r\n' in md else '\n'
    for pos,key in reversed(list(pending.items())):
        if key not in records:
            raise ValueError('未提供图件说明 '+key)
        if not lines[pos-1].endswith('\n'):
            lines[pos-1]+=newline
        note=comment(key,records[key])
        if labels and key in labels:
            marker,raw=labels[key]
            note=comment(key,raw).replace("素材 F"+key+"｜", "素材 F"+marker+"｜", 1)
        lines[pos:pos+int(key in notes)]=[note+newline]
    return ''.join(lines),set(pending.values())


def unique(pairs):
    result={}
    for key,val in pairs:
        if key in result:
            raise ValueError('素材索引重复 '+key)
        result[key]=val
    return result


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--manifest',type=Path,default=Path(os.environ.get('THESIS_MANIFEST','manifest.json')))
    cli.add_argument('--notes',type=Path,required=True,help='按图号维护的JSON清单')
    mode=cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check',action='store_true',help='核对清单、分章源及合稿，不写文件')
    mode.add_argument('--write',action='store_true',help='按清单注入分章源，随后另行运行装配')
    cli.add_argument('--backup',type=Path,help='写入前备份清单内各分章源与合稿，必须是新目录')
    a=cli.parse_args()
    from assemble_md import resolve,read
    manifest=json.loads(read(a.manifest));root=a.manifest.resolve().parent
    cfg=wc.load(resolve(root,manifest['config']))
    draft=resolve(root,cfg['paths']['draft'])
    records=json.loads(read(a.notes),object_pairs_hook=unique)
    if not isinstance(records,dict):
        cli.error('索引必须是按图号分组的对象')
    edits={};seen=set();contents={};protected={draft,a.notes.resolve(),a.manifest.resolve()}
    for entry in manifest['body']:
        path=resolve(root,entry['file'])
        if path.suffix.lower()!='.md' or path in protected or path in contents:
            cli.error('分章稿路径不独立 '+entry['file'])
        contents[path]=path.read_bytes()
    from labels import Index, sections
    index=Index(sections((item["kind"], item["file"], data.decode("utf-8-sig"))
                         for item,data in zip(manifest["body"], contents.values())))
    stable={index.numbers[k]:(k[1:],row) for k,row in records.items() if k in index.numbers}
    records=index.records(records)
    for item,(path,payload) in zip(manifest["body"],contents.items()):
        bom=b'\xef\xbb\xbf' if payload.startswith(b'\xef\xbb\xbf') else b''
        original=payload.decode('utf-8-sig')
        rendered=index.render(original,path) if item["kind"] in ("chapter","appendix") else original
        text,keys=annotated(original,records,rendered=rendered,labels=stable)
        if seen&keys:
            cli.error('多个文件有相同图号 '+str(seen&keys))
        seen|=keys
        if text!=original:
            edits[path]=bom+text.encode('utf8')
    if seen!=records.keys():
        cli.error('清单含未用图号 '+str(sorted(records.keys()-seen)))
    if a.check:
        if edits:
            cli.error('图件说明与索引不一致 '+', '.join(p.name for p in edits))
        if dict(without_notes(read(draft))[1])!=records:
            cli.error('合稿注释不符，请重新装配')
    elif edits:
        if not a.backup or a.backup.exists() or a.backup.resolve().is_relative_to(root):
            cli.error('指定稿件版本目录之外的新备份目录')
        backup=a.backup.resolve()
        backup.mkdir(parents=True)
        sources={resolve(root,manifest['title'])}|{resolve(root,v['file']) for v in manifest['front'].values() if 'file' in v}
        for path in contents.keys()|{draft}|sources:
            if path.is_file():
                dest=backup/path.relative_to(root)
                dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(path,dest)
        for path in edits:
            if path.read_bytes()!=contents[path] or (backup/path.relative_to(root)).read_bytes()!=contents[path]:
                raise ValueError('写入前源稿发生变化，请重试 '+path.name)
        with TemporaryDirectory(dir=root) as temp:
            for i,(path,payload) in enumerate(edits.items()):
                stage=Path(temp)/f'{i}.md'
                stage.write_bytes(payload)
                os.replace(stage,path)
    print(json.dumps(dict(notes=len(seen),updated=[p.relative_to(root).as_posix() for p in edits]),ensure_ascii=False))


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise SystemExit(f'图件注释处理失败：{exc}')
