# 青溪图书馆上半年服务简报

这里用虚构的图书馆记录演示九种 Word 原生图表。查看[图表效果](../../../README.md#可编辑的-word-图表)或[分章 Markdown 源码](chapter.md)。Markdown 里的数据地址采用图片语法，普通阅读器可能只显示替代文字。请用编辑器查看图表上方的列名与样式声明。

## 数据和选型

| 图形 | kind | 原始数据 |
| --- | --- | --- |
| 簇状柱形图 | `column` | [monthly_loans.csv](monthly_loans.csv) |
| 簇状条形图 | `bar` | [branch_loans.csv](branch_loans.csv) |
| 带标记的折线图 | `line` | [visits.csv](visits.csv) |
| 堆积柱形图 | `stacked_column` | [monthly_events.csv](monthly_events.csv) |
| 堆积条形图 | `stacked_bar` | [branch_events.csv](branch_events.csv) |
| 面积图 | `area` | [attendance.csv](attendance.csv) |
| 饼图 | `pie` | [holdings.csv](holdings.csv) |
| 圆环图 | `doughnut` | [acquisitions.csv](acquisitions.csv) |
| 散点图 | `scatter` | [june_events.csv](june_events.csv) |

## 在本机复现

从技能根目录运行下列命令，生成的 Word 只包含图表与题注。使用新的输出位置，避免与已有文件重名。

~~~powershell
python -B -X utf8 assets/demo/charts/make_sample.py --out "$env:TEMP/library-charts.docx"
~~~

加上 `--style mono` 可以生成黑白图册。若自行修改数据，请同步核对月报与分馆汇总，示例脚本会检查原简报中的合计数。

在 Word 中选择图表并使用“编辑数据”核对内嵌工作簿。对文档的改动不会回写 CSV。要保留改动，请编辑源数据并重新生成。导出脚本无需启动 Office。

[回到技能入口](../../../SKILL.md) · [图表语法和适用条件](../../../references/figures.md#word内嵌图表)
