"""Offline tests for the clustered chart parts. All input is synthetic."""
from copy import deepcopy
from io import BytesIO
import json
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from word_chart import chart_specs, strip_chart_markers, zero_warnings
from word_chart import CHART, DRAW, SHEET, REL, chart_parts


def example():
    return {
        'categories': ['起点', '甲 & 乙', '终点'],
        'series': [
            {'name': '宽度', 'values': [3, 4, 2]},
            {'name': '长度', 'values': [8, 4, 9]},
            {'name': '面积', 'values': [20000, 20001, 19999]},
        ],
        'axis_title': '相对初次预留的变化率（%）',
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
    table = """**表3-1　对照结果**

| 方案 | 宽度 | 长度 |
| --- | ---: | ---: |
| 甲 | 10 | 3.5 |
| 乙 | −2.5 | 7 |
"""

    def marker(self, addr='plot.svg', **kw):
        config = dict(category='方案', series=['长度', '宽度'], axis_title='相对变化率（%）',
                      mode='relative_percent', style='print')
        config.update(kw)
        return ('<!-- 图表：' + json.dumps(config, ensure_ascii=False) + ' -->\n'
                '![图3-2　两组比较](' + addr + ')\n')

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
        self.assertEqual(spec['series'], [{'name': '长度', 'values': [3.5, 7]},
                                          {'name': '宽度', 'values': [10, -2.5]}])
        self.assertEqual(spec['style'], 'print')
        plain = '<!-- 说明 -->\r\n'
        fenced = '~~~markdown\n' + link + '~~~\n'
        self.assertEqual(chart_specs(fenced), {})
        self.assertEqual(strip_chart_markers(plain + link + fenced),
                         plain + link.split('\n', 1)[1] + fenced)
        self.assertIn(b'-125.00', chart_parts(spec, 1)['word/charts/chart1.xml'])

    def test_native_table_errors(self):
        link = self.marker(table='表3-1')
        for t in ['', self.table * 2, self.table.replace('长度', '宽度'),
                  self.table.replace('宽度', '宽'), self.table.replace('3.5', ''),
                  self.table.replace('3.5', '无'), self.table.replace('3.5', 'NaN'),
                  self.table.replace('甲', '乙'), self.table.replace('10', '0')]:
            with self.subTest(t=t), self.assertRaises(ValueError):
                chart_specs(t + link)
        for item in [self.marker(), self.marker('plot.png', table='表3-1'),
                     self.marker(table='表3-1', style='other'), link * 2,
                     self.marker(table='表3-1', series=['长度', '长度']),
                     link.replace('-->', ''), link.replace('plot.svg', ''),
                     link.replace('![图', '\n![图'), link.splitlines()[0],
                     self.marker(table='表3-1', extra=True)]:
            with self.subTest(item=item), self.assertRaises(ValueError):
                chart_specs(self.table + item)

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
            src.write_text('方案,宽度,长度\n甲,0,3.5\n乙,-2.5,7\n', encoding='utf-8')
            spec = chart_specs(self.marker('data.csv', mode='values', style='mono'), folder)['3-2']
            self.assertEqual(spec['series'][1]['values'], [0, -2.5])
            data = chart_parts(spec, 7)
            with ZipFile(BytesIO(data['word/embeddings/data7.xlsx'])) as book:
                sheet = ET.fromstring(book.read('xl/worksheets/sheet1.xml'))
                self.assertEqual(sheet.find('{'+SHEET+'}dimension').get('ref'), 'A1:C3')
                self.assertFalse(sheet.findall('.//{'+SHEET+'}f'))
            chart = data['word/charts/chart7.xml']
            self.assertIn(b'323232', chart)
            self.assertIn(b'Data!$C$2:$C$3', chart)
            self.assertIn(b'<c:v>-2.5</c:v>', chart)
            # A values workbook has only input columns and no formulas.
            Path(folder, 'raw.xlsx').write_bytes(data['word/embeddings/data7.xlsx'])
            for kind in ('bar', 'line', 'column'):
                for addr, category in [('data.csv', '方案'), ('raw.xlsx', '类别')]:
                    md = self.marker(addr, category=category, mode='values', kind=kind)
                    self.assertEqual(chart_specs(md, folder)['3-2']['kind'], kind)
            target = self.marker('raw.xlsx', sheet='Data', category='类别', mode='values', style='mono')
            self.assertEqual(chart_specs(target, folder)['3-2'], spec)
            with self.assertRaises(ValueError):
                chart_specs(target.replace('Data', 'missing'), folder)


if __name__ == '__main__':
    unittest.main()
