---
name: uestc-thesis-md
description: 辅助构思、撰写与审校电子科技大学中文学术硕士论文，按校方格式将分章或单篇 Markdown 导出为 Word。给出项目根路径即可只读接手已有论文。用于分章建稿、按目录或 Git 记录轮次、章节定位、审读交接、图表公式和引用检查、字数统计、成品核验与作者本机填写指导。
---

# 电子科技大学学术硕士论文

**已有论文，只需发技能名和项目根目录的绝对路径。** 将示例路径换成实际位置。

~~~text
$uestc-thesis-md "D:/论文工作区"
~~~

## 接续已有论文先读什么

只给路径时默认只读接手，无需旧会话或先问管理方式。用户另有任务时以该任务和授权范围为准，只指定一章或片段就直接处理对应内容。

1. **找到工作根。** 直接读给定目录 `README.md` 的「接手」。若它指向子目录中的当前工作根，先沿链接进入，再按工作根识别结构。不要用上层的历史轮目录判断当前模式。
2. **找到下一步。** Git 模式看工作根同页，目录模式沿链接到当前轮页。结构不明时，在技能目录执行 `python -B -X utf8 scripts/project.py inspect --root "<工作根绝对路径>" --json` 只读辨认。首次使用 Git 尚无收轮标签属正常情况，不凭编号猜测进度。
3. **说明接手结果。** 核对当前目标、可编辑源、最近冻结稿与下一步。对入口明确指定的事项，只读核对必要的公开或脱敏材料，说明查到什么、还缺什么、下一步如何验收。缺少入口或依据时指出具体缺口。

以用户给出的路径为边界。只按需查阅其内明确引用的资料，包括兄弟目录中的档案。`MIGRATION.md` 等仅在需要追溯来源时查阅。仅给路径时不查私人或路径外资料，不写文件、初始化、迁移、导出、渲染、提交、打标签或推送。

## 首次建稿先定目录

只需构思、写片段或改已有稿时，直接处理材料。用户要新建分章工程时，在技能目录外选[论文根与轮次管理方式](references/getting-started.md#首次建稿)。在技能根运行 `python -B -X utf8 scripts/project.py init --root <新论文根>`。

- **目录模式**　第一轮在 `turn01/work/` 修订分章，模板共用 `shared/templates/`。收轮后保留该目录，下一轮在 `turn02/work/` 开始。
- **Git 模式**　独立空仓库在根目录维护 `manifest.json`、`templates/` 和一份 README。每次小迭代用普通提交记录。整轮验收后，给验收提交新建唯一的[收轮标签](references/iterations.md#用提交记录一轮)，如 `thesis-turn-1`。标签不移动，下一轮继续在原路径修订。

## 从用户给的材料开始

**先确定授权范围。** 只处理指定的公开或脱敏材料。只读一节时直接用提供的片段，检查整章时用该章文件或清单与章序。概览和统计的 `--section` 只筛选结果。整稿预检、同步、装配和导出可能读入致谢与科研成果。未经授权不读这两章或含其内容的衍生稿。

| 手头有什么 | 从哪里动手 |
| --- | --- |
| 题目或材料 | 从证据能回答的研究问题拟标题和小节。缺数据时列待核项，不补造结果、文献或出处。只需构思时可直接在对话里交付。[从材料到正文](references/getting-started.md#从材料到正文) |
| 一个分章文件 | 它只承载一章。直接在获准范围内改这一章，无需补齐其他章节或模板。 |
| 分章清单 `manifest.json` | 按清单定位题名、前后置、正文和附录，修改对应源文件。装配把分章合成一份 Markdown。合稿、目录和导出的 Word 都是衍生物，保全其中独立修改与批注。 |
| 单篇完整 Markdown | 题名、摘要、正文和后置部分都在同一文件，直接改这份源稿。导出 Word 时还需版式配置和两份校方模板。 |

例如作者说「可读第二章，只改 2.2 节。用甲组 12 件合格 11 件、乙组 8 件合格 7 件解释总体合格率，别动公式」。在[演示稿第二章](assets/demo/thesis/chapters/ch02.md#22-汇总方法)内定位该节，按样品件数解释分母，保留公式和附录标记。用原始计数复算，回读改动，交付位置、改写内容和验证范围。没有导出要求就到此为止。

## 写后自检

1. 当前会话直接对获准文件做[只读检查](references/review.md)。`--source` 读取整个指定文件。`--chapter` 按清单章序或附录字母选章，可重复，省略时检查全部正文章节。整套脱敏且获准时才用 `--project`，已含[项目预检](references/checks.md)。
2. 回读改动和获准的上下文，核对标题层次、段落衔接、条件、单位、分母、结论依据及引文。涉及双语摘要时核对两者与正文。短节或重复提示用于定位，不设数量指标。说明实查范围、未核项和待作者决定事项。

每次实质小迭代后，在获准更新的[同一份轮内记录](references/iterations.md#一轮怎么做)保留结果、实查范围、未决和当时建议，更新唯一有效的「下一步」。冻结一稿可以继续本轮，达到本轮目标后再按[收轮清单](references/iterations.md#何时收轮)处理。纯阅读不改入口，未获写入授权时在答复中给出建议。提交、打标签和推送分别需要明确授权。

## 按任务查阅

- **初次使用或新建**　见[安装](references/getting-started.md#安装技能)、[对话示例](references/getting-started.md#对话用法)与[快速开始](references/getting-started.md#快速开始)。[起步清单](assets/starter/manifest.json)列出各章相对[工作目录](references/getting-started.md#工作目录)的路径。
- **写作与定位**　[分章概览](references/overview.md)读取全部正文和附录。按 [Markdown 约定](references/markdown.md)处理标题、文献和公式。如 `$n=a+b$` 或独立一行的 `$$ n=a+b \tag{1-1} $$`。[图片路径](references/figures.md)相对分章。
- **统计与排版**　[分章统计](references/chapter-stats.md)读取所有正文，含附录版还读附录。交付字数看[成品统计](references/word.md#正文汉字统计)。按[分版导出](references/editions.md)或[单篇导出](references/word.md#单篇稿件)核对[模板指纹](references/word.md#模板文件名与指纹)，用新工作副本生成成品。
- **作者资料**　只提供[本机填写指引](references/private.md)。不查找或读取档案和私人成品，不代跑 `private_export.py`。致谢只用获准的脱敏提纲，成果只润色已有事实，不推断署名、归属或发表状态。
- **协作与归档**　按[跨稿归档](references/iterations.md#跨稿共享与归档)保留证据和交付件，仅受明确委托时安排[独立评审](references/iterations.md#审阅交接与回应)。
- **维护技能**　用[技能自检](references/maintenance.md)核对分发文件，无需打开论文。

## 运行

直接调用安装目录的脚本。以下示例在技能根目录用 PowerShell 7 和 Python 3.10 或更高版本运行。按实际工作稿调整文件名，`$work` 指含清单的工作目录，目录模式通常是 `turn01/work/`，Git 模式是仓库根。单篇稿可略去 `$manifest`。显式传参，无需设置环境变量。

~~~powershell
$python = 'python'
$work = (Resolve-Path -LiteralPath (Read-Host '脱敏工作目录')).Path
$manifest = Join-Path $work 'manifest.json'
$config = Join-Path $work 'word_config.json'
~~~

仅获准检查清单和第一章时，运行 `& $python -B -X utf8 scripts/review.py --manifest $manifest --chapter 1`。仅获准读一份 Markdown 时用 `--source` 加该文件路径，省略清单与章序。

分版装配、统计和导出默认选唯一的 `include_appendices: true` 项。选择其他版本见[选版参数](references/getting-started.md#选择导出版本)。日常不启动 Office、不渲染、不估页。报告缺图和待填项，离线结果不能确认分页或域刷新。
