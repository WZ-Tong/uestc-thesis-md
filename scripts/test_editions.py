"""Offline tests using the starter files. No manuscript, templates or external assets required."""
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
import json
import word_config as wc
import shutil
import struct
import unittest

from test_edition_fixture import enable_dual_editions
import zlib

from assemble_md import assemble
from editions import START, END, no_appendix, project, profiles, check_appendix_targets
from export_editions import load, preflight
from word_media import measured, load_crops, insert_image
from word_parts import A, WQ


STARTER=Path(__file__).resolve().parents[1]/'assets/starter'


class EditionsTest(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()/'source'
        shutil.copytree(STARTER,self.root)
        self.file=self.root/'manifest.json'
        self.man=enable_dual_editions(self.file)
        self.cfg=wc.load(self.root/self.man['config'])
        self.spec=profiles(self.man,self.cfg)

    def compile(self, name, check=False, preview=None):
        printer=StringIO()
        with redirect_stdout(printer):
            assemble(self.file,None,check,edition=name,preview=preview)
        return json.loads(printer.getvalue())

    def test_inline_and_block(self):
        masked=f'甲{START}（附录A）{END}。{START}另见表B-1。{END}乙。\n{START}\n附录C另示。\n{END}\n丙。'
        self.assertEqual(project(masked,True,'f'),'甲（附录A）。另见表B-1。乙。\n附录C另示。\n丙。')
        self.assertEqual(project(masked,False,'f'),'甲。乙。\n丙。')

    def test_reject_unmarked(self):
        for token in ['附录', '附 錄', '附 录 C', 'Appendix A', 'Appendices', '图 A-2', '图Ａ－２',
                      '表Ｂ‑３','式（C-2）', '第A.1节', 'B.3给出', 'Eq_Z_9', 'thesis/appendix_methods.md']:
            with self.subTest(token=token),self.assertRaises(ValueError):
                no_appendix(token,'text')
        no_appendix('第2.3节。图2-3（a）及表3-1。AA.S.1','text')

    def test_refuse_malformed(self):
        for raw in [START,END,START+START+'文'+END+END,START+END,
                    '<!-- appendix_only -->',START+'\n## 1.1 示例\n'+END,
                    START+'**图1-1　示例**'+END,START+'文字\n跨行'+END]:
            with self.subTest(raw=raw),self.assertRaises(ValueError):
                project(raw,True,'f')

    def test_missing_appendix_title(self):
        with self.assertRaises(ValueError):
            check_appendix_targets('# 附录 A 示例\n\n详见附录A.1。',self.cfg['sections'])

    def test_reject_path_collision(self):
        for k,v in [('draft',self.cfg['paths']['draft']),('docx','../escape.docx'),
                    ('audit_dir','validation'),('include_appendices','false')]:
            other=deepcopy(self.man)
            other['editions']['no_appendix'][k]=v
            with self.subTest(key=k),self.assertRaises(ValueError):
                profiles(other,self.cfg)

    def test_preview_does_not_write_drafts(self):
        with self.assertRaises(ValueError):
            self.compile('full',preview='check')
        self.compile('full',preview='sync')
        self.compile('full',preview='check')
        self.assertFalse((self.root/self.cfg['paths']['draft']).exists())
        self.assertFalse((self.root/'generated').exists())
        with self.assertRaises(ValueError):
            self.compile('no_appendix',preview='sync')

    def test_backmatter_and_citations(self):
        def source(kind):
            return self.root/next(row['file'] for row in self.man['body'] if row['kind']==kind)
        thanks=source('acknowledgements')
        thanks.write_text(thanks.read_text('utf8')+f'\n共同句。{START}详见附录B。{END}\n','utf8')
        refs=self.root/self.man["references_library"]
        data=load(refs)
        data["records"]["second"]={"citation":"第二项。"}
        refs.write_text(json.dumps(data), 'utf8')
        path=source('chapter')
        path.write_text(path.read_text('utf8').replace('术语说明','术语说明[^ref-second]'),'utf8')
        for name,spec in self.spec.items():
            summary=self.compile(name)
            self.assertEqual(dict(summary,mode='check'),self.compile(name,True))
            content=(self.root/spec['draft']).read_text('utf8')
            self.assertNotIn('appendix-only',content)
            self.assertIn('共同句。',content)
            for key in ('acknowledgements','references','achievements'):
                self.assertEqual(summary['body_sections'][key],1)
            self.assertEqual(summary['endnote_definitions'],2 if name=='full' else 1)
            self.assertEqual('附录' in content,name=='full')
        self.assertEqual(preflight(self.file,self.spec,self.spec,False,False),set(self.spec))
        (self.root/self.spec['full']['draft']).write_text('独立修改','utf8')
        with self.assertRaises(ValueError):
            preflight(self.file,self.spec,self.spec,False,False)
        self.assertEqual((self.root/self.spec['full']['draft']).read_text('utf8'),'独立修改')

    def test_figure_syntax_and_source_relative_paths(self):
        item=next(row for row in self.man['body'] if row['kind']=='chapter')
        chapter=self.root/item['file']
        source=chapter.read_text('utf8')
        image='../figures/samples/label.png'
        chapter.write_text(source.replace('位置]()','位置]('+image+')'),'utf8')
        self.compile('full')
        draft=self.root/self.spec['full']['draft']
        published=draft.read_bytes()
        self.assertIn('位置](figures/samples/label.png)',published.decode('utf8'))
        self.assertIn(image,chapter.read_text('utf8'))
        chapter.write_text(source.replace('![图{样品编号位置}　样品编号位置]()','> **图1-1（待绘）** 样品编号位置。'),'utf8')
        with self.assertRaises(ValueError):
            self.compile('full')
        self.assertEqual(draft.read_bytes(),published)

    def test_no_overwrite(self):
        target=self.root/self.spec['no_appendix']['docx']
        target.parent.mkdir()
        target.write_bytes(b'author copy')
        with self.assertRaises(ValueError):
            preflight(self.file,self.spec,self.spec,False,False)
        self.assertEqual(target.read_bytes(),b'author copy')


class CropTest(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'test.png'
        def chunk(name,payload):
            return (struct.pack('>I',len(payload))+name+payload+
                    struct.pack('>I',zlib.crc32(name+payload)))
        # Minimal gray PNG data to exercise file integrity, dimensions and relationship binding.
        self.raw=(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',100,50,8,0,0,0,0))+
                  chunk(b'IDAT',zlib.compress(bytes(101*50)))+chunk(b'IEND',b''))
        self.path.write_bytes(self.raw)
        self.rule=dict(l=55000,t=0,r=5000,b=20000,sha256=sha256(self.raw).hexdigest())

    def mask(self, **changes):
        cfg=dict(figure_crops={'test.png':self.rule|changes})
        return load_crops(self.path.with_suffix('.json'),cfg)['test.png']

    def test_mask_and_limit(self):
        params=self.mask(max_width_mm=7)
        self.assertEqual(measured(self.path,(150,150),params),(self.raw,(7,7)))
        for mask in (params,self.mask(l=0,b=0,r=0,max_width_mm=6)):
            class Package:
                def add(obj,path,kind,data,rid):
                    self.assertEqual(data,self.raw)
                    return rid
            p=ET.Element(WQ+'p')
            dims=insert_image(p,Package(),self.path,1,'test',(150,150),crop=mask)
            rects=list(p.iter('{'+A+'}srcRect'))
            if mask is params:
                self.assertEqual(rects[0].attrib,{k:str(mask[k]) for k in 'ltrb'})
                self.assertEqual(dims['width_mm'],dims['height_mm'])
            else:
                self.assertFalse(rects)
                self.assertEqual((dims['width_mm'],dims['height_mm']),(6,3))

    def test_bad_masks(self):
        for pair in [dict(l=True),dict(l=-1),dict(l=95000),dict(t=80000),dict(b=1.5),
                     dict(max_width_mm=0),dict(max_width_mm=float('nan')),dict(sha256='z'*64)]:
            with self.subTest(rule=pair),self.assertRaises(ValueError):
                self.mask(**pair)
        with self.assertRaises(ValueError):
            measured(self.path,(150,150),self.mask(sha256='0'*64))
        config=self.path.with_suffix('.json')
        config.write_text('{"test.png":{}, "test.png":{}}','utf8')
        with self.assertRaises(ValueError):
            load_crops(config,{'figure_crops':'test.json'})


if __name__=='__main__':
    unittest.main()
