"""Public, synthetic previews. No commits, real templates, personal files or renderer."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import checkpoint as cp
from project import starter


@unittest.skipUnless(shutil.which("git"), "Git required")
class PreviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "磁盘预览"
        for name, content in starter("academic").items():
            file = self.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
        cp.git(self.root, "init", "-q", "--template=")
        self.chapter = self.root / "source/chapters/ch01.md"
        self.preview = self.root / "build/preview"
        self.manifest = self.root / "manifest.json"

    def cli(self, *flags, success=True):
        out = StringIO()
        with redirect_stdout(out), patch.object(cp, "publish_index", side_effect=AssertionError):
            status = cp.main(["--root", str(self.root), "--preview", "--assemble-only", *flags])
        self.assertEqual(status, 0 if success else 1, out.getvalue())
        return json.loads(out.getvalue())

    def test_before_first_commit_uses_disk_and_never_publishes_to_git(self):
        cp.git(self.root, "add", "source/chapters/ch01.md")
        self.chapter.write_bytes(self.chapter.read_bytes() + "\n磁盘新段落。\n".encode())
        before = cp.git(self.root, "status", "--porcelain")
        index = (self.root / ".git/index").read_bytes()
        normal = self.cli()
        self.assertNotIn("index", normal)
        self.assertNotIn("commit", normal)
        self.assertRegex(normal["snapshot"], "^[a-f0-9]{64}$")
        dest = self.root / normal["directory"]
        self.assertEqual(dest, self.preview / normal["snapshot"][:12])
        saved = cp.decode((dest / cp.SUMMARY).read_bytes())
        self.assertEqual(saved["schema"], "thesis-preview/1")
        self.assertEqual(saved["inputs"]["source/chapters/ch01.md"], cp.digest(self.chapter.read_bytes()))
        self.assertIn("references/metadata.json", saved["inputs"])
        for obj in (saved, cp.decode((dest / "review.json").read_bytes())):
            self.assertEqual(obj["snapshot"], normal["snapshot"])
            self.assertNotIn("commit", obj)
        self.assertFalse((dest / "notes.md").exists())
        self.assertIn("source/chapters/", (dest / "notes.json").read_text("utf8"))
        self.assertIn("未包含", normal["scope_notice"])
        self.assertEqual(normal["scope_notice"], self.cli()["scope_notice"])
        text = (dest / "draft.md").read_text("utf8")
        self.assertIn("磁盘新段落", text)
        self.assertNotIn("# 附录", text)
        self.assertEqual(self.cli()["status"], "reused")
        full = self.cli("--complete")
        self.assertNotEqual(normal["snapshot"], full["snapshot"])
        self.assertEqual(full["hidden_sections"], [])
        folder = self.root / full["directory"]
        self.assertIn("# 附录", (folder / "draft.md").read_text("utf8"))
        self.assertIn("术语说明", (folder / "outline.md").read_text("utf8"))
        self.assertNotIn("术语说明", (dest / "outline.md").read_text("utf8"))
        self.assertFalse((self.root / "build/index.json").exists())
        self.assertEqual(before, cp.git(self.root, "status", "--porcelain"))
        self.assertEqual(index, (self.root / ".git/index").read_bytes())
        with self.assertRaises(cp.Refusal):
            cp.checkpoint(self.root, True)

    def test_hidden_inputs_are_never_opened_and_do_not_invalidate_preview(self):
        first = self.cli()
        hidden = {"source/appendices/appendix_a.md", "source/appendices/appendix_b.md",
                  "source/frontmatter/symbols.md", "source/frontmatter/abbreviations.md"}
        for name in hidden:
            (self.root / name).unlink()
        with patch.object(cp, "disk_input", wraps=cp.disk_input) as reads:
            again = self.cli()
            self.assertTrue(hidden.isdisjoint(call.args[1] for call in reads.call_args_list))
        self.assertEqual(again["snapshot"], first["snapshot"])
        self.assertEqual(again["status"], "reused")
        self.cli("--complete", success=False)

    def test_input_changes_separate_snapshots_and_unrelated_files_do_not(self):
        cfg = cp.wc.load(self.root / "word_config.json")
        cfg["column_widths"] = {"表{样品分组}": [70, 75]}
        for name, data in cp.wc.split(cfg).items():
            (self.root / name).write_bytes(cp.encode(data))
        first = self.cli()
        saved = self.root / first["directory"] / cp.SUMMARY
        before = saved.read_bytes()
        self.assertIn("source/table-widths.json", cp.decode(before)["inputs"])
        (self.root / "README.md").write_bytes(b"not manuscript")
        self.assertEqual(self.cli()["status"], "reused")
        (self.root / "source/table-widths.json").write_bytes(cp.encode({"表{样品分组}": [65, 70]}))
        second = self.cli()
        self.assertNotEqual(first["snapshot"], second["snapshot"])
        with patch.object(cp.wc, "preset_hash", return_value="a"*64):
            self.assertNotEqual(second["snapshot"], self.cli()["snapshot"])
        self.assertEqual(saved.read_bytes(), before)

    def test_untracked_image_and_chapter_are_selected_but_unrelated_files_are_not(self):
        figures = self.root / "figures"
        figures.mkdir()
        picture = figures / "new.png"
        picture.write_bytes(b"synthetic")
        (figures / "extra.png").write_bytes(b"unreferenced")
        self.chapter.write_bytes(self.chapter.read_bytes().replace(b"]()", b"](../../figures/new.png)", 1))
        stage = self.base / "stage"
        stage.mkdir()
        _, _, _, inputs = cp.snapshot(self.root, stage, None)
        self.assertEqual(inputs["figures/new.png"], cp.digest(picture.read_bytes()))
        self.assertNotIn("figures/extra.png", inputs)
        self.assertFalse(any(name.startswith("build/") for name in inputs))

    def test_only_visible_png_requires_an_external_crop_map(self):
        figures = self.root / "figures"
        figures.mkdir()
        config = self.root / "word_config.json"
        cfg = cp.decode(config.read_bytes())
        cfg["figure_crops"] = "figures/crops.json"
        config.write_bytes(cp.encode(cfg))
        self.chapter.write_bytes(self.chapter.read_bytes().replace(b"]()", b"](../../figures/item.svg)", 1))
        (figures / "item.svg").write_bytes(b"synthetic")
        stage = self.base / "svg-stage"
        stage.mkdir()
        visible, _, _, inputs = cp.snapshot(self.root, stage, None)
        self.assertEqual(visible["figure_crops"], {})
        self.assertNotIn("figures/crops.json", inputs)
        self.chapter.write_bytes(self.chapter.read_bytes().replace(b"item.svg", b"item.png"))
        (figures / "item.png").write_bytes(b"synthetic")
        (figures / "crops.json").write_bytes(cp.encode({"figures/item.png": {}, "figures/hidden.png": {}}))
        stage = self.base / "png-stage"
        stage.mkdir()
        visible, _, _, inputs = cp.snapshot(self.root, stage, None)
        self.assertEqual(visible["figure_crops"], {"figures/item.png": {}})
        self.assertIn("figures/crops.json", inputs)

    def test_preview_upgrade_with_synthetic_word_and_template_verification(self):
        config = self.root / "word_config.json"
        cfg = cp.wc.load(config)
        cfg["paths"].update(template_dir="source/templates", docx="build/preview-test.docx")
        folder = self.root / "source/templates"
        folder.mkdir()
        for name in cfg["template"]["sha256"]:
            template = folder / name
            template.write_bytes(name.encode())
            cfg["template"]["sha256"][name] = cp.digest(template.read_bytes())
        config.write_bytes(cp.encode(cfg))
        first = self.cli()
        dest = self.root / first["directory"]
        draft = (dest / "draft.md").read_bytes()
        export = cp.export

        def synthetic(stage, edition, assemble_only):
            self.assertFalse(assemble_only)
            report = export(stage, edition, True)
            doc = stage / cfg["paths"]["docx"]
            doc.parent.mkdir(exist_ok=True)
            doc.write_bytes(b"synthetic output")
            return dict(report, draft_sha256=report["sha256"], docx_sha256=cp.digest(doc.read_bytes()))

        with patch.object(cp, "export", side_effect=synthetic), patch.object(cp, "print_inventory", return_value={}):
            self.assertEqual(cp.checkpoint(self.root, preview=True)["status"], "upgraded")
        self.assertEqual(cp.checkpoint(self.root, preview=True)["status"], "reused")
        self.assertEqual((dest / "draft.md").read_bytes(), draft)
        self.assertEqual((dest / "preview-test.docx").read_bytes(), b"synthetic output")
        template.write_bytes(b"changed")
        with self.assertRaises(cp.Refusal):
            cp.checkpoint(self.root, preview=True)

    def test_no_overwrite_on_draft_or_receipt_edit(self):
        folder = self.root / self.cli()["directory"]
        for name in ("draft.md", "notes.json", cp.SUMMARY):
            path = folder / name
            original = path.read_bytes()
            changed = original + b" "
            path.write_bytes(changed)
            self.cli(success=False)
            self.assertEqual(path.read_bytes(), changed)
            path.write_bytes(original)
        self.assertEqual(self.cli()["status"], "reused")

    def test_detects_source_edit_during_creation_and_reuse(self):
        original = self.chapter.read_bytes()
        def change():
            self.chapter.write_bytes(original + b"\n")
        export = cp.export
        def during_export(*args):
            report = export(*args)
            change()
            return report
        with patch.object(cp, "export", side_effect=during_export):
            self.assertIn("已变化", self.cli(success=False)["error"])
        self.assertFalse(list(self.preview.glob("*")))
        self.chapter.write_bytes(original)
        self.cli()
        existing = cp.existing
        def during_reuse(*args, **kwargs):
            raw = existing(*args, **kwargs)
            change()
            return raw
        with patch.object(cp, "existing", side_effect=during_reuse):
            self.assertIn("已变化", self.cli(success=False)["error"])

    def test_preview_requires_local_ignored_output(self):
        (self.root / ".gitignore").write_bytes(b"")
        self.assertIn("忽略", self.cli(success=False)["error"])
        self.assertFalse(self.preview.exists())

    def test_disallow_output_private_and_unsafe_dependencies(self):
        data = cp.decode(self.manifest.read_bytes())
        for name in ("PROFILE.JSON", "profile.example.json", ".uestc/data.json", "BUILD/x.json",
                     "../data.json", ".git/config.json"):
            self.manifest.write_bytes(cp.encode(dict(data, references_library=name)))
            with self.assertRaises(cp.Refusal):
                cp.checkpoint(self.root, True, preview=True)
        self.assertFalse(self.preview.exists())

    def test_hardlink_and_junction_are_rejected(self):
        os.link(self.chapter, self.base / "alias")
        self.cli(success=False)
        (self.base / "alias").unlink()
        outside = self.base / "outside"
        outside.mkdir()
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside), str(self.preview))
        else:
            self.preview.symlink_to(outside, target_is_directory=True)
        self.cli(success=False)
        self.assertFalse(list(outside.iterdir()))


if __name__ == "__main__":
    unittest.main()
