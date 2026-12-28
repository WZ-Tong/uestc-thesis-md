---
name: uestc-thesis-md
description: 编辑和核验电子科技大学中文学术硕士论文 Markdown。用于定位章节、审阅交接、检查引用与图表公式、统计字数、生成及核对 Word，或指导作者在本机填写个人资料。支持分章和单篇稿。
---

# 电子科技大学学术硕士论文

只处理用户指定的公开或脱敏稿。不要查找、读取、回显或外发个人资料、私有目录和私有成品。作者询问如何填写时，提供[本机填写步骤](references/private.md)，由作者本人运行 `private_export.py`。代拟致谢仅用作者明确授权的脱敏提纲。成果只润色已给事实，不推断署名、归属或发表状态。

接手先读论文根 `README.md` 的「接手」，核对工作源与最近成品，保全合稿、批注及另存稿的独立修改。直接调用安装目录的脚本。新稿只取[起步示例](assets/starter/manifest.json)所需输入到独立工作目录，不在技能目录存放稿件或输出。

## 按任务查阅

| 任务 | 操作与依据 |
| --- | --- |
| 定位章节、提示和计划 | 用[分章概览](references/overview.md)按清单定位，保留源稿中的概述和计划。 |
| 改写、调序、补引文 | 按 [Markdown 约定](references/markdown.md)同步编号与指代。行内关系完整写作 `$n=a+b$`，独立公式单行写作 `$$ n=a+b \tag{1-1} $$`。 |
| 插图、分图与题注 | 按[图件说明](references/figures.md)核对源图、图号及素材清单。 |
| 核验分章 | 在已确认脱敏的工程运行[项目检查](references/checks.md)，按文件和行号修正后复查。 |
| 查看字数或生成报告 | 用[分章统计](references/chapter-stats.md)读取 Markdown，附录单列。交付时以[成品正文统计](references/word.md#正文汉字统计)为准。 |
| 装配、导出及复核 | 分章用[分版导出](references/editions.md)，单篇用[单篇稿件](references/word.md#单篇稿件)。导出前核对[模板指纹](references/word.md#模板文件名与指纹)和新输出路径。 |
| 迭代、协作、审阅与收尾 | 按[论文迭代与交接](references/iterations.md)处理逐条回应、归档和清理，更新同一处接手入口。 |

## 运行

在安装目录打开干净的 PowerShell 7 会话，使用 Python 3.10 以上版本。将工作目录和文件名换为实际值。以下分章示例只读，按需选用。

~~~powershell
$python = 'python'
$work = (Resolve-Path -LiteralPath (Read-Host '脱敏工作目录')).Path
$env:THESIS_CONFIG = Join-Path $work 'word_config.json'
$env:THESIS_MANIFEST = Join-Path $work 'manifest.json'
$env:THESIS_PROJECT_ROOT = $work
& $python -B -X utf8 scripts/overview.py --manifest $env:THESIS_MANIFEST --section 1.1
& $python -B -X utf8 scripts/check_project.py --manifest $env:THESIS_MANIFEST
& $python -B -X utf8 scripts/export_editions.py --manifest $env:THESIS_MANIFEST --stats-only
~~~

分章默认只处理清单中唯一的 `include_appendices: true` 版本。无法唯一确定时先确认选版。`export_editions.py` 和 `chapter_stats.py` 可重复传 `--edition` 或选 `--all-editions`。`assemble_md.py` 一次仅装配一版，多版装配用 `export_editions.py --assemble-only`。

正式导出用仅含必要输入的新工作副本。日常不启动 Office、不渲染、不估页。报告核验范围、缺图和待填项，离线结果不能确认分页或域刷新。
