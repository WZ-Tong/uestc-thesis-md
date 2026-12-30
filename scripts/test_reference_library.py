"""Synthetic metadata, native note XML and public fixtures only. No network or profiles."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import word_config as wc
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from test_edition_fixture import enable_dual_editions
from unittest.mock import patch
from xml.etree import ElementTree as ET

import assemble_md
import chapter_stats
import check_skill
from check_project import Check
from private_export import collect, encode, Refusal
from reference_library import inspect, items, migrate, rename, validate
from word_notes import Notes


STARTER = Path(__file__).resolve().parents[1]/"assets/starter"


def xml(draft, cfg):
    notes = Notes(draft, cfg)
    body = ET.Element("body")
    for group in notes.groups:
        notes.cite(ET.SubElement(body,"p"), group)
    return ET.tostring(body), notes.xml()


class LibraryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()/"demo"
        shutil.copytree(STARTER,self.root)
        self.manifest = self.root/"manifest.json"
        self.source = json.loads(self.manifest.read_bytes())
        self.cfg = wc.load(self.root / self.source["config"])
        self.path = self.root/self.source["references_library"]
        self.data = json.loads(self.path.read_bytes())
        self.main = self.root/"chapters/ch01.md"
        self.appendix = self.root/"appendices/appendix_b.md"
        self.refs = self.root/"backmatter/references.md"
        self.draft = self.root/self.cfg["paths"]["draft"]

    def build(self, **kwargs):
        with redirect_stdout(StringIO()) as out:
            assemble_md.assemble(self.manifest,None,False,**kwargs)
        return json.loads(out.getvalue())

    def fixture(self):
        self.data.update(scope="公开示例",status="草稿")
        self.data["records"].update(second={"citation":"乙. 第二项。", "status":"已核"},
                                    unused={"citation":"丙. 仅留在库中。"},
                                    extra={"citation":"丁. 只在含附录版出现。"})
        self.path.write_bytes(encode(self.data))
        text = self.main.read_text("utf8")
        text = text.replace("[^ref-uestc-thesis]","[^ref-second][^ref-uestc-thesis]。再引[^ref-second]")
        self.main.write_text(text+"\n<!-- appendix-only -->限定[^ref-extra]。<!-- /appendix-only -->\n","utf8")

    def test_first_use_edition_projection_and_uncited(self):
        self.source = enable_dual_editions(self.manifest)
        self.fixture()
        self.assertEqual(inspect(self.manifest)["unused"],["ref-unused"])
        for edition in ("full","no_appendix"):
            report = self.build(edition=edition)
            mapping = {"ref-second":1,"ref-uestc-thesis":2}
            if edition=="full":
                mapping["ref-extra"] = 3
            self.assertEqual(report["citation_number_by_label"],mapping)
            draft = self.root/self.source["editions"][edition].get("draft",self.draft)
            text = draft.read_text("utf8")
            self.assertNotIn("仅留在库中",text)
            notes = Notes(text,self.cfg)
            self.assertEqual(notes.mapping,mapping)
            self.assertIn(b"NOTEREF",xml(text,self.cfg)[0])
        self.assertTrue(Check(self.manifest).result(False)["ok"])

    def test_native_citation_navigation(self):
        from audit_word import W, native_citations, fields
        from reading_copy import freeze, prune_notes
        from copy import deepcopy
        draft = ("# 第一章 测试\n甲[^ref-a]乙[^ref-b]丙[^ref-c]再引[^ref-b]并引[^ref-a][^ref-b][^ref-c]\n"
                 "# 参考文献\n[^ref-a]: 甲\n[^ref-b]: 乙\n[^ref-c]: 丙\n")
        body = ET.Element(W+'body')
        notes = Notes(draft,self.cfg)
        for group in notes.groups:
            notes.cite(ET.SubElement(body,W+'p'),group)
        end = ET.fromstring(notes.xml())
        codes = list(fields(body))
        self.assertEqual([v for c,v in codes],['2','1','3'])
        self.assertTrue(native_citations(body,end,[1,2,3],codes))
        self.assertEqual(len(list(end.iter(W+'endnoteRef'))),3)
        self.assertFalse(list(body.iter(W+'hyperlink')))
        self.assertFalse(list(end.iter(W+'hyperlink')))
        self.assertFalse(list(end.iter(W+'bookmarkStart')))
        self.assertTrue(all(r'\h' in c.split() for c,_ in codes))
        for which in ('first','repeat','note'):
            bad,notes_copy=deepcopy(body),deepcopy(end)
            p={'first':bad[0],'repeat':bad[3],'note':notes_copy[2][0]}[which]
            start,stop={'first':(2,3),'repeat':(1,6),'note':(2,3)}[which]
            link=ET.Element(W+'hyperlink',{W+'anchor':'Extra'})
            link.extend(p[start:stop])
            p[start:stop]=[link]
            self.assertFalse(native_citations(bad,notes_copy,[1,2,3],codes),which)
        bad=deepcopy(body)
        next(bad.iter(W+'bookmarkStart')).set(W+'name','_RefNote3')
        self.assertFalse(native_citations(bad,end,[1,2,3],codes))
        bad=deepcopy(body)
        ins=next(bad.iter(W+'instrText'))
        ins.text=ins.text.replace('_RefNote2','_RefNote1')
        self.assertFalse(native_citations(bad,end,[1,2,3],list(fields(bad))))
        frozen=deepcopy(end)
        prune_notes(body,frozen,'endnote')
        self.assertEqual(len(list(frozen.iter(W+'endnoteRef'))),3)
        for omit in (True,False):
            copy = deepcopy(body)
            self.assertEqual(freeze(copy,omit),(3,0))
            self.assertFalse(list(copy.iter(W+'hyperlink')))
            self.assertEqual(len(list(copy.iter(W+'endnoteReference'))),0 if omit else 3)
            self.assertEqual(''.join(t.text for t in copy[-1].iter(W+'t')),'[1-3]')

    def test_stub_warning_endnotes_and_upgrade(self):
        self.fixture()
        rows = self.data["records"]
        rows["second"] = dict(status="stub", title="阶段报告")
        rows["unused"] = dict(status="stub", title="未引草稿")
        self.path.write_bytes(encode(self.data))
        notes = inspect(self.manifest,True)
        self.assertEqual((notes["missing"],notes["attachments"]),([],0))
        self.assertEqual(len(notes["reference_warnings"]),1)
        self.assertIn("ref-second",notes["reference_warnings"][0])
        self.assertIn("待核占位",inspect(self.manifest,markdown=True))
        report = self.build()
        self.assertEqual(report["reference_warnings"],notes["reference_warnings"])
        text = self.draft.read_text("utf8")
        self.assertNotIn("未引草稿",text)
        body, endnotes = xml(text,self.cfg)
        self.assertIn(b"NOTEREF",body)
        self.assertEqual(endnotes.decode().count("【待核文献】阶段报告（题录待补）"),1)
        result = Check(self.manifest).result(False)
        self.assertTrue(result["ok"],result)
        issues = [issue for issue in result["issues"] if issue["code"]=="reference-stub"]
        self.assertEqual(len(issues),1)
        self.assertEqual((issues[0]["level"],issues[0]["file"]),("warning","chapters/ch01.md"))
        self.assertFalse(Check(self.manifest).result(True)["ok"])
        rows["second"] = dict(citation="已补齐的公开示例题录。")
        self.path.write_bytes(encode(self.data))
        self.assertFalse(inspect(self.manifest)["reference_warnings"])
        self.assertNotIn("reference_warnings",self.build())
        self.assertNotIn("待核文献",self.draft.read_text("utf8"))

    def test_only_cited_edition_reports_stub(self):
        self.source = enable_dual_editions(self.manifest)
        self.fixture()
        self.data["records"]["extra"] = dict(status="stub",title="仅含附录版使用")
        self.path.write_bytes(encode(self.data))
        self.assertIn("ref-extra",self.build(edition="full")["reference_warnings"][0])
        self.assertNotIn("reference_warnings",self.build(edition="no_appendix"))

    def test_stub_must_be_explicit_and_cannot_mix_citation_fields(self):
        for row in (dict(title="标题"),dict(status="stub"),dict(status="stub",title=""),
                    dict(status="stub",title="题名",citation="伪题录"),
                    dict(status="stub",title="题名",year=2025),
                    dict(status="stub",title="其他[^ref-second]"),
                    dict(status="stub",title="断行\n注入")):
            with self.subTest(row=row),self.assertRaises(ValueError):
                validate({"records":{"demo":row}},self.root)

    def test_metadata_and_file_checks_are_distinct(self):
        self.fixture()
        item = self.data["records"]["second"]
        content = b"plain text attachment"
        item["attachments"] = [dict(path="record.txt",sha256=sha256(content).hexdigest(),
                                    url="https://example.org/record")]
        self.path.write_bytes(encode(self.data))
        self.assertEqual(inspect(self.manifest,True)["missing"][0]["key"],"second")
        self.assertEqual(inspect(self.manifest,True)["reference_warnings"],[])
        path = self.path.parent/"record.txt"
        path.write_bytes(content)
        self.assertEqual(inspect(self.manifest,True)["verified"],1)
        path.write_bytes(b"changed")
        self.assertEqual(inspect(self.manifest)["verified"],0)
        with self.assertRaisesRegex(ValueError,"SHA-256"):
            inspect(self.manifest,True)
        files = collect(self.root,self.source,self.cfg,None)
        self.assertEqual(files[Path("references/metadata.json")],self.path.read_bytes())
        self.assertNotIn(Path("references/record.txt"), files)
        self.build()

    def test_markdown_index_and_optional_attachment_checks(self):
        self.fixture()
        row = self.data["records"]["second"]
        row.update(verification="public_document", scope="首页", url="https://example.org/source",
                   attachments=[dict(path="a (1).txt",sha256="0"*64,version="v1")])
        self.path.write_bytes(encode(self.data))
        md = inspect(self.manifest,markdown=True)
        self.assertIn("[1] \x60[^ref-second]\x60",md)
        self.assertIn("[原始链接](https://example.org/source)",md)
        self.assertIn("(a%20%281%29.txt)",md)
        self.assertIn("公开文档",md)
        self.assertIn("未验指纹",md)
        self.assertNotIn("SHA-256 相符",md)
        self.assertIn("本机缺失",inspect(self.manifest,True,markdown=True))
        self.assertIn("[^ref-unused]",md.split("## 尚未引用")[1])

    def test_forbid_ambiguous_records_and_unsafe_paths(self):
        for extra in ({"citation":" "},{"citation":"多\n行"},{"citation":"文献", "url":"file:///a"},
                      {"citation":"文献", "attachments":[dict(path="file",sha256="bad")]},
                      {"citation":"文献", "attachments":[dict(path="../record",sha256="0"*64)]},
                      {"citation":"文献", "attachments":[dict(path="profile.json",sha256="0"*64)]}):
            with self.subTest(extra=extra),self.assertRaises((ValueError,Refusal)):
                validate({"records":{"demo":extra}},self.root)
        for keys in (["Foo","foo"],["42"],["bad key"]):
            with self.assertRaises(ValueError):
                validate({"records":{key:{"citation":key} for key in keys}},self.root)
        self.path.write_bytes(b'{"records":{"a":{},"a":{}}}')
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(Check(self.manifest).result(False)["ok"])

    def test_missing_and_duplicate_rejected_before_writes(self):
        old = self.main.read_bytes()
        for line in ("\n缺键[^ref-missing]。","\n重复[^ref-uestc-thesis][^ref-uestc-thesis]。",
                     "\n格式不符[^ref-no spaces]。"):
            self.main.write_bytes(old+line.encode("utf8"))
            with self.assertRaises(ValueError):
                self.build()
            self.assertFalse(self.draft.exists())
        self.main.write_bytes(old)
        self.refs.write_text("# 参考文献\n[1] 手写副本\n","utf8")
        with self.assertRaisesRegex(ValueError,"只保留"):
            self.build()

    def legacy(self):
        self.source.pop("references_library")
        self.manifest.write_bytes(encode(self.source))
        self.path.unlink()
        for p in (self.main,self.appendix):
            p.write_bytes(p.read_bytes().replace(b"ref-uestc-thesis",b"ref-01"))
        self.refs.write_text("# 参考文献\n\n[1] Smith. Example. 2021.\n\n[2] Li. Extra. 2022.\n","utf8")
        self.main.write_text(self.main.read_text("utf8")+"\n复引[^ref-01]。\n","utf8")
        self.build(preview="sync")

    def test_migration_retains_notes_and_prose(self):
        self.legacy()
        self.build()
        before = xml(self.draft.read_text("utf8"),self.cfg)
        stats = chapter_stats.report(self.manifest)
        preview = migrate(self.manifest)
        self.assertEqual(preview["unused"],["ref-Li2022"])
        self.assertFalse(self.path.exists())
        result = migrate(self.manifest,write=True)
        self.assertEqual(result["keys"],preview["keys"])
        self.build(preview="check")
        self.build()
        self.assertEqual(before,xml(self.draft.read_text("utf8"),self.cfg))
        self.assertIn("[^ref-Smith2021]:",self.main.read_text("utf8"))
        self.assertEqual(self.refs.read_text("utf8"),"# 参考文献\n")
        self.assertEqual(stats["summary"],chapter_stats.report(self.manifest)["summary"])
        self.assertTrue(Check(self.manifest).result(False)["ok"])

    def test_metadata_must_match_and_rollback(self):
        self.legacy()
        keys = self.root/"keys.json"
        keys.write_bytes(encode({"ref-01":"smith","ref-02":"li"}))
        extra = self.root/"reviewed.json"
        data = {"records":{"smith":{"citation":"Smith. Example. 2021."},"li":{"citation":"wrong"}}}
        extra.write_bytes(encode(data))
        with self.assertRaisesRegex(ValueError,"核对"):
            migrate(self.manifest,keys=keys,metadata=extra,write=True)
        data["records"]["li"]["citation"] = "Li. Extra. 2022."
        extra.write_bytes(encode(data))
        before = {p:p.read_bytes() for p in (self.main,self.appendix,self.refs,self.manifest)}
        with patch("migrate_labels.replace_file",side_effect=OSError("synthetic")),self.assertRaises(OSError):
            migrate(self.manifest,keys=keys,metadata=extra,write=True)
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        self.assertFalse(self.path.exists())
        migrate(self.manifest,keys=keys,metadata=extra,write=True)
        self.assertEqual(json.loads(self.path.read_bytes()),data)

    def files(self, names=("原件 A.txt", "edition.htm")):
        self.fixture()
        folder = self.path.parent
        attachments = self.data["records"]["second"]["attachments"] = []
        for name in names:
            payload = ("synthetic " + name).encode()
            (folder / name).write_bytes(payload)
            attachments.append(dict(path=name, sha256=sha256(payload).hexdigest(),
                                    version="author", url="https://example.org/item"))
        self.path.write_bytes(encode(self.data))
        return folder

    def test_rename_preserves_originals_and_rechecks(self):
        folder = self.files()
        original = self.path.read_bytes()
        preview = rename(self.manifest)
        self.assertEqual(preview["verified"],2)
        self.assertEqual(preview["changes"][0]["target"],"second.txt")
        self.assertFalse((folder / "second.txt").exists())
        self.assertEqual(original,self.path.read_bytes())
        result = rename(self.manifest,write=True)
        self.assertEqual(result["changes"],preview["changes"])
        self.assertFalse(result["warnings"])
        backup = self.root / result["backup"]
        self.assertEqual(backup.parent, self.root / "build/references")
        self.assertEqual(original,(backup / "metadata.json").read_bytes())
        for pair in result["changes"]:
            self.assertEqual((self.path.parent / pair["target"]).read_bytes(),
                             (backup / pair["source"]).read_bytes())
            self.assertFalse((self.path.parent / pair["source"]).exists())
        self.assertTrue((folder / "second-2.htm").exists())
        self.assertEqual(inspect(self.manifest,True)["verified"],2)
        self.assertEqual(rename(self.manifest,write=True)["changes"],[])
        row = json.loads(self.path.read_bytes())["records"]["second"]
        self.assertEqual(row["attachments"][1]["version"],"author")

    def test_rename_blocks_missing_corrupt_and_occupied(self):
        folder = self.files()
        original = self.path.read_bytes()
        old = folder / "edition.htm"
        data = old.read_bytes()
        old.unlink()
        self.assertEqual(len(rename(self.manifest)["missing"]),1)
        with self.assertRaisesRegex(ValueError,"缺少"):
            rename(self.manifest,write=True)
        old.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"SHA-256"):
            rename(self.manifest,write=True)
        old.write_bytes(data)
        (folder / "SECOND-2.htm").write_bytes(b"occupied")
        with self.assertRaisesRegex(ValueError,"已存在"):
            rename(self.manifest,write=True)
        self.assertEqual(original,self.path.read_bytes())
        self.assertEqual((folder / "SECOND-2.htm").read_bytes(),b"occupied")
        self.assertFalse((folder / "second.txt").exists())
        self.assertFalse((self.root / "build/references").exists())

    def test_rename_rejects_shared_path_ambiguous_targets_and_unsafe_paths(self):
        self.files()
        rows = self.data["records"]
        shared = rows["second"]["attachments"][0]
        rows["unused"]["attachments"] = [shared]
        self.path.write_bytes(encode(self.data))
        with self.assertRaisesRegex(ValueError,"重复"):
            rename(self.manifest,write=True)
        rows["second-2"] = rows.pop("unused")
        for path in ("different.htm",".hidden.pdf","files/sample.txt",
                     "README.md","Metadata.JSON","catalog.md",
                     "files/../../bad.pdf","files/CON.pdf","files/profile.json"):
            with self.subTest(path=path):
                rows["second-2"]["attachments"] = [dict(shared,path=path)]
                self.path.write_bytes(encode(self.data))
                with self.assertRaises((ValueError,Refusal)):
                    rename(self.manifest,write=True)

    def test_reserved_destinations_and_invalid_build_directory(self):
        self.files(("original.md",))
        rows = self.data["records"]
        rows["README"] = rows.pop("second")
        self.path.write_bytes(encode(self.data))
        with self.assertRaisesRegex(ValueError,"避开"):
            rename(self.manifest,write=True)
        rows["second"] = rows.pop("README")
        self.path.write_bytes(encode(self.data))
        build = self.root / "build"
        build.write_bytes(b"occupied")
        for action in (rename,items):
            with self.assertRaisesRegex(ValueError,"本机目录"):
                action(self.manifest,write=True)
        self.assertEqual(build.read_bytes(),b"occupied")

    def test_rename_refuses_hardlinks(self):
        folder = self.files()
        (folder / "alias").hardlink_to(folder / "edition.htm")
        with self.assertRaisesRegex(ValueError,"普通"):
            rename(self.manifest,write=True)
        self.assertFalse((folder / "second.txt").exists())

    def test_rename_failure_leaves_active_set_untouched(self):
        folder = self.files()
        original = self.path.read_bytes()
        before = {p:p.read_bytes() for p in folder.iterdir()}
        with patch("migrate_labels.replace_file",side_effect=OSError("synthetic")),self.assertRaises(OSError):
            rename(self.manifest,write=True)
        self.assertEqual(original,self.path.read_bytes())
        self.assertEqual(before,{p:p.read_bytes() for p in folder.iterdir() if p.is_file()})
        self.assertEqual(rename(self.manifest,write=True)["verified"],2)

    def test_items_snapshot_has_one_authority(self):
        folder = self.files()
        (folder / "edition.htm").unlink()
        preview = items(self.manifest)
        target = self.root / preview["directory"]
        self.assertEqual(target.parent,self.root / "build/references/items")
        self.assertFalse(target.exists())
        items(self.manifest,write=True)
        self.assertEqual(len(list(target.glob("*.json"))),len(self.data["records"]))
        second = target / "second.json"
        saved = json.loads(second.read_bytes())
        self.assertEqual(saved["metadata_sha256"],sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual(saved["record"],self.data["records"]["second"])
        self.assertEqual(items(self.manifest,write=True)["directory"],preview["directory"])
        second.write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError,"不覆盖"):
            items(self.manifest,write=True)
        self.assertEqual(second.read_bytes(),b"edited")
        self.data["records"]["second"]["scope"] = "new"
        self.path.write_bytes(encode(self.data))
        self.assertNotEqual(items(self.manifest,write=True)["directory"],preview["directory"])
        self.assertEqual(second.read_bytes(),b"edited")


    def test_distribution_check_includes_nested_metadata(self):
        path = Path("assets/starter/references/metadata.json")
        target = self.root/path
        target.parent.mkdir(parents=True)
        target.write_bytes(b"\xff")
        issues = check_skill.check(self.root)["errors"]
        self.assertIn(path.as_posix(),[e["file"] for e in issues if e["code"]=="io"])


if __name__ == "__main__":
    unittest.main()
