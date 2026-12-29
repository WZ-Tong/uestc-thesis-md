"""Offline tests for editable Word chart parts. All input is synthetic."""
from copy import deepcopy
from io import BytesIO
import json
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from word_chart import chart_specs, strip_chart_markers, zero_warnings, color_warnings, read_options
from word_chart import CHART, DRAW, SHEET, REL, chart_parts


def example():
    return {
        'categories': ['年初', '甲 & 乙', '年末'],
        'series': [
            {'name': '东馆', 'values': [3, 4, 2]},
            {'name': '西馆', 'values': [8, 4, 9]},
            {'name': '南馆', 'values': [20000, 20001, 19999]},
        ],
        'axis_title': '相对首月的变化率（%）',
        'mode': 'relative_percent',
    }


class TestWordChart(unittest.TestCase):
    def test_plot_kinds(self):
        spec = example()
        base = chart_parts(spec, 1)
        self.assertEqual(base, chart_parts(dict(spec, kind='column'), 1))
        ns = {'c': CHART, 'a': DRAW}
        for kind in ('column', 'bar', 'line'):
            for style in ('print', 'mono'):
                p = chart_parts(dict(spec, kind=kind, style=style), 1)
                self.assertEqual(p['word/embeddings/data1.xlsx'], base['word/embeddings/data1.xlsx'])
                root = ET.fromstring(p['word/charts/chart1.xml'])
                horizontal = kind == 'bar'
                for tag, pos in [('catAx', 'l' if horizontal else 'b'),
                                 ('valAx', 'b' if horizontal else 'l')]:
                    self.assertEqual(root.find(f'.//c:{tag}/c:axPos', ns).get('val'), pos)
                self.assertEqual(root.find('.//c:valAx//a:bodyPr', ns).get('rot'),
                                 '0' if horizontal else '-5400000')
                if kind == 'line':
                    self.assertIsNone(root.find('.//c:barChart', ns))
                    self.assertEqual(root.find('.//c:lineChart/c:marker', ns).get('val'), '1')
                    self.assertEqual([v.get('val') for v in root.findall('.//c:smooth', ns)], ['0'] * 4)
                    symbols = root.findall('.//c:ser/c:marker/c:symbol', ns)
                    self.assertEqual(len({v.get('val') for v in symbols}), 3)
                else:
                    self.assertEqual(root.find('.//c:barDir', ns).get('val'), 'bar' if horizontal else 'col')
                    self.assertEqual(root.find('.//c:grouping', ns).get('val'), 'clustered')

    def test_more_chart_kinds_and_grid(self):
        ns = {'c': CHART, 'a': DRAW}
        for k in ('column', 'bar', 'line', 'area', 'stacked_column', 'stacked_bar'):
            spec = dict(example(), kind=k, mode='values')
            chart = ET.fromstring(chart_parts(spec, 1)['word/charts/chart1.xml'])
            self.assertEqual(chart.find('c:roundedCorners', ns).get('val'), '0')
            self.assertIsNotNone(chart.find('c:spPr/a:ln/a:noFill', ns))
            grid = chart.find('.//c:majorGridlines/c:spPr/a:ln', ns)
            self.assertEqual(grid.get('w'), '6350')
            self.assertEqual(grid.find('a:solidFill/a:srgbClr', ns).get('val'), 'D7DDE2')
            self.assertEqual(chart.find('.//c:valAx/c:numFmt', ns).get('formatCode'), 'General')
            if k.startswith('stacked'):
                self.assertEqual(chart.find('.//c:grouping', ns).get('val'), 'stacked')
                self.assertEqual(chart.find('.//c:overlap', ns).get('val'), '100')
                self.assertEqual(chart.find('.//c:barDir', ns).get('val'), 'bar' if k.endswith('bar') else 'col')
                with self.assertRaises(ValueError):
                    chart_parts(dict(spec, mode='relative_percent'), 1)
                spec['series'][1]['values'][0] = -1
                with self.assertRaises(ValueError):
                    chart_parts(spec, 1)
            if k == 'area':
                self.assertIsNotNone(chart.find('.//c:areaChart/c:ser/c:spPr/a:solidFill', ns))

    def test_sector_charts(self):
        ns = {'c': CHART, 'a': DRAW}
        for k in ('pie', 'doughnut'):
            spec = dict(categories=['文学', '历史', '艺术', '科学'], kind=k, mode='values',
                        axis_title='分馆藏书构成', series=[dict(name='册数', values=[3, 2, 6, 0])])
            for style in ('print', 'mono'):
                root = ET.fromstring(chart_parts(dict(spec, style=style), 1)['word/charts/chart1.xml'])
                plot = root.find(f'.//c:{k}Chart', ns)
                self.assertIsNone(root.find('.//c:valAx', ns))
                self.assertIsNotNone(root.find('.//c:legend', ns))
                fill = 'a:solidFill' if style == 'print' else 'a:pattFill/a:fgClr'
                colors = [el.get('val') for el in plot.findall(f'c:ser/c:dPt/c:spPr/{fill}/a:srgbClr', ns)]
                self.assertEqual(color_warnings(dict(spec, style=style)), [])
                self.assertEqual(len(set(colors)), 4)
                self.assertEqual([v.text for v in plot.findall('c:ser/c:cat//c:v', ns)], spec['categories'])
                self.assertEqual(plot.find('c:holeSize', ns) is not None, k == 'doughnut')
            for bad in [dict(spec, mode='relative_percent'), dict(spec, series=spec['series'] * 2),
                        dict(spec, series=[dict(name='册数', values=[0, 0, 0, 0])]),
                        dict(spec, series=[dict(name='册数', values=[2, 3, -1, 4])])]:
                with self.assertRaises(ValueError):
                    chart_parts(bad, 1)

    def test_colors_and_patterns(self):
        ns = {'c': CHART, 'a': DRAW}
        for kind in ('column', 'bar', 'line', 'area', 'stacked_column', 'stacked_bar',
                     'pie', 'doughnut', 'scatter'):
            spec = dict(example(), kind=kind, mode='values', style='mono', categories=['1', '2', '3'])
            if kind == 'scatter':
                spec['x_title'] = '室外温度（℃）'
            if kind in ('pie', 'doughnut'):
                spec['series'] = spec['series'][:1]
            with self.subTest(kind=kind):
                mono = chart_parts(spec, 1)
                chart = ET.fromstring(mono['word/charts/chart1.xml'])
                self.assertEqual(read_options(chart), {'style': 'mono'})
                self.assertFalse(any(e.tag.endswith('Shdw') for e in chart.iter()))
                patterns = chart.findall('.//a:pattFill', ns)
                if kind in ('line', 'scatter'):
                    self.assertFalse(patterns)
                    symbols = chart.findall('.//c:marker/c:symbol', ns)
                    self.assertEqual(len({s.get('val') for s in symbols}), 3)
                    if kind == 'line':
                        dash = chart.findall('.//c:ser/c:spPr/a:ln/a:prstDash', ns)
                        self.assertEqual(len({s.get('val') for s in dash}), 3)
                else:
                    self.assertEqual(len({p.get('prst') for p in patterns}), 3)
                for style in ('mono', 'print'):
                    self.assertEqual(color_warnings(dict(spec, style=style)), [])
                custom = dict(style='print', colors=['#154360', '#D68910', '#602C52'],
                              patterns=kind not in ('line', 'scatter'))
                parts = chart_parts(dict(spec, **custom), 1)
                self.assertEqual(parts['word/embeddings/data1.xlsx'], mono['word/embeddings/data1.xlsx'])
                chart = ET.fromstring(parts['word/charts/chart1.xml'])
                self.assertEqual(read_options(chart), custom)
                for color in custom['colors']:
                    self.assertIsNotNone(chart.find(f'.//a:srgbClr[@val="{color[1:]}"]', ns))

    def test_default_palette_and_version(self):
        for kind, expected in [('column', ['287CD8', 'F26A59', 'F8CB43']),
                               ('line', ['2278D7', 'EA5D4B', 'DBA512']),
                               ('scatter', ['2278D7', 'EA5D4B', 'DBA512'])]:
            spec = dict(example(), kind=kind, categories=['1', '2', '3'], mode='values')
            if kind == 'scatter':
                spec['x_title'] = '室外温度（℃）'
            chart = chart_parts(spec, 1)['word/charts/chart1.xml']
            self.assertIn(b' palette="2"', chart)
            for color in expected:
                self.assertIn(color.encode(), chart)
            for override in (dict(style='mono'), dict(colors=['#111111', '#888888', '#CCCCCC'])):
                stable = chart_parts(dict(spec, **override), 1)['word/charts/chart1.xml']
                self.assertNotIn(b' palette=', stable)
        spec = dict(example(), kind='area', series=example()['series'][:2])
        self.assertEqual(color_warnings(spec), [])
        for kind in ('pie', 'doughnut'):
            spec = dict(example(), kind=kind, mode='values', categories=list('abcdef'),
                        series=[dict(name='册数', values=[3, 2, 4, 1, 5, 2])])
            self.assertEqual(color_warnings(spec), [])

    def test_area_overlap_on_paper(self):
        spec = dict(example(), kind='area', series=example()['series'][:2])
        root = ET.fromstring(chart_parts(spec, 1)['word/charts/chart1.xml'])
        ns = {'c': CHART, 'a': DRAW}
        layers = [255]
        for ser in root.findall('.//c:ser', ns):
            fill = ser.find('c:spPr/a:solidFill/a:srgbClr', ns)
            edge = ser.find('c:spPr/a:ln/a:solidFill/a:srgbClr', ns)
            self.assertNotEqual(fill.get('val'), edge.get('val'))
            rgb = bytes.fromhex(fill.get('val'))
            y = sum(v*w for v, w in zip(rgb, (0.299, 0.587, 0.114)))
            alpha = int(fill.find('a:alpha', ns).get('val')) / 100000
            self.assertEqual(alpha, 0.67)
            layers.append(layers[-1] + (y-layers[-1])*alpha)
        self.assertGreaterEqual(abs(layers[2] - layers[1]), 25)
        # Individually distinct against paper, but too similar where they overlap.
        custom = dict(spec, colors=['#304D6B','#E7AA88'])
        self.assertIn(b'<a:alpha val="49000"', chart_parts(custom, 1)['word/charts/chart1.xml'])
        self.assertEqual(color_warnings(custom), [dict(first=1, second=2, gap=10)])

    def test_color_checks_and_warning_limits(self):
        for opts in [dict(style='mono', patterns=False), dict(kind='line', patterns=True),
                     dict(colors=['#00ffff', '#00FFFF', '#111111']), dict(patterns=1),
                     dict(colors=['#00FFFF', '#111111']), dict(colors=['black']*3),
                     dict(style='mono', colors=['#154360', '#D68910', '#202020'])]:
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                chart_parts(dict(example(), **opts), 1)
        gray = dict(example(), colors=['#EEEEEE', '#F6F6F6', '#202020'])
        paper = [dict(first=0, second=1, gap=17), dict(first=0, second=2, gap=9)]
        self.assertEqual(color_warnings(gray), paper + [dict(first=1, second=2, gap=8)])
        self.assertEqual(color_warnings(dict(gray, patterns=True)), paper)
        many = dict(example(), kind='pie', mode='values', categories=[str(i) for i in range(100)],
                    series=[dict(name='册数', values=[1] * 100)], colors=[f'#{i:06X}' for i in range(100)])
        self.assertEqual(len(color_warnings(many)), 32)
        with self.assertRaises(ValueError):
            chart_parts(dict(many, patterns=True), 1)
        root = ET.fromstring(chart_parts(example(), 1)['word/charts/chart1.xml'])
        node = root.find('{'+CHART+'}extLst')[0][0]
        for bad in ['{"style":"print","style":"mono"}', '{"style":"mono","x":true}',
                    '{"style":"print","colors":["#123456"]}', '[' * 1800 + ']' * 1800]:
            node.text = bad
            with self.assertRaises(ValueError):
                read_options(root)

    def test_zero_warnings(self):
        spec = dict(example(), series=[dict(name='甲', values=[100000, 100001, 99999]),
                                       dict(name='乙', values=[1, 1, 2])])
        snapshot = deepcopy(spec)
        self.assertEqual(zero_warnings(spec), [dict(kind='category', index=1), dict(kind='series', index=1)])
        self.assertEqual(snapshot, spec)
        spec.update(mode='values', series=[dict(name='甲', values=[0, 0, 0]),
                                           dict(name='乙', values=[0.00001, 0, -3])])
        self.assertEqual(zero_warnings(spec), [dict(kind='category', index=2), dict(kind='series', index=1)])
        spec['series'][1]['values'] = [0, -0.0, 0]
        self.assertEqual(zero_warnings(spec), [dict(kind='category', index=i) for i in (1, 2, 3)]
                         + [dict(kind='series', index=i) for i in (1, 2)])
        for kind in ('column', 'bar', 'line'):
            self.assertTrue(chart_parts(dict(spec, kind=kind), 1))
        self.assertEqual(zero_warnings(example()), [])

    def test_invalid_inputs(self):
        spec = example()
        cases = [dict(spec, mode='other'), dict(spec, extra=1), dict(spec, categories=[]),
                 dict(spec, series=[]), dict(spec, categories=['x']), dict(spec, axis_title='')]
        for val in (0, '3', True, float('nan'), float('-inf'), '=SUM(1)', None):
            copy = deepcopy(spec)
            copy['series'][0]['values'][0] = val
            cases.append(copy)
        for text in ['=1+1', ' +1', '-cmd', '@SUM()', '\x00', '']:
            copy = deepcopy(spec)
            copy['categories'][0] = text
            cases.append(copy)
            copy = deepcopy(spec)
            copy['series'][0]['name'] = text
            cases.append(copy)
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                chart_parts(case, 1)
        for ident in (0, '../7', -1, False, 2.5):
            with self.subTest(ident=ident), self.assertRaises(ValueError):
                chart_parts(spec, ident)

    def test_package_is_reproducible_and_internal(self):
        spec = example()
        parts = chart_parts(spec, 7)
        self.assertEqual(parts, chart_parts(deepcopy(spec), 7))
        self.assertEqual(set(parts), {
            'word/charts/chart7.xml', 'word/charts/_rels/chart7.xml.rels',
            'word/embeddings/data7.xlsx'})
        rel, = ET.fromstring(parts['word/charts/_rels/chart7.xml.rels'])
        self.assertEqual(rel.attrib, {'Id': 'rId1', 'Type': REL + '/package',
                                      'Target': '../embeddings/data7.xlsx'})
        with ZipFile(BytesIO(parts['word/embeddings/data7.xlsx'])) as z:
            self.assertEqual(set(z.namelist()), {'[Content_Types].xml', '_rels/.rels',
                'xl/workbook.xml', 'xl/_rels/workbook.xml.rels', 'xl/styles.xml',
                'xl/worksheets/sheet1.xml'})
            for name in z.namelist():
                root = ET.fromstring(z.read(name))
                if name.endswith('.rels'):
                    for item in root:
                        self.assertNotIn('TargetMode', item.attrib)
                        self.assertNotIn(':', item.get('Target'))
                        self.assertIn(('xl/' if name.startswith('xl/') else '') + item.get('Target'), z.namelist())

    def test_formulas_and_chart_caches(self):
        spec = example()
        p = chart_parts(spec, 1)
        ns = {'c': CHART, 'a': DRAW, 's': SHEET}
        root = ET.fromstring(p['word/charts/chart1.xml'])
        self.assertEqual(root.find('c:externalData', ns).get('{'+REL+'}id'), 'rId1')
        self.assertEqual(root.find('.//c:catAx/c:tickLblPos', ns).get('val'), 'low')
        self.assertEqual(root.find('.//c:barDir', ns).get('val'), 'col')
        self.assertEqual(root.find('.//c:grouping', ns).get('val'), 'clustered')
        self.assertEqual(root.findtext('.//c:valAx/c:title//a:t', namespaces=ns), spec['axis_title'])
        with ZipFile(BytesIO(p['word/embeddings/data1.xlsx'])) as z:
            sheet = ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
        cells = {c.get('r'): c for c in sheet.findall('.//s:c', ns)}
        expected = [['0.00', '33.33', '-33.33'], ['0.00', '-50.00', '12.50'],
                    ['0.00', '0.01', '-0.01']]
        series = root.findall('.//c:ser', ns)
        self.assertEqual(len(series), 3)
        self.assertEqual(len({s.find('c:spPr/a:solidFill/a:srgbClr', ns).get('val')
                              for s in series}), 3)
        for i, s in enumerate(series):
            raw, pct = 'BCD'[i], 'EFG'[i]
            self.assertEqual(s.find('c:invertIfNegative', ns).get('val'), '0')
            self.assertEqual(s.findtext('c:tx/c:strRef/c:f', namespaces=ns), f'Data!${raw}$1')
            self.assertEqual(s.findtext('c:val/c:numRef/c:f', namespaces=ns),
                             f'Data!${pct}$3:${pct}$4')
            self.assertEqual(s.findtext('c:cat/c:strRef/c:f', namespaces=ns), 'Data!$A$3:$A$4')
            self.assertEqual([v.text for v in s.findall('c:cat//c:v', ns)], spec['categories'][1:])
            for kind in ('cat', 'val'):
                self.assertEqual(s.find(f'c:{kind}//c:ptCount', ns).get('val'), '2')
                self.assertEqual([v.get('idx') for v in s.findall(f'c:{kind}//c:pt', ns)], ['0', '1'])
            self.assertEqual([v.text for v in s.findall('c:val//c:v', ns)], expected[i][1:])
            for j, val in enumerate(expected[i], 2):
                value = cells[f'{raw}{j}']
                formula = cells[f'{pct}{j}']
                self.assertIsNone(value.find('s:f', ns))
                self.assertEqual(value.findtext('s:v', namespaces=ns), str(spec['series'][i]['values'][j-2]))
                self.assertEqual(formula.findtext('s:f', namespaces=ns),
                                 f'ROUND(100*({raw}{j}/${raw}$2-1),2)')
                self.assertEqual(formula.findtext('s:v', namespaces=ns), val)
                self.assertEqual(formula.get('s'), '1')



class TestMarkdownChart(unittest.TestCase):
    table = """**表3-1　两馆月度借阅量变化**

| 月份 | 东馆 | 西馆 |
| --- | ---: | ---: |
| 甲 | 10 | 3.5 |
| 乙 | −2.5 | 7 |
"""

    def marker(self, addr='plot.svg', **kw):
        config = dict(category='月份', series=['西馆', '东馆'], axis_title='相对变化率（%）',
                      mode='relative_percent', style='print')
        config.update(kw)
        return ('<!-- 图表：' + json.dumps(config, ensure_ascii=False) + ' -->\n'
                '![图3-2　两馆月度比较](' + addr + ')\n')

    def test_single_category_requires_values_mode(self):
        table = self.table.rsplit('| 乙', 1)[0]
        with self.assertRaisesRegex(ValueError, '一行基准'):
            chart_specs(table + self.marker(table='表3-1'))
        spec = chart_specs(table + self.marker(table='表3-1', mode='values'))['3-2']
        data = chart_parts(spec, 1)['word/charts/chart1.xml']
        self.assertIn(b'Data!$A$2:$A$2', data)
        self.assertIn(b'Data!$B$2:$B$2', data)
        self.assertIn('<c:v>甲</c:v>'.encode(), data)
        with self.assertRaisesRegex(ValueError, '一行基准'):
            chart_parts(dict(spec, mode='relative_percent'), 1)

    def test_native_table_and_stripping(self):
        for kind in ('bar', 'line', 'column'):
            source = self.table + self.marker(table='表3-1', kind=kind)
            self.assertEqual(chart_specs(source)['3-2']['kind'], kind)
        with self.assertRaises(ValueError):
            chart_specs(self.table + self.marker(table='表3-1', kind='pie'))
        link = self.marker(table='表3-1')
        spec = chart_specs(link + self.table)['3-2']
        self.assertEqual(spec['categories'], ['甲', '乙'])
        self.assertEqual(spec['series'], [{'name': '西馆', 'values': [3.5, 7]},
                                          {'name': '东馆', 'values': [10, -2.5]}])
        self.assertEqual(spec['style'], 'print')
        plain = '<!-- 说明 -->\r\n'
        fenced = '~~~markdown\n' + link + '~~~\n'
        self.assertEqual(chart_specs(fenced), {})
        self.assertEqual(strip_chart_markers(plain + link + fenced),
                         plain + link.split('\n', 1)[1] + fenced)
        self.assertIn(b'-125.00', chart_parts(spec, 1)['word/charts/chart1.xml'])

    def test_custom_markdown_appearance(self):
        md = self.table + self.marker(table='表3-1', colors=['#154360', '#d68910'], patterns=True)
        spec = chart_specs(md)['3-2']
        root = ET.fromstring(chart_parts(spec, 1)['word/charts/chart1.xml'])
        self.assertEqual(read_options(root), dict(style='print', colors=['#154360', '#D68910'], patterns=True))
        with self.assertRaises(ValueError):
            chart_specs(self.marker('library.csv', colors=['#123456']))

    def test_global_chart_style_switch_and_defaults(self):
        a = self.marker(table='表3-1', colors=['#154360', '#d68910'], patterns=True)
        b = self.marker(table='表3-1', style='mono', colors=['#333333', '#555555'], patterns=True)
        no_style = a.replace(', "style": "print"', '')
        self.assertNotIn('"style"', no_style)
        md = self.table + no_style + b.replace('图3-2', '图3-3')
        auto = chart_specs(md)
        self.assertEqual(chart_specs(md, chart_style='auto'), auto)
        self.assertEqual(auto['3-2'], chart_specs(self.table + a)['3-2'])
        for style, keep, change in (('print', '3-2', '3-3'), ('mono', '3-3', '3-2')):
            override = chart_specs(md, chart_style=style)
            self.assertEqual(override[keep], auto[keep])
            expected = dict(auto[change], style=style)
            del expected['colors'], expected['patterns']
            self.assertEqual(override[change], expected)
            self.assertEqual(read_options(ET.fromstring(
                chart_parts(override[change], 1)['word/charts/chart1.xml'])), {'style': style})
        self.assertEqual(chart_specs(md), auto)
        for bad in ('', 'gray', 'AUTO', None, [], 1):
            with self.assertRaises(ValueError):
                chart_specs('', chart_style=bad)

    def test_global_style_does_not_mask_errors(self):
        for options in [dict(style='auto'), dict(style='mono', patterns=False),
                        dict(style='mono', colors=['#154360', '#D68910']),
                        dict(style='print', colors=['#555555'])]:
            md = self.marker('loans.csv', **options)
            with self.assertRaises(ValueError):
                chart_specs(md, chart_style='mono' if options['style'] == 'print' else 'print')
        pie = self.table + self.marker(table='表3-1', kind='pie', mode='values',
                                      series=['西馆'], colors=['#123456'])
        with self.assertRaises(ValueError):
            chart_specs(pie, chart_style='mono')
        with TemporaryDirectory() as folder:
            Path(folder, 'loans.csv').write_text('月份,东馆,西馆\n一月,1,2\n二月,2,3\n', encoding='utf8')
            md = self.marker('loans.csv', colors=['#154360', '#D68910'])
            self.assertEqual(chart_specs(md, chart_style='mono'), {'3-2': None})
            spec = chart_specs(md, folder, chart_style='mono')['3-2']
            self.assertEqual(spec['style'], 'mono')
            self.assertNotIn('colors', spec)

    def test_native_table_errors(self):
        link = self.marker(table='表3-1')
        for t in ['', self.table * 2, self.table.replace('西馆', '东馆'),
                  self.table.replace('东馆', '宽'), self.table.replace('3.5', ''),
                  self.table.replace('3.5', '无'), self.table.replace('3.5', 'NaN'),
                  self.table.replace('甲', '乙'), self.table.replace('10', '0')]:
            with self.subTest(t=t), self.assertRaises(ValueError):
                chart_specs(t + link)
        for item in [self.marker(), self.marker('plot.png', table='表3-1'),
                     self.marker(table='表3-1', style='other'), link * 2,
                     self.marker(table='表3-1', series=['西馆', '西馆']),
                     link.replace('-->', ''), link.replace('plot.svg', ''),
                     link.replace('![图', '\n![图'), link.splitlines()[0],
                     self.marker(table='表3-1', extra=True)]:
            with self.subTest(item=item), self.assertRaises(ValueError):
                chart_specs(self.table + item)

    def test_scatter_xy_data_and_roundtrip(self):
        ns = {'c': CHART, 'a': DRAW, 's': SHEET}
        with TemporaryDirectory() as folder:
            src = Path(folder, 'visits.csv')
            src.write_text('室外温度（℃）,东馆,西馆\n-5,120,138\n2,144,161\n2,127,125\n18.5,192,207\n',
                           encoding='utf-8')
            def link(addr):
                return self.marker(addr, kind='scatter', mode='values', series=['东馆', '西馆'],
                                   category='室外温度（℃）', axis_title='入馆人数（人）')
            spec = chart_specs(link(src.name), folder)['3-2']
            self.assertEqual(spec['categories'], ['-5', '2', '2', '18.5'])
            parts = chart_parts(spec, 5)
            root = ET.fromstring(parts['word/charts/chart5.xml'])
            self.assertEqual(root.find('.//c:scatterStyle', ns).get('val'), 'marker')
            self.assertEqual([v.text for v in root.findall('.//c:valAx/c:title//a:t', ns)],
                             ['室外温度（℃）', '入馆人数（人）'])
            self.assertIsNone(root.find('.//c:catAx', ns))
            for col, ser in zip('BC', root.findall('.//c:scatterChart/c:ser', ns), strict=True):
                self.assertEqual(ser.findtext('c:xVal/c:numRef/c:f', namespaces=ns), 'Data!$A$2:$A$5')
                self.assertEqual(ser.findtext('c:yVal/c:numRef/c:f', namespaces=ns), f'Data!${col}$2:${col}$5')
                self.assertEqual([v.text for v in ser.findall('c:xVal//c:v', ns)], spec['categories'])
                self.assertIsNotNone(ser.find('c:spPr/a:ln/a:noFill', ns))
            path = Path(folder, 'visits.xlsx')
            path.write_bytes(parts['word/embeddings/data5.xlsx'])
            self.assertEqual(chart_specs(link(path.name), folder)['3-2'], spec)
            with ZipFile(path) as book:
                sheet = ET.fromstring(book.read('xl/worksheets/sheet1.xml'))
            self.assertEqual(sheet.findtext('.//s:c[@r="A2"]/s:v', namespaces=ns), '-5')
            with self.assertRaises(ValueError):
                chart_specs(link(src.name).replace('values', 'relative_percent'), folder)
            with self.assertRaises(ValueError):
                chart_specs(self.table + self.marker(table='表3-1', kind='scatter', mode='values'))

    def test_data_paths(self):
        self.assertEqual(chart_specs(self.marker('inputs/data.csv')), {'3-2': None})
        self.assertEqual(chart_specs(self.marker('a.xlsx', sheet='Data')), {'3-2': None})
        for md in [self.marker('../x.xlsx'), self.marker('x.csv', sheet='Data'),
                   self.marker('a.xlsx', sheet=1), self.marker('a.xlsx', table='表3-1'),
                   '![图3-2　结果](x.csv)', '![（a）结果](x.xlsx)']:
            with self.subTest(md=md), self.assertRaises(ValueError):
                chart_specs(md)
        with TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                chart_specs(self.marker('missing.csv'), folder)
            src = Path(folder, 'data.csv')
            src.write_text('月份,东馆,西馆\n甲,0,3.5\n乙,-2.5,7\n', encoding='utf-8')
            spec = chart_specs(self.marker('data.csv', mode='values', style='mono'), folder)['3-2']
            self.assertEqual(spec['series'][1]['values'], [0, -2.5])
            data = chart_parts(spec, 7)
            with ZipFile(BytesIO(data['word/embeddings/data7.xlsx'])) as book:
                sheet = ET.fromstring(book.read('xl/worksheets/sheet1.xml'))
                self.assertEqual(sheet.find('{'+SHEET+'}dimension').get('ref'), 'A1:C3')
                self.assertFalse(sheet.findall('.//{'+SHEET+'}f'))
            chart = data['word/charts/chart7.xml']
            self.assertIn(b'<a:pattFill', chart)
            self.assertIn(b'Data!$C$2:$C$3', chart)
            self.assertIn(b'<c:v>-2.5</c:v>', chart)
            # A values workbook has only input columns and no formulas.
            Path(folder, 'raw.xlsx').write_bytes(data['word/embeddings/data7.xlsx'])
            for kind in ('bar', 'line', 'column'):
                for addr, category in [('data.csv', '月份'), ('raw.xlsx', '类别')]:
                    md = self.marker(addr, category=category, mode='values', kind=kind)
                    self.assertEqual(chart_specs(md, folder)['3-2']['kind'], kind)
            target = self.marker('raw.xlsx', sheet='Data', category='类别', mode='values', style='mono')
            self.assertEqual(chart_specs(target, folder)['3-2'], spec)
            with self.assertRaises(ValueError):
                chart_specs(target.replace('Data', 'missing'), folder)


if __name__ == '__main__':
    unittest.main()
