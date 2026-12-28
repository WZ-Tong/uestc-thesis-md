# 样品分组与合格率分析（排版示例）

甲组 12 件中有 11 件合格，乙组 8 件中有 7 件合格。两组合并后 18 件合格，总体合格率为 90.0%。直接平均两组的合格率会得到 89.6%。这份短稿用 20 件虚构样品说明差异来自哪里。封面姓名、编号、日期和致谢均为演示文字。

## 从哪里看起

| 位置 | 示例内容 |
| --- | --- |
| [题名](thesis/frontmatter/title.md)与[封面设置](format.json) | 中英文题名、示例作者与导师、校方模板上的信息栏 |
| [中文摘要](thesis/frontmatter/abstract_zh.md)与[英文摘要](thesis/frontmatter/abstract_en.md) | 四组对应关键词、[主要符号](thesis/frontmatter/symbols.md)、[缩略词](thesis/frontmatter/abbreviations.md) |
| [第一章](thesis/chapters/ch01.md) | [并排分图与总题](../screenshots/word-panels.png)、[三线表与编号公式](../screenshots/word-table-equation.png)、交叉引用和上标文献尾注 |
| [第二章](thesis/chapters/ch02.md) | 三级标题、[合格率单图](thesis/figures/samples/pass-rates.svg)、行内公式、加权平均公式与解释性脚注 |
| [致谢](thesis/backmatter/acknowledgements.md)与[成果页](thesis/backmatter/achievements.md) | 直接使用清单指定的正文 Markdown，参考文献沿用[起步稿题录](../starter/thesis/backmatter/references.md) |
| [附录 A](thesis/appendices/appendix_a.md)与[附录 B](thesis/appendices/appendix_b.md) | 术语说明、带表注的清点记录、文献复引 |

Word 同时生成章节目次、图目录、表目录、页眉和页脚。源稿中的图件地址相对分章文件，合稿使用相对 `thesis/` 的地址。[素材清单](materials/figures.json)与源稿注释按图号对应。

## 复现双版 Word 与统计

从技能根目录运行，使用 PowerShell 7 和 Python 3.10 或更高版本。先按[模板说明](../../references/word.md)准备两份校方 DOCX，输入存放这两份文件的实际目录。[准备脚本](prepare.py)从[起步工程](../starter/manifest.json)取用清单和版式配置，在新的工作目录生成演示稿。模板保留原位。

~~~powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ("uestc-demo-" + [guid]::NewGuid())
$templates = (Resolve-Path -LiteralPath (Read-Host '校方模板目录')).Path
python -B -X utf8 assets/demo/prepare.py $work --templates $templates
$manifest = Join-Path $work 'manifest.json'
python -B -X utf8 scripts/export_editions.py --manifest $manifest --all-editions --embed-images --require-cover --stats-dir counts/report --format csv --format md
python -B -X utf8 scripts/export_editions.py --manifest $manifest --all-editions --embed-images --require-cover --check
$work
~~~

查看 `build/thesis.docx` 和 `build/thesis_no_appendix.docx`。第一章两张局部截图取自完整版。无附录版省去正文中的附录指引和两份附录。两版各嵌入三幅 SVG，含一幅单图和一组双面板分图。Word 的目录和页码需在阅读器中刷新域，字体及版本可能影响分页。导出与检查命令均不启动 Office。

在 `counts/report/index.html` 中展开 2.1 节，比较两个下级标题的直属与累计字数。各节点的数字和源位置可直接查看同目录的 `chapters.json`、`chapters.csv` 或 `chapters.md`。两版普通正文分别为 528 和 512 个汉字，附录另计 229 个汉字。

没有模板时，准备命令省略 `--templates $templates`，再用以下命令只生成合稿和统计。

~~~powershell
python -B -X utf8 scripts/export_editions.py --manifest $manifest --all-editions --assemble-only --stats-dir counts/report --format csv --format md
~~~

## 概览与报告截图

在技能目录沿用上面的 `$manifest`。以下命令在演示工作区新建第二章概览。文件已存在时请另选输出名。

~~~powershell
python -B -X utf8 scripts/overview.py --manifest $manifest --section 2 --output overview.md
~~~

[第二章源稿](thesis/chapters/ch02.md)在标题下用 `overview` 记录概述，2.2 节另有 `plan` 提醒。概览保留分章位置，合稿和 Word 省略这些编辑注释。

| 演示工作区的输出 | 对应预览 |
| --- | --- |
| `overview.md` | [标题、行号和写作提示](../screenshots/outline.png) |
| `generated/toc.md`、`generated/captions.md` | [全稿目录](../screenshots/directory.png) · [图表规划清单](../screenshots/captions.png) |
| `counts/report/index.html` | [展开正文后的双版字数](../screenshots/chapter-stats.png) |
| `validation/BODY_STATS.md`、`validation/WORD_AUDIT.md` | [成品正文统计](../screenshots/body-stats.png) · [核验表节选](../screenshots/word-audit.png) |

Markdown 截图使用本地预览样式，内容来自脚本输出。统计网页直接在浏览器中打开。Word 截图取自演示副本，在 Microsoft Word 中更新三类目录并重新分页，未保存回原始 DOCX。封面为虚构信息，授权页只显示空白签字栏所在局部。
