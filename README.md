# uestc-thesis-md · 电子科技大学硕士论文

面向电子科技大学（UESTC）中文学术学位硕士论文的 **Markdown 转 Word** 工具。每章维护一份 Markdown，默认导出含附录的完整版 DOCX，也可按清单指定其他版本。脚本用 Python 标准库生成和核对 OOXML，可独立运行，也可作为 Codex Skill 使用。项目由个人维护。

[快速开始](#快速开始) · [复现截图](assets/demo/README.md) · [本地私有导出](references/private.md) · [技能入口](SKILL.md) · [版本记录](CHANGELOG.md)

**18.3.0 选版变化**　[清单](assets/starter/manifest.json)须有 `editions`。装配、Word 导出、分章统计和本机私有导出默认选择唯一的 `include_appendices: true` 项。没有或有多个含附录版时，请明确选择。版本名由清单定义。

`assemble_md.py` 每次只装配一个版本，最多传一次 `--edition`，不支持 `--all-editions`。多版 Markdown 装配请用 `export_editions.py --assemble-only`。下表适用于 `export_editions.py`、`chapter_stats.py` 和本机私有检查与导出。

| 需要的版本 | 添加到命令末尾的参数 |
| --- | --- |
| 仅完整版 | 无 |
| 指定某一版 | `--edition no_appendix`，换成清单中的键 |
| 选定多个版本 | 重复使用 `--edition`，每次写一个不同键 |
| 全部版本 | `--all-editions`，与 `--edition` 互斥 |

## Word 排版示例

两张截图取自同一页 Microsoft Word 正文。示例中的 20 件样品和检测数据均为虚构，仅用于演示排版。

**并排分图与题注**　正文分别引用图 1-1（a）和（b）。两幅 SVG 各有分题，共用一个图号和总题。

![Word 中并排的甲乙两组样品分图、独立分题和共用图题](assets/screenshots/word-panels.png)

**三线表与编号公式**　表题置于表上方，正文引用表 1-1 和式（1-1）。分式使用 Word 原生数学对象。

![Word 中的样品分组统计表、交叉引用和右侧编号的分式](assets/screenshots/word-table-equation.png)

[查看演示分章](assets/demo/thesis/chapter.md)或[复现截图](assets/demo/README.md)。演示使用两幅 SVG 和无附录版。下方起步示例保留空图位，适合先熟悉分章与引用。

## 快速开始

准备 Python 3.10 或更高版本。将仓库存为 `uestc-thesis-md/`。在 Codex 中使用时，将它放入技能目录。以下示例在安装目录运行，使用 PowerShell 7。

### 1. 不用校方模板，先读一节

~~~powershell
python -B -X utf8 scripts/overview.py --manifest assets/starter/manifest.json --section 1.1
python -B -X utf8 scripts/check_project.py --manifest assets/starter/manifest.json
~~~

第一条显示[起步分章](assets/starter/thesis/chapter.md)的标题、源文件行号、概述与写作提示。第二条只读检查引用、标记、图件和路径。起步稿中的空图、待填项和缺少模板会产生提示。加 `--json` 输出结构化结果，`--strict` 让警告也返回非零退出码。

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

~~~markdown
## 1.1 研究背景
<!-- overview: 说明样品编号与分组的关系。 -->
<!-- plan: 对照原始记录复核两组数量。 -->

样品按编号分组[^ref-01]。<!-- appendix-only -->术语说明见附录A。<!-- /appendix-only -->
~~~

`overview` 与 `plan` 只留在源稿。附录说明仅进入完整版。`[^ref-01]` 对应文献源表的 `[1]`，装配时按首次引用排序，导出时生成文献尾注。

### 3. 准备模板，导出 DOCX

从[电子科技大学研究生院](https://gr.uestc.edu.cn/xiazai/114/3917)获取校方模板，按[文件名和指纹说明](references/word.md#模板文件名与指纹)核对内容。在 `$work/templates/` 放入学术硕士封面及扉页 `uestc-master-cover.docx` 和中国学生论文撰写规范 `uestc-thesis-guidelines-zh.docx`。也可在工作配置中指向已有共享模板。

沿用上一步的工作区。第一条导出完整版并生成交互式分章统计，第二条只读核对已有成品。如需两版，在首次导出和后续复核时都加 `--all-editions`。目标 DOCX 须不存在，报告目录须为空或不存在，统计目录须为新路径。

~~~powershell
python -B -X utf8 scripts/export_editions.py --manifest $manifest --strict-cover --stats-dir counts/release
python -B -X utf8 scripts/export_editions.py --manifest $manifest --strict-cover --check
~~~

| 版本 | Word 文件 | 核验摘要 |
| --- | --- | --- |
| 完整版（默认） | `build/thesis.docx` | `validation/edition.json` |
| 无附录版（选中时） | `build/thesis_no_appendix.docx` | `validation/no_appendix/edition.json` |

以上路径相对示例工作区。使用原图时给导出和复核都加 `--embed-images`。脚本离线核对文档结构、引用和图件，不启动 Word。实际分页、字体和域刷新结果仍需作者在本机确认。

## 不导出 Word 也能比较章节字数

只需清单和相关分章。第一条显示完整版的统计 JSON。第二条只统计第 1.1 节及其子节，输出 Markdown。第三条在新的 `counts/review-1/` 目录写出两版对照网页、JSON、CSV 与 Markdown。

~~~powershell
python -B -X utf8 scripts/export_editions.py --manifest assets/starter/manifest.json --stats-only
python -B -X utf8 scripts/chapter_stats.py --manifest assets/starter/manifest.json --section 1.1 --format md
python -B -X utf8 scripts/chapter_stats.py --manifest $manifest --all-editions --out-dir counts/review-1 --format csv --format md
~~~

用浏览器打开 `index.html`，搜索标题、展开章节或切换「仅直属」与「含下级」。附录单列。脚本或 AI 可直接读同目录的 `chapters.json`，按节点查字数、段数、两版差值与源行范围。报告不含原段落和写作计划，分享前仍需检查标题与文件名。详见[分章统计与数据字段](references/chapter-stats.md)。

普通 Word 导出始终生成基于成品的 `body_stats.json` 和 `BODY_STATS.md`。`--stats-dir` 生成的报告按分章 Markdown 计算，也可与 `--assemble-only`、`--stats-only` 搭配。详见[导出组合](references/editions.md#选择产物)。

## 公式写在哪一行

行内关系完整写作 `$n=a+b$`。需要独立成行时，使用单行双美元符并给出编号，例如 `$$ n=a+b \tag{1-1} $$`。分章装配、预览同步和新建 Word 会自动检查[公式写法](references/markdown.md#表格及公式)，原命令无需加参数。只读复核旧稿的 `--check` 和 `--check-preview` 保持兼容，不能代替新稿检查。

## 私有资料由作者在本机合入

公共工作稿使用占位内容。题名、个人封面字段、致谢和成果由作者本人按[私有导出说明](references/private.md)运行 `scripts/private_export.py`。依次使用 `init`、`check`、`export`，每次显式指定 `--manifest` 和 `--private`。私有目录须独立于稿件、技能和 Git 仓库。只保留所选版本的 Word，按配置的相对路径写入私有目录下新建的 `export-…/`。

请勿将个人文件、私有成品或含身份信息的报告提交到仓库。需要 AI 代拟致谢时，只提供自己选定并授权使用的脱敏提纲。成果只润色已提供的事实，勿补写身份、归属或发表状态。

## 写作与核验

| 任务 | 说明 |
| --- | --- |
| 组织分章、题名与文献 | [Markdown 语法与引用](references/markdown.md) · [分章概览与定位](references/overview.md) |
| 核对标记、路径与图件 | [项目检查](references/checks.md) · [插图、分图与裁边](references/figures.md) |
| 导出与统计 | [多版本装配](references/editions.md) · [单稿导出、域与正文汉字数](references/word.md) |
| 延续已有稿件 | [版本归档、审阅交接与逐条回应](references/iterations.md) |
