"""Stable labels, migration and edition projection. Uses public fixtures only."""
from contextlib import redirect_stdout
from io import StringIO
import json
import word_config as wc
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from test_edition_fixture import enable_dual_editions
from unittest.mock import patch

from assemble_md import assemble
import chapter_stats
from check_project import Check
from figure_notes import annotated, without_notes
from labels import Index, LabelError, sections, widths, bind_widths, local
from migrate_labels import convert, migrate, replace_file
from overview import load_sections


STARTER = Path(__file__).resolve().parents[1] / "assets/starter"
PANELS = """<!-- 分图 F{group} rows=1,1 -->
![（a）甲]()
![（b）乙]()
**图{group}　同题**"""


class LabelTests(unittest.TestCase):
    def test_independent_sequences_and_forward_refs(self):
        first = "图{group}（b）、表{group}与式{group}，另见图{app}。"
        main = PANELS + "\n**表{group}　同题**\n" + r"$$ a=b \tag{group} $$"
        extra = "![图{before}　同题]()\n"
        for start, number in [("", "2-1"), (extra, "2-2")]:
            index = Index(sections([("chapter", "a", first), ("chapter", "b", start+main),
                                    ("appendix", "c", "![图{app}　附图]()")]))
            self.assertEqual(index.render(first), f"图{number}（b）、表2-1与式（2-1），另见图A-1。")
            self.assertIn("分图 F"+number, index.render(main))
            self.assertEqual(widths({"表{group}":[1]}, index.numbers, True), {"表2-1":[1]})
        moved = Index([("1", "a", main), ("2", "b", extra)])
        self.assertEqual(moved.render("图{group}、{图:before}"), "图1-1、2-1")

    def test_reject_dangling_duplicate_and_mixed_keys(self):
        index = Index([("2", "b", PANELS)])
        for bad in ["图{oops}", "图{group}（c）", "图2-1", "图{group", "表{group}"]:
            with self.subTest(bad=bad), self.assertRaisesRegex(LabelError, "a 第2行"):
                index.render("# 第一章 示例\n"+bad, "a")
        for more in [PANELS, "![图1-1　手工]()", "![图{}　空]()", "![图{a b}　空格]()",
                     r"$$ a=1 \tag{0-0} $$", r"$$ a=1 \tag{A-0} $$"]:
            with self.assertRaises(LabelError):
                Index([("1", "a", more), ("2", "b", PANELS)])
        with self.assertRaises(ValueError):
            widths({"表{missing}":[1]}, {}, True)

    def test_local_and_protected_text(self):
        raw = "# 第四章 示例\n图{外章}、图{group}\n" + PANELS
        self.assertIn("图{外章}、图4-1", local(raw, "a"))
        code = "\x60图{无}\x60\n~~~\n![图{无}　题]()\n~~~\n$图{无}$\n[链接](图{无}.svg)"
        empty = Index([("1", "c", code)])
        self.assertEqual(empty.numbers, {})
        self.assertEqual(empty.render(code), code)

    def test_legacy_spacing_and_elided_prefixes(self):
        names = {"图1-1":"图{甲}", "图1-2":"图{乙}", "式1-1":"式{合计}"}
        index = Index([("1", "a", "![图{甲}　甲]()\n![图{乙}　乙]()\n" + r"$$ n=1 \tag{合计} $$")])
        raw = "图 1-1～1-2，按式(1-1)，式（1-1）。"
        self.assertEqual(index.render(convert(raw, names, "示例")), raw)
        with self.assertRaises(LabelError):
            index.render("图{甲}～1-2")

    def test_labels_in_materials(self):
        index = Index([("1", "a", PANELS)])
        row = dict(purpose="图{group}", focus="比较", panels="两组", source="试验", limit="示例")
        records = index.records({"图{group}":row})
        text, _ = annotated(PANELS, records, rendered=index.render(PANELS),
                            labels={"1-1":("{group}",row)})
        self.assertIn("素材 F{group}｜作用：图{group}", text)
        self.assertEqual(dict(without_notes(index.render(text))[1]), records)


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "work"
        shutil.copytree(STARTER, self.root)
        self.manifest = self.root/"manifest.json"
        self.chapter = self.root/"chapters/ch01.md"
        self.config = self.root/"word_config.json"
        self.notes = self.root/"figures/index.json"
        self.draft = self.root/"draft.md"

    def compile(self, edition="full", check=False):
        result = StringIO()
        with redirect_stdout(result):
            assemble(self.manifest, None, check, edition=edition)
        return json.loads(result.getvalue())

    def test_insert_delete_and_projection(self):
        enable_dual_editions(self.manifest)
        item = self.root/"appendices/appendix_b.md"
        item.write_text(item.read_text("utf8")+"\n\n**表{补表}　补表**\n", "utf8")
        text = self.chapter.read_text("utf8")
        insert = "\n![图{前图}　前图]()\n\n"
        text = text.replace("![图{样品编号位置}", insert+"![图{样品编号位置}")
        text += "\n<!-- plan: 见图{样品编号位置} -->\n<!-- appendix-only -->表{补表}。<!-- /appendix-only -->\n"
        self.chapter.write_text(text, "utf8")
        before = self.compile()
        self.assertEqual(before["label_numbers"]["图{样品的观察方向}"], "1-3")
        self.assertIn("表B-1", self.draft.read_text("utf8"))
        self.assertIn("见图1-2", str(load_sections(self.manifest)))
        short = self.compile("no_appendix")
        self.assertNotIn("表{补表}", short["label_numbers"])
        item.unlink()
        self.compile("no_appendix", True)
        chapter_stats.report(self.manifest, editions=["no_appendix"])
        self.chapter.write_text(text.replace("<!-- appendix-only -->表{补表}。<!-- /appendix-only -->", "图{删图}"), "utf8")
        with self.assertRaisesRegex(LabelError, "未定义"):
            self.compile("no_appendix")

    def numeric(self):
        text = self.chapter.read_text("utf8")
        src = Index([("1", "a", text)])
        numeric = src.render(text).replace("对照样品记录", "图1-1、1-2，对照样品记录")
        self.chapter.write_bytes(numeric.replace("\n","\r\n").encode("utf-8-sig"))
        self.notes.write_text(json.dumps(src.records(json.loads(self.notes.read_bytes()))), "utf8")
        cfg = wc.load(self.config)
        cfg["column_widths"] = {"表1-1":[55,95]}
        self.config.write_text(json.dumps(cfg,ensure_ascii=False), "utf8")

    def test_migration_round_trip_and_width_binding(self):
        self.numeric()
        before = self.compile()
        stats = chapter_stats.report(self.manifest)
        original = self.chapter.read_bytes()
        migrate(self.manifest, self.notes)
        self.assertEqual(self.chapter.read_bytes(), original)
        migrate(self.manifest, self.notes, True)
        self.assertTrue(self.chapter.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"\r\n", self.chapter.read_bytes())
        after = self.compile(check=True)
        self.assertEqual(before["sha256"], after["sha256"])
        self.assertIn("、{图:", self.chapter.read_text("utf-8-sig"))
        current = chapter_stats.report(self.manifest)
        for key in stats.keys()-{"source_sha256"}:
            self.assertEqual(stats[key], current[key])
        cfg = wc.load(self.config)
        assembly = self.root/"assembly.json"
        assembly.write_text(json.dumps(after), "utf8")
        bind_widths(cfg, self.draft, assembly)
        self.assertEqual(cfg["column_widths"], {"表1-1":[55,95]})
        self.draft.write_text("stale", "utf8")
        with self.assertRaisesRegex(ValueError, "指纹"):
            bind_widths(wc.load(self.config), self.draft, assembly)
        self.assertTrue(Check(self.manifest).result(False)["ok"])

    def test_external_widths_round_trip(self):
        self.numeric()
        cfg = wc.load(self.config)
        cfg["structural_sections"] = [{"chapter":1, "titles":["示例"]}]
        for name, value in wc.split(cfg).items():
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(value), "utf8")
        before = self.compile()
        widths = self.root / "source/table-widths.json"
        rules = self.root / "source/section-checks.json"
        originals = {p:p.read_bytes() for p in (self.config, widths, rules)}
        result = migrate(self.manifest, self.notes)
        self.assertIn("source/table-widths.json", result["files"])
        self.assertEqual(originals, {p:p.read_bytes() for p in originals})
        migrate(self.manifest, self.notes, True)
        self.assertEqual(self.compile(check=True)["sha256"], before["sha256"])
        self.assertNotEqual(widths.read_bytes(), originals[widths])
        for p in (self.config, rules):
            self.assertEqual(p.read_bytes(), originals[p])
        self.assertEqual(wc.load(self.config)["column_widths"], json.loads(widths.read_bytes()))

    def test_failed_replace_rolls_back(self):
        self.numeric()
        files = {p:p.read_bytes() for p in (self.notes,self.config,self.chapter)}
        def fail(stage, path):
            if path == self.config:
                raise OSError("simulated")
            replace_file(stage, path)
        with patch("migrate_labels.replace_file", fail), self.assertRaises(OSError):
            migrate(self.manifest, self.notes, True)
        self.assertFalse(list(self.root.rglob(".labels-*")))
        self.assertEqual(files, {p:p.read_bytes() for p in files})


if __name__ == "__main__":
    unittest.main()
