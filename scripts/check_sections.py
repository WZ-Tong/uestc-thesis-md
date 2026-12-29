"""只读检查章节引用，预览可供人工迁移的稳定标识。"""
import argparse
from collections import Counter
import json
import sys

if __name__ == '__main__':
    sys.dont_write_bytecode = True

from assemble_md import split_source_notes
from build_scope import filter_text
from section_notes import source_path
from private_export import decode, explicit, read, Refusal, relative
from review import files_for
from section_refs import Headings, SectionError


def inspect(manifest, include=False):
    if manifest.suffix.lower()!='.json' or manifest.name.casefold()=='profile.json':
        raise ValueError('manifest')
    data = decode(read(manifest, private=True))
    active = files_for(data, None, include)
    reserved = {relative(row['file']) for row in data.get('front',{}).values() if 'file' in row}
    if 'title' in data:
        reserved.add(relative(data['title']))
    rows = []
    for key, rel in active.items():
        source_path(rel.as_posix(),'chapter' if key.isdecimal() else 'appendix')
        if rel in reserved:
            raise ValueError('conflicting source')
        text = read(manifest.parent/rel, private=True).decode('utf-8-sig').replace('\r\n','\n')
        text = split_source_notes(text)[0]
        if not include:
            text = filter_text(text,rel,preserve_columns=True)
        rows.append((key,rel.as_posix(),text))
    index = Headings(rows)
    items = [dict(file=name,**hit) for _,name,text in rows for hit in index.preview(text)]
    return dict(ok=not any(r['status']=='error' for r in items), scope=list(active),
                counts=Counter(r['status'] for r in items),items=items)


def main():
    cli = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    cli.add_argument('--manifest',required=True)
    cli.add_argument('--include-appendices',action='store_true',help='同时检查清单中的附录及正文中仅供附录版的文字')
    cli.add_argument('--json',action='store_true')
    args = cli.parse_args()
    try:
        result = inspect(explicit(args.manifest),args.include_appendices)
    except SectionError as e:
        result = dict(ok=False,counts={'error':1},items=[dict(file=str(e.source),line=e.line,status='error',message=e.reason)])
    except (Refusal,ValueError,TypeError,AttributeError,KeyError,IndexError,OSError,RecursionError):
        result = dict(ok=False,counts={'error':1},items=[dict(file='manifest.json',line=1,status='error',
                      message='核对清单、启用的正文与附录路径、概述及版本标记')])
    if args.json:
        print(json.dumps(result,ensure_ascii=False,indent=2))
    else:
        print('章节引用检查',dict(result['counts']))
        for r in result['items']:
            if r['status']!='linked':
                print(r['file'],r['line'],r['status'], r.get('literal',''),r.get('replacement',r.get('message','')))
    return 0 if result['ok'] else 1


if __name__=='__main__':
    raise SystemExit(main())
