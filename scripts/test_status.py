"""Read-only status tests in synthetic repositories. No real remotes or text inputs."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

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
        row = self.inspect()
        self.assertEqual(row["relation"], "detached")
        self.assertEqual(row["changes"], dict(staged=1, unstaged=1, untracked=1, conflicts=0))
        output = subprocess.check_output([sys.executable, "-B", "-X", "utf8", status.__file__,
                                          "--root", self.root, "--json"])
        self.assertEqual(json.loads(output), row)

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
        outputs = {name: "0" * 64 for name in ("index.html", "chapters.json", "file.docx")}
        for name in outputs:
            (dest / name).write_bytes(CANARY.encode())
        receipt = dict(schema="thesis-checkpoint/1", mode="word", commit=oid, outputs=outputs,
                       counts={"chapter": {"prose_han": 27}}, ignored=CANARY)
        path = dest / "checkpoint.json"
        path.write_text(json.dumps(receipt))
        self.assertEqual(self.inspect()["checkpoint"]["counts"]["chapter"], 27)
        self.assertIsNone(self.inspect()["checkpoint"]["warnings"])
        receipt.update(commit="1" * 40, warnings=9)
        path.write_text(json.dumps(receipt))
        self.assertEqual(self.inspect()["checkpoint"]["state"], "invalid")


if __name__ == "__main__":
    unittest.main()
