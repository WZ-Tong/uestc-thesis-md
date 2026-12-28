"""Integration checks with a synthetic manuscript. No Office or rendering."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

from test_edition_fixture import enable_dual_editions
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import assemble_md
import audit_word
import build_word
import formula_check


STARTER = Path(formula_check.__file__).resolve().parents[1] / 'assets/starter'
TEMPLATES = os.environ.get('UESTC_TEST_TEMPLATES')


class FormulaExportTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / 'work'
        shutil.copytree(STARTER, self.root)
        self.manifest = self.root / 'manifest.json'
        source = json.loads(self.manifest.read_bytes())
        self.chapter = self.root / next(r['file'] for r in source['body'] if r['kind'] == 'chapter')
        self.refs = self.root / next(r['file'] for r in source['body'] if r['kind'] == 'references')
        self.cfg = self.root / source['config']
        paths = json.loads(self.cfg.read_bytes())['paths']
        self.draft = self.root / paths['draft']
        self.docx = self.root / paths['docx']

    def assemble(self, **opts):
        with redirect_stdout(StringIO()):
            assemble_md.assemble(self.manifest, None, opts.pop('check', False), **opts)

    def cli(self, module, *args):
        output = StringIO()
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith('THESIS_')}
        with patch.object(sys, 'argv', [module.__name__, '--config', str(self.cfg), *map(str,args)]), \
                patch.dict(os.environ, env, clear=True), redirect_stdout(output), redirect_stderr(output):
            try:
                status = module.main()
            except SystemExit as e:
                status = e.code
        return status or 0, output.getvalue()

    def test_assembly_and_sync_refuse_before_writing(self):
        enable_dual_editions(self.manifest)
        raw = self.chapter.read_text('utf8') + '\n<!-- plan:\nx=y\n-->\n\n私密内容 x=y。\n'
        saved = raw.replace('\n','\r\n').encode('utf-8-sig')
        self.chapter.write_bytes(saved)
        for opts in ({}, {'edition':'no_appendix'}, {'preview':'sync'}, {'sync_source_citations':True}):
            with self.subTest(opts=opts), self.assertRaises(ValueError) as caught:
                self.assemble(**opts)
            self.assertIn(f'body[0].file 第{len(raw.splitlines())}行 [math-bare]', str(caught.exception))
            self.assertNotIn('私密内容', str(caught.exception))
            self.assertEqual(saved, self.chapter.read_bytes())
            self.assertFalse(self.draft.exists())
            self.assertFalse((self.root / 'generated').exists())

    def test_sync_retains_raw_notes_and_ignores_reference_text(self):
        refs = self.root/"references/metadata.json"
        data = json.loads(refs.read_bytes())
        data["records"]["uestc-thesis"]["citation"] += " x=y https://example.org/?x=y"
        refs.write_text(json.dumps(data), 'utf8')
        source = self.chapter.read_text('utf8') + '\n<!-- plan: x=y -->\n示例 \x60x=y\x60，结果为 $x=y$。\n'
        data = source.replace('\n','\r\n').encode('utf-8-sig')
        self.chapter.write_bytes(data)
        self.assemble(preview='sync')
        synced = self.chapter.read_bytes()
        self.assertTrue(synced.startswith(data))
        self.assertIn(b'[^ref-uestc-thesis]:', synced)
        self.assemble(preview='check')
        self.assemble()
        self.assertEqual(self.chapter.read_bytes(), synced)
        self.assertIn('结果为 $x=y$', self.draft.read_text('utf8'))

    def test_assembly_and_readonly_checks_reject_bare_formula(self):
        self.chapter.write_text(self.chapter.read_text('utf8') + '\n结果为 $x=y$。\n', 'utf8')
        self.assemble(sync_source_citations=True)
        for path in (self.draft, self.chapter):
            path.write_bytes(path.read_bytes().replace(b'$x=y$', b'x=y'))
        before = {p:p.read_bytes() for p in (self.draft, self.chapter)}
        for opts in ({'check':True}, {'preview':'check'}, {}):
            with self.subTest(opts=opts), self.assertRaisesRegex(ValueError, 'math-bare'):
                self.assemble(**opts)
            self.assertEqual(before, {p:p.read_bytes() for p in before})

    def test_direct_build_fails_without_leaking_or_publishing(self):
        for bad in ('私密内容 x=y。', '$x=y$', '$$ x=y $$', '文本 $x=y'):
            self.assemble()
            raw = self.draft.read_text('utf8') + '\n' + bad + '\n'
            self.draft.write_text(raw, 'utf8')
            rc, msg = self.cli(build_word)
            self.assertNotEqual(rc, 0)
            self.assertIn(f'合稿 第{len(raw.splitlines())}行 [math-', msg)
            self.assertNotIn(bad, msg)
            self.assertNotIn(str(self.root), msg)
            self.assertFalse(self.docx.exists())

    @unittest.skipUnless(TEMPLATES, 'Explicit public test templates required')
    def test_native_inline_display_audit_and_strict_check(self):
        cfg = json.loads(self.cfg.read_bytes())
        cfg['paths']['template_dir'] = str(Path(TEMPLATES).resolve())
        self.cfg.write_text(json.dumps(cfg, ensure_ascii=False), 'utf8')
        self.chapter.write_text(self.chapter.read_text('utf8') +
                                '\n' + r'费用为 \$5，计算 $x=\$5$，另有 $a=b$。' + '\n', 'utf8')
        self.assemble()
        rc, msg = self.cli(build_word)
        self.assertEqual(rc, 0, msg)
        with ZipFile(self.docx) as doc:
            root = ET.fromstring(doc.read('word/document.xml'))
        eqs = [''.join(eq.itertext()) for eq in root.iter('{'+build_word.M+'}oMath')]
        self.assertIn('x=$5', eqs)
        self.assertIn('a=b', eqs)
        self.assertIn('n=a+b', eqs)
        self.assertIn('费用为 $5', ''.join(root.itertext()))
        rc, msg = self.cli(audit_word)
        self.assertEqual(rc, 0, msg)
        before = self.docx.read_bytes()
        rc, msg = self.cli(build_word, '--check', self.docx)
        self.assertEqual(rc, 0, msg)
        invalid = self.draft.read_text('utf8').replace('$a=b$', 'qZX41=mZ72')
        self.draft.write_text(invalid, 'utf8')
        rc, msg = self.cli(build_word, '--check', self.docx)
        self.assertNotEqual(rc, 0)
        self.assertIn('math-bare', msg)
        self.assertNotIn('qZX41=mZ72', msg)
        self.assertEqual(before, self.docx.read_bytes())


if __name__ == '__main__':
    unittest.main()
