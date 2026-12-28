"""Exercise offline chapter statistics on synthetic Markdown only."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chapter_stats import count_prose, html_report, main, publish, report
from private_export import Refusal


SOURCE = """# 第一章 示例
<!-- overview: 不应输出 -->
序言。
## 1.1 第一节
<!-- plan:
不要泄漏这条写作提示。
-->
一二三。<!-- appendix-only -->参见附录A。<!-- /appendix-only -->
### 1.1.1 详情
甲乙。[^ref-99]
<!-- appendix-only -->
补充。
<!-- /appendix-only -->
## 1.2 无正文
"""


class StatsTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "book"
        self.root.mkdir()
        self.manifest = self.root / "manifest.json"
        self.data = dict(
            title="missing-title.md", config="missing-config.json",
            editions={"full": {"include_appendices": True}, "no_appendix": {"include_appendices": False}},
            body=[{"kind": "chapter", "file": "ch.md"},
                  {"kind": "acknowledgements", "file": "missing.md"},
                  {"kind": "appendix", "file": "app.md"}])
        self.save()
        (self.root / "ch.md").write_text(SOURCE, "utf8")
        (self.root / "app.md").write_text("# 附录 A 例\n术语。\n", "utf8")

    def save(self):
        self.manifest.write_text(json.dumps(self.data), "utf8")

    def test_tree(self):
        data = report(self.manifest)
        self.assertEqual(data["summary"]["full"]["chapter"]["prose_han"], 13)
        self.assertEqual(data["summary"]["no_appendix"]["chapter"]["prose_han"], 7)
        self.assertEqual(data["summary"]["full"]["appendix"]["prose_han"], 2)
        self.assertNotIn("appendix", data["summary"]["no_appendix"])
        self.assertEqual(data["comparison"]["chapter"]["paragraphs"], 1)
        self.assertEqual(data["heading_counts"]["chapter"], {1: 1, 2: 2, 3: 1})
        root, section, leaf, empty, appendix = data["nodes"]
        self.assertEqual((section["start"], section["end"]), (4, 13))
        self.assertEqual(section["source"], "ch.md")
        self.assertEqual(leaf["parent"], section["id"])
        self.assertEqual(section["parent"], root["id"])
        self.assertEqual(section["editions"]["full"]["direct"]["prose_han"], 7)
        self.assertEqual(section["editions"]["full"]["total"]["prose_han"], 11)
        self.assertEqual(empty["delta"]["total"]["prose_han"], 0)
        self.assertNotIn("delta", appendix)

    def test_selection_and_single_edition(self):
        (self.root / "app.md").unlink()
        data = report(self.manifest, ["no_appendix"], "1.1")
        self.assertEqual(len(data["nodes"]), 2)
        self.assertIsNone(data["nodes"][0]["parent"])
        self.assertEqual(data["summary"]["no_appendix"]["chapter"]["prose_han"], 5)
        self.assertNotIn("comparison", data)
        self.assertEqual(list(data["source_sha256"]), ["ch.md"])
        with self.assertRaises(ValueError):
            report(self.manifest, ["no_appendix"], "1.10")
        with self.assertRaises(ValueError):
            report(self.manifest, ["unknown"])

    def test_objects(self):
        lines = ["甲**乙**`丙`$甲+乙$[^ref-01][^1]。", "图1-1见式（1-1）。",
                 "注：表注", "![图1-1 图题]()", "**图1-1 图题**", "**表1-1 表题**", "| 表格 |",
                 "<!-- 待绘：说明 -->", "> 【待补】原文", "$$ 公式 $$",
                 "```", "示例", "```", "[^1]: 脚注", "[^ref-01]: 题录"]
        self.assertEqual(count_prose(lines), dict(prose_han=6, paragraphs=2, mixed_units=8))
        self.assertEqual(count_prose(["正文𠀀汉", "A-1 2.0"])["mixed_units"], 6)

    def test_no_source_and_no_script_injection(self):
        (self.root / "ch.md").write_text(SOURCE.replace("示例", "</script><img src=x>"), "utf8")
        data = report(self.manifest)
        html = html_report(data)
        for token in ("不要泄漏", "不应输出", "参见附录A", "甲乙。", str(self.root), "</script><img"):
            self.assertNotIn(token, html)
        self.assertIn(r"\u003c/script\u003e", html)
        self.assertNotIn("innerHTML", html)
        self.assertNotIn("%%CHAPTERS%%", html)

    def test_read_only_and_output(self):
        before = set(self.root.iterdir())
        out = StringIO()
        with redirect_stdout(out):
            main(["--manifest", str(self.manifest)])
        self.assertEqual(set(self.root.iterdir()), before)
        folder = self.root / "counts/next"
        with redirect_stdout(StringIO()):
            main(["--manifest", str(self.manifest), "--out-dir", "counts/next"])
        self.assertEqual({p.name for p in folder.iterdir()}, {"index.html", "chapters.json"})
        self.assertEqual(json.loads((folder / "chapters.json").read_text("utf8")), json.loads(out.getvalue()))
        for path in ("counts/next", "../other", self.root.parent / "outside", "ch.md"):
            with self.subTest(path=path), self.assertRaises((Refusal, ValueError)):
                publish(self.root, path, {})
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            main([])

    def test_forbidden_inputs(self):
        for file in ("../outside.md", "missing.md", "missing-title.md", "C:/test.md", "a.json"):
            self.data["body"][0]["file"] = file
            self.save()
            with self.subTest(file=file), self.assertRaises((Refusal, ValueError)):
                report(self.manifest)


if __name__ == "__main__":
    unittest.main()
