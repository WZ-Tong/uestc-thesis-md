"""Private export tests. Only synthetic inputs and explicitly supplied public templates."""
from hashlib import sha256
from xml.etree import ElementTree as ET
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import private_export
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
STARTER = HERE.parent / "assets/starter"
SCRIPT = HERE / "private_export.py"
TEMPLATES = os.environ.get("UESTC_TEST_TEMPLATES")
SECRET = "SyntheticQ9"


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def snapshot(directory):
    return {p.relative_to(directory): sha256(p.read_bytes()).digest()
            for p in directory.rglob("*") if p.is_file()}


class PrivateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "work"
        shutil.copytree(STARTER, self.root)
        self.manifest = self.root / "manifest.json"
        self.private = self.base / ("vault-" + SECRET)
        self.profile = self.private / "profile.json"
        self.cfg = self.root / "word_config.json"
        self.config = json.loads(self.cfg.read_text(encoding="utf-8-sig"))

    def invoke(self, op, success=False, private=None, extra=()):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(SCRIPT), op,
             "--private", str(private or self.private), "--manifest", str(self.manifest), *extra],
            capture_output=True, encoding="utf-8", cwd=self.base,
            env=dict(os.environ, THESIS_DRAFT=SECRET, THESIS_PROJECT_ROOT=SECRET))
        log = result.stdout + result.stderr
        for hidden in (SECRET, str(self.base), str(HERE), "Traceback", "虚构测试题名", "虚构感谢", "虚构学号"):
            self.assertNotIn(hidden, log)
        if success:
            self.assertFalse(result.stderr)
        self.assertEqual(result.returncode == 0, success, log)
        if self.private.is_dir() and not self.private.is_symlink():
            self.assertFalse(any(self.private.glob(".work-*")))
        return log

    def fill(self):
        self.invoke("init", True)
        data = json.loads(self.profile.read_text(encoding="utf-8"))
        self.assertTrue(all(not value for value in data["cover"].values()))
        data.update(title_zh="虚构测试题名", title_en="Synthetic Thesis")
        data["cover"] = dict.fromkeys(data["cover"], "X")
        data["cover"].update(author=SECRET, student_id="虚构学号", discipline_en_2="")
        write_json(self.profile, data)
        (self.private / "acknowledgements.md").write_text("虚构感谢。", encoding="utf-8")
        (self.private / "achievements.md").write_text("虚构成果。", encoding="utf-8")

    def pin(self):
        # Nothing is discovered automatically. The operator explicitly supplies public fixtures.
        folder = self.base / "shared/templates"
        folder.mkdir(parents=True)
        for name in self.config["template"]["sha256"]:
            (folder / name).write_bytes((Path(TEMPLATES) / name).read_bytes())
        self.config["paths"]["template_dir"] = "../shared/templates"
        write_json(self.cfg, self.config)

    def test_init_is_exclusive_and_ignores_public_values(self):
        self.config["cover"]["author"] = SECRET
        write_json(self.cfg, self.config)
        before = snapshot(self.root)
        self.invoke("init", True)
        self.assertNotIn(SECRET, self.profile.read_text(encoding="utf-8"))
        existing = snapshot(self.private)
        self.invoke("init")
        self.invoke("check", extra=("--" + SECRET,))
        self.assertEqual(existing, snapshot(self.private))
        self.assertEqual(before, snapshot(self.root))

    def test_refuse_private_inside_source_or_tool(self):
        self.invoke("init", private=self.root / "profile")
        self.invoke("init", private=HERE / "profile")
        self.invoke("init", private=self.base / "other" / ".." / SECRET)
        self.assertFalse((self.root / "profile").exists())

    def test_no_private_git_tree(self):
        repo = self.base / "checkout"
        repo.mkdir()
        for directory in (True, False):
            marker = repo / ".git"
            if directory:
                marker.mkdir()
            else:
                marker.write_text("gitdir: not-followed", encoding="ascii")
            self.invoke("init", private=repo / "vault")
            self.assertFalse((repo / "vault").exists())
            if directory:
                marker.rmdir()
            else:
                marker.unlink()

    def test_private_field_errors(self):
        self.fill()
        saved = self.profile.read_bytes()
        for label, value in (("title_en", ""), ("title_zh", SECRET + "\n"),
                             ("cover.student_id", 123), ("cover.discipline", self.config["template"]["placeholder"])):
            data = json.loads(saved)
            if label.startswith("cover."):
                data["cover"][label.split(".")[1]] = value
            else:
                data[label] = value
            write_json(self.profile, data)
            with self.assertRaises(private_export.Refusal) as exc:
                private_export.personal(self.private, self.config)
            self.assertIn(label, str(exc.exception))
            self.assertNotIn(SECRET, str(exc.exception))
        data = json.loads(saved)
        data["cover"][SECRET] = SECRET
        write_json(self.profile, data)
        with self.assertRaises(private_export.Refusal) as exc:
            private_export.personal(self.private, self.config)
        self.assertNotIn(SECRET, str(exc.exception))

    def test_optional_backmatter(self):
        self.fill()
        data = json.loads(self.manifest.read_bytes())
        titles = private_export.personal(self.private, self.config)
        def collect():
            return private_export.collect(self.root, data, self.config, self.private, titles)
        for kind in private_export.BACK:
            extra = self.private / (kind + ".md")
            row = next(r for r in data["body"] if r["kind"] == kind)
            path = Path(row["file"])
            self.assertIn(extra.read_bytes(), collect()[path])
            data["body"].remove(row)
            with self.assertRaises(private_export.Refusal):
                collect()
            data["body"].append(row)
            extra.write_text("  # " + SECRET, encoding="utf-8")
            with self.assertRaises(private_export.Refusal):
                collect()
            extra.write_text("  \n", encoding="utf-8")
            self.assertEqual(collect()[path], (self.root/path).read_bytes())
            extra.unlink()
            self.assertEqual(collect()[path], (self.root/path).read_bytes())

    @unittest.skipUnless(os.name == "nt", "Windows junction")
    def test_frozen_template_junction(self):
        import _winapi
        shared = self.base / "shared/templates"
        shared.mkdir(parents=True)
        for target in (shared, self.root):
            book = self.base / "turn" / target.name
            book.mkdir(parents=True)
            _winapi.CreateJunction(str(target), str(book / "templates"))
            if target == shared:
                self.assertEqual(private_export.template_dir(book, "templates"), shared)
            else:
                with self.assertRaises(private_export.Refusal):
                    private_export.template_dir(book, "templates")

    def test_tampered_template_hash(self):
        self.fill()
        target = self.root / "templates"
        target.mkdir()
        for name in self.config["template"]["sha256"]:
            (target / name).write_text(SECRET, encoding="utf-8")
        self.invoke("check")
        self.invoke("export")
        self.assertFalse(any(self.private.glob("export-*")))

    def test_missing_template_and_traversal(self):
        self.fill()
        self.invoke("export")
        self.config["paths"]["template_dir"] = "../" + SECRET
        write_json(self.cfg, self.config)
        self.invoke("check")
        self.config["paths"]["docx"] = "../outside.docx"
        write_json(self.cfg, self.config)
        self.invoke("export")
        self.assertFalse((self.base / "outside.docx").exists())
        self.assertFalse(any(self.private.glob("export-*")))

    def configured_editions(self):
        data = json.loads(self.manifest.read_bytes())
        first, second = data["editions"].values()
        first["docx"] = "A/report.docx"
        second["docx"] = "B/report.docx"
        # An identifier that looks like a default must not override the actual flag.
        data["editions"] = {"full": second, "book": first}
        write_json(self.manifest, data)
        return data

    def test_selection_and_private_paths(self):
        self.fill()
        source = self.configured_editions()
        public = snapshot(self.root)
        for options, expected in (([], ["book"]), (["--edition", "full"], ["full"]),
                                  (["--all-editions"], ["full", "book"]),
                                  (["--edition", "book", "--edition", "full"], ["book", "full"])):
            before = snapshot(self.private)
            def synthetic(cmd, *, cwd, **kw):
                editions = [cmd[i+1] for i,arg in enumerate(cmd) if arg == "--edition"]
                self.assertEqual(editions, expected)
                self.assertTrue(cwd.is_relative_to(self.private))
                self.assertNotIn(SECRET, kw["env"].get("THESIS_DRAFT", ""))
                (cwd/"unpublished.json").write_bytes(b"internal")
                for name in editions:
                    target = cwd / source["editions"][name]["docx"]
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(name.encode())
                return subprocess.CompletedProcess(cmd, 0)
            args = ["export", "--manifest", str(self.manifest), "--private", str(self.private), *options]
            with mock.patch.object(private_export, "templates", return_value=self.base), \
                 mock.patch.object(private_export.subprocess, "run", side_effect=synthetic) as run, \
                 mock.patch.object(private_export.os, "umask"), mock.patch("builtins.print"):
                self.assertEqual(private_export.main(args), 0)
                run.assert_called_once()
            after = snapshot(self.private)
            added = after.keys()-before.keys()
            self.assertEqual(len(added),len(expected))
            self.assertEqual(len({p.parts[0] for p in added}),1)
            self.assertTrue(all(p.parts[0].startswith("export-") for p in added))
            self.assertEqual({Path(*p.parts[1:]) for p in added},
                             {Path(source["editions"][n]["docx"]) for n in expected})
            self.assertEqual(snapshot(self.root),public)
            self.assertTrue(all(after[p]==sig for p,sig in before.items()))

    def test_bad_version_options(self):
        self.fill()
        source = self.configured_editions()
        for args in [("--edition","book","--all-editions"), ("--edition","absent"),
                     ("--edition","book","--edition","book")]:
            self.invoke("export", extra=args)
        for flag in (True,False):
            for row in source["editions"].values():
                row["include_appendices"] = flag
            with self.assertRaises(private_export.Refusal):
                private_export.selected_profiles(source,self.config,None,False)
            self.assertEqual(list(private_export.selected_profiles(source,self.config,["book"],False)), ["book"])

    def test_docx_collisions(self):
        source = self.configured_editions()
        for path in ("a/REPORT.docx","a/report.docx/sub.docx","../target.docx","A/CON.docx"):
            source["editions"]["full"]["docx"] = path
            with self.subTest(path=path), self.assertRaises(private_export.Refusal):
                private_export.selected_profiles(source,self.config,None,True)

    def test_private_symlink(self):
        dest = self.base / "dest"
        dest.mkdir()
        try:
            self.private.symlink_to(dest, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
            import _winapi
            _winapi.CreateJunction(str(dest), str(self.private))
        self.invoke("init")
        self.assertFalse(any(dest.iterdir()))

    @unittest.skipUnless(TEMPLATES, "Set UESTC_TEST_TEMPLATES to the public test directory")
    def test_preflight_and_failures(self):
        self.pin()
        self.fill()
        initial = self.profile.read_bytes()
        self.profile.write_bytes(b"{" + SECRET.encode())
        self.invoke("check")
        self.profile.write_bytes(initial)
        data = json.loads(initial)
        data["cover"]["author"] = ""
        write_json(self.profile, data)
        self.assertIn("cover.author", self.invoke("export"))
        self.profile.write_bytes(initial)
        alias = self.base / "alias"
        os.link(self.profile, alias)
        self.invoke("check")
        alias.unlink()
        self.invoke("check", True)
        man = json.loads(self.manifest.read_bytes())
        man["body"][0]["file"] = "../outside.md"
        write_json(self.manifest, man)
        self.invoke("export")
        shutil.copyfile(STARTER / "manifest.json", self.manifest)
        (self.private / "achievements.md").write_text("<!-- " + SECRET + " -->", encoding="utf-8")
        self.invoke("export")
        (self.private / "achievements.md").unlink()
        (self.root / "thesis/chapter.md").write_text(SECRET, encoding="utf-8")
        self.invoke("export")
        self.assertFalse(any(self.private.glob("export-*")))

    @unittest.skipUnless(TEMPLATES, "Set UESTC_TEST_TEMPLATES to the public test directory")
    def test_private_word_only_and_unchanged_public_input(self):
        self.pin()
        self.fill()
        (self.private / "outline.md").write_text("NotAllowedInPrivateWord", encoding="utf-8")
        chapter = self.root / "thesis/chapter.md"
        chapter.write_text(chapter.read_text(encoding="utf-8").replace(
            "\n", "\n<!-- plan: ![Example](nonexistent.png) PrivatePlanMarker -->\n", 1),
            encoding="utf-8")
        public = snapshot(self.root)
        private = snapshot(self.private)
        self.invoke("check", True)
        self.assertEqual(private, snapshot(self.private))
        self.invoke("export", True)
        self.assertEqual(public, snapshot(self.root))
        after = snapshot(self.private)
        self.assertTrue(all(after[k] == v for k, v in private.items()))
        added = list(after.keys() - private.keys())
        self.assertEqual(len(added), 1)
        self.assertEqual(Path(*added[0].parts[1:]), Path(self.config["paths"]["docx"]))
        for doc in added:
            with ZipFile(self.private / doc) as z:
                xml = z.read("word/document.xml").decode("utf-8")
                props = ET.fromstring(z.read("docProps/core.xml"))
                self.assertEqual(props.findtext("{http://purl.org/dc/elements/1.1/}title"), "虚构测试题名")
                for term in (SECRET, "虚构感谢", "虚构成果", "虚构测试题名", "Synthetic Thesis"):
                    self.assertTrue(term in xml, "Missing synthetic content")
                self.assertFalse("NotAllowedInPrivateWord" in xml)
                self.assertFalse("appendix-only" in xml)
                self.assertFalse("PrivatePlanMarker" in xml)
                self.assertFalse(str(self.base) in xml or self.base.as_posix() in xml)
                self.assertFalse("<!-- 素材" in xml)


if __name__ == "__main__":
    unittest.main()
