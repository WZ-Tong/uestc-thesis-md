"""Synthetic source-boundary and triage tests. No Word or user configuration."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import review


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'paper'
        self.root.mkdir()
        self.manifest = self.root / 'manifest.json'
        self.first = self.root / 'one.md'
        self.second = self.root / 'two.md'
        self.first.write_text('# 第一章 方法\n\n正文。\n', 'utf8')
        self.rows = [{'kind': k, 'file': f} for k, f in (
            ('chapter', 'one.md'), ('chapter', 'two.md'), ('appendix', 'extra.md'),
            ('acknowledgements', 'thanks.md'), ('achievements', 'results.md'))]
        self.save()

    def save(self):
        self.manifest.write_text(json.dumps({'body': self.rows}), 'utf8')

    def call(self, *options, status=0, source=None, text=False):
        args = ['--source', str(source)] if source else ['--manifest', str(self.manifest)]
        output = StringIO()
        with redirect_stdout(output):
            rc = review.main([*args, *options, *([] if text else ['--json'])])
        self.assertEqual(rc, status, output.getvalue())
        self.assertNotIn(str(self.root), output.getvalue())
        return output.getvalue() if text else json.loads(output.getvalue())

    def test_selected_files_only(self):
        self.second.write_bytes(b'\xff')
        for name in ('thanks.md', 'results.md', 'extra.md', 'profile.json'):
            (self.root/name).write_bytes(b'\xff')
        allowed = {self.manifest, self.first}
        original = Path.open
        opened = set()
        def guard(path, *a, **kw):
            if path.is_relative_to(self.root):
                self.assertIn(path, allowed)
                opened.add(path)
            return original(path, *a, **kw)
        with patch.object(Path, 'open', guard), patch.object(review.check_project, 'Check') as check:
            for _ in range(2):
                result = self.call('--chapter', '1')
                self.assertEqual([f['file'] for f in result['files']], ['one.md'])
                self.assertTrue(result['skipped'])
                self.second.unlink(missing_ok=True)
            check.assert_not_called()
        self.assertEqual(opened, allowed)
        result = self.call(status=1)
        self.assertEqual([(i['file'], i['code']) for i in result['issues']], [('two.md', 'source')])

    def test_default_and_appendix_selection(self):
        self.second.write_text('# 第二章 试验\n\n短文。\n', 'utf8')
        (self.root/'extra.md').write_text('# 附录 A 清单\n内容。\n', 'utf8')
        self.assertEqual([f['file'] for f in self.call()['files']], ['one.md','two.md'])
        selected = self.call('--chapter','2','--chapter','A')
        self.assertEqual([f['file'] for f in selected['files']], ['two.md','extra.md'])
        self.call('--chapter','9',status=1)

    def test_private_and_traversal_rejected(self):
        for name in ('../outside.md', 'thanks.md', 'profile.json', 'one.md:secret'):
            with self.subTest(name=name):
                self.rows[0]['file'] = name
                self.save()
                with patch.object(review, 'read', wraps=review.read) as read:
                    self.call('--chapter','1',status=1)
                    self.assertEqual(read.call_count, 1)
        self.manifest = self.root/'profile.json'
        with patch.object(review, 'read') as read:
            self.call(status=1)
            read.assert_not_called()

    def test_leaf_summary_and_threshold(self):
        self.first.write_text('# 第一章 方法\n## 1.1 步骤\n### 1.1.1 材料\n简述。\n'
                              '## 1.2 本章小结\n总结。\n', 'utf8')
        result = self.call('--chapter','1','--strict')
        self.assertEqual([(x['code'], x['line']) for x in result['issues']], [('short',3)])
        self.assertEqual(self.call('--chapter','1','--min-han','0')['issues'], [])
        self.first.write_text('# 第一章 方法\n## 1.1 步骤\n## 1.2 实验\n描述。\n','utf8')
        result = self.call('--chapter','1','--strict',status=1)
        self.assertEqual({i['code'] for i in result['issues']}, {'summary','empty','short'})

    def test_protected_content_is_not_prose(self):
        self.first.write_text('# 第一章 方法\n<!-- plan: TODO\n待核实 x=y -->\n'
                              '<!-- 内部批注：待核 -->\n~~~\n【待填】 x=y\n~~~\n'
                              '看 `TODO x=y`，取 $a=b$ 和 $TODO$。\n'
                              '$$ a=b \\tag{1-1} $$\n[^1]: TODO\n', 'utf8')
        self.assertEqual(self.call('--chapter','1')['issues'], [])

    def test_duplicate_and_evidence_redaction(self):
        paragraph = '内部示例代号仅供测试，计算时对照所选样品数量和实放件数，随后独立核对输入数据的完整性。'
        self.first.write_text('# 第一章 方法\n' + paragraph, 'utf8')
        self.second.write_text('# 第二章 分析\n<!-- overview: 合成 -->\n' + paragraph +
                               '\n内部批注：待核实。\n这项改进显著提升通过率。\n【待补】\n', 'utf8')
        result = self.call()
        self.assertNotIn('内部示例代号', json.dumps(result, ensure_ascii=False))
        hits = {i['code']:i for i in result['issues']}
        self.assertEqual(hits['duplicate']['related'], {'file':'one.md','line':2})
        self.assertEqual(hits['duplicate']['line'],3)
        self.assertTrue({'editorial','evidence','claim','pending'} <= hits.keys())
        self.call('--strict',status=1)

    def test_syntax_and_single_file_scope(self):
        self.first.write_text('# 题名\n## Title\n# 第一章 正文\n'
                              '### 1.1.1 示例\n公式 x=y。\n# 致谢\n【待补】\n', 'utf8')
        report = self.call('--min-han','0',source=self.first,status=1)
        self.assertEqual([(i['code'],i['line']) for i in report['issues']],
                         [('heading-depth',4),('math-bare',5)])
        self.first.write_text('# 第一章 示例\n<!-- plan: 未闭合\n', 'utf8')
        self.assertEqual(self.call(source=self.first,status=1)['issues'][0]['line'],2)
        self.first.write_text('# 第一章 示例\n正文。\n', 'utf8')
        text = self.call(source=self.first,text=True)
        self.assertIn('已执行',text)
        self.assertIn('未执行',text)

    def test_project_runs_preflight_and_writes_nothing(self):
        root = Path(review.__file__).resolve().parents[1]/'assets/starter'
        shutil.copytree(root,self.root,dirs_exist_ok=True)
        def snapshot():
            return {p:(p.stat().st_mtime_ns,p.read_bytes()) for p in self.root.rglob('*') if p.is_file()}
        before = snapshot()
        expected = review.check_project.Check(self.manifest).result(False)
        with patch.object(review.check_project,'Check',wraps=review.check_project.Check) as check:
            result = self.call('--project')
            check.assert_called_once_with(self.manifest)
        self.assertEqual(before,snapshot())
        self.assertTrue(all(i in result['issues'] for i in expected['issues']))
        self.assertTrue(any('check_project' in s for s in result['performed']))
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            self.call('--project','--chapter','1')


if __name__ == '__main__':
    unittest.main()
