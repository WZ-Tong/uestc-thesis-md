"""Offline template path checks. No template contents or Word installation required."""
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from build_word import configured_paths
from word_parts import cover_parts, physical_path


class TemplatePathsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.book = self.base / 'books/sample'
        self.book.mkdir(parents=True)
        self.shared = self.base / 'shared/templates'
        self.shared.mkdir(parents=True)

    def directory(self, setting, project='.'):
        cfg = {'paths': {'project_root': project, 'template_dir': setting}}
        return configured_paths(self.book/'config.json', cfg)['template_dir']

    def test_shared_relative_absolute_and_hardlink(self):
        self.assertEqual(self.directory('../../shared/templates'), self.shared)
        self.assertEqual(self.directory(str(self.shared)), self.shared)
        (self.book/'templates').mkdir()
        self.assertEqual(self.directory('templates'), self.book/'templates')
        source = self.shared/'example.docx'
        source.touch()
        alias = self.shared/'copy.docx'
        os.link(source, alias)
        self.assertTrue(physical_path(alias).samefile(source))

    def test_default_pair_and_project_precedence_across_consumers(self):
        from hashlib import sha256
        import private_export as pe
        import checkpoint as cp
        names = ["front.docx", "declaration.docx"]
        hashes = {}
        for name in names:
            raw = name.encode()
            (self.shared / name).write_bytes(raw)
            hashes[name] = sha256(raw).hexdigest()
        cfg = dict(paths={"template_dir":"templates"}, template=dict(
            cover_file=names[0], declaration_file=names[1], sha256=hashes))
        stage = self.base / "staging"
        stage.mkdir()
        with patch.object(pe, "BUNDLED_TEMPLATES", self.shared):
            self.assertEqual(self.directory("templates"), self.shared)
            self.assertEqual(pe.templates(self.book, cfg), self.shared)
            self.assertEqual(cp.stage_templates(self.book, stage, cfg), hashes)
            self.assertFalse((self.book / "templates").exists())
            self.assertEqual(pe.templates(stage, cfg), stage/"templates")
            legacy = self.book / "source/templates"
            legacy.mkdir(parents=True)
            self.assertEqual(self.directory("source/templates"), legacy)
            self.assertEqual(pe.template_dir(self.book, "source/templates"), legacy)
            local = self.book / "templates"
            local.mkdir()
            (local/names[0]).write_bytes(names[0].encode())
            with self.assertRaises(FileNotFoundError):
                pe.templates(self.book, cfg)
            (local/names[1]).write_bytes(b"modified")
            with self.assertRaises(pe.Refusal):
                pe.templates(self.book, cfg)
            (local/names[1]).write_bytes(names[1].encode())
            self.assertEqual(pe.templates(self.book, cfg), local)

    def test_reject_directory_and_ancestor_before_normalizing(self):
        alias = self.book/'alias'
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(self.shared), str(alias))
        else:
            alias.symlink_to(self.shared, target_is_directory=True)
        for setting in ('alias', 'alias/sub', 'alias/../templates', str(alias)):
            with self.subTest(setting=setting), self.assertRaisesRegex(ValueError, '链接'):
                self.directory(setting)
        with self.assertRaisesRegex(ValueError, '链接'):
            self.directory('templates', 'alias')

    def test_reject_linked_file_before_read(self):
        # Windows may not grant permission to create file symlinks.
        fake = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        name = 'cover.docx'
        linked = self.shared/name
        original = Path.lstat
        def inspect(path):
            return fake if path == linked else original(path)
        with patch.object(Path, 'lstat', inspect), patch.object(Path, 'read_bytes') as read:
            with self.assertRaisesRegex(ValueError, '链接'):
                cover_parts(self.shared, {'template': {'cover_file': name}}, '', '')
            read.assert_not_called()

    def test_reject_template_name_escape(self):
        for name in ('../other.docx', str(self.base/'other.docx')):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, '文件名'):
                cover_parts(self.shared, {'template': {'cover_file': name}}, '', '')


if __name__ == '__main__':
    unittest.main()
