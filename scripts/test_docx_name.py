"""Offline checks of title-based Word names using public sources and synthetic identities."""
from argparse import ArgumentParser
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import word_config as wc
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import audit_word
import body_stats
import build_word
import chapter_stats
import checkpoint
import export_editions
import private_export
from check_project import Check
from docx_name import TitleError, docx_name
from editions import profiles
from test_edition_fixture import dual_editions


STARTER = Path(__file__).resolve().parents[1] / "assets/starter"
PATTERN = "build/{title}.docx"


class DocxNameTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "样例"
        shutil.copytree(STARTER, self.root)
        self.man = self.root / "manifest.json"
        self.source = json.loads(self.man.read_bytes())
        self.config = self.root / self.source["config"]
        self.cfg = wc.load(self.config)
        self.cfg["paths"]["docx"] = PATTERN
        self.config.write_bytes(private_export.encode(self.cfg))
        self.title = self.root / self.source["title"]
        self.title.write_text("# 两级设计\n\n## Example\n", encoding="utf-8-sig")
        env = patch.dict(os.environ, {k: v for k, v in os.environ.items()
                                     if not k.upper().startswith("THESIS_")}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def specs(self):
        return profiles(self.source, self.cfg, root=self.root)

    def test_file_name(self):
        self.assertEqual(self.specs()["full"]["docx"], "build/两级设计.docx")
        self.assertEqual(docx_name("out/{title}-A.docx", title='论/文:*?"<>|\\甲{乙}'),
                         "out/论_文_甲_乙_-A.docx")
        self.assertEqual(docx_name(PATTERN, title=" ../测试.. "), "build/_测试.docx")
        self.assertEqual(docx_name("out/fixed.docx"), "out/fixed.docx")
        self.assertEqual(self.cfg["paths"]["docx"], PATTERN)

    def test_refuse_unsafe_and_unusable(self):
        for value in ["", " . ", "???", "aux", "LPT1.xx", "CON", "甲\n乙", "长" * 84]:
            with self.subTest(value=value), self.assertRaisesRegex(TitleError, "build/thesis.docx"):
                docx_name(PATTERN, title=value)
        for path in ["../{title}.docx", "/{title}.docx", "D:/{title}.docx", ".git/{title}.docx",
                     "out/{title}/x.docx", "out/{title}.md", "{title}-{title}.docx"]:
            with self.subTest(path=path), self.assertRaises(TitleError):
                docx_name(path, title="甲")
        self.title.write_text("## Wrong heading", encoding="utf8")
        issues = Check(self.man).result(False)["issues"]
        self.assertTrue(any(x["code"] == "docx-title" for x in issues), issues)
        self.title.unlink()
        with self.assertRaises(TitleError):
            self.specs()
        self.source["editions"]["full"]["docx"] = "build/fixed.docx"
        self.assertEqual(self.specs()["full"]["docx"], "build/fixed.docx")

    def test_editions_and_collisions(self):
        dual_editions(self.source)
        self.assertEqual(self.specs()["no_appendix"]["docx"], "build/thesis_no_appendix.docx")
        special = self.source["editions"]["no_appendix"]
        special["docx"] = "build/{title}-简版.docx"
        self.assertEqual(self.specs()["no_appendix"]["docx"], "build/两级设计-简版.docx")
        special["docx"] = "BUILD/两级设计.DOCX"
        with self.assertRaises(ValueError):
            self.specs()

    def test_protect_existing_files_and_statistics(self):
        dest = self.root / "build/两级设计.docx"
        with self.assertRaises(ValueError):
            chapter_stats.check_outputs(self.root, dest, self.source, self.cfg)
        dest.parent.mkdir()
        dest.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "不覆盖"):
            export_editions.preflight(self.man, ["full"], self.specs(), False, False)
        draft = self.root / self.cfg["paths"]["draft"]
        shutil.copyfile(self.title, draft)
        args = ["build_word", "--config", str(self.config)]
        with patch.object(sys, "argv", args), redirect_stderr(StringIO()) as err:
            with self.assertRaises(SystemExit):
                build_word.main()
        self.assertIn("已存在", err.getvalue())
        self.assertEqual(dest.read_bytes(), b"keep")

    def test_externally_configured_reports_and_fingerprints(self):
        self.cfg["column_widths"] = {"主要符号表": [1, 2]}
        self.cfg["structural_sections"] = [{"chapter":1, "titles":["示例"]}]
        for name, value in wc.split(self.cfg).items():
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(private_export.encode(value))
        config = self.config.read_bytes()
        draft = self.root / self.cfg["paths"]["draft"]
        shutil.copyfile(self.title, draft)
        args = ["tool", "--config", str(self.config)]
        with patch.object(sys, "argv", args):
            audit, _ = audit_word.cli_inputs(ArgumentParser(), True)
        effective = wc.fingerprint(build_word.load_config(self.config)[1])
        self.assertEqual(effective, audit.effective_config_sha256)
        widths = self.root / "source/table-widths.json"
        rules = self.root / "source/section-checks.json"
        for flag, path in (("--json", widths), ("--page-cache", rules)):
            before = path.read_bytes()
            with patch.object(sys, "argv", args + [flag, str(path)]), redirect_stderr(StringIO()):
                with self.assertRaises(SystemExit):
                    build_word.main()
            self.assertEqual(path.read_bytes(), before)
        widths.write_text(json.dumps({"主要符号表": [1, 3]}), "utf8")
        self.assertEqual(config, self.config.read_bytes())
        self.assertNotEqual(effective, wc.fingerprint(build_word.load_config(self.config)[1]))

    def test_standalone_commands_respect_actual_draft(self):
        draft = self.root / "another.md"
        draft.write_text("# 另一稿\n\n## Example\n", encoding="utf8")
        expected = self.root / "build/另一稿.docx"
        self.assertEqual(build_word.configured_paths(self.config, self.cfg, draft=draft)["docx"], expected)
        path = self.root / "literal.docx"
        self.assertEqual(build_word.configured_paths(self.config, self.cfg, docx=path)["docx"], path)
        args = ["audit", "--config", str(self.config)]
        with patch.object(sys, "argv", args + ["--source", str(draft)]):
            self.assertEqual(audit_word.cli_inputs(ArgumentParser(), True)[0].docx, expected)
        with patch.object(sys, "argv", args), patch.dict(os.environ, THESIS_DRAFT=str(draft)):
            with patch.object(body_stats, "inspect", side_effect=RuntimeError) as inspect:
                with self.assertRaises(RuntimeError):
                    body_stats.main()
                self.assertEqual(inspect.call_args.args[0], expected)

    def test_private_export_uses_provided_title_without_diagnostics(self):
        dest = self.root.parent / "out"
        args = ["export", "--manifest", str(self.man), "--out-dir", str(dest)]
        with patch.object(private_export, "identity", return_value="synthetic"), \
                patch.object(private_export, "personal", return_value=("临时题名", "Sample")), \
                patch.object(private_export, "templates", return_value=self.root / "templates"), \
                patch.object(private_export, "export") as export, redirect_stdout(StringIO()) as out:
            private_export.main(args)
        specs, files = export.call_args.args[3:5]
        self.assertEqual(specs["full"]["docx"], "build/临时题名.docx")
        self.assertIn("临时题名", files[Path(self.source["title"])].decode())
        self.assertNotIn("临时题名", out.getvalue())
        self.assertNotIn("临时题名", self.title.read_text("utf8"))
        with self.assertRaises(private_export.Refusal) as caught:
            private_export.selected_profiles(self.source, self.cfg, None, False, title="保密" * 100)
        self.assertNotIn("保密", str(caught.exception))

    def test_checkpoint_and_assembly_use_snapshot_not_worktree(self):
        stage = self.root.parent / "snapshot"
        stage.mkdir()
        def checkout(root, target, entries, names, hashes):
            for name in set(names) - hashes.keys():
                data = (root / name).read_bytes()
                if name == self.source["title"]:
                    data = "# 已存稿\n\n## Example\n".encode()
                path = target / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(data)
                hashes[name] = checkpoint.digest(data)

        with patch.object(checkpoint, "tree", return_value={}), patch.object(checkpoint, "checkout", checkout):
            _, edition, spec, hashes = checkpoint.snapshot(self.root, stage, "synthetic")
        self.assertEqual(spec["docx"], "build/已存稿.docx")
        self.assertIn(self.source["title"], hashes)
        check = Check(stage / "manifest.json").result(False)
        self.assertTrue(check["ok"], check)
        checkpoint.export(stage, edition, True)
        self.assertTrue((stage / spec["draft"]).read_text("utf8").startswith("# 已存稿"))
        self.assertFalse(list(stage.rglob("*{title}*")))


if __name__ == "__main__":
    unittest.main()
