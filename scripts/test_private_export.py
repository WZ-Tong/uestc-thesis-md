"""Exercise local profiles with synthetic homes and opt-in public DOCX templates."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import word_config as wc

from test_edition_fixture import dual_editions
from unittest import mock
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import private_export


HERE = Path(__file__).resolve().parent
STARTER = HERE.parent / "assets/starter"
TEMPLATES = os.environ.get("UESTC_TEST_TEMPLATES")
SECRET = "SyntheticQ9"
OTHER = "UserOnlyQ9"
PINNED = unittest.skipUnless(TEMPLATES, "Set UESTC_TEST_TEMPLATES to the public test directory")


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def snapshot(directory):
    return {p.relative_to(directory): sha256(p.read_bytes()).digest()
            for p in directory.rglob("*") if p.is_file()}


def read_word(document):
    with ZipFile(document) as z:
        props = ET.fromstring(z.read("docProps/core.xml"))
        xml = z.read("word/document.xml").decode("utf-8")
        text = "".join(t.text or "" for t in ET.fromstring(xml).iter(
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"))
        return props.findtext("{http://purl.org/dc/elements/1.1/}title"), text, xml


class PrivateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        scratch = self.base / "temp"
        scratch.mkdir()
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("THESIS_", "PYTHON"))}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home),
                   HOMEDRIVE=self.home.drive, HOMEPATH=str(self.home)[len(self.home.drive):],
                   APPDATA=str(self.home), LOCALAPPDATA=str(self.home),
                   TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch))
        for patch in (mock.patch.dict(os.environ, env, clear=True),
                      mock.patch.object(tempfile, "tempdir", str(scratch))):
            patch.start()
            self.addCleanup(patch.stop)
        self.assertEqual(Path.home(), self.home)
        self.root = self.base / "project"
        self.root.mkdir(parents=True)
        self.manifest = self.root / "manifest.json"
        self.cfg = self.root / "word_config.json"
        for target in (self.manifest, self.cfg):
            shutil.copyfile(STARTER / target.name, target)
        source = json.loads(self.manifest.read_bytes())
        files = [source["references_library"], source["title"], *(r["file"] for r in source["front"].values() if "file" in r),
                 *(r["file"] for r in source["body"])]
        for name in files:
            (self.root / name).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(STARTER / name, self.root / name)
        self.body = {row["kind"]: self.root / row["file"] for row in source["body"]
                     if row["kind"] in ("chapter", "acknowledgements", "achievements")}
        self.title = self.root / source["title"]
        self.title.write_text("# 公开样稿题名\n\n## Public Example\n", encoding="utf-8")
        self.config = wc.load(self.cfg)
        self.profile = self.root / "profile.json"
        self.user = self.home / ".uestc/profile.json"
        self.exports = self.user.parent / "exports"

    def cli(self, script, args, success=True):
        result = subprocess.run(
            [sys.executable, "-B", "-s", "-X", "utf8", str(HERE / script),
             "--manifest", str(self.manifest), *args],
            capture_output=True, encoding="utf-8", cwd=self.base,
            env=dict(os.environ, THESIS_DRAFT=SECRET, THESIS_PROJECT_ROOT=SECRET)
            if script == "private_export.py" else os.environ.copy())
        log = result.stdout + result.stderr
        for hidden in (SECRET, OTHER, "Traceback", "虚构测试题名", "虚构感谢", "虚构学号", "虚构成果"):
            self.assertNotIn(hidden, log)
        self.assertEqual(result.returncode == 0, success, log)
        return log

    def invoke(self, op, success=False, extra=()):
        log = self.cli("private_export.py", [op, *extra], success)
        for path in (self.base, HERE):
            self.assertNotIn(str(path), log)
            self.assertNotIn(path.as_posix(), log)
        self.assertFalse(any(self.base.rglob(".work-*")))
        return log

    def assert_example(self, data):
        sample = json.loads(private_export.EXAMPLE_SOURCE.read_bytes())
        self.assertEqual(list(data), ["title_zh", "title_en", "cover"])
        template = json.loads((wc.PRESET_DIR / "template.json").read_bytes())["template"]
        fields = template["cover_fields"]
        self.assertIs(fields["discipline_en"], True)
        expected = [k for k in fields if k in self.config["cover"]]
        expected.extend(k for k in self.config["cover"] if k not in fields)
        self.assertEqual(list(data["cover"]), expected)
        for key in ("title_zh", "title_en"):
            self.assertEqual(data[key], sample[key])
        for key, value in data["cover"].items():
            if key in sample["cover"]:
                self.assertEqual(value, sample["cover"][key])
        for value in (data["title_zh"], data["title_en"], *data["cover"].values()):
            self.assertTrue(value.startswith("【示例】") and value.removeprefix("【示例】").strip())
        self.assertNotIn(SECRET, str(data))
        self.assertNotIn(OTHER, str(data))

    def fill(self, scope="project"):
        self.invoke("init", True, ("--scope", scope))
        path = self.profile if scope == "project" else self.user
        data = json.loads(path.read_bytes())
        self.assert_example(data)
        data.update(title_zh="虚构测试题名", title_en="Synthetic Thesis")
        data["cover"] = dict.fromkeys(data["cover"], "X")
        data["cover"].update(author=SECRET if scope == "project" else OTHER,
                             student_id="虚构学号", discipline_en="Applied Science",
                             college_zh="合成学院", college_en="Sample College")
        write_json(path, data)

    def pin(self):
        folder = self.root / "templates"
        folder.mkdir(parents=True)
        for name, expected in self.config["template"]["sha256"].items():
            data = (Path(TEMPLATES) / name).read_bytes()
            self.assertEqual(sha256(data).hexdigest(), expected)
            (folder / name).write_bytes(data)

    def test_public_example_ignores_optional_config_files(self):
        write_json(self.cfg, dict(preset="uestc-master-v1", column_widths_file="source/table-widths.json",
                                  structural_sections_file="source/section-checks.json"))
        with mock.patch.object(private_export, "identity", side_effect=AssertionError), \
             mock.patch.object(private_export, "read", wraps=private_export.read) as reads:
            self.assertEqual(private_export.main(["template", "--manifest", str(self.manifest)]), 0)
            self.assertEqual([call.args[0] for call in reads.call_args_list],
                             [self.manifest, self.cfg, private_export.EXAMPLE_SOURCE])
        example = json.loads((self.root / "build/profile.example.json").read_bytes())
        self.assert_example(example)

    def test_public_example_is_exclusive_and_never_resolves_identity(self):
        self.config["cover"]["author"] = SECRET
        self.config["cover"]["extra_field"] = OTHER
        write_json(self.cfg, self.config)
        self.user.parent.mkdir()
        self.user.write_bytes(b"invalid")
        self.profile.write_bytes(b"invalid")
        self.title.unlink()
        with mock.patch.object(private_export, "identity", side_effect=AssertionError), \
             mock.patch.object(private_export, "read", wraps=private_export.read) as reads:
            self.assertEqual(private_export.main(["template", "--manifest", str(self.manifest)]), 0)
            self.assertEqual([call.args[0] for call in reads.call_args_list],
                             [self.manifest, self.cfg, private_export.EXAMPLE_SOURCE])
        dst = self.root / "build/profile.example.json"
        expected = json.loads(dst.read_bytes())
        self.assert_example(expected)
        self.assertEqual(self.profile.read_bytes(), b"invalid")
        self.assertEqual(self.user.read_bytes(), b"invalid")
        dst.write_bytes(b"custom")
        self.invoke("template")
        self.assertEqual(dst.read_bytes(), b"custom")
        other = self.root / "profile.example.json"
        self.invoke("template", True, ("--out", str(other)))
        self.assertEqual(json.loads(other.read_bytes()), expected)

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_project_init_supplies_only_ignored_fictional_example(self):
        import project
        self.fill("user")
        new = self.base / "public"
        with mock.patch.object(private_export, "identity", side_effect=AssertionError):
            project.initialize(new, degree="academic")
        example = new / "build/profile.example.json"
        self.assert_example(json.loads(example.read_bytes()))
        self.assertEqual(project.git(new, "check-ignore", "--", "build/profile.example.json").strip(),
                         "build/profile.example.json")
        self.assertFalse((new / "profile.json").exists())
        self.assertEqual(private_export.identity(new, [new]), self.user)
        example.write_bytes(b"keep this")
        with self.assertRaises(private_export.Refusal):
            project.initialize(new, degree="academic")
        self.assertEqual(example.read_bytes(), b"keep this")

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_migration_preserves_template_order(self):
        from migrate_project import migrate
        draft = self.root / "example.md"
        draft.write_text("# 第一章 样例\n\n正文。\n", encoding="utf8")
        new = self.base / "migrated"
        with mock.patch.object(private_export, "identity", side_effect=AssertionError):
            migrate(draft, new, apply=True, degree="academic")
        self.assert_example(json.loads((new / private_export.EXAMPLE).read_bytes()))
        self.assertFalse((new / "profile.json").exists())

    def test_public_example_does_not_shadow_user_profile(self):
        (self.root / "templates").mkdir()
        self.fill("user")
        dst = self.root / "build/profile.example.json"
        self.invoke("template", True, ("--out", str(dst)))
        self.assertTrue(dst.is_file())
        self.assertFalse(self.profile.exists())
        self.assertIn("用户级", self.invoke("check"))  # No private template is required for this test.

    def test_public_example_rejects_other_paths_and_personal_options(self):
        before = snapshot(self.base)
        for flags in (("--out", str(self.profile)), ("--out", str(self.home/"profile.example.json")),
                      ("--scope", "user"), ("--edition", "full"), ("--out-dir", str(self.home))):
            self.invoke("template", extra=flags)
        self.invoke("init", extra=("--scope", "project", "--out", str(self.profile)))
        self.assertEqual(before, snapshot(self.base))
        alias = self.root / "build"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(self.home), str(alias))
        else:
            alias.symlink_to(self.home, target_is_directory=True)
        self.invoke("template")
        self.assertFalse((self.home / "profile.example.json").exists())

    def test_missing_profiles_warn_for_both_author_commands(self):
        (self.root / "templates").mkdir()
        for operation in ("check", "export"):
            log = self.invoke(operation)  # Missing Word templates still fail after the warning.
            for label in ("警告", "使用公开题名和占位封面", "init --scope project", "init --scope user"):
                self.assertIn(label, log)
        self.assertFalse(self.profile.exists())
        self.assertFalse(self.user.exists())

    def test_init_is_exclusive_and_ignores_public_values(self):
        self.config["cover"]["author"] = SECRET
        write_json(self.cfg, self.config)
        for scope, path in (("project", self.profile), ("user", self.user)):
            before = snapshot(self.base)
            self.fill(scope)
            after = snapshot(self.base)
            self.assertEqual(after.keys() - before.keys(), {path.relative_to(self.base)})
            self.invoke("init", extra=("--scope", scope))
            self.assertEqual(after, snapshot(self.base))

    def test_explicit_root_and_default_manifest_directory(self):
        parent = self.root.parent
        self.invoke("init", True, ("--scope", "project", "--root", str(parent)))
        self.assertTrue((parent / "profile.json").is_file())
        self.assertFalse(self.profile.exists())
        self.invoke("init", True, ("--scope", "project"))
        self.assertTrue(self.profile.is_file())

    def test_ancestor_name_does_not_change_profile_scope(self):
        nested = self.base / "turn12" / self.root.name
        nested.mkdir(parents=True)
        manifest = nested / self.manifest.name
        manifest.write_bytes(b"{}")
        _, root, _ = private_export.roots(str(manifest), None)
        self.assertEqual(root, nested)

    def test_invalid_options_do_not_write(self):
        before = snapshot(self.base)
        for args in ((), ("--scope", "project", "--root", str(self.home)),
                     ("--scope", "user", "--out-dir", str(self.home)),
                     ("--scope", "user", "--all-editions"), ("--" + SECRET,)):
            self.invoke("init", extra=args)
        self.invoke("check", extra=("--out-dir", str(self.home)))
        self.invoke("export", extra=("--scope", "project"))
        self.assertEqual(before, snapshot(self.base))

    def test_git_guard(self):
        (self.root / ".git").mkdir()
        self.assertIn("版本库", self.invoke("init", True, ("--scope", "project")))
        (self.home / ".git").write_text("gitdir: not-followed", encoding="ascii")
        self.invoke("init", extra=("--scope", "user"))
        self.assertFalse(self.user.exists())

    def test_reject_sample_profile_before_template_or_export_access(self):
        notice = self.invoke("init", True, ("--scope", "project"))
        self.assertIn("【示例】", notice)
        self.assertIn("英文专业", notice)
        self.assert_example(json.loads(self.profile.read_bytes()))
        for action in ("check", "export"):
            message = self.invoke(action)
            self.assertIn("title_zh", message)
            self.assertIn("示例", message)
        self.assertFalse(self.exports.exists())

    def test_residual_examples_and_common_values(self):
        self.fill()
        good = json.loads(self.profile.read_bytes())
        sample = json.loads(private_export.EXAMPLE_SOURCE.read_bytes())
        for key, value in sample["cover"].items():
            if key not in private_export.DISTINCTIVE:
                good["cover"][key] = value.removeprefix("【示例】")
        for key in (*sample["cover"], "title_zh", "title_en"):
            for remove_marker in (False, True):
                if remove_marker and key not in private_export.DISTINCTIVE:
                    continue
                with self.subTest(key=key, remove_marker=remove_marker):
                    data = dict(good, cover=dict(good["cover"]))
                    cover = key in sample["cover"]
                    values = data["cover"] if cover else data
                    example = sample["cover"][key] if cover else sample[key]
                    values[key] = example.removeprefix("【示例】") if remove_marker else example
                    write_json(self.profile, data)
                    with self.assertRaises(private_export.Refusal) as caught:
                        private_export.personal(self.profile, self.config)
                    self.assertIn(key, str(caught.exception))
                    self.assertNotIn(values[key], str(caught.exception))
        write_json(self.profile, good)
        private_export.personal(self.profile, self.config)
        self.assertEqual(self.config["cover"], good["cover"])

    def test_public_order_independent_of_input_order(self):
        self.config["cover"] = dict(reversed(self.config["cover"].items()))
        write_json(self.cfg, self.config)
        self.invoke("template", True)
        self.assert_example(json.loads((self.root / private_export.EXAMPLE).read_bytes()))
        self.fill()
        values = json.loads(self.profile.read_bytes())
        values["cover"]["supervisor_en"] = "Professor A. Example"
        values["cover"] = dict(reversed(values["cover"].items()))
        write_json(self.profile, values)
        private_export.personal(self.profile, self.config)
        self.assertEqual(self.config["cover"]["supervisor_en"], "Professor A. Example")

    def test_private_field_errors(self):
        self.fill()
        saved = self.profile.read_bytes()
        for label, value in (("title_en", ""), ("title_zh", SECRET + "\n"),
                             ("cover.student_id", 123), ("cover.discipline_en", " "),
                             ("cover.supervisor_name", ""), ("cover.supervisor_title", ""),
                             ("cover.supervisor_en", ""), ("cover.discipline", self.config["template"]["placeholder"])):
            data = json.loads(saved)
            if label.startswith("cover."):
                data["cover"][label.split(".")[1]] = value
            else:
                data[label] = value
            write_json(self.profile, data)
            with self.assertRaises(private_export.Refusal) as exc:
                private_export.personal(self.profile, self.config)
            self.assertIn(label, str(exc.exception))
            self.assertNotIn(SECRET, str(exc.exception))
        data = json.loads(saved)
        data["cover"][SECRET] = SECRET
        write_json(self.profile, data)
        with self.assertRaises(private_export.Refusal) as exc:
            private_export.personal(self.profile, self.config)
        self.assertNotIn(SECRET, str(exc.exception))

    def test_backmatter_is_read_only_from_manifest(self):
        self.fill("user")
        data = json.loads(self.manifest.read_bytes())
        for kind in ("acknowledgements", "achievements"):
            row = next(r for r in data["body"] if r["kind"] == kind)
            path = Path(row["file"])
            row["file"] = (path.parent / ("custom-" + path.name)).as_posix()
            original = self.root / path
            original.rename(self.root / row["file"])
            for folder in (self.user.parent, self.root):
                (folder / path.name).write_bytes(b"\xff")
        titles = private_export.personal(self.user, self.config)
        files = private_export.collect(self.root, data, self.config, titles)
        library = Path(data["references_library"])
        self.assertEqual(files[library], (self.root / library).read_bytes())
        for row in data["body"]:
            path = Path(row["file"])
            self.assertEqual(files[path], (self.root / path).read_bytes())
        self.assertFalse(any(path.name == "profile.json" for path in files))

    def test_precedence_and_invalid_profiles(self):
        self.fill("user")
        self.fill()
        # Identity validation needs fingerprints, but never opens a Word document.
        folder = self.root / "templates"
        folder.mkdir()
        for name in self.config["template"]["sha256"]:
            (folder / name).write_bytes(b"fixture")
            self.config["template"]["sha256"][name] = sha256(b"fixture").hexdigest()
        write_json(self.cfg, self.config)
        data = json.loads(self.profile.read_bytes())
        data["cover"].pop("author")
        write_json(self.profile, data)
        self.assertIn("cover", self.invoke("check"))
        data["cover"]["author"] = ""
        write_json(self.profile, data)
        self.assertIn("cover.author", self.invoke("export"))
        for path, label in ((self.profile, "项目级"), (self.user, "用户级")):
            path.write_bytes(b"{" + SECRET.encode())
            log = self.invoke("check")
            self.assertIn(label, log)
            self.assertIn("JSON", log)
            self.assertNotIn("占位", log)
            path.unlink()
        self.assertFalse(self.exports.exists())

    @unittest.skipUnless(os.name == "nt", "Windows junction")
    def test_template_junction_rejected(self):
        import _winapi
        outside = self.base / "outside"
        outside.mkdir()
        for target in (outside, self.root):
            book = self.base / "books" / target.name
            book.mkdir(parents=True)
            _winapi.CreateJunction(str(target), str(book / "templates"))
            with self.assertRaises(private_export.Refusal):
                private_export.template_dir(book, "templates")

    def test_template_directory_must_stay_in_project(self):
        outside = self.base / "shared/templates"
        outside.mkdir(parents=True)
        for setting in ("../shared/templates", str(outside)):
            with self.subTest(setting=setting), self.assertRaises(private_export.Refusal):
                private_export.template_dir(self.root, setting)

    def test_tampered_template_hash(self):
        self.fill()
        target = self.root / "templates"
        target.mkdir()
        for name in self.config["template"]["sha256"]:
            (target / name).write_text(SECRET, encoding="utf-8")
        self.invoke("check")
        self.invoke("export")
        self.assertFalse(any(self.exports.glob("export-*")))

    def test_missing_template_and_traversal(self):
        (self.root / "templates").mkdir()
        self.fill()
        self.invoke("export")
        self.config["paths"]["template_dir"] = "../" + SECRET
        write_json(self.cfg, self.config)
        self.invoke("check")
        self.config["paths"]["docx"] = "../outside.docx"
        write_json(self.cfg, self.config)
        self.invoke("export")
        self.assertFalse((self.root.parent / "outside.docx").exists())
        self.assertFalse(any(self.exports.glob("export-*")))

    def configured_editions(self):
        data = dual_editions(json.loads(self.manifest.read_bytes()))
        first, second = data["editions"].values()
        first["docx"] = "A/report.docx"
        second["docx"] = "B/report.docx"
        # An identifier that looks like a default must not override the actual flag.
        data["editions"] = {"full": second, "book": first}
        write_json(self.manifest, data)
        return data

    def test_daily_collect_never_opens_hidden_chapters_or_assets(self):
        manifest = json.loads(self.manifest.read_bytes())
        hidden = {self.root/manifest["front"][k]["file"] for k in ("symbols","abbreviations")}
        hidden.update(self.root / r["file"] for r in manifest["body"] if r["kind"]=="appendix")
        for path in hidden:
            path.unlink()
        self.config["figure_crops"] = "figures/hidden.json"
        write_json(self.cfg, self.config)
        chapter = self.body["chapter"]
        with chapter.open("a", encoding="utf8") as out:
            out.write("\n<!-- appendix-only -->\n![hidden](missing-image.png)\n<!-- /appendix-only -->\n")
        with mock.patch.object(private_export, "identity", return_value=None), \
             mock.patch.object(private_export, "templates", return_value=self.base), \
             mock.patch.object(private_export, "export") as export, \
             mock.patch.object(private_export, "read", wraps=private_export.read) as reads, \
             mock.patch("builtins.print"):
            args = ["export", "--manifest", str(self.manifest)]
            self.assertEqual(private_export.main(args), 0)
            self.assertFalse(hidden.intersection(call.args[0] for call in reads.call_args_list))
            self.assertNotIn(self.root/"figures/hidden.json", [call.args[0] for call in reads.call_args_list])
            stage, cfg, _, files = export.call_args.args[1:5]
            self.assertEqual(cfg["figure_crops"], {})
            self.assertNotIn(b"missing-image.png", files[chapter.relative_to(self.root)])
            self.assertNotIn("appendix", {row["kind"] for row in stage["body"]})
            self.assertEqual(private_export.main(args+["--complete"]), 1)
            export.assert_called_once()

    def test_selection_and_private_paths(self):
        self.fill()
        source = self.configured_editions()
        alternate = self.root / "custom-manifest.json"
        alternate.write_bytes(self.manifest.read_bytes())
        self.manifest = alternate
        self.config["column_widths"] = {"表{样品分组}": [70, 75]}
        for name, obj in wc.split(self.config).items():
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            write_json(target, obj)
        public = snapshot(self.root)
        for options, expected in (([], ["book"]), (["--complete"], ["book"]),
                                  (["--edition", "book"], ["book"]), (["--edition", "full"], ["full"]),
                                  (["--all-editions"], ["full", "book"]),
                                  (["--edition", "book", "--edition", "full"], ["book", "full"])):
            before = snapshot(self.exports)
            def synthetic(cmd, *, cwd, **kw):
                editions = [cmd[i+1] for i,arg in enumerate(cmd) if arg == "--edition"]
                self.assertEqual(editions, expected)
                self.assertTrue(cwd.is_relative_to(self.exports))
                self.assertIn("--require-cover", cmd)
                self.assertNotIn("THESIS_DRAFT", kw["env"])
                for key in ("HOME", "USERPROFILE"):
                    self.assertEqual(Path(kw["env"][key]), self.home)
                for key in ("TEMP", "TMP", "TMPDIR"):
                    self.assertEqual(Path(kw["env"][key]), cwd)
                staged = json.loads((cwd/"word_config.json").read_bytes())
                scope = json.loads((cwd/self.manifest.name).read_bytes())
                front = set(source["front"])
                if not options:
                    front -= {"figure_list", "table_list", "symbols", "abbreviations"}
                self.assertEqual(set(scope["front"]), front)
                self.assertEqual(set(staged["sections"]["front_order"]), front)
                self.assertIn("toc", front)
                self.assertEqual(scope["editions"]["book"]["include_appendices"], bool(options))
                self.assertEqual(staged["paths"]["template_dir"], str(self.base))
                self.assertEqual(staged["cover"]["author"], SECRET)
                # Exercise the real loader under the isolated author's default .uestc/exports tree.
                self.assertEqual(wc.load(cwd / "word_config.json"), staged)
                self.assertEqual(staged["column_widths"], self.config["column_widths"])
                self.assertNotIn("preset", staged)
                self.assertNotIn("column_widths_file", staged)
                (cwd/"unpublished.json").write_bytes(b"internal")
                for name in editions:
                    target = cwd / source["editions"][name]["docx"]
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(name.encode())
                return subprocess.CompletedProcess(cmd, 0)
            args = ["export", "--manifest", str(self.manifest), *options]
            with mock.patch.object(private_export, "templates", return_value=self.base), \
                 mock.patch.object(private_export.subprocess, "run", side_effect=synthetic) as run, \
                 mock.patch.object(private_export.os, "umask"), mock.patch("builtins.print") as printer:
                self.assertEqual(private_export.main(args), 0)
                run.assert_called_once()
                log = str(printer.call_args_list)
                self.assertNotIn(SECRET, log)
                self.assertEqual("图目录、表目录、主要符号表、缩略词表、附录" in log, not options)
            after = snapshot(self.exports)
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
        self.invoke("check", extra=("--complete",))
        for args in [("--complete", "--all-editions"), ("--complete", "--edition", "book"),
                     ("--edition","book","--all-editions"), ("--edition","absent"),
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
            self.user.parent.symlink_to(dest, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
            import _winapi
            _winapi.CreateJunction(str(dest), str(self.user.parent))
        self.invoke("init", extra=("--scope", "user"))
        self.assertFalse(any(dest.iterdir()))

    @PINNED
    def test_preflight_and_failures(self):
        self.pin()
        self.fill()
        alias = self.base / "alias"
        os.link(self.profile, alias)
        self.invoke("check")
        alias.unlink()
        self.invoke("check", True)
        repo = self.base / "checkout"
        repo.mkdir()
        (repo / ".git").mkdir()
        for path in (repo / "out", self.root / "out",
                     self.home / ".." / SECRET):
            self.invoke("export", extra=("--out-dir", str(path)))
            self.assertFalse(path.exists())
        man = json.loads(self.manifest.read_bytes())
        man["body"][0]["file"] = "../outside.md"
        write_json(self.manifest, man)
        self.invoke("export")
        shutil.copyfile(STARTER / "manifest.json", self.manifest)
        self.body["chapter"].write_text(SECRET, encoding="utf-8")
        self.invoke("export")
        self.assertFalse(any(self.exports.glob("export-*")))

    def checked_word(self, folder, label, extra=()):
        before = snapshot(self.base)
        self.assertIn(label, self.invoke("check", True))
        self.assertEqual(before, snapshot(self.base))
        log = self.invoke("export", True, extra)
        self.assertIn(label, log)
        after = snapshot(self.base)
        self.assertEqual(before, {p: after[p] for p in before})
        added, = after.keys() - before.keys()
        rel = (self.base / added).relative_to(folder)
        self.assertTrue(rel.parts[0].startswith("export-"))
        self.assertEqual(Path(*rel.parts[1:]), Path(self.config["paths"]["docx"]))
        title, text, xml = read_word(folder / rel)
        for term in (str(self.base), self.base.as_posix(), "appendix-only", "PrivatePlanMarker",
                     "NotAllowedInPrivateWord", "<!-- 素材"):
            self.assertNotIn(term, xml)
        return title, text, log

    @PINNED
    def test_missing_uses_public_title_and_placeholder_cover(self):
        self.pin()
        self.config["cover"]["author"] = SECRET
        write_json(self.cfg, self.config)
        title, text, log = self.checked_word(self.exports, "占位")
        for prompt in ("未填写", "--scope project", "--scope user"):
            self.assertIn(prompt, log)
        self.assertEqual(title, "公开样稿题名")
        self.assertIn("Public Example", text)
        self.assertIn(self.config["template"]["placeholder"], text)
        self.assertNotIn(SECRET, text)
        self.assertFalse(self.profile.exists() or self.user.exists())

    @PINNED
    def test_private_word_from_project_then_user_with_manuscript_backmatter(self):
        self.pin()
        self.fill("user")
        self.fill()
        for key, sentence in (("acknowledgements", "虚构感谢。"), ("achievements", "虚构成果。")):
            file = self.body[key]
            file.write_text("# " + self.config["sections"][key] + "\n\n" + sentence, encoding="utf-8")
            (self.user.parent / file.name).write_text("NotAllowedInPrivateWord", encoding="utf-8")
        chapter = self.body["chapter"]
        chapter.write_text(chapter.read_text(encoding="utf-8").replace(
            "\n", "\n<!-- plan: ![Example](nonexistent.png) PrivatePlanMarker -->\n", 1),
            encoding="utf-8")
        alternate = self.base / "local"
        for folder, label, author, excluded, args in (
                (self.exports, "项目级", SECRET, OTHER, ()),
                (alternate, "用户级", OTHER, SECRET, ("--out-dir", str(alternate)))):
            title, text, _ = self.checked_word(folder, label, args)
            self.assertEqual(title, "虚构测试题名")
            for term in (author, "虚构学号", "虚构感谢。", "虚构成果。", title, "Synthetic Thesis",
                         "合成学院", "Sample College"):
                self.assertIn(term, text)
            self.assertNotIn(excluded, text)
            self.assertNotIn(self.config["template"]["placeholder"], text)
            if folder == self.exports:
                self.profile.unlink()

    def test_public_assembly_and_stats_ignore_profiles(self):
        self.fill()
        self.fill("user")
        before = snapshot(self.base)
        stats = json.loads(self.cli("export_editions.py", ["--stats-only"]))
        self.assertEqual(len(stats["summary"]), 1)
        self.assertEqual(before, snapshot(self.base))
        self.cli("export_editions.py", ["--assemble-only"])
        draft = (self.root / self.config["paths"]["draft"]).read_text(encoding="utf-8")
        self.assertIn("公开样稿题名", draft)
        self.assertNotIn("虚构测试题名", draft)

    @PINNED
    def test_public_docx_and_readonly_check_ignore_profiles(self):
        self.pin()
        self.fill()
        self.fill("user")
        self.cli("export_editions.py", [])
        title, text, _ = read_word(self.root / self.config["paths"]["docx"])
        self.assertEqual(title, "公开样稿题名")
        self.assertTrue(all(term not in text for term in (SECRET, OTHER, "虚构学号", "虚构测试题名")))
        self.profile.write_bytes(b"invalid")
        self.user.write_bytes(b"invalid")
        before = snapshot(self.base)
        self.cli("export_editions.py", ["--check"])
        self.assertEqual(before, snapshot(self.base))


if __name__ == "__main__":
    unittest.main()
