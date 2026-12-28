"""Synthetic media signatures; no image decoder or real thesis inputs."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from figure_audit import audit, export_notes, from_chapters
from private_export import Refusal, decode, encode


class FigureAudit(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.folder = self.root / "figures"
        self.folder.mkdir()
        self.image = self.folder / "a.svg"
        self.image.write_bytes(b"draft")
        self.digest = sha256(b"draft").hexdigest()
        self.row = dict(file="figures/a.svg", sha256=self.digest, figure="sample")
        (self.folder / "index.json").write_bytes(encode({"sample": {}}))
        self.save()

    def save(self):
        (self.folder / "sources.json").write_bytes(encode(dict(records=[self.row])))

    def chapter(self):
        (self.folder / "index.json").unlink()
        chapter = self.root / "chapter.md"
        chapter.write_text("# 第一章 测试\n\n![图{样本}　样本](figures/a.svg)\n"
                           "<!-- 素材 F{样本}｜作用：定位｜看点：图{样本}｜分图：单图｜来源：示例｜边界：示例 -->\n",
                           encoding="utf-8")
        (self.root / "manifest.json").write_bytes(encode(dict(body=[
            dict(kind="chapter", file=chapter.name),
            dict(kind="acknowledgements", file="backmatter/unavailable.md")])))
        self.row["figure"] = "图{样本}"
        self.save()
        return chapter

    def test_derive_without_index_and_preserve_keys(self):
        chapter = self.chapter()
        before = chapter.read_bytes()
        self.assertTrue(audit(self.root)["ok"])
        self.assertFalse((self.root / "build").exists())
        self.assertEqual(export_notes(self.root)["groups"], 1)
        copy = self.root / "build/figure-notes.json"
        self.assertEqual(decode(copy.read_bytes())["图{样本}"]["focus"], "图{样本}")
        self.assertTrue(export_notes(self.root)["ok"])
        self.assertEqual(before, chapter.read_bytes())
        copy.write_bytes(b"manual")
        with self.assertRaises(Refusal):
            export_notes(self.root)
        self.assertEqual(copy.read_bytes(), b"manual")
        self.image.write_bytes(b"changed")
        self.assertFalse(audit(self.root)["ok"])

    def test_starter_round_trip(self):
        import shutil
        from project import STARTER
        root = self.root / "starter"
        shutil.copytree(STARTER, root)
        original = root / "figures/index.json"
        expected = decode(original.read_bytes())
        original.unlink()
        self.assertEqual(from_chapters(root), expected)

    def test_missing_or_unsafe_notes(self):
        chapter = self.chapter()
        chapter.write_bytes(chapter.read_bytes().split(b"<!--")[0])
        with self.assertRaises(Refusal):
            audit(self.root)
        (self.root / "manifest.json").write_bytes(encode(dict(body=[
            dict(kind="chapter", file="source/backmatter/hidden.md")])))
        with self.assertRaises(Refusal):
            export_notes(self.root)
        self.assertFalse((self.root / "build").exists())

    def test_sibling_master(self):
        self.assertEqual(audit(self.root)["masters"], 0)
        self.row["editable"] = dict(file="figures/a.drawio", sha256=self.digest)
        self.save()
        self.assertFalse(audit(self.root)["ok"])
        (self.folder / "a.drawio").write_bytes(b"draft")
        self.assertEqual(audit(self.root)["masters_matched"], 1)
        self.image.write_bytes(b"changed")
        self.assertFalse(audit(self.root)["ok"])

    def test_crop_and_path(self):
        (self.folder / "crops.json").write_bytes(encode({"figures/a.svg": {"sha256":"0"*64}}))
        self.assertEqual(audit(self.root)["issues"][0]["code"], "crop_mismatch")
        self.row["file"] = "figures/../a.svg"
        self.save()
        with self.assertRaises(Refusal):
            audit(self.root)


if __name__ == "__main__":
    unittest.main()
