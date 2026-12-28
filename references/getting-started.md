# 安装、对话与命令行

**接续已有论文**时，在对话中选用技能并给出论文根的绝对路径即可。下例使用 `$` 选择技能，其他工具按各自的方式调用。

~~~text
$uestc-thesis-md "D:/论文工作区"
~~~

不用说明是否使用 Git，也不用逐个指定待读文件。只给路径时，助手从 `README.md` 的「接手」找到「下一步」，对照所需材料做[只读核对](iterations.md#从哪里接手)，报告实际结果、具体缺口和建议。另有明确任务时以该任务和授权范围为准。

只需一段文字时，从[材料与研究问题](#从材料到正文)开始。明确要建立新工程时再看[首次建稿](#首次建稿)。

[安装技能](#安装技能) · [首次建稿](#首次建稿) · [工作目录](#工作目录) · [修改已有稿](#对话用法) · [终端试用](#快速开始) · [选版](#选择导出版本) · [作者填写](private.md)

## 首次建稿

**论文根**放整个项目的接手入口。**工作目录**放清单、配置和可编辑分章。先选一种方式。两种方式使用相同的排版规则。一次小迭代可以只改一张表。一轮可包含多次小迭代，以共同验收目标完成为界。

| 选择 | 论文根的初始状态 | 工作目录 | 模板位置（相对论文根） |
| --- | --- | --- | --- |
| 按目录 `folders` | 新路径或空目录 | `turn01/work/`，以后按轮保存 | `shared/templates/` |
| 按 Git 管理 `git` | 已准备好的独立空 Git 仓库，仅有 `.git` | 仓库根，文件位置保持稳定 | `templates/` |

**如何区分两级进度**　目录模式在同一轮目录累积小迭代记录，收轮时保留该目录，下一轮才另建 `turn02/`。Git 模式每次小迭代做一次普通提交（commit），第 1 轮验收后给验收提交打唯一标签（tag）`thesis-turn-1`。第 2 轮沿用相同路径，验收后新建 `thesis-turn-2`，不移动旧标签。提交、打标签和推送都须分别得到明确授权。

可以在对话中直接请求建稿。下面的 `paper/` 是技能目录外的新路径。

~~~text
$uestc-thesis-md 在 paper/ 按目录建立第一轮分章工程。目标是让读者能从两组记录复算总体合格率。告诉我第一章在哪里写，保留待补项，不导出。
~~~

也可在技能根目录打开 PowerShell 7，使用 Python 3.10 或更高版本。下面是同一任务的建稿命令，选对话或终端其中一种即可。

~~~powershell
$root = Read-Host '新论文根的绝对路径，父目录须已存在'
python -B -X utf8 scripts/project.py init --root $root
~~~

默认 `--mode auto` 按表选择。上级目录属于 Git 仓库不会使普通子目录自动成为 Git 模式。要明确限定，可追加 `--mode folders` 或 `--mode git`。后者需要可用的 Git 和独立空仓库，脚本不会替你初始化 Git。仓库不能已有提交、引用、暂存内容、稀疏检出或 `.git` 之外的文件。如仓库已有文件，在原结构中继续写作。不要清空目录来运行 `init`。

**建稿成功后**，从根 `README.md` 的「接手」进入「下一步」。目录模式在 `turn01/README.md` 记第一轮目标，Git 模式在根页记录。先将目标、收轮条件和「下一步」的示例换成本轮任务。再按返回的清单打开相对清单目录的 `thesis/chapters/ch01.md`，将示例文字、图位和题录换成自己的材料。未核实的内容标为待补。模板目录初始为空，写作和单章检查无需校方模板。建稿没有冻结任何版本。如何在同一轮多次修改、留存成品和收轮，见[论文迭代与交接](iterations.md#一轮怎么做)。

## 辨认已有工程

先读指定目录的入口。若它是总导航，先沿其中明确指向当前项目的链接定位工作根，再判断结构，避免把同级历史轮目录当成活动稿。目录模式的工作根含各轮目录，Git 模式的工作根是论文仓库根。

仅在结构不明时，在技能根运行以下只读命令。参数传刚定位的工作根。Git 模式会查看本地收轮标签和第一父链，须在允许查看的范围内使用。只查一章时无需执行。

~~~powershell
$root = Read-Host '已定位的论文工作根绝对路径'
python -B -X utf8 scripts/project.py inspect --root $root --json
~~~

- `folders` 表示有按轮目录的结构，即便根是 Git 仓库也优先沿用。检查不会猜哪一轮在写，`manifest` 为空时沿根页的「接手」链接查找。
- `git` 使用根清单和根 README。`last_turn` 取当前第一父链上最近的本地[收轮标签](iterations.md#用提交记录一轮)，返回轮号 `number`、标签名 `tag` 和对应提交号 `commit`。普通提交、提交尾注和侧支上的标签不会触发收轮。若同一验收提交有多个轮次标签，检查会报错。脚本不联网获取标签，结果为空时回到根页核实。
- 既有 `single` 工程按原清单和同页说明继续。若同时存在根清单和轮目录，或无法识别结构，会返回 `unknown` 并以非零状态退出。按用户指定的源文件和交接记录定位，不运行初始化覆盖旧稿。

`inspect` 也可在建稿前预览模式。新路径或空目录会返回 `folders`，独立空仓库返回 `git`，此时还没有入口和清单。空目录或空仓库只表示可建稿，不能据此推断轮号或自动运行 `init`。两条命令都支持 `--json`，检查 `ok` 和 `reason` 后，再根据 `entry` 和 `manifest` 定位实际文件。路径应在技能目录外，使用实际目录，避开 `..` 和联接。识别目录不意味着可以读取全部文件。脚本不自动提交、打标签、推送或迁移论文。

## 从材料到正文

在对话中发送下面这条请求。若找不到技能，先看[安装说明](#安装技能)。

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

以下每条可单独发送。假设在论文根打开对话，目录模式以第一轮为例。Git 模式把 `turn01/work/manifest.json` 换为 `manifest.json`。已有工程沿用实际路径。

**只查一章**

~~~text
$uestc-thesis-md 只读 turn01/work/manifest.json 和其中的第一章，检查标题层级、公式和待补内容，标出文件名和行号，不打开其他分章。
~~~

**整稿预检**

~~~text
$uestc-thesis-md turn01/work/manifest.json 对应工程已整体脱敏，含致谢与科研成果。请只读检查全稿，列出引文、图表和公式问题的文件名、行号与修复建议，不改稿、不导出。
~~~

**统计**

~~~text
$uestc-thesis-md 请按 turn01/work/manifest.json 读取脱敏正文和附录，统计各章汉字数，附录单列，在新目录 counts/review/ 生成交互网页和 JSON。
~~~

**导出**

~~~text
$uestc-thesis-md 请按 turn01/work/manifest.json 核对整套脱敏稿和模板，嵌入已有本地图件，导出完整版 Word，报告成品路径、正文汉字数和待填项，保留已有输出。
~~~

输出路径相对清单目录。示例统计网页在 `counts/review/index.html`，完整版 Word 在 `build/thesis.docx`。已有工程以清单和配置为准。

## 工作目录

**先分清编辑源和输出。** 单个分章只含一章。分章工程用[清单](../assets/starter/manifest.json)指定题名、摘要、正文、附录和后置材料的文件与顺序。修改源文件后，装配脚本把它们合成一份 Markdown。Word 导出再结合版式配置和两份校方模板排版。合稿、目录、报告和 DOCX 都可由源文件生成，有独立修改或批注时先保留。

如果作者一直在同一个 Markdown 文件里维护题名、摘要、正文及后置部分，这份[完整单篇稿](word.md#单篇稿件)本身就是编辑源，不需要为它建立分章清单。

一个工作稿只维护一套分章和图片。下面展示加入演示图与装配结果后的工作目录内部。目录模式在 `turn01/work/` 下，Git 模式直接在仓库根。

~~~text
工作目录/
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

在 `thesis/chapters/ch01.md` 中用 `../figures/samples/group-a.svg` 引图。该路径相对分章所在目录，装配为 `thesis/draft.md` 时自动改为 `figures/samples/group-a.svg`。可[复现演示](../assets/demo/README.md)查看实际效果。图件按稳定主题分子目录，正文和附录可引用同一文件。各版从清单装配，合稿位于 `thesis/` 下。目录模式在清单同级配置中以 `../../shared/templates` 引用模板，Git 模式使用本地 `templates`。两种模式都按原始出处保留证据，插入论文的图件放在稿内。详见[图件路径](figures.md)和[跨稿归档](iterations.md#跨稿共享与归档)。

## 私有资料由作者在本机合入

真实题名和封面由[作者本人填写](private.md)。致谢和科研成果在清单指定的分章中，普通合稿和 Word 也会带入。交给 Agent 前先脱敏相关分章和衍生文件，不提供个人档案或实名成品。初始 `.gitignore` 已覆盖个人档案、模板与常用导出路径。提交前仍须核对实际文件，Word、个人档案和未脱敏材料不提交到公开仓库。

## 安装技能

下面的克隆命令需要 Git，运行脚本使用 Python 3.10 或更高版本。在**终端**执行下面的 PowerShell 7 命令，安装到当前用户的技能目录。若只供一个仓库使用，在仓库根目录将第一行的 `$HOME` 换成 `$PWD`。两种位置任选其一，已安装则跳过。若要用 Git 模式新建论文，请先用用户级安装，避免预先在空论文仓库写入技能目录。

~~~powershell
$skill = Join-Path $HOME '.agents/skills/uestc-thesis-md'
git clone https://github.com/WZ-Tong/uestc-thesis-md.git $skill
Test-Path -LiteralPath (Join-Path $skill 'SKILL.md')
~~~

最后一行应返回 `True`，表示技能根目录包含 [SKILL.md](../SKILL.md)。其他工具按各自的技能目录和调用方式配置。使用 Codex 时，可输入 `$` 选择技能，详见 [Codex 技能说明](https://developers.openai.com/codex/skills/)。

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

若只想试用命令，这段会新建临时目录模式工程并装配公开示例。已建好的工程无需再次初始化，改用其中的清单。装配会读取致谢等后置材料，请先确认整稿授权。

~~~powershell
$root = Join-Path ([IO.Path]::GetTempPath()) ("uestc-starter-" + [guid]::NewGuid())
python -B -X utf8 scripts/project.py init --root $root --mode folders
if ($LASTEXITCODE -ne 0) { throw '建稿失败，请核对目录' }
$work = Join-Path $root 'turn01/work'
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

从[电子科技大学研究生院的 2022 年修订版资料页](https://gr.uestc.edu.cn/info/1074/4090.htm)查找附件。下载后先按[文件名和指纹说明](word.md#模板文件名与指纹)核对 SHA-256，在线附件可能已有更新。若与已测模板不一致，先确认版式和适配情况。上例用目录模式，在 `$root/shared/templates/` 放入学术硕士封面及扉页 `uestc-master-cover.docx` 和中国学生论文撰写规范 `uestc-thesis-guidelines-zh.docx`。Git 模式则放在仓库根下的 `templates/` 目录，不提交模板。

这里沿用上一步的临时工作区。正式交付或重试时，先按[试导出说明](iterations.md#文件放在哪里)保留原输入和已有成品。已装配的合稿和目录等输出须全部存在且与当前源稿一致，否则请用新工作副本。第一条导出完整版并生成交互式分章统计，第二条只读核对已有成品。如需两版，在首次导出和后续复核时都加 `--all-editions`。目标 DOCX 须不存在，报告目录须为空或不存在，统计目录须为新路径。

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
