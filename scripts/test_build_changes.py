"""Isolated immutable receipts, raw Git baselines and local archive checks."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import build_changes as changes
from private_export import Refusal, encode


def digest(content):
    return sha256(content).hexdigest()


class ChangeTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.commit="1"*40
        self.folder=self.root/"build"/self.commit[:12]
        self.folder.mkdir(parents=True)
        self.name="notes.md"
        self.doc=self.folder/self.name
        self.receipt=self.folder/"checkpoint.json"
        self.save(self.folder,self.commit,{self.name:b"base"})

    def save(self,folder,oid,contents):
        folder.mkdir(parents=True,exist_ok=True)
        for name,data in contents.items():
            (folder/name).write_bytes(data)
        payload=dict(schema="thesis-checkpoint/1",commit=oid,
                     outputs={name:digest(data) for name,data in contents.items()})
        (folder/"checkpoint.json").write_bytes(encode(payload))

    def cli(self,*args):
        out=StringIO()
        with redirect_stdout(out):
            code=changes.main(["--root",str(self.root),"--json",*args])
        self.assertEqual(code,0,out.getvalue())
        return json.loads(out.getvalue())

    def test_complete_build_separate_from_default(self):
        folder = self.root / "build" / "complete" / self.commit[:12]
        self.save(folder, self.commit, {"notes.md": b"extra"})
        self.assertEqual(changes.inspect_changes(self.root)["state"], "clean")
        (folder / "notes.md").write_bytes(b"modified")
        self.assertEqual(changes.inspect_changes(self.root)["changed"],
                         ["build/complete/" + self.commit[:12] + "/notes.md"])
        self.assertEqual(self.doc.read_bytes(), b"base")

    def test_legacy_pages_still_checked_without_rewriting_them(self):
        self.doc.unlink()
        self.save(self.folder,self.commit,{"chapters.html":b"old","review.html":b"old"})
        self.assertEqual(self.cli()["state"],"clean")
        changed=self.folder/"review.html"
        changed.write_bytes(b"changed")
        result=self.cli("--diff")
        self.assertEqual(result["changed"],[changed.relative_to(self.root).as_posix()])
        self.assertEqual(result["diffs"],{})
        self.assertEqual(changed.read_bytes(),b"changed")

    def test_access_time_is_not_an_edit(self):
        # A real read can reset atime again on Windows. Supply two stable stat
        # observations while fingerprint() still opens and hashes the actual file.
        from types import SimpleNamespace
        initial=self.doc.stat()
        fields={k:getattr(initial,k) for k in ("st_dev","st_ino","st_size","st_nlink",
                                                "st_mtime_ns","st_atime_ns","st_mode")}
        after=SimpleNamespace(**dict(fields,st_atime_ns=initial.st_atime_ns+10_000_000_000))
        with patch.object(changes,"ordinary",side_effect=[initial,after]):
            self.assertEqual(changes.fingerprint(self.doc),digest(b"base"))
        changed=SimpleNamespace(**dict(fields,st_mtime_ns=initial.st_mtime_ns+10_000_000_000))
        with patch.object(changes,"ordinary",side_effect=[initial,changed]):
            with self.assertRaises(Refusal):
                changes.fingerprint(self.doc)

    def test_multiple_versions_unknowns_locks_and_missing(self):
        extra="2"*40
        another=self.root/"build"/extra[:12]
        self.save(another,extra,{"foo.docx":b"content"})
        (self.folder/"~$open.docx").write_bytes(b"lock")
        (self.root/"build"/"index.html").write_bytes(b"local")
        self.assertEqual(self.cli()["state"],"clean")
        self.doc.write_bytes(b"edited")
        (another/"foo.docx").unlink()
        (another/"SecretFileName.pdf").write_bytes(b"private")
        result=self.cli()
        self.assertEqual(result["state"],"changed")
        self.assertEqual(result["changed"],[self.doc.relative_to(self.root).as_posix()])
        self.assertEqual(result["missing"],["build/"+extra[:12]+"/foo.docx"])
        self.assertEqual(result["unknown_count"],1)
        self.assertNotIn("SecretFileName",str(result))
        self.assertNotIn("edited",str(result))

    def test_preserve_is_independent_and_does_not_consume_changes(self):
        self.doc.write_bytes(b"user")
        first=self.cli("--preserve")
        second=self.cli("--preserve")
        self.assertNotEqual(first["backup"],second["backup"])
        for result in (first,second):
            folder=self.root/result["backup"]
            self.assertEqual(folder.parent,self.root/"build/feedback")
            entry=json.loads((folder/"manifest.json").read_bytes())["files"][result["changed"][0]]
            self.assertEqual((folder/entry["file"]).read_bytes(),b"user")
            self.assertEqual(entry["sha256"],digest(b"user"))
            self.assertEqual(entry["expected"],digest(b"base"))
        self.assertEqual(self.doc.read_bytes(),b"user")
        self.assertEqual(self.cli()["changed"],first["changed"])
        self.assertEqual(self.cli()["unverified"],[])

    def test_bad_receipt_rejects_traversal_and_profile_without_opening(self):
        original=changes.read
        for name in ("../escape.md","profile.json","../profile.json","nested/readme.md","a:b.md"):
            data=dict(schema="thesis-checkpoint/1",commit=self.commit,outputs={name:digest(b"value")})
            self.receipt.write_bytes(encode(data))
            with patch.object(changes,"read",wraps=original) as reads, patch.object(changes,"fingerprint") as fp:
                result=self.cli("--preserve")
                self.assertEqual(result["state"],"unverified")
                self.assertIsNone(result["backup"])
                self.assertEqual([x.args[0] for x in reads.call_args_list],[self.receipt])
                fp.assert_not_called()
        self.receipt.unlink()
        self.assertEqual(self.cli()["state"],"unverified")

    def test_refuses_hard_links_and_untrusted_destinations(self):
        (self.root/"alias").hardlink_to(self.doc)
        self.assertEqual(self.cli()["state"],"unverified")
        self.assertIsNone(self.cli("--preserve")["backup"])
        (self.root/"alias").unlink()
        self.doc.write_bytes(b"edited")
        (self.root/"build/feedback").write_bytes(b"occupied")
        with self.assertRaises(Refusal):
            changes.report(self.root,backup=True)
        self.assertEqual((self.root/"build/feedback").read_bytes(),b"occupied")

    def test_reading_copy_and_receipt_integrity(self):
        self.doc.unlink()
        self.save(self.folder,self.commit,{"draft.docx":b"original"})
        folder=self.folder/"reading"/"front"
        folder.mkdir(parents=True)
        name="draft-front.docx"
        item=folder/name
        item.write_bytes(b"front")
        data=dict(schema="thesis-reading/1",name="front",commit=self.commit,source="draft.docx",
                  source_sha256=digest(b"original"),file=name,sha256=digest(b"front"),
                  exclude=["chapters"],audit=dict(ok=True,excluded=["chapters"],automatic=["directories"],
                                                  warning_count=0,warnings=[]))
        data["receipt_sha256"]=digest(encode(data))
        receipt=folder/"reading.json"
        receipt.write_bytes(encode(data))
        self.assertEqual(self.cli()["state"],"clean")
        item.write_bytes(b"changed")
        self.assertEqual(self.cli()["changed"],[item.relative_to(self.root).as_posix()])
        item.unlink()
        self.assertEqual(self.cli()["missing"],[item.relative_to(self.root).as_posix()])
        receipt.write_bytes(b"bad")
        self.assertEqual(self.cli()["state"],"unverified")

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_scope_and_legacy_diff_do_not_share_the_wrong_baseline(self):
        from checkpoint import checkpoint
        from project import starter
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_AUTHOR_NAME="Synthetic", GIT_COMMITTER_NAME="Synthetic",
                   GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
        for name, content in starter("academic").items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        import word_config as wc
        settings = self.root / "word_config.json"
        config = wc.load(settings)
        config["sections"]["symbols"] = "自定符号表"
        settings.write_bytes(encode(config))
        symbols = self.root / "source/frontmatter/symbols.md"
        symbols.write_bytes(symbols.read_bytes().replace("主要符号表".encode(), "自定符号表".encode()))
        source = self.root / "manifest.json"
        data = json.loads(source.read_bytes())
        data["outline"] = {"front":[{"heading":"# 自定符号表", "summary":"省略项"}]}
        source.write_bytes(encode(data))
        def git(*args):
            subprocess.run(["git", *args], cwd=self.root, env=env, check=True, capture_output=True)
        git("init", "-q", "--template=")
        git("add", ".")
        git("commit", "-qm", "synthetic")
        daily, full = [self.root / checkpoint(self.root, True, complete=flag)["directory"] for flag in (False, True)]
        self.assertNotIn("自定符号表", (daily / "outline.md").read_text("utf8"))
        self.assertIn("自定符号表", (full / "outline.md").read_text("utf8"))
        settings.write_bytes(b"uncommitted")
        for folder in (daily, full):
            self.assertFalse((folder / "notes.md").exists())
            file = folder / "outline.md"
            file.write_bytes(file.read_bytes() + b"\nmanual\n")
        changed = self.cli("--diff")
        self.assertEqual(len(changed["diffs"]), 2, changed)
        self.assertFalse(changed["warnings"])
        # Prior daily receipts had a shortened draft and full editorial reports.
        file = daily / "checkpoint.json"
        old = json.loads(file.read_bytes())
        old.pop("editorial_scope")
        original = changes.regenerate(self.root, old["commit"], complete=True)
        for name, data in original.items():
            old["outputs"][name] = digest(data)
            (daily / name).write_bytes(data + b"legacy edit\n")
        file.write_bytes(encode(old))
        legacy = self.cli("--diff")
        self.assertEqual(len(legacy["diffs"]), 3, legacy)
        self.assertFalse(legacy["warnings"])

    @unittest.skipUnless(shutil.which("git"),"Git required")
    def test_diff_uses_original_git_objects_not_staged_or_worktree(self):
        from overview import outline
        from section_notes import collect, legacy_markdown
        env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_AUTHOR_NAME="Synthetic",GIT_COMMITTER_NAME="Synthetic",
                   GIT_AUTHOR_EMAIL="test@example.invalid",GIT_COMMITTER_EMAIL="test@example.invalid")
        def git(*args):
            return subprocess.run(["git",*args],cwd=self.root,env=env,check=True,capture_output=True).stdout.decode().strip()
        git("init","-q")
        chapter=self.root/"chapters/ch01.md"
        chapter.parent.mkdir()
        chapter.write_bytes("# 第一章 试验\n<!-- overview: 原始概述 -->\n".encode())
        manifest=self.root/"manifest.json"
        manifest.write_bytes(encode(dict(body=[dict(kind="chapter",file="chapters/ch01.md")])))
        git("add","manifest.json","chapters")
        git("commit","-qm","snapshot")
        oid=git("rev-parse","HEAD")
        folder=self.root/"build"/oid[:12]
        contents={"notes.md":legacy_markdown(collect(self.root)),"outline.md":outline(manifest).encode()}
        self.save(folder,oid,contents)
        for name,data in contents.items():
            (folder/name).write_bytes(data.replace("原始概述".encode(),"修改说明".encode()))
        chapter.write_text("changed source","utf8")
        git("add","chapters")
        git("commit","-qm","later")
        chapter.write_text("staged","utf8")
        git("add","chapters")
        chapter.write_text("unstaged","utf8")
        result=self.cli("--diff","--preserve")
        self.assertEqual(len(result["diffs"]),2,result)
        for delta in result["diffs"].values():
            self.assertIn("原始概述",delta)
            self.assertIn("修改说明",delta)
            self.assertNotIn("staged",delta)
        self.assertEqual(chapter.read_text("utf8"),"unstaged")
        with patch.object(changes,"regenerate",return_value={"notes.md":b"wrong","outline.md":b"wrong"}):
            result=self.cli("--diff")
            self.assertFalse(result["diffs"])
            self.assertTrue(result["warnings"])


if __name__=="__main__":
    unittest.main()
