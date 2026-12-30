# 电子科技大学硕士论文写作与排版 Skill

`$uestc-thesis-md` 辅助AI Agent构思和撰写电子科技大学（UESTC）中文硕士学位论文，从Markdown分章写作到Word（DOCX）排版与格式校验，支持图表、公式、交叉引用和参考文献尾注。个人维护，非校方发布。

| 论文模板 | 中文扉页 | 选项 |
| --- | --- | --- |
| 学术学位硕士（学硕） | 学科专业 | `academic` |
| 专业学位硕士（专硕），设有领域 | 专业学位类别、专业学位领域 | `professional-field` |
| 专业学位硕士（专硕），未设领域 | 专业学位类别 | `professional` |

直接用自然语言说明学位类型即可。新建时未说明，Agent会先询问。已有项目沿用 `word_config.json`。仓库含[研究生院模板原件与撰写规范](assets/templates/README.md)。[模板选择与切换](references/word-config.md#学位类型) · [Agent使用指南](SKILL.md)

## 操作说明

在论文目录里，任选一句发给 Codex 等 AI Agent。在其他目录对话时，附上论文根目录的绝对路径。

```text
$uestc-thesis-md
$uestc-thesis-md status
$uestc-thesis-md build
$uestc-thesis-md 按第二章的计划和交接意见改正文，再同步概述
$uestc-thesis-md 新建专业学位硕士论文，设有专业学位领域
```

<a name="对话示例"></a>

<details>
<summary>更多对话示例</summary>

```text
$uestc-thesis-md 临时把全部原生图表切换为黑白，预览当前磁盘稿
$uestc-thesis-md 只看前置页，生成一份节选 Word
$uestc-thesis-md 给我一份省略附录和缩略词表的阅读稿
$uestc-thesis-md 现在啥情况？先给我最值得做的两件事
$uestc-thesis-md 核对 Git 和本机成品，看看有没有手改或待处理的意见，先别改稿
$uestc-thesis-md 已授权整稿核对，请保留改过的成品，列出提纲和分章笔记的差异
$uestc-thesis-md 检查本机是否适合提交后自动编译，条件满足就开启
$uestc-thesis-md 立即更新当前文件
$uestc-thesis-md 看看上游的新要求，先别改
$uestc-thesis-md 比较最近两次提交，只说正文发生了什么变化
$uestc-thesis-md 只审第二章，找出比较条件不一致的地方
$uestc-thesis-md 预览旧论文迁移，先别写入
$uestc-thesis-md 检查文献出处和缺少的原件
$uestc-thesis-md 把尚未核实的引用登记为待核占位
$uestc-thesis-md 缺图先留位，列出缺说明、待补数据和损坏的链接
$uestc-thesis-md 预览我刚保存的改动，先别提交
$uestc-thesis-md 列出各版 Word、正文统计和待核项
$uestc-thesis-md 哪些图在黑白打印时最可能看不清？
$uestc-thesis-md 新建论文 "D:/论文工作区"
```

</details>

只发技能名会得到下一步建议。`status` 查看当前进度，`build` 生成 Word。说“生成 Word”时，Agent 会区分已提交版本与磁盘草稿，并给出文件位置。详见[对话入口与更新](references/intents.md)。

**[使用入口 · SKILL.md](SKILL.md)**　·　[演示源稿与复现](assets/demo/README.md)　·　[版本记录](CHANGELOG.md)

[封面与正文](#word-排版效果)　·　[九种原生图表](#可编辑的-word-图表)　·　[黑白打印](#黑白打印对照)　·　[扉页至附录](#从扉页到附录)

**按需展开**　[写作与导出](#写作与导出)　·　[统一查看器](#统一查看器)　·　[写作概览](#写作概览)　·　[分版与统计](#分版与统计)　·　[检查记录](#检查记录)

## Word 排版效果

下方封面截图展示学术学位硕士模板。专业学位使用独立的校方封面和扉页。

以下截图取自 Microsoft Word 排版并更新目录后的演示稿。署名、编号和样品记录均为虚构。点击图片可查看原图。

**封面与题名分行**

[![封面与题名分行](assets/screenshots/cover.png)](assets/screenshots/cover.png)

**第一章 · 图表与交叉引用**

[![第一章 · 图表与交叉引用](assets/screenshots/chapter-one.png)](assets/screenshots/chapter-one.png)

**第二章 · 三级标题与脚注**

[![第二章 · 三级标题与脚注](assets/screenshots/chapter-two.png)](assets/screenshots/chapter-two.png)

**图 1-1 · 两幅分图各有分题，共用图号和总题**

[![图 1-1 · 两幅分图、分题和总题](assets/screenshots/word-panels.png)](assets/screenshots/word-panels.png)

**图 2-1 · 单图比较两组样品的合格率**

[![图 2-1 · 单图与比例标注](assets/screenshots/figure-single.png)](assets/screenshots/figure-single.png)

**表 1-1 与式（1-1）· 三线表、可编辑的 Word 公式与右侧编号**

[![三线表、行内公式、Word 原生分式与右侧编号](assets/screenshots/word-table-equation.png)](assets/screenshots/word-table-equation.png)

## 可编辑的 Word 图表

以下九张图采用虚构的图书馆数据，每张图都带有可编辑的内嵌工作簿。默认配色以亮蓝、珊瑚红和金黄为主，折线和散点用色稍深。[示例数据与 Markdown 源稿](assets/demo/charts/README.md)

**簇状柱形图 · 各月图书借阅量相对 1 月的变化**

[![簇状柱形图的 Word 截图](assets/screenshots/chart-column.png)](assets/screenshots/chart-column.png)

**簇状条形图 · 各分馆上半年的图书借阅量**

[![簇状条形图的 Word 截图](assets/screenshots/chart-bar.png)](assets/screenshots/chart-bar.png)

**折线图 · 工作日和周末的月度到馆人次**

[![折线图的 Word 截图](assets/screenshots/chart-line.png)](assets/screenshots/chart-line.png)

**堆积柱形图 · 每月活动总场次与各类活动的场次**

[![堆积柱形图的 Word 截图](assets/screenshots/chart-stacked-column.png)](assets/screenshots/chart-stacked-column.png)

**堆积条形图 · 各分馆的读者活动构成**

[![堆积条形图的 Word 截图](assets/screenshots/chart-stacked-bar.png)](assets/screenshots/chart-stacked-bar.png)

**面积图 · 活动开放名额与实际到场人次**

[![面积图的 Word 截图](assets/screenshots/chart-area.png)](assets/screenshots/chart-area.png)

**饼图 · 纸质馆藏的门类构成**

[![饼图的 Word 截图](assets/screenshots/chart-pie.png)](assets/screenshots/chart-pie.png)

**圆环图 · 上半年新增图书的来源**

[![圆环图的 Word 截图](assets/screenshots/chart-doughnut.png)](assets/screenshots/chart-doughnut.png)

**散点图 · 每场活动的开放名额与实际到场人数**

[![散点图的 Word 截图](assets/screenshots/chart-scatter.png)](assets/screenshots/chart-scatter.png)

### 黑白打印对照

**折线图 · 用标记形状和线型区分工作日与周末**

[![黑白折线图](assets/screenshots/chart-line-mono.png)](assets/screenshots/chart-line-mono.png)

**堆积柱形图 · 用纹理区分三类读者活动**

[![黑白堆积柱形图](assets/screenshots/chart-stacked-column-mono.png)](assets/screenshots/chart-stacked-column-mono.png)

**饼图 · 用扇区纹理区分馆藏门类**

[![黑白饼图](assets/screenshots/chart-pie-mono.png)](assets/screenshots/chart-pie-mono.png)

## 从扉页到附录

### 中英文扉页与授权签字栏

**中文扉页**

[![中文扉页](assets/screenshots/title-zh.png)](assets/screenshots/title-zh.png)

**英文扉页**

[![英文扉页](assets/screenshots/title-en.png)](assets/screenshots/title-en.png)

**授权页签字栏节选**

[![授权页签字栏节选](assets/screenshots/declaration.png)](assets/screenshots/declaration.png)

### 双语摘要、关键词、符号与缩略词

**中文摘要与关键词**

[![中文摘要与关键词](assets/screenshots/abstract-zh.png)](assets/screenshots/abstract-zh.png)

**英文摘要与关键词**

[![英文摘要与关键词](assets/screenshots/abstract-en.png)](assets/screenshots/abstract-en.png)

**主要符号表**

[![主要符号表](assets/screenshots/symbols.png)](assets/screenshots/symbols.png)

**缩略词表**

[![缩略词表](assets/screenshots/abbreviations.png)](assets/screenshots/abbreviations.png)

### 三级目录、图目录与表目录

**三级目录**

[![三级目录](assets/screenshots/toc.png)](assets/screenshots/toc.png)

**图目录 · 两幅分图仅收录一条总题**

[![图目录](assets/screenshots/figures-index.png)](assets/screenshots/figures-index.png)

**表目录**

[![表目录](assets/screenshots/tables-index.png)](assets/screenshots/tables-index.png)

### 页眉页脚、注释与参考文献

**式（2-1）· 加权公式、解释百分点的脚注与页码**

[![加权公式、解释性脚注与页码](assets/screenshots/footnote.png)](assets/screenshots/footnote.png)

**参考文献 · 按正文引用顺序编号**

[![参考文献与顺序编号](assets/screenshots/references.png)](assets/screenshots/references.png)

### 附录、致谢与科研成果

**附录 A · 术语说明**

[![附录 A · 术语说明](assets/screenshots/appendix-a.png)](assets/screenshots/appendix-a.png)

**附录 B · 编号表、表注与文献复引**

[![附录 B · 编号表与表注](assets/screenshots/appendix-b.png)](assets/screenshots/appendix-b.png)

**致谢**

[![致谢](assets/screenshots/acknowledgements.png)](assets/screenshots/acknowledgements.png)

**科研成果页**

[![科研成果页](assets/screenshots/achievements.png)](assets/screenshots/achievements.png)

---

<a name="写作与导出"></a>

<details>
<summary><strong>写作与导出 · 图表设置和个人资料</strong></summary>

首次动笔时，Agent 会先确认你有没有指定的写作 Skill、导师要求或范文。也可采用[内置基础写作指导](references/writing-style.md)，再用[写后审读](references/review.md)检查结构和论据。

图表编号和交叉引用由 Skill 处理。演示稿中两组共 20 件样品，18 件合格。[第一章](assets/demo/chapters/ch01.md)用两幅 SVG 分别标记每件样品的结果，[第二章](assets/demo/chapters/ch02.md)用一幅比例图比较两组。

分章可直接引用 [CSV、XLSX 和 Markdown 表格](references/figures.md#word内嵌图表)。在 Word 中选择“编辑数据”即可打开内嵌工作簿。变化率图把基准行留在工作簿中，图上只显示比较项。

可为单图指定配色和纹理，也可在 [Word 配置](references/word-config.md)里设置全稿的 `chart_style`。`auto` 沿用单图设置，未指定时使用彩色。`print` 统一使用彩色，`mono` 统一使用黑白。切换风格时改用目标风格的默认配色和纹理，同风格的自定义设置会保留。

只想看一次黑白效果时，在技能目录运行 `python -B -X utf8 scripts/checkpoint.py --root "<论文根>" --chart-style mono`。命令行优先于项目设置，并生成[独立预览](references/word-config.md#整篇图表样式)。

交给 AI 前请先脱敏，真实资料由[作者在本机填写](references/private.md)。本机 Word 构建会使用项目的 `profile.json`，分享前请核对封面。

</details>

<a name="统一查看器"></a>

<details>
<summary><strong>统一查看器</strong></summary>

打开 `build/index.html`，先选版本，再选总览、字数、概述与计划、诊断或图件说明。可用 `?view=chapters` 直达字数树。Git 只保存静态入口，本机生成的数据和文档另存。详见[初始化与修复](references/iterations.md#如何查阅历次交付)、[按需节选](references/editions.md#按需导出节选阅读稿)和[自动构建](references/iterations.md#本机自动构建)。

</details>

<a name="写作概览"></a>

<details>
<summary><strong>写作概览 · 章节、目录与图表规划</strong></summary>

[第二章概览](references/overview.md)显示章节层级、源文件行号、逐节导读和写作提示。导读说明这一节讲什么、从哪里讲到哪里。修改意见写进分章的 `plan` 注释或 `HANDOFF.md`。分章标注只保留在源稿和本机笔记中。

**章节概览与写作提示**

[![章节概览与写作提示](assets/screenshots/outline.png)](assets/screenshots/outline.png)

**全稿 Markdown 目录与标题层级**

[![全稿目录与标题层级](assets/screenshots/directory.png)](assets/screenshots/directory.png)

**图表规划清单 · 同一图号下列出分图布局、分题和素材路径**

[![图表规划清单](assets/screenshots/captions.png)](assets/screenshots/captions.png)

</details>

<a name="分版与统计"></a>

<details>
<summary><strong>分版与统计 · 完整版和无附录版</strong></summary>

日常 Word 保留正文目录，隐藏图目录、表目录、主要符号表、缩略词表和附录。需要[完整稿](references/editions.md#日常构建与完整稿)时可单独导出。文件名取自中文题名。

[按需增加第二版](assets/demo/README.md#复现双版-word-与统计)后，演示稿两版各含 2 幅编号图和 2 个编号公式。

- **完整版**有 528 个正文汉字、2 张编号表、23 个目录链接和 2 次文献引用。两个附录另计 229 个汉字。
- **无附录版**有 512 个正文汉字、1 张编号表、16 个目录链接和 1 次文献引用。省去[第 1.2 节](assets/demo/chapters/ch01.md#12-合格率计算)和[第 2.2 节](assets/demo/chapters/ch02.md#22-汇总方法)的附录指引后，正文分别少 7 字和 9 字，共少 16 字。

[交互统计报告](references/chapter-stats.md)可逐级展开、搜索标题和查看源行。

[![第 1.2 节少 7 字，第 2.2 节少 9 字，正文差值共 16 字](assets/screenshots/chapter-stats.png)](assets/screenshots/chapter-stats.png)

</details>

<a name="检查记录"></a>

<details>
<summary><strong>检查记录 · 成品指纹、正文字数和独立核验</strong></summary>

Git 工作树干净也可能有人改过本机 Word 或笔记。`status` 会[核对成品指纹](references/intents.md#核对成品改动)，无需启动 Word 或重新编译。

图表检查会提示全零的分类或系列，并保留有效零值。印前检查会提示转成灰度后过于接近的颜色。实际效果还取决于打印机和缩放比例。

演示稿两版均通过 [51 项离线核验](references/word.md#报告和排错)。以下 Markdown 报告取自示例完整版。

**Word 正文字数 · 按章统计普通段落**

[![Word 正文字数](assets/screenshots/body-stats.png)](assets/screenshots/body-stats.png)

**独立核验记录节选 · 文件结构、尾注和图件**

[![独立核验记录节选](assets/screenshots/word-audit.png)](assets/screenshots/word-audit.png)

</details>

## 许可与署名

本项目的原创代码和文档采用[MIT许可证](LICENSE)。欢迎Fork、修改和再发布。分发全部或实质性部分时，请保留原作者[WZTong（WZ-Tong）](https://github.com/WZ-Tong)的版权声明和完整许可文本。

仅使用本Skill撰写论文，无需在论文中署名工具作者。校方模板、标识和第三方材料的权利归各自权利人所有。
