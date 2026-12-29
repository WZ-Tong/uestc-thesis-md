# 修改论文版式

新建论文直接用默认值。改稿时先按下表找到唯一需要编辑的文件。分章项目从 `manifest.json` 的 `config` 找到根配置，单篇稿件用 `--config` 指定同一类文件。

| 要改的内容 | 修改位置 |
| --- | --- |
| 题名、摘要和正文 | 对应 Markdown 分章 |
| 装配顺序、版别、节选、提纲说明 | `manifest.json` |
| 本稿模板目录、输出名、图幅或样式例外 | `word_config.json` |
| 需要人工指定的列宽例外 | `source/table-widths.json` |
| 按需自动检查的必备二级标题及顺序 | `source/section-checks.json` |
| 原图的可见范围 | [裁边表](figures.md#png-的可见范围与限宽) `figures/crops.json` |
| 姓名、学号、导师等 | 作者本机的 [profile.json](private.md)，不提交 |

## 何时需要额外文件

- **表格**　先让脚本按内容分配列宽。它估算中英文字符宽度，尽量让数值和单位保持完整，并调整短表各列以减少跨页风险。若某些表需统一列宽以便对照，或实排后仍有明显断行，只登记这些表的权重。自动计算的尺寸已写入 Word，无需反向抄回源文件。最终分页仍取决于排版软件。
- **章节**　通常在[概述](overview.md)中核对标题、顺序与本章小结。若需要在导出时自动检查指定标题，单独约定规则。从当前章节自动提取的目录不能检测本应保留却已删掉的标题。

两类输入均可省略。启用时随稿提交。撤销最后一条例外时，同步去掉根配置中相应的引用和不再使用的文件。不要在构建目录维护人工输入。

## 按需增加设置

[最小配置](../assets/starter/word_config.json)只选择预设。分章工程由初始化脚本加上模板目录和按题名导出的路径。下面的例子同时启用两项可选输入。若只设列宽，去掉章节检查的那一行并调整逗号。

~~~json
{
  "preset": "uestc-master-v1",
  "paths": {
    "template_dir": "source/templates",
    "docx": "build/{title}.docx"
  },
  "column_widths_file": "source/table-widths.json",
  "structural_sections_file": "source/section-checks.json"
}
~~~

路径相对配置所在目录，使用正斜线。两项外置文件使用示例中的固定路径。**有声明就必须有文件**，没有自定义数据时可省略对应声明。只添加文件不会自动启用。分章清单、配置和引用的输入应在同一提交中保持一致。

**列宽**　在 `source/table-widths.json` 中按[稳定表标识](markdown.md#自动编号)给每列一个正权重。增删表格时，其他表不必随显示序号改名。

~~~json
{
  "表{样品分组与检测结果}": [2, 3, 4]
}
~~~

**章节检查**　在 `source/section-checks.json` 中写章序和按顺序出现的二级标题。设置 `last` 为真时，最后一项须为本章末节。重排或改名时同步核对规则。校验不会生成标题。

~~~json
[
  {"chapter": 2, "titles": ["试验条件", "本章小结"], "last": true}
]
~~~

**版式例外**　在 `word_config.json` 中只添加要改变的键，例如 `"image_max_mm": [150, 180]`。对象按键合并，数组整体替换。用 `"figure_crops": "figures/crops.json"` 引用裁边表。不要将整套默认配置复制进项目，也不要在配置中填写封面信息。

## 维护通用规则

校方要求变化时再按领域修改技能中的预设，并检查受影响的旧稿。为单篇论文调整时只改论文项目。

| 技能文件 | 负责内容 |
| --- | --- |
| [layout.json](../assets/word/layout.json) | 版心、尺寸、页眉与图幅上限 |
| [typography.json](../assets/word/typography.json) | 字体、段落、标题与目录样式 |
| [sections.json](../assets/word/sections.json) | 文稿组成、目录层级、编号与域 |
| [template.json](../assets/word/template.json) | 封面字段与必填性、题名断行、模板定位和指纹 |
| [paths.json](../assets/word/paths.json) | 单篇默认路径、报告和缓存位置 |
| [tests.json](../assets/word/tests.json) | 导出回归测试用例 |

[配置读取脚本](../scripts/word_config.py)统一加载预设和本稿设置。接手时只需查有效路径，可运行[单篇准备命令](word.md#单篇稿件)。提交构建的回执记录技能提交、预设指纹和项目输入，复核历史交付时先核对这些记录。

## 旧稿迁移

整个工程迁入新目录时先做[迁移预览](migration.md)，留意输出名和模板目录的变化。若仅拆分旧配置，保留旧提交，在临时目录用 `word_config.split(word_config.load(path))` 得到文件名和内容映射。先验证新配置加载后和原配置逐项一致，再替换根配置并一起提交新文件。遇到同名文件、非空封面或未识别的自定义字段先停下核对。完成后[检查工程](checks.md)并对照拆分前后的 Word、图表与诊断。
