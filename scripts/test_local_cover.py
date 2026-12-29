"""Only synthetic in-memory inputs. Never search a home or project directory."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import local_cover as lc


CFG = {'cover': {'author': '', 'student_id': '', 'discipline': ''}}
EXAMPLE = {'title_zh': '【示例】甲', 'title_en': '【示例】A',
           'cover': {'author': '【示例】乙', 'student_id': '【示例】001', 'discipline': '【示例】丙'}}
SECRET = 'synthetic-private-canary'


def encode(obj):
    return json.dumps(obj, ensure_ascii=False).encode('utf-8')


class TestLocalCover(unittest.TestCase):
    def test_mixed_values_and_empty_title(self):
        data = {'title_zh': '  题目  ', 'title_en': '   ',
                'cover': {'author': '  ' + SECRET, 'student_id': '  '}}
        raw = b'\xef\xbb\xbf' + encode(data)
        cfg = deepcopy(CFG)
        sample = deepcopy(EXAMPLE)
        result = lc._parse(raw, cfg, sample)
        self.assertEqual(result, {'titles': ('题目', ''),
                                  'cover': dict(EXAMPLE['cover'], author=SECRET),
                                  'stub_count': 2, 'fingerprint': sha256(raw).hexdigest()})
        self.assertEqual(cfg, CFG)
        self.assertEqual(sample, EXAMPLE)
        self.assertNotEqual(result['fingerprint'], lc._parse(encode(data), cfg, sample)['fingerprint'])

    def test_unchanged_example_and_complete(self):
        result = lc._parse(encode(EXAMPLE), CFG, EXAMPLE)
        self.assertEqual(result['titles'], (EXAMPLE['title_zh'], EXAMPLE['title_en']))
        self.assertEqual(result['cover'], EXAMPLE['cover'])
        self.assertEqual(result['stub_count'], 5)
        data = {'title_zh': '甲', 'title_en': 'A', 'cover': dict.fromkeys(CFG['cover'], SECRET)}
        result = lc._parse(encode(data), CFG, EXAMPLE)
        self.assertEqual(result['stub_count'], 0)
        self.assertEqual(result['cover'], data['cover'])

    def test_absent_keys_and_custom_schema(self):
        cfg = {'cover': {'custom': '', 'author': ''}}
        result = lc._parse(b'{}', cfg, EXAMPLE)
        self.assertEqual(result['titles'], ('', ''))
        self.assertEqual(list(result['cover']), ['custom', 'author'])
        self.assertTrue(result['cover']['custom'].startswith(lc.MARK))
        self.assertEqual(result['stub_count'], 2)

    def test_no_private_diagnostics(self):
        for raw in [b'\xff', b'{', b'[]', encode({SECRET: 42}), encode({'cover': {SECRET: SECRET}}),
                    encode({'cover': None}), encode({'cover': [SECRET]}),
                    ('{"%s":1,"%s":2}' % (SECRET, SECRET)).encode()]:
            with self.subTest(raw=raw), self.assertRaises(lc.Refusal) as caught:
                lc._parse(raw, CFG, EXAMPLE)
            self.assertNotIn(SECRET, str(caught.exception))

    def test_field_errors_only_name_public_fields(self):
        for val in (True, 42, None, [SECRET], SECRET + '\t', SECRET + '\n', SECRET + '\u2028',
                    SECRET + '\x00', SECRET + '\ud800', SECRET + '\uffff'):
            for key, data in [('title_en', {'title_en': val}),
                              ('cover.author', {'cover': {'author': val}})]:
                with self.subTest(key=key), self.assertRaises(lc.Refusal) as caught:
                    lc._parse(json.dumps(data).encode(), CFG, EXAMPLE)
                self.assertIn(key, str(caught.exception))
                self.assertNotIn(SECRET, str(caught.exception))

    def test_missing_has_no_fallback_search(self):
        with patch.object(lc, 'ordinary', return_value=None) as probe, \
                patch.object(lc, 'read') as read, patch.object(lc, 'samples') as samples:
            self.assertIsNone(lc.load('synthetic-project', CFG))
            probe.assert_called_once_with(Path('synthetic-project').absolute() / 'profile.json', missing=True)
            read.assert_not_called()
            samples.assert_not_called()

    def test_load_uses_private_file_rules(self):
        raw = encode({'cover': {'author': SECRET}})
        with patch.object(lc, 'ordinary', return_value=SimpleNamespace(st_size=len(raw))), \
                patch.object(lc, 'read', return_value=raw) as read, \
                patch.object(lc, 'samples', return_value=EXAMPLE):
            self.assertEqual(lc.load('synthetic-project', CFG), lc._parse(raw, CFG, EXAMPLE))
            read.assert_called_once_with(Path('synthetic-project').absolute() / 'profile.json', private=True)
            read.side_effect = OSError(SECRET)
            with self.assertRaises(lc.Refusal) as caught:
                lc.load('synthetic-project', CFG)
            self.assertNotIn(SECRET, str(caught.exception))


if __name__ == '__main__':
    unittest.main()
