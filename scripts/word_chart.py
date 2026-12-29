"""Build an editable Word chart with a self-contained Data workbook.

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
PALETTE = ('287CD8', 'F26A59', 'F8CB43')
_ACCENTS = ('6BD692', '653F77', 'CBEAF4')
_AREA_PALETTE = (PALETTE[0], PALETTE[2], 'F76E5C')
_AREA_ALPHA = 67000
MONO = ('323232', '868686', 'D8D8D8')
LINE_MONO = ('202020', '5C5C5C', '999999')
LINE_PALETTE = ('2278D7', 'EA5D4B', 'DBA512')
# Reproduce archived native charts without sampling any of their rendered colors.
_OLD_FILL = ('214568', '438E86', 'F1C578')
_OLD_LINE = ('214568', '177866', 'C28413')
_OLD_ACCENTS = ('A885C4', 'A84A23', 'DCE7EC')


SECTORS = ('pie', 'doughnut')
STACKED = ('stacked_column', 'stacked_bar')
RAW_ONLY = STACKED + SECTORS + ('scatter',)
KINDS = ('column', 'bar', 'line', 'area') + RAW_ONLY
GRID = ('<c:majorGridlines><c:spPr><a:ln w="6350">'
        '<a:solidFill><a:srgbClr val="D7DDE2"/></a:solidFill>'
        '<a:prstDash val="solid"/></a:ln></c:spPr></c:majorGridlines>')
NO_BORDER = '<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln><a:effectLst/></c:spPr>'


def palette(kind, style):
    """Return shape colors in series order, or category order for sectors."""
    if kind in ('line', 'scatter'):
        colors = LINE_MONO if style == 'mono' else LINE_PALETTE
    elif kind == 'area' and style == 'print':
        # Put the lightest color second so it stays visible over the blue.
        colors = _AREA_PALETTE
    else:
        colors = MONO if style == 'mono' else PALETTE
    return colors + (('595959', 'B8B8B8', '111111') if style == 'mono'
                     else _ACCENTS)


# The extension stores only author-selected appearance options, never data.
_OPTS = 'urn:uestc-thesis-md:chart-appearance:v1'
_GUID = '{228A10E0-32DF-4D9A-BCC3-8E8ED2B4DEA2}'
_MARKED = ('line', 'scatter')
_PATTERNS = ('ltUpDiag', 'pct20', 'diagCross', 'horz', 'vert', 'smGrid',
             'ltDnDiag', 'lgCheck', 'pct40', 'dotGrid', 'cross', 'wdUpDiag',
             'smCheck', 'dashVert', 'dashHorz', 'openDmnd', 'lgGrid', 'pct10',
             'dashDnDiag', 'dashUpDiag', 'wdDnDiag', 'wave', 'zigZag', 'pct50')
_MARKS = (('circle', 'solid'), ('square', 'dash'), ('triangle', 'sysDot'),
          ('diamond', 'dashDot'), ('star', 'lgDash'), ('x', 'dot'),
          ('plus', 'lgDashDot'), ('dash', 'sysDash'), ('dot', 'sysDashDot'))


def _patterned(options, kind):
    return options.get('patterns', options.get('style') == 'mono' and kind not in _MARKED)


def _appearance(options, kind, count):
    """Validate both the source options and the copy embedded in chartSpace."""
    style = options.get('style', 'print')
    if style not in ('print', 'mono'):
        raise ValueError('未知图表样式')
    result = {'style': style}
    if 'patterns' in options:
        result['patterns'] = opts = options['patterns']
        if type(opts) is not bool or (opts and kind in _MARKED):
            raise ValueError('纹理开关须为布尔值，折线和散点图不使用填充纹理')
        if not opts and style == 'mono' and kind not in _MARKED:
            raise ValueError('黑白填充图须保留纹理')
    if count and _patterned(options, kind) and count > len(_PATTERNS):
        raise ValueError('分类或系列过多，无法分配互异纹理')
    if count and style == 'mono' and kind in _MARKED and count > len(_MARKS):
        raise ValueError('黑白系列过多，无法分配互异标记')
    if 'colors' in options:
        colors = options['colors']
        if (not isinstance(colors, list) or not colors or (count and len(colors) != count)
                or any(not isinstance(c, str) or not re.fullmatch('#[0-9a-fA-F]{6}', c) for c in colors)):
            raise ValueError('colors须按系列或扇区逐一给出#RRGGBB颜色')
        normalized = [c.upper() for c in colors]
        if len(set(normalized)) != len(colors):
            raise ValueError('图表指定颜色不得重复')
        if style == 'mono' and any(c[1:3] != c[3:5] or c[1:3] != c[5:] for c in normalized):
            raise ValueError('黑白样式只接受灰阶颜色')
        result['colors'] = normalized
    return result


def _extension(spec, legacy):
    # The first exporter had no palette attribute. Only auto-colored print
    # charts change. User palettes and monochrome charts keep identical XML.
    default_color = spec.get('style', 'print') == 'print' and 'colors' not in spec
    version = ' palette="2"' if default_color and not legacy else ''
    options = json.dumps(_appearance(spec, spec.get('kind', 'column'), None),
                         sort_keys=True, separators=(',', ':'))
    return (f'<c:extLst><c:ext uri="{_GUID}"><wc:appearance xmlns:wc="{_OPTS}"{version}>'
            f'{options}</wc:appearance></c:ext></c:extLst>')


def read_options(plot):
    """Read the sole appearance declaration and bind it to the plot cardinality."""
    c = '{' + CHART + '}'
    ext = plot.findall(c+'extLst/'+c+'ext')
    if (len(plot.findall(c+'extLst')) != 1 or len(ext) != 1 or len(ext[0]) != 1
            or ext[0].get('uri') != _GUID or ext[0][0].tag != '{'+_OPTS+'}appearance'
            or len(ext[0][0]) or ext[0][0].attrib not in ({}, {'palette': '2'})):
        raise ValueError('缺少唯一的图表样式声明')
    try:
        options = json.loads(ext[0][0].text or '', object_pairs_hook=_object)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('图表样式声明无法解析') from exc
    if (not isinstance(options, dict) or 'style' not in options
            or set(options) - {'style', 'colors', 'patterns'}):
        raise ValueError('图表样式声明字段错误')
    if ext[0][0].attrib and (options['style'] != 'print' or 'colors' in options):
        raise ValueError('只有默认彩色图表可声明色板版本')
    area = plot.find(c+'chart/'+c+'plotArea')
    graphs = [] if area is None else [el for el in area if el.tag.endswith('Chart')]
    if len(graphs) != 1:
        raise ValueError('图表绘图区缺失或混用图表类型')
    kind = graphs[0].tag.removeprefix(c).removesuffix('Chart')
    series = graphs[0].findall(c+'ser')
    if not series:
        raise ValueError('图表系列为空')
    count = len(series[0].findall(c+'dPt')) if kind in SECTORS else len(series)
    if not count:
        raise ValueError('图表样式对应的扇区为空')
    return _appearance(options, kind, count)


def _colors(spec, legacy=False):
    kind = spec.get('kind', 'column')
    count = len(spec['categories']) if kind in SECTORS else len(spec['series'])
    if 'colors' in spec:
        return tuple(c[1:].upper() for c in spec['colors'])
    if spec.get('style') == 'mono' and kind not in _MARKED:
        # Dark hatch foreground on white paper. Pattern identity carries the key.
        return tuple(f'{32 + 2*i:02X}' * 3 for i in range(count))
    if legacy and spec.get('style', 'print') == 'print':
        defaults = (_OLD_LINE if kind in _MARKED else _OLD_FILL) + _OLD_ACCENTS
    else:
        defaults = palette(kind, spec.get('style', 'print'))
    colors = list(defaults[:count])
    if len(colors) < count:
        if spec.get('style') == 'mono':
            colors.extend(('484848', '747474', 'A6A6A6')[:count-len(colors)])
        else:
            # Each channel lies between 36 and 195. Two independent high and
            # low digits keep extended palettes distinct without cycling.
            used = set(colors)
            i = 0
            while len(colors) < count:
                n = (i * 15485863) % (160 ** 3)
                extra = ''.join(f'{36 + (n // d) % 160:02X}' for d in (1, 160, 25600))
                i += 1
                if extra not in used:
                    colors.append(extra)
                    used.add(extra)
    return tuple(colors)


def _area_alpha(spec, legacy=False):
    if spec.get('kind') != 'area' or _patterned(spec, 'area'):
        return 100000
    return 49000 if legacy or 'colors' in spec else _AREA_ALPHA


def color_warnings(spec):
    """Check foreground luminance (0 is paper). Report positions only.

    Compare background and adjacent colors, then other pairs. Stop after
    32 examples to bound diagnostics even for very large sector lists.
    """
    _check(spec)
    kind = spec.get('kind', 'column')
    opacity = _area_alpha(spec) / 100000
    gray = [255]
    layers = [255]
    for color in _colors(spec):
        rgb = bytes.fromhex(color)
        y = sum(a*b for a, b in zip(rgb, (0.299, 0.587, 0.114)))
        gray.append(round(255 + opacity*(y-255)))
        if opacity < 1:
            layers.append(layers[-1] + opacity*(y-layers[-1]))
    warnings = []
    # Check the white paper first. For solid colors, keep the most recent
    # position at each gray level, favoring neighbors over distant pairs.
    recent = {}
    compare_pairs = not _patterned(spec, kind)
    for j, shade in enumerate(gray[1:], 1):
        if 255 - shade < 25:
            warnings.append(dict(first=0, second=j, gap=255-shade))
        if compare_pairs:
            neighbors = [recent[v] for v in range(max(0, shade-24), min(256, shade+25)) if v in recent]
            for i in sorted(neighbors, reverse=True):
                if len(warnings) == 32:
                    break
                warnings.append(dict(first=i, second=j, gap=abs(gray[i]-shade)))
            recent[shade] = j
            # Compare adjacent outlines of overlapping translucent areas too.
            if opacity < 1 and j > 1 and len(warnings) < 32:
                gap = abs(round(layers[j])-round(layers[j-1]))
                if gap < 25 and abs(gray[j]-gray[j-1]) >= 25:
                    warnings.append(dict(first=j-1, second=j, gap=gap))
        if len(warnings) == 32:
            break
    return warnings


def _label(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 255
            or re.search(r'[\x00-\x1f\ud800-\udfff\ufffe\uffff]', value)):
        raise ValueError('图表文字为空、过长或含非法字符')
    # Labels always use inlineStr. Only fixed cell references may enter formulas.
    if value.lstrip().startswith(('=', '+', '-', '@')):
        raise ValueError('图表文字不得以电子表格公式前缀开头')


def _array_check(kind, mode, count):
    if kind in RAW_ONLY and mode != 'values':
        raise ValueError('堆积图、饼图、圆环图和散点图只允许原值模式')
    if kind in SECTORS and count != 1:
        raise ValueError('饼图和圆环图只允许一个系列')


def _number(n):
    if type(n) not in (int, float) or not (
            n == 0 or 2.225073858507202e-308 <= abs(n) <= 9.99999999999999e307):
        raise ValueError('原值须为电子表格可表示的有限数值')


def _check(spec):
    if not isinstance(spec, dict):
        raise ValueError('图表配置须为字典')
    kind = spec.get('kind', 'column')
    keys = {'categories', 'series', 'axis_title', 'mode'}
    if kind == 'scatter':
        keys.add('x_title')
    if (set(spec) - {'style', 'kind', 'colors', 'patterns'} != keys or kind not in KINDS
            or spec['mode'] not in ('relative_percent', 'values')
            or spec.get('style', 'print') not in ('print', 'mono')):
        raise ValueError('图表字段或计算模式错误')
    cats, series = spec['categories'], spec['series']
    if (not isinstance(cats, list) or not 1 <= len(cats) <= 32000
            or not isinstance(series, list) or not 1 <= len(series) <= 255
            or len(cats) * len(series) > 100000):
        raise ValueError('图表类别或系列数量不合法')
    _array_check(kind, spec['mode'], len(series))
    _appearance(spec, kind, len(cats) if kind in SECTORS else len(series))
    if spec['mode'] == 'relative_percent' and len(cats) < 2:
        raise ValueError('变化率图至少需要一行基准和一行比较数据')
    _label(spec['axis_title'])
    if kind == 'scatter':
        _label(spec['x_title'])
        for literal in cats:
            if not isinstance(literal, str) or not _DECIMAL.fullmatch(literal):
                raise ValueError('散点图横坐标须为数值')
            _number(_numeric(literal))
    else:
        for name in cats:
            _label(name)
        if len(set(cats)) != len(cats):
            raise ValueError('图表数据类别重复')
    for item in series:
        if not isinstance(item, dict) or set(item) != {'name', 'values'}:
            raise ValueError('图表系列字段错误')
        _label(item['name'])
        values = item['values']
        if not isinstance(values, list) or len(values) != len(cats):
            raise ValueError('图表各系列长度须与类别数相同')
        for n in values:
            _number(n)
            if kind in SECTORS + STACKED and n < 0:
                raise ValueError('堆积图、饼图和圆环图须用非负原值')
        if kind in SECTORS and not any(values):
            raise ValueError('饼图和圆环图的数值总和必须为正')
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
    config.setdefault('style', 'print')
    keys.update(set(config).intersection({'colors', 'patterns'}))
    if 'kind' in config:
        keys.add('kind')
        if config['kind'] not in KINDS:
            raise ValueError('不支持的图表类型')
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
    _array_check(config.get('kind', 'column'), config['mode'], len(config['series']))
    kind = config.get('kind', 'column')
    _appearance(config, kind, None if kind in SECTORS else len(config['series']))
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
    spec = {key: config[key] for key in ('axis_title', 'mode', 'style')}
    spec.update(categories=cats, series=[], kind=config.get('kind', 'column'))
    count = len(cats) if spec['kind'] in SECTORS else len(config['series'])
    spec.update(_appearance(config, spec['kind'], count))
    if spec['kind'] == 'scatter':
        spec.update(x_title=config['category'], categories=[str(_numeric(x)) for x in cats])
    for name in config['series']:
        idx = headers.index(name)
        spec['series'].append({'name': name, 'values': [_numeric(row[idx]) for row in rows]})
    _check(spec)
    return spec


def _apply_chart_style(options, chart_style, count):
    """Switch only after validating the original source, including sector count."""
    if chart_style != 'auto' and chart_style != options['style']:
        options['style'] = chart_style
        options.pop('colors', None)
        options.pop('patterns', None)
        _appearance(options, options.get('kind', 'column'), count)


def chart_specs(md, base=None, *, chart_style='auto'):
    """Read chart requests from assembled Markdown, without guessing from an SVG.

    With no image directory, external data links are checked lexically and their
    entries have value None. An embedding build must supply the document folder.
    """
    if chart_style not in ('auto', 'print', 'mono'):
        raise ValueError('chart_style 须为 auto、print 或 mono')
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
                    count = None if cfg.get('kind') in SECTORS else len(cfg['series'])
                    _apply_chart_style(cfg, chart_style, count)
                    results[number] = None
                    continue
                if path is None:
                    raise ValueError('图表数据文件不存在 ' + address)
                from chart_data import read_table
                headers, rows = read_table(path, sheet=cfg.get('sheet'))
            spec = _from_table(cfg, headers, rows)
            count = len(spec['categories']) if spec['kind'] in SECTORS else len(spec['series'])
            _apply_chart_style(spec, chart_style, count)
            results[number] = spec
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
    headers = [spec.get('x_title', '类别')] + names + [name + '（变化率 %）' for name in names[:len(rates)]]
    cells = ''.join(_string_cell(_column(i) + '1', name) for i, name in enumerate(headers, 1))
    rows = [f'<row r="1">{cells}</row>']
    for r, cat in enumerate(spec['categories'], 2):
        if spec.get('kind') == 'scatter':
            cells = [f'<c r="A{r}"><v>{cat}</v></c>']
        else:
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


def _solid(color, alpha=100000):
    opacity = f'<a:alpha val="{alpha}"/>' if alpha < 100000 else ''
    return f'<a:solidFill><a:srgbClr val="{color}">{opacity}</a:srgbClr></a:solidFill>'


def _paint(colors, index, textured, alpha=100000):
    if not textured:
        return _solid(colors[index], alpha)
    return (f'<a:pattFill prst="{_PATTERNS[index]}">'
            f'<a:fgClr><a:srgbClr val="{colors[index]}"/></a:fgClr>'
            '<a:bgClr><a:srgbClr val="FFFFFF"/></a:bgClr></a:pattFill>')


def _style(kind, index, colors, count, textured, alpha):
    color = colors[index]
    if kind in _MARKED:
        marker, dash = _MARKS[index % len(_MARKS)]
        stroke = ('<a:ln><a:noFill/></a:ln>' if kind == 'scatter' else
                  f'<a:ln w="22225">{_solid(color)}<a:prstDash val="{dash}"/></a:ln>')
        return (f'<c:spPr>{stroke}</c:spPr><c:marker><c:symbol val="{marker}"/>'
                f'<c:size val="6"/><c:spPr>{_solid(color)}'
                f'<a:ln w="7620">{_solid("252525")}</a:ln></c:spPr></c:marker>')
    outline = '202020' if textured else '253747'
    if kind in SECTORS:
        edge = '202020' if textured else 'FFFFFF'
        return ''.join(
            f'<c:dPt><c:idx val="{i}"/><c:spPr>{_paint(colors, i, textured)}'
            f'<a:ln w="12700">{_solid(edge)}</a:ln></c:spPr></c:dPt>'
            for i in range(count))
    if kind == 'area':
        edge = color
        if alpha == _AREA_ALPHA:
            edge = ''.join(f'{round(v * 0.72):02X}' for v in bytes.fromhex(color))
        return (f'<c:spPr>{_paint(colors, index, textured, alpha)}'
                f'<a:ln w="17780">{_solid(edge)}</a:ln></c:spPr>')
    return (f'<c:spPr>{_paint(colors, index, textured)}<a:ln w="7620">{_solid(outline)}</a:ln></c:spPr>'
            '<c:invertIfNegative val="0"/>')


def _series(index, item, cats, rates, colors, kind, textured, alpha):
    # Keep the baseline in the workbook while omitting it from references and caches.
    skip = 1 if rates else 0

    def ref(letter):
        return f'Data!${letter}${2+skip}:${letter}${len(cats)+1}'

    name = _reference('str', f'Data!${_column(index+2)}$1', [item['name']])
    col = _column(index + 2 + len(rates))
    values = rates[index][skip:] if rates else [str(n) for n in item['values']]
    nums = _reference('num', ref(col), values, '0.00' if rates else 'General')
    if kind == 'scatter':
        x = _reference('num', ref('A'), cats, 'General')
        coords = f'<c:xVal>{x}</c:xVal><c:yVal>{nums}</c:yVal>'
    else:
        categories = _reference('str', ref('A'), cats[skip:])
        coords = f'<c:cat>{categories}</c:cat><c:val>{nums}</c:val>'
    if kind in ('line', 'scatter'):
        coords += '<c:smooth val="0"/>'
    return (f'<c:ser><c:idx val="{index}"/><c:order val="{index}"/><c:tx>{name}</c:tx>'
            f'{_style(kind, index, colors, len(values), textured, alpha)}{coords}</c:ser>')


def _plot(kind, series):
    axis_ids = '<c:axId val="1"/><c:axId val="2"/>'
    if kind == 'line':
        return ('<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>'
                f'{series}<c:marker val="1"/><c:smooth val="0"/>{axis_ids}</c:lineChart>')
    if kind == 'scatter':
        return ('<c:scatterChart><c:scatterStyle val="marker"/><c:varyColors val="0"/>'
                f'{series}{axis_ids}</c:scatterChart>')
    if kind in SECTORS:
        hole = '<c:holeSize val="56"/>' if kind == 'doughnut' else ''
        return (f'<c:{kind}Chart><c:varyColors val="1"/>{series}'
                f'<c:firstSliceAng val="0"/>{hole}</c:{kind}Chart>')
    if kind == 'area':
        return ('<c:areaChart><c:grouping val="standard"/><c:varyColors val="0"/>'
                f'{series}{axis_ids}</c:areaChart>')
    direction = 'bar' if kind in ('bar', 'stacked_bar') else 'col'
    mode, overlap = ('stacked', 100) if kind in STACKED else ('clustered', 0)
    return (f'<c:barChart><c:barDir val="{direction}"/><c:grouping val="{mode}"/>'
            f'<c:varyColors val="0"/>{series}<c:gapWidth val="90"/><c:overlap val="{overlap}"/>'
            f'{axis_ids}</c:barChart>')


def _title(label, rotation=0):
    return (f'<c:title><c:tx><c:rich><a:bodyPr rot="{rotation}"/><a:lstStyle/><a:p>'
            f'<a:r><a:rPr lang="zh-CN" sz="1000"/><a:t>{escape(label)}</a:t></a:r></a:p></c:rich>'
            '</c:tx><c:overlay val="0"/></c:title>')


def _value_axis(axis_id, label, pos, crossing='autoZero', between=None):
    title = _title(label, -5400000 if pos == 'l' else 0)
    cross = f'<c:crossBetween val="{between}"/>' if between else ''
    return (f'<c:valAx><c:axId val="{axis_id}"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
            f'<c:delete val="0"/><c:axPos val="{pos}"/>{GRID}{title}'
            '<c:numFmt formatCode="General" sourceLinked="0"/><c:majorTickMark val="none"/>'
            '<c:minorTickMark val="none"/><c:tickLblPos val="low"/>'
            f'<c:crossAx val="{3-axis_id}"/><c:crosses val="{crossing}"/>{cross}</c:valAx>')


def _axes(kind, spec, count):
    if kind in SECTORS:
        return ''
    if kind == 'scatter':
        return _value_axis(1, spec['x_title'], 'b') + _value_axis(2, spec['axis_title'], 'l')
    if kind in ('bar', 'stacked_bar'):
        cat_pos, val_pos, orient, crossing = 'l', 'b', 'maxMin', 'max'
    else:
        cat_pos, val_pos, orient, crossing = 'b', 'l', 'minMax', 'autoZero'
    between = 'midCat' if kind in ('line', 'area') and count > 1 else 'between'
    return (f'<c:catAx><c:axId val="1"/><c:scaling><c:orientation val="{orient}"/></c:scaling>'
            f'<c:delete val="0"/><c:axPos val="{cat_pos}"/><c:majorTickMark val="none"/>'
            '<c:minorTickMark val="none"/><c:tickLblPos val="low"/>'
            '<c:crossAx val="2"/><c:crosses val="autoZero"/><c:auto val="1"/>'
            '<c:lblAlgn val="ctr"/><c:lblOffset val="100"/></c:catAx>'
            + _value_axis(2, spec['axis_title'], val_pos, crossing, between))


def _chart(spec, rates, legacy):
    kind = spec.get('kind', 'column')
    colors = _colors(spec, legacy)
    textured = _patterned(spec, kind)
    alpha = _area_alpha(spec, legacy)
    series = ''.join(_series(i, item, spec['categories'], rates, colors, kind, textured, alpha)
                     for i, item in enumerate(spec['series']))
    title = (_title(spec['axis_title']) + '<c:autoTitleDeleted val="0"/>'
             if kind in SECTORS else '<c:autoTitleDeleted val="1"/>')
    axes = _axes(kind, spec, len(spec['categories']) - bool(rates))
    return _xml(
        f'<c:chartSpace xmlns:c="{CHART}" xmlns:a="{DRAW}" xmlns:r="{REL}">'
        f'<c:lang val="zh-CN"/><c:roundedCorners val="0"/><c:chart>{title}'
        f'<c:plotArea><c:layout/>{_plot(kind, series)}{axes}{NO_BORDER}</c:plotArea>'
        '<c:legend><c:legendPos val="b"/><c:overlay val="0"/></c:legend>'
        f'<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart>{NO_BORDER}'
        f'<c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData>{_extension(spec, legacy)}</c:chartSpace>')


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
    return _parts(spec, ident, legacy=False)


def archived_chart_parts(spec, ident, plot):
    """Rebuild using only a recognized declaration. The caller must compare all bytes."""
    read_options(plot)
    declaration = plot.find(f'{{{CHART}}}extLst/{{{CHART}}}ext/{{{_OPTS}}}appearance')
    return _parts(spec, ident, legacy='palette' not in declaration.attrib)


def _parts(spec, ident, legacy):
    if type(ident) is not int or ident < 1:
        raise ValueError('图表编号须为正整数')
    _check(spec)
    rates = []
    if spec['mode'] == 'relative_percent':
        rates = [_percentages(item['values']) for item in spec['series']]
    return {
        f'word/charts/chart{ident}.xml': _chart(spec, rates, legacy),
        f'word/charts/_rels/chart{ident}.xml.rels': _rels(
            ('package', f'../embeddings/data{ident}.xlsx')),
        f'word/embeddings/data{ident}.xlsx': _workbook(spec, rates),
    }
