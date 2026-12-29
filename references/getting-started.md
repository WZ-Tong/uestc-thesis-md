# 安装、对话与命令行

**接续已有论文**时，在对话中选用技能并给出论文根的绝对路径即可。下例使用 `$` 选择技能，其他工具按各自的方式调用。

~~~text
$uestc-thesis-md "D:/论文工作区"
~~~

不用说明是否使用 Git，也不用逐个指定待读文件。只给路径时，助手从 `README.md` 的「接手」找到「下一步」，对照所需材料做[只读核对](iterations.md#从哪里接手)，报告实际结果、具体缺口和建议。另有明确任务时以该任务和授权范围为准。

只需一段文字时，从[材料与研究问题](#从材料到正文)开始。明确要建立新工程时再看[首次建稿](#首次建稿)。

[安装技能](#安装技能) · [首次建稿](#首次建稿) · [工作目录](#工作目录) · [修改已有稿](#对话用法) · [终端试用](#快速开始) · [选版](#选择导出版本) · [作者填写](private.md)

已有正文或旧工程可先[预览迁移](migration.md)。

## 首次建稿

用户尚未说明时，Agent先问一次采用[哪种模板](word-config.md#学位类型)。学术学位选 `academic`，专业学位设有领域选 `professional-field`，未设领域选 `professional`。建稿必须明确选择。后续构建读取 `word_config.json`，无需再次传参。

一篇论文使用一个独立 Git 仓库。使用 Git、Python 3.10 或更高版本。给 Agent 一句即可。

~~~text
$uestc-thesis-md 新建论文 "D:/论文工作区"
~~~

确认父目录存在，目标在技能目录外，是新路径、空目录或仅有 `.git` 的独立空仓库。在技能根执行以下命令。已有内容时先找入口，不清空、不覆盖。

~~~powershell
$root = Read-Host '新论文根的绝对路径'
$degree = Read-Host '确认的模板类型（academic / professional-field / professional）'
python -B -X utf8 scripts/project.py init --root $root --degree $degree --json
~~~

脚本初始化或复用 Git，创建根 README、交接页 HANDOFF.md、分章清单、配置、示例分章、图件目录和忽略规则。核对 `degree` 与 `word_config.json` 的学位类型是否一致，再查 `ok`、`entry`、`handoff`、`manifest` 和 `git status --short`。用实际研究问题替换交接页的目标、收轮条件和下一步。第一章从 `source/chapters/ch01.md` 开始。替换示例文字、图位和题录，未核实的内容标为待补。首次建稿安装项目 Git 应跟踪的静态 [查看器](iterations.md#如何查阅历次交付) `build/index.html`，本机另生成 `index.json` 和 `data.js`。尚未提交时版本列表为空。具体意见写进相应小节的 [`plan` 注释](overview.md#写概述与计划)，跨节问题记在 `HANDOFF.md`。写作与单章检查无需模板。需要在本机提交后自动编译时，先核实[授权与启用条件](iterations.md#本机自动构建)。

完成一次可复核的工作后按[提交与编译](iterations.md#每次提交的成品)留存。初始示例不算论文冻结稿。首次建稿无需联网、提交或打标签。

## 辨认已有工程

先读指定目录 README 中的「接手」，若有总导航，沿明确链接进入当前论文仓库。结构不明时在技能根只读检查，`--root` 指向含清单的仓库根。

~~~powershell
$root = Read-Host '论文仓库根的绝对路径'
python -B -X utf8 scripts/project.py inspect --root $root --json
~~~

先看 `ok` 和 `reason`，再从 `entry` 和 `manifest` 找到入口及清单。当前进度以交接页和[验收提交](iterations.md#用提交记录一轮)为准。可选的短版本号仅供定位。识别失败不要运行初始化覆盖旧稿。检查不会联网、迁移或提交。只读单章无需检查整个仓库。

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
$uestc-thesis-md 可以读取 work/chapters/ch02.md 全章。只改 2.2 节首段，让读者看出 60% 和 40% 从何而来，保留公式和其他内容。只核对这一章，不导出。
~~~

1. 打开[第二章](../assets/demo/chapters/ch02.md#22-汇总方法)，从 2.1.1 节两组比例找到分母 12 和 8，再定位 2.2 节「汇总方法」。
2. 在工作副本中把权重来源写具体，例如「甲组 12 件、乙组 8 件，分别占全部 20 件样品的 60% 和 40%。」保留下方公式、编辑注释和附录指引。
3. 核对分母与合计，回读改动，按[单文件审读](review.md)复查该章。交付章节位置、修改理由、核验结果及未核范围。没有整稿授权时，不打开其他章验证交叉引用。

只有一节摘录时，直接在摘录上处理。单文件审读会读完整文件，不能用来限制到某一节。

### 按需选择其他任务

以下示例均在论文仓库根发起。

**只查一章**

~~~text
$uestc-thesis-md 只读 manifest.json 和其中的第一章，检查标题层级、公式和待补内容，标出文件名和行号，不打开其他分章。
~~~

**整稿预检**

~~~text
$uestc-thesis-md manifest.json 对应工程已整体脱敏，含致谢与科研成果。请只读检查全稿，列出引文、图表和公式问题的文件名、行号与修复建议，不改稿、不导出。
~~~

**统计**

~~~text
$uestc-thesis-md 请按 manifest.json 读取脱敏正文和附录，统计各章汉字数，附录单列，在新目录 counts/review/ 生成分章统计 JSON。
~~~

**导出**

~~~text
$uestc-thesis-md 请按 manifest.json 核对整套脱敏稿和模板，嵌入已有本地图件，导出完整版 Word，报告成品路径、正文汉字数和待填项，保留已有输出。
~~~

输出路径相对清单目录。示例统计数据在 `counts/review/chapters.json`，完整版 Word 在 `build/thesis.docx`。已有工程以清单和配置为准。

## 工作目录

**先分清编辑源和输出。** 单个分章只含一章。分章工程用[清单](../assets/starter/manifest.json)指定题名、摘要、正文、附录和后置材料的文件与顺序。修改源文件后，装配脚本把它们合成一份 Markdown。Word 导出再结合版式配置和两份校方模板排版。合稿、目录、报告和 DOCX 都可由源文件生成，有独立修改或批注时先保留。

如果作者一直在同一个 Markdown 文件里维护题名、摘要、正文及后置部分，这份[完整单篇稿](word.md#单篇稿件)本身就是编辑源，不需要为它建立分章清单。

同一套输入用于历次提交和不同导出版别。下图为新建项目及加入材料、编译后的常用路径。公开示例直接使用示例目录的清单。

~~~text
论文仓库/
├─ README.md                   接手与导航
├─ HANDOFF.md                  目标、下一步与修订记录
├─ .gitignore                  本机档案、模板与产物
├─ manifest.json               分章顺序、版别与输出
├─ word_config.json            版式预设与本稿设置
├─ source/                     论文文字与配套设置
│  ├─ table-widths.json        可选，仅列宽例外
│  ├─ section-checks.json      可选，各章必备的二级标题
│  ├─ frontmatter/             题名和摘要等
│  ├─ chapters/ch01.md         正文，每章一份
│  ├─ appendices/              附录分章
│  └─ backmatter/              致谢、参考文献标题和科研成果
├─ figures/                    入稿图和可编辑母版按主题分组
│  └─ sources.json             有需要时登记图件与母版指纹
├─ references/                 参考文献
│  ├─ metadata.json            唯一可编辑的文献目录
│  └─ <引用键>.pdf             本机文献原件
└─ build/                      本机成品
   ├─ index.html               跨版本查阅入口，随 Git 保存
   ├─ index.json               本机机器索引
   ├─ data.js                  离线查阅数据，不提交
   ├─ complete/                按需另存的完整稿和回执
   ├─ overview/                 按需生成的工作稿提纲与概述
   ├─ profile.example.json     本机虚构示例，不填写、不提交
   └─ <提交号前12位>/           每次提交独立保留
~~~

按[版式文件分工](word-config.md)添加本稿设置，列宽和章节检查仅在需要时创建并引用。

根目录的忽略规则只列出本项目的作者资料、模板、文献 PDF 与生成物。添加其他格式的受限材料时先检查授权和路径，提交前逐项确认差异。

在 `source/chapters/ch01.md` 中用 `../../figures/samples/group-a.svg` 引图。地址相对分章目录，装配为根目录下的 `draft.md` 时自动改为 `figures/samples/group-a.svg`。可[复现演示](../assets/demo/README.md)查看实际效果。图件按稳定主题分子目录，正文和附录可引用同一文件。直接使用原始导出时无需重复备份同字节图片。修改过的版本应能追溯原件和处理过程。原始证据按出处保留，插入论文的图件放在仓库内。详见[图件路径](figures.md)和[跨稿归档](iterations.md#跨稿共享与归档)。

## 私有资料由作者在本机合入

新建和迁入工程生成 `build/profile.example.json`，自动忽略 `/profile.json`，不会创建真实档案。封面字段由预设定义，根配置不填个人资料。作者按[本机填写步骤](private.md)另存并替换示例值。作者检查和导出优先用项目根的 `profile.json`，仅在缺失时回退到 `~/.uestc/profile.json`。本机Word构建和钩子只用项目根档案，保留示例并报告数量。修改档案后加 `--preview`，排除档案加 `--public-cover`。

`status.py`、`project.py inspect` 和整稿预检会核对项目档案的 Git 保护。致谢和科研成果分章受 Git 跟踪，普通合稿和 Word 也会带入。提交、共享或交给 Agent 前先脱敏分章和衍生文件，个人档案和实名成品留在本机。

## 安装技能

下面的克隆命令需要 Git，运行脚本使用 Python 3.10 或更高版本。在**终端**执行下面的 PowerShell 7 命令，安装到当前用户的技能目录。已安装时直接用 Harness 中的技能，无需在论文仓库内另装副本。

~~~powershell
$skill = Join-Path $HOME '.agents/skills/uestc-thesis-md'
git clone https://github.com/WZ-Tong/uestc-thesis-md.git $skill
Test-Path -LiteralPath (Join-Path $skill 'SKILL.md')
~~~

最后一行应返回 `True`，表示技能根目录包含 [SKILL.md](../SKILL.md)。其他工具按各自的技能目录和调用方式配置。使用 Codex 时，可输入 `$` 选择技能，详见 [Codex 技能说明](https://developers.openai.com/codex/skills/)。

## 快速开始

以下是在终端体验单章检查和装配的可选步骤。不需要个人档案。用 PowerShell 7 在技能根目录运行。沿用安装变量时可执行 `Set-Location -LiteralPath $skill`。命令显式传入文件路径，不依赖 `THESIS_*` 环境变量。写作与 Word 导出只需 Python 标准库，建项和提交查询另需 Git。[位图印前筛查](figures.md#印前筛查)另需 Pillow 与 NumPy。

### 1. 不用校方模板，先读一节

从[公开起步稿的 1.1 节](../assets/starter/chapters/ch01.md#11-研究背景)开始。下面的[单章检查](review.md)只打开清单和第一章，按行提示标题层级、公式和待补内容。换用自己的工程时按授权选章。

~~~powershell
python -B -X utf8 scripts/review.py --manifest assets/starter/manifest.json --chapter 1
~~~

只允许打开单个分章文件时，改用 `review.py --source 文件路径`，它会读完指定文件。只允许读一节时，直接查看获准的原文片段。

起步稿刻意保留空图和待填段落。能从提示定位到第一章的原文，就完成了这一轮检查。需要整稿核验时另看[项目预检](checks.md)，仅在获准读取全部材料时使用。

### 2. 在独立工作目录装配完整版 Markdown

若只想试用命令，这段会新建临时 Git 仓库并装配公开示例。已建好的工程无需再次初始化，改用其中的清单。装配会读取致谢等后置材料，请先确认整稿授权。

~~~powershell
$root = Join-Path ([IO.Path]::GetTempPath()) ("uestc-starter-" + [guid]::NewGuid())
python -B -X utf8 scripts/project.py init --root $root --degree academic  # 仅作公开学术学位示例
if ($LASTEXITCODE -ne 0) { throw '建稿失败，请核对目录' }
$work = $root
$manifest = Join-Path $work 'manifest.json'
$work
python -B -X utf8 scripts/export_editions.py --manifest $manifest --assemble-only
~~~

打开 `$work` 下的 `draft.md` 阅读完整版。再次装配若提示派生稿与源稿不一致，先保留其中独立修改。确认派生稿可替换后，按[单版装配](markdown.md#分章装配与预览)用 `assemble_md.py` 逐版更新。

在源文件中记录写作提示、附录指引和引文时，可参考下面的片段。不要把它直接追加到现有章节。

~~~markdown
## 1.1 研究背景
<!-- overview: 说明样品编号与分组的关系。 -->
<!-- plan: 对照原始记录复核两组数量。 -->

样品按编号分组[^ref-uestc-thesis]。<!-- appendix-only -->术语说明见附录A。<!-- /appendix-only -->
~~~

`overview` 与 `plan` 只留在源稿。附录说明仅进入完整版。`[^ref-uestc-thesis]` 对应[文献库](library.md)中的 `uestc-thesis`，装配时按首次引用排序，导出时生成文献尾注。

### 3. 准备模板，导出 DOCX

从[电子科技大学研究生院的 2022 年修订版资料页](https://gr.uestc.edu.cn/info/1074/4090.htm)查找附件。下载后先按[文件名和指纹说明](word.md#模板文件名与指纹)核对 SHA-256，在线附件可能已有更新。若与已测模板不一致，先确认版式和适配情况。在技能安装目录的 `assets/templates/` 放入所选封面及扉页（学术学位用 `uestc-master-cover.docx`，专业学位用 `uestc-professional-master-cover.docx`）和中国学生论文撰写规范 `uestc-thesis-guidelines-zh.docx`。模板不提交。

这里沿用上一步的临时工作区。正式交付或重试时，先按[试导出说明](iterations.md#文件放在哪里)保留原输入和已有成品。已装配的合稿和目录等输出须全部存在且与当前源稿一致，否则请用新工作副本。第一条导出完整版并生成分章统计 JSON，第二条只读核对已有成品。目标 DOCX 须不存在，报告目录须为空或不存在，统计目录须为新路径。

~~~powershell
python -B -X utf8 scripts/export_editions.py --manifest $manifest --strict-cover --stats-dir counts/release
python -B -X utf8 scripts/export_editions.py --manifest $manifest --strict-cover --check
~~~

| 版本 | Word 文件 | 核验摘要 |
| --- | --- | --- |
| 清单原版（含附录） | `build/待填中文题名.docx` | `validation/edition.json` |

以上路径相对示例工作区。`--strict-cover` 检查封面容量，允许示例信息留空。要嵌入已有的本地图件，请给导出和复核都加 `--embed-images`。脚本离线核对文档结构、引用和图件，不启动 Word。实际分页、字体和域刷新结果仍需作者在本机确认。

## 不导出 Word 也能比较章节字数

统计读取清单列出的所有正文。选中任一含附录版时还会读取全部附录。`--section` 仅筛选结果。第一条显示完整版统计 JSON，第二条用 Markdown 列出第 1.1 节及其子节。第三条沿用第 2 步的 `$manifest`，在工作稿内新建 `counts/review-1/`，写出分章统计 JSON、CSV 与 Markdown。

~~~powershell
python -B -X utf8 scripts/export_editions.py --manifest assets/starter/manifest.json --stats-only
python -B -X utf8 scripts/chapter_stats.py --manifest assets/starter/manifest.json --section 1.1 --format md
python -B -X utf8 scripts/chapter_stats.py --manifest $manifest --out-dir counts/review-1 --format csv --format md
~~~

按提交编译后，在项目的 `build/index.html?view=chapters` 查看字数树。单独统计可读 `chapters.json`，按节点查字数、段数和来源。详见[分章统计与数据字段](chapter-stats.md)。

普通 Word 导出始终生成基于成品的 `body_stats.json` 和 `BODY_STATS.md`。`--stats-dir` 生成的报告按分章 Markdown 计算，也可与 `--assemble-only`、`--stats-only` 搭配。详见[导出组合](editions.md#选择产物)。

## 公式写在哪一行

行内关系完整写作 `$n=a+b$`。需要独立成行时，使用单行双美元符并给出编号，例如 `$$ n=a+b \tag{总数} $$`。分章装配、预览同步、Word 生成及相应的只读复核都会检查[公式写法](markdown.md#表格及公式)。请按报错行号回到源稿修正。

## 选择导出版本

[日常构建](editions.md#日常构建与完整稿)仅保留正文目录，隐藏图目录、表目录、主要符号表、缩略词表和附录。加 `--complete` 可另存完整稿。新建清单只含一份保留附录的稿件。新建工程用 `word_config.json` 的 `paths.docx` 指定 `build/{title}.docx`。改中文题名后，下次编译会采用新文件名。需要指定交付名时，可改成固定路径。独立的公开演示工程采用固定名 `build/thesis.docx`。详见[输出路径](editions.md#输出路径)。

另有交付要求时才[配置特殊版本](editions.md#选择版本)。可选版与 Git 中的[稿号和轮次](iterations.md#用提交记录一轮)分别管理。

## 写作与核验

| 任务 | 说明 |
| --- | --- |
| 组织分章、题名与文献 | [Markdown 语法与引用](markdown.md) · [分章概览与定位](overview.md) |
| 核对标记、路径与图件 | [单章审读](review.md) · [项目检查](checks.md) · [插图、分图与裁边](figures.md) |
| 导出与统计 | [多版本装配](editions.md) · [单稿导出、域与正文汉字数](word.md) |
| 延续已有稿件 | [版本归档、审阅交接与逐条回应](iterations.md) |
