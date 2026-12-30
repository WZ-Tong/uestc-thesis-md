"""Offline overview and assembly checks with synthetic chapters and the starter configuration."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import word_config as wc
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from test_edition_fixture import dual_editions

from assemble_md import assemble, SOURCE_NOTES_START
from overview import overview_status, outline, load_sections, main, markdown, parse_overview, select_sections, strip_overview


STARTER = Path(__file__).resolve().parents[1] / "assets/starter"
CHAPTER = """# 第一章 研究
<!-- overview: 全章说明 -->
## 1.1 模型
文字
<!-- plan:
核对 ABC
与样本数。 -->
<!-- overview: 模型介绍 -->
<!-- overview: 适用条件 -->
### 1.1.1 推导
正文
## 1.10 结论
<!-- plan: 补图 -->
"""


class ParserTest(unittest.TestCase):
    def test_public_outline_order_labels_and_privacy(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            manifest = root / "manifest.json"
            doc = dict(body=[dict(kind="chapter",file="ch.md"),
                             dict(kind="acknowledgements",file="never.md"),
                             dict(kind="appendix",file="ap.md")])
            (root / "ch.md").write_text(
                "# 第一章 研究\n<!-- overview: 核对图{配图}。 -->\n<!-- plan: 秘密提示 -->\n"
                "正文不输出\n![图{配图}　配图](test.png)\n## 1.1 章节\n","utf8")
            (root / "ap.md").write_text("# 附录 A 材料\n<!-- overview: 附录概述 -->\n","utf8")
            manifest.write_text(json.dumps(doc),"utf8")
            default = outline(manifest)
            self.assertTrue(default.startswith("> **与上版的区别**　"))
            self.assertIn("核对图1-1。",default)
            self.assertIn("概述待补。",default)
            for token in ("秘密提示","正文不输出","ch.md","test.png","never.md","plan:","overview:"):
                self.assertNotIn(token,default)
            doc["outline"] = dict(change="补充实验",front=[dict(heading="# 题名",summary="题名摘要")],
                                  back=[dict(heading="# 文献表",summary="引文说明")],
                                  end=[dict(heading="## 成果",summary="成果说明")])
            manifest.write_text(json.dumps(doc),"utf8")
            self.assertNotIn("附录概述", outline(manifest))
            text = outline(manifest, complete=True)
            order = ["补充实验","题名摘要","第一章 研究","1.1 章节","引文说明","附录概述","成果说明"]
            offsets = [text.index(token) for token in order]
            self.assertEqual(offsets,sorted(offsets))
            for bad in ({"change":"<!-- plan: 隐藏 -->"}, {"front":{}},
                        {"back":[dict(heading="错",summary="段落")]}, {"end":[dict(heading="# 末页")]}):
                manifest.write_text(json.dumps(dict(doc,outline=bad)),"utf8")
                with self.assertRaises(ValueError):
                    outline(manifest)

    def test_ranges_and_search(self):
        text, rows = parse_overview(CHAPTER, "chapter.md")
        self.assertEqual([("1", 1, 13), ("1.1", 3, 11), ("1.1.1", 10, 11), ("1.10", 12, 13)],
                         [(r["number"], r["start"], r["end"]) for r in rows])
        self.assertEqual(rows[1]["notes"][0],
                         dict(kind="plan", text="核对 ABC\n与样本数。", start=5, end=7))
        self.assertEqual(len(rows[1]["notes"]), 3)
        self.assertNotIn("<!--", text)
        self.assertEqual(select_sections(rows, "1.1"), rows[1:3])
        self.assertEqual(select_sections(rows, "1.1", "abc"), [rows[1]])
        self.assertEqual(select_sections(rows, query="正文"), [])
        self.assertIn("概述未标注", markdown(rows[2:]))
        self.assertIn("写作提示", markdown(rows))
        self.assertIn("适用条件", markdown(rows))
        self.assertEqual(parse_overview("# 第十二章 例\n")[1][0]["number"], "12")

    def test_code_and_unrelated_comments(self):
        raw = ("# 第一章 示例\r\n"
               "`<!-- plan: 字面 -->` 和 ```<!-- overview: 保留 -->```\r\n"
               "~~~markdown\r\n# 示例\r\n<!-- plan: 保留 -->\r\n~~~~\r\n"
               "```\r\n<!-- overview: 保留 -->\r\n```\r\n"
               "<!-- 素材 F1-1 -->\r\n<!-- 其他\r\n## 隐藏标题\r\n-->\r\n")
        text, rows = parse_overview(raw + "  <!-- plan: 删除 -->  ")
        self.assertEqual(text, raw)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["notes"][0]["text"], "删除")
        self.assertEqual(strip_overview(text), raw)

    def test_plain_notes_not_embeds(self):
        _, rows = parse_overview("# 题目\n<!-- plan: ![图](x.jpg) & <tag> -->", "part_a.md")
        self.assertIn("part_a.md", markdown(rows))
        self.assertNotIn("![图]", markdown(rows))
        self.assertNotIn("<tag>", markdown(rows))

    def test_overview_status_is_advisory_and_checks_no_word_counts(self):
        examples = {"missing": ["", "  "],
                    "placeholder": ["待补。", "【待补充】", "TODO", "TBD", "请填写本节概述", "……"],
                    "repeated_title": ["1.1 模型", "模型。", "本节主要介绍了模型。"],
                    "ok": ["收敛。", "待补样本未计入统计。", "模型以温度为输入。"]}
        for expected, examples_for_state in examples.items():
            for text in examples_for_state:
                with self.subTest(text=text):
                    clean, rows = parse_overview(f"## 1.1 模型\n<!-- overview: {text} -->\n<!-- plan: 细查 -->")
                    self.assertNotIn("<!--", clean)
                    self.assertEqual(overview_status(rows[0]), expected)
        _, rows = parse_overview("# 第一章 研究\n<!-- overview: 研究 -->\n"
                                 "# 附录 A 说明\n<!-- overview: 说明。 -->\n"
                                 "## A.1 记录\n<!-- overview: 待补 -->\n<!-- overview: 无缺测。 -->")
        self.assertEqual([overview_status(row) for row in rows], ["repeated_title", "repeated_title", "ok"])

    def test_invalid(self):
        for note in ("<!-- plan: -->", "<!-- overview: 未结束", "<!-- plan 想法 -->",
                     "<!-- overview：错 -->", "<!-- /plan -->", "<!-- plan: <!-- abc --> -->",
                     "<!-- plan: <!-- overview: 错 --> -->", "<!-- 其他 <!-- plan: 错 --> -->",
                     "同行 <!-- plan: 错 -->", "<!-- overview: 错 --> 同行",
                     "<!-- plan: 甲 --><!-- plan: 乙 -->", "<!- plan: 错 -->"):
            with self.subTest(note=note), self.assertRaisesRegex(ValueError, "a.md 第2行"):
                parse_overview("# 题目\n" + note, "a.md")
        with self.assertRaises(ValueError):
            strip_overview("<!-- plan: 无标题 -->")


class ProjectTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "paper"
        self.root.mkdir()
        self.file = self.root / "manifest.json"
        self.chapter = self.root / "a.md"
        self.chapter.write_text(CHAPTER, encoding="utf8")
        (self.root / "b.md").write_text("# 附录 A 示例\n## A.1 说明\n", encoding="utf8")
        self.data = {"body": [{"kind": "chapter", "file": "a.md"},
                              {"kind": "acknowledgements", "file": "absent.md"},
                              {"kind": "appendix", "file": "b.md"}]}
        self.save()

    def save(self):
        self.file.write_text(json.dumps(self.data), encoding="utf8")

    def cli(self, *args):
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(StringIO()):
            main(["--manifest", str(self.file), *args])
        return out.getvalue()

    def build_fixture(self):
        for row in self.data["body"]:
            if row["kind"] in ("chapter", "appendix"):
                parent = "chapters" if row["kind"] == "chapter" else "appendices"
                file = self.root / row["file"]
                row["file"] = f"source/{parent}/{file.name}"
                new = self.root / row["file"]
                new.parent.mkdir(parents=True, exist_ok=True)
                file.rename(new)
        self.chapter = self.root / self.data["body"][0]["file"]
        self.data["outline"] = {"front":[dict(heading="# 题名", summary="公开概述", plan=["待确认"])]}
        self.save()

    def test_outline_projection_and_override(self):
        self.build_fixture()
        before = json.loads(self.cli("--build"))
        self.data["outline"].update(levels=[1,3], overview_levels=[1])
        self.save()
        custom = json.loads(self.cli("--build"))
        read = lambda r: (self.root/r["outline"]).read_text("utf8")
        self.assertNotEqual(before["outline"], custom["outline"])
        self.assertIn("# 题名\n\n公开概述", read(custom))
        self.assertIn("### 1.1.1 推导", read(custom))
        self.assertNotIn("## 1.1 模型", read(custom))
        self.assertNotIn("概述待补", read(custom))
        self.assertEqual(custom["outline_sections"], 3)
        self.assertEqual(custom["outline_view"], dict(levels=[1,3],overview_levels=[1]))
        short = json.loads(self.cli("--build","--depth","2","--headings-only"))
        self.assertIn("## 1.1 模型", read(short))
        self.assertNotIn("###", read(short))
        self.assertNotIn("公开概述", read(short))
        self.assertNotIn("全章说明", read(short))
        self.assertIn("与上版的区别", read(short))
        second = json.loads(self.cli("--build","--levels","1,2","--overview-levels","2"))
        self.assertNotIn("公开概述", read(second))
        self.assertIn("模型介绍\n\n适用条件", read(second))
        self.assertNotIn("核对 ABC", read(second))
        full = json.loads(self.cli("--build","--complete","--levels","1","--with-overview"))
        self.assertIn("# 附录 A 示例",read(full))
        self.assertNotIn("A.1 说明",read(full))
        self.assertIn("全章说明",read(full))
        for result in (custom, short, second):
            self.assertEqual((self.root/before["notes"]).read_bytes(), (self.root/result["notes"]).read_bytes())
        self.assertEqual(json.loads(self.cli("--build","--depth","2","--headings-only"))["status"], "reused")

    def test_invalid_outline_view(self):
        self.build_fixture()
        for flags in (("--levels","1,1"),("--depth","0"),("--levels","4"),("--levels","2,,3"),
                      ("--depth","2","--levels","1"),("--headings-only","--with-overview")):
            with self.subTest(flags=flags), self.assertRaises(SystemExit):
                self.cli("--build",*flags)
        with self.assertRaises(SystemExit):
            self.cli("--headings-only")
        for options in (dict(levels=[]),dict(levels=[True]),dict(overview_levels=["1"]),dict(levels=1)):
            self.data["outline"]=options
            self.save()
            with self.assertRaises(ValueError):
                outline(self.file)
        self.assertFalse((self.root/"build").exists())

    def test_build_working_overview_reuse_and_uncommitted_changes(self):
        self.build_fixture()
        build = self.root / "build"
        prior = build/"0123456789ab"
        prior.mkdir(parents=True)
        (prior/"outline.md").write_bytes(b"older")
        (build/"index.html").write_bytes(b"custom")
        first = json.loads(self.cli("--build"))
        self.assertEqual(first["status"], "created")
        self.assertRegex(first["outline"], r"^build/overview/[0-9a-f]{12}/outline[.]md$")
        outline_path = self.root/first["outline"]
        self.assertEqual(outline_path.read_bytes(), outline(self.file).encode())
        notes = json.loads((self.root/first["notes"]).read_bytes())
        self.assertEqual(notes["schema"], "thesis-notes/1")
        self.assertEqual(len(notes["sections"]), first["sections"])
        self.assertEqual(notes["sections"][0]["plan"], ["待确认"])
        self.assertEqual(notes["sections"][2]["start"], 3)
        self.assertEqual(notes["sections"][2]["overview"], ["模型介绍","适用条件"])
        self.assertIn("ABC", notes["sections"][2]["plan"][0])
        self.assertNotIn("ABC", outline_path.read_text("utf8"))
        self.assertEqual(json.loads(self.cli("--build", "--json")), dict(first, status="reused"))
        self.chapter.write_text(CHAPTER.replace("ABC","XYZ"),"utf8")
        later = json.loads(self.cli("--build"))
        self.assertNotEqual(first["notes"], later["notes"])
        self.assertIn("XYZ", (self.root/later["notes"]).read_text("utf8"))
        self.assertIn("ABC", (self.root/first["notes"]).read_text("utf8"))
        self.assertEqual((prior/"outline.md").read_bytes(), b"older")
        self.assertEqual((build/"index.html").read_bytes(), b"custom")
        self.assertEqual({p.name for p in build.iterdir()}, {prior.name, "index.html", "overview"})

    def test_build_overview_issues_exclude_plans_and_paragraphs(self):
        self.build_fixture()
        self.chapter.write_text("# 第一章 研究\n<!-- overview: 研究。 -->\n"
                                "正文不进入回执\n## 1.1 模型\n<!-- overview: 待补 -->\n"
                                "## 1.2 条件\n<!-- plan: 私有待办 -->\n"
                                "## 1.3 评价\n<!-- overview: 可行。 -->\n", "utf8")
        daily = json.loads(self.cli("--build"))
        self.assertEqual([e["reason"] for e in daily["overview_issues"]],
                         ["repeated_title", "placeholder", "missing"])
        result = json.loads(self.cli("--build", "--complete"))
        issues = result["overview_issues"]
        self.assertEqual([e["reason"] for e in issues],
                         ["repeated_title", "placeholder", "missing", "missing", "missing"])
        self.assertEqual(issues[1], {"title":"1.1 模型", "line":4, "source":"source/chapters/a.md",
                                     "reason":"placeholder"})
        self.assertEqual(issues[-1]["source"], "source/appendices/b.md")
        for token in ("正文不进入回执", "私有待办", "公开概述", "待确认"):
            self.assertNotIn(token, str(result))
        from section_notes import documents
        self.assertEqual((self.root/result["notes"]).read_bytes(), documents(self.root, complete=True)["notes.json"])
        self.assertEqual(json.loads(self.cli("--build", "--complete"))["overview_issues"], issues)

    def test_default_omits_unavailable_material_and_query_still_reads_appendix(self):
        self.build_fixture()
        names = ["图目录", "表目录", "主要符号表", "缩略词表"]
        self.data["front"] = {"toc": {}, "figure_list": {}, "table_list": {},
                              "symbols":{"file":"missing-symbols.md"},
                              "abbreviations":{"file":"missing-abbreviations.md"}}
        self.data["outline"]["front"] += [dict(heading="# "+name, summary="隐藏概述", plan=["隐藏计划"])
                                          for name in names]
        self.data["outline"]["front"].append(dict(heading="# 目录", summary="保留目录"))
        self.data["outline"]["end"] = [dict(heading="# 成果", summary="获准的公开概述")]
        self.data["body"].append(dict(kind="achievements",file="missing-private.md"))
        self.save()
        self.assertIn("附录 A 示例", self.cli("--section","A"))
        full = json.loads(self.cli("--build","--complete"))
        self.assertEqual(full["hidden_sections"], [])
        self.assertIn("附录 A 示例", (self.root/full["outline"]).read_text("utf8"))
        self.assertIn("隐藏计划", (self.root/full["notes"]).read_text("utf8"))
        appendix = self.root / "source/appendices/b.md"
        appendix.unlink()
        daily = json.loads(self.cli("--build"))
        self.assertEqual(daily["hidden_sections"], names+["附录"])
        self.assertTrue(all(s in daily["scope_notice"] for s in daily["hidden_sections"]))
        for file in ("outline", "notes"):
            text = (self.root/daily[file]).read_text("utf8")
            self.assertIn("保留目录", text)
            self.assertIn("获准的公开概述", text)
            for token in (*names,"隐藏概述","隐藏计划","附录 A 示例"):
                self.assertNotIn(token,text)
        with self.assertRaises(SystemExit):
            self.cli("--build","--complete")
        with self.assertRaises(SystemExit):
            self.cli("--complete")

    def test_custom_front_names_and_missing_config(self):
        self.build_fixture()
        self.data["config"] = "word_config.json"
        self.data["outline"]["front"] = [
            dict(heading="# 导读目录", summary="保留前项"),
            dict(heading="# 技术缩写", summary="不展示的缩写"),
            dict(heading="## 符号定义", summary="不展示的子标题"),
            dict(heading="# 技术缩写的研究方法", summary="保留后项")]
        self.save()
        config = self.root / "word_config.json"
        config.write_text(json.dumps(dict(sections=dict(abbreviations="技术缩写",toc="导读目录"),
                                          column_widths_file="missing.json")), "utf8")
        self.chapter.write_text(CHAPTER.replace("文字", "文字<!-- appendix-only -->"
                                                "图{未启用图}<!-- /appendix-only -->"), "utf8")
        result = json.loads(self.cli("--build"))
        for name in ("outline", "notes"):
            text = (self.root / result[name]).read_text("utf8")
            self.assertIn("保留前项", text)
            self.assertIn("保留后项", text)
            self.assertNotIn("不展示", text)
        config.unlink()
        result = json.loads(self.cli("--build"))
        self.assertIn("不展示的缩写", (self.root / result["outline"]).read_text("utf8"))

    def test_build_preserves_edits_and_incomplete_snapshots(self):
        self.build_fixture()
        first = json.loads(self.cli("--build"))
        file = self.root/first["outline"]
        file.write_bytes(b"manual")
        with self.assertRaises(SystemExit):
            self.cli("--build")
        self.assertEqual(file.read_bytes(), b"manual")
        file.unlink()
        with self.assertRaises(SystemExit):
            self.cli("--build")
        self.assertFalse(file.exists())

    def test_build_rejects_options_escape_and_link(self):
        self.build_fixture()
        for arg in ("--section","--query","--output"):
            with self.assertRaises(SystemExit):
                self.cli("--build",arg,"x")
        name = self.data["body"][0]["file"]
        self.data["body"][0]["file"] = "../outside.md"
        self.save()
        with self.assertRaises(SystemExit):
            self.cli("--build")
        self.data["body"][0]["file"] = name
        self.save()
        outside = self.root.parent/"outside"
        outside.mkdir()
        try:
            (self.root/"build").symlink_to(outside, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                self.skipTest("No links available")
            import _winapi
            _winapi.CreateJunction(str(outside), str(self.root/"build"))
        with self.assertRaises(SystemExit):
            self.cli("--build")
        self.assertEqual(list(outside.iterdir()), [])

    def test_manifest_is_explicit_even_in_existing_project(self):
        child = self.root / "child"
        child.mkdir()
        cmd = [sys.executable, "-B", "-X", "utf8", str(STARTER.parents[1] / "scripts/overview.py")]
        env = dict(os.environ, THESIS_MANIFEST=str(self.file))
        for directory in (child, self.root):
            run = subprocess.run(cmd, cwd=directory, env=env, capture_output=True, encoding="utf8")
            self.assertEqual(run.returncode, 2)
            self.assertIn("--manifest", run.stderr)
            self.assertEqual(run.stdout, "")
            env.pop("THESIS_MANIFEST", None)
        env["THESIS_MANIFEST"] = str(self.root / "absent.json")
        run = subprocess.run(cmd + ["--manifest", str(self.file), "--section", "1.1", "--query", "ABC"],
                             cwd=child, env=env, capture_output=True, encoding="utf8", check=True)
        self.assertIn("1.1 模型", run.stdout)
        self.assertNotIn("推导", run.stdout)

    def test_cli_reads_only_listed_chapters(self):
        before = list(self.root.iterdir())
        self.assertIn("## 1.1 模型", self.cli())
        self.assertEqual(before, list(self.root.iterdir()))
        rows = json.loads(self.cli("--section", "A", "--json"))
        self.assertEqual([r["number"] for r in rows], ["A", "A.1"])
        self.assertTrue(all(r["source"] == "b.md" for r in rows))
        self.cli("--section", "1.1", "--query", "abc", "--output", "out/items.json", "--json")
        self.assertEqual(json.loads((self.root / "out/items.json").read_text("utf8")),
                         load_sections(self.file)[1:2])
        for name in ("a.md", "absent.md", "manifest.json", "out/items.json", "../escape.md"):
            with self.subTest(name=name), self.assertRaises(SystemExit):
                self.cli("--output", name)
        self.assertEqual(self.chapter.read_text("utf8"), CHAPTER)
        self.assertEqual(json.loads((self.root / "out/items.json").read_text("utf8")),
                         load_sections(self.file)[1:2])
        self.assertFalse((self.root.parent / "escape.md").exists())

    def test_block_invalid_or_duplicate_sources(self):
        for name in ("../outside.md", "C:/outside.md", "absent.md", "b.md", "a.txt"):
            self.data["body"][0]["file"] = name
            self.save()
            with self.subTest(name=name), self.assertRaises(ValueError):
                load_sections(self.file)

    def test_both_editions_and_preview(self):
        cfg = wc.load(STARTER / "word_config.json")
        self.data = dual_editions(json.loads((STARTER / "manifest.json").read_bytes()))
        cfg["sections"]["front_order"] = ["abstract_zh"]
        self.data["front"] = {"abstract_zh": {"file": "abstract.md", "keywords": "keywords_zh",
                                              "separator": "；", "character_limit": 2}}
        self.data.pop("references_library")  # Exercise legacy inline bibliography compatibility.
        self.data["title"] = "title.md"
        self.data["body"] = [{"kind": "chapter", "file": "a.md", "toc": True},
                             {"kind": "references", "file": "refs.md"},
                             {"kind": "appendix", "file": "b.md"}]
        self.save()
        for name, text in {"word_config.json": json.dumps(cfg), "title.md": "# 题名\n\n## Title\n",
                           "refs.md": "# 参考文献\n\n[1] 测试题录。\n",
                           "abstract.md": "# 摘要\n<!-- plan: 不计入字数 -->\n\n摘要\n\n**关键词：** 甲；乙；丙"}.items():
            (self.root / name).write_text(text, encoding="utf8")
        chapter = CHAPTER + ("<!-- plan: 附录Z，暂不引用[^ref-99] -->\n"
                             "正文[^ref-01]。<!-- appendix-only -->见附录A。<!-- /appendix-only -->\n")
        payload = chapter.replace("\n", "\r\n").encode("utf-8-sig")
        self.chapter.write_bytes(payload)

        def run(**kwargs):
            out = StringIO()
            with redirect_stdout(out):
                assemble(self.file, None, False, **kwargs)
            return json.loads(out.getvalue())

        run(preview="sync")
        synced = self.chapter.read_bytes()
        self.assertTrue(synced.startswith(payload))
        self.assertIn(SOURCE_NOTES_START.encode(), synced)
        self.assertNotIn(b"[^ref-99]:", synced)
        run(preview="check")
        for edition, filename in (("full", "draft.md"), ("no_appendix", "draft_no_appendix.md")):
            report = run(edition=edition)
            draft = (self.root / filename).read_text("utf8")
            self.assertNotIn("<!--", draft)
            self.assertNotIn("暂不引用", draft)
            self.assertEqual("见附录A" in draft, edition == "full")
            self.assertEqual(report["endnote_definitions"], 1)
            self.assertEqual(report["conditions"][0]["line"], len(chapter.splitlines()))
            self.assertEqual(report["abstracts"]["abstract_zh"]["non_space_chars"], 2)
        self.assertEqual(self.chapter.read_bytes(), synced)
        self.chapter.write_bytes(synced.replace(b"<!-- plan:", b"<!-- plan ", 1))
        broken = self.chapter.read_bytes()
        with self.assertRaises(ValueError):
            run(preview="sync")
        self.assertEqual(self.chapter.read_bytes(), broken)


if __name__ == "__main__":
    unittest.main()
