"""Synthetic, offline tests for the two read-only chart source formats."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZIP_DEFLATED, ZipFile

from chart_data import read_table


MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PACKAGE = 'http://schemas.openxmlformats.org/package/2006/relationships'
INDEX = 'xl/workbook.xml'
LINKS = 'xl/_rels/workbook.xml.rels'
PAGE = 'xl/worksheets/chart.xml'
HIDDEN = 'xl/worksheets/other.xml'
STRINGS = 'xl/sharedStrings.xml'


def example():
    xml = (f'<worksheet xmlns="{MAIN}"><sheetData>'
           '<row r="1"><c r="A1" t="s"><v>0</v></c>'
           '<c r="B1" t="inlineStr"><is><t>宽度</t></is></c></row>'
           '<row r="2"><c r="A2" t="inlineStr"><is><r><t>初</t></r><r><t>版</t></r></is></c>'
           '<c r="B2"><v>1.200</v></c></row></sheetData></worksheet>')
    return {
        '[Content_Types].xml': '<Types><Override ContentType="application/xml"/></Types>',
        INDEX: (f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>'
                '<sheet name="备份" state="hidden" r:id="a"/>'
                '<sheet name="比较" r:id="b"/></sheets></workbook>'),
        LINKS: (f'<Relationships xmlns="{PACKAGE}">'
                f'<Relationship Type="{REL}/worksheet" Id="a" Target="worksheets/other.xml"/>'
                f'<Relationship Type="{REL}/worksheet" Id="b" Target="/{PAGE}"/>'
                f'<Relationship Type="{REL}/sharedStrings" Id="s" Target="sharedStrings.xml"/>'
                '</Relationships>'),
        STRINGS: (f'<sst xmlns="{MAIN}"><si><r><t>版</t></r><r><t>次</t></r>'
                  '<rPh><t>pinyin</t></rPh></si></sst>'),
        PAGE: xml,
        HIDDEN: xml.replace('1.200', '-5E-2'),
    }


class TestChartData(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.csv = Path(folder.name) / 'table.CSV'
        self.xlsx = self.csv.with_suffix('.xlsx')

    def write_book(self, parts):
        with ZipFile(self.xlsx, 'w', ZIP_DEFLATED) as book:
            for name, data in parts.items():
                book.writestr(name, data)

    def test_csv_utf8_bom_quotes_and_signed_values(self):
        self.csv.write_bytes('\ufeff 版次 ,宽度,长度\r\n"初,版",-3.2,+4E-5\r\n'.encode())
        self.assertEqual(read_table(str(self.csv)), (['版次', '宽度', '长度'], [['初,版', '-3.2', '+4E-5']]))
        with self.assertRaises(ValueError):
            read_table(self.csv, '比较')

    def test_csv_malformed(self):
        for data in ['', 'a,b', 'a,\n1,2', 'a, a\n1,2', 'a,b\n1', 'a,b\n1,2,3',
                     'a,b\n,', 'a,b\n"open,1', 'a,b\n =1,1', 'a,b\n@SUM(B2),1',
                     'a,b\n-cmd,1', 'a,b\n1,+4+2', 'a,b\n1,\0']:
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.csv.write_bytes(data.encode())
                read_table(self.csv)
        self.csv.write_bytes(b'\xff\xfe')
        with self.assertRaises(ValueError):
            read_table(self.csv)

    def test_xlsx_select_and_preserve(self):
        self.write_book(example())
        original = self.xlsx.read_bytes()
        self.assertEqual(read_table(self.xlsx), (['版次', '宽度'], [['初版', '1.200']]))
        self.assertEqual(read_table(self.xlsx, '备份'), (['版次', '宽度'], [['初版', '-5E-2']]))
        with self.assertRaises(ValueError):
            read_table(self.xlsx, '不存在')
        self.assertEqual(original, self.xlsx.read_bytes())

    def test_inline_only_and_implicit_coordinates(self):
        parts = example()
        del parts[STRINGS]
        parts[LINKS] = parts[LINKS].split(f'<Relationship Type="{REL}/sharedStrings')[0] + '</Relationships>'
        parts[PAGE] = parts[PAGE].replace('t="s"><v>0</v>', 't="inlineStr"><is><t>版次</t></is>')
        parts[PAGE] = parts[PAGE].replace(' r="B2"', '').replace(' r="2"', '')
        self.write_book(parts)
        self.assertEqual(read_table(self.xlsx), (['版次', '宽度'], [['初版', '1.200']]))

    def test_source_errors_and_security(self):
        for name, old, new in [
                (PAGE, 'B2', 'C2'), (PAGE, 'B2', 'A2'), (PAGE, 'B2', 'B3'),
                (PAGE, 'r="2"', 'r="4"'), (PAGE, '<v>0', '<v>-1'), (PAGE, '<v>0', '<v>2'),
                (PAGE, '宽度', '版次'), (PAGE, '宽度', ' '), (PAGE, '宽度', '=cmd'),
                (PAGE, '<v>1.200', '<f>SUM(A2)</f><v>1.200'),
                (HIDDEN, '<v>-5E-2', '<f t="shared"/><v>-5E-2'),
                (PAGE, 'r="B2"', 'r="B2" t="e"'),
                (LINKS, '/'+PAGE, '../..//bad.xml'), (LINKS, '/'+PAGE, 'https://example.invalid'),
                (LINKS, '/'+PAGE, '%2e%2e/secret.xml'), (LINKS, 'Id="b"', 'Id="b" TargetMode="External"'),
                (LINKS, 'Id="b"', 'Id="a"'), (INDEX, 'name="比较"', 'name="备份"'),
                (INDEX, 'name="比较"', 'state="veryHidden" name="比较"'),
                ('[Content_Types].xml', 'application/xml', 'application/vnd.ms-excel.sheet.macroEnabled.main+xml')]:
            with self.subTest(part=name, change=new), self.assertRaises(ValueError):
                parts = example()
                parts[name] = parts[name].replace(old, new)
                self.write_book(parts)
                read_table(self.xlsx)

    def test_no_unsafe_extra_parts(self):
        for name, value in [
                ('xl/vbaProject.bin', b'vba'), ('xl/externalLinks/externalLink1.xml', '<link/>'),
                ('xl/../../bad.xml', '<t/>'), ('/bad.xml', '<t/>'),
                ('xl/drawing.xml', '<t>' + 'X' * 300000 + '</t>'),
                ('xl/_rels/extra.xml.rels', '<Relationship Target="link" TargetMode="External"/>'),
                ('xl/extra.xml', '<!DOCTYPE x [<!ENTITY e "v">]><x>&e;</x>'),
                ('xl/extra.xml', '<!DOCTYPE x><x/>'.encode('utf-16'))]:
            with self.subTest(part=name), self.assertRaises(ValueError):
                self.write_book({**example(), name: value})
                read_table(self.xlsx)

    def test_raw_backslash_in_archive(self):
        # ZipFile.writestr normalizes Windows separators. Change both raw filename fields.
        self.write_book({**example(), 'xl/bad.xml': '<t/>'})
        raw = self.xlsx.read_bytes()
        self.assertEqual(raw.count(b'xl/bad.xml'), 2)
        self.xlsx.write_bytes(raw.replace(b'xl/bad.xml', b'xl\\bad.xml'))
        with self.assertRaises(ValueError):
            read_table(self.xlsx)

    def test_named_formula_and_doctype_in_selected_part(self):
        for name, text in [
                (INDEX, example()[INDEX].replace('</workbook>',
                        '<definedNames><definedName name="X">SUM(A1)</definedName></definedNames></workbook>')),
                (PAGE, '<!DOCTYPE worksheet>' + example()[PAGE])]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.write_book({**example(), name: text})
                read_table(self.xlsx)

    def test_wrong_type_or_truncated(self):
        for path in (self.xlsx, self.xlsx.with_suffix('.xlsm')):
            with self.subTest(path=path.suffix), self.assertRaises(ValueError):
                path.write_bytes(b'PK')
                read_table(path)


if __name__ == '__main__':
    unittest.main()
