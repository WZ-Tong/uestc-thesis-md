"""Read-only status tests in synthetic repositories. No real remotes or text inputs."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from unittest.mock import patch

import project
import status

CANARY = "SyntheticPrivateStatus7"


@unittest.skipUnless(shutil.which("git"), "requires Git")
class StatusTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME=CANARY, GIT_COMMITTER_NAME=CANARY,
                        GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
        self.git("init", "-q", "-b", "main")
        self.file = self.root / "manifest.json"

    def git(self, *args, ok=True):
        result = subprocess.run(["git", *args], cwd=self.root, env=self.env, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout.decode().strip()

    def commit(self, text, message=CANARY):
        self.file.write_bytes(text.encode())
        self.git("add", "manifest.json")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def inspect(self):
        data = status.status(self.root)
        self.assertNotIn(CANARY, json.dumps(data) + status.describe(data))
        return data

    def test_unborn_detached_and_dirty(self):
        self.assertEqual(self.inspect()["relation"], "unborn")
        self.commit("a")
        self.assertEqual(self.inspect()["relation"], "no_upstream")
        self.git("checkout", "--detach", "-q")
        (self.root / CANARY).write_bytes(b"")
        self.file.write_bytes(b"b")
        self.git("add", "manifest.json")
        self.file.write_bytes(b"c")
        # Compare both probes under the same synthetic Git configuration. The hook check
        # deliberately observes the calling account's effective core.hooksPath.
        with patch.dict(os.environ, self.env, clear=True):
            row = self.inspect()
        self.assertEqual(row["relation"], "detached")
        self.assertEqual(row["changes"], dict(staged=1, unstaged=1, untracked=1, conflicts=0))
        output = subprocess.check_output([sys.executable, "-B", "-X", "utf8", status.__file__,
                                          "--root", self.root, "--json"], env=self.env)
        self.assertEqual(json.loads(output), row)

    def test_split_word_files_are_public_inputs(self):
        (self.root / "source").mkdir()
        names = ["source/section-checks.json", "source/table-widths.json"]
        for name in names:
            (self.root / name).write_text(CANARY)
        self.assertEqual(self.inspect()["change_paths"]["untracked"], names)

    def test_untracked_source_text_stays_private(self):
        source = self.root / "source"
        source.mkdir()
        note = source / (CANARY + ".md")
        note.write_text(CANARY)
        row = self.inspect()
        self.assertNotIn("working_notes", row)
        self.assertEqual(note.read_text(), CANARY)
        self.assertFalse((self.root / "build").exists())

    def test_public_git_paths_and_private_counts(self):
        chapter = "source/chapters/第一章 样品.md"
        manifest = json.dumps({"body": [{"kind": "chapter", "file": chapter}]})
        self.commit(manifest)
        source = self.root / "source/chapters"
        source.mkdir(parents=True)
        (self.root / chapter).write_text(CANARY)
        self.git("add", chapter)
        (self.root / chapter).write_text(CANARY + "-edited")
        self.file.write_text(manifest + "\n")
        (source / "ch02.md").write_text(CANARY)
        (source / (CANARY + ".md")).write_text(CANARY)
        (self.root / "profile.json").write_text(CANARY)
        result = self.inspect()
        self.assertEqual(result["changes"], dict(staged=1, unstaged=2, untracked=3, conflicts=0))
        self.assertEqual(result["change_paths"], dict(staged=[chapter], unstaged=["manifest.json", chapter],
                                                     untracked=["source/chapters/ch02.md"], conflicts=[]))
        report = status.describe(result)
        self.assertIn("另有 2 项仅计数", report)
        self.assertNotIn("profile.json", str(result["change_paths"]))
        self.assertEqual(result["profile_protection"]["state"], "not_ignored")
        self.assertIn("/profile.json", report)
        self.assertIn("修改建议", report)
        self.assertLess(report.index("请核对 Git 改动"), report.index("当前分支"))

    def test_build_audit_precedes_git_and_failures_are_advisory(self):
        from types import SimpleNamespace
        record = dict(state="changed", changed=["build/index.html"],
                      missing=["build/123456789abc/notes.md"], unverified=["build/123456789abc"],
                      unknown_count=1, message="生成后有变化")
        audit = SimpleNamespace(inspect_changes=lambda root: dict(record, private=CANARY))
        with patch.dict(sys.modules, {"build_changes": audit}):
            result = self.inspect()
            self.assertEqual(result["build_changes"], record)
            self.assertLess(list(result).index("build_changes"), list(result).index("changes"))
            report = status.describe(result)
            self.assertTrue(report.startswith("【请先核对构建产物】"))
            for key in ("changed", "missing", "unverified"):
                self.assertIn(record[key][0], report)
            self.assertIn("确认前勿覆盖", report)
            with patch.object(audit, "inspect_changes", side_effect=OSError(CANARY)):
                row = self.inspect()
                self.assertTrue(row["ok"])
                self.assertEqual(row["build_changes"]["state"], "unverified")
                self.assertIn("无法核对", status.describe(row))

    def test_detect_actual_local_artifact_changes_without_touching_them(self):
        from hashlib import sha256
        oid = self.commit("a")
        folder = self.root / "build" / oid[:12]
        folder.mkdir(parents=True)
        outputs = dict.fromkeys(("notes.md", "outline.md"), sha256(b"original").hexdigest())
        receipt = dict(schema="thesis-checkpoint/1", commit=oid, outputs=outputs)
        (folder / "checkpoint.json").write_text(json.dumps(receipt))
        for name in outputs:
            (folder / name).write_bytes(b"original")
        self.assertEqual(self.inspect()["build_changes"]["state"], "clean")
        (folder / "notes.md").write_bytes(CANARY.encode())
        (folder / "outline.md").unlink()
        (folder / (CANARY + ".md")).write_bytes(CANARY.encode())
        before = {p: p.read_bytes() for p in folder.iterdir()}
        summary = self.inspect()["build_changes"]
        self.assertEqual(summary["state"], "changed")
        prefix = f"build/{oid[:12]}/"
        self.assertEqual(summary["changed"], [prefix + "notes.md"])
        self.assertEqual(summary["missing"], [prefix + "outline.md"])
        self.assertEqual(summary["unverified"], [prefix])
        self.assertEqual(summary["unknown_count"], 1)
        self.assertEqual(before, {p: p.read_bytes() for p in folder.iterdir()})

    def test_profile_warning_for_staged_file_even_when_ignored(self):
        (self.root / ".gitignore").write_text("/profile.json\n")
        (self.root / "profile.json").write_bytes(CANARY.encode())
        self.assertEqual(self.inspect()["profile_protection"]["state"], "protected")
        self.git("add", "-f", "profile.json")
        row = self.inspect()
        self.assertEqual(row["profile_protection"]["state"], "tracked")
        self.assertTrue(row["profile_protection"]["staged"])
        self.assertIn("暂停提交", status.describe(row))
        self.assertEqual(row["change_paths"]["staged"], [])

    def test_local_refs_and_requests(self):
        base = self.commit("base", "thesis-request: earlier")
        self.git("branch", "other")
        self.git("branch", "--set-upstream-to=other")
        row = self.inspect()
        self.assertIsNone(row["last_version"])
        self.assertEqual(row["requests"]["local"], [base])
        self.assertEqual(row["relation"], "equal")
        local = self.commit("left", "note\n\nthesis-request: " + CANARY)
        self.assertEqual(self.inspect()["relation"], "ahead")
        self.git("checkout", "-q", "other")
        incoming = self.commit("right", "thesis-request: " + CANARY)
        self.git("checkout", "-q", "main")
        row = self.inspect()
        self.assertEqual((row["relation"], row["ahead"], row["behind"]), ("diverged", 1, 1))
        self.assertEqual(row["requests"]["local"], [local, base])
        self.assertEqual(row["requests"]["incoming"], [incoming])
        self.git("merge", "--no-edit", "other", ok=False)
        conflicted = self.inspect()
        self.assertEqual(conflicted["changes"]["conflicts"], 1)
        self.assertEqual(conflicted["change_paths"]["conflicts"], ["manifest.json"])

    def test_versions_never_hide_requests(self):
        base = self.commit("a", "thesis-request: " + CANARY)
        self.git("tag", "-a", "19a", "-m", CANARY)
        recent = self.commit("b")
        self.git("tag", "19.1")
        self.commit("c")
        self.git("tag", "release-" + CANARY)
        row = self.inspect()
        self.assertEqual(row["last_version"], dict(version="19.1", tag="19.1", commit=recent))
        self.assertEqual(row["requests"]["local"], [base])
        self.assertIn("最近可见版本", status.describe(row))
        self.assertIn("19.1", status.describe(row))
        self.assertIn(recent, status.describe(row))

    def test_readable_xdg_ignore_is_honoured(self):
        self.commit("base")
        with TemporaryDirectory() as xdg, patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg}):
            folder = Path(xdg) / "git"
            folder.mkdir()
            (folder / "ignore").write_text("*.synthetic-cache\n", encoding="utf8")
            (self.root / "result.synthetic-cache").write_bytes(b"ignored")
            (self.root / "notes.md").write_bytes(b"visible")
            self.assertEqual(self.inspect()["changes"]["untracked"], 1)

    def test_only_the_denied_user_ignore_can_retry(self):
        denied = b"warning: unable to access '/synthetic/git/ignore': Permission denied\n"
        first = subprocess.CompletedProcess([],0,stdout=b"",stderr=denied)
        clean = subprocess.CompletedProcess([],0,stdout=b"? note.md\0",stderr=b"")
        with patch.object(project.subprocess,"run",side_effect=[first,clean]) as run:
            self.assertEqual(status.changes(self.root)["untracked"], 1)
            self.assertIn("core.excludesFile="+os.devnull,run.call_args.args[0])
        first.stderr += b"warning: another problem\n"
        with patch.object(project.subprocess,"run",return_value=first) as run:
            with self.assertRaises(project.Refusal):
                status.changes(self.root)
            run.assert_called_once()

    def test_behind_and_missing_ref(self):
        self.commit("a")
        self.git("checkout", "-qb", "other")
        self.commit("b")
        self.git("checkout", "-q", "main")
        self.git("branch", "--set-upstream-to=other")
        self.assertEqual(self.inspect()["relation"], "behind")
        self.git("update-ref", "-d", "refs/heads/other")
        self.assertEqual(self.inspect()["relation"], "upstream_missing")

    def test_static_page_and_new_checkpoint_without_html_reports(self):
        from build_index import viewer_template
        oid = self.commit("a")
        self.assertEqual(self.inspect()["viewer"]["state"], "missing")
        dest = self.root / "build" / oid[:12]
        dest.mkdir(parents=True)
        page = dest.parent / "index.html"
        page.write_bytes(CANARY.encode())
        self.assertEqual(self.inspect()["viewer"]["state"], "different")
        self.assertEqual(page.read_bytes(), CANARY.encode())
        page.write_bytes(viewer_template())
        names = ["chapters.json", "review.json", "notes.md", "notes.json", "figure-notes.json", "outline.md", "稿.docx"]
        for name in names:
            (dest / name).write_bytes(b"public")
        receipt = dict(schema="thesis-checkpoint/1", mode="word", commit=oid, outputs=dict.fromkeys(names, "0"*64),
                       review=dict(errors=0, warnings=0, suggestions=0), counts={"chapter": {"prose_han": 1}})
        (dest / "checkpoint.json").write_text(json.dumps(receipt))
        result = self.inspect()
        self.assertEqual(result["viewer"]["state"], "current")
        self.assertEqual(result["viewer"]["data_state"], "missing")
        self.assertIn("重建本机数据", status.describe(result))
        (page.parent / "data.js").write_bytes(CANARY.encode())
        altered = self.inspect()
        self.assertEqual(altered["viewer"]["data_state"], "invalid")
        self.assertIn("移出异常文件", status.describe(altered))
        self.assertEqual(result["checkpoint"]["state"], "present")
        self.assertIn("review.json", status.describe(result))
        self.assertNotIn("review.html", status.describe(result))

    def test_checkpoint_fields_are_limited_to_receipt(self):
        oid = self.commit("a")
        dest = self.root / "build" / oid[:12]
        dest.mkdir(parents=True)
        outputs = {name: "0" * 64 for name in ("chapters.html", "chapters.json", "file.docx")}
        for name in outputs:
            (dest / name).write_bytes(CANARY.encode())
        receipt = dict(schema="thesis-checkpoint/1", mode="word", commit=oid, outputs=outputs,
                       counts={"chapter": {"prose_han": 27}}, ignored=CANARY)
        path = dest / "checkpoint.json"
        path.write_text(json.dumps(receipt))
        self.assertEqual(self.inspect()["checkpoint"]["state"], "invalid")
        receipt.update(review=dict(errors=0, warnings=5, suggestions=9, ignored=CANARY), warnings=2)
        for name in ("review.html", "review.json", "draft.md"):
            outputs[name] = "0" * 64
            (dest / name).write_bytes(CANARY.encode())
        path.write_text(json.dumps(receipt))
        info = self.inspect()
        self.assertEqual(info["checkpoint"]["counts"]["chapter"], 27)
        self.assertEqual(info["checkpoint"]["review"], dict(errors=0, warnings=5, suggestions=9))
        self.assertIn("预检警告 2", status.describe(info))
        self.assertIn("警告 5，建议 9", status.describe(info))
        for name in ("outline.md", "figure-notes.json", "notes.md", "notes.json"):
            outputs[name] = "0" * 64
            (dest / name).write_bytes(CANARY.encode())
        path.write_text(json.dumps(receipt))
        info = self.inspect()
        self.assertTrue(info["checkpoint"]["outline"])
        self.assertIn("/outline.md", status.describe(info))
        outputs.pop("notes.md")
        (dest / "notes.md").unlink()
        receipt["hidden_sections"] = ["图目录","附录"]
        path.write_text(json.dumps(receipt))
        self.assertIn("未包含图目录、附录",status.describe(self.inspect()))
        (dest / "figure-notes.json").unlink()
        self.assertEqual(self.inspect()["checkpoint"]["state"], "invalid")
        (dest / "figure-notes.json").write_bytes(CANARY.encode())
        (dest / "review.html").unlink()
        self.assertEqual(self.inspect()["checkpoint"]["state"], "invalid")
        (dest / "review.html").write_bytes(CANARY.encode())
        outputs.pop("review.json")
        path.write_text(json.dumps(receipt))
        self.assertEqual(self.inspect()["checkpoint"]["state"], "invalid")
        outputs["review.json"] = "0" * 64
        receipt.update(commit="1" * 40, warnings=9)
        path.write_text(json.dumps(receipt))
        self.assertEqual(self.inspect()["checkpoint"]["state"], "invalid")


if __name__ == "__main__":
    unittest.main()
