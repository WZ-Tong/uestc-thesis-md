---
name: uestc-thesis-md
description: 编辑和核验电子科技大学中文学术硕士论文 Markdown。用于定位章节、审阅交接、检查引用与图表公式、统计字数、生成及核对 Word，或指导作者在本机填写个人资料。支持分章和单篇稿。
---

# 电子科技大学学术硕士论文

在 Codex 对话中输入 `$uestc-thesis-md`，指定脱敏稿和任务。首次使用见[安装与快速开始](references/getting-started.md)，其中包含[对话示例](references/getting-started.md#对话用法)和[终端命令](references/getting-started.md#快速开始)。

只处理用户指定且已确认公开或脱敏的材料。不要查找、探测或读取个人档案和私人成品，不代跑 `private_export.py`。作者询问填写时，提供[本机填写步骤](references/private.md)。题名与封面资料由作者本人填入一份 `profile.json`。

致谢和科研成果与正文同属清单分章，普通装配和导出也会带入。未经授权不得读取这两章或含其内容的衍生稿，也不要通过整稿检查、同步或导出间接读取。概览和统计的 `--section` 只筛选结果，不限制读取范围。代拟致谢仅用作者明确授权的脱敏提纲。成果只润色已给事实，不推断署名、归属或发表状态。

接手先读论文根 `README.md` 的「接手」，核对工作源与最近成品，保全合稿、批注及另存稿的独立修改。直接调用安装目录的脚本。新稿只取[起步示例](assets/starter/manifest.json)所需输入到独立工作目录，不在技能目录存放稿件或输出。

分章项目按[工作目录](references/getting-started.md#工作目录)组织前置、正文、附录、后置及图件。同稿各版共用编辑源。图片相对分章定位，按稳定主题放入 `thesis/figures/`，跨章复用同一文件。已发布的 Word 与原始依据保留归档，不为复建历史稿保留旧语法。

## 写后自检

1. 当前会话直接运行适用的[只读检查](references/review.md)，不为机械检查派子 Agent。用 `--chapter` 指定获准章节，可重复。省略时默认检查全部正文章节。整稿已脱敏且获准时可用 `--project`，已含[项目预检](references/checks.md)。单篇用 `--source`，会读完整文件。
2. 在授权范围内回读原文。调章后核对标题与叙述层次、段落衔接和行文，逐项对照结论与证据，复核条件、单位、分母和引文，检查中英文摘要与正文是否一致。短节、重复等提示只用于定位，不设数量指标。
3. 改后复查受影响部分，说明实查范围、未核项和待作者决定事项。只有用户明确委托才安排[独立评审](references/iterations.md#审阅交接与回应)。

## 按任务查阅

| 任务 | 操作与依据 |
| --- | --- |
| 定位章节、提示和计划 | 用[分章概览](references/overview.md)按清单定位，保留源稿中的概述和计划。 |
| 改写、调序、补引文 | 按 [Markdown 约定](references/markdown.md)同步编号与指代。行内关系完整写作 `$n=a+b$`，独立公式单行写作 `$$ n=a+b \tag{1-1} $$`。 |
| 插图、分图与题注 | 按[图件说明](references/figures.md)核对源图、图号及素材清单。 |
| 查看字数或生成报告 | 用[分章统计](references/chapter-stats.md)读取 Markdown，附录单列。交付时以[成品正文统计](references/word.md#正文汉字统计)为准。 |
| 装配、导出及复核 | 分章用[分版导出](references/editions.md)，单篇用[单篇稿件](references/word.md#单篇稿件)。导出前核对[模板指纹](references/word.md#模板文件名与指纹)和新输出路径。 |
| 迭代、协作、审阅与收尾 | 按[论文迭代与交接](references/iterations.md)处理逐条回应、归档和清理，更新同一处接手入口。 |
| 维护技能 | 用[技能自检](references/maintenance.md)核对公开分发文件，无需打开论文。 |

## 运行

在安装目录打开干净的 PowerShell 7 会话，使用 Python 3.10 以上版本。将工作目录和文件名换为实际值。以下分章示例只读，按需选用。

~~~powershell
$python = 'python'
$work = (Resolve-Path -LiteralPath (Read-Host '脱敏工作目录')).Path
$env:THESIS_CONFIG = Join-Path $work 'word_config.json'
$env:THESIS_MANIFEST = Join-Path $work 'manifest.json'
$env:THESIS_PROJECT_ROOT = $work
& $python -B -X utf8 scripts/review.py --manifest $env:THESIS_MANIFEST --chapter 1
# 以下命令需获准读取相关版别的正文和附录
& $python -B -X utf8 scripts/overview.py --manifest $env:THESIS_MANIFEST --section 1.1
& $python -B -X utf8 scripts/export_editions.py --manifest $env:THESIS_MANIFEST --stats-only
~~~

分版导出和统计默认只处理清单中唯一的 `include_appendices: true` 版本。无法唯一确定时先确认选版。`export_editions.py` 和 `chapter_stats.py` 可重复传 `--edition` 或选 `--all-editions`。`assemble_md.py` 一次仅装配一版，多版装配用 `export_editions.py --assemble-only`。

正式导出用仅含必要输入的新工作副本。日常不启动 Office、不渲染、不估页。报告核验范围、缺图和待填项，离线结果不能确认分页或域刷新。
