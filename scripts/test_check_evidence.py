"""Synthetic café receipts. No real project, template, or Office required."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import check_evidence as evidence


BODY = """# 第一章 咖啡馆记录

## 1.1 饮品

营业额为12.35 元。订单占比为33.33%。改动后减少2杯。

**表{饮品统计}　饮品统计**

| 饮品 | 时段 | 数量 |
| --- | --- | ---: |
| 拿铁 | 上午 | 1 |
| 拿铁 | 下午 | 3 |

![图{店面}　店面](../art/store.svg)

## 1.2 容量

座位数为4个。
"""

ROW = {'file': 'cups', 'where': {'时段': '上午'}, 'field': '数量'}
SECOND = {**ROW, 'where': {'时段': '下午'}}
TABLE = {'section': '1.1', 'table': '饮品统计', 'column': '数量',
         'row': {'饮品': '拿铁', '时段': '上午'}, 'args': [ROW]}
PERCENT = {'section': '1.1', 'text': '订单占比为{value}。', 'op': 'percent',
           'places': 2, 'unit': '%', 'args': [ROW, SECOND], 'denominator': '3'}
MONEY = {'section': '1.1', 'text': '营业额为{value}。', 'places': 2, 'unit': '元',
         'args': [{'file': 'sales', 'path': ['total']}]}


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = self.p = Path(tmp.name).absolute()
        (p/'chapters').mkdir()
        (p/'art').mkdir()
        self.image = p/'art/store.svg'
        self.image.write_bytes(b'<svg/>')
        self.fig = {'section': '1.1', 'figure': '店面', 'file': 'pic',
                    'sha256': sha256(self.image.read_bytes()).hexdigest()}
        self.src = p/'chapters/ch01.md'
        self.src.write_text(BODY, encoding='utf8')
        self.manifest = p/'manifest.json'
        self.map = p/'mapping.json'
        self.rows = [{'kind': 'chapter', 'file': 'chapters/ch01.md'},
                     {'kind': 'chapter', 'file': 'chapters/ch02.md'},
                     {'kind': 'appendix', 'file': 'appendices/a.md'},
                     {'kind': 'acknowledgements', 'file': 'thanks.md'}]
        self.save()
        self.cups = p/'drinks.csv'
        self.cups.write_text('时段,数量\n上午,1\n下午,3\n', encoding='utf-8-sig')
        self.sales = p/'sales.json'
        self.sales.write_text('{"total":12.345,"items":[{"id":1,"count":4}]}', encoding='utf8')
        self.files = {'cups': self.cups, 'sales': self.sales, 'pic': self.image}

    def save(self, **fields):
        self.manifest.write_text(json.dumps(dict(body=self.rows, **fields)), encoding='utf8')

    def call(self, *checks, status=0, chapter='1', raw=None):
        self.map.write_text(raw or json.dumps({'version': 1, 'checks': checks}), encoding='utf8')
        argv = ['--manifest', str(self.manifest), '--map', str(self.map),
                '--chapter', chapter, '--json']
        for key, file in self.files.items():
            argv += ['--file', key, str(file)]
        out = StringIO()
        with redirect_stdout(out):
            rc = evidence.main(argv)
        text = out.getvalue()
        self.assertEqual(rc, status, text)
        for hidden in (str(self.p), self.p.name, 'store.svg', '12.345', 'drinks.csv', 'DO_NOT_EMIT'):
            self.assertNotIn(hidden, text)
        return json.loads(text)

    def test_selected_facts_and_lines(self):
        seats = {'section': '1.2', 'text': '座位数为{value}个。',
                 'args': [{'file': 'sales', 'path': ['items'], 'where': {'id': '1'}, 'field': 'count'}]}
        diff = {'section': '1.1', 'op': 'difference', 'text': '改动后减少{value}杯。',
                'args': [SECOND, ROW]}
        report = self.call(TABLE, self.fig, MONEY, PERCENT, diff, seats)
        self.assertEqual(report['passed'], 6)
        self.assertEqual(report['checks'][0]['line'], 11)
        self.assertEqual(report['checks'][1]['line'], 14)
        self.assertEqual(report['uncovered'], [{'section': '1', 'kind': 'section'}])

    def test_units_precision_and_ratio(self):
        self.src.write_text(BODY.replace('12.35 元', '12.35 千元').replace('33.33%', '33.3%'), encoding='utf8')
        report = self.call(MONEY, PERCENT, dict(PERCENT, denominator='4'), status=1)
        self.assertEqual([x['status'] for x in report['checks']],
                         ['unit_mismatch', 'value_mismatch', 'denominator_mismatch'])
        self.src.write_text(BODY.replace('12.35 元', '−66.67%').replace('33.33%', '0.33'), encoding='utf8')
        self.call(dict(PERCENT, text=MONEY['text'], op='relative_percent'),
                  dict(PERCENT, op='ratio', args=[ROW, {'constant': '3'}], unit=''))
        self.assertEqual(self.call(dict(PERCENT, args=[ROW, {'constant': '0'}]), status=1)
                         ['checks'][0]['status'], 'zero_denominator')

    def test_adjacent_measurement_before_disambiguation(self):
        spec = dict(MONEY, text='降至{value}，余量充足。', unit='mm')
        template = BODY.replace('营业额为12.35 元。', '杯高降至8 mm，杯宽降至12.35 mm，余量充足。')
        self.src.write_text(template, encoding='utf8')
        self.call(spec)
        for unit in ('cm^2', 'kg·m^-2', 'm/s²', '元/千克', '℃', 'm3'):
            with self.subTest(unit=unit):
                self.src.write_text(template.replace('12.35 mm', '12.35 '+unit), encoding='utf8')
                self.call(dict(spec, unit=unit))
                self.assertEqual(self.call(spec, status=1)['checks'][0]['status'], 'unit_mismatch')
        for value, status in [('12.35 µm²', 'unit_mismatch'), ('−5.60 mm', 'value_mismatch'),
                              ('1 mm，余量充足。杯宽降至12.35 mm', 'target_ambiguous'),
                              ('1 cm，余量充足。杯宽降至12.35 mm', 'target_ambiguous'),
                              ('1到12 mm', 'target_missing')]:
            with self.subTest(value=value):
                self.src.write_text(template.replace('12.35 mm', value), encoding='utf8')
                self.assertEqual(self.call(spec, status=1)['checks'][0]['status'], status)

    def test_no_stale_or_ambiguous_targets(self):
        self.src.write_text(BODY.replace('营业额为12.35 元。', '营业额为1 元。营业额为12.35 元。'),
                            encoding='utf8')
        checks = [MONEY, dict(TABLE, row={'饮品': '拿铁'}), dict(TABLE, section='1.9'),
                  dict(TABLE, column='不存在'), dict(TABLE, table='其他'), dict(TABLE, section='1.2')]
        report = self.call(*checks, status=1)
        self.assertEqual([x['status'] for x in report['checks']],
                         ['target_ambiguous', 'target_row_ambiguous', 'section_missing',
                          'target_column_missing', 'caption_missing', 'caption_missing'])

    def test_data_identity_and_image_binding(self):
        stamp = {'section': '1.1', 'file': 'cups', 'sha256': sha256(self.cups.read_bytes()).hexdigest()}
        self.call(stamp, self.fig)
        self.cups.write_bytes(b'changed')
        self.image.write_bytes(b'changed')
        self.files['other'] = self.p/'art/other.svg'
        self.files['other'].write_bytes(b'<svg/>')
        cases = self.call(stamp, self.fig, dict(self.fig, file='other'), status=1)
        self.assertEqual([x['status'] for x in cases['checks']],
                         ['digest_mismatch', 'digest_mismatch', 'image_binding'])

    def test_hidden_content_and_code_do_not_count(self):
        secret = '营业额为12.35 元。'
        block = '<!-- appendix-only -->\n'+secret+'\n<!-- /appendix-only -->\n'
        body = BODY.replace(secret, block+'<!-- plan: '+secret+' -->\n~~~\n'+secret+'\n~~~\n')
        self.src.write_text(body, encoding='utf8')
        self.assertEqual(self.call(MONEY, status=1)['checks'][0]['status'], 'target_missing')

    def test_open_only_selected_files(self):
        self.files['unused'] = self.p/'profile.json'
        allowed = {self.src, self.cups, self.map, self.manifest}
        def audited(path, **kw):
            self.assertIn(path, allowed)
            return path.read_bytes()
        with patch.object(evidence, 'read', side_effect=audited):
            result = self.call(TABLE, dict(MONEY, section='2.1'))
            self.assertEqual(result['excluded'], 1)
            self.call(dict(TABLE, section='2.1'), status=1)
            self.call(TABLE, chapter='A', status=2)
            self.call(dict(TABLE, args=[dict(ROW, file='unused')]), status=1)
            self.call(dict(TABLE, args=[dict(ROW, file='DO_NOT_EMIT')]), status=1)

    def test_source_keys_and_bad_values(self):
        for data, expected in [('时段,数量\n上午,1\n上午,1\n', 'source_row_ambiguous'),
                               ('时段,数量\n下午,1\n', 'source_row_missing'),
                               ('时段,数量\n上午,DO_NOT_EMIT\n', 'not_numeric'),
                               ('时段,时段\n上午,1\n', 'invalid_input'),
                               ('时段,数量\n上午,=1+0\n', 'invalid_input')]:
            self.cups.write_text(data, encoding='utf8')
            self.assertEqual(self.call(TABLE, status=1)['checks'][0]['status'], expected)
        self.cups.unlink()
        self.assertEqual(self.call(TABLE, status=1)['checks'][0]['status'], 'file_missing')

    def test_malformed_mapping_and_json(self):
        self.call(raw='{"version":1,"version":1,"checks":[{}]}', status=2)
        self.call(raw='{"version":1,"checks":[],"run":"DO_NOT_EMIT"}', status=2)
        for data in ('{"total":12.345,"total":12.345}', '{"total":true}', '{"total":NaN}',
                     '{"total":1e400}', '['*2000):
            self.sales.write_text(data, encoding='utf8')
            self.call(MONEY, status=1)
        self.call(dict(MONEY, op='DO_NOT_EMIT'), status=1)
        self.call(dict(TABLE, args=[{'constant': '1'}]), status=1)
        self.call(dict(TABLE, section='DO_NOT_EMIT'), status=1)

    def test_path_and_role_restrictions(self):
        for name in ('../drinks.csv', 'private.json', 'Profile.JSON', 'image.exe',
                     'backup.exe.json', 'backmatter/data.csv', 'credentials.csv', '//outside/file.csv'):
            self.files['cups'] = name
            with patch.object(evidence, 'read', wraps=evidence.read) as opened:
                self.call(TABLE, status=1)
                self.assertEqual(opened.call_count, 3)
        for target in ('../ch01.md', 'backmatter/thanks.md', 'profile.json', 'chapters/author.md'):
            self.rows[0]['file'] = target
            self.save()
            self.call(TABLE, status=2)
        self.rows[0]['file'] = 'chapters/ch01.md'
        self.rows[2]['file'] = 'chapters/ch01.md'
        self.save()
        self.call(TABLE, status=2)
        self.rows[2]['file'] = 'appendices/a.md'
        self.save(front={'abstract': {'file': 'chapters/ch01.md'}})
        self.call(TABLE, status=2)
        self.rows[0]['enabled'] = False
        self.save()
        self.call(TABLE, status=2)

    def test_section_scope_and_missing_links(self):
        self.src.write_text(BODY.replace('## 1.2', '## 1.1'), encoding='utf8')
        self.call(TABLE, status=2)
        self.src.write_text(BODY.replace('## 1.2', '## 2.1'), encoding='utf8')
        self.call(TABLE, status=2)
        self.src.write_text(BODY.replace('../art/store.svg', 'https://example.invalid/art.svg'), encoding='utf8')
        report = self.call(self.fig, status=1)
        self.assertEqual(report['checks'][0]['status'], 'image_address')
        self.src.write_text(BODY.replace('../art/store.svg', ''), encoding='utf8')
        self.assertEqual(self.call(self.fig, status=1)['checks'][0]['status'], 'image_missing')

    def test_repeated_table_and_panel(self):
        pair = ('![（a）门口](../art/other.svg)\n![（b）窗台](../art/store.svg)\n'
                '**图{店面}　店面**')
        self.src.write_text(BODY.replace('![图{店面}　店面](../art/store.svg)', pair), encoding='utf8')
        self.call(dict(self.fig, panel=2))
        self.call(self.fig, status=1)
        self.call(dict(self.fig, panel=1), status=1)
        self.src.write_text(BODY.replace('## 1.2', '**表{饮品统计}　其他**\n## 1.2'), encoding='utf8')
        self.assertEqual(self.call(TABLE, status=1)['checks'][0]['status'], 'caption_ambiguous')

    def test_cli_errors_and_multiple_chapters(self):
        (self.p/'chapters/ch02.md').write_text('# 第二章 门店\n## 2.1 营业时间\n座位数为4个。', encoding='utf8')
        self.call({'section': '2.1', 'text': '座位数为{value}个。',
                   'args': [{'file': 'sales', 'path': ['items', 0, 'count']}]}, chapter='2')
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(evidence.main(['--DO_NOT_EMIT', 'DO_NOT_EMIT']), 2)
        self.assertNotIn('DO_NOT_EMIT', out.getvalue())

    def test_reparse_and_link_checks_without_platform_privileges(self):
        from types import SimpleNamespace
        import stat
        lstat = Path.lstat
        for fake in (dict(st_mode=stat.S_IFREG, st_nlink=2),
                     dict(st_mode=stat.S_IFLNK, st_nlink=1),
                     dict(st_mode=stat.S_IFREG, st_nlink=1, st_file_attributes=0x400)):
            def probe(path):
                return SimpleNamespace(**fake) if path == self.cups else lstat(path)
            with patch.object(Path, 'lstat', probe):
                report = self.call(TABLE, status=1)
                self.assertNotEqual(report['checks'][0]['status'], 'pass')

    def test_csv_units_revisions_and_missing_coverage(self):
        self.cups.write_text('时段,数量,单位\n上午,1,杯\n下午,3,杯\n', encoding='utf8')
        arg = dict(ROW, where={'时段': '上午', '单位': '杯'})
        report = self.call(dict(TABLE, args=[arg]))
        self.assertTrue(any(x['kind'] == 'figure' for x in report['uncovered']))
        self.cups.write_text('时段,数量,单位\n上午,1,升\n下午,3,升\n', encoding='utf8')
        self.call(dict(TABLE, args=[arg]), status=1)

    def test_hardlink_refused(self):
        link = self.p/'alias.csv'
        try:
            link.hardlink_to(self.cups)
        except OSError:
            self.skipTest('hardlinks unavailable')
        self.files['cups'] = link
        self.call(TABLE, status=1)

    def test_no_link_following(self):
        link = self.p/'alias.csv'
        try:
            link.symlink_to(self.cups)
        except OSError:
            self.skipTest('local symlinks unavailable')
        self.files['cups'] = link
        self.call(TABLE, status=1)


if __name__ == '__main__':
    unittest.main()
