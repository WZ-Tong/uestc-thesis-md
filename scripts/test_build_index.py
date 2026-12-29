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
        self.ignore = self.root / ".gitignore"
        self.ignore.write_bytes(b"/build/*\n!/build/index.html\n")
        (self.root / "manifest.json").write_bytes(b"{}")

    def script(self):
        raw = (self.build / "data.js").read_bytes()
        self.assertTrue(raw.startswith(bi.SCRIPT) and raw.endswith(b";\n"))
        return json.loads(raw[len(bi.SCRIPT):-2])

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, env=self.env,
                              check=True, capture_output=True).stdout.decode().strip()

    def commit(self):
        self.git("commit", "--allow-empty", "-qm", "Secret")
        return self.git("rev-parse", "HEAD")

    def deliver(self, oid, review=True):
        folder = self.build / oid[:12]
        folder.mkdir(parents=True)
        names = ["论文 #1.docx", "chapters.json"]
        if review:
            names += ["review.json", "outline.md", "figure-notes.json", "notes.md", "notes.json"]
        else:
            names += ["index.html"]
        outputs = {}
        for name in names:
            content = bi.encode({"text": "</script>\u2028&", "file": name}) if name.endswith(".json") else b"Secret"
            (folder / name).write_bytes(content)
            outputs[name] = bi.sha256(content).hexdigest()
        data = dict(schema="thesis-checkpoint/1", commit=oid, mode="word",
                    outputs=outputs, counts=dict(chapter=dict(prose_han=3141)),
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
                    source="论文 #1.docx", source_sha256=bi.sha256(b"Secret").hexdigest(), exclude=excluded,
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
        local = self.script()
        self.assertNotIn("Secret", str(local) + str(data))
        self.assertEqual(local["entries"][1]["versions"][0]["readings"], older["readings"])
        front = older["readings"][0]
        self.assertEqual(front["directory"], "reading/front")
        self.assertEqual(set(front["links"]), {"论文 #1-front.docx", "reading.json"})
        self.assertEqual(front["title"], "节选阅读稿 · front")

    def test_invalid_reading_never_hides_original_or_links_private_paths(self):
        self.deliver(self.first)
        receipt, data = self.reading(self.first)
        for changed in ({"name": "wrong"}, {"commit": "0"*40}, {"source_sha256": "f"*64},
                        {"file": "../Secret.docx"}, {"exclude": ["Secret"]}, {"audit": {"ok": False}}):
            receipt.write_bytes(self.reading_receipt(dict(data, **changed)))
            self.assertEqual(bi.publish(self.root)["deliveries"], 1)
            row = self.script()["entries"][0]["versions"][0]
            self.assertIn("节选回执异常", row["readings"][0]["state"])
            self.assertNotIn("links", row["readings"][0])
            self.assertNotIn("Secret", str(row))
            self.assertIn("论文 #1.docx", row["links"])
        receipt.write_bytes(bi.encode(dict(data, receipt_sha256="0"*64)))
        bi.publish(self.root)
        self.assertIn("节选回执异常", str(self.script()))
        receipt.write_bytes(self.reading_receipt(data))
        (receipt.parent / data["file"]).unlink()
        bi.publish(self.root)
        row = self.script()["entries"][0]["versions"][0]["readings"][0]
        self.assertIn("成品缺失或路径异常", row["state"])
        self.assertEqual(set(row["links"]), {"reading.json"})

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
        self.assertNotIn("reading/alias", str(self.script()))
        self.assertIn("节选回执异常", str(self.script()))

    def test_recover_first_page_in_fresh_clone(self):
        from project import starter
        for rel, content in starter("academic").items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        self.git("add", ".")
        self.git("commit", "-qm", "public")
        with TemporaryDirectory() as temp:
            clone = Path(temp).resolve() / "clone"
            self.git("clone", "-q", "--no-hardlinks", str(self.root), str(clone))
            self.assertEqual({p.name for p in (clone / "build").iterdir()}, {"index.html"})
            self.assertEqual((clone / "build/index.html").read_bytes(), bi.viewer_template())
            state = bi.viewer_status(clone)
            self.assertEqual((state["state"], state["data_state"]), ("current", "missing"))
            self.assertNotIn("--install-viewer", state["message"])
            self.assertIn("重建本机数据", state["message"])
            from contextlib import redirect_stdout
            from io import StringIO
            with redirect_stdout(StringIO()):
                self.assertEqual(bi.main(["--root", str(clone)]), 0)
            self.assertFalse(any((clone / "source").glob("*.md")))
            self.assertEqual({p.name for p in (clone / "build").iterdir()}, {"index.html", "index.json", "data.js"})
            self.assertTrue((clone / "build/index.json").is_file())
            self.assertIn("本机未构建", (clone / "build/data.js").read_text("utf8"))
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
        latest_row, full, old = [e["versions"][0] for e in self.script()["entries"]]
        self.assertEqual(latest_row["state"], "本机未构建")
        self.assertFalse(old["diagnostic"])
        self.assertTrue(full["diagnostic"] and full["stats"])
        self.assertEqual(full["review"], [0, 8, 2])
        self.assertEqual(set(full["data"]), set(bi.DETAILS))
        self.assertEqual(full["data"]["notes.json"]["text"], "</script>\u2028&")
        self.assertNotIn(b"</script>", (self.build / "data.js").read_bytes())
        self.assertNotIn(b"Secret", (self.build / "data.js").read_bytes())
        self.assertFalse(self.page.exists())
        raw = (self.build / "index.json").read_bytes()
        self.assertNotIn(b"Secret", raw)
        data = json.loads(raw)
        self.assertNotIn("data", data["entries"][1]["versions"][0])
        self.assertEqual([v["commit"] for v in data["entries"]], [latest, second, self.first])
        self.assertEqual(set(data), {"entries", "schema", "sha256"})
        self.assertEqual([v["labels"] for v in data["entries"]], [[], ["19.1", "19a"], ["19"]])
        self.assertFalse(bi.publish(self.root)["changed"])

    def test_projected_sections_in_both_indexes_and_old_version(self):
        path = self.deliver(self.first)
        old = json.loads(path.read_bytes())
        cases = [(old, []), (dict(old, complete=False, hidden_sections=list(bi.HIDDEN)), list(bi.HIDDEN))]
        cases.append((dict(old, complete=False, hidden_sections=list(bi.HIDDEN),
                           editorial_scope="selected"), list(bi.HIDDEN)))
        for record, hidden in cases:
            path.write_bytes(bi.encode(record))
            self.assertEqual(bi.publish(self.root)["deliveries"], 1)
            for data in (self.script(), json.loads((self.build / "index.json").read_bytes())):
                row, = data["entries"][0]["versions"]
                self.assertEqual(row["hidden_sections"], hidden)
                self.assertEqual(row["editorial_scope"], record.get("editorial_scope", "legacy"))
                self.assertEqual(row["directory"], self.first[:12])
                self.assertEqual(row["state"], "Word")
        for fields in (None, ["Secret"], "Secret"):
            path.write_bytes(bi.encode(dict(old, hidden_sections=fields)))
            self.assertEqual(bi.publish(self.root)["deliveries"], 0)
            self.assertNotIn("Secret", str(self.script()))

    def test_complete_only_uses_matching_nested_details(self):
        path = self.deliver(self.first)
        path.write_bytes(bi.encode(dict(json.loads(path.read_bytes()), complete=True, hidden_sections=[])))
        (self.build / "complete").mkdir()
        path.parent.rename(self.build / "complete" / path.parent.name)
        self.assertEqual(bi.publish(self.root)["deliveries"], 1)
        row, = self.script()["entries"][0]["versions"]
        self.assertEqual(row["directory"], "complete/" + self.first[:12])
        self.assertEqual(set(row["data"]), set(bi.DETAILS))
        self.assertIn("论文 #1.docx", row["links"])

    def test_projected_has_a_separate_complete_word_link(self):
        full = self.deliver(self.first)
        (self.build / "complete").mkdir()
        folder = self.build / "complete" / self.first[:12]
        full.parent.rename(folder)
        projected = self.deliver(self.first)
        projected.write_bytes(bi.encode(dict(json.loads(projected.read_bytes()), complete=False,
                                             hidden_sections=list(bi.HIDDEN))))
        self.assertEqual(bi.publish(self.root)["deliveries"], 1)
        row, = self.script()["entries"][0]["versions"]
        self.assertEqual(row["directory"], self.first[:12])
        self.assertEqual(row["hidden_sections"], list(bi.HIDDEN))
        self.assertEqual(row["complete_word"], "论文 #1.docx")
        (folder / row["complete_word"]).unlink()
        self.assertEqual(bi.publish(self.root)["deliveries"], 1)
        self.assertNotIn("complete_word", self.script()["entries"][0]["versions"][0])

    def test_missing_artifact_is_not_counted_as_built(self):
        checkpoint = self.deliver(self.first)
        (checkpoint.parent / "论文 #1.docx").unlink()
        latest = self.commit()
        self.deliver(latest)
        self.assertEqual(bi.publish(self.root)["deliveries"], 1)
        newest, old = self.script()["entries"]
        self.assertEqual(newest["commit"], latest)
        self.assertEqual(old["versions"][0]["state"], "缺少成品")
        self.assertIn("review.json", old["versions"][0]["links"])

    def test_modified_detail_is_excluded_from_script(self):
        folder = self.deliver(self.first).parent
        (folder / "review.json").write_bytes(b'{"private":"Secret"}')
        (folder / "notes.json").unlink()
        bi.publish(self.root)
        item = self.script()["entries"][0]["versions"][0]
        self.assertEqual(set(item["unavailable"]), {"review.json", "notes.json"})
        self.assertNotIn("Secret", str(item))

    def test_require_ignored_and_untracked_data(self):
        self.ignore.unlink()
        with self.assertRaises(bi.Refusal):
            bi.publish(self.root)
        self.assertFalse((self.build / "data.js").exists())
        result = bi.publish(self.root, install=True)
        self.assertEqual(result["viewer"]["state"], "current")
        self.git("add", "-f", "build/data.js")
        with self.assertRaises(bi.Refusal):
            bi.publish(self.root)

    def test_existing_viewer_requires_explicit_backup_and_migration(self):
        self.ignore.write_bytes(b"/other\r\n/build/\r\n# retain\r\n")
        self.assertEqual(bi.publish(self.root)["viewer"]["state"], "missing")
        self.page.write_bytes(b"manual")
        self.assertEqual(bi.publish(self.root)["viewer"]["state"], "different")
        with self.assertRaises(bi.Refusal):
            bi.publish(self.root, install=True)
        self.assertEqual(self.page.read_bytes(), b"manual")
        result = bi.publish(self.root, replace=True)
        backup = result["installation"]["backup"]
        self.assertEqual((self.root / backup).read_bytes(), b"manual")
        self.assertEqual(self.git("check-ignore", "--", backup), backup)
        self.assertEqual(self.ignore.read_bytes(), b"/other\r\n/build/*\r\n!/build/index.html\r\n# retain\r\n")
        self.assertEqual(self.page.read_bytes(), bi.viewer_template())
        self.assertEqual(result["viewer"]["state"], "current")
        self.assertFalse(bi.publish(self.root, replace=True)["changed"])
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")

    def test_conflicting_custom_rules_leave_all_old_files_intact(self):
        self.build.mkdir()
        rules = b"/build/\n!/build/data.js\n"
        self.ignore.write_bytes(rules)
        self.page.write_bytes(b"manual")
        with self.assertRaises(bi.Refusal):
            bi.publish(self.root, replace=True)
        self.assertEqual(self.ignore.read_bytes(), rules)
        self.assertEqual(self.page.read_bytes(), b"manual")
        self.assertEqual(list(self.build.iterdir()), [self.page])

    def test_no_side_effect_on_manual_data_or_custom_viewer(self):
        bi.publish(self.root, install=True)
        self.page.write_bytes(b"manual")
        index = self.build / "index.json"
        js = self.build / "data.js"
        saved = {p: p.read_bytes() for p in (index, js)}
        self.commit()
        for path, other in ((index, js), (js, index)):
            for raw in (saved[path] + b" ", b"other", saved[path].replace(b"entries", b"edit")):
                path.write_bytes(raw)
                self.assertEqual(bi.viewer_status(self.root)["data_state"], "invalid")
                with self.assertRaises((bi.Refusal, ValueError)):
                    bi.publish(self.root, replace=True)
                self.assertEqual(self.page.read_bytes(), b"manual")
                self.assertEqual(path.read_bytes(), raw)
                self.assertEqual(other.read_bytes(), saved[other])
            path.write_bytes(saved[path])

    def test_mixed_and_partially_missing_data_are_not_current(self):
        bi.publish(self.root, install=True)
        before = (self.build / "data.js").read_bytes()
        self.commit()
        self.assertEqual(bi.publish(self.root)["viewer"]["data_state"], "current")
        js = self.build / "data.js"
        js.write_bytes(before)
        result = bi.viewer_status(self.root)
        self.assertEqual((result["state"], result["data_state"]), ("current", "invalid"))
        self.assertIn("不匹配", result["message"])
        js.unlink()
        result = bi.viewer_status(self.root)
        self.assertEqual(result["data_state"], "missing")
        self.assertIn("build/data.js", result["message"])
        self.assertNotIn("--replace-viewer", result["message"])

    def test_upgrade_generated_machine_index(self):
        self.build.mkdir()
        (self.build / "index.json").write_bytes(bi.machine(dict(schema="thesis-build-index/1", entries=[])))
        self.assertTrue(bi.publish(self.root)["changed"])
        self.assertEqual(self.script()["schema"], bi.SCHEMA)

    def test_untrusted_or_incorrect_receipt(self):
        path = self.deliver(self.first)
        doc = json.loads(path.read_bytes())
        doc["outputs"]["../Private.docx"] = "0"*64
        path.write_text(json.dumps(doc), encoding="utf8")
        self.assertEqual(bi.publish(self.root)["deliveries"], 0)
        self.assertNotIn("Private", str(self.script()))
        doc["outputs"].pop("../Private.docx")
        doc["commit"] = "1"*40
        path.write_text(json.dumps(doc), encoding="utf8")
        self.assertEqual(bi.publish(self.root)["deliveries"], 0)


if __name__ == "__main__":
    unittest.main()
