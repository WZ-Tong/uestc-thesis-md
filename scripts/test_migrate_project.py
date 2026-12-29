"""Synthetic tests for preview, relocation, source preservation and activation boundaries."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

import word_config as wc

from migrate_project import migrate
from private_export import Refusal, decode, encode
from project import STARTER, SKILL


def snapshot(root):
    return {f.relative_to(root): sha256(f.read_bytes()).hexdigest()
            for f in root.rglob("*") if f.is_file()}


@unittest.skipUnless(shutil.which("git"), "Git required")
class MigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.src = self.base / "old"
        self.dst = self.base / "new"
        self.src.mkdir()
        self.draft = self.src / "text.md"
        self.env = {k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_AUTHOR_NAME="Synthetic", GIT_COMMITTER_NAME="Synthetic",
                        GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")

    def git(self, folder, *args):
        return subprocess.run(["git", *args], cwd=folder, env=self.env, check=True,
                              capture_output=True).stdout.decode().strip()

    def test_body_requires_template_and_manifest_preserves_it(self):
        self.draft.write_text("# 第一章 绪论\n\n正文。\n", encoding="utf8")
        with self.assertRaisesRegex(Refusal, "--degree"):
            migrate(self.draft, self.dst, True)
        self.assertFalse(self.dst.exists())
        for mode in ("professional", "professional-field"):
            with self.subTest(mode=mode):
                dest = self.base / mode
                preview = migrate(self.draft, dest, degree=mode)
                self.assertEqual(preview["degree"], mode)
                self.assertFalse(dest.exists())
                migrated = migrate(self.draft, dest, True, degree=mode)
                self.assertEqual(migrated["degree"], mode)
                config = decode((dest / "word_config.json").read_bytes())
                self.assertEqual(config["preset"], wc.PROFESSIONAL)
                self.assertIs(config["include_professional_field"], mode == "professional-field")
                with self.assertRaisesRegex(Refusal, "--degree"):
                    migrate(dest, self.dst, True, degree="academic")
                self.assertFalse(self.dst.exists())
                other = self.base / (mode + "-copy")
                self.assertEqual(migrate(dest, other, True)["degree"], mode)
                self.assertEqual(decode((other / "word_config.json").read_bytes()), config)

    def test_draft_preview_and_write(self):
        image = self.src / "diagrams" / "sample.svg"
        image.parent.mkdir()
        image.write_bytes((SKILL / "assets/demo/figures/samples/group-a.svg").read_bytes())
        self.draft.write_text("# 第一章 原稿\n\n![图{样品}　样品](diagrams/sample.svg)\n\n"
                              "~~~text\n# 第三章 示例\n~~~\n\n# 第二章 方法\n\n正文。\n", encoding="utf8")
        before = snapshot(self.base)
        preview = migrate(self.draft, self.dst, degree="academic")
        self.assertEqual(before, snapshot(self.base))
        self.assertEqual(preview["chapters"], 2)
        self.assertFalse(preview["written"])
        report = migrate(self.draft, self.dst, True, degree="academic")
        self.assertTrue(report["written"])
        self.assertEqual(report["images"], 1)
        self.assertEqual(self.git(self.dst, "check-ignore", "build/profile.example.json"),
                         "build/profile.example.json")
        self.assertFalse((self.dst / "profile.json").exists())
        self.assertIn("errors", report["preflight"])
        self.assertEqual(image.read_bytes(), (self.dst / "figures/diagrams/sample.svg").read_bytes())
        source = self.dst / "source/chapters/ch01.md"
        self.assertIn("](../../figures/diagrams/sample.svg)", source.read_text("utf8"))
        self.assertIn("第三章 示例", source.read_text("utf8"))
        self.assertFalse((self.dst / "source/appendices/appendix_a.md").exists())
        self.assertEqual(self.git(self.dst, "ls-files"), "")
        self.assertEqual(self.git(self.dst, "for-each-ref"), "")
        self.assertFalse((self.dst / ".git/hooks/post-commit").exists())

    def test_manifest_and_current_source(self):
        shutil.copytree(STARTER, self.src, dirs_exist_ok=True)
        (self.src / "references").rename(self.src / "library")
        m = decode((self.src / "manifest.json").read_bytes())
        m["references_library"] = "library/metadata.json"
        (self.src / "manifest.json").write_bytes(encode(m))
        (self.src / "materials").mkdir()
        (self.src / "figures/index.json").rename(self.src / "materials/figures.json")
        self.git(self.src, "init", "--quiet", "--template=")
        self.git(self.src, "add", ".")
        self.git(self.src, "commit", "-qm", "baseline")
        origin = self.src / "chapters/ch01.md"
        origin.write_bytes(origin.read_bytes() + "\n修订。\n".encode())
        (self.src / "profile.json").write_text("never import this")
        (self.src / "build").mkdir()
        (self.src / "build/profile.example.json").write_bytes(b"do not copy existing examples")
        config = self.src / "word_config.json"
        cfg = wc.load(config)
        cfg["cover"]["additional_field"] = ""
        cfg["column_widths"] = {"表{样品分组}": [70, 75]}
        cfg["structural_sections"] = [dict(chapter=1, titles=["试验"])]
        config.write_bytes(encode(cfg))
        before = snapshot(self.src)
        result = migrate(self.src, self.dst, True)
        self.assertEqual(before, snapshot(self.src))
        self.assertEqual(result["git"]["commit"], self.git(self.src, "rev-parse", "HEAD"))
        self.assertTrue(result["git"]["uncommitted"])
        self.assertEqual(result["preflight"]["errors"], 0)
        pages = {"index": "build/index.html", "data": "build/index.json", "script": "build/data.js"}
        self.assertEqual(result["local_pages"], pages)
        self.assertEqual(decode((self.dst / "MIGRATION.json").read_bytes())["local_pages"], pages)
        self.assertFalse(any((self.dst / "source").glob("*.md")))
        self.assertEqual({p.name for p in (self.dst / "build").iterdir()},
                         {"index.html", "index.json", "data.js", "profile.example.json"})
        self.assertNotIn("build/profile.example.json", result["inputs"])
        sample = decode((self.dst / "build/profile.example.json").read_bytes())
        self.assertEqual(sample["cover"].keys(), cfg["cover"].keys())
        self.assertTrue(all(value.startswith("【示例】") for value in
                            (sample["title_zh"], sample["title_en"], *sample["cover"].values())))
        self.assertTrue((self.dst / "build/profile.example.json").read_bytes()
                        != (self.src / "build/profile.example.json").read_bytes())
        from build_index import viewer_template
        self.assertEqual((self.dst / pages["index"]).read_bytes(), viewer_template())
        self.assertEqual(self.git(self.dst, "check-ignore", "--", *pages.values()).splitlines(),
                         ["build/index.json", "build/data.js"])
        self.assertEqual(decode((self.dst / pages["data"]).read_bytes())["entries"], [])
        self.assertEqual(self.git(self.dst, "for-each-ref"), "")
        self.assertFalse((self.dst / ".git/hooks/post-commit").exists())
        self.assertIn("build/index.html", (self.dst / "README.md").read_text("utf8"))
        self.assertNotIn("profile.json", result["inputs"])
        self.assertNotIn(str(self.base), json.dumps(result, ensure_ascii=False))
        self.assertFalse((self.dst / "profile.json").exists())
        self.assertEqual(origin.read_bytes(), (self.dst / "source/chapters/ch01.md").read_bytes())
        self.assertTrue((self.dst / "references/metadata.json").exists())
        self.assertTrue((self.dst / "figures").is_dir())
        self.assertFalse((self.dst / "figures/index.json").exists())
        self.assertNotIn("figures/index.json", (self.dst / "README.md").read_text("utf8"))
        short = decode((self.dst / "word_config.json").read_bytes())
        self.assertEqual(short["preset"], "uestc-master-v1")
        external = {"source/table-widths.json", "source/section-checks.json"}
        self.assertEqual(set(wc.dependencies(short)), external)
        self.assertNotIn("column_widths", short)
        self.assertNotIn("structural_sections", short)
        self.assertNotIn("template", short)
        restored = wc.load(self.dst / "word_config.json")
        for key in ("cover", "column_widths", "structural_sections"):
            self.assertEqual(restored[key], cfg[key])
        self.assertEqual(restored["paths"]["template_dir"], "templates")
        self.assertFalse((self.dst / "templates").exists())
        self.assertFalse((self.dst / "source/templates").exists())
        self.assertEqual(restored["paths"]["docx"], "build/{title}.docx")
        next_dest = self.base / "another"
        migrated = migrate(self.dst / "manifest.json", next_dest, True)
        self.assertEqual(migrated["preflight"]["errors"], 0)
        self.assertFalse((next_dest / "source/source").exists())
        for name in external:
            self.assertEqual(migrated["inputs"][name], sha256((self.dst / name).read_bytes()).hexdigest())
            self.assertEqual((next_dest / name).read_bytes(), (self.dst / name).read_bytes())

    def test_keep_only_nonreproducible_index(self):
        shutil.copytree(STARTER, self.src, dirs_exist_ok=True)
        path = self.src / "figures/index.json"
        data = decode(path.read_bytes())
        next(iter(data.values()))["source"] = "独有的旧素材记录"
        path.write_bytes(encode(data))
        report = migrate(self.src, self.dst, True)
        self.assertEqual((self.dst / "figures/index.json").read_bytes(), path.read_bytes())
        self.assertTrue(any("figures/index.json" in note for note in report["notices"]))

    def test_unrecognized_outline_preserves_sources_and_creates_index(self):
        shutil.copytree(STARTER, self.src, dirs_exist_ok=True)
        manifest = self.src / "manifest.json"
        source = decode(manifest.read_bytes())
        source["outline"] = {"front": [{"heading": "无级别标题", "summary": "待核"}]}
        manifest.write_bytes(encode(source))
        before = snapshot(self.src)
        report = migrate(self.src, self.dst, True)
        self.assertEqual(before, snapshot(self.src))
        self.assertTrue(report["written"])
        self.assertEqual(set(report["local_pages"]), {"index", "data", "script"})
        self.assertTrue((self.dst / "build/index.json").is_file())
        self.assertEqual((self.dst / "source/chapters/ch01.md").read_bytes(),
                         (self.src / "chapters/ch01.md").read_bytes())
        self.assertEqual(self.git(self.dst, "for-each-ref"), "")

    def test_ambiguous_and_unsafe(self):
        for text in ("无标题", "# 摘要\n\n# 第一章 研究", "# 第一章 研究\n\n# 非章节"):
            self.draft.write_text(text, encoding="utf8")
            with self.assertRaises(Refusal):
                migrate(self.draft, self.dst, True, degree="academic")
        self.assertFalse(self.dst.exists())
        self.draft.write_text("# 第一章 研究\n\n![原图](../outside.png)\n", encoding="utf8")
        outside = self.base / "outside.png"
        outside.write_bytes(b"outside")
        report = migrate(self.draft, self.dst, True, degree="academic")
        self.assertEqual(report["images"], 0)
        self.assertNotIn("outside.png", report["inputs"])
        self.assertIn("../outside.png", (self.dst / "source/chapters/ch01.md").read_text("utf8"))
        old = snapshot(self.dst)
        with self.assertRaises(Refusal):
            migrate(self.draft, self.dst, True, degree="academic")
        self.assertEqual(old, snapshot(self.dst))

    def test_overlap_and_profile_refusal(self):
        shutil.copytree(STARTER, self.src, dirs_exist_ok=True)
        with self.assertRaises(Refusal):
            migrate(self.src, self.src / "nested", True)
        m = decode((self.src / "manifest.json").read_bytes())
        m["config"] = "profile.json"
        (self.src / "manifest.json").write_bytes(encode(m))
        with self.assertRaises(Refusal):
            migrate(self.src, self.dst, True)
        self.assertFalse(self.dst.exists())


if __name__ == "__main__":
    unittest.main()
