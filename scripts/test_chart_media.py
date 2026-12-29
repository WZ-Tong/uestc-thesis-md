"""Offline DOCX integration tests for Markdown tables and direct chart sources."""
from hashlib import sha256
import json
import re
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
KINDS = ('column','bar','line','area','stacked_column','stacked_bar','pie','doughnut','scatter')
BOTH_MODES = ('column','bar','line','area')
TABLE = """**表1-1　图书馆借阅记录**

| 类别 | 借出 | 归还 |
| --- | ---: | ---: |
| 周一 | 100 | 80 |
| 周二 | 90 | 78 |
| 周三 | 105 | 73 |"""
MARKER = ('<!-- 图表：{"table":"表1-1","category":"类别","series":["借出","归还"],'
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

    def fixture(self, assets, mode='relative_percent', chart_kind=None, style='print', options=None):
        pkg = Package("示例")
        doc = ET.Element(W+'document')
        body = child(doc, 'body')
        labels=['周一','周二','周三']
        table=TABLE
        if chart_kind=='scatter':
            # A repeated, negative X coordinate must survive as a number, not a category.
            labels=['-2.5','1.25','-2.5']
            table=table.replace('类别','气温（℃）')
            for day,x in zip(('周一','周二','周三'),labels):
                table=table.replace(day,x)
        md = [table]
        filenames = []
        for i,kind in enumerate(assets, 1):
            path = self.root/f'figure{i}.{kind or "svg"}'
            filenames.append(path)
            marker = MARKER.replace('relative_percent',mode).replace('"print"',f'"{style}"')
            if chart_kind:
                marker = marker.replace('"style":',f'"kind":"{chart_kind}","style":')
            if mode=='values':
                marker=marker.replace('相对变化率（%）','图书馆借阅量（册）')
            if chart_kind in ('pie','doughnut'):
                marker=marker.replace('["借出","归还"]','["借出"]')
            category='气温（℃）' if chart_kind=='scatter' else '类别'
            marker=marker.replace('类别',category)
            if kind == 'csv':
                path.write_text(f'{category},借出,归还\n{labels[0]},100,80\n{labels[1]},90,78\n', encoding='utf8')
            elif kind == 'xlsx':
                spec = dict(mode='values',style='mono',axis_title='图书馆借阅量（册）',categories=labels[:2],
                            series=[dict(name='借出',values=[100,90]),dict(name='归还',values=[80,78])])
                if chart_kind=='scatter':
                    spec.update(kind='scatter',x_title=category)
                path.write_bytes(chart_parts(spec,2)[BOOK])
            else:
                path.write_text(SVG if kind else ORDINARY, encoding='utf8')
            if kind != 'svg':
                marker = marker.replace('"table":"表1-1",','')
            if options:
                cfg=json.loads(marker[marker.index('{'):marker.rindex('}')+1])
                marker='<!-- 图表：'+json.dumps({**cfg,**options},ensure_ascii=False)+' -->'
            md.append((marker+'\n' if kind else '')+f'![图1-{i}　示例{i}]({path.name})')
        self.md = '\n\n'.join(md)
        self.source.write_text(self.md, encoding='utf8')
        specs = chart_specs(self.md,base=self.root,chart_style=self.config.get('chart_style','auto'))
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

    def test_relative_chart_range_retains_workbook_baseline(self):
        from io import BytesIO
        from media_audit import chart_ranges
        spec = chart_specs(self.md,base=self.root)['1-2']
        plot = ET.fromstring(self.parts[MAIN])
        with ZipFile(BytesIO(self.parts[BOOK])) as book:
            sheet = ET.fromstring(book.read('xl/worksheets/sheet1.xml'))
        counts = chart_ranges(plot,sheet,spec)
        self.assertEqual(counts,dict(workbook_data_rows=3,chart_first_row=3,chart_points_per_series=2))
        native = self.inspect(self.parts)['images'][1]
        for k,v in counts.items():
            self.assertEqual(native[k],v)
        self.assertIn(b'Data!$A$3:$A$4',self.parts[MAIN])
        self.assertIn(b'Data!$D$3:$D$4',self.parts[MAIN])
        for old,new in [(b'Data!$A$3',b'Data!$A$2'),(b'Data!$D$3',b'Data!$D$2'),
                        (b'<c:ptCount val="2"',b'<c:ptCount val="3"')]:
            changed=self.parts[MAIN].replace(old,new)
            with self.assertRaises(ValueError):
                chart_ranges(ET.fromstring(changed),sheet,spec)
        self.assertEqual(sheet.find(".//{*}c[@r='B2']/{*}v").text,'100')
        baseline=sheet.find(".//{*}c[@r='D2']")
        baseline.remove(baseline.find('{*}f'))
        with self.assertRaises(ValueError):
            chart_ranges(plot,sheet,spec)

    def test_absolute_chart_keeps_first_category(self):
        parts=self.fixture(('svg',),mode='values')
        report=self.inspect(parts)
        self.assertEqual(report['errors'],[])
        native=report['images'][0]
        self.assertEqual(native['chart_first_row'],2)
        self.assertEqual(native['chart_points_per_series'],3)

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
        (self.root/'figure1.csv').write_text('类别,借出,归还\n甲,100,80\n乙,85,79\n', encoding='utf8')
        self.config['image_max_mm'] = [150,130]
        self.assertTrue(self.inspect(parts)['errors'])

    def test_direct_sources_require_single_figure_marker(self):
        for ext in ('csv','xlsx'):
            with self.assertRaises(ValueError):
                chart_specs(f'![图1-1　数据](a.{ext})')
            with self.assertRaises(ValueError):
                chart_specs(f'<!-- 分图 F1-1 rows=1,1 -->\n![（a）甲](a.{ext})\n![（b）乙](b.svg)\n**图1-1　比较**')

    def test_reading_copy_chart_dependency_scope(self):
        for kind in KINDS:
            for mode in (('relative_percent','values') if kind in BOTH_MODES else ('values',)):
                for style in ('mono','print'):
                    with self.subTest(kind=kind,mode=mode,style=style):
                        source = self.fixture(('svg','svg'),mode,kind,style)
                        self.assertEqual(self.inspect(source)['errors'],[])
                        self.check_chart_copy(source,kind,mode)

    def check_chart_copy(self, source, kind, mode, visual_edits=()):
        from io import BytesIO
        from reading_copy import transform, ReadingError, CONTENT, xml, parse, text as visible
        from test_reading_copy import fixture
        with ZipFile(BytesIO(fixture())) as z:
            parts = {n:z.read(n) for n in z.namelist()}
        doc = parse(parts[DOC])
        target = next(p for p in doc.iter(W+'p') if visible(p).startswith('ChapterOnly'))
        native = parse(source[DOC])
        drawing = list(native.iter(W+'drawing'))[-1]
        child(target,'r').append(drawing)
        parts[DOC] = xml(doc)
        refs = parse(parts[RELS])
        refs.extend(r for r in parse(source[RELS]) if r.get('Id')=='rChart2')
        parts[RELS] = xml(refs)
        types = parse(parts[CONTENT])
        types.extend(r for r in parse(source[CONTENT]) if r.get('Extension')=='rels' or
                     r.get('PartName') in ('/'+MAIN,'/'+BOOK))
        parts[CONTENT] = xml(types)
        for n in (MAIN, BOOK, LINK):
            parts[n] = source[n]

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
        for edit in visual_edits:
            self.assertNotEqual(edit,parts[MAIN])
            self.assertTrue(self.inspect({**source,MAIN:edit})['errors'])
            with self.assertRaises(ReadingError):
                transform(archive({**parts,MAIN:edit}),['appendices'])
        if kind in ('line','area'):
            altered=parts[MAIN].replace(b'<c:grouping val="standard"', b'<c:grouping val="stacked"')
        elif kind.startswith('stacked_'):
            altered=parts[MAIN].replace(b'<c:grouping val="stacked"', b'<c:grouping val="clustered"')
        elif kind in ('pie','doughnut'):
            altered=parts[MAIN].replace(b'<c:dPt>', b'<c:dPt><c:explosion val="90"/>',1)
        elif kind=='scatter':
            altered=parts[MAIN].replace(b'<c:v>-2.5</c:v>', b'<c:v>2.5</c:v>',1)
        elif kind in ('column','bar'):
            before,after=(b'col',b'bar') if kind=='column' else (b'bar',b'col')
            altered=parts[MAIN].replace(b'<c:barDir val="'+before+b'"',b'<c:barDir val="'+after+b'"')
        else:
            self.fail('unsupported test chart')
        self.assertNotEqual(altered,parts[MAIN])
        self.assertTrue(self.inspect({**source,MAIN:altered})['errors'])
        first,wrong=(b'3',b'2') if mode=='relative_percent' else (b'2',b'3')
        for key,data in [(BOOK,parts[BOOK]+b' '),(MAIN,parts[MAIN]+b' '),(MAIN,altered),
                         (MAIN,parts[MAIN].replace(b'Data!$A$'+first,b'Data!$A$'+wrong)),
                         (LINK,parts[LINK].replace(b'Target=',b'TargetMode="External" Target=')),
                         ('word/embeddings/data20.xlsx',parts[BOOK])]:
            with self.assertRaises(ReadingError):
                transform(archive({**parts,key:data}),['appendices'])

    def test_reading_copy_accepts_only_exact_legacy_palette(self):
        version = b' palette="2"'
        for kind in ('column','line','pie','scatter'):
            with self.subTest(kind=kind):
                source = self.fixture(('svg','svg'),'values',kind)
                current = source[MAIN]
                self.assertIn(version, current)
                # Encode the known prior fixture independently of the current renderer.
                colors = ((b'2278D7', b'214568'), (b'EA5D4B', b'177866')) if kind in ('line','scatter') else (
                    (b'287CD8', b'214568'), (b'F26A59', b'438E86'), (b'F8CB43', b'F1C578'))
                prior = current.replace(version,b'')
                for new, old in colors:
                    prior = prior.replace(new,old)
                self.assertNotIn(version, prior)
                edits = [prior.replace(b'214568',b'224568'), current.replace(version,b''),
                         current.replace(version,b' palette="3"'),
                         current.replace(colors[0][0],colors[0][1])]
                self.check_chart_copy({**source,MAIN:prior},kind,'values',edits)

    def test_visual_styles_remain_bound_to_chart_and_workbook(self):
        from word_chart import read_options
        for kind in KINDS:
            filled=kind not in ('line','scatter')
            colors=['#123c57','#6ba167','#db8b44'][:3 if kind in ('pie','doughnut') else 2]
            options=dict(colors=colors,patterns=filled)
            with self.subTest(kind=kind):
                source=self.fixture(('svg','svg'),'values',kind,options=options)
                self.assertEqual(self.inspect(source)['errors'],[])
                raw=source[MAIN]
                plot=ET.fromstring(raw)
                self.assertEqual(read_options(plot),
                                 dict(style='print',colors=[s.upper() for s in colors],patterns=filled))
                edits=[raw.replace(b'val="123C57"',b'val="998877"'),
                       raw.replace(b'<c:legendPos val="b"',b'<c:legendPos val="t"'),
                       raw.replace('借出'.encode(),'续借'.encode(),1)]
                if filled:
                    edits.append(re.sub(br'<a:pattFill prst="[^"]+"',b'<a:pattFill prst="pct95"',raw,count=1))
                else:
                    edits.append(re.sub(br'<c:symbol val="[^"]+"',b'<c:symbol val="star"',raw,count=1))
                    if kind=='line':
                        edits.append(re.sub(br'<a:prstDash val="[^"]+"',b'<a:prstDash val="sysDot"',raw,count=1))
                self.check_chart_copy(source,kind,'values',edits)

    def test_global_style_selection_binds_export_and_inspection(self):
        from word_chart import read_options
        options=dict(colors=['#125577','#135678'],patterns=False)
        for assets in [('svg','svg'),('csv','xlsx')]:
            with self.subTest(assets=assets):
                self.config['chart_style']='auto'
                custom=self.fixture(assets,'values','column','print',options)
                original=self.source.read_bytes()
                self.assertEqual(read_options(ET.fromstring(custom[MAIN])),dict(style='print',**options))
                auto=self.inspect(custom)
                self.assertEqual(auto['errors'],[])
                self.assertTrue(auto['images'][1]['color_warnings'])
                self.config['chart_style']='mono'
                self.assertTrue(self.inspect(custom)['errors'])
                mono=self.fixture(assets,'values','column','print',options)
                self.assertEqual(original,self.source.read_bytes())
                self.assertEqual(read_options(ET.fromstring(mono[MAIN])),dict(style='mono'))
                self.assertIn(b'<a:pattFill',mono[MAIN])
                self.assertNotIn(b'125577',mono[MAIN])
                self.assertEqual(mono[BOOK],custom[BOOK])
                report=self.inspect(mono)
                self.assertEqual(report['errors'],[])
                self.assertEqual(report['images'][1]['color_warnings'],[])
                self.check_chart_copy(mono,'column','values')
                self.config['chart_style']='auto'
                self.assertTrue(self.inspect(mono)['errors'])
                self.assertEqual(custom[MAIN],self.fixture(assets,'values','column','print',options)[MAIN])
                self.config['chart_style']='print'
                printed=self.fixture(assets,'values','column','mono',dict(colors=['#101010','#808080'],patterns=True))
                self.assertEqual(read_options(ET.fromstring(printed[MAIN])),dict(style='print'))
                self.assertNotIn(b'<a:pattFill',printed[MAIN])
                self.assertEqual(self.inspect(printed)['errors'],[])

    def test_custom_gray_and_source_style_mismatch(self):
        from io import BytesIO
        from media_audit import chart_ranges
        from word_chart import read_options
        options=dict(colors=['#121212','#888888'])
        source=self.fixture(('csv','xlsx'),'values','bar','mono',options)
        self.assertEqual(self.inspect(source)['errors'],[])
        plot=ET.fromstring(source[MAIN])
        self.assertEqual(read_options(plot),dict(style='mono',**options))
        self.assertEqual(len(plot.findall('.//{*}ser/{*}spPr/{*}pattFill')),2)
        spec=chart_specs(self.md,base=self.root)['1-2']
        with ZipFile(BytesIO(source[BOOK])) as book:
            sheet=ET.fromstring(book.read('xl/worksheets/sheet1.xml'))
        for changes in [dict(style='print'),dict(colors=['#171717','#888888']),dict(patterns=True)]:
            with self.assertRaises(ValueError):
                chart_ranges(plot,sheet,dict(spec,**changes))
        for needle in ['.//{*}tx/{*}strRef/{*}f','.//{*}tx/{*}strRef/{*}strCache/{*}pt/{*}v']:
            bad=ET.fromstring(source[MAIN])
            bad.find(needle).text='续借'
            with self.assertRaises(ValueError):
                chart_ranges(bad,sheet,spec)
        self.md=self.md.replace('#121212','#171717')
        self.assertTrue(self.inspect(source)['errors'])

    def test_print_contrast_warnings(self):
        from word_chart import color_warnings
        for kind in ('column','line','scatter'):
            options=dict(colors=['#EEEEEE','#F6F6F6'])
            source=self.fixture(('csv','xlsx'),'values',kind,options=options)
            report=self.inspect(source)
            self.assertEqual(report['errors'],[])
            spec=chart_specs(self.md,base=self.root)['1-2']
            warnings=report['images'][1]['color_warnings']
            self.assertEqual(warnings,color_warnings(spec))
            self.assertTrue(all(set(w)=={'first','second','gap'} for w in warnings))
            self.assertIn({'first':1,'second':2,'gap':8},warnings)
            self.assertTrue(any(0 in (w['first'],w['second']) for w in warnings))

    def test_chart_type_and_direction_are_source_bound(self):
        from io import BytesIO
        from media_audit import chart_ranges
        for kind in KINDS:
            parts=self.fixture(('csv','xlsx'),mode='values',chart_kind=kind)
            self.assertEqual(self.inspect(parts)['errors'],[])
            spec=chart_specs(self.md,base=self.root)['1-2']
            self.assertEqual(spec['kind'],kind)
            with ZipFile(BytesIO(parts[BOOK])) as book:
                sheet=ET.fromstring(book.read('xl/worksheets/sheet1.xml'))
            plot=ET.fromstring(parts[MAIN])
            for other in set(KINDS)-{kind}:
                with self.assertRaises(ValueError):
                    chart_ranges(plot,sheet,dict(spec,kind=other))
            area=plot.find('.//{*}plotArea')
            ET.SubElement(area,'{'+CHART+'}lineChart')
            with self.assertRaises(ValueError):
                chart_ranges(plot,sheet,spec)

    def test_scatter_axes_and_cached_coordinates(self):
        from io import BytesIO
        from media_audit import chart_ranges
        parts=self.fixture(('svg','svg'),mode='values',chart_kind='scatter')
        spec=chart_specs(self.md,base=self.root)['1-2']
        self.assertEqual(spec['categories'],['-2.5','1.25','-2.5'])
        self.assertEqual(spec['x_title'],'气温（℃）')
        with ZipFile(BytesIO(parts[BOOK])) as book:
            data=book.read('xl/worksheets/sheet1.xml')
        sheet=ET.fromstring(data)
        plot=ET.fromstring(parts[MAIN])
        self.assertEqual(len(plot.findall('.//{*}valAx')),2)
        self.assertEqual(len(plot.findall('.//{*}xVal/{*}numRef')),2)
        self.assertEqual(len(plot.findall('.//{*}yVal/{*}numRef')),2)
        self.assertEqual(sheet.find(".//{*}c[@r='A2']/{*}v").text,'-2.5')
        for tag in ('xVal','yVal'):
            for child_tag in ('f','numCache/{*}pt/{*}v'):
                bad=ET.fromstring(parts[MAIN])
                bad.find('.//{*}'+tag+'/{*}numRef/{*}'+child_tag).text='0'
                with self.assertRaises(ValueError):
                    chart_ranges(bad,sheet,spec)
        for cell in ("A1","A2"):
            changed=ET.fromstring(data)
            target=changed.find(".//{*}c[@r='"+cell+"']")
            target.find('{*}is/{*}t' if cell=='A1' else '{*}v').text='0'
            with self.assertRaises(ValueError):
                chart_ranges(plot,changed,spec)
        with self.assertRaises(ValueError):
            chart_ranges(plot,sheet,dict(spec,x_title='湿度（%）'))

    def test_circular_charts_are_single_series_with_nonnegative_shares(self):
        for kind in ('pie','doughnut'):
            self.fixture(('svg','svg'),mode='values',chart_kind=kind)
            for bad in [self.md.replace('["借出"]','["借出","归还"]'),
                        self.md.replace('100 |','-1 |'),
                        self.md.replace('100 |','0 |').replace('90 |','0 |').replace('105 |','0 |'),
                        self.md.replace('"values"','"relative_percent"')]:
                self.assertNotEqual(self.md,bad)
                with self.assertRaises(ValueError):
                    chart_specs(bad,base=self.root)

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
