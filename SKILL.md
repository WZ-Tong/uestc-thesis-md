---
name: uestc-thesis-md
description: 辅助AI Agent构思、撰写、审读电子科技大学（UESTC）中文硕士学位论文，支持学硕和专硕。按校方格式把分章或单篇Markdown导出为Word，检查图表、公式、引文与证据，提供提纲、统计、Git迭代和交付核验。
---

# 电子科技大学硕士论文写作与排版 Skill

按用户本次任务读下表对应的小节，不必通读所有参考文件。脚本在可信的Skill安装目录运行，不复制到论文仓库。

## 接续已有论文先读什么

仅给路径或技能名时只读。先找工作根 `README.md` 的「接手」和 `HANDOFF.md` 的「下一步」，不选历史稿。整项目接手或改稿前运行 `python -B -X utf8 scripts/status.py --root "<论文根>" --json`，先保护未提交修改、批注与 `build_changes`，再推荐一至三项行动。见[接手与意图](references/agent-start.md#接续已有论文先读什么)和[同步改稿](references/intents.md#同步与改稿)。

只读获准的公开或脱敏材料。局部请求直接处理指定片段，不扩大到项目。只给路径不写文件、不联网同步、不读私人档案。整稿操作可能读入致谢、成果和附录，先核对授权。个人信息由脚本在本机合入，不回显字段值。提交、推送、打标签分别需要授权。

**新建或迁入单篇Markdown先问模板。** 未明确时问「采用哪种硕士论文模板？①学术学位　②专业学位（设有领域）　③专业学位（未设领域）」确认后分别用 `--degree academic`、`--degree professional-field`、`--degree professional`，不得猜测。分章工程沿用清单指向的 `word_config.json`，配置明确就不重复询问。[模板与切换](references/word-config.md#学位类型)

## 按任务查阅

| 用户意图 | 先看这里 |
| --- | --- |
| 新建、迁移、接手 | [建稿步骤](references/agent-start.md#首次建稿先定目录) · [工作目录](references/getting-started.md#工作目录) · [先预览迁移](references/migration.md) |
| 查进度、落实批注 | [构建和修改意见](references/agent-start.md#查阅构建与修改意见) · [轮内记录](references/iterations.md#一轮怎么做) |
| 最新overview、outline、目录 | 获准读取全部正文时先用 [overview.py --build](references/overview.md#先构建再阅读) 生成磁盘稿概述，不用正则抓标题。历史版查快照 |
| 写作、修改 | 首次动笔前[确认写作偏好](references/agent-writing.md#先确认写作偏好)，无既定偏好问一次。参照[内置写作指导](references/writing-style.md)与[材料范围](references/agent-writing.md#从用户给的材料开始) |
| 标题、图表编号、公式 | [Markdown与稳定键](references/markdown.md) · [公式诊断](references/checks.md#公式诊断) |
| 图件与原生图表 | [图表选择](references/agent-writing.md#先判断图表是否必要) · [CSV、XLSX与印前检查](references/figures.md)。查数优先用表，仿真波形须原软件导出 |
| 引文、实验论断 | [文献及待核题录](references/library.md) · [本地证据核对](references/evidence.md)。只核对获准材料，标明证据边界 |
| 作者信息、版式与模板 | [个人档案](references/private.md) · [版式配置](references/word-config.md) · [校方原件](assets/templates/README.md) |
| 构建、统计、核验 | [交付流程](references/agent-delivery.md#导出与答复) · [分版](references/editions.md) · [字数树](references/chapter-stats.md) · [Word核验](references/word.md) |
| 其他表达与维护 | [对话分流](references/agent-start.md#先理解用户想做什么) · [技能自检](references/maintenance.md) |

- **章节引用**　分章稿用[标题键](references/markdown.md#章节交叉引用)引用章、节与附录。遇到手写编号或增删、移动、改名后，在获准读取全部正文时先用 `scripts/check_sections.py --manifest manifest.json --json` 预览迁移。只有获准读取附录时再加 `--include-appendices`。单章仅做原范围审读。保留外部条款号，并列或范围表述人工核对。按版导出与审计共用该版装配报告。

## 写后自检

缺图、数据和文献要显式留位。保留稳定键，空图下一行紧跟待绘说明。例子见[占位与检查](references/agent-writing.md#写稿遇到缺图缺数据或缺文献)。

~~~markdown
![图{样品编号位置}　样品编号位置]()
<!-- 待绘：从原始记录导出正视图，标出编号与参照边。 -->

> 【待补】补入同一工况下两组实测数据及样本量，再判断差异。
~~~

[逐项复核](references/agent-writing.md#写后自检)改动、证据、概述及下一步。单章用 `scripts/review.py --source "<分章>" --json`。仅明确要求且获准核验完整脱敏工程时才运行 `scripts/check_project.py --manifest "<清单>" --json`。日常检查跟随当前Word范围，查回执与警告，不检查隐藏章节。

获准整稿且已脱敏时，每次实质修改后用 `scripts/checkpoint.py --root "<论文根>" --preview` 预览，不等提交钩子。[提交后核对交付](references/agent-delivery.md#何时提交和编译)。涉及导出的回复按 `hidden_sections` 说明范围。默认保留正文目录，隐藏图目录、表目录、主要符号表、缩略词表及附录。完整稿加 `--complete`。核对 `local_cover` 和 `stub_count`，报告实际文件路径、正文汉字数与待核项。日常不启动Office、不渲染、不估页。

## 隔日接手

只使用 Harness 在上下文中直接给出的相邻两条用户消息时间或间隔。**超过24小时**、技能是可信的独立 Git 安装且允许联网更新时，按[本机技能更新](references/maintenance.md#本机技能更新)尝试快进更新。先读变更，再核对本地稿件适配，最后继续原任务。没有时间信息、时间不可靠或间隔不超过24小时就跳过。禁止为判断间隔读取系统时钟、运行取时命令、查询消息历史、查看文件时间或另存时间戳。

## 运行

直接调用安装目录的脚本。以下示例在技能根目录用 PowerShell 7 和 Python 3.10 或更高版本运行。按实际工作稿调整文件名，`$work` 指含清单的工作目录，分章工程使用论文仓库根。单篇稿可略去 `$manifest`。显式传参，无需设置环境变量。

~~~powershell
$python = 'python'
$work = (Resolve-Path -LiteralPath (Read-Host '脱敏工作目录')).Path
$manifest = Join-Path $work 'manifest.json'
$config = Join-Path $work 'word_config.json'
~~~

仅获准检查清单和第一章时，运行 `& $python -B -X utf8 scripts/review.py --manifest $manifest --chapter 1`。仅获准读一份 Markdown 时用 `--source` 加该文件路径，省略清单与章序。
