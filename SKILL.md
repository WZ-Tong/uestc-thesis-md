---
name: uestc-thesis-md
description: 编辑电子科技大学中文学术硕士论文 Markdown，定位章节，检查引用、图表和公式，交接修订，按需导出分章字数与交互报告，默认生成含附录的完整版 DOCX，支持单篇和指定版本导出与核验。
---

# 电子科技大学学术硕士论文

默认只处理用户指定的公开或脱敏稿。不要查找、读取或回显个人资料、私有目录及私有成品。真实题名、封面、致谢和成果由作者按[本机私有导出](references/private.md)自行填写、检查和导出，不代跑 `private_export.py`。只有作者主动选择并授权提供脱敏提纲，才据此代拟致谢。成果只润色作者给出的事实，不推断署名、归属或发表状态。个人资料不入库，不自动外发。

**默认只导出完整版。** 分章项目须显式声明 `editions`。选择唯一的 `include_appendices: true` 项，不按键名或先后推断。若无法确定唯一完整版且用户未指定范围，先说明可选版本。

`assemble_md.py` 每次只装配一个版本，最多传一次 `--edition`，不支持 `--all-editions`。多版 Markdown 装配请用 `export_editions.py --assemble-only`。`export_editions.py`、`chapter_stats.py` 和作者本机私有检查与导出可重复使用 `--edition` 指定不同清单键，或用 `--all-editions` 选择全部。

接手先读论文根 `README.md` 顶部「接手」，核对分章、合稿与作者另存稿的独立修改。建稿、迭代、并行协作、审阅交接、逐条回应及独立复核见[论文迭代与交接](references/iterations.md)。新建时只取 [starter](assets/starter/manifest.json) 所需的配置、清单与示例到可写工作目录，替换示例，勿将私人稿件及成品写入安装目录。

- 定位分章、查看写作提示时，读[分章概览](references/overview.md)。只需定位就用 `overview.py`，仅扫描清单声明的正文与附录。概述和计划独占行，保留在源稿中。
- 查看源稿字数或比较两版时，读[分章统计](references/chapter-stats.md)。用 `chapter_stats.py` 直接取 JSON，无需 Word、模板或合稿。交互报告另加 `--out-dir` 指定清单目录内的新目录，保留网页与 `chapters.json`。附录单列，勿把父节累计值与子节相加。
- 核对标题、题录与首引、标记、图表公式和路径时，读[项目检查](references/checks.md)。只在已确认脱敏的整套工作稿上运行 `check_project.py`。按文件和行号修正后复检。
- 编辑公开示例题名、摘要、各级标题、表格、公式与文献时，读 [Markdown 语法与清单](references/markdown.md)。行内关系写在同一对美元符内，独立公式用单行 `$$ n=a+b \tag{1-1} $$`。装配、预览同步及新建 Word 自动检查[公式写法](references/markdown.md#表格及公式)。旧稿只读核对保留兼容行为，不能替代新稿检查。中英文摘要分别以独立关键词段落结束。保留用户要求单列的结构栏目，依据研究问题和证据决定其他章节的拆分与合并。重排后同步章、节、附录、题注、公式及正文指代。
- 编排插图时，读 [图片链接、分图与矢量格式](references/figures.md)。可直接按 [章节示例](assets/starter/thesis/chapter.md) 写标准图片链接。待补地址留空，分图另加布局注释和一条父题。使用 [逐图素材清单](assets/starter/materials/figures.json) 时，同步图号和相邻注释。
- 导出前核对 [配置](assets/starter/word_config.json) 的路径、封面字段和模板指纹。已有 `shared/templates/` 时，新稿核对指纹后按[迭代说明](references/iterations.md)直接读取共享模板。否则仍用工作目录下的 `templates/` 存放学术硕士封面和论文撰写规范。模板不随包分发，缺失时仍可完成 Markdown 装配及图件预检。封面、域、诊断、统计与可选页码核对见 [Word 导出与核验](references/word.md)。
- 分章项目导出前先读 [多版本装配](references/editions.md)。给正文中的附录专用语句加成对注释。正式导出时在仅含必要输入的新工作副本中用安装目录的 `export_editions.py` 完成分版装配、重建、独立核验及统计，跳过下方单稿生成步骤。保留历史输出及作者另存文件。

## 运行

在本工具包根目录使用 PowerShell 7 和 Python 3.10 及以上版本，转换仅依赖标准库。以下命令需按实际路径调整。先用 `Get-ChildItem Env:THESIS_* | Select-Object -ExpandProperty Name` 核对已有变量名，避免沿用旧工作目录、输入文件或输出文件。

~~~powershell
$python = 'python'
& $python --version
$work = 'D:\论文工作副本'
$env:THESIS_CONFIG = Join-Path $work 'word_config.json'
$env:THESIS_MANIFEST = Join-Path $work 'manifest.json'
$env:THESIS_PROJECT_ROOT = $work
$cfg = Get-Content -LiteralPath $env:THESIS_CONFIG -Encoding utf8 -Raw | ConvertFrom-Json
$docx = [IO.Path]::GetFullPath($cfg.paths.docx, $work)
~~~

分章项目按需运行以下只读命令。将 `1.1` 换成目标章节。项目检查加 `--json` 输出结构化诊断，加 `--strict` 让警告也返回非零退出码。

~~~powershell
& $python -B -X utf8 scripts/overview.py --manifest $env:THESIS_MANIFEST --section 1.1
& $python -B -X utf8 scripts/check_project.py --manifest $env:THESIS_MANIFEST
& $python -B -X utf8 scripts/chapter_stats.py --manifest $env:THESIS_MANIFEST --section 1.1
~~~

## 分章项目导出

先保全合稿和成品中的独立修改。新建项目使用 `source_link_base: source`。需要同步预览定义时在有备份的副本中使用 `assemble_md.py --sync-preview`，再用 `--check-preview` 复查。使用安装目录的脚本，不把技能树、通用脚本或便携包复制到论文工程。

只统计分章时运行第一条。需要 Word 时在仅含输入的新工作副本运行第二条，统计目录换成未占用的新路径。若无需额外的分章统计文件，省去 `--stats-dir`。只要合稿和目录则改用 `--assemble-only`，去掉嵌图与封面参数。

~~~powershell
& $python -B -X utf8 scripts/export_editions.py --manifest $env:THESIS_MANIFEST --stats-only
& $python -B -X utf8 scripts/export_editions.py --manifest $env:THESIS_MANIFEST --embed-images --strict-cover --stats-dir counts/release
~~~

分章统计可选 `--format json`、`--format csv` 或 `--format md`。写统计目录时可重复指定 CSV 和 Markdown，同时保留网页及 JSON。只读复核用 `--check`，沿用原选版、嵌图和封面选项，不加统计目录。Word 自带的正文统计见各版报告目录。

## 单篇稿件

1. 单篇稿直接使用配置中的 `paths.draft`，无需装配或同步分章素材。


2. 嵌入原图前检查合稿内的图片。

~~~powershell
& $python -B -X utf8 scripts/check_figures.py --config $env:THESIS_CONFIG ([IO.Path]::GetFullPath($cfg.paths.draft, $work))
~~~

3. 核对新输出路径。每步退出码为 0 再继续。下例嵌入已有本地图片。只需占位时将 `$images` 设为 `@()`，生成和重建核验采用相同设置。仅核验原始导出时跳过生成命令。

~~~powershell
$images = @('--embed-images')
& $python -B -X utf8 scripts/build_word.py --strict-cover @images
& $python -B -X utf8 scripts/build_word.py --check $docx @images
& $python -B -X utf8 scripts/audit_word.py
& $python -B -X utf8 scripts/body_stats.py
~~~

4. 复核构建报告中的 `cover_pending_fields`、`image_status`、`image_counts` 及 `panel_layout`。正式提交可用 `--require-cover` 拦截缺项和容量风险。查看 `WORD_AUDIT.md`、`BODY_STATS.md` 和配套 JSON，说明缺图、未填项及核验范围。日常流程不启动排版程序，不渲染、不估页、不导入历史页数。离线核验无法确认实际显示、分页或域刷新结果。
5. 正文总字数只计各章普通段落。源稿进度按 `chapter_stats.py` 的 `summary` 说明稿号与版别，明确尚未核对 Word。交付核验使用对应成品的 `body_stats.json` 中 `current.prose_han`，差异须回查源稿和导出版本。
6. 单稿与多版均按[交接与清理规则](references/iterations.md)收尾。由主责 Agent 更新唯一入口，区分当前工作源和最近可用成品。
