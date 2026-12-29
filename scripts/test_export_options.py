"""Offline export option tests on the public starter only."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import word_config as wc
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from test_edition_fixture import enable_dual_editions

import chapter_stats
import assemble_md
from editions import select_editions
from export_editions import main, compare_stats
from word_notes import Notes
from word_parts import WQ, styles


STARTER = Path(__file__).resolve().parents[1] / 'assets/starter'
TEMPLATES = os.getenv('UESTC_TEST_TEMPLATES')


class ExportOptions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'project'
        shutil.copytree(STARTER, self.root)
        self.manifest = self.root / 'manifest.json'
        self.source = enable_dual_editions(self.manifest)
        self.config = self.root / self.source['config']

    def invoke(self, *args, fail=False, entry=main):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                entry(['--manifest', str(self.manifest), *args])
            except SystemExit as exc:
                self.assertTrue(fail, err.getvalue())
                self.assertEqual(exc.code, 2)
                return err.getvalue()
        self.assertFalse(fail, args)
        return out.getvalue()

    def test_short_toc_titles_reach_the_page_tab(self):
        cfg = wc.load(self.config)
        notes = Notes('# 第一章 示例\n正文[^ref-01]。\n# 参考文献\n[^ref-01]: 示例。', cfg)
        for hanging in (0, 840):
            with self.subTest(hanging=hanging):
                # A 42 pt implicit tab catches a two-character title of only 24 pt.
                style = cfg['typography']['paragraph_styles']['TOC1']
                style.update(left=hanging, hanging=hanging)
                xml = styles(cfg, notes)
                for level, expected in enumerate((None, '432', '600', '768'), 1):
                    toc = xml.find(f"{WQ}style[@{WQ}styleId='TOC{level}']/{WQ}pPr")
                    self.assertEqual(toc.find(WQ+'ind').get(WQ+'hanging'), expected)
                    if level == 1:
                        self.assertEqual(toc.find(WQ+'ind').get(WQ+'left'), '0')
                        self.assertEqual(toc.find(WQ+'ind').get(WQ+'firstLine'), '0')
                    tabs = toc.findall(WQ+'tabs/'+WQ+'tab')
                    self.assertEqual([(t.get(WQ+'val'), t.get(WQ+'leader'), t.get(WQ+'pos'))
                                      for t in tabs], [('right', 'middleDot', '8494')])

    def test_choose_by_flag(self):
        yes = dict(include_appendices=True)
        no = dict(include_appendices=False)
        versions = {'full': no, 'complete': yes}
        self.assertEqual(select_editions(versions), ['complete'])
        self.assertEqual(select_editions(versions, ['complete', 'full']), ['complete', 'full'])
        self.assertEqual(select_editions(versions, all_editions=True), list(versions))
        for invalid in [None, {}, {'a': no}, {'a': yes, 'full': yes}, {'a': dict(include_appendices=1)}]:
            with self.assertRaises(ValueError):
                select_editions(invalid)
        for options in (['full', 'full'], ['unknown']):
            with self.assertRaises(ValueError):
                select_editions(versions, options)

    def test_standalone_defaults(self):
        choices = self.source['editions']
        choices['complete'] = dict(choices.pop('full'), draft='custom.md',
                                   outputs=dict(toc='g/t.md', captions='g/c.md'))
        self.manifest.write_text(json.dumps(self.source), 'utf8')
        self.invoke(entry=assemble_md.main)
        for file in ('custom.md', 'g/t.md', 'g/c.md'):
            self.assertTrue((self.root/file).is_file())
        self.assertFalse((self.root/'draft.md').exists())

    def test_explicit_manifest_and_single_assembly(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            main(['--stats-only'])
        for args in [('--edition', 'full', '--edition', 'no_appendix'), ('--all-editions',)]:
            err = self.invoke(*args, fail=True, entry=assemble_md.main)
            self.assertIn('export_editions.py --assemble-only', err)
        self.assertFalse((self.root/'generated').exists())

    def test_missing_inputs_reserved(self):
        self.source['body'].append({'file': 'reserved/a.md', 'kind': 'appendix'})
        self.manifest.write_text(json.dumps(self.source), 'utf8')
        self.invoke('--stats-only', '--edition', 'no_appendix', '--stats-dir', 'reserved/a.md', fail=True)
        self.assertFalse((self.root/'reserved').exists())

    def test_missing_external_configuration(self):
        cfg = wc.load(self.config)
        cfg["structural_sections"] = [{"chapter":1, "titles":["示例"]}]
        self.config.write_text(json.dumps(wc.split(cfg)["word_config.json"]), "utf8")
        self.invoke("--assemble-only", fail=True)
        self.assertFalse((self.root / cfg["paths"]["draft"]).exists())
        self.assertIn("full", json.loads(self.invoke("--stats-only"))["summary"])

    def test_only_stats(self):
        self.config.unlink()
        before = set(self.root.rglob('*'))
        self.assertEqual(list(json.loads(self.invoke('--stats-only'))['summary']), ['full'])
        self.assertTrue(self.invoke('--stats-only', '--format', 'md').lstrip().startswith('#'))
        self.assertEqual(before, set(self.root.rglob('*')))
        text = self.invoke('--stats-only', '--all-editions', '--stats-dir', 'build/counts',
                           '--format', 'csv', '--format', 'md')
        folder = self.root/'build/counts'
        self.assertEqual(set(p.name for p in folder.iterdir()),
                         {'chapters.json', 'chapters.csv', 'chapters.md'})
        self.assertEqual(json.loads(text), json.loads((folder/'chapters.json').read_text('utf8')))
        self.assertEqual(list(json.loads(text)['summary']), list(self.source['editions']))
        self.assertFalse(list(self.root.rglob('*.docx')))

    def test_assembly_and_stats(self):
        data = self.invoke('--assemble-only', '--stats-dir', 'generated/counts')
        self.assertEqual(list(json.loads(data)), ['full'])
        self.assertEqual({p.name for p in (self.root/'generated/counts').iterdir()},{'chapters.json'})
        self.assertFalse(list(self.root.rglob('*.docx')))

    def test_preflight(self):
        (self.root/'used').mkdir()
        before = set(self.root.rglob('*'))
        for dest in ('used', '../outside', 'generated', 'build', 'build/thesis.docx/sub',
                     'validation/no_appendix/sub', 'generated/toc.md', 'word_config.json/sub'):
            self.invoke('--stats-dir', dest, fail=True)
        for dest in ('build', 'validation/no_appendix/sub'):
            self.invoke('--out-dir', dest, fail=True, entry=chapter_stats.main)
        for args in (('--all-editions', '--edition', 'full'), ('--check', '--stats-dir', 'new'),
                     ('--check', '--stats-only'), ('--assemble-only', '--stats-only'),
                     ('--stats-only', '--format', 'csv', '--format', 'md')):
            self.invoke(*args, fail=True)
        self.assertEqual(before, set(self.root.rglob('*')))

    def test_linked_parent(self):
        target, link = self.root.parent/'target', self.root/'link'
        target.mkdir()
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            link.symlink_to(target, target_is_directory=True)
        self.invoke('--assemble-only', '--stats-dir', 'link/child/new', fail=True)
        self.assertFalse((self.root/'generated').exists())
        self.assertFalse(list(target.iterdir()))

    def test_count_disagreement(self):
        with self.assertRaisesRegex(ValueError, 'sample.*23.*20.*3'):
            compare_stats({'sample': {'prose_han': 20}},
                          {'summary': {'sample': {'chapter': {'prose_han': 23}}}})

    @unittest.skipUnless(TEMPLATES, 'Set UESTC_TEST_TEMPLATES to the public template directory')
    def test_word(self):
        cfg = wc.load(self.config)
        cfg['paths']['template_dir'] = str(Path(TEMPLATES).resolve())
        self.config.write_text(json.dumps(cfg), 'utf8')
        for options, names in [((), ['full']), (('--all-editions',), list(self.source['editions']))]:
            with self.subTest(options=options):
                self.manifest = shutil.copytree(self.root, self.root.parent/str(len(names))) / 'manifest.json'
                root = self.manifest.parent
                result = json.loads(self.invoke(*options, '--embed-images', '--stats-dir', 'counts'))
                self.assertEqual(list(result), names)
                self.assertEqual(len(list(root.rglob('*.docx'))), len(names))
                data = json.loads((root/'counts/chapters.json').read_text('utf8'))
                for key in names:
                    audit = self.source['editions'][key].get('audit_dir', cfg['paths']['audit_dir'])
                    word = json.loads((root/audit/'body_stats.json').read_text('utf8'))
                    self.assertEqual(word['current']['prose_han'], data['summary'][key]['chapter']['prose_han'])
                before = {p: p.stat().st_mtime_ns for p in root.rglob('*')}
                self.invoke(*options, '--embed-images', '--check')
                self.assertEqual(before, {p: p.stat().st_mtime_ns for p in root.rglob('*')})


if __name__ == '__main__':
    unittest.main()
