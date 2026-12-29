"""Offline tests with independent copies of the public starter only."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import word_config as wc

from test_edition_fixture import enable_dual_editions

from check_project import Check


HERE = Path(__file__).resolve().parent


def snapshot(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, sha256(p.read_bytes()).digest())
            for p in root.rglob('*') if p.is_file() and not p.is_symlink()}


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'demo'
        shutil.copytree(HERE.parent/'assets'/'starter', self.root)
        self.man = self.root/'manifest.json'
        body = json.loads(self.man.read_bytes())['body']
        self.chapter_name = next(row['file'] for row in body if row['kind'] == 'chapter')
        self.chapter = self.root/self.chapter_name
        self.references = self.root/next(row['file'] for row in body if row['kind'] == 'references')
        self.last_appendix = self.root/next(row['file'] for row in reversed(body) if row['kind'] == 'appendix')

    def check(self):
        before = snapshot(self.root)
        result = Check(self.man).result(False)
        self.assertEqual(snapshot(self.root), before)
        return result

    def issue(self, code):
        result = self.check()
        hits = [i for i in result['issues'] if i['code']==code]
        self.assertTrue(hits, result)
        return hits[0]

    def append(self, text, path=None):
        path = path or self.chapter
        content = path.read_text('utf8') + '\n\n'
        path.write_text(content + text + '\n','utf8')
        return content.count('\n')+1

    def patch(self, old, new):
        text = self.chapter.read_text('utf8')
        self.assertIn(old, text)
        self.chapter.write_text(text.replace(old,new),'utf8')

    def test_zero_data_is_reported_not_discarded(self):
        from os.path import relpath
        from pathlib import Path
        data = self.root/'figures'/'test-zero.csv'
        data.parent.mkdir(exist_ok=True)
        data.write_bytes(b'cat,x,y\nA,0,0\nB,2,0\n')
        checker = Check(self.man)
        checker.man = json.loads(self.man.read_bytes())
        checker.draft = self.root/'draft.md'
        addr = Path(relpath(data, self.chapter.parent)).as_posix()
        marker = '<!-- 图表：{"category":"cat","series":["x","y"],"axis_title":"mm","mode":"values","style":"mono"} -->'
        text = marker+'\n![图1-2 路径]('+addr+')'
        checker.charts([(self.chapter, text)])
        self.assertEqual([(i['level'], i['code']) for i in checker.issues],
                         [('warning', 'chart-zero-category'), ('warning', 'chart-zero-series')])
        checker.issues.clear()
        checker.charts([(self.chapter, text.splitlines()[1])])
        self.assertEqual(checker.issues[0]['code'], 'chart')
        checker.issues.clear()
        data.write_bytes(b'cat,x,y\nA,1,1\nB,2,2\n')
        checker.charts([(self.chapter, text.replace('"values"', '"relative_percent"'))])
        self.assertEqual(checker.issues, [])
        checker.charts([(self.chapter, text.replace('"style":"mono"',
                        '"style":"print","colors":["#704020","#714121"]'))])
        self.assertEqual([issue['code'] for issue in checker.issues], ['chart-gray'])
        checker.issues.clear()
        checker.charts([(self.chapter, text.replace('"style":"mono"',
                        '"style":"print","colors":["#704020","#714121"],"patterns":false'))],
                       chart_style='mono')
        self.assertEqual(checker.issues, [])

    def test_viewer_advice_is_read_only_and_skips_isolated_stage(self):
        from build_index import viewer_template
        baseline = self.check()
        self.assertNotIn("viewer", baseline)
        (self.root / ".git").mkdir()
        missing = self.check()
        self.assertEqual(missing.pop("viewer")["state"], "missing")
        self.assertEqual(missing, baseline)
        page = self.root / "build/index.html"
        page.parent.mkdir()
        page.write_bytes(b"author")
        self.assertEqual(self.check()["viewer"]["state"], "different")
        page.write_bytes(viewer_template())
        self.assertEqual(self.check()["viewer"]["state"], "current")

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_only_git_worktree_reports_public_cover_and_profile_metadata(self):
        import project
        secret = "OnlySyntheticDoNotPrint"
        cfg = self.root / "word_config.json"
        options = wc.load(cfg)
        options["cover"]["author"] = secret
        cfg.write_text(json.dumps(options, ensure_ascii=False), "utf8")
        self.assertNotIn("public-cover", str(self.check()))
        project.git(self.root, "init", "--quiet", "--template=", ".")
        (self.root / "profile.json").write_bytes(secret.encode())
        report = self.check()
        self.assertNotIn(secret, str(report))
        self.assertEqual(report["profile_protection"]["state"], "not_ignored")
        self.assertIn("word-config-legacy", [i["code"] for i in report["issues"]])
        alerts = [i for i in report["issues"] if i["code"] in ("profile-protection", "public-cover")]
        self.assertEqual(len(alerts), 2)
        self.assertEqual({i["level"] for i in alerts}, {"warning"})
        self.assertTrue(report["ok"])
        (self.root / ".gitignore").write_text("/profile.json\n")
        self.assertEqual(self.check()["profile_protection"]["state"], "protected")
        project.git(self.root, "add", "-f", "--", "profile.json")
        self.assertEqual(self.check()["profile_protection"]["state"], "tracked")

    def test_config_cannot_be_an_author_profile(self):
        from unittest.mock import patch
        import check_project
        m = json.loads(self.man.read_bytes())
        m["config"] = "profile.json"
        self.man.write_text(json.dumps(m), "utf8")
        with patch.object(check_project, "read", wraps=check_project.read) as reads:
            self.issue("private-path")
        self.assertNotIn(self.root / "profile.json", [call.args[0] for call in reads.call_args_list])

    def test_cli_read_only_strict(self):
        (self.root / "templates").mkdir()
        before = snapshot(self.root)
        for strict in [False, True]:
            cmd = [sys.executable,'-B','-X','utf8',str(HERE/'check_project.py'),
                   '--manifest',str(self.man),'--json']
            if strict:
                cmd.append('--strict')
            res = subprocess.run(cmd,capture_output=True,encoding='utf8',cwd=self.root)
            self.assertEqual(res.returncode,int(strict),res.stderr)
            obj = json.loads(res.stdout)
            self.assertEqual(obj['errors'],0)
            self.assertGreater(obj['warnings'],0)
            self.assertNotIn(str(self.root), res.stdout)
            self.assertEqual(snapshot(self.root),before)
            self.assertFalse((self.root/'generated').exists())

    def test_code_and_notes_are_not_prose(self):
        self.append('<!-- plan: [^ref-99] 附录Z -->\n'
                    '<!-- overview: 见图{样品编号位置} -->\n'
                    '`[^ref-88]` 和 $x^2$\n~~~markdown\n'
                    '# 假标题\n![图9-1　错图](../escape.png)\n'
                    '[^ref-77] <!-- appendix-only -->\n~~~')
        result = self.check()
        self.assertTrue(result['ok'], result)

    def test_line_and_redaction(self):
        line = self.append('<!-- plan: 仅供准备 -->\n私密文字不应输出[^ref-99]。')
        issue = self.issue('missing-ref')
        self.assertEqual((issue['line'],issue['file']), (line+1,self.chapter_name))
        self.assertNotIn('私密文字',json.dumps(self.check(),ensure_ascii=False))

    def test_bibliography(self):
        self.append('[01] 重复键',self.references)
        self.issue('duplicate-ref')
        self.append('误写[^ref_ab]。')
        self.issue('citation-syntax')

    def test_annotations(self):
        line = self.append('<!-- plan: -->')
        self.assertEqual(self.issue('annotation')['line'],line)

    def test_unknown_tag_and_heading(self):
        self.append('<!-- hidden: note -->\n## 1.7 编号跳跃')
        self.issue('marker')
        self.issue('heading-number')

    def test_missing_appendix_scope(self):
        enable_dual_editions(self.man)
        line = self.append('另见附录Z。')
        self.assertEqual(self.issue('appendix-leak')['line'],line)
        self.assertEqual(self.issue('target')['line'],line)

    def test_standalone_author_placeholders_only(self):
        line = self.append('（待作者撰写）\n （待作者核定） \n'
                           '`（待作者撰写）`\n~~~markdown\n（待作者核定）\n~~~\n'
                           '正文提及（待作者撰写）不算占位。')
        hits = [i['line'] for i in self.check()['issues']
                if i['file']==self.chapter_name and i['code']=='pending' and i['line']>=line]
        self.assertEqual(hits,[line,line+1])

    def test_unpaired(self):
        line = self.append('<!-- appendix-only -->\n未闭合')
        self.assertEqual(self.issue('appendix-only')['line'],line)

    def test_invalid_edition(self):
        m = enable_dual_editions(self.man)
        m['editions']['no_appendix']['draft'] = 'draft.md'
        self.man.write_text(json.dumps(m),'utf8')
        self.issue('editions')

    def test_output_input_collision(self):
        m = json.loads(self.man.read_text('utf8'))
        m['outputs']['toc'] = self.chapter_name
        self.man.write_text(json.dumps(m),'utf8')
        self.issue('collision')

    def test_missing_asset_and_local_link(self):
        self.patch('位置]()','位置](missing.svg)')
        self.append('[外部](https://example.org/) [本地](lost.md)')
        self.issue('image-missing')
        self.issue('link-missing')

    def test_empty_single_requires_adjacent_description_only(self):
        source = self.chapter.read_text('utf8')
        target = '<!-- 待绘：用引线标出编号。 -->'
        self.assertIn(target, source)
        line = source[:source.index(target)].count('\n')
        for replacement in (target, '', '<!-- 待绘：  -->', '\n'+target):
            self.chapter.write_text(source.replace(target, replacement), 'utf8')
            issues = self.check()['issues']
            hits = [(item['line'], item['level']) for item in issues
                    if item['file']==self.chapter_name and item['code']=='placeholder-note']
            self.assertEqual(hits, [] if replacement==target else [(line, 'warning')])
        self.chapter.write_text(source.replace(target,'').replace('位置]()','位置](missing.svg)'), 'utf8')
        self.assertNotIn('placeholder-note', {e['code'] for e in self.check()['issues']})

    def test_empty_text_link_excludes_images_anchors_and_code(self):
        line = self.append('[普通链接](  )，另一个[空地址]()。\n[本节](#标题) [锚点](#) []() [ ]()\n'
                           '`[示例]()` \\[转义]()\n~~~\n![图1-2 示例]()\n[代码]()\n~~~')
        hits = [(item['line'], item['level']) for item in self.check()['issues']
                if item['file']==self.chapter_name and item['code']=='link-placeholder']
        self.assertEqual(hits, [(line, 'warning')])

    def test_orphan_and_missing_panel(self):
        self.assertNotIn('panels', {e['code'] for e in self.check()['issues']})
        self.patch('侧面]()', '侧面](missing.svg)')
        self.assertEqual(self.issue('image-missing')['level'], 'error')
        line = self.append('![（a）孤立分图]()')
        problem = self.issue('panels')
        self.assertEqual((problem['line'], problem['level']), (line, 'error'))

    def test_local_directory_links(self):
        root = '../' * len(Path(self.chapter_name).parent.parts)
        self.append(f'[本目录](./) [目录](../) [根目录]({root})')
        result = self.check()
        self.assertTrue(result['ok'], result)
        line = self.append(f'[越界]({root}../)\n[文件](./{self.chapter.name}/)\n[根](/)\n[主机](//example.org/)')
        hits = [item['line'] for item in self.check()['issues'] if item['code']=='link-path']
        self.assertEqual(hits, list(range(line, line+4)))
        self.patch('位置]()', '位置](group.svg/)')
        self.issue('image-path')

    def test_escape(self):
        self.patch('位置]()','位置](../../escape.svg)')
        self.append('[越界](../../../escape.txt)')
        self.issue('image-path')
        self.issue('link-path')
        m = json.loads(self.man.read_text('utf8'))
        m['title'] = '../outside.md'
        self.man.write_text(json.dumps(m),'utf8')
        self.issue('source-path')

    def test_duplicate_citation_and_late_first_use(self):
        self.append('重复[^ref-uestc-thesis][^ref-uestc-thesis]。')
        self.issue('citation-repeat')
        library = self.root/'references/metadata.json'
        data = json.loads(library.read_bytes())
        data['records']['extra'] = {'citation':'新来源。'}
        library.write_text(json.dumps(data), 'utf8')
        self.append('附录首引[^ref-extra]。',self.last_appendix)
        self.issue('first-citation')

    def test_two_edition_projection(self):
        enable_dual_editions(self.man)
        self.append('<!-- appendix-only -->\n详见附录A。\n<!-- /appendix-only -->')
        result = self.check()
        self.assertTrue(result['ok'],result)
        self.patch('详见附录A。','详见附录Z。')
        self.issue('target')

    def test_materials_and_bad_number(self):
        self.patch('只示范标记位置','已更改的来源注释')
        self.issue('materials')
        self.append('另见表1-88 和式（1-99）。')
        self.issue('target')

    def test_public_demo_with_real_links(self):
        demo = HERE.parent/'assets/demo'
        for folder in ('frontmatter', 'chapters', 'appendices', 'backmatter', 'figures'):
            shutil.copytree(demo/folder, self.root/folder, dirs_exist_ok=True)
        shutil.copyfile(demo/'figures/index.json',self.root/'figures/index.json')
        man = json.loads(self.man.read_bytes())
        man['body'].insert(1, dict(kind='chapter', file='chapters/ch02.md', toc=True))
        self.man.write_text(json.dumps(man), 'utf8')
        result = self.check()
        self.assertTrue(result['ok'],result)
        self.assertNotIn('placeholder',[i['code'] for i in result['issues']])

    def test_external_width_file_is_an_input_and_diagnostics_are_local(self):
        config = self.root / "word_config.json"
        raw = {"preset": "uestc-master-v1", "column_widths_file": "source/table-widths.json"}
        config.write_text(json.dumps(raw), "utf8")
        self.issue("word-config")
        path = self.root / raw["column_widths_file"]
        path.parent.mkdir()
        path.write_text(json.dumps({"表{未定义}": [70, 75]}), "utf8")
        self.assertEqual(self.issue("width-label")["file"], raw["column_widths_file"])
        path.write_text(json.dumps({"表{样品分组}": [70, 75]}), "utf8")
        probe = Check(self.man)
        self.assertTrue(probe.result(False)["ok"])
        self.assertIn(path, probe.inputs)
        raw["column_widths_file"] = "profile.json"
        config.write_text(json.dumps(raw), "utf8")
        self.issue("word-config")

    def test_templates(self):
        config = self.root/'word_config.json'
        cfg = wc.load(config)
        folder = self.root/'templates'
        folder.mkdir(exist_ok=True)
        for file in cfg['template']['sha256']:
            (folder/file).write_bytes(b'fake template')
        self.issue('template-hash')
        for file in cfg['template']['sha256']:
            cfg['template']['sha256'][file] = sha256(b'fake template').hexdigest()
        config.write_text(json.dumps(cfg),'utf8')
        self.assertTrue(self.check()['ok'])


if __name__ == '__main__':
    unittest.main()
