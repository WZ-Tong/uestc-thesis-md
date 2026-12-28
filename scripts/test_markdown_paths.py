"""Regression checks for split-source paths and Markdown preview citations."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from assemble_md import split_source_notes, SOURCE_NOTES_START, SOURCE_NOTES_END
from markdown_paths import rebase, source_base
from word_media import image_path


class MarkdownPathsTest(unittest.TestCase):
    def test_windows_image_names(self):
        for addr in ('figures/sample.svg', '图件/甲组.png', 'conifer.jpg', 'aux01.svg'):
            with self.subTest(addr=addr):
                self.assertIsNone(image_path(None, addr))
        for name in ('CON', 'prn', 'aux', 'NuL', 'NUL .archive', 'lpt9', 'COM1',
                     'Com¹', 'lPT²', 'COM³', 'CONIN$', 'conout$', 'a*b', 'a<b', 'a\x01b'):
            for addr in (f'{name}.svg', f'{name}/sample.png'):
                with self.subTest(addr=addr), self.assertRaises(ValueError):
                    image_path(None, addr)

    def test_rebase_and_restore(self):
        with TemporaryDirectory() as name:
            root = Path(name)
            source = root / 'chapters'
            text = (
                '![图1-1　示例](../figures/local.svg)\n'
                '![图1-2　占位]()\n'
                '[数据](../data.csv?mode=raw#entry) · [原文](https://example.org/) · [本节](#本节)\n'
                '[素材]: <../source file.md> "题名"\n'
                '`![代码](ignore.svg)`\n'
                '~~~markdown\n![代码块](ignore.svg)\n~~~\n'
                '<!-- ![注释](ignore.svg) -->\n'
            )
            result = rebase(text, source, root, root)
            self.assertEqual(result, text.replace('../', ''))
            self.assertEqual(rebase(result, root, source, root), text)
            with self.assertRaises(ValueError):
                rebase('![图](../../outside.svg)', source, root, root)
            with self.assertRaises(ValueError):
                rebase('![图](../figures/sub/../a.svg)', source, root, root)
            for manifest in ({}, {'source_link_base': 'source'}):
                self.assertEqual(source_base(manifest, source/'ch.md'), source)
            with self.assertRaises(ValueError):
                source_base({'source_link_base': 'draft'}, source/'ch.md')

    def test_strip_preview_notes_only(self):
        text = '# 第一章\n\n引文[^ref-01]。\n'
        block = f'{SOURCE_NOTES_START}\n[^ref-01]: 示例题录\n{SOURCE_NOTES_END}\n'
        self.assertEqual(split_source_notes(text+'\n'+block), (text, '[^ref-01]: 示例题录'))
        self.assertEqual(split_source_notes(text), (text, ''))
        with self.assertRaises(ValueError):
            split_source_notes(text+'\n'+block+'误写正文\n')


if __name__ == '__main__':
    unittest.main()
