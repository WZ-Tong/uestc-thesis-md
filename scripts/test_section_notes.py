"""Synthetic public section snapshots. No private source or Word dependencies."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import section_notes as notes
from private_export import Refusal


class SectionNotesTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.manifest = self.root / "manifest.json"
        self.source = self.root / "source/chapters/研究 A.md"
        self.source.parent.mkdir(parents=True)
        self.source.write_text("# 第一章 原理\n<!-- overview: 见图{样品}。 -->\n"
                               "<!-- plan: 核实数量 -->\n<!-- plan: 确认编号 -->\n"
                               "正文不输出。\n![图{样品}　样品](example.png)\n## 1.1 未注释的小节\n", "utf8")
        self.body = dict(kind="chapter", file=self.source.relative_to(self.root).as_posix())
        self.data = dict(body=[self.body, dict(kind="achievements", file="backmatter/private.md")],
                         outline=dict(change="补充原理", front=[dict(heading="# 摘要", summary="前置",
                                                                   plan=["检查术语"])]))

    def test_preview_contains_only_committed_notes(self):
        self.manifest.write_bytes(notes.encode(self.data))
        original = self.source.read_bytes()
        inventory = set(self.root.rglob("*"))
        docs = notes.documents(self.root)
        self.assertEqual(set(docs), {"notes.json"})
        model = notes.decode(docs["notes.json"])
        text = notes.legacy_markdown(model).decode()
        self.assertEqual(model["sections"][0]["plan"], ["检查术语"])
        self.assertEqual(model["sections"][1]["plan"], ["核实数量","确认编号"])
        self.assertEqual(model["sections"][1]["overview"], ["见图1-1。"])
        self.assertEqual(model["sections"][2]["start"], 7)
        self.assertIn("../../source/chapters/%E7%A0%94%E7%A9%B6%20A.md#L7", text)
        self.assertEqual(text.count("**计划**"),3)
        for value in ("正文不输出", "批注", "private.md", str(self.root)):
            self.assertNotIn(value, text+str(model))
        self.assertEqual(set(self.root.rglob("*")),inventory)
        self.assertEqual(self.source.read_bytes(), original)

    def test_original_manifest_lines_and_skipped_appendix(self):
        from build_scope import select
        self.data["outline"]["front"].insert(0, dict(heading="# 图目录", summary="不含此项"))
        self.data["body"].append(dict(kind="appendix",file="source/appendices/unavailable.md"))
        original = notes.encode(self.data)
        self.manifest.write_bytes(original)
        expected = notes.documents(self.root)
        self.assertNotIn("不含此项", str(notes.decode(expected["notes.json"])))
        line = next(n for n,text in enumerate(original.decode().splitlines(),1) if "# 摘要" in text)
        self.assertEqual(notes.decode(expected["notes.json"])["sections"][0]["start"], line)
        self.manifest.write_bytes(notes.encode(select(self.data)))
        self.assertEqual(notes.documents(self.root,complete=True,source_manifest=original), expected)

    def test_reject_nonpublic_paths(self):
        for path in ("backmatter/private.md", "source/chapters/../secret.md", "profile.json"):
            self.body["file"] = path
            self.manifest.write_bytes(notes.encode(self.data))
            with self.assertRaises(Refusal):
                notes.documents(self.root)


if __name__ == "__main__":
    unittest.main()
