"""Small synthetic Word packages. No profile, Office, render or manuscript dependency."""
from io import BytesIO
from unittest import TestCase
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from reading_copy import (CONTENT, CORE, DOCUMENT, RELS, R, W, LABELS, MARK, ReadingError,
                          parse, text, transform, xml)


def fixture(bad=None):
    """Return synthetic bytes for section, media, note and relationship filtering."""
    doc=ET.Element(W+"document")
    body=ET.SubElement(doc,W+"body")
    parts={}
    rels=ET.Element("Relationships")
    top=ET.Element("Relationships")
    types=ET.Element("Types")
    for name in (CORE,DOCUMENT):
        ET.SubElement(top,"Relationship",Target=name)
    parts[CORE]=b"<title>PrivateOriginalTitle</title>"
    parts["_rels/.rels"]=xml(top)

    def rel(kind,rid,target,data):
        ET.SubElement(rels,"Relationship",Id=rid,Type="type/"+kind,Target=target)
        parts["word/"+target]=data

    def para(value="",style="Normal",parent=body):
        p=ET.SubElement(parent,W+"p")
        pp=ET.SubElement(p,W+"pPr")
        ET.SubElement(pp,W+"pStyle",{W+"val":style})
        if value:
            ET.SubElement(ET.SubElement(p,W+"r"),W+"t").text=value
        return p

    def reference(p,tag):
        return ET.SubElement(ET.SubElement(p,W+"r"),W+tag)

    def image(p,rid):
        reference(p,"drawing").set(R+"embed",rid)

    def field(p,op,display):
        reference(p,"fldChar").set(W+"fldCharType","begin")
        reference(p,"instrText").text=op
        reference(p,"fldChar").set(W+"fldCharType","separate")
        if display:
            reference(p,"t").text=display
        reference(p,"fldChar").set(W+"fldCharType","end")

    def props(current=None,final=False):
        parent=body if final else (current if current is not None else para()).find(W+"pPr")
        sec=ET.SubElement(parent,W+"sectPr")
        ET.SubElement(sec,W+"pgSz",{W+"w":"12240",W+"h":"15840"})
        return sec

    para()
    for n in range(3):
        cell=ET.SubElement(ET.SubElement(ET.SubElement(body,W+"tbl"),W+"tr"),W+"tc")
        image(para("CoverOnly",parent=cell),"logo")
        reference(para(),"br").set(W+"type","page")
    for line in ["独创性声明" if bad!="boundary" else "unknown","DeclarationOnly","x",
                 "论文使用授权","y","z","sign"]:
        para(line)
    props()
    titles=["摘要","ABSTRACT","目录","图目录","表目录","主要符号表","缩略词表",
            "第一章 研究","致谢","参考文献","附录 A 公开材料","攻读硕士学位期间取得的成果"]
    for i,title in enumerate(titles):
        style="Heading1" if i>=7 else "FrontTitle"
        shown="未识别标题" if bad=="title" and i==6 else title
        heading=para(shown,style)
        if i==2:
            field(para(),"TOC","CachedDirectorySecret")
        elif i==6:
            para("AbbreviationOnly")
        elif i==7:
            p=para("ChapterOnly")
            image(p,"chapter")
            field(p,"REF AppendixA","A-1" if bad!="cache" else "")
            reference(p,"endnoteReference").set(W+"id","1")
            reference(p,"footnoteReference").set(W+"id","1")
        elif i==10:
            p=para("AppendixOnly")
            image(p,"appendix")
            field(p,"NOTEREF _RefNote1","1")
            ET.SubElement(p,W+"bookmarkStart",{W+"name":"AppendixA"})
        sec=props(heading if i==9 else None,i==11)
        target="header"+str(i)+".xml"
        header=ET.Element(W+"hdr")
        para("header "+shown,parent=header)
        rel("header","h"+str(i),target,xml(header))
        ET.SubElement(sec,W+"headerReference",{R+"id":"h"+str(i)})
        ET.SubElement(sec,W+"pgNumType",{W+"fmt":"upperRoman" if i<7 else "decimal"})
    for n,name in enumerate(("logo","chapter","appendix")):
        if bad=="missing" and n==1:
            continue
        rel("image",name,"media/figure"+str(n)+".png",name.encode())
    for kind in ("footnote","endnote"):
        notes=ET.Element(W+kind+"s")
        for n in ("-1","0","1"):
            node=ET.SubElement(notes,W+kind,{W+"id":n})
            if n=="1":
                para(kind+"Only",parent=node)
        rel(kind+"s",kind,kind+"s.xml",xml(notes))
    for kind in ("styles","settings"):
        rel(kind,kind,kind+".xml",xml(ET.Element(W+kind)))
    if bad=="external":
        ET.SubElement(rels,"Relationship",Id="extra",Target="https://example.org",TargetMode="External")
    parts[DOCUMENT]=xml(doc)
    parts[RELS]=xml(rels)
    for name in parts:
        if name.endswith(".xml"):
            ET.SubElement(types,"Override",PartName="/"+name)
    parts[CONTENT]=xml(types)
    out=BytesIO()
    with ZipFile(out,"w") as archive:
        for name,data in parts.items():
            archive.writestr(name,data)
    return out.getvalue()


class ReadingCopyTests(TestCase):
    def check_excerpt(self,excluded,absent):
        original=fixture()
        copied,report=transform(original,excluded)
        self.assertEqual(copied,transform(original,excluded)[0])
        self.assertEqual(report["excluded"],excluded)
        self.assertIn("directories",report["automatic"])
        with ZipFile(BytesIO(copied)) as package:
            self.assertIsNone(package.testzip())
            parts={p:package.read(p) for p in package.namelist()}
        body=parse(parts[DOCUMENT]).find(W+"body")
        self.assertEqual(body[-1].tag,W+"sectPr")
        self.assertIn(MARK,text(body))
        self.assertNotIn("PrivateOriginalTitle",parts[CORE].decode())
        for tag in ("instrText","fldChar","bookmarkStart","bookmarkEnd","hyperlink"):
            self.assertFalse(list(body.iter(W+tag)))
        for token in ["CachedDirectorySecret",*absent]:
            self.assertFalse(any(token.encode() in data for data in parts.values()),token)
        rels={r.get("Id"):"word/"+r.get("Target") for r in parse(parts[RELS])}
        used={value for node in body.iter() for key,value in node.attrib.items() if key.startswith(R)}
        self.assertLessEqual(used,rels.keys())
        self.assertLessEqual(set(rels.values()),parts.keys())
        self.assertEqual({rels[r] for r in used},{name for name in parts if
                         name.startswith(("word/media/","word/header"))})
        self.assertTrue(all(tag.get("PartName").lstrip("/") in parts for tag in parse(parts[CONTENT])))
        return body,parts,report

    def test_front_prunes_notes_artwork_and_hidden_targets(self):
        excluded=["chapters","appendices","acknowledgements","references","achievements"]
        body,parts,report=self.check_excerpt(excluded,["ChapterOnly","AppendixOnly","footnoteOnly",
            "endnoteOnly","第一章 研究","附录 A 公开材料","参考文献","致谢","攻读硕士学位期间取得的成果"])
        self.assertEqual(report["removed_media"],2)
        self.assertIn("AbbreviationOnly",text(body))
        self.assertIn("word/media/figure0.png",parts)

    def test_brief_keeps_original_cross_reference_value_only(self):
        body,parts,report=self.check_excerpt(["appendices"],["AppendixOnly","附录 A 公开材料"])
        self.assertIn("A-1",text(body))
        self.assertTrue(report["omitted_targets"])
        self.assertIn(b"endnoteOnly",parts["word/endnotes.xml"])

    def test_remove_chapters_keeps_appendix_and_freezes_its_citation(self):
        body,parts,report=self.check_excerpt(["chapters"],["ChapterOnly","footnoteOnly","endnoteOnly"])
        self.assertIn("references",report["automatic"])
        self.assertIn("AppendixOnly1",text(body))
        self.assertFalse(list(body.iter(W+"endnoteReference")))

    def test_declaration_and_abbreviations(self):
        body,_,_=self.check_excerpt(["declaration","abbreviations"],["DeclarationOnly","独创性声明",
                                                                     "论文使用授权","AbbreviationOnly","缩略词表"])
        self.assertIn("CoverOnly",text(body))
        self.assertEqual(len(list(body.iter(W+"br"))),2)
        body,parts,_=self.check_excerpt(["cover"],["CoverOnly"])
        self.assertIn("DeclarationOnly",text(body))
        self.assertNotIn("word/media/figure0.png",parts)
        self.assertFalse(list(body.iter(W+"br")))

    def test_section_restart_and_new_last_section(self):
        body,_,_=self.check_excerpt(["abstract_zh","appendices","achievements"],
                                    ["附录 A 公开材料","攻读硕士学位期间取得的成果"])
        self.assertEqual(next(body.iter(W+"pgNumType")).get(W+"start"),"1")
        self.assertEqual(text(body[-2]),"参考文献")

    def test_refuse_uncertain_or_empty_selection(self):
        for bad in ("boundary","title","missing","external","cache"):
            with self.subTest(case=bad),self.assertRaises(ReadingError):
                transform(fixture(bad),["appendices"])
        for exclude in ([],["chapters","chapters"],["typo"],list(LABELS)):
            with self.subTest(case=exclude),self.assertRaises(ReadingError):
                transform(fixture(),exclude)
        with self.assertRaises(ReadingError):
            transform(b"not a package",["abbreviations"])


if __name__=="__main__":
    unittest.main()
