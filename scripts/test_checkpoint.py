"""Isolated checkpoint tests using a public starter and synthetic Git identities."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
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

    def test_committed_only_and_immutable(self):
        (self.root / "profile.json").write_text(CANARY)
        (self.root / "chapters/ch01.md").write_text(CANARY)
        self.git("add", "chapters/ch01.md")
        (self.root / "manifest.json").write_text(CANARY)
        (self.root / "word_config.json").write_text(CANARY)
        self.assertEqual(self.cli("--assemble-only")["status"], "created")
        saved = cp.decode((self.dest / cp.SUMMARY).read_bytes())
        self.assertIn("library/metadata.json", saved["inputs"])
        self.assertEqual({p.name for p in self.dest.iterdir()}, {*cp.STATS, cp.SUMMARY, "draft.md"})
        for file in self.dest.iterdir():
            self.assertNotIn(CANARY.encode(), file.read_bytes())
        self.assertEqual(self.cli("--assemble-only")["status"], "reused")
        draft = self.dest / "draft.md"
        draft.write_text("manual")
        self.cli("--assemble-only", ok=False)
        self.assertEqual(draft.read_text(), "manual")

    def test_missing_templates_and_blocked_dest(self):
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

    def test_gitlink_requires_clean_matching_tool(self):
        tool = self.base / "test-tool"
        (tool / "scripts").mkdir(parents=True)
        (tool / "VERSION").write_bytes(b"0.0")
        runtime = tool / "scripts/runtime.py"
        runtime.write_bytes(b"# synthetic\n")
        self.git("-C", str(tool), "init", "-q")
        self.git("-C", str(tool), "add", ".")
        self.git("-C", str(tool), "commit", "-q", "-m", CANARY)
        oid = self.git("-C", str(tool), "rev-parse", "HEAD")
        self.git("update-index", "--add", "--cacheinfo", "160000", oid, "tools/uestc-thesis-md")
        self.commit()
        with patch.object(cp, "SKILL", tool):
            self.assertEqual(cp.tool_version(self.root, self.head)["gitlink"], oid)
            runtime.write_bytes(b"# edited\n")
            with self.assertRaises(cp.Refusal):
                cp.tool_version(self.root, self.head)
            self.git("-C", str(tool), "commit", "-qam", "different")
            with self.assertRaises(cp.Refusal):
                cp.tool_version(self.root, self.head)

    def test_upgrade_uses_verified_inputs(self):
        cfg_file = self.root / "word_config.json"
        cfg = cp.decode(cfg_file.read_bytes())
        folder = self.root / cfg["paths"]["template_dir"]
        folder.mkdir()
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
        inventory = receipt["artwork"]
        self.assertIn("materials/figures.json", receipt["inputs"])
        self.assertIs(type(receipt["warnings"]), int)
        self.assertEqual(inventory, dict(chapters=1, embedded=0, images=[]))
        self.assertEqual((self.dest / "draft.md").read_bytes(), old)
        self.assertEqual(self.cli()["status"], "reused")
        self.assertEqual(self.cli("--assemble-only")["mode"], "word")


if __name__ == "__main__":
    unittest.main()
