"""Read a rectangular chart source as strings. Never open Excel or evaluate a formula."""
import csv
from io import TextIOWrapper
from pathlib import Path
import re
import stat
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
import zlib


_MIB = 1024 ** 2
_MAX_INPUT = 16 * _MIB
_MAX_EXPANDED = 32 * _MIB
_MAX_CELLS = 250000
_MAIN = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
_PKG = '{http://schemas.openxmlformats.org/package/2006/relationships}'
_NUMBER = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?')
_UNSAFE = ('macroenabled', 'macrosheet', 'vbaproject', 'vbadata', 'activex',
           'externallink', 'oleobject', 'embeddings/', 'connections.xml')


def _table(records):
    headers, rows = [], []
    for i, row in enumerate(records, 1):
        if not row or len(row) > 16384 or i * len(row) > _MAX_CELLS:
            raise ValueError(f'图表源第{i}行为空或数据量过大')
        for value in row:
            text = value.strip().lstrip('\ufeff').strip()
            if ('\x00' in value or len(value) > 32767 or
                    (text.startswith(('=', '@', '+', '-')) and not _NUMBER.fullmatch(text))):
                raise ValueError(f'图表源第{i}行含公式前缀、空字符或过长文本')
        if i == 1:
            headers = [value.strip() for value in row]
            if not all(headers) or len(set(headers)) != len(headers):
                raise ValueError('图表源表头不能为空或重复')
        elif len(row) != len(headers) or not any(value.strip() for value in row):
            raise ValueError(f'图表源第{i}行为空或列数与表头不符')
        else:
            rows.append(row)
    if not rows:
        raise ValueError('图表源至少需要表头和一行数据')
    return headers, rows


def _part(name, base=''):
    """Resolve OPC part names within the archive, never as filesystem paths."""
    if not name or any(c in name for c in '\\:%?#\0') or name.startswith('//'):
        raise ValueError('XLSX部件路径不合法或指向外部')
    parts = base.split('/') if base and not name.startswith('/') else []
    for token in name.removeprefix('/').split('/'):
        if token == '..' and parts:
            parts.pop()
        elif token in ('', '.', '..'):
            raise ValueError('XLSX部件路径越界或不规范')
        else:
            parts.append(token)
    return '/'.join(parts)


def _inspect_zip(book):
    names = set()
    size = 0
    if len(book.filelist) > 1024:
        raise ValueError('XLSX部件过多')
    for info in book.infolist():
        name = info.filename
        key = name.lower()
        size += info.file_size
        if (size > _MAX_EXPANDED or info.file_size > max(128 * 1024, info.compress_size * 200)
                or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED) or info.flag_bits & 1):
            raise ValueError('XLSX展开过大、压缩异常或含加密部件')
        path = name.removesuffix('/')
        if (info.orig_filename != name or _part(path) != path or key in names
                or stat.S_ISLNK(info.external_attr >> 16)):
            raise ValueError('XLSX含路径越界、重复部件或符号链接')
        if key.endswith('.bin') or any(token in key for token in _UNSAFE):
            raise ValueError('XLSX不可含宏、外链或嵌入对象')
        names.add(key)


class _Guard:
    """Scan non-selected XML, including hidden sheets, without building their trees."""
    def __init__(self, name, keep):
        self.tree = ET.TreeBuilder() if keep else None
        self.base = name.rpartition('/')[0].split('/_rels')[0] if '/' in name else ''
        if self.base == '_rels':
            self.base = ''
        self.count = 0

    def doctype(self, *args):
        raise ValueError('XLSX不允许DTD或实体声明')

    def start(self, tag, attrs):
        self.count += 1
        if self.count > 1000000:
            raise ValueError('XLSX部件节点过多')
        local = tag.rsplit('}', 1)[-1]
        if local in ('f', 'formula', 'formula1', 'formula2', 'definedName', 'calculatedColumnFormula',
                     'totalsRowFormula', 'externalReference', 'externalLink', 'oleObject',
                     'ddeLink', 'connection', 'control'):
            raise ValueError('XLSX只接受纯值，不可含公式、外链或活动对象')
        if local == 'Relationship':
            if attrs.get('TargetMode', 'Internal') != 'Internal':
                raise ValueError('XLSX不可含外链')
            _part(attrs.get('Target', ''), self.base)
        if local in ('Relationship', 'Default', 'Override'):
            kind = (attrs.get('ContentType', '') + attrs.get('Type', '')).lower()
            if any(token in kind for token in _UNSAFE):
                raise ValueError('XLSX不可含宏或外部数据')
        if self.tree is not None:
            self.tree.start(tag, attrs)

    def data(self, value):
        if self.tree is not None:
            self.tree.data(value)

    def end(self, tag):
        if self.tree is not None:
            self.tree.end(tag)

    def close(self):
        if self.tree is not None:
            return self.tree.close()


def _xml(book, name, keep=True):
    if name not in book.namelist():
        raise ValueError(f'XLSX缺少部件 {name}')
    parser = ET.XMLParser(target=_Guard(name, keep))
    with book.open(name) as stream:
        while chunk := stream.read(65536):
            parser.feed(chunk)
    return parser.close()


def _select(workbook, rels, sheet):
    if workbook.tag != _MAIN+'workbook' or rels.tag != _PKG+'Relationships':
        raise ValueError('XLSX工作簿格式不受支持')
    targets = {}
    strings = None
    for link in rels.findall(_PKG+'Relationship'):
        ident, kind = link.get('Id'), link.get('Type')
        if not ident or ident in targets:
            raise ValueError('工作簿关系标识缺失或重复')
        path = _part(link.get('Target'), 'xl')
        targets[ident] = (kind, path)
        if kind == _REL+'/sharedStrings':
            if strings is not None:
                raise ValueError('XLSX存在多份共享字符串表')
            strings = path
    selected = None
    seen = set()
    for node in workbook.findall(_MAIN+'sheets/'+_MAIN+'sheet'):
        name = node.get('name')
        if not name or name.casefold() in seen:
            raise ValueError('工作表名称缺失或重复')
        seen.add(name.casefold())
        kind, target = targets.get(node.get('{'+_REL+'}id'), (None, None))
        if kind == _REL+'/worksheet' and selected is None and (
                name == sheet or sheet is None and node.get('state', 'visible') == 'visible'):
            selected = target
    if selected is None:
        raise ValueError('找不到指定工作表或首个可见工作表')
    return selected, strings


def _string(node):
    if node is None:
        raise ValueError('XLSX缺少字符串内容')
    # Preserve rich text runs but not their phonetic annotations.
    return ''.join(t.text or '' for t in node.findall(_MAIN+'t') + node.findall(_MAIN+'r/'+_MAIN+'t'))


def _value(cell, shared):
    kind = cell.get('t', 'n')
    if kind == 'inlineStr':
        return _string(cell.find(_MAIN+'is'))
    raw = cell.findtext(_MAIN+'v') or ''
    if kind == 's':
        if not re.fullmatch('[0-9]{1,8}', raw) or int(raw) >= len(shared):
            raise ValueError('XLSX共享字符串编号越界')
        return shared[int(raw)]
    if (kind in ('str', 'd') or kind == 'n' and (not raw or _NUMBER.fullmatch(raw))
            or kind == 'b' and raw in ('0', '1')):
        return raw
    raise ValueError('XLSX含错误值或不支持的单元格类型')


def _records(worksheet, shared):
    data = worksheet.find(_MAIN+'sheetData')
    if worksheet.tag != _MAIN+'worksheet' or data is None:
        raise ValueError('XLSX工作表缺少数据区')
    for i, row in enumerate(data.findall(_MAIN+'row'), 1):
        if row.get('r', str(i)) != str(i):
            raise ValueError('XLSX数据须从第一行连续排列')
        values = []
        for j, cell in enumerate(row.findall(_MAIN+'c'), 1):
            if 'r' in cell.attrib:
                match = re.fullmatch(r'([A-Z]{1,3})([1-9][0-9]{0,6})', cell.get('r'))
                if not match or int(match[2]) != i:
                    raise ValueError('XLSX单元格坐标错误')
                col = 0
                for letter in match[1]:
                    col = col * 26 + ord(letter) - 64
                if col != j:
                    raise ValueError(f'XLSX第{i}行缺列或坐标重复')
            values.append(_value(cell, shared))
        yield values


def _xlsx(book, sheet):
    _inspect_zip(book)
    index, links = 'xl/workbook.xml', 'xl/_rels/workbook.xml.rels'
    page, strings = _select(_xml(book, index), _xml(book, links), sheet)
    for name in book.namelist():
        if name not in (index, links, page, strings) and name.lower().endswith(('.xml', '.rels')):
            _xml(book, name, keep=False)
    shared = []
    if strings:
        table = _xml(book, strings)
        if table.tag != _MAIN+'sst':
            raise ValueError('XLSX共享字符串表格式错误')
        shared = [_string(s) for s in table.findall(_MAIN+'si')]
    return _table(_records(_xml(book, page), shared))


def read_table(path, sheet=None):
    """Return (trimmed headers, rows of original strings) for UTF-8 CSV or XLSX."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size > _MAX_INPUT:
        raise ValueError('图表源不是普通文件或超过16 MiB')
    suffix = path.suffix.lower()
    try:
        with path.open('rb') as stream:
            if suffix == '.csv':
                if sheet is not None:
                    raise ValueError('CSV不支持指定工作表')
                with TextIOWrapper(stream, encoding='utf-8-sig', newline='') as src:
                    return _table(csv.reader(src, strict=True))
            if suffix == '.xlsx':
                with ZipFile(stream) as book:
                    return _xlsx(book, sheet)
    except (BadZipFile, ET.ParseError, csv.Error, UnicodeError, zlib.error, OSError,
            LookupError, EOFError, NotImplementedError) as exc:
        raise ValueError('图表源的编码、表格或压缩格式错误') from exc
    raise ValueError('图表源仅支持UTF-8 CSV或XLSX')
