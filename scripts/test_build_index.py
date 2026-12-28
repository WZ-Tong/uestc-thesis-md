"""Local commit-index tests. No thesis data or remote services."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

import build_index as bi


@unittest.skipUnless(shutil.which("git"), "requires Git")
class BuildIndexTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.build = self.root / "build"
        self.page = self.build / "index.html"
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="Secret", GIT_COMMITTER_NAME="Secret",
                        GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
        self.git("init", "-q")
        self.first = self.commit()

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, env=self.env,
                              check=True, capture_output=True).stdout.decode().strip()

    def commit(self):
        self.git("commit", "--allow-empty", "-qm", "Secret")
        return self.git("rev-parse", "HEAD")

    def deliver(self, oid, review=True):
        folder = self.build / oid[:12]
        folder.mkdir(parents=True)
        names = ["论文 #1.docx", "chapters.json", "chapters.html" if review else "index.html"]
        if review:
            names += ["review.html", "review.json", "outline.md", "figure-notes.json", "notes.md", "notes.json"]
        for name in names:
            (folder / name).write_bytes(b"Secret")
        data = dict(schema="thesis-checkpoint/1", commit=oid, mode="word",
                    outputs=dict.fromkeys(names, "0"*64), counts=dict(chapter=dict(prose_han=3141)),
                    review=dict(errors=0, warnings=8, suggestions=2), warnings=5)
        path = folder / "checkpoint.json"
        path.write_text(json.dumps(data), encoding="utf8")
        return path

    def test_revisions_order_labels_missing_and_refresh(self):
        self.git("tag", "thesis-baseline-v1")
        self.deliver(self.first, False)
        bi.publish(self.root)
        second = self.commit()
        self.git("tag", "-a", "thesis-version-1a", "-m", "Secret")
        self.git("tag", "thesis-turn-1")
        self.deliver(second)
        latest = self.commit()
        self.assertEqual(bi.publish(self.root)["deliveries"], 2)
        html = self.page.read_text(encoding="utf8")
        self.assertLess(html.index(latest[:12]), html.index(second[:12]))
        self.assertLess(html.index(second[:12]), html.index(self.first[:12]))
        for term in ["无本格式交付", "缺少诊断", "thesis-baseline-v1", "thesis-version-1a",
                     "thesis-turn-1", "3141", "0 / 8 / 2", "review.html", "outline.md", "figure-notes.json", "提纲", "图件说明", "%20%231.docx"]:
            self.assertIn(term, html)
        self.assertNotIn("Secret", html)
        for file in ("notes.md", "notes.json", "chapters.html", "index.json"):
            self.assertIn(file, html)
        raw = (self.build / "index.json").read_bytes()
        self.assertNotIn(b"Secret", raw)
        data = json.loads(raw)
        self.assertEqual([v["commit"] for v in data["entries"]], [latest, second, self.first])
        self.assertEqual(data["working_notes"]["state"], "missing")
        self.assertFalse(bi.publish(self.root)["changed"])

    def test_protect_author_file_and_changed_generated_page(self):
        bi.publish(self.root)
        for raw in (self.page.read_bytes()+b"edited", b"author"):
            self.page.write_bytes(raw)
            with self.assertRaises(bi.Refusal):
                bi.publish(self.root)
            self.assertEqual(self.page.read_bytes(), raw)

    def test_existing_html_only_receives_matching_json(self):
        bi.publish(self.root)
        path = self.build / "index.json"
        expected = path.read_bytes()
        path.unlink()
        self.assertTrue(bi.publish(self.root)["changed"])
        self.assertEqual(path.read_bytes(), expected)

    def test_json_protects_both_views(self):
        bi.publish(self.root)
        html = self.page.read_bytes()
        path = self.build / "index.json"
        original = path.read_bytes()
        self.commit()
        changed = json.loads(original)
        changed["entries"] = []
        for raw in (original + b" ", b"author", json.dumps(changed).encode()):
            path.write_bytes(raw)
            with self.assertRaises((bi.Refusal, ValueError)):
                bi.publish(self.root)
            self.assertEqual(self.page.read_bytes(), html)
            self.assertEqual(path.read_bytes(), raw)

    def test_untrusted_or_incorrect_receipt(self):
        path = self.deliver(self.first)
        doc = json.loads(path.read_bytes())
        doc["outputs"]["../Private.docx"] = "0"*64
        path.write_text(json.dumps(doc), encoding="utf8")
        self.assertEqual(bi.publish(self.root)["deliveries"], 0)
        self.assertNotIn("Private", self.page.read_text("utf8"))
        doc["outputs"].pop("../Private.docx")
        doc["commit"] = "1"*40
        path.write_text(json.dumps(doc), encoding="utf8")
        self.assertEqual(bi.publish(self.root)["deliveries"], 0)


if __name__ == "__main__":
    unittest.main()
