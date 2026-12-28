"""Manifest-defined output groups and explicit source-only appendix conditions."""
from pathlib import Path
import re
import unicodedata

from figure_notes import NOTES, without_notes
from docx_name import TitleError, docx_name

START = '<!-- appendix-only -->'
END = '<!-- /appendix-only -->'
MARK = re.compile(r'<!--\s*(/?)appendix-only\s*-->')
RESERVED = re.compile(r'(?:/?appendix[\s_-]*only\b)', re.I)
APPENDIX = re.compile(
    r'附\s*[录錄]|appendi(?:x|ces)\b|(?:[图圖表式]|公式)\s*[(]?\s*[A-Z]\s*[-‐‑‒–—−]\s*\d'
    r'|(?<![A-Za-z0-9.])(?-i:[A-Z])\.\d+(?:\.\d+)*(?![\dA-Za-z])'
    r'|\\tag\s*\{\s*[A-Z]\s*-\s*\d|(?:Fig|Tab|Eq)_[A-Z]_\d+'
    r'|(?:^|[/\\])appendix(?:[._/-]|$)', re.I | re.M)
APP_REFERENCE = re.compile(r'附录[ \t]*([A-Z](?:\.\d+)*)(?![a-zA-Z\d])')
STRUC = re.compile(r'^(?:#|!\[|\*\*[图表]|>\s*\*\*图|\$\$|<!--|\x60{3}|~~~|\[\^)')


def no_appendix(text, origin):
    """Check the rendered text as well as potential destinations or missing markers."""
    check = unicodedata.normalize('NFKC', text)
    match = APPENDIX.search(check)
    if match:
        pos = match.start()
        hint = check[max(0,pos-12):match.end()+24].replace('\n',' ')
        raise ValueError(f'{origin} 第{check.count(chr(10),0,pos)+1}行仍有附录指向 {hint}')
    if RESERVED.search(check):
        raise ValueError(f'{origin} 中残留版本注释')


def check_appendix_targets(draft, labels):
    """Check prose references even when they are ordinary text rather than REF fields."""
    visible = without_notes(draft)[0]
    titles = set(re.findall(r'^#{2,4} ([A-Z](?:\.\d+)+)\s+',visible,re.M))
    for heading in re.findall(r'^# (.+)$',visible,re.M):
        if match := re.match(labels['appendix_pattern'],heading):
            titles.add(match[1])
    refs = set(APP_REFERENCE.findall(visible))
    refs.update(re.findall(r'第([A-Z](?:\.\d+)+)节',visible))
    if refs-titles:
        raise ValueError('未找到附录标题 '+', '.join(sorted(refs-titles)))
    return sorted(refs)


def project(text, include, source, changes=None):
    """Only author-marked text may differ. A block uses two separate comment lines."""
    lines = text.split('\n')
    result = []
    block = None
    edits = changes if changes is not None else []
    def fail(msg):
        raise ValueError(f'{source} 第{i}行 {msg}')
    def record(kind, start, value):
        if not value.strip():
            fail('空的版本条件')
        edits.append(dict(source=source, line=start, end=i, kind=kind, text=value))
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if NOTES.fullmatch(line):
            if block is not None:
                fail('素材注释不能位于附录专用段内')
            if not include and APPENDIX.search(unicodedata.normalize('NFKC',line)):
                record('editorial', i, line)
                continue
            result.append(line)
            continue
        whole = MARK.fullmatch(stripped)
        if whole and not whole[1]:
            if block is not None:
                fail('版本条件嵌套')
            block = i
            continue
        if whole:
            if block is None:
                fail('版本条件缺少开始标记')
            record('block', block, '\n'.join(lines[block:i-1]))
            block = None
            continue
        if block is not None:
            if RESERVED.search(line) or STRUC.match(stripped) or stripped.startswith('|'):
                fail('附录专用段只允许完整的普通文字段落，不允许嵌套或包含编号对象')
            if include:
                result.append(line)
            continue
        if not RESERVED.search(line):
            result.append(line)
            continue
        start = None
        offset = 0
        parts = []
        for mark in MARK.finditer(line):
            if not mark[1]:
                if start is not None:
                    fail('版本条件嵌套')
                start = mark.end()
                parts.append(line[offset:mark.start()])
            else:
                if start is None:
                    fail('版本条件缺少开始标记')
                span = line[start:mark.start()]
                if '<!--' in span or '-->' in span or '|' in span or RESERVED.search(span):
                    fail('条件内含注释、保留标记或表格分隔符')
                record('inline', i, span)
                if include:
                    parts.append(span)
                start = None
                offset = mark.end()
        if start is not None:
            fail('行内条件缺少同行结束标记')
        assembled = ''.join(parts)+line[offset:]
        plain = MARK.sub('',line).strip()
        if RESERVED.search(assembled) or '<!--' in plain or '-->' in plain or STRUC.match(plain):
            fail('版本标记格式错误或涉及标题、图片、题注与编号对象')
        if assembled.strip():
            result.append(assembled)
    if block is not None:
        raise ValueError(f'{source} 第{block}行的条件未闭合')
    value = '\n'.join(result).strip()
    if not include:
        no_appendix(value, source)
    return value


def select_editions(config, requested=None, all_editions=False):
    """Choose by the manifest's appendix flag, never by a particular identifier."""
    if not isinstance(config, dict) or not config:
        raise ValueError('须在清单中定义非空的 editions 版本表')
    for name, row in config.items():
        if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,48}', name)
                or not isinstance(row, dict) or type(row.get('include_appendices')) is not bool):
            raise ValueError('请核对版本名和 include_appendices 布尔值')
    if requested:
        if all_editions:
            raise ValueError('--edition 与 --all-editions 不能同时使用')
        if (isinstance(requested, str) or len(set(requested)) != len(requested)
                or any(name not in config for name in requested)):
            raise ValueError('版本名称重复或未在清单中定义')
        return list(requested)
    if all_editions:
        return list(config)
    selected = [name for name, row in config.items() if row['include_appendices']]
    if len(selected) != 1:
        raise ValueError('无法确定唯一的含附录版本，请用 --edition 或 --all-editions 明确选择')
    return selected


def profiles(manifest, cfg, *, root=None, title=None):
    """Resolve every named output together, so a typo cannot overwrite a sibling edition."""
    base = cfg['paths']
    named = manifest.get('editions')
    seen = set()
    result = {}
    for name in select_editions(named, all_editions=True):
        row = named[name]
        if set(row)-{'include_appendices','draft','docx','audit_dir','outputs'}:
            raise ValueError('版本名或参数无效 '+name)
        item = {k:row.get(k,base[k]) for k in ('draft','docx','audit_dir')}
        item['docx'] = docx_name(item['docx'], title=title, root=root, source=manifest.get('title'))
        item['include_appendices'] = row['include_appendices']
        item['outputs'] = row.get('outputs',manifest['outputs'])
        if not isinstance(item['outputs'],dict) or set(item['outputs'])!={'captions','toc'}:
            raise ValueError('每版须独立指定 toc、captions 输出')
        if Path(item['draft']).parent != Path(base['draft']).parent:
            raise ValueError('各版合稿须在同一目录，以共用相对图件地址')
        for key, value in {**item['outputs'], **{k:item[k] for k in ('draft','docx','audit_dir')}}.items():
            sfx = {'docx':'.docx','audit_dir':''}.get(key,'.md')
            if (not isinstance(value,str) or not value or value.startswith('/') or ':' in value
                    or '\\' in value or any(part in ('','.','..') or part.rstrip(' .') != part for part in value.split('/'))
                    or (sfx and Path(value).suffix.lower()!=sfx) or value.casefold() in seen):
                raise ValueError(f'输出路径不独立或格式无效 {name}.{key}={value!r}')
            seen.add(value.casefold())
        result[name]=item
    return result
