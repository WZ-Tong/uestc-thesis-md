"""Build an editable category chart with a self-contained Data workbook.

Use assembled Markdown table references or explicit CSV/XLSX links. No values are inferred from artwork.
The caller owns the enclosing DOCX relationships and content-type declarations.
"""
from decimal import Decimal, ROUND_HALF_UP, localcontext
from io import BytesIO
import json
import re
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

CHART = 'http://schemas.openxmlformats.org/drawingml/2006/chart'
DRAW = 'http://schemas.openxmlformats.org/drawingml/2006/main'
SHEET = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PACKAGE = 'http://schemas.openxmlformats.org/package/2006/relationships'
TYPES = 'http://schemas.openxmlformats.org/package/2006/content-types'
MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
PALETTE = ('214568', '438E86', 'F1C578')
MONO = ('323232', '868686', 'D8D8D8')
LINE_MONO = ('202020', '5C5C5C', '999999')
LINE_PALETTE = ('214568', '177866', 'B35412')


def _label(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 255
            or re.search(r'[\x00-\x1f\ud800-\udfff\ufffe\uffff]', value)):
        raise ValueError('图表文字为空、过长或含非法字符')
    # Labels always use inlineStr. Only fixed cell references may enter formulas.
    if value.lstrip().startswith(('=', '+', '-', '@')):
        raise ValueError('图表文字不得以电子表格公式前缀开头')


def _check(spec):
    if (not isinstance(spec, dict)
            or set(spec) - {'style', 'kind'} != {'categories', 'series', 'axis_title', 'mode'}
            or spec.get('kind', 'column') not in ('column', 'bar', 'line')
            or spec['mode'] not in ('relative_percent', 'values')
            or spec.get('style', 'print') not in ('print', 'mono')):
        raise ValueError('图表字段或计算模式错误')
    cats, series = spec['categories'], spec['series']
    if (not isinstance(cats, list) or not 1 <= len(cats) <= 32000
            or not isinstance(series, list) or not 1 <= len(series) <= 255
            or len(cats) * len(series) > 100000):
        raise ValueError('图表类别或系列数量不合法')
    if spec['mode'] == 'relative_percent' and len(cats) < 2:
        raise ValueError('变化率图至少需要一行基准和一行比较数据')
    _label(spec['axis_title'])
    for name in cats:
        _label(name)
    for item in series:
        if not isinstance(item, dict) or set(item) != {'name', 'values'}:
            raise ValueError('图表系列字段错误')
        _label(item['name'])
        values = item['values']
        if not isinstance(values, list) or len(values) != len(cats):
            raise ValueError('图表各系列长度须与类别数相同')
        for n in values:
            if type(n) not in (int, float) or not (
                    n == 0 or 2.225073858507202e-308 <= abs(n) <= 9.99999999999999e307):
                raise ValueError('原值须为电子表格可表示的有限数值')
        if spec['mode'] == 'relative_percent' and values[0] == 0:
            raise ValueError('系列首值不可为零')


def _object(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('图表描述含重复字段')
    return dict(pairs)


# Only assembled captions are accepted here. Stable keys are resolved upstream.
_NUMBER = r'(?:[1-9][0-9]*|[A-Z])-[1-9][0-9]*'
_IMAGE = re.compile(r'!\[图(' + _NUMBER + r')\s+([^\]]+)\]\(([^()\s]+)\)')
_TABLE = re.compile(r'\*\*(表' + _NUMBER + r')\s+[^*|]+\*\*')
_MARKER = re.compile(r'<!--\s*图表[：:]\s*(.*?)\s*-->')
_DECIMAL = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?')


def _visible_lines(lines):
    fence = None
    for i, raw in enumerate(lines):
        text = raw.strip()
        if fence:
            if re.fullmatch(re.escape(fence[0]) + '{' + str(len(fence)) + ',}', text):
                fence = None
        elif opening := re.match(r'^ {0,3}(\x60{3,}|~{3,})', raw):
            fence = opening[1]
        else:
            yield i, text


def strip_chart_markers(md):
    """Remove only standalone chart comments, preserving line endings and code."""
    lines = md.splitlines(keepends=True)
    for i, text in _visible_lines(lines):
        if _MARKER.fullmatch(text):
            lines[i] = ''
    return ''.join(lines)


def _options(text, addr):
    try:
        config = json.loads(text, object_pairs_hook=_object)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('图表标记不是合法的JSON') from exc
    keys = {'category', 'series', 'axis_title', 'mode', 'style'}
    if not isinstance(config, dict):
        raise ValueError('图表标记须为JSON对象')
    if 'kind' in config:
        keys.add('kind')
        if config['kind'] not in ('column', 'bar', 'line'):
            raise ValueError('只支持簇状柱形图、水平簇状条形图和带标记的折线图')
    if 'table' in config:
        keys.add('table')
        if (not isinstance(config['table'], str)
                or not re.fullmatch('表' + _NUMBER, config['table'])
                or not addr.lower().endswith('.svg')):
            raise ValueError('稿内表须指定已装配的表号并紧接SVG单图')
    elif addr.lower().endswith('.xlsx') and 'sheet' in config:
        keys.add('sheet')
        if not isinstance(config['sheet'], str) or not config['sheet'].strip():
            raise ValueError('工作表名须为非空字符串')
    elif not addr.lower().endswith(('.csv', '.xlsx')):
        raise ValueError('未指定稿内表时图表地址须为CSV或XLSX')
    if (set(config) != keys or config['style'] not in ('print', 'mono')
            or config['mode'] not in ('values', 'relative_percent')
            or not isinstance(config['series'], list) or not 1 <= len(config['series']) <= 255):
        raise ValueError('图表标记字段、样式、模式或系列数量错误')
    _label(config['axis_title'])
    columns = [config['category'], *config['series']]
    for name in columns:
        _label(name)
        if name != name.strip():
            raise ValueError('图表列名含首尾空白')
    if len(set(columns)) != len(columns):
        raise ValueError('图表类别和系列列名不能重复')
    return config


def _md_table(lines, start):
    pos = start + 1
    while pos < len(lines) and not lines[pos].strip():
        pos += 1
    data = []
    while pos < len(lines) and lines[pos].strip().startswith('|'):
        row = lines[pos].strip()
        if not row.endswith('|'):
            raise ValueError('稿内表格行未以竖线结尾')
        data.append([v.strip() for v in row[1:-1].split('|')])
        pos += 1
    if (len(data) < 3 or len(data[0]) != len(data[1])
            or any(not re.fullmatch(r':?-{2,}:?', v) for v in data[1])):
        raise ValueError('图表引用的原生表格缺表头、分隔行或数据')
    return data[0], data[2:]


def _numeric(text):
    literal = text.strip().replace('−', '-')
    if len(literal) > 128 or not _DECIMAL.fullmatch(literal):
        raise ValueError('图表原值应为非空数值')
    if re.fullmatch(r'[+-]?[0-9]+', literal):
        return int(literal)
    n = float(literal)
    if n == 0 and any(c in '123456789' for c in re.split('[Ee]', literal)[0]):
        raise ValueError('图表原值超出数值范围')
    return n


def _from_table(config, headers, rows):
    headers = [s.strip() for s in headers]
    if not headers or not all(headers) or len(headers) != len(set(headers)):
        raise ValueError('图表数据表头为空或有重名列')
    if not rows or any(len(row) != len(headers) for row in rows):
        raise ValueError('图表数据为空或列数不一致')
    for col in [config['category'], *config['series']]:
        if col not in headers:
            raise ValueError('图表数据缺列 ' + col)
    idx = headers.index(config['category'])
    cats = [row[idx].strip() for row in rows]
    if len(set(cats)) != len(cats):
        raise ValueError('图表数据类别重复')
    spec = {key: config[key] for key in ('axis_title', 'mode', 'style')}
    spec.update(categories=cats, series=[], kind=config.get('kind', 'column'))
    for name in config['series']:
        idx = headers.index(name)
        spec['series'].append({'name': name, 'values': [_numeric(row[idx]) for row in rows]})
    _check(spec)
    return spec


def chart_specs(md, base=None):
    """Read chart requests from assembled Markdown, without guessing from an SVG.

    With no image directory, external data links are checked lexically and their
    entries have value None. An embedding build must supply the document folder.
    """
    lines = md.splitlines()
    tables, markers, figures = {}, [], set()
    for i, text in _visible_lines(lines):
        if table := _TABLE.fullmatch(text):
            tables.setdefault(table[1], []).append(i)
        if re.fullmatch(r'!\[[^\]]+\]\([^()]*\.(?:csv|xlsx)\)', text, re.I):
            if not markers or markers[-1][0] != i-1 or not _IMAGE.fullmatch(text):
                raise ValueError(f'第{i+1}行数据文件只允许用于有图表标记的单图')
        if image := _IMAGE.fullmatch(text):
            if image[1] in figures:
                raise ValueError('重复图号 ' + image[1])
            figures.add(image[1])
        if not re.match(r'<!--\s*图表', text):
            continue
        mark = _MARKER.fullmatch(text)
        target = _IMAGE.fullmatch(lines[i+1].strip()) if i+1 < len(lines) else None
        if not mark or not target or not target[2].strip():
            raise ValueError(f'第{i+1}行图表标记不完整或未紧接非空单图')
        markers.append((i, mark[1], target[1], target[3]))
    results = {}
    for i, data, number, address in markers:
        try:
            cfg = _options(data, address)
            if 'table' in cfg:
                positions = tables.get(cfg['table'], [])
                if len(positions) != 1:
                    raise ValueError('找不到唯一的稿内表 ' + cfg['table'])
                headers, rows = _md_table(lines, positions[0])
            else:
                from word_media import image_path
                path = image_path(base, address)
                if base is None:
                    results[number] = None
                    continue
                if path is None:
                    raise ValueError('图表数据文件不存在 ' + address)
                from chart_data import read_table
                headers, rows = read_table(path, sheet=cfg.get('sheet'))
            results[number] = _from_table(cfg, headers, rows)
        except ValueError as exc:
            raise ValueError(f'第{i+1}行图{number}：{exc}') from exc
    return results


def _percentages(values):
    with localcontext() as ctx:
        ctx.prec = 350
        base = Decimal(str(values[0]))
        result = []
        for value in values:
            n = Decimal(100) * (Decimal(str(value)) / base - 1)
            if abs(n) > Decimal('9.99999999999999e307'):
                raise ValueError('变化率超出电子表格的数值范围')
            q = n.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            result.append(str(q) if q else '0.00')
        return result


def _column(n):
    name = ''
    while n:
        n, i = divmod(n - 1, 26)
        name = chr(65 + i) + name
    return name


def _xml(s):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + s).encode('utf-8')


def _rels(*pairs):
    items = ''.join(f'<Relationship Id="rId{i}" Type="{REL}/{kind}" Target="{path}"/>'
                    for i, (kind, path) in enumerate(pairs, 1))
    return _xml(f'<Relationships xmlns="{PACKAGE}">{items}</Relationships>')


def _string_cell(ref, value):
    return (f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">'
            f'{escape(value)}</t></is></c>')


def _worksheet(spec, rates):
    series = spec['series']
    n = len(series)
    names = [s['name'] for s in series]
    headers = ['类别'] + names + [name + '（变化率 %）' for name in names[:len(rates)]]
    cells = ''.join(_string_cell(_column(i) + '1', name) for i, name in enumerate(headers, 1))
    rows = [f'<row r="1">{cells}</row>']
    for r, cat in enumerate(spec['categories'], 2):
        cells = [_string_cell(f'A{r}', cat)]
        for i, item in enumerate(series, 2):
            cells.append(f'<c r="{_column(i)}{r}"><v>{item["values"][r-2]}</v></c>')
        for i, rate in enumerate(rates, 2):
            col = _column(i)
            formula = f'ROUND(100*({col}{r}/${col}$2-1),2)'
            cells.append(f'<c r="{_column(n+i)}{r}" s="1"><f>{formula}</f>'
                         f'<v>{rate[r-2]}</v></c>')
        rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    end = _column(len(headers))
    return _xml(f'<worksheet xmlns="{SHEET}"><dimension ref="A1:{end}{len(rows)}"/>'
                f'<cols><col min="1" max="{len(headers)}" width="25" customWidth="1"/></cols>'
                f'<sheetData>{"".join(rows)}</sheetData></worksheet>')


def _workbook(spec, rates):
    parts = {
        '[Content_Types].xml': _xml(
            f'<Types xmlns="{TYPES}">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{MIME}sheet.main+xml"/>'
            f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{MIME}worksheet+xml"/>'
            f'<Override PartName="/xl/styles.xml" ContentType="{MIME}styles+xml"/></Types>'),
        '_rels/.rels': _rels(('officeDocument', 'xl/workbook.xml')),
        'xl/workbook.xml': _xml(
            f'<workbook xmlns="{SHEET}" xmlns:r="{REL}"><sheets>'
            '<sheet name="Data" sheetId="1" r:id="rId1"/></sheets>'
            '<calcPr calcId="191029" calcMode="auto" fullCalcOnLoad="1"/></workbook>'),
        'xl/_rels/workbook.xml.rels': _rels(
            ('worksheet', 'worksheets/sheet1.xml'), ('styles', 'styles.xml')),
        'xl/styles.xml': _xml(
            f'<styleSheet xmlns="{SHEET}">'
            '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="2" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'),
        'xl/worksheets/sheet1.xml': _worksheet(spec, rates),
    }
    out = BytesIO()
    with ZipFile(out, 'w') as z:
        for key, data in parts.items():
            info = ZipInfo(key, (1980, 1, 1, 0, 0, 0))
            info.create_system = 0
            z.writestr(info, data, compress_type=ZIP_DEFLATED)
    return out.getvalue()


def _reference(kind, formula, values, fmt_code='0.00'):
    fmt = f'<c:formatCode>{fmt_code}</c:formatCode>' if kind == 'num' else ''
    points = ''.join(f'<c:pt idx="{i}"><c:v>{escape(s)}</c:v></c:pt>'
                     for i, s in enumerate(values))
    return (f'<c:{kind}Ref><c:f>{formula}</c:f><c:{kind}Cache>{fmt}'
            f'<c:ptCount val="{len(values)}"/>{points}</c:{kind}Cache></c:{kind}Ref>')


def _line_style(index, color):
    # Marker geometry and dash patterns keep the series distinct in grayscale.
    marker, dash = (('circle', 'solid'), ('square', 'dash'), ('triangle', 'sysDot'))[index % 3]
    fill = f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
    return (f'<c:spPr><a:ln w="22225">{fill}<a:prstDash val="{dash}"/></a:ln></c:spPr>'
            f'<c:marker><c:symbol val="{marker}"/><c:size val="6"/><c:spPr>{fill}'
            '<a:ln w="7620"><a:solidFill><a:srgbClr val="252525"/></a:solidFill></a:ln>'
            '</c:spPr></c:marker>')


def _series(index, item, cats, rates, palette, kind):
    # Keep row 2 in the workbook for every formula, but omit the baseline category.
    skip = 1 if rates else 0

    def ref(letter):
        return f'Data!${letter}${2+skip}:${letter}${len(cats)+1}'
    name = _reference('str', f'Data!${_column(index+2)}$1', [item['name']])
    categories = _reference('str', ref('A'), cats[skip:])
    col = _column(index + 2 + len(rates))
    values = rates[index][skip:] if rates else [str(n) for n in item['values']]
    nums = _reference('num', ref(col), values, '0.00' if rates else 'General')
    color = palette[index % len(palette)]
    if kind == 'line':
        style = _line_style(index, color)
        smooth = '<c:smooth val="0"/>'
    else:
        style = (f'<c:spPr><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
                 '<a:ln w="7620"><a:solidFill><a:srgbClr val="253747"/></a:solidFill></a:ln></c:spPr>'
                 '<c:invertIfNegative val="0"/>')
        smooth = ''
    return (f'<c:ser><c:idx val="{index}"/><c:order val="{index}"/><c:tx>{name}</c:tx>'
            f'{style}<c:cat>{categories}</c:cat><c:val>{nums}</c:val>{smooth}</c:ser>')


def _plot(kind, series):
    axis_ids = '<c:axId val="1"/><c:axId val="2"/>'
    if kind == 'line':
        return ('<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>'
                f'{series}<c:marker val="1"/><c:smooth val="0"/>{axis_ids}</c:lineChart>')
    direction = 'bar' if kind == 'bar' else 'col'
    return (f'<c:barChart><c:barDir val="{direction}"/><c:grouping val="clustered"/>'
            f'<c:varyColors val="0"/>{series}<c:gapWidth val="90"/><c:overlap val="0"/>'
            f'{axis_ids}</c:barChart>')


def _chart(spec, rates):
    kind = spec.get('kind', 'column')
    palette = MONO if spec.get('style') == 'mono' else PALETTE
    if kind == 'line':
        palette = LINE_MONO if spec.get('style') == 'mono' else LINE_PALETTE
    series = ''.join(_series(i, item, spec['categories'], rates, palette, kind)
                     for i, item in enumerate(spec['series']))
    # A reversed category axis puts the first horizontal group at the top.
    if kind == 'bar':
        cat_pos, val_pos, rotation, orient, crossing = 'l', 'b', 0, 'maxMin', 'max'
    else:
        cat_pos, val_pos, rotation, orient, crossing = 'b', 'l', -5400000, 'minMax', 'autoZero'
    between = 'midCat' if kind == 'line' and len(spec['categories']) - bool(rates) > 1 else 'between'
    title = escape(spec['axis_title'])
    axis_format = '0.##' if rates else 'General'
    return _xml(
        f'<c:chartSpace xmlns:c="{CHART}" xmlns:a="{DRAW}" xmlns:r="{REL}">'
        '<c:lang val="zh-CN"/><c:chart><c:autoTitleDeleted val="1"/>'
        f'<c:plotArea><c:layout/>{_plot(kind, series)}'
        f'<c:catAx><c:axId val="1"/><c:scaling><c:orientation val="{orient}"/></c:scaling>'
        f'<c:delete val="0"/><c:axPos val="{cat_pos}"/><c:majorTickMark val="none"/>'
        '<c:minorTickMark val="none"/><c:tickLblPos val="low"/>'
        '<c:crossAx val="2"/><c:crosses val="autoZero"/><c:auto val="1"/>'
        '<c:lblAlgn val="ctr"/><c:lblOffset val="100"/></c:catAx>'
        '<c:valAx><c:axId val="2"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
        f'<c:delete val="0"/><c:axPos val="{val_pos}"/><c:majorGridlines/>'
        f'<c:title><c:tx><c:rich><a:bodyPr rot="{rotation}"/><a:lstStyle/><a:p>'
        f'<a:r><a:rPr lang="zh-CN" sz="1000"/><a:t>{title}</a:t></a:r></a:p></c:rich>'
        '</c:tx><c:overlay val="0"/></c:title>'
        f'<c:numFmt formatCode="{axis_format}" sourceLinked="0"/><c:majorTickMark val="none"/>'
        '<c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
        f'<c:crossAx val="1"/><c:crosses val="{crossing}"/><c:crossBetween val="{between}"/>'
        '</c:valAx></c:plotArea><c:legend><c:legendPos val="b"/><c:overlay val="0"/></c:legend>'
        '<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart>'
        '<c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData></c:chartSpace>')


def zero_warnings(spec):
    """Report only one-based visible positions, never labels or underlying values."""
    _check(spec)
    data = [item['values'] for item in spec['series']]
    if spec['mode'] == 'relative_percent':
        # Use exactly the cached two-decimal results, excluding the reference row.
        data = [[Decimal(p) for p in _percentages(values)[1:]] for values in data]
    return ([dict(kind='category', index=i) for i, row in enumerate(zip(*data), 1) if not any(row)]
            + [dict(kind='series', index=i) for i, col in enumerate(data, 1) if not any(col)])


def chart_parts(spec, ident):
    """Return the three OPC parts. All embedded targets use package-relative paths."""
    if type(ident) is not int or ident < 1:
        raise ValueError('图表编号须为正整数')
    _check(spec)
    rates = []
    if spec['mode'] == 'relative_percent':
        rates = [_percentages(item['values']) for item in spec['series']]
    return {
        f'word/charts/chart{ident}.xml': _chart(spec, rates),
        f'word/charts/_rels/chart{ident}.xml.rels': _rels(
            ('package', f'../embeddings/data{ident}.xlsx')),
        f'word/embeddings/data{ident}.xlsx': _workbook(spec, rates),
    }
