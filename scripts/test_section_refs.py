"""Synthetic reading-room chapters. No private inputs, templates or Word process."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from assemble_md import assemble
from audit_word import Audit, fields, W, attr
from build_word import Builder
import chapter_stats
import check_sections
from labels import Index, local
from overview import load_sections
from section_refs import SectionError, restore, finish, Headings
from test_edition_fixture import enable_dual_editions
import word_config


class TitleKeys(unittest.TestCase):
    def test_live_chapter_conversion_and_frozen_excerpt(self):
        from xml.etree import ElementTree as ET
        from word_numbering import Numbering, chinese_number
        from reading_copy import freeze
        cfg=word_config.load(word_config.PRESET_DIR.parent / "starter/word_config.json")
        sections=[(f"第{chinese_number(n)}章 馆藏","") for n in range(1,13)]
        sections.append(("附录A 记录",""))
        numbering=Numbering(cfg,sections)
        for i,(title,_) in enumerate(sections,1):
            numbering.begin(title)
            body=ET.Element(W+"body")
            p=ET.SubElement(body,W+"p")
            numbering.caption(p,"图","1")
            codes=list(fields(p))
            self.assertEqual(codes[-1],(r"SEQ 图 \s 1 \* ARABIC","1"))
            self.assertEqual(sum(c==r"STYLEREF 1 \s" for c,v in codes),12 if i<=12 else 1)
            self.assertFalse(any(c.startswith("SEQ ") for c,v in codes[:-1]))
            if i<=12:
                self.assertTrue(any(f'"{chinese_number(i)}" "{i}"' in c for c,v in codes))
            freeze(body,False)
            self.assertEqual("".join(p.itertext()),f"{i if i<=12 else 'A'}-1")
            self.assertFalse(list(fields(p)))

    def test_same_title_and_explicit_key_survive_renumbering(self):
        first = "# 第一章 概述\n## 1.1 本章小结"
        second = "# 第二章 借阅\n## 2.1 本章小结\n<!-- anchor: 借阅小结 -->"
        idx = Index([('1','a',first),('2','b',second)])
        with self.assertRaisesRegex(SectionError,'重名'):
            idx.render('节{本章小结}')
        self.assertEqual(idx.render('见章{借阅}的节{借阅小结}。'),'见第二章的第2.1节。')
        moved = second.replace('## 2.1 本章小结','## 2.1 登记\n## 2.2 小结')
        idx = Index([('1','a',first),('2','b',moved)])
        self.assertEqual(idx.render('节{借阅小结}'),'第2.2节')
        with self.assertRaisesRegex(SectionError,'a 第2行'):
            Index([('1','a',first)]).render('正文\n节{借阅小结}', 'a')
        self.assertIn('节{外章}',local(first+'\n节{外章}','a'))

    def test_bad_anchors_and_keys(self):
        heading = '# 第一章 借阅'
        for tail in ['\n\n<!-- anchor: 别名 -->','\n<!-- anchor: 1 -->',
                     '\n<!-- anchor: a -->\n## 1.1 还书\n<!-- anchor: a -->',
                     '\n<!-- anchor: a b -->','\n<!-- anchor: a --> 重复']:
            with self.subTest(tail=tail),self.assertRaises(SectionError):
                Headings([('1','a',heading+tail)])
        idx = Index([('1','a',heading)])
        for key in ('节{借阅}', '章{}','节{','章{ 借阅}','附录{借阅}'):
            with self.subTest(key=key),self.assertRaises(SectionError):
                idx.render(key)

    def test_scanner_protected_contexts_and_ranges(self):
        raw = '# 第一章 借阅\n## 1.1 借书\n'
        idx = Index([('1','a',raw)])
        skip = ('<!-- 见第1.1节与节{甲} -->\n\x60节{甲}第1.1节\x60\n~~~\n第1.1节\n节{甲}\n~~~\n'
                '$$ 第1.1节+节{甲} $$\n$第1.1节$\n[链接](https://example.org/节{甲})\n'
                'https://example.org/第1.1节\n[^ref-test]: 第1.1节\nv2.2.1节，第1节点，任一节点。')
        self.assertEqual(idx.render(skip),skip)
        self.assertFalse(list(idx.headings.preview(raw+skip)))
        examples = '第三、四、六章及第二至四章，另见第1.1至1.2节。见1.1节，参见2.5.1节。标准第1.1节。'
        rows = list(idx.headings.preview(raw+examples))
        self.assertEqual([r['status'] for r in rows],['combined']*3+['manual','unknown','external'])
        self.assertEqual(rows[3]['replacement'],'节{借书}')

    def test_nonprinting_notes_and_missing_assembly(self):
        idx = Index([('1','a','# 第一章 借阅\n## 1.1 登记')])
        sample = '<!-- plan: 章{借阅} -->\n<!-- 素材 F1-1｜节{登记} -->\n参见节{登记}。'
        rendered = idx.render(sample,trace=True)
        plain, links = finish(rendered)
        self.assertEqual(len(links),1)
        self.assertIn('素材 F1-1｜第1.1节',plain)
        self.assertEqual(restore(plain,links),rendered)
        for wrong in ([[0,'1.1']],links+links,[[len(plain),'1']],None):
            with self.subTest(wrong=wrong),self.assertRaises(ValueError):
                restore(plain,wrong)


class EditionReferences(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()/'work'
        shutil.copytree(Path(__file__).resolve().parents[1]/'assets/starter',self.root)
        self.manifest = self.root/'manifest.json'
        self.a = self.root/'chapters/ch01.md'
        self.b = self.root/'chapters/ch02.md'
        self.app = self.root/'appendices/appendix_a.md'
        data=enable_dual_editions(self.manifest)
        data['body'].insert(1,dict(kind='chapter',file='chapters/ch02.md',toc=True))
        self.manifest.write_text(json.dumps(data,ensure_ascii=False),'utf8')
        self.b.write_text('# 第二章 借阅\n<!-- anchor: 借阅章 -->\n\n## 2.1 登记\n\n见章{绪论}的节{研究背景}。\n','utf8')
        self.app.write_text('# 附录 A 术语\n\n## A.1 记录\n\n见节{登记}。\n','utf8')
        raw=self.a.read_text('utf8').replace('术语说明见附录A','见附录{术语}及附录{记录}')
        raw=raw.replace('样品编号位置]()','样品编号位置，参见章{借阅章}]()').replace('| 甲组 |','| 甲组见节{登记} |')
        raw=raw.replace('研究背景\n','研究背景\n<!-- anchor: 来源 -->\n')
        raw=raw.replace('<!-- overview: ','<!-- overview: 参见节{登记}，',1).replace('<!-- plan: ','<!-- plan: 按照节{来源}，',1)
        self.a.write_text(raw+'\n\n见**节{来源}**，某标准第1.1节。\n','utf8')

    def compile(self,edition):
        result=StringIO()
        with redirect_stdout(result):
            assemble(self.manifest,None,False,edition=edition)
        info=json.loads(result.getvalue())
        draft=self.root/('draft.md' if edition=='full' else 'draft_no_appendix.md')
        return draft,info

    def test_read_scope_and_hidden_target(self):
        permitted = {self.a,self.b,self.manifest}
        def limited(path,**kw):
            self.assertIn(path,permitted)
            return path.read_bytes()
        with patch('check_sections.read',limited):
            scan=check_sections.inspect(self.manifest)
            self.assertTrue(scan['ok'])
            self.assertEqual(scan['counts']['external'],1)
            self.assertEqual(scan['scope'],['1','2'])
            self.assertFalse(any(r.get('number','').startswith('A') for r in scan['items']))
        self.assertIn('A',check_sections.inspect(self.manifest,True)['scope'])
        self.a.write_text(self.a.read_text('utf8')+'\n见附录{记录}。\n','utf8')
        self.assertFalse(check_sections.inspect(self.manifest)['ok'])
        with self.assertRaisesRegex(ValueError,'附录指向|章节目标'):
            self.compile('no_appendix')

    def test_overview_and_plan(self):
        rows=load_sections(self.manifest)
        self.assertIn('第2.1节',str(rows))
        self.assertIn('第1.1节',str(rows))
        chapter_stats.report(self.manifest)

    def test_word_ref_cache_span_and_projection(self):
        cfg=word_config.load(self.root/'word_config.json')
        for edition in ('full','no_appendix'):
            draft,info=self.compile(edition)
            md=draft.read_text('utf8')
            self.assertNotIn('anchor:',md)
            self.assertNotIn('\ue000',md)
            links=info['section_refs']
            expected=['2']+(['A','A.1'] if edition=='full' else [])+['2.1','1.1','1','1.1']
            if edition=='full':
                expected+=['2.1']
                self.assertIn('附录A及附录A.1',md)
            self.assertEqual([n for offset,n in links],expected)
            with patch('build_word.cover_parts',return_value=([],b'logo',[],{})):
                b=Builder(md,cfg,None,section_refs=links)
                out=self.root/'book.docx'
                b.build(out,None)
            actual=[(code,v) for code,v in fields(b.doc) if code.startswith('REF Sec_')]
            self.assertEqual(actual[0],(r'REF Sec_2 \n \t \h','二'))
            self.assertEqual(len(actual),len(expected))
            report=self.root/'assembly.json'
            report.write_text(json.dumps(info),'utf8')
            audit=Audit(out,draft,cfg,report)
            audit.data['fields']=Counter(c.split()[0] for c,v in audit.instr)
            audit.numbering()
            self.assertTrue(all(r['passed'] for r in audit.logs),audit.logs)
            # Empty the heading bookmark. The cached REF still looks correct.
            p=next(node for node in audit.body.iter(W+'p') if any(
                attr(t,'name')=='Sec_2' for t in node.iter(W+'bookmarkStart')))
            start=next(t for t in p if attr(t,'name')=='Sec_2')
            end=next(t for t in p if t.tag==W+'bookmarkEnd' and attr(t,'id')==attr(start,'id'))
            p.remove(end)
            p.insert(list(p).index(start)+1,end)
            audit.numbering()
            self.assertTrue(any(not r['passed'] for r in audit.logs))
            draft.write_text(md+'变更','utf8')
            with self.assertRaisesRegex(ValueError,'指纹'):
                Audit(out,draft,cfg,report)


if __name__=='__main__':
    unittest.main()
