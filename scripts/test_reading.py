"""Tests for local reading-copy selection, receipt checks, path isolation and reuse."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import reading as rd

FRONT = ["chapters", "appendices", "acknowledgements", "references", "achievements"]
CONFIG = {"brief": {"exclude": ["appendices"]}, "front": {"exclude": FRONT}}


def synthetic(data, keys):
    return b"reading-" + data, dict(excluded=keys, automatic=["directories"], warnings=["示例"],
                                   removed_sections=1, removed_media=1)


@unittest.skipUnless(shutil.which("git"), "Git required")
class ReadingTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "示例"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="Synthetic", GIT_COMMITTER_NAME="Synthetic",
                        GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
        self.manifest = self.root / "manifest.json"
        self.manifest.write_bytes(rd.encode(dict(reading_copies=CONFIG)))
        (self.root / ".gitignore").write_text("/build/*\n!/build/index.html\n", encoding="utf8")
        self.git("init", "--quiet", "--template=")
        self.git("add", "manifest.json")
        self.commit()
        self.folder = self.root / "build" / self.oid[:12]
        self.folder.mkdir(parents=True)
        self.full = self.folder / "中文题名 #1.docx"
        self.full.write_bytes(b"Synthetic Word")
        self.meta = dict(schema="thesis-checkpoint/1", commit=self.oid, mode="word",
                         outputs={self.full.name: rd.digest(self.full.read_bytes())})
        self.receipt = self.folder / "checkpoint.json"
        self.receipt.write_bytes(rd.encode(self.meta))

    def git(self, *params):
        return subprocess.run(["git", *params], cwd=self.root, env=self.env, capture_output=True,
                              check=True).stdout.decode().strip()

    def commit(self):
        self.git("commit", "--quiet", "--allow-empty", "-m", "Synthetic")
        self.oid = self.git("rev-parse", "HEAD")

    def cli(self, *flags, success=True):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = rd.main(["--json", "--root", str(self.root), *flags])
        self.assertEqual(status, 0 if success else 1, out.getvalue())
        self.assertNotIn(self.root.name + str(os.sep), out.getvalue())
        return json.loads(out.getvalue())

    def test_list_does_not_open_word_or_require_a_commit(self):
        untouched = self.root.parent / "uncommitted"
        untouched.mkdir()
        shutil.copyfile(self.manifest, untouched / self.manifest.name)
        with patch.object(rd, "source", side_effect=AssertionError):
            found = self.cli("--list")
            self.assertEqual(found["reading_copies"]["front"]["exclude"], sorted(FRONT))
            self.assertIn("appendices", found["supported"])
            self.assertIn("abbreviations", found["supported"])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rd.main(["--list"]), 0)
                self.assertEqual(rd.main(["--root", str(untouched), "--list"]), 0)
        self.assertFalse((untouched / "build").exists())
        self.assertEqual(set(untouched.iterdir()), {untouched / "manifest.json"})

    def test_profile_and_verified_reuse(self):
        src = self.full.read_bytes()
        raw = self.receipt.read_bytes()
        with patch.object(rd, "transform", side_effect=synthetic) as engine:
            result = self.cli("--name", "front")
            self.assertEqual(result["status"], "created")
            self.assertTrue(result["index_updated"])
            self.assertEqual(result["warnings"], ["示例"])
            self.assertEqual(self.cli("--name", "front")["status"], "reused")
            engine.assert_called_once_with(src, sorted(FRONT))
        out = self.root / result["file"]
        self.assertEqual(out, self.folder / "reading/front/中文题名 #1-front.docx")
        receipt = rd.decode((self.root / result["receipt"]).read_bytes())
        self.assertEqual(receipt["commit"], self.oid)
        self.assertEqual(receipt["source_sha256"], rd.digest(src))
        self.assertEqual(receipt["sha256"], rd.digest(out.read_bytes()))
        self.assertEqual(receipt["audit"]["warning_count"], 1)
        self.assertEqual(self.full.read_bytes(), src)
        self.assertEqual(self.receipt.read_bytes(), raw)
        out.write_bytes(b"manual")
        self.cli("--name", "front", success=False)
        self.assertEqual(out.read_bytes(), b"manual")

    def test_simplified_word_is_never_a_source(self):
        from build_scope import HIDDEN
        self.receipt.write_bytes(rd.encode(dict(self.meta, hidden_sections=list(HIDDEN), complete=False)))
        self.full.unlink()  # Reject before even opening the projected Word.
        with patch.object(rd, "transform", side_effect=AssertionError):
            self.assertIn("checkpoint.py --complete", self.cli("--name", "brief", success=False)["error"])
        self.assertFalse((self.folder / "reading").exists())

    def test_complete_is_preferred_and_its_readings_remain_discoverable(self):
        from build_scope import HIDDEN
        full = self.folder.parent / "complete" / self.folder.name
        full.mkdir(parents=True)
        source = full / self.full.name
        source.write_bytes(b"complete")
        report = dict(self.meta, complete=True, hidden_sections=[], outputs={source.name: rd.digest(b"complete")})
        (full / "checkpoint.json").write_bytes(rd.encode(report))
        with patch.object(rd, "transform", side_effect=synthetic) as engine:
            # Prefer the separate version even when the legacy full delivery is available.
            result = self.cli("--name", "front")
            engine.assert_called_once_with(b"complete", sorted(FRONT))
            self.assertEqual((self.root / result["file"]).parent, full / "reading/front")
            self.receipt.write_bytes(rd.encode(dict(self.meta, hidden_sections=list(HIDDEN), complete=False)))
            self.assertEqual(self.cli("--name", "front")["status"], "reused")
            self.assertFalse((self.folder / "reading").exists())
            data = rd.decode((self.root / "build/index.json").read_bytes())
            version, = data["entries"][0]["versions"]
            self.assertEqual(version["hidden_sections"], list(HIDDEN))
            copy, = version["readings"]
            self.assertEqual(copy["source_directory"], "complete/" + self.folder.name)
            self.assertEqual(copy["directory"], "reading/front")
            self.receipt.unlink()
            self.assertEqual(self.cli("--name", "front")["status"], "reused")
            data = rd.decode((self.root / "build/index.json").read_bytes())
            version, = data["entries"][0]["versions"]
            self.assertEqual(version["directory"], "complete/" + self.folder.name)
            self.assertEqual(version["hidden_sections"], [])
            self.assertEqual(version["readings"][0]["name"], "front")
            source.write_bytes(b"changed")
            self.cli("--name", "front", success=False)

    def test_temporary_exclusion_and_name_collisions(self):
        with patch.object(rd, "transform", side_effect=synthetic):
            result = self.cli("--exclude", "body,appendices", "--exclude", "abbreviations")
            self.assertEqual(result["exclude"], ["abbreviations", "appendices", "chapters"])
            self.assertEqual(self.cli("--exclude", "chapters", "appendices", "abbreviations")["status"], "reused")
            named = self.cli("--name", "short", "--exclude", "appendices")
            self.assertTrue(named["file"].endswith("-short.docx"))
            self.cli("--name", "short", "--exclude", "chapters", success=False)
            self.cli("--name", "brief", "--exclude", "chapters", success=False)
            path = self.root / named["receipt"]
            path.write_bytes(path.read_bytes().replace("示例".encode(), b"edited"))
            self.cli("--name", "short", "--exclude", "appendices", success=False)
            self.assertIn(b"edited", path.read_bytes())

    def test_no_implicit_export_or_invalid_configuration(self):
        for flags in ([], ["--name", "unknown"], ["--exclude", "unknown"],
                      ["--name", "NUL", "--exclude", "chapters"], ["--name", "../bad"],
                      ["--exclude", "body", "chapters"], ["--name", "brief", "--list"]):
            self.cli(*flags, success=False)
        for bad in ({"a": {"exclude": []}}, {"x": {"exclude": "appendices"}},
                    {"a": CONFIG["brief"], "A": CONFIG["front"]}, {"a": {"path": "custom"}}):
            self.manifest.write_bytes(rd.encode(dict(reading_copies=bad)))
            self.cli("--list", success=False)
        self.assertFalse((self.folder / "reading").exists())

    def test_wrong_head_changed_word_unsafe_or_ambiguous_receipt(self):
        for changes in (dict(mode="markdown"), dict(commit="0" * 40),
                        dict(outputs={"../other.docx": "0" * 64}),
                        dict(outputs={self.full.name: rd.digest(self.full.read_bytes()), "second.docx": "x"})):
            self.receipt.write_bytes(rd.encode(dict(self.meta, **changes)))
            self.cli("--name", "brief", success=False)
        self.receipt.write_bytes(rd.encode(self.meta))
        self.full.write_bytes(b"manual")
        self.cli("--name", "brief", success=False)
        self.full.write_bytes(b"Synthetic Word")
        self.commit()
        self.cli("--name", "brief", success=False)
        self.assertFalse((self.folder / "reading").exists())

    def test_changed_input_and_no_overwrite(self):
        def change(data, keys):
            self.full.write_bytes(b"manual")
            return synthetic(data, keys)
        with patch.object(rd, "transform", side_effect=change):
            self.cli("--name", "brief", success=False)
        self.assertFalse((self.folder / "reading").exists())
        self.full.write_bytes(b"Synthetic Word")
        authored = self.folder / "reading/brief"
        authored.mkdir(parents=True)
        (authored / "keep.md").write_bytes(b"manual")
        self.cli("--name", "brief", success=False)
        self.assertEqual(list(authored.iterdir()), [authored / "keep.md"])

    def test_real_core_receipt_against_synthetic_package(self):
        from test_reading_copy import fixture
        self.full.write_bytes(fixture())
        self.meta["outputs"][self.full.name] = rd.digest(self.full.read_bytes())
        self.receipt.write_bytes(rd.encode(self.meta))
        result = self.cli("--name", "brief")
        self.assertEqual(result["status"], "created")
        output = (self.root / result["file"]).read_bytes()
        self.assertNotEqual(output, self.full.read_bytes())
        self.assertEqual(output, rd.transform(self.full.read_bytes(), ["appendices"])[0])
        self.assertEqual(self.cli("--name", "brief")["status"], "reused")

        front = self.cli("--name", "front")
        self.assertEqual(front["status"], "created")
        self.assertEqual((self.root / front["file"]).read_bytes(),
                         rd.transform(self.full.read_bytes(), sorted(FRONT))[0])
        index = rd.decode((self.root / "build/index.json").read_bytes())
        versions = index["entries"][0]["versions"]
        self.assertEqual([item["name"] for item in versions[0]["readings"]], ["brief", "front"])
        local = (self.root / "build/data.js").read_text("utf8")
        self.assertIn("reading/front", local)

    def test_invalid_package_does_not_leave_a_reading_folder(self):
        self.cli("--name", "brief", success=False)
        self.assertFalse((self.folder / "reading").exists())

    def test_protect_edited_index_and_local_recipe(self):
        page = self.root / "build/index.json"
        page.write_bytes(b"manual")
        self.manifest.write_bytes(rd.encode(dict(reading_copies={"local": CONFIG["brief"]})))
        with patch.object(rd, "transform", side_effect=synthetic):
            result = self.cli("--name", "local")
        self.assertFalse(result["index_updated"])
        self.assertTrue((self.root / result["file"]).is_file())
        self.assertEqual(page.read_bytes(), b"manual")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.oid)

    def test_junction_refused(self):
        outside = self.root.parent / "outside"
        outside.mkdir()
        alias = self.folder / "reading"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside), str(alias))
        else:
            alias.symlink_to(outside, target_is_directory=True)
        with patch.object(rd, "transform", side_effect=synthetic):
            self.cli("--name", "brief", success=False)
        self.assertFalse(list(outside.iterdir()))


if __name__ == "__main__":
    unittest.main()
