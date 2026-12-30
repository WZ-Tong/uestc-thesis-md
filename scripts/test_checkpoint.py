"""Isolated checkpoint tests using a public starter and synthetic Git identities."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import word_config as wc
from unittest.mock import patch

import checkpoint as cp
from project import STARTER

CANARY = "SyntheticOnlyCheckpointQ7"


@unittest.skipUnless(shutil.which("git"), "Git required")
class CheckpointTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / ("公开示例 " + CANARY)
        shutil.copytree(STARTER, self.root)
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME=CANARY, GIT_COMMITTER_NAME=CANARY,
                        GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
        self.git("init", "-q")
        self.git("add", ".")
        self.commit()

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, env=self.env,
                              capture_output=True, check=True).stdout.decode().strip()

    def commit(self):
        self.git("commit", "-q", "-m", CANARY)
        self.head = self.git("rev-parse", "HEAD")
        self.dest = self.root / "build" / self.head[:12]

    def cli(self, *flags, ok=True):
        cmd = [sys.executable, "-B", "-X", "utf8", str(Path(cp.__file__)), "--root", self.root, *flags]
        run = subprocess.run(cmd, cwd=self.base, env=self.env, capture_output=True, encoding="utf-8")
        self.assertNotIn(CANARY, run.stdout + run.stderr)
        self.assertEqual(run.returncode, 0 if ok else 1, run.stderr + run.stdout)
        result = json.loads(run.stdout)
        self.assertIs(result["ok"], ok)
        return result

    def test_cited_stub_warns_without_blocking_committed_build(self):
        library = self.root / "references/metadata.json"
        records = {"uestc-thesis":dict(status="stub",title="临时资料"),
                   "spare":dict(status="stub",title="未引用资料")}
        library.write_bytes(cp.encode(dict(records=records)))
        self.git("add","references/metadata.json")
        self.commit()
        result = self.cli("--assemble-only")
        self.assertEqual(result["status"],"created")
        self.assertEqual(len(result["reference_warnings"]),1)
        self.assertIn("ref-uestc-thesis",result["reference_warnings"][0])
        self.assertEqual(self.cli("--assemble-only")["reference_warnings"],result["reference_warnings"])
        summary = cp.decode((self.dest / cp.SUMMARY).read_bytes())
        self.assertEqual(summary["reference_warnings"],result["reference_warnings"])
        self.assertGreater(summary["warnings"],0)
        review = cp.decode((self.dest / "review.json").read_bytes())
        warnings = [item for item in review["issues"] if item["code"]=="reference-stub"]
        self.assertEqual([item["level"] for item in warnings],["warning"])
        self.assertIn("ref-uestc-thesis",warnings[0]["message"])
        draft = (self.dest / "draft.md").read_text("utf8")
        self.assertIn("【待核文献】临时资料",draft)
        self.assertNotIn("未引用资料",draft)

    def test_complete_and_default_are_independent_immutable_deliveries(self):
        full = self.cli("--complete", "--assemble-only")
        folder = self.root / "build/complete" / self.head[:12]
        self.assertEqual(folder, self.root / full["directory"])
        self.assertTrue(full["complete"])
        self.assertEqual(full["hidden_sections"], [])
        self.assertFalse(self.dest.exists())
        original = (folder / "draft.md").read_bytes()
        self.assertFalse((folder / "notes.md").exists())
        self.assertIn("chapters/", (folder / "notes.json").read_text("utf8"))
        self.assertIn("未按默认规则隐藏", full["scope_notice"])
        default = self.cli("--assemble-only")
        self.assertFalse(default["complete"])
        receipt = cp.decode((self.dest / cp.SUMMARY).read_bytes())
        hidden = default["hidden_sections"]
        self.assertEqual(len(hidden), 5)
        self.assertTrue(all(s in default["scope_notice"] for s in hidden))
        self.assertEqual(hidden, receipt["hidden_sections"])
        self.assertIn("、".join(hidden), receipt["scope"])
        draft = (self.dest / "draft.md").read_text("utf8")
        self.assertIn("# 目录", draft)
        for title in ("图目录", "表目录", "主要符号表", "缩略词表", "附录"):
            self.assertIn("# " + title, original.decode())
            self.assertNotIn("# " + title, draft)
        self.assertEqual(receipt["editorial_scope"], "selected")
        self.assertFalse(any(path.startswith("appendices/") for path in receipt["inputs"]))
        self.assertNotIn("frontmatter/symbols.md", receipt["inputs"])
        self.assertNotIn("frontmatter/abbreviations.md", receipt["inputs"])
        for name in ("outline.md", "notes.json", "review.json"):
            self.assertNotEqual((folder / name).read_bytes(), (self.dest / name).read_bytes())
        self.assertNotIn("术语说明", (self.dest / "outline.md").read_text("utf8"))
        self.assertIn("术语说明", (folder / "outline.md").read_text("utf8"))
        self.assertNotIn("appendices/", (self.dest / "review.json").read_text("utf8"))
        self.assertIn("appendices/", (folder / "review.json").read_text("utf8"))
        self.assertNotEqual((folder / "chapters.json").read_bytes(), (self.dest / "chapters.json").read_bytes())
        self.assertEqual(self.cli("--assemble-only")["hidden_sections"], hidden)
        self.assertEqual(self.cli("--assemble-only", "--complete")["status"], "reused")
        (folder / "draft.md").write_bytes(b"preserve")
        self.cli("--assemble-only", "--complete", ok=False)
        self.assertEqual((folder / "draft.md").read_bytes(), b"preserve")
        self.assertEqual(self.cli("--assemble-only")["status"], "reused")

    def test_unavailable_hidden_inputs_do_not_affect_daily_preflight_or_artifacts(self):
        manifest = self.root / "manifest.json"
        data = cp.decode(manifest.read_bytes())
        data["outline"] = {"front": [{"heading": "# 主要符号表", "summary": CANARY},
                                      {"heading": "# 摘要", "summary": "摘要说明"}]}
        manifest.write_bytes(cp.encode(data))
        chapter = self.root / "chapters/ch01.md"
        chapter.write_bytes(chapter.read_bytes() + (
            "\n<!-- appendix-only -->\n![图{隐藏项}　示意](../figures/missing.png)\n"
            "<!-- overview: " + CANARY + " -->\n[^ref-missing]\n<!-- /appendix-only -->\n").encode())
        (self.root / "appendices/appendix_a.md").write_bytes(b"\xff")
        (self.root / "frontmatter/symbols.md").unlink()
        cfg = wc.load(self.root / "word_config.json")
        cfg["column_widths"] = {"表{样品分组}": [70,75], "表{隐藏项}": [35,110]}
        (self.root / "word_config.json").write_bytes(cp.encode(cfg))
        self.git("add", "-A")
        self.commit()
        self.assertTrue(self.cli("--assemble-only")["ok"])
        saved = cp.decode((self.dest / cp.SUMMARY).read_bytes())
        self.assertNotIn("figures/missing.png", saved["inputs"])
        for name in cp.DERIVED + cp.STATS + cp.REVIEW:
            output = (self.dest / name).read_text("utf8")
            self.assertNotIn(CANARY, output)
            self.assertNotIn("隐藏项", output)
        notes = cp.decode((self.dest / "notes.json").read_bytes())
        heading = next(i for i in notes["sections"] if i["title"] == "摘要")
        self.assertEqual(heading["start"], next(i for i, line in enumerate(
            manifest.read_text("utf8").splitlines(), 1) if "# 摘要" in line))
        self.cli("--complete", "--assemble-only", ok=False)
        self.assertEqual(self.cli("--assemble-only")["status"], "reused")

    def test_default_diagnoses_unmarked_appendix_reference_without_excerpt(self):
        name = "chapters/ch01.md"
        chapter = self.root / name
        chapter.write_text(chapter.read_text("utf8") + "\n术语说明见附录A。" + CANARY + "\n", "utf8")
        self.git("add", name)
        self.commit()
        err = self.cli("--assemble-only", ok=False)["error"]
        for term in ("附录指向", "body[0].file", "appendix-only", "--complete"):
            self.assertIn(term, err)
        self.assertFalse(self.dest.exists())

    def test_notes_output_name_reserved(self):
        meta = self.root / "manifest.json"
        current = cp.decode(meta.read_bytes())
        current["editions"]["full"]["draft"] = "notes.md"
        meta.write_bytes(cp.encode(current))
        self.git("add", "manifest.json")
        self.commit()
        self.cli("--assemble-only", ok=False)
        self.assertFalse(self.dest.exists())

    def test_split_configuration_uses_committed_bytes_and_seals_preset(self):
        config = self.root / "word_config.json"
        cfg = wc.load(config)
        cfg["column_widths"] = {"表{样品分组}": [70, 75]}
        cfg["structural_sections"] = [dict(chapter=1, titles=["试验"])]
        chunks = wc.split(cfg)
        expected = {}
        for name, obj in chunks.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = cp.encode(obj)
            expected[name] = cp.digest(raw)
            path.write_bytes(raw)
        self.assertEqual(set(chunks), {"word_config.json", "source/table-widths.json", "source/section-checks.json"})
        self.git("add", *chunks)
        self.commit()
        (self.root / "source/table-widths.json").write_text(CANARY)
        (self.root / "source/section-checks.json").unlink()
        self.assertEqual(self.cli("--assemble-only")["status"], "created")
        summary = cp.decode((self.dest / cp.SUMMARY).read_bytes())
        self.assertEqual(summary["tool"]["preset_sha256"], wc.preset_hash())
        for name, fingerprint in expected.items():
            self.assertEqual(summary["inputs"][name], fingerprint)
        with patch.object(wc, "preset_hash", return_value="0"*64):
            with self.assertRaises(cp.Refusal):
                cp.checkpoint(self.root, assemble_only=True)
        self.git("add", "source/section-checks.json")
        self.commit()
        (self.root / "source/section-checks.json").write_bytes(cp.encode(chunks["source/section-checks.json"]))
        self.cli("--assemble-only", ok=False)
        self.assertFalse(self.dest.exists())

    def test_committed_only_and_immutable(self):
        (self.root / "profile.json").write_text(CANARY)
        (self.root / "chapters/ch01.md").write_text(CANARY)
        self.git("add", "chapters/ch01.md")
        (self.root / "manifest.json").write_text(CANARY)
        (self.root / "word_config.json").write_text(CANARY)
        self.assertEqual(self.cli("--assemble-only")["status"], "created")
        saved = cp.decode((self.dest / cp.SUMMARY).read_bytes())
        self.assertIn("references/metadata.json", saved["inputs"])
        outline = (self.dest / "outline.md").read_text("utf8")
        self.assertTrue(outline.startswith("> **与上版的区别**　"))
        self.assertIn("介绍样品编号",outline)
        self.assertNotIn("对照样品记录",outline)
        self.assertNotIn(CANARY,outline)
        self.assertFalse((self.dest / "notes.md").exists())
        content = (self.dest / "notes.json").read_bytes()
        text = json.dumps(cp.decode(content), ensure_ascii=False)
        self.assertIn("介绍样品编号", text)
        self.assertIn("对照样品记录", text)
        self.assertIn("chapters/ch01.md", text)
        self.assertNotIn(CANARY, text)
        self.assertNotIn("本文采用顺序编码制", text)
        self.assertEqual(saved["outputs"]["notes.json"], cp.digest(content))
        self.assertNotIn("对照样品记录", (self.dest / "draft.md").read_text("utf8"))
        self.assertFalse((self.dest / "index.html").exists())
        notes = cp.decode((self.dest / "figure-notes.json").read_bytes())
        self.assertIn("图{样品编号位置}", notes)
        self.assertEqual(saved["tool"], cp.tool_version())
        self.assertRegex(saved["tool"]["scripts_sha256"], r"^[a-f0-9]{64}$")
        self.assertEqual({p.name for p in self.dest.iterdir()}, {*cp.STATS, *cp.DERIVED, *cp.REVIEW, cp.SUMMARY, "draft.md"})
        review = cp.decode((self.dest / "review.json").read_bytes())
        self.assertEqual((review["commit"], review["mode"], review["scope"]), (self.head, "markdown", "project"))
        self.assertEqual(saved["review"], {key: review[key] for key in ("errors", "warnings", "suggestions")})
        self.assertFalse(list(self.dest.glob("*.html")))
        self.assertEqual(set(saved["outputs"]), {"draft.md","review.json","chapters.json",*cp.DERIVED})
        for file in self.dest.iterdir():
            self.assertNotIn(CANARY.encode(), file.read_bytes())
        self.assertEqual(self.cli("--assemble-only")["status"], "reused")
        draft = self.dest / "draft.md"
        draft.write_text("manual")
        self.cli("--assemble-only", ok=False)
        self.assertEqual(draft.read_text(), "manual")

    def test_notes_read_only_committed_public_sections(self):
        # A chapter and an appendix are sufficient. No title or private source file exists here.
        stage = self.base / "notes-stage"
        stage.mkdir()
        source = cp.decode((self.root / "manifest.json").read_bytes())
        source["outline"] = {
            "change": "本版更新",
            "front": [{"heading": "# 摘要", "summary": "前置编排"}],
            "back": [{"heading": "# 参考文献", "summary": "后置编排"}],
            "end": [{"heading": "# 成果", "summary": "末尾编排"}],
        }
        for item in source["body"]:
            if item["kind"] not in ("chapter", "appendix"):
                continue
            old = self.root / item["file"]
            item["file"] = "source/" + item["file"]
            target = stage / item["file"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(old, target)
        (stage / "manifest.json").write_bytes(cp.encode(source))
        before = {item.relative_to(stage) for item in stage.rglob("*")}
        documents = cp.editorial_outputs(stage)
        self.assertEqual(set(documents), set(cp.DERIVED))
        self.assertEqual(before, {item.relative_to(stage) for item in stage.rglob("*")})
        text = json.dumps(cp.decode(documents["notes.json"]), ensure_ascii=False)
        for token in ("前置编排", "后置编排", "末尾编排", "对照样品记录", "术语说明"):
            self.assertIn(token, text)
        self.assertNotIn(CANARY, text)
        self.assertNotIn(str(stage), text)
        self.assertNotIn("对照样品记录", documents["outline.md"].decode())
        config=cp.decode((stage/"manifest.json").read_bytes())
        config["outline"].update(levels=[1],overview_levels=[])
        (stage/"manifest.json").write_bytes(cp.encode(config))
        limited=cp.editorial_outputs(stage)
        self.assertIn("# 摘要", limited["outline.md"].decode())
        self.assertNotIn("前置编排", limited["outline.md"].decode())
        self.assertNotIn("## ", limited["outline.md"].decode())
        self.assertEqual(cp.decode(limited["notes.json"])["sections"],cp.decode(documents["notes.json"])["sections"])

    def test_review_tampering_blocks_reuse(self):
        self.cli("--assemble-only")
        for name in cp.REVIEW + cp.DERIVED + cp.STATS:
            path = self.dest / name
            original = path.read_bytes()
            path.write_bytes(b"manual")
            self.cli("--assemble-only", ok=False)
            self.assertEqual(path.read_bytes(), b"manual")
            path.write_bytes(original)
        self.assertEqual(self.cli("--assemble-only")["status"], "reused")

    def test_cli_publication_is_optional_and_does_not_write_pages(self):
        with patch("build_index.publish",side_effect=OSError("synthetic")):
            self.assertFalse(cp.publish_index(self.root)["ok"])
        (self.root/".gitignore").write_text("/build/*\n!/build/index.html\n", "utf8")
        report = self.cli("--assemble-only")
        self.assertTrue(report["index"]["ok"],report)
        self.assertEqual(report["index"]["viewer"]["state"],"missing")
        for file in ("data.js","index.json"):
            self.assertTrue((self.root/"build"/file).is_file())
        self.assertFalse(list((self.root/"build").rglob("*.html")))

    def test_missing_templates_and_blocked_dest(self):
        (self.root / "templates").mkdir()
        self.cli(ok=False)
        self.assertFalse(self.dest.exists())
        self.dest.mkdir(parents=True)
        keep = self.dest / "draft.md"
        keep.write_bytes(b"author")
        self.cli("--assemble-only", ok=False)
        self.assertEqual(keep.read_bytes(), b"author")

    def test_symlink_and_boundary(self):
        elsewhere = self.base / "outside"
        elsewhere.mkdir()
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(elsewhere), str(self.root / "build"))
        else:
            (self.root / "build").symlink_to(elsewhere, target_is_directory=True)
        self.cli("--assemble-only", ok=False)
        self.assertFalse(list(elsewhere.iterdir()))

    def test_bad_config_and_uncommitted_source(self):
        manifest = self.root / "manifest.json"
        obj = cp.decode(manifest.read_bytes())
        obj["title"] = "frontmatter/other.md"
        manifest.write_bytes(cp.encode(obj))
        self.git("add", "manifest.json")
        self.commit()
        shutil.copyfile(self.root / "frontmatter/title.md", self.root / obj["title"])
        self.cli("--assemble-only", ok=False)
        self.assertFalse(self.dest.exists())
        obj["config"] = "../profile.json"
        manifest.write_bytes(cp.encode(obj))
        self.git("add", "manifest.json")
        self.commit()
        self.cli("--assemble-only", ok=False)

    def setup_local_word(self):
        config = self.root / "word_config.json"
        cfg = wc.load(config)
        cfg["paths"].update(template_dir="source/templates", docx="build/{title}.docx")
        folder = self.root / cfg["paths"]["template_dir"]
        folder.mkdir(parents=True)
        for name in cfg["template"]["sha256"]:
            data = name.encode()
            (folder / name).write_bytes(data)
            cfg["template"]["sha256"][name] = cp.digest(data)
        config.write_bytes(cp.encode(cfg))
        (self.root / ".gitignore").write_bytes(b"/profile.json\n/build/*\n")
        self.git("add", ".gitignore", "word_config.json")
        self.commit()
        self.local = self.root / "profile.json"
        self.local.write_bytes(cp.encode(dict(title_zh=CANARY, cover=dict(author=CANARY))))
        self.public = "待填中文题名.docx"
        self.original_export = cp.export
        self.cfg = cfg

    def local_word(self, stage, edition, assemble_only):
        self.assertFalse(assemble_only)
        config = wc.load(stage / "word_config.json")
        title = (stage / "frontmatter/title.md").read_text("utf8")
        self.assertIn("## English Title", title)
        if config["cover"]["author"]:
            self.assertEqual(config["title_break_before"], dict(zh="auto", en="auto"))
            self.assertEqual(config["cover"]["author"], CANARY)
            self.assertIn("# " + CANARY, title)
            self.assertEqual(config["paths"]["docx"], "build/" + self.public)
        else:
            self.assertNotIn(CANARY, title)
        result = self.original_export(stage, edition, True)
        docx = stage / "build" / self.public
        docx.parent.mkdir(exist_ok=True)
        docx.write_bytes(title.encode())
        return dict(result, draft_sha256=result["sha256"], docx_sha256=cp.digest(docx.read_bytes()))

    def test_local_cover_preserves_public_draft_and_commit(self):
        self.setup_local_word()
        before = (self.root / "frontmatter/title.md").read_bytes()
        with patch.object(cp, "load_cover", side_effect=AssertionError):
            cp.checkpoint(self.root, True)
        draft = (self.dest / "draft.md").read_bytes()
        with patch.object(cp, "export", self.local_word), patch.object(cp, "print_inventory", return_value={}):
            result = cp.checkpoint(self.root)
        self.assertEqual((result["status"], result["local_cover"]), ("upgraded", True))
        self.assertEqual(result["stub_count"], len(self.cfg["cover"]) - 1)
        self.assertNotIn(CANARY, json.dumps(result))
        self.assertEqual((self.root / "frontmatter/title.md").read_bytes(), before)
        self.assertEqual(wc.load(self.root / "word_config.json"), self.cfg)
        self.assertEqual((self.dest / "draft.md").read_bytes(), draft)
        self.assertIn(CANARY.encode(), (self.dest / self.public).read_bytes())
        for file in self.dest.iterdir():
            if file.name != self.public:
                self.assertNotIn(CANARY.encode(), file.read_bytes())
        self.assertEqual(self.cli()["status"], "reused")
        self.local.write_bytes(self.local.read_bytes() + b" ")
        self.assertIn("--preview", self.cli(ok=False)["error"])
        self.assertIn("--preview", self.cli("--public-cover", ok=False)["error"])
        self.assertFalse(self.cli("--public-cover", "--assemble-only", ok=False)["ok"])

    def test_local_cover_preview_identity_and_public_option(self):
        self.setup_local_word()
        with patch.object(cp, "export", self.local_word), patch.object(cp, "print_inventory", return_value={}):
            first = cp.checkpoint(self.root, preview=True)
            self.assertEqual(cp.checkpoint(self.root, preview=True)["status"], "reused")
            self.local.write_bytes(self.local.read_bytes() + b"\n")
            second = cp.checkpoint(self.root, preview=True)
            with patch.object(cp, "load_cover", side_effect=AssertionError):
                public = cp.checkpoint(self.root, preview=True, public_cover=True)
        self.assertFalse(public["local_cover"])
        self.assertEqual(len({r["snapshot"] for r in (first, second, public)}), 3)
        self.assertNotIn(CANARY.encode(), (self.root / public["directory"] / self.public).read_bytes())

    def test_local_cover_rejects_unsafe_paths_and_mid_export_change(self):
        self.setup_local_word()
        self.git("add", "-f", "profile.json")
        with patch("local_cover.load", side_effect=AssertionError), self.assertRaises(cp.Refusal):
            cp.checkpoint(self.root)
        self.git("restore", "--staged", "profile.json")
        ignore = self.root / ".gitignore"
        ignore.write_bytes(b"/profile.json\n")
        with self.assertRaisesRegex(cp.Refusal, "Word"):
            cp.checkpoint(self.root)
        ignore.write_bytes(b"/profile.json\n/build/*\n")
        def change(*args):
            report = self.local_word(*args)
            self.local.write_bytes(self.local.read_bytes() + b"\n")
            return report
        with patch.object(cp, "export", change), self.assertRaisesRegex(cp.Refusal, "已变化"):
            cp.checkpoint(self.root)
        self.assertFalse(self.dest.exists())

    def test_chart_style_uses_preview_and_keeps_unmodified_delivery(self):
        config = self.root / "word_config.json"
        cfg = wc.load(config)
        cfg["chart_style"] = "print"
        for name, data in wc.split(cfg).items():
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(cp.encode(data))
        (self.root / ".gitignore").write_bytes(b"/build/*\n")
        self.git("add", ".")
        self.commit()
        before = config.read_bytes()
        committed = self.cli("--assemble-only")
        self.assertEqual(committed["chart_style"], "print")
        self.assertIn("commit", committed)
        original = (self.dest / cp.SUMMARY).read_bytes()
        created = []
        for style in ("auto", "mono", "print"):
            result = self.cli("--assemble-only", "--style", style)
            self.assertNotIn("index", result)
            self.assertNotIn("commit", result)
            self.assertIn("独立磁盘预览", result["chart_style_notice"])
            self.assertEqual(result["chart_style"], style)
            dest = self.root / result["directory"]
            self.assertEqual(dest, self.root / "build/preview" / result["snapshot"][:12])
            receipt = cp.decode((dest / cp.SUMMARY).read_bytes())
            self.assertEqual(receipt["chart_style"], style)
            created.append(result["snapshot"])
        self.assertEqual(len(set(created)), 3)
        again = self.cli("--assemble-only", "--chart-style", "mono", "--preview")
        self.assertEqual((again["status"], again["snapshot"]), ("reused", created[1]))
        implicit = self.cli("--assemble-only", "--preview")
        self.assertEqual(implicit["chart_style"], "print")
        self.assertNotIn(implicit["snapshot"], created)
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual((self.dest / cp.SUMMARY).read_bytes(), original)
        with self.assertRaises(cp.Refusal):
            cp.checkpoint(self.root, True, chart_style="invalid")

    def test_chart_style_follows_full_stage_through_local_cover(self):
        self.setup_local_word()
        config = self.root / "word_config.json"
        before = config.read_bytes()
        review = cp.review_outputs
        calls = []

        def inspect_stage(stage, step):
            raw = cp.decode((stage / "word_config.json").read_bytes())
            self.assertNotIn("preset", raw)
            self.assertEqual(raw["chart_style"], "mono")
            self.assertEqual(bool(raw["cover"]["author"]), step == "export")
            calls.append(step)

        def inspect_review(stage, manifest):
            inspect_stage(stage, "review")
            return review(stage, manifest)

        def inspect_word(stage, edition, assemble_only):
            inspect_stage(stage, "export")
            return self.local_word(stage, edition, assemble_only)

        with patch.object(cp, "review_outputs", inspect_review), patch.object(cp, "export", inspect_word), \
                patch.object(cp, "print_inventory", return_value={}), patch.object(cp, "publish_index", side_effect=AssertionError):
            result = cp.checkpoint(self.root, complete=True, chart_style="mono")
        self.assertEqual(calls, ["review", "export"])
        self.assertTrue(result["local_cover"])
        self.assertEqual(result["chart_style"], "mono")
        self.assertEqual(result["hidden_sections"], [])
        self.assertIn("snapshot", result)
        self.assertEqual(config.read_bytes(), before)
        self.assertFalse((self.root / "build/complete").exists())

    def test_upgrade_uses_verified_inputs(self):
        cfg_file = self.root / "word_config.json"
        cfg = wc.load(cfg_file)
        cfg["paths"]["template_dir"] = "source/templates"
        folder = self.root / cfg["paths"]["template_dir"]
        folder.mkdir(parents=True)
        for name in cfg["template"]["sha256"]:
            data = name.encode()
            (folder / name).write_bytes(data)
            cfg["template"]["sha256"][name] = cp.digest(data)
        cfg_file.write_bytes(cp.encode(cfg))
        self.git("add", "word_config.json")
        self.commit()
        self.cli("--assemble-only")
        old = (self.dest / "draft.md").read_bytes()
        saved_export = cp.export

        def fake_word(stage, edition, assemble_only):
            self.assertFalse(assemble_only)
            report = saved_export(stage, edition, True)
            docx = stage / cfg["paths"]["docx"]
            docx.parent.mkdir(exist_ok=True)
            docx.write_bytes(b"synthetic output")
            audit = stage / cfg["paths"]["audit_dir"] / "word_audit.json"
            audit.parent.mkdir(exist_ok=True, parents=True)
            audit.write_bytes(cp.encode(dict(ok=True, sha256=cp.digest(docx.read_bytes()),
                                             title_counts=dict(chapters=1), artwork=dict(embedded=0, images=[]))))
            return dict(report, draft_sha256=report["sha256"], docx_sha256=cp.digest(docx.read_bytes()))

        with patch.object(cp, "export", fake_word):
            self.assertEqual(cp.checkpoint(self.root)["status"], "upgraded")
        receipt = cp.decode((self.dest / cp.SUMMARY).read_bytes())
        self.assertFalse(list(self.dest.glob("*.html")))
        self.assertEqual(set(receipt["outputs"]),{"draft.md","thesis.docx",*cp.STATS,*cp.REVIEW,*cp.DERIVED})
        self.assertEqual(cp.decode((self.dest / "review.json").read_bytes())["mode"], "word")
        inventory = receipt["artwork"]
        self.assertNotIn("figures/index.json", receipt["inputs"])
        for name in cp.DERIVED:
            self.assertEqual(receipt["outputs"][name],cp.digest((self.dest / name).read_bytes()))
        self.assertIs(type(receipt["warnings"]), int)
        self.assertEqual(inventory, dict(chapters=1, embedded=0, images=[]))
        self.assertEqual((self.dest / "draft.md").read_bytes(), old)
        self.assertEqual(self.cli()["status"], "reused")
        self.assertEqual(self.cli("--assemble-only")["mode"], "word")
        reading = self.dest / "reading"
        reading.mkdir()
        item = reading / "front"
        item.mkdir()
        sample = item / "front.docx"
        sample.write_bytes(b"independent data")
        self.assertEqual(self.cli()["status"], "reused")
        self.assertEqual(sample.read_bytes(), b"independent data")
        (self.dest / "unexpected.docx").write_bytes(b"unrelated")
        self.cli(ok=False)

    def test_reading_directory_does_not_authorize_links_or_extra_files(self):
        self.cli("--assemble-only")
        # Only Word deliveries can own a reading directory.
        (self.dest / "reading").mkdir()
        self.cli("--assemble-only", ok=False)

        other = self.base / "test-word"
        other.mkdir()
        names = {*cp.STATS, *cp.DERIVED, *cp.REVIEW, "full.docx"}
        (other / cp.SUMMARY).write_bytes(cp.encode(dict(schema="thesis-checkpoint/1", commit=self.head,
            mode="word", outputs={name: cp.digest(b"test") for name in names})))
        for name in names:
            (other / name).write_bytes(b"test")
        spec = dict(draft="draft.md", docx="full.docx")
        alias = other / "reading"
        alias.write_bytes(b"authored file")
        with self.assertRaises(cp.Refusal):
            cp.existing(other, self.head, spec)
        alias.unlink()
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(self.dest), str(alias))
        else:
            alias.symlink_to(self.dest, target_is_directory=True)
        with self.assertRaises(cp.Refusal):
            cp.existing(other, self.head, spec)


if __name__ == "__main__":
    unittest.main()
