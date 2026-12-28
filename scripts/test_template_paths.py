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
        self.assertEqual(self.directory('templates'), self.book/'templates')
        source = self.shared/'example.docx'
        source.touch()
        alias = self.shared/'copy.docx'
        os.link(source, alias)
        self.assertTrue(physical_path(alias).samefile(source))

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
