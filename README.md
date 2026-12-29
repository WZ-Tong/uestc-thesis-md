# 电子科技大学硕士论文写作与排版

**从构思提纲、分章写作到生成和校验 Word，这款 Skill 帮助 AI Agent 按电子科技大学学术硕士论文规范与你协作。**

用 Markdown 写作，图表编号和交叉引用由 Skill 处理。在分章里直接引用 CSV、XLSX 或正文表格，即可生成[带内嵌工作簿的可编辑 Word 图表](references/figures.md#word内嵌图表)。首次动笔时，Agent 会先确认你有没有指定的写作 Skill、导师要求或范文。也可直接采用[内置基础写作指导](references/writing-style.md)，再用[写后审读](references/review.md)检查结构和论据。

在论文目录里，任选一句发给 Codex 等 AI Agent。

```text
$uestc-thesis-md
$uestc-thesis-md status
$uestc-thesis-md build
$uestc-thesis-md 按第二章的计划和交接意见改正文，再同步概述
```

<details>
<summary>更多对话示例</summary>

```text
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

在其他目录对话时，附上论文根目录的绝对路径。只发技能名会得到下一步建议。说“生成 Word”时，Agent 会区分已提交版本与磁盘草稿，给出可打开的文件位置。详见[对话入口与更新](references/intents.md)。

**[使用入口 · SKILL.md](SKILL.md)**　·　[演示源稿与复现](assets/demo/README.md)　·　[写作概览](#写作概览)　·　[分版与统计](#分版与统计)　·　[版本记录](CHANGELOG.md)

**统一查看器**　打开 `build/index.html`，先选版本，再选总览、字数、概述与计划、诊断或图件说明。可用 `?view=chapters` 直达字数树。Git 只保存静态入口，本机生成的数据和文档另存。详见[初始化与修复](references/iterations.md#如何查阅历次交付)、[按需节选](references/editions.md#按需导出节选阅读稿)和[自动构建](references/iterations.md#本机自动构建)。

Git 工作树干净也可能有人改过本机 Word 或笔记。`status` 会[核对成品指纹](references/intents.md#核对成品改动)，无需启动 Word 或重新编译。

## Word 排版效果

两组共 20 件样品，18 件合格。以下用这篇短论文展示排版效果，署名、编号与样品记录均为虚构。点击图片可放大。

| 封面与题名分行 | 第一章 · 图表与交叉引用 | 第二章 · 三级标题与脚注 |
| :---: | :---: | :---: |
| [![封面与题名分行](assets/screenshots/cover.png)](assets/screenshots/cover.png) | [![第一章 · 图表与交叉引用](assets/screenshots/chapter-one.png)](assets/screenshots/chapter-one.png) | [![第二章 · 三级标题与脚注](assets/screenshots/chapter-two.png)](assets/screenshots/chapter-two.png) |

**单图与分图**　[第一章](assets/demo/chapters/ch01.md)用两幅 SVG 分别标记每件样品的结果，共用一个图号和总题。[第二章](assets/demo/chapters/ch02.md)用一幅比例图比较两组。

| 图 1-1 · 两幅分图、分题和总题 | 图 2-1 · 单图与比例标注 |
| :---: | :---: |
| [![图 1-1 · 两幅分图、分题和总题](assets/screenshots/word-panels.png)](assets/screenshots/word-panels.png) | [![图 2-1 · 单图与比例标注](assets/screenshots/figure-single.png)](assets/screenshots/figure-single.png) |

**三线表与公式**　表 1-1 汇总两组数据，式（1-1）计算总体合格率。公式是可编辑的 Word 数学对象，编号靠右。

[![三线表、行内公式、Word 原生分式与右侧编号](assets/screenshots/word-table-equation.png)](assets/screenshots/word-table-equation.png)

## 可编辑的 Word 图表

下列截图来自一份独立的虚构图书馆样稿。点击图片查看大图。每张图都可在 Word 中用“编辑数据”打开内嵌工作簿。源稿支持 [CSV、XLSX 和 Markdown 表格](references/figures.md#word内嵌图表)，可选彩色或灰阶样式。

| 簇状柱形图 · 相对变化 | 簇状条形图 · 分类比较 | 折线图 · 有序变化 |
| :---: | :---: | :---: |
| [![簇状柱形图的 Word 截图](assets/screenshots/chart-column.png)](assets/screenshots/chart-column.png) | [![簇状条形图的 Word 截图](assets/screenshots/chart-bar.png)](assets/screenshots/chart-bar.png) | [![折线图的 Word 截图](assets/screenshots/chart-line.png)](assets/screenshots/chart-line.png) |
| **堆积柱形图 · 比较总量** | **堆积条形图 · 比较构成** | **面积图 · 展示数量变化** |
| [![堆积柱形图的 Word 截图](assets/screenshots/chart-stacked-column.png)](assets/screenshots/chart-stacked-column.png) | [![堆积条形图的 Word 截图](assets/screenshots/chart-stacked-bar.png)](assets/screenshots/chart-stacked-bar.png) | [![面积图的 Word 截图](assets/screenshots/chart-area.png)](assets/screenshots/chart-area.png) |
| **饼图 · 份额** | **圆环图 · 占比** | **散点图 · 两个数值变量** |
| [![饼图的 Word 截图](assets/screenshots/chart-pie.png)](assets/screenshots/chart-pie.png) | [![圆环图的 Word 截图](assets/screenshots/chart-doughnut.png)](assets/screenshots/chart-doughnut.png) | [![散点图的 Word 截图](assets/screenshots/chart-scatter.png)](assets/screenshots/chart-scatter.png) |

[查看示例数据与 Markdown](assets/demo/charts/README.md) · [选择图表类型](references/figures.md#word内嵌图表)

变化率图把基准行留在工作簿中，横轴只列比较项。检查器会提示全零的分类或系列，保留有效零值。

**黑白打印对照**　折线用不同点形和线型，堆积柱和扇区用纹理区分类别。可在单图标记中自定义配色。印前检查会提示转成灰度后过于接近的颜色，实际效果还取决于打印机和缩放比例。

| 点形与线型 | 堆积填充 | 扇区填充 |
| :---: | :---: | :---: |
| [![黑白折线图](assets/screenshots/chart-line-mono.png)](assets/screenshots/chart-line-mono.png) | [![黑白堆积柱形图](assets/screenshots/chart-stacked-column-mono.png)](assets/screenshots/chart-stacked-column-mono.png) | [![黑白饼图](assets/screenshots/chart-pie-mono.png)](assets/screenshots/chart-pie-mono.png) |

## 从扉页到附录

<details>
<summary><strong>中英文扉页与授权签字栏</strong></summary>

中英文题名及对应信息分别排入两张扉页。授权页只展示签字栏局部，签名留空。

| 中文扉页 | 英文扉页 |
| :---: | :---: |
| [![中文扉页](assets/screenshots/title-zh.png)](assets/screenshots/title-zh.png) | [![英文扉页](assets/screenshots/title-en.png)](assets/screenshots/title-en.png) |

[![授权页签字栏节选](assets/screenshots/declaration.png)](assets/screenshots/declaration.png)

</details>

<details>
<summary><strong>双语摘要、关键词、符号与缩略词</strong></summary>

中英文摘要各有四个关键词。主要符号和缩略词分别成表。

| 中文摘要与关键词 | 英文摘要与关键词 |
| :---: | :---: |
| [![中文摘要与关键词](assets/screenshots/abstract-zh.png)](assets/screenshots/abstract-zh.png) | [![英文摘要与关键词](assets/screenshots/abstract-en.png)](assets/screenshots/abstract-en.png) |

| 主要符号表 | 缩略词表 |
| :---: | :---: |
| [![主要符号表](assets/screenshots/symbols.png)](assets/screenshots/symbols.png) | [![缩略词表](assets/screenshots/abbreviations.png)](assets/screenshots/abbreviations.png) |

</details>

<details>
<summary><strong>三级目录、图目录与表目录</strong></summary>

主目录按三级标题展开，图表分别编目。两幅分图只用总题占一条图目录记录。

[![三级目录](assets/screenshots/toc.png)](assets/screenshots/toc.png)

| 图目录 | 表目录 |
| :---: | :---: |
| [![图目录](assets/screenshots/figures-index.png)](assets/screenshots/figures-index.png) | [![表目录](assets/screenshots/tables-index.png)](assets/screenshots/tables-index.png) |

</details>

<details>
<summary><strong>页眉页脚、注释与参考文献</strong></summary>

上方两张正文整页展示奇偶页眉和连续页码。式（2-1）下方的脚注解释百分点，文献尾注集中排在参考文献节。

[![加权公式、解释性脚注与页码](assets/screenshots/footnote.png)](assets/screenshots/footnote.png)

[![参考文献与顺序编号](assets/screenshots/references.png)](assets/screenshots/references.png)

</details>

<details>
<summary><strong>附录、致谢与科研成果</strong></summary>

附录 A 分节解释术语，附录 B 用表 B-1 复核样品计数，并附表注和文献复引。致谢与成果均为示例文字。

| 附录 A · 术语说明 | 附录 B · 编号表与表注 |
| :---: | :---: |
| [![附录 A · 术语说明](assets/screenshots/appendix-a.png)](assets/screenshots/appendix-a.png) | [![附录 B · 编号表与表注](assets/screenshots/appendix-b.png)](assets/screenshots/appendix-b.png) |

| 致谢 | 科研成果页 |
| :---: | :---: |
| [![致谢](assets/screenshots/acknowledgements.png)](assets/screenshots/acknowledgements.png) | [![科研成果页](assets/screenshots/achievements.png)](assets/screenshots/achievements.png) |

</details>

演示截图取自 Microsoft Word 排版的副本。脚本生成目录域，截图中的页码由 Word 更新目录、图目录和表目录并重新分页后得到。

## 写作概览

左图是[第二章概览](references/overview.md)，显示章节层级、源文件行号、逐节概述和写作提示。右图是合稿的 Markdown 目录。修改意见写进分章的 `plan` 注释或 `HANDOFF.md`。分章标注保留在源稿和本机笔记中，合稿与 Word 不收录。

| 章节概览与写作提示 | 全稿目录与标题层级 |
| :---: | :---: |
| [![章节概览与写作提示](assets/screenshots/outline.png)](assets/screenshots/outline.png) | [![全稿目录与标题层级](assets/screenshots/directory.png)](assets/screenshots/directory.png) |

<details>
<summary><strong>查看图表规划清单</strong></summary>

每条题注对应一个图号或表号。分图的布局、分题和素材路径集中列在同一行。

[![图表规划清单](assets/screenshots/captions.png)](assets/screenshots/captions.png)

</details>

## 分版与统计

日常 Word 保留正文目录，隐藏图目录、表目录、主要符号表、缩略词表和附录。需要[完整稿](references/editions.md#日常构建与完整稿)时可单独导出。文件名取自中文题名。下表展示[按需增加第二版](assets/demo/README.md#复现双版-word-与统计)后的对照效果。演示稿保留[第 1.2 节](assets/demo/chapters/ch01.md#12-合格率计算)和[第 2.2 节](assets/demo/chapters/ch02.md#22-汇总方法)的附录指引。无附录版自动省去这两句，正文少 16 个汉字。

| 演示稿 | 正文汉字 | 编号图 | 编号表 | 编号公式 | 目录链接 | 文献引用 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 完整版 | 528 | 2 | 2 | 2 | 23 | 2 次 |
| 无附录版 | 512 | 2 | 1 | 2 | 16 | 1 次 |

[交互统计报告](references/chapter-stats.md)可逐级展开、搜索标题和查看源行。两个附录另计 229 个汉字。两版均通过 [51 项离线核验](references/word.md#报告和排错)。

[![第 1.2 节少 7 字，第 2.2 节少 9 字，正文差值共 16 字](assets/screenshots/chapter-stats.png)](assets/screenshots/chapter-stats.png)

<details>
<summary><strong>查看 Word 正文字数和核验记录</strong></summary>

下列 Markdown 报告取自示例完整版。左图按成品逐章统计普通段落，右图节选文件结构、尾注和图件的检查结果。

| Word 正文字数 | 独立核验记录节选 |
| :---: | :---: |
| [![Word 正文字数](assets/screenshots/body-stats.png)](assets/screenshots/body-stats.png) | [![独立核验记录节选](assets/screenshots/word-audit.png)](assets/screenshots/word-audit.png) |

</details>

本项目由个人维护，非电子科技大学官方发布。交给 AI 前请先脱敏，真实资料由[作者在本机填写](references/private.md)。本机Word构建会使用项目的 `profile.json`，分享前请核对封面。
