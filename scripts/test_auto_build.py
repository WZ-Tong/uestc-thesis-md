"""Local post-commit integration tests. Synthetic Git identities and public inputs only."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import word_config as wc

HERE = Path(__file__).resolve().parent


@unittest.skipUnless(shutil.which("git"), "requires Git")
class HookTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "示例 'two' $x"
        self.hook = self.root / ".git/hooks/post-commit"
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "PYTHON", "THESIS_"))}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="Example", GIT_COMMITTER_NAME="Example",
                        GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")

    def command(self, args, ok=True):
        p = subprocess.run(args, cwd=self.base, env=self.env, encoding="utf-8", capture_output=True,
                           errors="replace", timeout=80)
        self.assertEqual(p.returncode == 0, ok, p.stderr + p.stdout)
        return p

    def git(self, *args):
        return self.command(["git", "-C", self.root, *args])

    def cli(self, *args, tool="auto_build", ok=True):
        p = self.command([sys.executable, "-I", "-S", "-B", "-X", "utf8", HERE / (tool + ".py"),
                          *args, "--root", self.root, "--json"], ok)
        return json.loads(p.stdout)

    def init(self, *args):
        return self.cli("init", "--degree", "academic", *args, tool="project")["auto_build"]

    def test_opt_in_and_missing_templates(self):
        self.assertEqual(self.init("--auto-build")["state"], "enabled")
        (self.root / "templates").mkdir()
        self.assertIn(b"-I -S -B", self.hook.read_bytes())
        self.assertEqual(self.cli("inspect", tool="project")["auto_build"]["mode"], "word")
        self.assertEqual(self.cli(tool="status")["auto_build"]["state"], "enabled")
        self.git("add", ".")
        p = self.git("commit", "-qm", "synthetic")
        self.assertIn("提交已完成", p.stderr)
        self.assertIn("checkpoint.py", p.stderr)
        self.assertEqual(self.git("rev-list", "--count", "HEAD").stdout.strip(), "1")
        oid = self.git("rev-parse", "HEAD").stdout.strip()
        self.assertFalse((self.root / "build" / oid[:12]).exists())
        entries = json.loads((self.root / "build/index.json").read_bytes())["entries"]
        self.assertEqual(entries[0]["commit"], oid)

    def test_trigger_from_installed_skill_only(self):
        self.assertEqual(self.init()["state"], "disabled")
        self.assertFalse(self.hook.exists())
        self.assertEqual(self.cli("enable", "--assemble-only")["mode"], "markdown")
        before = self.hook.read_bytes()
        self.cli("enable", "--assemble-only")
        self.cli("enable", ok=False)
        self.assertEqual(before, self.hook.read_bytes())
        for filename in ("checkpoint.py", "project.py", "build_index.py", "auto_build.py", "json.py"):
            (self.root / filename).write_text("raise RuntimeError('untrusted code')")
        self.env["PYTHONPATH"] = str(self.root)
        self.env["THESIS_CONFIG"] = str(self.root / "missing")
        source = self.root / "source"
        before = {p: p.read_bytes() for p in source.rglob("*.md")}
        page = self.root / "build/index.html"
        page.write_bytes(b"manual")
        self.git("add", ".")
        p = self.git("commit", "-qm", "sample")
        oid = self.git("rev-parse", "HEAD").stdout.strip()
        receipt = self.root / "build" / oid[:12] / "checkpoint.json"
        self.assertTrue(receipt.is_file(), p.stderr)
        record = json.loads(receipt.read_bytes())
        self.assertEqual(record["commit"], oid)
        self.assertFalse(record["complete"])
        self.assertIn("、".join(record["hidden_sections"]), p.stderr)
        self.assertIn("--complete", p.stderr)
        self.assertEqual({p: p.read_bytes() for p in source.rglob("*.md")}, before)
        self.assertEqual({p.name for p in (self.root / "build").iterdir()},
                         {"index.html", "index.json", "data.js", "profile.example.json", oid[:12]})
        self.assertEqual(page.read_bytes(), b"manual")
        self.assertIn("--replace-viewer", p.stderr)
        data = (self.root / "build/data.js").read_text(encoding="utf8")
        self.assertFalse((receipt.parent / "notes.md").exists())
        for name in ("outline.md", "notes.json", "chapters.json", "review.json", "figure-notes.json"):
            self.assertTrue((receipt.parent / name).is_file())
            self.assertIn(name, data)
        self.assertFalse(list(receipt.parent.glob("*.html")))
        self.assertEqual(self.cli("disable")["state"], "disabled")
        self.assertFalse(self.hook.exists())
        self.cli("disable")
        self.git("commit", "--allow-empty", "-qm", "next")
        other = self.git("rev-parse", "HEAD").stdout.strip()
        self.assertFalse((self.root / "build" / other[:12]).exists())

    def test_foreign_and_edited_hooks(self):
        self.init()
        self.hook.parent.mkdir(exist_ok=True)
        self.hook.write_bytes(b"#!/bin/sh\nexit 0\n")
        for action in ("enable", "disable"):
            self.cli(action, ok=False)
        self.assertEqual(self.hook.read_bytes(), b"#!/bin/sh\nexit 0\n")
        self.hook.unlink()
        self.cli("enable")
        changed = self.hook.read_bytes() + b"# local\n"
        self.hook.write_bytes(changed)
        self.assertEqual(self.cli("status")["state"], "blocked")
        self.cli("disable", ok=False)
        self.assertEqual(self.hook.read_bytes(), changed)

    def test_global_and_local_hook_paths(self):
        self.init()
        cfg = self.base / "global"
        cfg.write_text("[core]\n\thooksPath = custom\n")
        self.env["GIT_CONFIG_GLOBAL"] = str(cfg)
        self.cli("enable", ok=False)
        self.env["GIT_CONFIG_GLOBAL"] = os.devnull
        self.git("config", "--local", "core.hooksPath", "custom")
        self.cli("enable", ok=False)
        self.assertFalse(self.hook.exists())
        self.assertIn("hooksPath", self.cli("status")["reason"])

    def test_alias_and_linked_worktree(self):
        self.init()
        outside = self.base / "outside"
        outside.mkdir()
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside), str(self.hook.parent))
        else:
            self.hook.parent.symlink_to(outside, target_is_directory=True)
        self.cli("enable", ok=False)
        self.assertFalse(list(outside.iterdir()))
        self.git("add", ".")
        self.git("commit", "-qm", "synthetic")
        self.git("worktree", "add", "--detach", str(self.base / "linked"))
        self.root = self.base / "linked"
        self.cli("enable", ok=False)
        self.assertFalse(list(outside.iterdir()))

    def test_enable_requires_safe_configuration_dependencies(self):
        self.init()
        cfg = self.root / "word_config.json"
        data = json.loads(cfg.read_bytes())
        for path in ("profile.json", "source/table-widths.json"):
            data["column_widths_file"] = path
            cfg.write_text(json.dumps(data))
            self.cli("enable", ok=False)
            self.assertFalse(self.hook.exists())

    def test_unsafe_author_fields(self):
        self.init()
        cfg = self.root / "word_config.json"
        data = wc.load(cfg)
        data["cover"]["author"] = "SyntheticAuthor"
        cfg.write_text(json.dumps(data))
        self.assertNotIn("SyntheticAuthor", self.cli("enable", ok=False)["reason"])
        self.assertFalse(self.hook.exists())


if __name__ == "__main__":
    unittest.main()
