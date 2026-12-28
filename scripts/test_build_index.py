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

    def reading_receipt(self, data):
        return bi.encode(dict(data, receipt_sha256=bi.sha256(bi.encode(data)).hexdigest()))

    def reading(self, oid, name="front"):
        folder = self.build / oid[:12] / "reading" / name
        folder.mkdir(parents=True)
        excluded = ["chapters", "appendices"]
        data = dict(schema="thesis-reading/1", commit=oid, name=name,
                    source="论文 #1.docx", source_sha256="0"*64, exclude=excluded,
                    file=f"论文 #1-{name}.docx", sha256="1"*64,
                    audit=dict(ok=True, warning_count=1, excluded=excluded,
                               automatic=["directories", "references"], warnings=["Secret"]),
                    title="<script>Secret</script>")
        (folder / data["file"]).write_bytes(b"Secret")
        path = folder / "reading.json"
        path.write_bytes(self.reading_receipt(data))
        return path, data

    def test_readings_belong_to_the_matching_version(self):
        self.deliver(self.first)
        self.reading(self.first)
        self.reading(self.first, "other")
        second = self.commit()
        self.deliver(second)
        self.assertEqual(bi.publish(self.root)["deliveries"], 2)
        data = json.loads((self.build / "index.json").read_bytes())
        newer, older = (row["versions"][0] for row in data["entries"])
        self.assertEqual(newer["readings"], [])
        self.assertEqual([v["name"] for v in older["readings"]], ["front", "other"])
        self.assertEqual(older["readings"][0]["warnings"], 1)
        html = self.page.read_text("utf8")
        self.assertNotIn("Secret", html + str(data))
        self.assertIn(self.first[:12] + "/reading/front/reading.json", html)
        self.assertIn("%20%231-front.docx", html)
        self.assertIn("节选阅读稿 · front", html)
        self.assertIn("1 条提示", html)
        self.assertEqual(html.count("节选阅读稿 · "), 2)

    def test_invalid_reading_never_hides_original_or_links_private_paths(self):
        self.deliver(self.first)
        receipt, data = self.reading(self.first)
        for changed in ({"name": "wrong"}, {"commit": "0"*40}, {"source_sha256": "f"*64},
                        {"file": "../Secret.docx"}, {"exclude": ["Secret"]}, {"audit": {"ok": False}}):
            receipt.write_bytes(self.reading_receipt(dict(data, **changed)))
            self.assertEqual(bi.publish(self.root)["deliveries"], 1)
            html = self.page.read_text("utf8")
            self.assertIn("节选回执异常", html)
            self.assertNotIn("/reading/", html)
            self.assertNotIn("Secret", html)
            self.assertIn("%20%231.docx", html)
        receipt.write_bytes(bi.encode(dict(data, receipt_sha256="0"*64)))
        bi.publish(self.root)
        self.assertIn("节选回执异常", self.page.read_text("utf8"))
        receipt.write_bytes(self.reading_receipt(data))
        (receipt.parent / data["file"]).unlink()
        bi.publish(self.root)
        html = self.page.read_text("utf8")
        self.assertIn("成品缺失或路径异常", html)
        self.assertNotIn("-front.docx", html)
        self.assertIn("/reading/front/reading.json", html)

    def test_block_linked_reading(self):
        self.deliver(self.first)
        parent = self.build / self.first[:12] / "reading"
        parent.mkdir()
        target = self.root / "outside"
        target.mkdir()
        link = parent / "alias"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            link.symlink_to(target, target_is_directory=True)
        self.assertEqual(bi.publish(self.root)["deliveries"], 1)
        self.assertNotIn("/reading/", self.page.read_text("utf8"))
        self.assertIn("节选回执异常", self.page.read_text("utf8"))

    def test_recover_first_page_in_fresh_clone(self):
        from project import starter
        for rel, content in starter().items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        self.git("add", ".")
        self.git("commit", "-qm", "public")
        with TemporaryDirectory() as temp:
            clone = Path(temp).resolve() / "clone"
            self.git("clone", "-q", "--no-hardlinks", str(self.root), str(clone))
            self.assertFalse((clone / "build").exists())
            from contextlib import redirect_stdout
            from io import StringIO
            with redirect_stdout(StringIO()):
                self.assertEqual(bi.main(["--root", str(clone)]), 0)
            self.assertFalse(any((clone / "source").glob("*.md")))
            self.assertEqual({p.name for p in (clone / "build").iterdir()}, {"index.html", "index.json"})
            self.assertTrue((clone / "build/index.json").is_file())
            self.assertIn("本机未构建", (clone / "build/index.html").read_text("utf8"))
            self.assertEqual(self.git("-C", str(clone), "status", "--porcelain"), "")

    def test_revisions_order_labels_missing_and_refresh(self):
        self.git("tag", "19")
        self.deliver(self.first, False)
        bi.publish(self.root)
        second = self.commit()
        self.git("tag", "-a", "19a", "-m", "Secret")
        self.git("tag", "19.1")
        self.deliver(second)
        latest = self.commit()
        self.assertEqual(bi.publish(self.root)["deliveries"], 2)
        html = self.page.read_text(encoding="utf8")
        self.assertIn("当前提交 HEAD 暂无可查阅的交付", html)
        self.assertLess(html.index(self.first[:12]), html.index("<details>"))
        self.assertLess(html.index("<details>"), html.index(latest[:12]))
        self.assertLess(html.index(second[:12]), html.index(self.first[:12]))
        for term in ["本机未构建", "缺少诊断", "版本 19<", "版本 19a<", "版本 19.1<", "3141", "0 / 8 / 2", "review.html", "outline.md", "figure-notes.json", "提纲", "图件说明", "%20%231.docx"]:
            self.assertIn(term, html)
        self.assertNotIn("Secret", html)
        for file in ("notes.md", "notes.json", "chapters.html", "index.json"):
            self.assertIn(file, html)
        raw = (self.build / "index.json").read_bytes()
        self.assertNotIn(b"Secret", raw)
        data = json.loads(raw)
        self.assertEqual([v["commit"] for v in data["entries"]], [latest, second, self.first])
        self.assertEqual(set(data), {"entries", "schema", "sha256"})
        self.assertEqual([v["labels"] for v in data["entries"]], [[], ["19.1", "19a"], ["19"]])
        self.assertFalse(bi.publish(self.root)["changed"])

    def test_missing_artifact_is_not_counted_as_built(self):
        checkpoint = self.deliver(self.first)
        (checkpoint.parent / "论文 #1.docx").unlink()
        latest = self.commit()
        self.deliver(latest)
        self.assertEqual(bi.publish(self.root)["deliveries"], 1)
        shown, hidden = self.page.read_text("utf8").split("<details>")
        self.assertIn(latest[:12], shown)
        self.assertNotIn(self.first[:12], shown)
        self.assertIn("缺少成品", hidden)
        self.assertIn(self.first[:12] + "/review.html", hidden)
        self.assertNotIn("当前提交 HEAD 暂无", shown)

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
