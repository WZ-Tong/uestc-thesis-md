"""Offline DOCX integration tests for Markdown tables and direct chart sources."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from build_word import Package
from figure_notes import without_notes
from word_chart import chart_parts, chart_specs
from media_audit import inspect_media
from word_media import CHART, insert_image
from word_parts import WQ as W, R, WP, child, paragraph, text


SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="80mm" height="40mm" viewBox="0 0 80 40">'
       '<rect width="80" height="40" fill="#FFFFFF"/></svg>')
ORDINARY = SVG.replace("<rect", "<desc>普通图形，无数据源</desc><rect")
TABLE = """**表1-1　示例数据**

| 类别 | 长度 | 面积 |
| --- | ---: | ---: |
| 起点 | 100 | 80 |
| 方案甲 | 90 | 78 |
| 方案乙 | 105 | 73 |"""
MARKER = ('<!-- 图表：{"table":"表1-1","category":"类别","series":["长度","面积"],'
          '"axis_title":"相对变化率（%）","mode":"relative_percent","style":"print"} -->')
DOC = 'word/document.xml'
RELS = 'word/_rels/document.xml.rels'
BOOK = 'word/embeddings/data2.xlsx'
MAIN = 'word/charts/chart2.xml'
LINK = 'word/charts/_rels/chart2.xml.rels'


class NativeChartTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/'test.docx'
        self.source = self.root/'chapter.md'
        self.config = dict(image_max_mm=[150, 130])
        self.parts = self.fixture((None,"svg"))

    def fixture(self, assets):
        pkg = Package("示例")
        doc = ET.Element(W+'document')
        body = child(doc, 'body')
        md = [TABLE]
        filenames = []
        for i,kind in enumerate(assets, 1):
            path = self.root/f'figure{i}.{kind or "svg"}'
            filenames.append(path)
            marker = MARKER
            if kind == 'csv':
                path.write_text('类别,长度,面积\n起点,100,80\n方案甲,90,78\n', encoding='utf8')
            elif kind == 'xlsx':
                spec = dict(mode='values',style='mono',axis_title='长度和面积',categories=['起点','方案甲'],
                            series=[dict(name='长度',values=[100,90]),dict(name='面积',values=[80,78])])
                path.write_bytes(chart_parts(spec,2)[BOOK])
            else:
                path.write_text(SVG if kind else ORDINARY, encoding='utf8')
            if kind != 'svg':
                marker = marker.replace('"table":"表1-1",','')
            md.append((marker+'\n' if kind else '')+f'![图1-{i}　示例{i}]({path.name})')
        self.md = '\n\n'.join(md)
        self.source.write_text(self.md, encoding='utf8')
        specs = chart_specs(self.md,base=self.root)
        self.assertNotIn('<!-- 图表',without_notes(self.md)[0])
        for i,path in enumerate(filenames,1):
            label = f'示例{i}'
            p = paragraph(body, 'FigurePlaceholder')
            insert_image(p,pkg,path,i,label,self.config['image_max_mm'],spec=specs.get(f'1-{i}'))
            text(paragraph(body, 'FigureCaption'), f'图1-{i}　{label}')
        pkg.save(self.path, doc)
        return pkg.parts

    def inspect(self, parts):
        with ZipFile(self.path, 'w') as z:
            for name, data in parts.items():
                z.writestr(name, data)
        body = ET.fromstring(parts[DOC]).find(W+'body')
        targets = {r.get('Id'):'word/'+r.get('Target') for r in ET.fromstring(parts[RELS])}
        return inspect_media(self.path, self.source, body, self.md, targets, self.config)

    def test_mixed(self):
        report = self.inspect(self.parts)
        self.assertEqual(report['errors'], [])
        self.assertEqual((report['embedded'], report['native_charts']), (2, 1))
        self.assertIn('emf', report['images'][0])
        native = report['images'][1]
        self.assertTrue(native['native_chart'])
        self.assertEqual(native['format'], 'svg')
        self.assertEqual(native['file'], 'figure2.svg')
        self.assertEqual(native['sha256'], sha256((self.root/'figure2.svg').read_bytes()).hexdigest())
        self.assertEqual((native['width_mm'], native['height_mm']), (80, 40))
        chart = ET.fromstring(self.parts[DOC]).find('.//{'+CHART+'}chart')
        self.assertEqual(chart.get('{'+R+'}id'), 'rChart2')
        self.assertFalse(any(n.startswith('word/media/figure2') for n in self.parts))
        self.assertEqual(self.parts[BOOK][:2], b'PK')

    def test_native_only_and_missing_object(self):
        parts = self.fixture(('svg','svg'))
        result = self.inspect(parts)
        self.assertEqual(result['native_charts'], 2)
        self.assertEqual(result['errors'], [])
        self.assertFalse(any(k.startswith('word/media/') for k in parts))
        doc = ET.fromstring(parts[DOC])
        for run in doc.iter(W+'r'):
            drawing = run.find(W+'drawing')
            if drawing is not None:
                run.remove(drawing)
                break
        self.assertTrue(self.inspect({**parts,DOC:ET.tostring(doc)})['errors'])

    def test_direct_csv_xlsx(self):
        parts = self.fixture(('csv','xlsx'))
        report = self.inspect(parts)
        self.assertEqual(report['errors'], [])
        self.assertEqual([r['format'] for r in report['images']], ['csv','xlsx'])
        for row in report['images']:
            self.assertTrue(row['native_chart'])
            self.assertEqual((row['width_mm'],row['height_mm']), (150,78))
            self.assertEqual(row['sha256'],sha256((self.root/row['file']).read_bytes()).hexdigest())
        self.config['image_max_mm'] = [75,80]
        reduced = self.inspect(self.fixture(('csv','xlsx')))
        self.assertEqual(reduced['errors'], [])
        self.assertEqual([(r['width_mm'],r['height_mm']) for r in reduced['images']], [(75,39)]*2)
        (self.root/'figure1.csv').write_text('类别,长度,面积\n甲,100,80\n乙,85,79\n', encoding='utf8')
        self.config['image_max_mm'] = [150,130]
        self.assertTrue(self.inspect(parts)['errors'])

    def test_direct_sources_require_single_figure_marker(self):
        for ext in ('csv','xlsx'):
            with self.assertRaises(ValueError):
                chart_specs(f'![图1-1　数据](a.{ext})')
            with self.assertRaises(ValueError):
                chart_specs(f'<!-- 分图 F1-1 rows=1,1 -->\n![（a）甲](a.{ext})\n![（b）乙](b.svg)\n**图1-1　比较**')

    def test_reading_copy_chart_dependency_scope(self):
        from io import BytesIO
        from reading_copy import transform, ReadingError, CONTENT, xml, parse, text as visible
        from test_reading_copy import fixture
        with ZipFile(BytesIO(fixture())) as z:
            parts = {n:z.read(n) for n in z.namelist()}
        doc = parse(parts[DOC])
        target = next(p for p in doc.iter(W+'p') if visible(p).startswith('ChapterOnly'))
        native = parse(self.parts[DOC])
        drawing = list(native.iter(W+'drawing'))[-1]
        child(target,'r').append(drawing)
        parts[DOC] = xml(doc)
        refs = parse(parts[RELS])
        refs.extend(r for r in parse(self.parts[RELS]) if r.get('Id')=='rChart2')
        parts[RELS] = xml(refs)
        types = parse(parts[CONTENT])
        types.extend(r for r in parse(self.parts[CONTENT]) if r.get('Extension')=='rels' or
                     r.get('PartName') in ('/'+MAIN,'/'+BOOK))
        parts[CONTENT] = xml(types)
        for n in (MAIN, BOOK, LINK):
            parts[n] = self.parts[n]

        def archive(mapping):
            out = BytesIO()
            with ZipFile(out,'w') as z:
                for k,v in mapping.items():
                    z.writestr(k,v)
            return out.getvalue()

        for exclude, retained in [(['appendices'],True),(['chapters','appendices'],False)]:
            copied,_ = transform(archive(parts),exclude)
            with ZipFile(BytesIO(copied)) as z:
                for key in (MAIN,BOOK,LINK):
                    self.assertEqual(key in z.namelist(),retained)
                    if retained:
                        self.assertEqual(z.read(key),parts[key])
                self.assertEqual(b'rChart2' in z.read(RELS),retained)
                self.assertEqual(BOOK.encode() in z.read(CONTENT),retained)
        for key,data in [(BOOK,parts[BOOK]+b' '),(MAIN,parts[MAIN]+b' '),
                         (LINK,parts[LINK].replace(b'Target=',b'TargetMode="External" Target=')),
                         ('word/embeddings/data20.xlsx',parts[BOOK])]:
            with self.assertRaises(ReadingError):
                transform(archive({**parts,key:data}),['appendices'])

    def test_without_charts(self):
        report = self.inspect(self.fixture((None,)))
        self.assertEqual(report['errors'], [])
        self.assertNotIn('native_charts', report)
        self.assertEqual(report['embedded'], 1)

    def test_missing_extra_and_modified_parts(self):
        for name in [BOOK, MAIN, LINK]:
            with self.subTest(name=name):
                self.assertTrue(self.inspect({k:v for k,v in self.parts.items() if k!=name})['errors'])
                self.assertTrue(self.inspect({**self.parts, name:self.parts[name]+b' '})['errors'])
        extra = {**self.parts, 'word/embeddings/data9.xlsx':self.parts[BOOK]}
        self.assertTrue(self.inspect(extra)['errors'])

    def test_changed_source_data(self):
        self.md = self.md.replace('| 90 |', '| 89 |')
        self.assertTrue(self.inspect(self.parts)['errors'])

    def test_relationship_type_and_mime(self):
        for name,old in [(RELS,b'/chart"'),('[Content_Types].xml',b'drawingml.chart+xml'),
                         ('[Content_Types].xml',b'spreadsheetml.sheet')]:
            with self.subTest(value=old):
                self.assertIn(old, self.parts[name])
                bad = self.parts[name].replace(old,b'invalid"' if name==RELS else b'invalid')
                self.assertTrue(self.inspect({**self.parts,name:bad})['errors'])

    def test_same_ratio_wrong_size(self):
        root = ET.fromstring(self.parts[DOC])
        size = list(root.iter('{'+WP+'}extent'))[-1]
        for k in ['cx','cy']:
            size.set(k,str(int(size.get(k))//2))
        self.assertTrue(self.inspect({**self.parts,DOC:ET.tostring(root)})['errors'])


if __name__ == '__main__':
    unittest.main()
