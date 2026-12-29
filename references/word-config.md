# 修改论文版式

新建论文先选学位类型。改稿时先按下表找到唯一需要编辑的文件。分章项目从 `manifest.json` 的 `config` 找到根配置，单篇稿件用 `--config` 指定同一类文件。

| 要改的内容 | 修改位置 |
| --- | --- |
| 题名、摘要和正文 | 对应 Markdown 分章 |
| 装配顺序、版别、节选、提纲说明 | `manifest.json` |
| 本稿模板目录、输出名、图幅或样式例外 | `word_config.json` |
| 需要人工指定的列宽例外 | `source/table-widths.json` |
| 按需自动检查的必备二级标题及顺序 | `source/section-checks.json` |
| 原图的可见范围 | [裁边表](figures.md#png-的可见范围与限宽) `figures/crops.json` |
| 姓名、学号、导师等 | 作者本机的 [profile.json](private.md)，不提交 |

## 学位类型

本Skill支持电子科技大学中国学生用中文撰写的硕士学位论文。按研究生管理信息系统中的学位类型及专业代码选[研究生院模板](https://gr.uestc.edu.cn/info/1074/4090.htm)。博士、留学生专用版和英文正文不在此范围内。

| 学籍情况 | 新建或迁入单篇Markdown时的必填选项 | 中文扉页 |
| --- | --- | --- |
| 学术学位硕士 | `--degree academic` | 学科专业 |
| 专业学位硕士，按类别招生，未设具体领域 | `--degree professional` | 只列专业学位类别 |
| 专业学位硕士，设有具体领域 | `--degree professional-field` | 列专业学位类别和专业学位领域 |

例如，在Skill根目录运行 `python -B -X utf8 scripts/project.py init --root "D:/论文工作区" --degree professional-field`。[校方原件](../assets/templates/README.md)随Skill提供，导出前核对所选封面和共用规范的[文件名与指纹](word.md#模板文件名与指纹)。

新建或迁入单篇Markdown时，先询问尚未明确的模板类型。`--degree` 只用于写入初始配置。接手、分章迁移、日常构建和提交钩子按清单 `config` 指定的 `word_config.json` 选择版式。请勿用个人档案、环境变量或额外的导出开关覆盖学位类型。

已有稿保留原设置，学术学位用 `"preset": "uestc-master-v1"`，不设置领域开关。专业学位在根目录 `word_config.json` 中使用以下两项。按类别招生且未设具体领域的改为 `false`，如校方示例中代码末两位为00的情况。专业学位必须明确填入布尔值，避免误删领域行。

~~~json
{
  "preset": "uestc-professional-master-v1",
  "include_professional_field": true
}
~~~

切换前备份本地档案，核对原配置中是否有手写封面字段、模板文件名、指纹或栏位覆盖。用[当前类型的填写示例](private.md#只取填写示例)调整个人档案中的类别和领域字段。英文扉页填写**专业学位类别**的英文名。正文偶页仍按中文撰写规范使用“电子科技大学硕士学位论文”。导出后复核学位类型、领域行、日期、主席、评阅人及中英文题名。必须用匹配的校方模板，不能直接替换封面文字。

## 整篇图表样式

要让以后的本机Word构建和提交钩子都生成黑白图表，在项目根的 `word_config.json` 中加入顶层 `"chart_style": "mono"`，保留原有设置。下面是使用默认预设的最小示例。

~~~json
{
  "preset": "uestc-master-v1",
  "chart_style": "mono"
}
~~~

- 省略 `chart_style` 或填 `auto` 时，沿用每幅图的 `style`。单图也没指定时使用彩色 `print`。
- `print` 统一使用彩色，`mono` 统一使用黑白。单图原先就是目标样式时会保留自定义配色和纹理。切换到另一种样式时使用目标样式的默认配色、纹理或标记，原标记仍留在分章里。
- 只想看一次效果时，命令行 `--chart-style`（简写 `--style`）优先于项目配置。指定 `auto` 可临时恢复分章原有风格。参数仅影响Word原生图表，普通插图、截图和软件导出的波形保持原样。

在技能根运行下面的命令，按需选择一种。显式覆盖样式时，`checkpoint.py` 自动读取磁盘稿并生成独立预览，包含已保存的未提交修改。输出路径取返回的 `directory`，默认位于 `build/preview/`。该预览不会覆盖按提交交付的Word或更新提交索引。保留相同稿件和参数可复用预览。若要恢复默认隐藏的五项，可另加 `--complete`。

~~~powershell
$root = Read-Host '论文仓库根的绝对路径'
python -B -X utf8 scripts/checkpoint.py --root $root --chart-style mono
python -B -X utf8 scripts/checkpoint.py --root $root --chart-style print
python -B -X utf8 scripts/checkpoint.py --root $root --chart-style auto
~~~

更多用法见[单图配色和打印检查](figures.md#彩色和黑白打印)。若要把项目样式用于后续提交，按正常流程提交根配置。只改本地配置时用 `--preview` 先检查效果。

## 何时需要额外文件

- **表格**　先让脚本按内容分配列宽。它估算中英文字符宽度，尽量让数值和单位保持完整，并调整短表各列以减少跨页风险。若某些表需统一列宽以便对照，或实排后仍有明显断行，只登记这些表的权重。自动计算的尺寸已写入 Word，无需反向抄回源文件。最终分页仍取决于排版软件。
- **章节**　通常在[概述](overview.md)中核对标题、顺序与本章小结。若需要在导出时自动检查指定标题，单独约定规则。从当前章节自动提取的目录不能检测本应保留却已删掉的标题。

两类输入均可省略。启用时随稿提交。撤销最后一条例外时，同步去掉根配置中相应的引用和不再使用的文件。不要在构建目录维护人工输入。

## 按需增加设置

[最小配置](../assets/starter/word_config.json)只选择预设。分章工程由初始化脚本加上按题名导出的路径。默认用[技能本机模板](word.md#模板文件名与指纹)，无需在项目内另外存放。下面的例子同时启用两项可选输入。若只设列宽，去掉章节检查的那一行并调整逗号。

~~~json
{
  "preset": "uestc-master-v1",
  "paths": {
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
| [professional.json](../assets/word/professional.json) | 专业学位封面指纹、可选领域栏位及虚构类别示例 |
| [paths.json](../assets/word/paths.json) | 单篇默认路径、报告和缓存位置 |
| [tests.json](../assets/word/tests.json) | 导出回归测试用例 |

[配置读取脚本](../scripts/word_config.py)统一加载预设和本稿设置。接手时只需查有效路径，可运行[单篇准备命令](word.md#单篇稿件)。提交构建的回执记录技能提交、预设指纹和项目输入，复核历史交付时先核对这些记录。

## 旧稿迁移

整个工程迁入新目录时先做[迁移预览](migration.md)，留意输出名和模板目录的变化。若仅拆分旧配置，保留旧提交，在临时目录用 `word_config.split(word_config.load(path))` 得到文件名和内容映射。先验证新配置加载后和原配置逐项一致，再替换根配置并一起提交新文件。遇到同名文件、非空封面或未识别的自定义字段先停下核对。完成后[检查工程](checks.md)并对照拆分前后的 Word、图表与诊断。
