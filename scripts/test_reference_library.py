"""Synthetic metadata, native note XML and public fixtures only. No network or profiles."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import assemble_md
import chapter_stats
import check_skill
from check_project import Check
from private_export import collect, encode, Refusal
from reference_library import inspect, migrate, validate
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
        self.cfg = json.loads((self.root/self.source["config"]).read_bytes())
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

    def test_metadata_and_file_checks_are_distinct(self):
        self.fixture()
        item = self.data["records"]["second"]
        content = b"plain text attachment"
        item["attachments"] = [dict(path="files/record.txt",sha256=sha256(content).hexdigest(),
                                    url="https://example.org/record")]
        self.path.write_bytes(encode(self.data))
        self.assertEqual(inspect(self.manifest,True)["missing"][0]["key"],"second")
        path = self.path.parent/"files/record.txt"
        path.parent.mkdir()
        path.write_bytes(content)
        self.assertEqual(inspect(self.manifest,True)["verified"],1)
        path.write_bytes(b"changed")
        self.assertEqual(inspect(self.manifest)["verified"],0)
        with self.assertRaisesRegex(ValueError,"SHA-256"):
            inspect(self.manifest,True)
        files = collect(self.root,self.source,self.cfg,None)
        self.assertEqual(files[Path("library/metadata.json")],self.path.read_bytes())
        self.assertNotIn(Path("library/files/record.txt"), files)
        self.build()

    def test_markdown_index_and_optional_attachment_checks(self):
        self.fixture()
        row = self.data["records"]["second"]
        row.update(verification="public_document", scope="首页", url="https://example.org/source",
                   attachments=[dict(path="files/a (1).txt",sha256="0"*64,version="v1")])
        self.path.write_bytes(encode(self.data))
        md = inspect(self.manifest,markdown=True)
        self.assertIn("[1] \x60[^ref-second]\x60",md)
        self.assertIn("[原始链接](https://example.org/source)",md)
        self.assertIn("(files/a%20%281%29.txt)",md)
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

    def test_distribution_check_includes_nested_metadata(self):
        path = Path("assets/starter/library/metadata.json")
        target = self.root/path
        target.parent.mkdir(parents=True)
        target.write_bytes(b"\xff")
        issues = check_skill.check(self.root)["errors"]
        self.assertIn(path.as_posix(),[e["file"] for e in issues if e["code"]=="io"])


if __name__ == "__main__":
    unittest.main()
