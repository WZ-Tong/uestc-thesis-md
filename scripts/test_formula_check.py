"""Formula checks against public samples and synthetic Markdown only."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from formula_check import issues, validate

ROOT = Path(__file__).resolve().parents[1]


def first_chapter(root):
    body = json.loads((root/'manifest.json').read_bytes())['body']
    return next(row['file'] for row in body if row['kind'] == 'chapter')


class FormulaTests(unittest.TestCase):
    def accepts(self, *samples):
        for sample in samples:
            with self.subTest(source=sample):
                self.assertEqual(list(issues(sample)), [])
                self.assertIsNone(validate(sample))

    def rejects(self, *samples):
        for sample in samples:
            with self.subTest(source=sample), self.assertRaises(ValueError):
                validate(sample)

    def test_relation(self):
        for op in ('=', '＝', '≈', '≠', '≤', '≥', '<=', '>=', '!='):
            self.rejects('甲组数量'+op+'12', 'n '+op+' 20', '3'+op+'2+1',
                         '电压 $v$ '+op+' $V_0$。', '| 甲 | 总数'+op+'20 |')
        self.accepts('温度范围 10–20 ℃，图2-1 中宽高为 3 × 4，合格率 90%。',
                     'A < B 或 B > A，3:2。', '由 $a=b$ 与 $x≈1$ 可得 $y≠2$。')

    def test_tex(self):
        self.rejects(r'比值 \frac{a}{b}', r'量 \Delta', r'值 \unsupported{x}',
                     r'值 $x=\unknown{n}$。', r'值 $\frac{1}$。', r'值 $a_{b$。')
        self.accepts(r'值 $\frac{a}{b}$，令 $k_i^2\geq 2$。',
                     r'定义 $S=\{a,b\}$。', r'对照 $x_{1}/2$。')

    def test_delimiters(self):
        self.rejects('代入 $n=1。', '代入 n=1$。', '代入 $ $。', '前 $x$$ 后',
                     '前 $x$ 与 $y', '前 $$y$$ 后', '$$$x$$$', '$$$$', '前 $x\ny$ 后',
                     '前 $x$$y$ 后', '前 $$ 后', '前 $x=1$$y=2$ 后')
        self.accepts(r'价格为 \$20 或 \$30。', r'费用 $\$20$。', r'费用 \$5，令 $n=3$。')

    def test_display(self):
        self.accepts(r'$$ n=a+b \tag{1-1} $$', r'$$ n=a+b \tag{A-1} $$',
                     r'$$ M=\begin{cases}a&b=1\\0.3\,\mathrm{V}&b=0\end{cases} \tag{1-2} $$',
                     r'1. $a=b$', '取 $a=b$。')
        self.rejects(r'$$ x=1 $$', r'$$ x=1 \tag{0-0} $$', r'$$ \tag{1-1} $$',
                     r'$$x\tag{1-1}\tag{1-2}$$', r'$$x\tag{1-1}$$ 说明',
                     r'前置 $$x\tag{1-1}$$', r'内联 $x\tag{1-1}$。', '$a=b$',
                     '$$\na=b\n\\tag{1-1}\n$$', r'$$ \frac{n}{2} \tag{1-1} $')

    def test_tables(self):
        self.accepts('| 甲 | $a=b$ | $n$ |', '**表1-1　$x=a$ 的情形**')
        self.rejects('| 甲 | $x | y$ |', r'| 甲 | $$x\tag{1-1}$$ |',
                     '**表1-1　x=a 的情形**', '![图1-1　x=y](figures/a.svg)')

    def test_comments_code_urls_paths(self):
        self.accepts('<!-- overview: A=B -->\n<!-- plan: $未闭合 -->',
                     '<!-- 素材 F1-1｜x=1 -->', '<!-- 分图 F1-1 rows=1,1 -->',
                     '例 \x60a=b\x60。', '~~~markdown\n$n=B\nA=B\n~~~', '\x60\x60\x60\nx≈1\n\x60\x60\x60',
                     '参见 [网页](https://example.org?q=x=1) 及 [本地](figures/a=b.md)。',
                     'https://example.org/?q=x=1&y=2', '查看 ../figures/x=y.svg。',
                     r'路径 C:\work\a=b.md。', r'\\host\share\a=b.txt', '/opt/docs/a=b.md',
                     '说明 ![图1-1　分组](figures/n=2.svg)。')
        self.rejects('参见 [网页](https://example.org/?q=x=1)，仍有 n=2。',
                     '文本 \x60x=y\x60 后接 a=b。', 'a<!-- appendix-only -->=2<!-- /appendix-only -->。')

    def test_ignored_regions_do_not_hide_following_body(self):
        text = '# 题名 n=1\n\n# 索引\n图1-1 n=3\n# 第一章 绪论\n量 a=1。'
        rows = list(issues(text,labels={'toc':'索引'}))
        self.assertEqual([r[0] for r in rows],[6])
        self.accepts('# 参考文献\n[1] A=B\n[^ref-01]: A=B', '# 图目录\n图1-1 A=B')

    def test_physical_lines_redacted(self):
        text = '# 第一章 绪论\n<!-- overview: x=1\n第二行 $ -->\n\n机密标记 n=1。\n$x'
        rows = list(issues(text))
        self.assertEqual([row[0] for row in rows], [5,6])
        with self.assertRaises(ValueError) as caught:
            validate(text, 'chapter.md')
        self.assertIn('chapter.md 第5行',str(caught.exception))
        self.assertNotIn('机密标记',str(caught.exception))

    def test_public_samples(self):
        chapter = first_chapter(ROOT/'assets/starter')
        for name in ('starter','demo'):
            self.accepts((ROOT/'assets'/name/chapter).read_text(encoding='utf-8-sig'))

    def test_cli_readonly(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)/'project'
            shutil.copytree(ROOT/'assets/starter',root)
            p = root/first_chapter(root)
            text = p.read_text(encoding='utf-8-sig') + '\n<!-- plan: 测试 -->\n'
            p.write_text(text+'不可回显的内容 n=5。\n','utf8')
            def digest():
                return {f.relative_to(root):hashlib.sha256(f.read_bytes()).digest()
                        for f in root.rglob('*') if f.is_file()}
            before = digest()
            res = subprocess.run([sys.executable,'-B','-X','utf8',str(ROOT/'scripts/check_project.py'),
                                  '--manifest',str(root/'manifest.json'),'--json'],
                                 cwd=root,encoding='utf8',capture_output=True)
            self.assertEqual(res.returncode,1,res.stderr)
            self.assertNotIn('不可回显',res.stdout)
            hits = [i for i in json.loads(res.stdout)['issues'] if i['code']=='math-bare']
            self.assertEqual([(i['file'],i['line']) for i in hits],[(first_chapter(root),text.count('\n')+1)])
            self.assertEqual(digest(),before)


if __name__ == '__main__':
    unittest.main()
