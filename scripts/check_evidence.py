"""Opt-in fact checks on selected public chapters. No write, discovery or script execution."""
import argparse
import csv
from decimal import Decimal, ROUND_HALF_UP, localcontext
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import stat
import unicodedata

from assemble_md import split_source_notes
import build_scope
from chart_data import _table
from figure_notes import unique
import labels
from overview import _number
from private_export import Refusal, explicit, ordinary, read, relative
from review import files_for
from word_chart import _md_table, _visible_lines

SECTION = re.compile(r'[1-9][0-9]{0,2}(?:\.[0-9]{1,3}){0,4}')
ALIAS = re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,39}')
DEC = re.compile(r'[-+]?[0-9]{1,48}(?:\.[0-9]{1,32})?')
FILE_TYPES = {'.csv', '.json', '.svg', '.jpg', '.jpeg', '.png'}
PRIVATE = re.compile(r'profile|credential|secret|password|private|token|apikey|api[-_]key|\.env|\.ssh|\.aws|'
                     r'backmatter|frontmatter|appendi[xc]|acknowledg|achievement|author|'
                     r'附录|致谢|个人信息|隐私|密钥|口令|凭据|作者|成果清单|'
                     r'\.(?:exe|dll|com|ps1|cmd|bat|sh|py|js)(?:\.|$)', re.I)
BAD = (ValueError, TypeError, KeyError, AttributeError, IndexError, ArithmeticError,
       RecursionError, Refusal, OSError, csv.Error)


class Failure(Exception):
    """Only fixed codes, never data or filenames."""


def need(test, code='invalid_mapping'):
    if not test:
        raise Failure(code)


def file_path(value, extensions):
    path = explicit(value)
    need(path.suffix.lower() in extensions and not path.name.startswith('.'), 'file_type')
    for part in path.parts[1:]:
        relative(part)
        need(not PRIVATE.search(unicodedata.normalize('NFKC', part)), 'protected')
    return path


def content(path, mb):
    info = ordinary(path)
    need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= mb * 1024**2,
         'file_refused')
    return read(path, private=True)


def load_json(data, *, numeric=False):
    def reject(_):
        raise ValueError()
    return json.loads(data.decode('utf-8-sig'), object_pairs_hook=unique, parse_constant=reject,
                      parse_float=Decimal, parse_int=Decimal if numeric else int)


def number(value):
    if type(value) is int:
        value = Decimal(value)
    if isinstance(value, str):
        value = value.strip().replace('−', '-')
        need(DEC.fullmatch(value), 'not_numeric')
        value = Decimal(value)
    need(isinstance(value, Decimal) and value.is_finite() and len(value.as_tuple().digits) <= 80
         and abs(value.as_tuple().exponent) <= 64, 'not_numeric')
    return value


def single(matches, role):
    found = iter(matches)
    first = next(found, None)
    need(first is not None, role + '_missing')
    need(next(found, None) is None, role + '_ambiguous')
    return first


def row_number(records, where, field, role):
    need(isinstance(where, dict) and where and isinstance(field, str) and field
         and all(k and isinstance(v, str) for k, v in where.items()))
    need(isinstance(records, list) and all(isinstance(row, dict) for row in records),
         role + '_format')
    i, row = single(((i, row) for i, row in enumerate(records)
                     if all(k in row and isinstance(row[k], (str, Decimal))
                            and str(row[k]) == v for k, v in where.items())), role + '_row')
    need(field in row, role + '_column_missing')
    return i, row[field]


class Files:
    def __init__(self, grants):
        self.grants, self.cache = {}, {}
        self.budget = 64 * 1024**2
        for key, name in grants:
            need(ALIAS.fullmatch(key) and key not in self.grants, 'file_grant')
            self.grants[key] = name

    def path(self, key):
        need(isinstance(key, str) and key in self.grants, 'file_not_granted')
        return file_path(self.grants[key], FILE_TYPES)

    def get(self, key):
        path = self.path(key)
        if key not in self.cache:
            try:
                data = content(path, 16)
            except FileNotFoundError:
                raise Failure('file_missing') from None
            self.budget -= len(data)
            need(self.budget >= 0, 'input_limit')
            self.cache[key] = {'digest': sha256(data).hexdigest(), 'raw': data}
        return self.cache[key]

    def operand(self, spec):
        need(isinstance(spec, dict) and 'file' in spec and
             set(spec) <= {'file', 'where', 'field', 'path'})
        key = spec['file']
        ext = self.path(key).suffix.lower()
        need(ext in ('.csv', '.json'), 'file_type')
        record = self.get(key)
        if 'data' not in record:
            raw = record['raw']
            if ext == '.csv':
                stream = io.StringIO(raw.decode('utf-8-sig'), newline='')
                headers, rows = _table(csv.reader(stream, strict=True))
                record['data'] = [dict(zip(headers, row)) for row in rows]
            else:
                record['data'] = load_json(raw, numeric=True)
        data = record['data']
        route = spec.get('path', [])
        need(isinstance(route, list) and len(route) <= 32 and (ext == '.json' or 'path' not in spec))
        for step in route:
            if type(step) is int and step >= 0 and isinstance(data, list) and step < len(data):
                data = data[step]
            elif isinstance(step, str) and isinstance(data, dict) and step in data:
                data = data[step]
            else:
                raise Failure('source_path_missing')
        if 'where' in spec or 'field' in spec or ext == '.csv':
            _, data = row_number(data, spec.get('where'), spec.get('field'), 'source')
        return number(data)


def expected(spec, files):
    op, args, places = spec.get('op', 'value'), spec['args'], spec.get('places', 0)
    need(op in ('value', 'difference', 'ratio', 'percent', 'relative_percent'))
    need(type(places) is int and 0 <= places <= 12)
    need(isinstance(args, list) and len(args) == (1 if op == 'value' else 2))
    need('denominator' not in spec or op in ('ratio', 'percent', 'relative_percent'))
    unit = spec.get('unit', '')
    need(isinstance(unit, str) and len(unit) <= 32 and unit == unit.strip()
         and (not unit or not unit[0].isdigit()))
    need(op not in ('percent', 'relative_percent') or unit in ('%', '％'))
    with localcontext() as ctx:
        ctx.prec = 320
        value = files.operand(args[0])
        if len(args) == 2:
            right = args[1]
            divisor = (number(right['constant']) if isinstance(right, dict) and set(right) == {'constant'}
                       else files.operand(right))
            if op == 'difference':
                value -= divisor
            else:
                need(divisor != 0, 'zero_denominator')
                if 'denominator' in spec:
                    need(divisor == number(spec['denominator']), 'denominator_mismatch')
                if op == 'relative_percent':
                    value -= divisor
                value = value * (1 if op == 'ratio' else 100) / divisor
        result = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        return format(abs(result) if not result else result, 'f'), unit


def chapter(path, ordinal):
    md = build_scope.filter_text(content(path, 4).decode('utf-8-sig'))
    body, _ = split_source_notes(md)
    body = re.sub(r'<!--.*?-->', lambda m: '\n' * m[0].count('\n'), body, flags=re.S)
    need('<!--' not in body and '-->' not in body, 'source_format')
    raw = body.splitlines()
    lines = [''] * len(raw)
    for i, line in _visible_lines(raw):
        lines[i] = line
    where, sections = [], {}
    section = None
    for i, line in enumerate(lines):
        if line.startswith('# '):
            need(section is None and _number(line[2:]) == ordinal, 'chapter_number')
            section = ordinal
        elif line.startswith('#'):
            m = re.match(r'^(#{2,6})\s+([0-9.]+)\s+', line)
            need(m and section, 'section_number')
            section = m[2]
            need(SECTION.fullmatch(section) and section.startswith(ordinal + '.')
                 and len(m[1]) == section.count('.') + 1, 'section_number')
        else:
            where.append(section)
            if section and line and not line.startswith(('|', '![', '**表', '**图', '[^', '$')):
                # Neither code literals nor link targets are manuscript assertions.
                sections[section].append((i, re.sub(r'`[^`]*`|\]\([^)]*\)', '\x00', line)))
            continue
        need(section not in sections, 'section_ambiguous')
        sections[section] = []
        where.append(section)
    need(ordinal in sections, 'chapter_number')
    anchors = [(where[n-1], k, name.strip('{}'), n-1, panels)
               for n, k, name, _, panels in labels.definitions('\n'.join(lines)) if k in '图表']
    return path, lines, sections, anchors


def printed(spec, prose):
    text = spec['text']
    need(isinstance(text, str) and text.count('{value}') == 1 and 8 <= len(text) <= 512)
    before, after = text.split('{value}')
    need(before and after and before.strip() and after.strip() and
         not before[-1].isdigit() and not after[0].isdigit())
    # Literal delimiters only. The map never supplies a regular expression.
    hits = []
    for i, line in prose:
        pos = 0
        while (start := line.find(before, pos)) >= 0:
            pos = start + len(before)
            token = re.match(r'\s*[-+−]?[0-9]+(?:\.[0-9]+)?', line[pos:pos+128])
            if not token:
                continue
            end = line.find(after, pos + token.end(), pos + 128 + len(after))
            if end >= 0 and end - pos <= 128:
                # Reject spans crossing punctuation or another measurement before
                # resolving ambiguity. Never select by the requested unit or value.
                suffix = line[pos+token.end():end].strip()
                if suffix and (len(suffix)>32 or not re.fullmatch(
                        r'(?:[^\W\d_]|[°℃℉%％‰‱¥￥$²³⁰-⁹⁻⁺·⋅/()（） \t]|(?<=[a-zA-Z])[23]|\^[+−-]?[0-9]{1,2})+',
                        suffix)):
                    continue
                need(not hits, 'target_ambiguous')
                hits.append((i, line[pos:end].strip()))
    return single(hits, 'target')


def target(spec, context, target_line):
    path, lines, sections, anchors = context
    section = spec['section']
    need(section in sections, 'section_missing')
    if 'text' in spec:
        i, value = printed(spec, sections[section])
    else:
        column = 'figure' if 'figure' in spec else 'table'
        kind = '图' if column == 'figure' else '表'
        key = spec[column]
        need(isinstance(key, str) and key)
        i, panels = single(((i, p) for s, k, name, i, p in anchors
                            if s == section and k == kind and name == key), 'caption')
        target_line['anchor'] = i + 1
        if kind == '图':
            if panels:
                panel = spec.get('panel')
                need(type(panel) is int and 1 <= panel <= panels)
                i = i - panels + panel - 1
            else:
                need('panel' not in spec)
            match = re.fullmatch(r'!\[[^\]]+\]\(([^()]+)\)', lines[i])
            need(match, 'image_missing')
            value = match[1]
        else:
            headers, records = _md_table(lines, i)
            need(all(headers) and len(set(headers)) == len(headers) and
                 all(len(row) == len(headers) for row in records), 'table_format')
            idx, value = row_number([dict(zip(headers, row)) for row in records],
                                    spec['row'], spec['column'], 'target')
            i = next(n for n in range(i+1, len(lines)) if lines[n]) + 2 + idx
    target_line['line'] = i + 1
    return value

def check_one(spec, context, files, item):
    base = {'section'}
    if 'sha256' in spec:
        need(set(spec) <= base | {'file', 'figure', 'panel', 'sha256'} and 'file' in spec)
        need(re.fullmatch('[0-9a-f]{64}', spec['sha256']) is not None)
        if 'figure' in spec:
            item['kind'] = 'figure'
            address = target(spec, context, item)
            need(not re.search(r'[:\\?#%]', address) and not address.startswith('/'), 'image_address')
            # Never probe a manuscript link. Compare it lexically to the explicit grant.
            src = context[0].parent
            descend = False
            for part in address.split('/'):
                if part == '..':
                    need(not descend, 'image_address')
                    src = src.parent
                else:
                    descend = True
                    src /= relative(part)
            need(src == files.path(spec['file']), 'image_binding')
        else:
            need('panel' not in spec)
            item['kind'] = 'data'
        need(files.get(spec['file'])['digest'] == spec['sha256'], 'digest_mismatch')
        return
    base.update(('args', 'op', 'places', 'unit', 'denominator'))
    if 'table' in spec:
        item['kind'] = 'table'
        need(set(spec) <= base | {'table', 'column', 'row'} and {'row', 'column'} <= spec.keys())
    else:
        item['kind'] = 'text'
        need(set(spec) <= base | {'text'} and 'text' in spec)
    need('args' in spec)
    actual = target(spec, context, item)
    value, unit = expected(spec, files)
    match = re.fullmatch(r'([-+−]?[0-9]+(?:\.[0-9]+)?)\s*(.*)', actual)
    need(match, 'printed_format')
    need(match[2] == unit, 'unit_mismatch')
    need(match[1].replace('−', '-') == value, 'value_mismatch')


def run(options):
    selected = options.chapter
    need(0 < len(selected) <= 64 and len(set(selected)) == len(selected)
         and all(re.fullmatch('[1-9][0-9]{0,2}', n) for n in selected), 'chapter_selection')
    manifest = file_path(options.manifest, {'.json'})
    mapping = file_path(options.map, {'.json'})
    data = load_json(content(manifest, 2))
    doc = load_json(content(mapping, 2))
    need(isinstance(doc, dict) and set(doc) == {'version', 'checks'} and
         type(doc['version']) is int and doc['version'] == 1 and
         isinstance(doc['checks'], list) and 0 < len(doc['checks']) <= 1024)
    files = Files(options.file)
    chosen = files_for(build_scope.select(data), selected, False)
    need(data.get('source_link_base', 'source') == 'source', 'chapter_path')
    chapters = {}
    front = {str(row.get('file', '')).casefold() for row in data.get('front', {}).values()
             if isinstance(row, dict)}
    front.add(str(data.get('title', '')).casefold())
    for ordinal, rel in chosen.items():
        need(rel.parent.as_posix() in ('chapters', 'source/chapters')
             and not rel.name.startswith('.') and rel.as_posix().casefold() not in front, 'chapter_path')
        # Reject hidden aliases, even if also declared as a chapter.
        matching = [row for row in data['body'] if row.get('file', '').casefold() == rel.as_posix().casefold()]
        need(len(matching) == 1 and matching[0]['kind'] == 'chapter'
             and matching[0].get('enabled', True) is True, 'chapter_path')
        path = file_path(str(manifest.parent / rel), {'.md'})
        chapters[ordinal] = chapter(path, ordinal)
    details, passed, excluded, uncovered = [], set(), 0, []
    for index, spec in enumerate(doc['checks'], 1):
        item = {'index': index}
        details.append(item)
        try:
            need(isinstance(spec, dict) and isinstance(spec.get('section'), str)
                 and SECTION.fullmatch(spec['section']))
            sec = spec['section']
            ordinal = sec.split('.')[0]
            if ordinal not in chapters:
                item['status'] = 'out_of_scope'
                excluded += 1
                continue
            item['section'] = sec
            need(sec in chapters[ordinal][2], 'section_missing')
            check_one(spec, chapters[ordinal], files, item)
            item['status'] = 'pass'
            if item['kind'] != 'data':
                passed.add((sec, None))
                if 'anchor' in item:
                    passed.add((sec, item['anchor']))
        except Failure as exc:
            item['status'] = exc.args[0]
        except BAD:
            item['status'] = 'invalid_input'
    for _, _, sections, anchors in chapters.values():
        for sec in sections:
            if (sec, None) not in passed:
                uncovered.append({'section': sec, 'kind': 'section'})
        for sec, kind, _, i, _ in anchors:
            if (sec, i+1) not in passed:
                uncovered.append({'section': sec, 'kind': 'figure' if kind == '图' else 'table', 'line': i+1})
    count = sum(row['status'] == 'pass' for row in details)
    errors = len(details) - count - excluded
    return {'ok': bool(count and not errors), 'passed': count, 'errors': errors, 'excluded': excluded,
            'uncovered': uncovered, 'checks': details}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Failure('usage')


def main(argv=None):
    parser = Parser(description='按映射只读核对已授权章节与本地证据，不生成稿件', allow_abbrev=False)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--map', required=True)
    parser.add_argument('--chapter', action='append', required=True)
    parser.add_argument('--file', nargs=2, action='append', default=[], metavar=('ID', 'PATH'))
    parser.add_argument('--json', action='store_true')
    try:
        args = parser.parse_args(argv)
        result = run(args)
    except BAD + (Failure,) as exc:
        result = {'ok': False, 'error': exc.args[0] if isinstance(exc, Failure) else 'invalid_input'}
        print(json.dumps(result))
        return 2
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print('通过', result['passed'], '异常', result['errors'], '未选', result['excluded'],
              '未覆盖的节或图表', len(result['uncovered']))
        for row in result['checks']:
            print(row['index'], row.get('section', '-'), row.get('line', '-'), row['status'])
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
