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

    def test_notes_are_not_public_content(self):
        source = self.root / "source"
        source.mkdir()
        for name in ("overview.md", "feedback.md"):
            (source / name).write_text(CANARY)
        row = self.inspect()
        self.assertTrue(row["working_notes"]["feedback"])
        self.assertIn("source/feedback.md", status.describe(row))
        self.assertEqual((source / "overview.md").read_text(), CANARY)
        self.assertFalse((self.root / "build").exists())

    def test_local_refs_and_requests(self):
        self.commit("base", "thesis-request: earlier")
        self.git("tag", "thesis-turn-3")
        self.git("branch", "other")
        self.git("branch", "--set-upstream-to=other")
        row = self.inspect()
        self.assertEqual(row["last_turn"]["number"], 3)
        self.assertFalse(row["requests"]["local"])
        self.assertEqual(row["relation"], "equal")
        local = self.commit("left", "note\n\nthesis-request: " + CANARY)
        self.assertEqual(self.inspect()["relation"], "ahead")
        self.git("checkout", "-q", "other")
        incoming = self.commit("right", "thesis-request: " + CANARY)
        self.git("checkout", "-q", "main")
        row = self.inspect()
        self.assertEqual((row["relation"], row["ahead"], row["behind"]), ("diverged", 1, 1))
        self.assertEqual(row["requests"]["local"], [local])
        self.assertEqual(row["requests"]["incoming"], [incoming])
        self.git("merge", "--no-edit", "other", ok=False)
        self.assertEqual(self.inspect()["changes"]["conflicts"], 1)

    def test_baseline_and_named_version_do_not_close_or_hide_requests(self):
        base = self.commit("a", "thesis-request: " + CANARY)
        self.git("tag", "-a", "thesis-baseline-19a", "-m", CANARY)
        recent = self.commit("b")
        self.git("tag", "thesis-version-19b")
        self.commit("c")
        row = self.inspect()
        self.assertEqual(row["last_baseline"], dict(version="19a", tag="thesis-baseline-19a", commit=base))
        self.assertEqual(row["last_version"], dict(version="19b", tag="thesis-version-19b", commit=recent))
        self.assertIsNone(row["last_turn"])
        self.assertEqual(row["requests"]["local"], [base])
        for key in ("last_baseline","last_version"):
            self.assertIn(row[key]["tag"], status.describe(row))
            self.assertIn(row[key]["commit"], status.describe(row))
        self.git("tag", "thesis-turn-19")
        closed = self.inspect()
        self.assertEqual(closed["last_turn"]["number"],19)
        self.assertEqual(closed["last_version"], row["last_version"])
        self.assertFalse(closed["requests"]["local"])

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
