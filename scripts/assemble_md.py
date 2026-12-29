"""按照外部清单组合独立的Markdown源。默认只更新合稿和自动索引。"""
import argparse
from collections import Counter
import hashlib
import json
import word_config as wc
import os
from pathlib import Path
import re
import labels as refs
import section_refs
from figure_notes import without_notes
from word_notes import KEY, DEF, CITATIONS
from reference_library import load_records, stub_warning
from formula_check import validate as validate_formulas
from overview import parse_overview, strip_overview
from panel_schema import group
from markdown_paths import rebase, source_base
from editions import project, profiles, select_editions, no_appendix, check_appendix_targets, RESERVED


def read(path):
    return path.read_text(encoding='utf-8-sig')


def resolve(root, entry):
    """Prevent local output paths from escaping the active manuscript tree."""
    if not isinstance(entry, str) or not entry.strip() or Path(entry).is_absolute():
        raise ValueError(f'清单路径须为相对路径: {entry!r}')
    dst = (root / entry).resolve()
    if not dst.is_relative_to(root):
        raise ValueError(f'路径越过稿件目录: {entry}')
    return dst


def heading(text):
    match = re.match(r'^# (.+?)\n', text+'\n')
    if not match or len(re.findall(r'^# ', text, re.M)) != 1:
        raise ValueError('每份分章源必须以唯一的一级标题开头')
    return match[1]


def inspect_abstract(text, options, labels, limits):
    label = labels[options['keywords']]
    separator = options['separator']
    if not separator:
        raise ValueError('缺少关键词分隔符')
    pieces = text.split('\n\n')
    match = re.fullmatch(r'\*\*'+re.escape(label)+r'\*\*[ \t]+(.+)', pieces[-1])
    if len(pieces) < 3 or not match or text.count('**'+label+'**') != 1:
        raise ValueError(f'{heading(text)}末尾须独立一段，以**{label}**开头')
    terms = [term.strip() for term in match[1].split(separator)]
    if not all(terms) or len(set(terms)) != len(terms) or not limits['min'] <= len(terms) <= limits['max']:
        raise ValueError(f'{label}词数不符、空项或重复')
    body = '\n\n'.join(pieces[1:-1]).strip()
    size = len(''.join(body.split()))
    if not body or ('character_limit' in options and size > options['character_limit']):
        raise ValueError(f'{heading(text)}正文为空或超出字数上限')
    stats = {'non_space_chars': size, 'keyword_count': len(terms)}
    if options.get('count_words'):
        stats['words'] = len(body.split())
    return stats


def citation_labels(text):
    protected = re.compile(
        r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*$"
        r"|\$\$.*?\$\$|(`+)[^\n]*?\2|\$(?!\$)(?:\\.|[^$\n])+\$",
        re.M | re.S,
    )
    visible = protected.sub("", without_notes(text)[0])
    for group in re.findall(CITATIONS, visible):
        keys = re.findall(KEY, group)
        if len(keys) != len(set(keys)):
            raise ValueError("单处引文重复")
    if "[^ref-" in re.sub(KEY, "", visible):
        raise ValueError("文献键格式错误")
    return re.findall(r"(?<!\\)"+KEY, visible)


SOURCE_NOTES_START = '<!-- 分章预览文献：由 assemble_md.py 维护 -->'
SOURCE_NOTES_END = '<!-- 分章预览文献结束 -->'


def split_source_notes(text):
    """Remove only the managed footnote definitions at the end of a source."""
    body, marker, end = text.partition('\n'+SOURCE_NOTES_START+'\n')
    if not marker:
        return text, ''
    notes, closing, tail = end.partition('\n'+SOURCE_NOTES_END)
    if not closing or tail.strip() or not all(
        DEF.fullmatch(line) for line in notes.splitlines() if line.strip()
    ):
        raise ValueError('分章预览文献区格式有误')
    return body, notes.strip()


def bibliography_records(text):
    records = {}
    for line in text.splitlines()[1:]:
        if not line.strip():
            continue
        item = re.fullmatch(r'\[(\d+)\][ \t]+(.+)', line)
        if not item or int(item[1]) < 1 or not item[2].strip():
            raise ValueError(f'题录须为正整数方括号编号和一行正文: {line[:40]}')
        label = f'ref-{int(item[1]):02d}'
        if label in records:
            raise ValueError(f'重复文献键: {label}')
        records[label] = item[2].strip()
    return records


def bibliography(text, before, after, records=None):
    if records is None:
        records = bibliography_records(text)
    used = list(dict.fromkeys(citation_labels(before)))
    late = set(citation_labels(after)).difference(used)
    missing = set(used).difference(records)
    if not used or late or missing:
        raise ValueError(f'缺少正文首引或文献项。附录首引={sorted(late)}，未定义={sorted(missing)}')
    parts = ['# '+heading(text)] + [f'[^{key}]: {records[key]}' for key in used]
    return '\n\n'.join(parts), {key: i for i, key in enumerate(used, 1)}


def captions(text, cfg):
    text,_=without_notes(text)
    fig, tab = map(re.escape, (cfg['figure'], cfg['table']))
    pending = re.escape(cfg['pending'])
    num = r'(?:\d+|[A-Z])-\d+'
    native = re.compile(r'!\[('+fig+num+r')\s+([^\]]+)\]\(([^()]*)\)')
    comment = re.compile(r'<!--\s*'+pending+r'[：:]\s*(.*?)\s*-->')
    figures, native_count = [], 0
    lines = text.splitlines()+['']
    skip=0
    for i, raw in enumerate(lines[:-1]):
        if i<skip: continue
        line = raw.strip()
        if g := group(lines,i):
            skip=g.stop
            number,name=cfg['figure']+g.number,g.title
            plan=g.layout+'。'+'。'.join(t+' '+(p or '待补') for t,p in g.panels)
            native_count+=len(g.panels)
        elif m := native.fullmatch(line):
            number, name, url = m.groups()
            url = url.strip()
            if url:
                from word_media import image_path
                image_path(None, url)
            note = comment.fullmatch(lines[i+1].strip())
            plan = note[1] if note else ''
            if url:
                plan = cfg['path']+url+('。'+plan if plan else '')
            native_count += 1
        elif line.startswith(('![', '> **'+cfg['figure'], '**'+cfg['figure'])):
            raise ValueError(f'无效图题: {line}')
        else:
            continue
        if not name.strip() or '|' in name:
            raise ValueError('图题为空或含有表格分隔符: '+number)
        figures.append((number, name.strip(), re.sub(r'(?<!\\)\|', r'\\|', plan)))
    tables = re.findall(r'^\*\*('+tab+num+r')[　 ]+(.+?)\*\*$', text, re.M)
    index = ['# '+cfg['inventory']]
    for rows, key, columns in ((figures, 'figure', 'figure_columns'), (tables, 'table', 'table_columns')):
        if len({row[0] for row in rows}) != len(rows):
            raise ValueError('图表编号重复')
        index.extend(['', '## '+cfg[key], ''])
        for row in [cfg[columns], ['---']*len(cfg[columns]), *rows]:
            index.append('| '+' | '.join(row)+' |')
    return figures, tables, native_count, '\n'.join(index)+'\n'


def assemble(manifest_path, config_override, check, sync_source_citations=False, edition=None, preview=None):
    manifest = json.loads(read(manifest_path))
    root = manifest_path.parent
    config_path = config_override.resolve() if config_override else resolve(root, manifest['config'])
    config = wc.load(config_path)
    edits=[]
    choices=profiles(manifest,config,root=root)
    edition, = select_editions(choices, [edition] if edition is not None else None)
    spec=choices[edition]
    include=spec['include_appendices']
    if not include and (sync_source_citations or preview):
        raise ValueError('同步分章文献预览请使用包含所有附录的版本')
    config['paths']['draft']=spec['draft']
    manifest['outputs']=spec['outputs']
    draft_path = resolve(root, config['paths']['draft'])
    labels = config['sections']
    protected = {manifest_path, config_path}
    chapters = {item["file"]: split_source_notes(read(resolve(root, item["file"])))[0]
                for item in manifest["body"] if item["kind"] == "chapter" or (include and item["kind"] == "appendix")}
    registry = refs.Index(refs.sections((item["kind"], item["file"], chapters[item["file"]])
                                    for item in manifest["body"] if item["file"] in chapters))
    refs.widths(config.get("column_widths", {}), registry.numbers, include)

    def source(name, location=None):
        path = resolve(root, name)
        if path in protected:
            raise ValueError(f'重复使用源文件: {name}')
        protected.add(path)
        raw = chapters[name] if name in chapters else split_source_notes(read(path))[0]
        if name in chapters:
            if section_refs.OPEN in raw or section_refs.CLOSE in raw:
                raise ValueError(name+' 含章节引用保留字符')
            raw = registry.render(raw, name, partial=not include, trace=True)
        if location:
            # Check physical lines before stripping comments, projecting editions or rebasing links.
            validate_formulas(raw, location, labels=labels)
        clean, sections = parse_overview(raw, name)
        value = clean.strip()
        if not include or RESERVED.search(value):
            begin = len(edits)
            value = project(value,include,name,edits)
            # Edition diagnostics refer to physical source lines, including hidden notes.
            if len(edits) != begin:
                hidden = {i for row in sections for note in row['notes']
                          for i in range(note['start'], note['end'] + 1)}
                visible = [i for i in range(1, raw.count('\n') + 2) if i not in hidden]
                skip = clean[:len(clean) - len(clean.lstrip())].count('\n')
                for edit in edits[begin:]:
                    for key in ('line', 'end'):
                        edit[key] = visible[skip + edit[key] - 1]
        if not include and name in chapters:
            refs.require_resolved(value, name)
        heading(value)
        return rebase(value, source_base(manifest, path), draft_path.parent, draft_path.parent)

    title = source(manifest['title'])
    if not re.fullmatch(r'# [^\n]+\n\n## [^\n]+', title):
        raise ValueError('题名文件需依次包含一级和二级标题，中间空一行')
    body = [item for item in manifest['body'] if include or item['kind']!='appendix']
    protected.update(resolve(root,e['file']) for e in manifest['body'] if e not in body)
    keys = [item['kind'] for item in body]
    counts = Counter(keys)
    if counts['references'] != 1:
        raise ValueError('需要一个文献源表')
    texts = []
    for index, item in enumerate(manifest['body']):
        key = item['kind']
        if not include and key == 'appendix':
            continue
        location = None if key == 'references' else f'body[{index}].file'
        value = source(item['file'], location)
        name = heading(value)
        if key+'_pattern' in labels:
            if not re.match(labels[key+'_pattern'], name):
                raise ValueError(f'{item["file"]}一级标题不符合{key}模式')
        elif name != labels[key]:
            raise ValueError(f'{item["file"]}一级标题与{key}格式约定不符')
        texts.append(value)
    stubs = set()
    ix = keys.index('references')
    if "references_library" in manifest:
        if texts[ix] != "# "+labels["references"]:
            raise ValueError("已使用文献库，参考文献源只保留一级标题")
        records, stubs = load_records(root, manifest)
    else:
        records = bibliography_records(texts[ix])
    texts[ix], numbers = bibliography(texts[ix], '\n\n'.join(texts[:ix]), '\n\n'.join(texts[ix+1:]), records)
    depth = int(config['toc_depth'])
    if not 1 <= depth <= 6:
        raise ValueError('目录深度超出Markdown范围')
    visible = '\n\n'.join(s for item,s in zip(body,texts) if item.get('toc'))
    headings = re.findall(r'^(#{1,'+str(depth)+r'}) (.+)$',visible,re.M)
    toc = '# '+labels['toc']+'\n\n'+'\n'.join(
        '  '*(len(level)-1)+'- '+name for level,name in headings)
    figures, tables, native_count, inventory = captions(section_refs.visible('\n\n'.join(texts)), manifest['captions'])
    cache = {'toc':toc}
    for key, rows in [('figure_list', figures), ('table_list', tables)]:
        cache[key] = '# '+labels[key]
        if rows:
            cache[key] += '\n\n'+'\n'.join('- '+row[0]+manifest['captions']['separator']+row[1] for row in rows)
    parts = [title+'\n']
    abstract_info = {}
    order = labels['front_order']
    if len(order)!=len(set(order)) or set(order)!=set(manifest['front']):
        raise ValueError('前置顺序与稿件清单不对应或键重复')
    for key in order:
        item = manifest['front'][key]
        if key in cache:
            value = cache[key]
        else:
            value = source(item['file'], f'front.{key}.file')
            if heading(value) != labels[key]:
                raise ValueError(f'{item["file"]}标题与{key}格式约定不符')
            if 'keywords' in item:
                abstract_info[key] = inspect_abstract(value,item,labels,manifest['keywords'])
        parts.append(value + ('' if item.get('compact') else '\n'))
    if len({a['keyword_count'] for a in abstract_info.values()}) > 1:
        raise ValueError('双语关键词数量不一致')
    parts.extend(s + ('' if item.get('compact') else '\n') for item,s in zip(body,texts))
    draft = '\n\n'.join(parts).rstrip()+'\n'
    draft, heading_links = section_refs.finish(draft)
    for edit in edits:
        edit['text'] = section_refs.visible(edit['text'])
    if re.search(r'<!--\s*图表|!\[[^\]\n]*\]\([^()\n]*\.(?:csv|xlsx)\)', draft, re.I):
        from word_chart import chart_specs
        chart_specs(draft, draft_path.parent, chart_style=config.get('chart_style','auto'))
    _,editorial=without_notes(draft)
    if not include:
        no_appendix(draft,'合稿')
    details=dict(edition=edition,include_appendices=include,conditions=edits,label_numbers=registry.numbers,
                 appendix_targets=check_appendix_targets(draft,labels))
    if heading_links:
        details['section_refs'] = heading_links
    if stubs.intersection(numbers):
        details["reference_warnings"] = [stub_warning(k) for k in numbers if k in stubs]
    if 'draft' in manifest['outputs']:
        raise ValueError('合稿路径只由配置文件的paths.draft定义')
    outputs = {'draft':config['paths']['draft'], **manifest['outputs']}
    values = {'draft':draft, 'toc':toc+'\n', 'captions':inventory}
    files = {}
    for k, name in outputs.items():
        p = resolve(root, name)
        if p in protected or p in files or p.suffix.lower() != '.md':
            raise ValueError(f'输出文件与输入冲突、重复或不是Markdown: {name}')
        files[p] = values[k].encode('utf-8')
    stale = [p for p, data in files.items() if not p.is_file() or p.read_bytes() != data]
    if check and stale:
        raise ValueError('源文件与派生文件不一致: '+', '.join(str(p) for p in stale))
    if not preview:
        for p in stale:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(files[p])
    if sync_source_citations or preview:
        edits={}
        for item in body:
            if item['kind'] not in ('chapter', 'appendix'):
                continue
            path = resolve(root, item['file'])
            raw = read(path)
            content, _ = split_source_notes(raw)
            labels_used = list(dict.fromkeys(citation_labels(strip_overview(registry.render(content, item['file']), item['file']))))
            if not labels_used and content == raw:
                continue
            notes = '\n\n'.join(
                f'[^{key}]: '+rebase(records[key], draft_path.parent, path.parent, draft_path.parent)
                for key in labels_used
            )
            block = '\n\n'+SOURCE_NOTES_START+'\n'+notes+'\n'+SOURCE_NOTES_END if notes else ''
            updated = content.rstrip()+block+'\n'
            if updated != raw:
                edits[path]=(raw,updated)
        if edits and preview=='check':
            raise ValueError('分章预览文献需要同步 '+', '.join(p.name for p in edits))
        for path,(raw,updated) in edits.items():
            saved=path.read_bytes()
            if raw!=read(path):
                raise ValueError('同步前分章内容发生变化 '+path.name)
            newline='\r\n' if b'\r\n' in saved else '\n'
            bom=b'\xef\xbb\xbf' if saved.startswith(b'\xef\xbb\xbf') else b''
            path.write_bytes(bom+updated.replace('\n',newline).encode('utf-8'))
        details['updated_previews']=[str(p.relative_to(root)) for p in edits]
    print(json.dumps({**details,'mode':'preview-'+preview if preview else 'check' if check else 'write',
                      'sha256':hashlib.sha256(draft.encode('utf-8')).hexdigest(),
                      'body_sections':dict(counts),'abstracts':abstract_info,
                      'figures':len(figures),'figure_notes':len(editorial),'markdown_images':native_count,'tables':len(tables),
                      'endnote_definitions':len(numbers),'citation_number_by_label':numbers},
                     ensure_ascii=False))


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    location = cli.add_mutually_exclusive_group()
    location.add_argument('--manifest',type=Path,help='显式指定清单路径，优先于THESIS_MANIFEST')
    location.add_argument('--root',type=Path,help='从所给目录或其上一层查找manifest.json')
    cli.add_argument('--config',type=Path,help='本次使用的配置，覆盖清单的config')
    cli.add_argument('--all-editions',action='store_true',help=argparse.SUPPRESS)
    cli.add_argument('--edition',action='append',help='从清单选一个版本，默认只装配唯一含附录版')
    action = cli.add_mutually_exclusive_group()
    action.add_argument('--check',action='store_true',help='只读比对所有派生文件')
    action.add_argument('--sync-source-citations',action='store_true',help='装配并同步分章预览所需的本地文献定义')
    action.add_argument('--sync-preview',dest='preview',action='store_const',const='sync',help='仅同步分章文献定义，不写合稿和目录')
    action.add_argument('--check-preview',dest='preview',action='store_const',const='check',help='只读检查分章文献定义，不要求已有合稿')
    opts = cli.parse_args(argv)
    if opts.all_editions or len(opts.edition or []) > 1:
        cli.error('本入口只装配单个版本，多版请使用 export_editions.py --assemble-only')
    edition = opts.edition[0] if opts.edition else None
    if opts.root:
        path = opts.root/'manifest.json'
        if not path.is_file():
            path = opts.root.parent/'manifest.json'
    else:
        path = opts.manifest or Path(os.environ.get('THESIS_MANIFEST','manifest.json'))
    try:
        assemble(path.expanduser().resolve(), opts.config, opts.check, opts.sync_source_citations,edition,opts.preview)
    except (OSError, KeyError, ValueError, TypeError, re.error) as e:
        cli.error(str(e))


if __name__ == '__main__':
    main()
