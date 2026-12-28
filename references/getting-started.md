# 安装、对话与命令行

[技能入口](../SKILL.md) · [安装技能](#安装技能) · [对话用法](#对话用法) · [工作目录](#工作目录) · [命令行快速开始](#快速开始) · [选择版本](#选择导出版本) · [作者填写](private.md)

## 安装技能

准备 Git 和 Python 3.10 及以上版本。在**终端**执行下面的 PowerShell 命令，安装到当前用户的技能目录。若只供一个仓库使用，在仓库根目录将第一行的 `$HOME` 换成 `$PWD`。两种位置任选其一，已安装则跳过。

~~~powershell
$skill = Join-Path $HOME '.agents/skills/uestc-thesis-md'
git clone https://github.com/WZ-Tong/uestc-thesis-md.git $skill
Test-Path -LiteralPath (Join-Path $skill 'SKILL.md')
~~~

最后一行应返回 `True`，表示技能根目录包含 [SKILL.md](../SKILL.md)。在 Codex 中输入 `$` 选择技能，若未识别再重启 Codex。详见 [Codex 技能说明](https://developers.openai.com/codex/skills/)。

## 对话用法

在论文工作区打开 Codex 对话，输入 `$uestc-thesis-md`，说明任务和允许处理的范围。下面每条都可单独发送。新建时指定空目录，已有项目把 `work/manifest.json` 换成实际脱敏稿的[分章清单](../assets/starter/manifest.json)。

**只读审稿**

~~~text
$uestc-thesis-md 请只读检查 work/manifest.json 对应的脱敏稿，列出引文、图表和公式问题的文件名、行号与修复建议，不改稿、不导出。
~~~

若需改稿，另行说明允许修改的章节和依据。

**新建**

~~~text
$uestc-thesis-md 请用公开起步示例在 work/ 新建脱敏分章工程，保留模板占位，说明各章在哪里编辑。
~~~

**统计**

~~~text
$uestc-thesis-md 请按 work/manifest.json 统计正文各章汉字数，附录单列，在新目录 counts/review/ 生成交互网页和 JSON。
~~~

**导出**

~~~text
$uestc-thesis-md 请按 work/manifest.json 核对脱敏稿和模板，导出完整版 Word，报告成品路径、正文汉字数和待填项，保留已有输出。
~~~

起步工程在 `work/thesis/` 编辑，示例统计网页在 `work/counts/review/index.html`，Word 在 `work/build/thesis.docx`。已有工程以清单和配置为准。检查与统计不需要校方模板，导出 Word 要先备齐[两份模板](word.md#模板文件名与指纹)。

## 私有资料由作者在本机合入

**[本人填写中英文题名与封面](private.md)**　只填一份 `profile.json`。作者导出先用迭代根目录的文件，再找 `~/.uestc/profile.json`，两者不合并。两处都没有时提示初始化，并用稿件题名和空白封面字段生成占位稿。普通导出和统计不会自动查找档案。

**致谢和科研成果写在清单指定的 Markdown 分章，普通合稿和 Word 也包含这些文字。** 分享、提交或交给 Codex 处理前，先脱敏相关分章和衍生文件。不要提供个人档案或带身份信息的成品。

## 工作目录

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
│  ├─ figures/samples/         group-a.svg、group-b.svg
│  └─ draft.md                 生成的合稿
├─ materials/figures.json      图件说明
└─ build/                      导出的 Word
~~~

在 `thesis/chapters/ch01.md` 中用 `../figures/samples/group-a.svg` 引图。该路径相对分章所在目录，装配为 `thesis/draft.md` 时自动改为 `figures/samples/group-a.svg`。可[复现演示](../assets/demo/README.md)查看实际效果。图件按稳定主题分子目录，正文和附录可引用同一文件。各版从清单装配，合稿位于 `thesis/` 下。校方模板和原始证据可在迭代根共享，插入论文的文件须保留在稿内。详见[图件路径](figures.md)和[跨稿归档](iterations.md#跨稿共享与归档)。

## 快速开始

以下命令在技能根目录的 PowerShell 7 终端运行，可独立于 Codex 使用。转换脚本只依赖 Python 标准库。

### 1. 不用校方模板，先读一节

~~~powershell
python -B -X utf8 scripts/overview.py --manifest assets/starter/manifest.json --section 1.1
python -B -X utf8 scripts/check_project.py --manifest assets/starter/manifest.json
~~~

第一条显示[起步分章](../assets/starter/thesis/chapters/ch01.md)的标题、源文件行号、概述与写作提示。第二条只读检查引用、标记、图件和路径。起步稿中的空图、待填项和缺少模板会产生提示。加 `--json` 输出结构化结果，`--strict` 让警告也返回非零退出码。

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

从[电子科技大学研究生院](https://gr.uestc.edu.cn/xiazai/114/3917)获取校方模板，按[文件名和指纹说明](word.md#模板文件名与指纹)核对内容。在 `$work/templates/` 放入学术硕士封面及扉页 `uestc-master-cover.docx` 和中国学生论文撰写规范 `uestc-thesis-guidelines-zh.docx`。也可在工作配置中指向已有共享模板。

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
| 核对标记、路径与图件 | [项目检查](checks.md) · [插图、分图与裁边](figures.md) |
| 导出与统计 | [多版本装配](editions.md) · [单稿导出、域与正文汉字数](word.md) |
| 延续已有稿件 | [版本归档、审阅交接与逐条回应](iterations.md) |
