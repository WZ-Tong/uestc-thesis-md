"""Synthetic draft, annotation and archive tests. No profile, remote or Word access."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import working_notes as wn


STARTER = Path(__file__).resolve().parents[1]/"assets/starter"


class WorkingNotesTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()/"work"
        shutil.copytree(STARTER,self.root,ignore=shutil.ignore_patterns("build","source"))
        self.manifest = self.root/wn.MANIFEST
        self.src = self.root/"chapters/ch01.md"
        self.overview = self.root/wn.OVERVIEW
        self.feedback = self.root/wn.FEEDBACK
        self.base = self.root/wn.BASE
        self.receipt = self.root/wn.RECEIPT

    def cli(self, action, *args, status=0):
        out = StringIO()
        with redirect_stdout(out):
            result = wn.main([action,"--root",str(self.root),"--json",*args])
        self.assertEqual(result,status,out.getvalue())
        return json.loads(out.getvalue())

    def edit(self, note="意见甲"):
        self.cli("refresh")
        old = self.overview.read_text("utf8")
        text = old.replace("**批注**","**批注**　"+note,1)
        self.overview.write_text(text,"utf8")
        return self.overview.read_bytes()

    def test_empty_and_initial_overview(self):
        self.assertEqual(self.cli("status")["state"],"missing")
        self.assertFalse(self.overview.exists())
        result = self.cli("refresh")
        self.assertTrue(result["refreshed"])
        self.assertEqual(result["state"],"current")
        self.assertFalse(self.cli("refresh")["refreshed"])
        self.assertEqual(self.overview.read_bytes(),self.base.read_bytes())
        self.assertEqual(wn.decode(self.receipt.read_bytes())["sha256"],wn.digest(self.base.read_bytes()))
        text = self.overview.read_text("utf8")
        self.assertIn("../chapters/ch01.md#L1",text)
        self.assertIn("对照样品记录",text)
        self.assertIn("样品编号",text)
        self.assertEqual(text.count("**批注**"),4)
        self.assertNotIn("本文采用顺序编码制",text)

    def test_source_tree_manifest_and_snapshot_privacy(self):
        doc = wn.decode(self.manifest.read_bytes())
        folder = self.root/"source"
        folder.mkdir()
        for name in ("chapters","appendices"):
            (self.root/name).rename(folder/name)
        for row in doc["body"]:
            if row["kind"] in ("chapter","appendix"):
                row["file"] = "source/"+row["file"]
        doc["outline"] = dict(change="变化",front=[dict(heading="# 开头",summary="开篇说明",plan=["复核"])],
                              back=[dict(heading="# 参考资料",summary="随后说明")],
                              end=[dict(heading="## 成果",summary="末尾说明")])
        self.manifest.write_bytes(wn.encode(doc))
        source = folder/"chapters/ch01.md"
        source.write_text(source.read_text("utf8").replace("介绍样品编号","结合图{样品编号位置}介绍样品编号"),"utf8")
        self.edit("手写内容不进入归档版")
        self.cli("capture")
        original = wn.read
        def guard(path, **kwargs):
            self.assertTrue(path==self.manifest or path.parent.name in ("chapters","appendices"))
            return original(path,**kwargs)
        with patch.object(wn,"read",guard):
            docs = wn.documents(self.root)
        rendered = docs["notes.md"].decode()
        data = wn.decode(docs["notes.json"])
        self.assertNotIn("手写内容",rendered+str(data))
        self.assertIn("结合图1-1",rendered)
        self.assertIn("../../source/chapters/ch01.md#L1",rendered)
        self.assertIn("(chapters/ch01.md#L1)",self.overview.read_text("utf8"))
        self.assertEqual([row["kind"] for row in data["sections"]],
                         ["front","chapter","chapter","back","appendix","appendix","end"])
        self.assertEqual(data["sections"][0]["plan"],["复核"])
        self.assertIn("对照样品记录",data["sections"][2]["plan"][0])

    def test_capture_untouched_and_archive(self):
        original = self.src.read_bytes()
        edits = self.edit()
        before = self.base.read_bytes()
        self.assertEqual(self.cli("refresh")["state"],"edited")
        self.assertEqual(self.overview.read_bytes(),edits)
        self.assertEqual(self.cli("capture")["state"],"pending")
        pending = self.feedback.read_bytes()
        for token in ("修改前","修改后","第一章","意见甲"):
            self.assertIn(token,pending.decode())
        self.assertNotIn("对照样品记录",pending.decode())
        self.assertEqual(self.overview.read_bytes(),edits)
        self.cli("capture",status=1)
        self.assertEqual(self.feedback.read_bytes(),pending)
        with self.assertRaises(wn.Refusal):
            wn.archive(self.root)
        self.assertFalse(self.cli("refresh")["refreshed"])
        archived = self.root/self.cli("archive","--confirm-handled")["archived"]
        for path,data in ((self.overview,edits),(self.base,before),(self.feedback,pending)):
            self.assertEqual((archived/path.name).read_bytes(),data)
        self.assertFalse(self.feedback.exists())
        self.assertEqual(self.src.read_bytes(),original)
        self.assertEqual(self.overview.read_bytes(),before)
        self.assertEqual(wn.state(self.root)["state"],"current")

    def test_unverified_never_overwrites(self):
        edits = self.edit()
        self.base.write_bytes(edits)
        self.assertEqual(self.cli("status")["state"],"unverified")
        self.cli("capture",status=1)
        self.assertFalse(self.cli("refresh")["refreshed"])
        self.receipt.unlink()
        self.base.unlink()
        self.assertEqual(self.cli("status")["state"],"unverified")
        self.assertFalse(self.cli("refresh")["refreshed"])
        self.assertEqual(self.overview.read_bytes(),edits)
        self.assertFalse(self.feedback.exists())
        result = wn.archive(self.root,confirm_handled=True)
        self.assertEqual((self.root/result["archived"]/self.overview.name).read_bytes(),edits)

    def test_stamps_are_read_only_and_refresh_safe(self):
        self.cli("refresh")
        self.src.write_bytes(self.src.read_bytes().replace("介绍样品".encode(),"本次更新样品".encode()))
        original = wn.read
        def guard(path,**kwargs):
            self.assertIn(path,(self.overview,self.base,self.feedback,self.receipt))
            return original(path,**kwargs)
        with patch.object(wn,"read",guard):
            self.assertTrue(wn.state(self.root)["source_changed"])
        self.assertTrue(wn.refresh(self.root)["refreshed"])
        self.assertIn("本次更新样品",self.overview.read_text("utf8"))
        edited = self.edit()
        self.src.write_bytes(self.src.read_bytes()+b"\n")
        result = wn.refresh(self.root)
        self.assertTrue(result["source_changed"])
        self.assertEqual(result["state"],"edited")
        self.assertEqual(self.overview.read_bytes(),edited)

    def test_unsafe_paths_refused(self):
        data = wn.decode(self.manifest.read_bytes())
        next(row for row in data["body"] if row["kind"]=="chapter")["file"]="backmatter/achievements.md"
        self.manifest.write_bytes(wn.encode(data))
        with self.assertRaises(wn.Refusal):
            wn.documents(self.root)
        self.assertFalse(self.overview.exists())
        self.overview.parent.mkdir()
        self.overview.hardlink_to(self.src)
        self.assertEqual(wn.refresh(self.root)["state"],"invalid")

    def test_changed_while_collecting(self):
        wn.refresh(self.root)
        original = wn.collect
        def concurrent(root):
            result = original(root)
            self.overview.write_bytes(b"editor")
            return result
        with patch.object(wn,"collect",concurrent),self.assertRaises(wn.Refusal):
            wn.refresh(self.root)
        self.assertEqual(self.overview.read_bytes(),b"editor")


if __name__=="__main__":
    unittest.main()
