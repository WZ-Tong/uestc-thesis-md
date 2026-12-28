---
name: uestc-thesis-md
description: 编辑电子科技大学中文学术硕士论文 Markdown，支持多轮改稿、跨 Agent 交接、审阅意见回应与复核。由同一组分章生成完整版和无附录版，或导出单篇 DOCX。支持分图、原图保真裁边、SVG 矢量后备、题注、交叉引用、文献尾注、结构核验与分章正文汉字统计。
---

# 电子科技大学学术硕士论文

以用户指定的 Markdown 稿为准。接手先读论文根 `README.md` 顶部「接手」，核对分章、合稿与作者另存稿的独立修改。建稿、迭代、并行协作、审阅交接、逐条回应及独立复核见[论文迭代与交接](references/iterations.md)。新建时只取 [starter](assets/starter/manifest.json) 所需的配置、清单与示例到可写工作目录，替换示例，勿将私人稿件及成品写入安装目录。

- 编辑题名、摘要、各级标题、表格、公式与文献时，读 [Markdown 语法与清单](references/markdown.md)。中英文摘要分别以独立关键词段落结束。保留用户要求单列的结构栏目，依据研究问题和证据决定其他章节的拆分与合并。重排后同步章、节、附录、题注、公式及正文指代。
- 编排插图时，读 [图片链接、分图与矢量格式](references/figures.md)。可直接按 [章节示例](assets/starter/thesis/chapter.md) 写标准图片链接。待补地址留空，分图另加布局注释和一条父题。使用 [逐图素材清单](assets/starter/materials/figures.json) 时，同步图号和相邻注释。
- 导出前核对 [配置](assets/starter/word_config.json) 的路径、封面字段和模板指纹。已有 `shared/templates/` 时，新稿核对指纹后按[迭代说明](references/iterations.md)直接读取共享模板。否则仍用工作目录下的 `templates/` 存放学术硕士封面和论文撰写规范。模板不随包分发，缺失时仍可完成 Markdown 装配及图件预检。封面、域、诊断、统计与可选页码核对见 [Word 导出与核验](references/word.md)。
- 需要同一份正文导出多个版本时，先读 [多版本装配](references/editions.md)。给正文中的附录专用语句加成对注释。正式导出时在仅含必要输入的新工作副本中用安装目录的 `export_editions.py` 完成分版装配、重建、独立核验及统计，跳过下方单稿生成步骤。保留历史输出及作者另存文件。

## 运行

在本工具包根目录使用 PowerShell 7 和 Python 3.10 及以上版本，转换仅依赖标准库。以下命令需按实际路径调整。先核对 `Get-ChildItem Env:THESIS_*`，避免沿用旧工作目录、输入文件或输出文件。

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

1. 分章稿先只读检查。若派生稿缺失或已过期，先确认合稿没有独立改动，再去掉 `--check` 执行一次装配，随后复查。单篇稿直接使用配置中的 `paths.draft`，跳过装配及素材清单同步。

新分章工程使用清单的 `source_link_base: source`，让每个源稿就地预览。需要同步分章文献定义时，用 `--sync-source-citations` 装配。直接调用安装目录内的脚本，运行目录和输入输出由项目配置决定。不要把技能目录、通用脚本或便携包复制到论文工程。

~~~powershell
& $python -B -X utf8 scripts/assemble_md.py --check
~~~

2. 有配套素材清单时，装配后执行第一条。需要嵌入原图时执行第二条，可一次给出多个分章或直接传入合稿路径。`check_figures.py` 需要显式传入配置。

~~~powershell
& $python -B -X utf8 scripts/figure_notes.py --notes (Join-Path $work 'materials/figures.json') --check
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
5. 论文进度答复使用本次 `body_stats.json` 的 `current.prose_han` 和对应稿件版本。只计第一章至末章的普通段落。尚未重建时说明统计来自哪一稿。
6. 单稿与多版均按[交接与清理规则](references/iterations.md)收尾。由主责 Agent 更新唯一入口，区分当前工作源和最近可用成品。
