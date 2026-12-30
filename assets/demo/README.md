# 样品分组与合格率分析（排版示例）

用一篇虚构短稿对照 Markdown 源文件、合稿、成品和统计。只想了解效果时，直接打开[第一章](chapters/ch01.md)、[第二章](chapters/ch02.md)和[首页截图](../../README.md#word-排版效果)，无需准备模板或个人档案。复现时只用本仓库的公开材料，生成 Word 才需要校方模板。

## 从哪里看起

1. [第一章表 1-1](chapters/ch01.md#12-合格率计算)给出虚构记录。甲组 12 件中 11 件合格，乙组 8 件中 7 件合格。由此可复算总体合格率为 90.0%。
2. [第二章 2.2 节](chapters/ch02.md#22-汇总方法)解释为何两组等权平均得到 89.6%，并用编号公式说明加权方法。
3. 比较 1.2 节和 2.2 节中的附录指引。默认稿保留指引和两份附录。额外选择无附录版后，可对照删去指引和附录的结果。复现后，两版普通正文应分别为 528 和 512 个汉字，附录另计 229 个汉字。

| 位置 | 示例内容 |
| --- | --- |
| [题名](frontmatter/title.md)与[封面设置](format.json) | 中英文题名、示例作者与导师、校方模板上的信息栏 |
| [中文摘要](frontmatter/abstract_zh.md)与[英文摘要](frontmatter/abstract_en.md) | 四组对应关键词、[主要符号](frontmatter/symbols.md)、[缩略词](frontmatter/abbreviations.md) |
| [第一章](chapters/ch01.md) | [并排分图与总题](../screenshots/word-panels.png)、[三线表与编号公式](../screenshots/word-table-equation.png)、交叉引用和上标文献尾注 |
| [第二章](chapters/ch02.md) | 三级标题、[合格率单图](figures/samples/pass-rates.svg)、行内公式、加权平均公式与解释性脚注 |
| [致谢](backmatter/acknowledgements.md)与[成果页](backmatter/achievements.md) | 直接使用清单指定的正文 Markdown，参考文献沿用[起步稿文献库](../starter/references/metadata.json) |
| [附录 A](appendices/appendix_a.md)与[附录 B](appendices/appendix_b.md) | 术语说明、带表注的清点记录、文献复引 |

Word 同时生成章节目次、图目录、表目录、页眉和页脚。源稿中的图件地址相对分章文件，合稿使用相对演示工作区根目录的地址。[素材清单](figures/index.json)与源稿注释按图号对应。

## 默认只生成含附录稿

在技能根目录创建演示副本并装配。无需模板，合稿写入 `draft.md`，统计数据写入 `counts/report/chapters.json`。如需 Word，按下文准备校方模板，默认成品为 `build/thesis.docx`。

~~~powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ("uestc-demo-" + [guid]::NewGuid())
python -B -X utf8 assets/demo/prepare.py $work
python -B -X utf8 scripts/export_editions.py --manifest (Join-Path $work 'manifest.json') --assemble-only --stats-dir counts/report
$work
~~~

## 复现双版 Word 与统计

需要对照无附录版时，在新演示目录上执行 `prepare.py` 并加 `--with-no-appendix`。脚本只向演示副本的清单加入[无附录版定义](no_appendix.json)。`--all-editions` 会导出清单中已定义的全部版本。

在技能根目录用 PowerShell 7 和 Python 3.10 或更高版本运行。下面两条路径任选其一。[准备脚本](prepare.py)从[起步工程](../starter/manifest.json)读取清单和版式配置，加入第二章、示例封面和图件，创建独立工作副本。各段末尾显示工作目录，以下输出路径相对该目录。

### 只看合稿和统计

不需要模板。将下面一段复制到终端。

~~~powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ("uestc-demo-" + [guid]::NewGuid())
python -B -X utf8 assets/demo/prepare.py $work --with-no-appendix
$manifest = Join-Path $work 'manifest.json'
python -B -X utf8 scripts/export_editions.py --manifest $manifest --all-editions --assemble-only --stats-dir counts/report --format csv --format md
$work
~~~

打开 `draft.md` 和 `draft_no_appendix.md` 比较两版。再到 `counts/report/chapters.md` 查阅 2.1 节，核对下级标题、直属与累计字数。相同数据可在同目录的 `chapters.json`、`chapters.csv`、`chapters.md` 中查阅。不需要 Word 时到这里即可。

### 同时生成 Word

先按[模板说明](../../references/word.md#模板文件名与指纹)核对两份校方 DOCX 的文件名和指纹。运行时输入存放模板的实际目录。模板保留原位，演示配置会记录绝对路径。对外分享时使用仓库中的公开素材，避免泄露本机路径。

~~~powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ("uestc-demo-" + [guid]::NewGuid())
$templates = (Resolve-Path -LiteralPath (Read-Host '校方模板目录')).Path
python -B -X utf8 assets/demo/prepare.py $work --with-no-appendix --templates $templates
$manifest = Join-Path $work 'manifest.json'
python -B -X utf8 scripts/export_editions.py --manifest $manifest --all-editions --embed-images --require-cover --stats-dir counts/report --format csv --format md
python -B -X utf8 scripts/export_editions.py --manifest $manifest --all-editions --embed-images --require-cover --check
$work
~~~

除合稿和统计外，打开 `build/thesis.docx` 和 `build/thesis_no_appendix.docx`，对照封面、分图、公式与附录。两版都嵌入三幅 SVG，包括一幅单图和一组双面板分图。封面姓名、编号、日期和致谢均为演示文字。

双版示例中省略 `--all-editions` 时也只导出含附录稿。`--require-cover` 要求配置中必填项已填，演示稿已提供虚构信息。导出和核验都不启动 Office，实际分页受字体和 Word 版本影响。

## 概览与报告截图

在技能目录沿用上面的 `$manifest`。以下命令读取演示稿的两章正文和全部附录，在演示工作区新建第二章概览。文件已存在时请另选输出名。

~~~powershell
python -B -X utf8 scripts/overview.py --manifest $manifest --section 2 --output overview.md
~~~

[第二章源稿](chapters/ch02.md)在标题下用 `overview` 写导读，交代本节主要讲什么、从哪里讲到哪里，2.2 节另有 `plan` 提醒。概览保留分章位置，合稿和 Word 省略这些编辑注释。

| 演示工作区的输出 | 对应预览 |
| --- | --- |
| `overview.md` | [标题、行号和写作提示](../screenshots/outline.png) |
| `generated/toc.md`、`generated/captions.md` | [全稿目录](../screenshots/directory.png) · [图表规划清单](../screenshots/captions.png) |
| `counts/report/chapters.json` | [展开正文后的双版字数](../screenshots/chapter-stats.png) |
| `validation/BODY_STATS.md`、`validation/WORD_AUDIT.md` | [成品正文统计](../screenshots/body-stats.png) · [核验表节选](../screenshots/word-audit.png) |

`validation/` 中的成品报告需要完成 Word 导出。Markdown 截图使用本地预览样式，内容来自脚本输出。统计截图为历史示例，现行查看器按提交读取数据。Word 截图取自演示副本，在 Microsoft Word 中更新三类目录并重新分页，未保存回原始 DOCX。封面为虚构信息，授权页只显示空白签字栏所在局部。
