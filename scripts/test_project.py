"""Exercise project setup in isolated temporary roots with only public inputs."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import word_config as wc
from unittest.mock import patch
from urllib.parse import unquote

import check_skill
import project


SCRIPTS = Path(__file__).resolve().parent
GIT = shutil.which("git")
CANARY = "SyntheticOnlyQ7"


def snapshot(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes()) if p.is_file() else None
            for p in root.rglob("*")}


class ProjectCLI(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / ("试稿 " + CANARY)
        home = self.base / "home"
        (home / ".uestc").mkdir(parents=True)
        (home / ".uestc/profile.json").write_text(CANARY, encoding="utf-8")
        self.env = {k: v for k, v in os.environ.items()
                    if not k.upper().startswith(("GIT_", "THESIS_", "PYTHON", "XDG_"))}
        self.env.update(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home),
                        LOCALAPPDATA=str(home), XDG_CONFIG_HOME=str(home), HOMEDRIVE=home.drive,
                        HOMEPATH=str(home)[len(home.drive):], TEMP=str(self.base), TMP=str(self.base),
                        TMPDIR=str(self.base), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_TERMINAL_PROMPT="0", GIT_CEILING_DIRECTORIES=str(self.base))

    def command(self, *args):
        return subprocess.run(args, cwd=self.base, env=self.env, text=True, encoding="utf-8",
                              capture_output=True, timeout=30)

    def test_init_requires_template_before_creating_files(self):
        before = snapshot(self.base)
        result = self.command(sys.executable, "-B", "-X", "utf8", SCRIPTS / "project.py",
                              "init", "--root", self.root, "--json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--degree", result.stderr)
        self.assertEqual(snapshot(self.base), before)

    def test_professional_init_persists_template(self):
        info = self.cli("init", "--degree", "professional-field")
        self.assertEqual(info["degree"], "professional-field")
        raw = json.loads((self.root / "word_config.json").read_bytes())
        self.assertEqual(raw["preset"], wc.PROFESSIONAL)
        self.assertIs(raw["include_professional_field"], True)
        self.cli("inspect")

    def cli(self, action, *flags, ok=True):
        if action == "init" and "--degree" not in flags:
            flags = (*flags, "--degree", "academic")
        before = snapshot(self.base) if action == "inspect" or not ok else None
        result = self.command(sys.executable, "-B", "-X", "utf8", SCRIPTS / "project.py",
                              action, "--root", self.root, "--json", *flags)
        self.assertNotIn(CANARY, result.stdout + result.stderr)
        self.assertEqual(result.returncode, 0 if ok else 1, result.stderr or result.stdout)
        data = json.loads(result.stdout)
        self.assertIs(data["ok"], ok)
        self.assertEqual(data["action"], action)
        if before is not None:
            self.assertEqual(snapshot(self.base), before)
        return data

    def repository(self, root):
        if not GIT:
            self.skipTest("requires Git for temporary repository setup")
        result = self.command(GIT, "init", "--quiet", "--template=", root)
        self.assertEqual(result.returncode, 0, result.stderr)

    def check_links(self, readme):
        text = readme.read_text(encoding="utf-8")
        self.assertNotIn(CANARY, text)
        _, links = check_skill.markdown(text)
        self.assertTrue(links, readme)
        for _, addr, _ in links:
            if addr.startswith(("https://", "http://")):
                continue
            name, _, anchor = unquote(addr).partition("#")
            dest = (readme.parent / name).resolve() if name else readme
            self.assertTrue(dest.is_relative_to(self.root) and dest.exists(), addr)
            if anchor:
                self.assertIn(anchor, check_skill.markdown(dest.read_text(encoding="utf-8"))[0])

    def check_inputs(self):
        manifest = self.root / "manifest.json"
        meta = json.loads(manifest.read_bytes())
        config = wc.load(manifest.parent / meta["config"])
        self.assertFalse(any(config["cover"].values()))
        sample = json.loads((self.root / "build/profile.example.json").read_bytes())
        self.assertEqual(sample, json.loads((SCRIPTS.parent / "assets/profile.example.json").read_bytes()))
        self.assertEqual(set(sample["cover"]), set(config["cover"]))
        self.assertTrue(all(value.startswith("【示例】") for value in
                            (sample["title_zh"], sample["title_en"], *sample["cover"].values())))
        self.assertEqual(config["paths"]["template_dir"], "templates")
        self.assertEqual(config["paths"]["draft"], "draft.md")
        self.assertEqual(meta["editions"], {"full": {"include_appendices": True}})
        self.assertEqual(config["paths"]["docx"], "build/{title}.docx")
        self.assertTrue((self.root / "source/chapters/ch01.md").is_file())
        self.assertEqual({p.name for p in self.root.iterdir() if p.is_dir()},
                         {".git", "source", "figures", "references", "build"})
        self.assertEqual(meta["title"], "source/frontmatter/title.md")
        self.assertEqual(meta["references_library"], "references/metadata.json")
        for folder in ("frontmatter", "chapters", "appendices", "backmatter"):
            self.assertFalse((self.root / folder).exists())
            self.assertTrue((self.root / "source" / folder).is_dir())
        for folder in ("templates", "source/templates"):
            self.assertFalse((self.root / folder).exists())
        for folder in ("figures", "references"):
            self.assertTrue((self.root / folder).is_dir())
        readme = (self.root / "README.md").read_text(encoding="utf-8")
        handoff = (self.root / "HANDOFF.md").read_text(encoding="utf-8")
        self.assertIn("## 接手", readme)
        self.assertIn("[下一步](HANDOFF.md#下一步)", readme)
        self.assertEqual(readme.count("下一步"), 2)
        self.assertEqual(handoff.count("## 下一步"), 1)
        for keyword in ("## 小迭代记录", "## 提交后编译", "## 收轮", "scripts/checkpoint.py",
                        "scripts/build_index.py", "build/index.html", "review.json",
                        "--assemble-only", "build/", "版本号", "标签"):
            self.assertIn(keyword, handoff)
            if keyword not in ("build/index.html", "build/"):
                self.assertNotIn(keyword, readme)
        self.assertIn("(build/index.html)", readme)
        self.assertEqual(self.git("check-attr", "text", "--", "source/chapters/ch01.md"),
                         "source/chapters/ch01.md: text: unset")
        ignored = ["profile.json", "source/templates/template.docx", "build/abcdef0/report.json",
                   "draft.md", "generated/toc.md", "references/article.pdf"]
        self.assertEqual(self.git("check-ignore", "--", *ignored, "source/chapters/draft.md", "references/metadata.json").splitlines(),
                         ignored)
        self.assertTrue((self.root / ".gitignore").is_file())
        ignore = (self.root / ".gitignore").read_text(encoding="utf-8")
        for rule in ("/profile.json", "/references/*.pdf", "/templates/", "/source/templates/"):
            self.assertIn(rule, ignore)
        starter = SCRIPTS.parent / "assets/starter"
        self.assertFalse((self.root / "figures/index.json").exists())
        self.assertFalse(any((self.root / "source").glob("*.md")))
        self.assertEqual({p.name for p in (self.root / "build").iterdir()}, {"index.html", "index.json", "data.js", "profile.example.json"})
        data = json.loads((self.root / "build/index.json").read_bytes())
        self.assertEqual(data["entries"], [])
        self.assertEqual(set(data), {"entries", "schema", "sha256"})
        page = (self.root / "build/index.html").read_text("utf8")
        self.assertIn("data.js", page)
        self.assertEqual(page, (SCRIPTS.parent / "assets/project/index.html").read_text("utf8"))
        viewer = self.cli("inspect")["viewer"]
        self.assertEqual((viewer["state"], viewer["data_state"]), ("current", "current"))
        names = ["manifest.json", meta["config"], meta["title"], meta["references_library"],
                 *(v["file"] for v in meta["front"].values() if "file" in v),
                 *(v["file"] for v in meta["body"])]
        for name in names:
            source, copy = starter / name.removeprefix("source/"), manifest.parent / name
            if name == meta["config"]:
                expected = wc.load(source)
                self.assertEqual(expected["paths"]["docx"], "build/thesis.docx")
                expected["paths"]["docx"] = "build/{title}.docx"
                raw = json.loads(copy.read_bytes())
                self.assertEqual(raw["preset"], "uestc-master-v1")
                self.assertEqual(wc.dependencies(raw), [])
                self.assertNotIn("template", raw)
                self.assertNotIn("cover", raw)
                self.assertEqual(wc.load(copy), expected)
            elif name == "manifest.json":
                expected = json.loads(source.read_bytes())
                expected["title"] = "source/" + expected["title"]
                for item in [*expected["front"].values(), *expected["body"]]:
                    if "file" in item:
                        item["file"] = "source/" + item["file"]
                self.assertEqual(json.loads(copy.read_bytes()), expected)
            else:
                self.assertEqual(source.read_bytes(), copy.read_bytes())
            self.assertFalse(source.samefile(copy))
        self.assertFalse(list(self.root.rglob("profile.json")))
        self.assertFalse(list(self.root.rglob("*.docx")))
        self.check_links(self.root / "README.md")
        self.check_links(self.root / "HANDOFF.md")
        draft = manifest.parent / config["paths"]["draft"]
        self.assertFalse(draft.exists())
        for tool, flags in [("check_project", ["--json"]), ("assemble_md", []),
                            ("assemble_md", ["--check"])]:
            result = self.command(sys.executable, "-B", "-X", "utf8", SCRIPTS / (tool + ".py"),
                                  "--manifest", manifest, *flags)
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
            data = json.loads(result.stdout)
            if tool == "check_project":
                self.assertEqual(data["errors"], 0)
            else:
                self.assertTrue(data["include_appendices"])
        self.assertTrue(draft.is_file())

    def test_new_root_without_git(self):
        self.env["PATH"] = ""
        self.assertIn("Git", self.cli("init", ok=False)["reason"])
        self.assertFalse(self.root.exists())

    @unittest.skipUnless(GIT, "requires Git")
    def test_new_root(self):
        self.cli("inspect", ok=False)
        info = self.cli("init")
        self.assertEqual(info["mode"], "git")
        self.assertEqual(info["entry"], "README.md")
        self.assertEqual(info["handoff"], "HANDOFF.md")
        self.assertEqual(info["profile_protection"]["state"], "protected")
        self.assertEqual(info["manifest"], "manifest.json")
        self.assertTrue((self.root / ".git").is_dir())
        self.assertEqual(self.git("for-each-ref"), "")
        self.assertEqual(self.git("ls-files", "--cached"), "")
        seen = self.cli("inspect")
        self.assertEqual(seen["mode"], "git")
        self.assertIsNone(seen["last_version"])
        self.cli("init", ok=False)
        self.check_inputs()

    @unittest.skipUnless(GIT, "requires Git")
    def test_inspect_does_not_process_extra_source_files(self):
        self.cli("init")
        notes = self.root / "source/overview.md"
        notes.write_bytes(CANARY.encode())
        before = snapshot(self.root / "source")
        self.assertNotIn("working_notes", self.cli("inspect"))
        self.assertEqual(snapshot(self.root / "source"), before)
        page = self.root / "build/index.html"
        page.write_bytes(CANARY.encode())
        self.assertEqual(self.cli("inspect")["viewer"]["state"], "different")
        page.unlink()
        self.assertEqual(self.cli("inspect")["viewer"]["state"], "missing")

    @unittest.skipUnless(GIT, "requires Git")
    def test_existing_empty_directory(self):
        self.root.mkdir()
        self.cli("inspect", ok=False)
        self.assertEqual(self.cli("init")["mode"], "git")
        self.assertTrue((self.root / ".git").is_dir())

    def test_never_infer_git_from_parent(self):
        parent = self.base / "parent"
        self.repository(parent)
        before = snapshot(parent / ".git")
        self.root = parent / "child"
        self.root.mkdir()
        self.cli("inspect", ok=False)
        self.env["GIT_DIR"] = str(parent / ".git")
        self.env["GIT_WORK_TREE"] = str(parent)
        self.assertEqual(self.cli("init")["mode"], "git")
        self.assertTrue((self.root / ".git").is_dir())
        self.assertEqual(snapshot(parent / ".git"), before)

    def test_empty_repository(self):
        self.repository(self.root)
        old_git = snapshot(self.root / ".git")
        self.assertEqual(self.cli("inspect")["mode"], "git")
        info = self.cli("init")
        self.assertEqual(info["mode"], "git")
        self.assertEqual(info["manifest"], "manifest.json")
        self.assertEqual(old_git, snapshot(self.root / ".git"))
        seen = self.cli("inspect")
        self.assertEqual(seen["mode"], "git")
        self.assertIsNone(seen["last_version"])
        self.cli("init", ok=False)
        self.check_inputs()

    @unittest.skipUnless(GIT, "requires Git")
    def test_ignore_rules_keep_manuscript_inputs(self):
        self.cli("init")
        ignored = ["build/data.js", "build/index.json", "profile.json", "references/article.pdf", "references/catalog.md",
                   "templates/template.docx", "source/templates/template.docx", "build/preview-abc/chapters.json",
                   "validation/word.json", "generated/toc.md", "draft.md"]
        tracked = ["build/index.html", "README.md", "HANDOFF.md", "manifest.json", "word_config.json",
                   "source/table-widths.json", "source/section-checks.json",
                   "source/chapters/ch01.md", "source/chapters/draft.md", "references/metadata.json",
                   "references/validation/results.json", "references/build/report.pdf", "notes.tmp",
                   "figures/index.json", "figures/group.svg", "figures/source.pdf", "figures/drawing.drawio",
                   "notes.docx", "draft_no_appendix.md", ".env", "__pycache__/a.pyc",
                   "source/notes.md.bak", "source/chapters/.notes.md.swp", ".vscode/settings.json"]
        self.assertEqual(self.git("check-ignore", "--", *ignored, *tracked).splitlines(), ignored)

    def test_legacy_repository_without_handoff(self):
        self.history()
        self.revision("old")
        (self.root / "README.md").write_text("# Example", encoding="utf8")
        self.assertIsNone(self.cli("inspect")["handoff"])

    def test_missing_root_manifest(self):
        self.repository(self.root)
        nested = self.root / "nested"
        nested.mkdir()
        (nested / "manifest.json").write_bytes(b"{}")
        self.cli("inspect", ok=False)
        self.cli("init", ok=False)

    def test_non_git_manuscript_is_never_adopted(self):
        self.root.mkdir()
        (self.root / "manifest.json").write_text(CANARY, encoding="utf-8")
        self.assertEqual(self.cli("inspect", ok=False)["mode"], "unknown")
        self.cli("init", ok=False)

    def test_protect_existing_files(self):
        for name in ("README.md", "HANDOFF.md", "profile.json", "word_config.json", CANARY + ".md"):
            with self.subTest(file=name):
                self.root = self.base / name.replace(".", "-")
                self.root.mkdir()
                (self.root / name).write_text(CANARY, encoding="utf-8")
                self.cli("init", ok=False)

    def test_relative_root_and_invalid_arguments(self):
        self.repository(self.root)
        info = self.command(sys.executable, "-B", "-X", "utf8", SCRIPTS / "project.py",
                            "inspect", "--root", self.root.name, "--json")
        self.assertEqual(info.returncode, 0, info.stderr)
        self.assertEqual(json.loads(info.stdout)["mode"], "git")
        for flags in [("inspect",), ("init", "--root", self.root, "--degree", "academic", "--mode", "git")]:
            result = self.command(sys.executable, "-B", "-X", "utf8", SCRIPTS / "project.py", *flags)
            self.assertEqual(result.returncode, 2)
        self.assertEqual({p.name for p in self.root.iterdir()}, {".git"})

    def test_root_must_be_directory(self):
        self.root.write_text(CANARY, encoding="utf-8")
        self.cli("inspect", ok=False)
        self.cli("init", ok=False)

    def test_reject_git_without_executable(self):
        (self.root / ".git").mkdir(parents=True)
        self.env["PATH"] = ""
        self.cli("inspect", ok=False)
        self.cli("init", ok=False)

    def test_staged_file_even_if_missing_from_worktree(self):
        self.history()
        (self.root / "manifest.json").unlink()
        self.cli("init", ok=False)

    def test_sparse_repository(self):
        self.repository(self.root)
        self.git("config", "core.sparseCheckout", "true")
        self.cli("init", ok=False)

    def test_repository_with_refs_and_an_empty_worktree(self):
        self.history()
        self.revision("synthetic", ref="refs/heads/side")
        self.git("read-tree", "--empty")
        (self.root / "manifest.json").unlink()
        self.cli("init", ok=False)

    def test_git_requires_empty_work_tree(self):
        self.repository(self.root)
        (self.root / ".gitignore").write_text(CANARY, encoding="utf-8")
        self.cli("init", ok=False)

    def test_bad_path_and_missing_parent(self):
        parent = self.root
        self.root = parent / "child"
        self.cli("init", ok=False)
        parent.mkdir()
        self.root = parent / ".." / "other"
        self.cli("init", ok=False)

    def git(self, *args):
        result = self.command(GIT, "-C", self.root, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def history(self):
        """Build only synthetic Git objects under this test's temporary root."""
        self.repository(self.root)
        self.env.update(GIT_AUTHOR_NAME=CANARY, GIT_COMMITTER_NAME=CANARY,
                        GIT_AUTHOR_EMAIL="example@example.invalid",
                        GIT_COMMITTER_EMAIL="example@example.invalid")
        (self.root / "manifest.json").write_bytes(b"{}")
        self.git("add", "--", "manifest.json")
        self.tree = self.git("write-tree")

    def revision(self, message, *parents, ref="HEAD"):
        args = [arg for parent in parents for arg in ("-p", parent)]
        oid = self.git("commit-tree", self.tree, *args, "-m", message)
        self.git("update-ref", ref, oid)
        return oid

    def test_root_profile_protection_uses_repository_metadata_only(self):
        self.history()
        path = self.root / "profile.json"
        path.write_bytes(CANARY.encode())
        ignore = self.root / ".gitignore"
        hidden = self.root / ".git/info/exclude"
        hidden.parent.mkdir(exist_ok=True)
        hidden.write_text("/profile.json\n")
        self.assertEqual(self.cli("inspect")["profile_protection"]["state"], "not_ignored")
        hidden.write_bytes(b"")
        global_file = self.base / "global-ignore"
        global_file.write_text("/profile.json\n")
        self.git("config", "core.excludesFile", global_file.as_posix())
        self.assertEqual(self.cli("inspect")["profile_protection"]["state"], "not_ignored")
        ignore.write_text("/profile.json\n!/profile.json\n")
        self.assertFalse(self.cli("inspect")["profile_protection"]["ignored"])
        ignore.write_text("/profile.json\n")
        self.assertEqual(self.cli("inspect")["profile_protection"]["state"], "protected")
        self.git("add", "-f", "profile.json")
        protection = self.cli("inspect")["profile_protection"]
        self.assertTrue(protection["ignored"] and protection["staged"] and protection["tracked"])
        self.assertEqual(protection["state"], "tracked")
        self.tree = self.git("write-tree")
        self.revision("synthetic")
        protection = self.cli("inspect")["profile_protection"]
        self.assertTrue(protection["tracked"])
        self.assertFalse(protection["staged"])
        self.git("rm", "--cached", "profile.json")
        self.assertEqual(self.cli("inspect")["profile_protection"]["state"], "removal")
        self.assertEqual(path.read_bytes(), CANARY.encode())

    def test_plain_commits_and_unrelated_labels(self):
        self.history()
        self.revision(CANARY)
        self.assertIsNone(self.cli("inspect")["last_version"])
        for tag in ("release-19", "v19", "19beta", "19-1", "other/19", "19.1.0.1", "19" + CANARY):
            self.git("tag", tag)
        self.assertIsNone(self.cli("inspect")["last_version"])

    def test_nearest_visible_version_on_first_parent(self):
        self.history()
        base = self.revision("first")
        self.git("tag", "-a", "19", "-m", CANARY)
        side = self.revision("side", base, ref="refs/heads/side")
        self.git("tag", "99", side)
        main = self.revision("ordinary", base)
        merged = self.revision("merge", main, side)
        self.assertEqual(self.cli("inspect")["last_version"],
                         dict(version="19", tag="19", commit=base))
        self.git("tag", "19.1", main)
        self.assertEqual(self.cli("inspect")["last_version"],
                         dict(version="19.1", tag="19.1", commit=main))
        self.git("tag", "-a", "19a", "-m", CANARY)
        self.git("tag", "19b")
        self.revision("more work", merged)
        self.assertEqual(self.cli("inspect")["last_version"],
                         dict(version="19a", tag="19a", commit=merged, aliases=["19b"]))

    def test_nearest_visible_version_not_largest_number(self):
        old, new = "f" * 64, "a" * 64
        tags = f"refs/tags/8 {old} \nrefs/tags/3 {new} \n"
        with patch.object(project, "git", side_effect=[tags, new + "\n", new + "\n" + old + "\n"]):
            self.assertEqual(project.last_version(self.root), dict(version="3", tag="3", commit=new))

    def test_distribution_scans_template_text_without_parsing_unexpanded_links(self):
        folder = self.root / "assets/project"
        folder.mkdir(parents=True)
        template = folder / "README.md.in"
        template.write_text("[input](work/manifest.json)\napi_key=" + CANARY, encoding="utf-8")
        errors = check_skill.check(self.root)["errors"]
        self.assertEqual([e["code"] for e in errors if e["file"] == "assets/project/README.md.in"],
                         ["private-text"])

    def test_partial_failure_keeps_concurrent_file(self):
        self.repository(self.root)
        before = snapshot(self.root / ".git")
        owner = self.root / "README.md"
        original = Path.open

        def competing_open(path, mode="r", *args, **kwargs):
            if path == owner and mode == "xb":
                with original(path, "xb") as stream:
                    stream.write(b"independent")
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, "open", competing_open), self.assertRaises(FileExistsError):
            project.initialize(self.root, degree="academic")
        self.assertEqual(set(self.root.iterdir()), {owner, self.root / ".git"})
        self.assertEqual(snapshot(self.root / ".git"), before)
        self.assertEqual(owner.read_bytes(), b"independent")

    def test_inspect_uses_names_only(self):
        self.repository(self.root)
        for name in ("README.md", "HANDOFF.md", "profile.json", "manifest.json"):
            (self.root / name).write_bytes(b"\xff")
        with patch.object(Path, "open", side_effect=AssertionError("unexpected read")):
            self.assertEqual(project.detect(self.root)["mode"], "git")

    def test_reparse_point_cannot_supply_git_metadata(self):
        marker = self.root / ".git"
        marker.mkdir(parents=True)
        original = Path.lstat

        def flagged(path):
            info = original(path)
            if path == marker:
                return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400)
            return info

        with patch.object(Path, "lstat", flagged), self.assertRaises(project.Refusal):
            project.detect(self.root)

    def test_no_symlink_root(self):
        target = self.base / "target"
        target.mkdir()
        try:
            self.root.symlink_to(target, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
            import _winapi
            _winapi.CreateJunction(str(target), str(self.root))
        self.cli("inspect", ok=False)
        self.cli("init", ok=False)


if __name__ == "__main__":
    unittest.main()
