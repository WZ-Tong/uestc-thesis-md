"""Exercise offline chapter statistics on synthetic Markdown only."""
from contextlib import redirect_stderr, redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chapter_stats import count_prose, main, preflight, publish, report, serialize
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
        data = report(self.manifest, all_editions=True)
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

    def test_objects_citations_and_projection(self):
        text = r"""# 第一章 示例
<!-- overview: 说明了测试条件。 -->
重复[^ref-A]。参见图{组}、表{测量}及式{关系}。
![图{待绘}　待绘图]()
<!-- 分图 F{组} rows=2 -->
![(a) 甲](a.svg)
![(b) 乙]()
**图{组}　结果对照**
**表{测量}　测量记录**
$$y=x\tag{关系}$$
$$a=b$$
> 【待补】结果
## 1.1 分析
引文[^ref-A][^ref-B]。<!-- appendix-only -->补充[^ref-C]。<!-- /appendix-only -->
![图{已绘}　样例](missing.svg)
### 1.1.1 子节
复引[^ref-A]。[^1]
[^1]: 脚注[^ref-secret]
[^ref-secret]: 声明
<!-- 注释[^ref-secret]
![图{组}　注释内重复图题]()
**表1-1 注释内数字题注**
> 【待补】不显示
-->
~~~
![图1-2 假图]()
**表1-1 假表**
$$x=y\tag{1-1}$$
> 【待补】假行
[^ref-secret]
~~~
行内 `[^ref-secret]` 与 $[^ref-secret]$。<!-- [^ref-secret] -->
"""
        (self.root / "ch.md").write_text(text, "utf8")
        (self.root / "app.md").write_text("# 附录 A 例\n复引[^ref-A]，追加[^ref-D]。\n", "utf8")
        data = report(self.manifest, all_editions=True)
        root, section = data["nodes"][:2]
        self.assertEqual(root["overview_status"], "ok")
        self.assertEqual(section["overview_status"], "missing")
        full = root["editions"]["full"]
        self.assertEqual(full["direct"]["figures"], 2)
        self.assertEqual(full["total"]["figures"], 3)
        self.assertEqual(full["total"]["figures_pending"], 2)
        for key in ("tables", "equations", "stubs"):
            self.assertEqual(full["total"][key], 1)
        self.assertEqual(full["total"]["citations"], 5)
        self.assertEqual(full["total"]["unique_citations"], 3)
        self.assertEqual(data["summary"]["full"]["combined"]["unique_citations"], 4)
        self.assertEqual(data["summary"]["no_appendix"]["chapter"]["unique_citations"], 2)
        self.assertEqual(root["delta"]["total"]["unique_citations"], 1)
        self.assertNotIn("ref-secret", serialize(data))
        self.assertNotIn("ref-A", serialize(data))
        self.assertIn("去重文献", serialize(data, "md"))
        row = next(csv.DictReader(StringIO(serialize(data, "csv"))))
        self.assertEqual(row["total_figures_pending"], "2")
        subset = report(self.manifest, section="1.1")["summary"]["full"]["chapter"]
        self.assertEqual((subset["figures"], subset["citations"], subset["unique_citations"]), (1,4,3))

    def test_multiple_chapters_and_overview_states(self):
        self.data["body"].insert(1, {"kind":"chapter", "file":"ch2.md"})
        self.save()
        (self.root / "ch2.md").write_text(
            "# 第二章 分析\n<!-- overview: 分析 -->\n正文[^ref-99]。\n"
            "## 2.1 方法\n<!-- overview: 待补 -->\n对照[^ref-other]。\n", "utf8")
        data = report(self.manifest)
        self.assertEqual(data["summary"]["full"]["chapter"]["citations"], 3)
        self.assertEqual(data["summary"]["full"]["chapter"]["unique_citations"], 2)
        self.assertEqual([n["overview_status"] for n in data["nodes"] if n["source"]=="ch2.md"],
                         ["repeated_title", "placeholder"])

    def test_public_labels_and_comparison(self):
        for order in (["full", "no_appendix"], ["no_appendix", "full"]):
            data = report(self.manifest, order)
            md = serialize(data, "md")
            self.assertIn("完整版的正文比无附录版多 6 个汉字", md)
            self.assertIn("| 正文 |", md)
            self.assertIn("| 附录 |", md)
            self.assertNotIn("full", md)
            self.assertNotIn("no_appendix", md)
            self.assertEqual(list(json.loads(serialize(data))["editions"]), order)
            data["summary"]["full"]["chapter"]["prose_han"] = 7
            self.assertIn("两版正文汉字数相同", serialize(data, "md"))
        self.assertNotIn("无附录版", serialize(report(self.manifest), "md"))
        self.data["editions"] = {"one": {"include_appendices": False},
                                 "two": {"include_appendices": True},
                                 "three": {"include_appendices": True}}
        self.save()
        data = report(self.manifest, all_editions=True)
        for name in ("无附录版", "完整版 1", "完整版 2"):
            self.assertIn(name, serialize(data, "md"))

    def test_json_includes_heading_but_not_source_or_private_notes(self):
        (self.root / "ch.md").write_text(SOURCE.replace("示例", "安全标题"), "utf8")
        payload = serialize(report(self.manifest))
        for token in ("不要泄漏", "不应输出", "参见附录A", "甲乙。", str(self.root)):
            self.assertNotIn(token, payload)
        self.assertIn("安全标题",payload)
        with self.assertRaises(ValueError):
            serialize(report(self.manifest),"html")

    def test_read_only_and_output(self):
        before = set(self.root.iterdir())
        out = StringIO()
        with redirect_stdout(out):
            main(["--manifest", str(self.manifest)])
        self.assertEqual(set(self.root.iterdir()), before)
        folder = self.root / "counts/next"
        with redirect_stdout(StringIO()):
            main(["--manifest", str(self.manifest), "--out-dir", "counts/next"])
        self.assertEqual({p.name for p in folder.iterdir()}, {"chapters.json"})
        self.assertEqual(json.loads((folder / "chapters.json").read_text("utf8")), json.loads(out.getvalue()))
        for path in ("counts/next", "../other", self.root.parent / "outside", "ch.md"):
            with self.subTest(path=path), self.assertRaises((Refusal, ValueError)):
                publish(self.root, path, {})
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            main([])

    def test_edition_flags_not_names(self):
        self.data["editions"] = {"full": {"include_appendices": False},
                                 "bound": {"include_appendices": True}}
        self.save()
        self.assertEqual(report(self.manifest)["editions"], {"bound": True})
        selected = report(self.manifest, ["bound", "full"])
        self.assertEqual(list(selected["summary"]), ["bound", "full"])
        self.assertEqual(selected["comparison"]["chapter"]["prose_han"], 6)
        for options in ({}, {"missing": {"include_appendices": False}},
                        {"a": {"include_appendices": True}, "b": {"include_appendices": True}}):
            self.data["editions"] = options
            self.save()
            with self.assertRaises(ValueError):
                report(self.manifest)
        del self.data["editions"]
        self.save()
        with self.assertRaises(ValueError):
            report(self.manifest)

    def test_manifest_labels_and_note_override(self):
        self.data["captions"] = {"table": "数据表", "figure": "示意图"}
        self.save()
        (self.root / "ch.md").write_text(
            "# 第三章 例\n**数据表3-1 例**\n**示意图3-1 图**\n说明：表注\n$x$有变量。\n", "utf8")
        stats = report(self.manifest, table_note="说明：")
        metrics = next(iter(stats["summary"].values()))["chapter"]
        self.assertEqual((metrics["prose_han"], metrics["paragraphs"]), (3, 1))

    def test_table_note_precedence(self):
        self.data["captions"] = {"table_note": "备注："}
        self.save()
        (self.root / "ch.md").write_text("# 第一章 例\n备注：说明\n短注：例\n", "utf8")
        for override, expected in ((None, 3), ("短注：", 4)):
            data = report(self.manifest, table_note=override)
            self.assertEqual(next(iter(data["summary"].values()))["chapter"]["prose_han"], expected)

    def test_formats_and_preflight(self):
        target = self.root / "results/next"
        self.assertEqual(preflight(self.root, "results/next"), target)
        self.assertFalse(target.parent.exists())
        base = ["--manifest", str(self.manifest)]
        with redirect_stdout(StringIO()):
            main([*base, "--all-editions", "--out-dir", str(target), "--format", "csv", "--format", "md"])
        self.assertEqual({p.name for p in target.iterdir()},
                         {"chapters.json", "chapters.csv", "chapters.md"})
        data = json.loads((target / "chapters.json").read_text("utf8"))
        self.assertTrue((target / "chapters.csv").read_bytes().startswith(b"\xef\xbb\xbf"))
        for fmt in ("md", "csv"):
            out = StringIO()
            with redirect_stdout(out):
                main([*base, "--all-editions", "--format", fmt])
            self.assertEqual((target / ("chapters." + fmt)).read_text("utf-8-sig"), out.getvalue())
        records = list(csv.DictReader(StringIO(serialize(data, "csv"))))
        self.assertEqual(len(records), 9)
        self.assertEqual(records[1]["total_prose_han"], "11")
        self.assertEqual(records[1]["direct_paragraphs"], "1")
        self.assertEqual(records[1]["parent"], records[0]["id"])
        self.assertEqual(records[-1]["edition"], "no_appendix")
        for args in (["--all-editions", "--edition", "full"], ["--format", "csv", "--format", "md"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                main(base + args)

    def test_spreadsheet_and_markdown_escaping(self):
        data = report(self.manifest)
        for start in ("=", "-", "+", "@", "＠", "\t", " \ufeff="):
            title = start + 'x("a,b")|[bad](file) <img>'
            data["nodes"][0]["title"] = title
            row = next(csv.DictReader(StringIO(serialize(data, "csv"))))
            self.assertEqual(row["title"], "'" + title)
            markdown = serialize(data, "md")
            self.assertIn(r"\|\[bad\]", markdown)
            self.assertNotIn("<img>", markdown)
            self.assertNotIn("不要泄漏", markdown)
            self.assertEqual(data["nodes"][0]["title"], title)

    def test_forbidden_inputs(self):
        for file in ("../outside.md", "missing.md", "missing-title.md", "C:/test.md", "a.json"):
            self.data["body"][0]["file"] = file
            self.save()
            with self.subTest(file=file), self.assertRaises((Refusal, ValueError)):
                report(self.manifest)


if __name__ == "__main__":
    unittest.main()
