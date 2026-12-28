# 安装、对话与命令行

第一次使用时，先用一段材料写清一个结论。准备好问题和获准使用的记录即可，不需要建工程、下载模板或学习参数。读者能从正文找到计算依据和适用范围，这次写作就有了可交付的结果。

[安装技能](#安装技能) · [从材料到正文](#从材料到正文) · [修改已有稿](#对话用法) · [工作目录](#工作目录) · [终端试用](#快速开始) · [选版](#选择导出版本) · [作者填写](private.md)

## 从材料到正文

在 Codex 对话中发送下面这条请求。若找不到技能，先看[安装说明](#安装技能)。

~~~text
$uestc-thesis-md 甲组 12 件中 11 件合格，乙组 8 件中 7 件合格。请拟一个小节标题，用一段正文说明这 20 件样品的总体合格率为何不同于两组合格率的平均值。只用这些虚构记录，在对话中回答。
~~~

先看记录能回答什么。总体合格率让每件样品权重相同，组间平均值让每组权重相同。只有两组计数，无法据此判断哪种工艺更可靠。需要大纲时，可把「样品分组与记录」「组内合格率」「总体合格率与汇总方法」依次作为小节，分别说明数据从哪来、如何计算和结论能推广到哪里。

**可交付的正文示例**

> **总体合格率与汇总方法**
>
> 甲、乙两组合计 20 件样品，合格 18 件，总体合格率为 90.0%。若先分别计算两组的合格率，再对两组等权平均，结果为 89.6%。两组样品数不同，甲组占全部样品的 60%，在等权平均中却只占 50%。因此，按件汇总时应以两组的样品数为权重。

交付前用原始分数复算。两组合格率分别为 $11/12$ 和 $7/8$，先等权平均再舍入得到 89.6%。按件汇总得到 $18/20$，与按 12 件和 8 件加权的结果一致。只要一段文字时到这里即可。

若只有主题「样品合格率比较」，可以先提出研究问题「分组大小如何影响汇总结果」，拟出上述结构，标明需要各组总数、合格件数和判定标准。在记录到位前不要套用示例数值或虚构来源。

## 对话用法

### 已有稿件，改完一节就交付

下面假设用户已在 `work/` 中准备了[演示工程](../assets/demo/README.md)。已有论文请换成实际脱敏文件和对应证据。

~~~text
$uestc-thesis-md 可以读取 work/thesis/chapters/ch02.md 全章。只改 2.2 节首段，让读者看出 60% 和 40% 从何而来，保留公式和其他内容。只核对这一章，不导出。
~~~

1. 打开[第二章](../assets/demo/thesis/chapters/ch02.md#22-汇总方法)，从 2.1.1 节两组比例找到分母 12 和 8，再定位 2.2 节「汇总方法」。
2. 在工作副本中把权重来源写具体，例如「甲组 12 件、乙组 8 件，分别占全部 20 件样品的 60% 和 40%。」保留下方公式、编辑注释和附录指引。
3. 核对分母与合计，回读改动，按[单文件审读](review.md)复查该章。交付章节位置、修改理由、核验结果及未核范围。没有整稿授权时，不打开其他章验证交叉引用。

只有一节摘录时，直接在摘录上处理。单文件审读会读完整文件，不能用来限制到某一节。

### 按需选择其他任务

以下每条可单独发送。新建时用空目录，读取现有稿时说明授权和脱敏范围。

**新建**

~~~text
$uestc-thesis-md 请用公开起步示例在 work/ 新建脱敏分章工程，保留空白封面字段和待绘图位，说明各章在哪里编辑。
~~~

**只查一章**

~~~text
$uestc-thesis-md 只读 work/manifest.json 和其中的第一章，检查标题层级、公式和待补内容，标出文件名和行号，不打开其他分章。
~~~

**整稿预检**

~~~text
$uestc-thesis-md work/manifest.json 对应工程已整体脱敏，含致谢与科研成果。请只读检查全稿，列出引文、图表和公式问题的文件名、行号与修复建议，不改稿、不导出。
~~~

**统计**

~~~text
$uestc-thesis-md 请按 work/manifest.json 读取脱敏正文和附录，统计各章汉字数，附录单列，在新目录 counts/review/ 生成交互网页和 JSON。
~~~

**导出**

~~~text
$uestc-thesis-md 请按 work/manifest.json 核对整套脱敏稿和模板，嵌入已有本地图件，导出完整版 Word，报告成品路径、正文汉字数和待填项，保留已有输出。
~~~

起步工程的示例统计网页在 `work/counts/review/index.html`，完整版 Word 在 `work/build/thesis.docx`。已有工程以清单和配置为准。

## 工作目录

**先分清编辑源和输出。** 单个分章只含一章。分章工程用[清单](../assets/starter/manifest.json)指定题名、摘要、正文、附录和后置材料的文件与顺序。修改源文件后，装配脚本把它们合成一份 Markdown。Word 导出再结合版式配置和两份校方模板排版。合稿、目录、报告和 DOCX 都可由源文件生成，有独立修改或批注时先保留。

如果作者一直在同一个 Markdown 文件里维护题名、摘要、正文及后置部分，这份[完整单篇稿](word.md#单篇稿件)本身就是编辑源，不需要为它建立分章清单。

一个工作稿只维护一套分章和图片。下图以起步工程为例，加入演示图片和装配结果后，目录如下。

~~~text
work/
├─ manifest.json               分章顺序、版别与输出
├─ word_config.json            模板、样式与默认路径
├─ thesis/
│  ├─ frontmatter/             题名、摘要等
│  ├─ chapters/ch01.md         正文，每章一份
│  ├─ appendices/              appendix_a.md、appendix_b.md
│  ├─ backmatter/              致谢、参考文献、科研成果
│  ├─ figures/samples/         示例 SVG，按主题分组
│  └─ draft.md                 生成的合稿
├─ materials/figures.json      图件说明
└─ build/                      导出的 Word
~~~

在 `thesis/chapters/ch01.md` 中用 `../figures/samples/group-a.svg` 引图。该路径相对分章所在目录，装配为 `thesis/draft.md` 时自动改为 `figures/samples/group-a.svg`。可[复现演示](../assets/demo/README.md)查看实际效果。图件按稳定主题分子目录，正文和附录可引用同一文件。各版从清单装配，合稿位于 `thesis/` 下。校方模板和原始证据可在迭代根共享，插入论文的文件须保留在稿内。详见[图件路径](figures.md)和[跨稿归档](iterations.md#跨稿共享与归档)。

## 私有资料由作者在本机合入

真实题名和封面由[作者本人填写](private.md)。致谢和科研成果在清单指定的分章中，普通合稿和 Word 也会带入。交给 Agent 前先脱敏相关分章和衍生文件，不提供个人档案或实名成品。

## 安装技能

准备 Git 和 Python 3.10 及以上版本。在**终端**执行下面的 PowerShell 7 命令，安装到当前用户的技能目录。若只供一个仓库使用，在仓库根目录将第一行的 `$HOME` 换成 `$PWD`。两种位置任选其一，已安装则跳过。

~~~powershell
$skill = Join-Path $HOME '.agents/skills/uestc-thesis-md'
git clone https://github.com/WZ-Tong/uestc-thesis-md.git $skill
Test-Path -LiteralPath (Join-Path $skill 'SKILL.md')
~~~

最后一行应返回 `True`，表示技能根目录包含 [SKILL.md](../SKILL.md)。在 Codex 中输入 `$` 选择技能，若未识别再重启 Codex。详见 [Codex 技能说明](https://developers.openai.com/codex/skills/)。

## 快速开始

以下是在终端体验单章检查和装配的可选步骤。不需要个人档案。用 PowerShell 7 在技能根目录运行。沿用安装变量时可执行 `Set-Location -LiteralPath $skill`。命令显式传入文件路径，不依赖 `THESIS_*` 环境变量。脚本仅需 Python 标准库。

### 1. 不用校方模板，先读一节

从[公开起步稿的 1.1 节](../assets/starter/thesis/chapters/ch01.md#11-研究背景)开始。下面的[单章检查](review.md)只打开清单和第一章，按行提示标题层级、公式和待补内容。换用自己的工程时按授权选章。

~~~powershell
python -B -X utf8 scripts/review.py --manifest assets/starter/manifest.json --chapter 1
~~~

只允许打开单个分章文件时，改用 `review.py --source 文件路径`，它会读完指定文件。只允许读一节时，直接查看获准的原文片段。

起步稿刻意保留空图和待填段落。能从提示定位到第一章的原文，就完成了这一轮检查。需要整稿核验时另看[项目预检](checks.md)，仅在获准读取全部材料时使用。

### 2. 在独立工作目录装配完整版 Markdown

本次试运行把公开示例输入复制到新的临时目录，脚本留在安装目录。正式建稿只取所需的示例和配置。已有稿件沿用自己的清单，先保留独立修改和历史输出。

~~~powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ("uestc-starter-" + [guid]::NewGuid())
Copy-Item -LiteralPath assets/starter -Destination $work -Recurse
$manifest = Join-Path $work 'manifest.json'
$work
python -B -X utf8 scripts/export_editions.py --manifest $manifest --assemble-only
~~~

打开 `$work` 下的 `thesis/draft.md` 阅读完整版。需要两版时，给上面的装配命令加 `--all-editions`，起步示例还会生成 `thesis/draft_no_appendix.md`。两版共用同一组分章。

在源文件中记录写作提示、附录指引和引文时，可参考下面的片段。不要把它直接追加到现有章节。

~~~markdown
## 1.1 研究背景
<!-- overview: 说明样品编号与分组的关系。 -->
<!-- plan: 对照原始记录复核两组数量。 -->

样品按编号分组[^ref-01]。<!-- appendix-only -->术语说明见附录A。<!-- /appendix-only -->
~~~

`overview` 与 `plan` 只留在源稿。附录说明仅进入完整版。`[^ref-01]` 对应文献源表的 `[1]`，装配时按首次引用排序，导出时生成文献尾注。

### 3. 准备模板，导出 DOCX

从[电子科技大学研究生院的 2022 年修订版资料页](https://gr.uestc.edu.cn/info/1074/4090.htm)查找附件。下载后先按[文件名和指纹说明](word.md#模板文件名与指纹)核对 SHA-256，在线附件可能已有更新。若与已测模板不一致，先确认版式和适配情况。在 `$work/templates/` 放入学术硕士封面及扉页 `uestc-master-cover.docx` 和中国学生论文撰写规范 `uestc-thesis-guidelines-zh.docx`。也可在工作配置中指向已有共享模板。

沿用上一步的工作区。已装配的合稿和目录等输出须全部存在且与当前源稿一致，否则请用新工作副本。第一条导出完整版并生成交互式分章统计，第二条只读核对已有成品。如需两版，在首次导出和后续复核时都加 `--all-editions`。目标 DOCX 须不存在，报告目录须为空或不存在，统计目录须为新路径。

~~~powershell
python -B -X utf8 scripts/export_editions.py --manifest $manifest --strict-cover --stats-dir counts/release
python -B -X utf8 scripts/export_editions.py --manifest $manifest --strict-cover --check
~~~

| 版本 | Word 文件 | 核验摘要 |
| --- | --- | --- |
| 完整版（默认） | `build/thesis.docx` | `validation/edition.json` |
| 无附录版（选中时） | `build/thesis_no_appendix.docx` | `validation/no_appendix/edition.json` |

以上路径相对示例工作区。`--strict-cover` 检查封面容量，允许示例信息留空。要嵌入已有的本地图件，请给导出和复核都加 `--embed-images`。脚本离线核对文档结构、引用和图件，不启动 Word。实际分页、字体和域刷新结果仍需作者在本机确认。

## 不导出 Word 也能比较章节字数

统计读取清单列出的所有正文。选中任一含附录版时还会读取全部附录。`--section` 仅筛选结果。第一条显示完整版统计 JSON，第二条用 Markdown 列出第 1.1 节及其子节。第三条沿用第 2 步的 `$manifest`，在工作稿内新建 `counts/review-1/`，写出两版对照网页、JSON、CSV 与 Markdown。

~~~powershell
python -B -X utf8 scripts/export_editions.py --manifest assets/starter/manifest.json --stats-only
python -B -X utf8 scripts/chapter_stats.py --manifest assets/starter/manifest.json --section 1.1 --format md
python -B -X utf8 scripts/chapter_stats.py --manifest $manifest --all-editions --out-dir counts/review-1 --format csv --format md
~~~

用浏览器打开 `index.html`，搜索标题、展开章节或切换「仅直属」与「含下级」。附录单列。脚本或 AI 可直接读同目录的 `chapters.json`，按节点查字数、段数、两版差值与源行范围。报告不含原段落和写作计划，分享前仍需检查标题与文件名。详见[分章统计与数据字段](chapter-stats.md)。

普通 Word 导出始终生成基于成品的 `body_stats.json` 和 `BODY_STATS.md`。`--stats-dir` 生成的报告按分章 Markdown 计算，也可与 `--assemble-only`、`--stats-only` 搭配。详见[导出组合](editions.md#选择产物)。

## 公式写在哪一行

行内关系完整写作 `$n=a+b$`。需要独立成行时，使用单行双美元符并给出编号，例如 `$$ n=a+b \tag{1-1} $$`。分章装配、预览同步、Word 生成及相应的只读复核都会检查[公式写法](markdown.md#表格及公式)。请按报错行号回到源稿修正。

## 选择导出版本

[清单](../assets/starter/manifest.json)须有 `editions`。装配、Word 导出、分章统计和作者导出默认选择唯一的 `include_appendices: true` 项。没有或有多个含附录版时，请明确选择。版本名由清单定义。

`assemble_md.py` 每次只装配一个版本，最多传一次 `--edition`，不支持 `--all-editions`。多版 Markdown 装配请用 `export_editions.py --assemble-only`。下表适用于 `export_editions.py`、`chapter_stats.py` 和作者检查与导出。

| 需要的版本 | 添加到命令末尾的参数 |
| --- | --- |
| 仅完整版 | 无 |
| 指定某一版 | `--edition no_appendix`，换成清单中的键 |
| 选定多个版本 | 重复使用 `--edition`，每次写一个不同键 |
| 全部版本 | `--all-editions`，与 `--edition` 互斥 |

## 写作与核验

| 任务 | 说明 |
| --- | --- |
| 组织分章、题名与文献 | [Markdown 语法与引用](markdown.md) · [分章概览与定位](overview.md) |
| 核对标记、路径与图件 | [单章审读](review.md) · [项目检查](checks.md) · [插图、分图与裁边](figures.md) |
| 导出与统计 | [多版本装配](editions.md) · [单稿导出、域与正文汉字数](word.md) |
| 延续已有稿件 | [版本归档、审阅交接与逐条回应](iterations.md) |
