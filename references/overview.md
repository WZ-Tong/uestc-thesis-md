# 分章概览与定位

想查某节写到了哪里、有哪些待办时，用 `overview.py`。允许生成快照时显式加 `--build`，读取全部脱敏正文并按日常稿选择标题。仅查日常稿且不写入时用[只读查询](query.md)。仅在获准读取附录后使用 `--build --complete` 或不加 `--build` 的原始分章查询。只获准读一章时，直接打开指定分章或用[选章审读](review.md#选范围)。前后置材料只参与清单路径检查，不读其正文。

## 先构建再阅读

问“最新”默认看已保存的工作稿。无需先提交，也无需模板、个人档案或 Word。先按[状态检查](intents.md#只问进展)确认选对论文仓库，区分磁盘稿、暂存区、HEAD 和最近成品。工作稿构建使用工程根的 `manifest.json`，正文和附录放在 `source/chapters/`、`source/appendices/` 或清单同级的 `chapters/`、`appendices/`。单篇稿件或非标准分章目录先确认实际范围，不能直接套用这条命令。以下命令在技能安装目录运行。

~~~powershell
$root = (Resolve-Path -LiteralPath (Read-Host '论文仓库根的绝对路径')).Path
$manifest = Join-Path $root 'manifest.json'
$view = python -B -X utf8 scripts/overview.py --manifest $manifest --build | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or -not $view.ok) { throw '请先检查清单、分章和现有概述目录。' }
$outline = Join-Path $root $view.outline
$notes = Join-Path $root $view.notes
Get-Content -LiteralPath $outline -Encoding utf8
~~~

默认提纲与日常 Word 范围一致，保留正文目录，省略图目录、表目录、主要符号表、缩略词表与附录。指定完整稿时，在上述 `--build` 后加 `--complete`。不能把默认稿未列出的部分判断为源稿缺失。

只查层级、范围或写作计划时，可把最后一行换成读取 `$notes`。以下例子在同一终端筛出正文的一、二级标题，保留清单顺序。

~~~powershell
$report = Get-Content -LiteralPath $notes -Encoding utf8 -Raw | ConvertFrom-Json
$report.sections | Where-Object { $_.kind -eq 'chapter' -and $_.level -le 2 } |
    Select-Object level,title,source,start,end
~~~

| 用户要看 | 读取与回答 |
| --- | --- |
| 最新提纲、outline | 读 `outline.md`。按[层级和导读选项](#选择提纲层级和导读)查看版本差异、标题与导读，不含内部计划。 |
| 最新概述、overview、哪里待改 | 读 `notes.json` 的 `sections`，区分 `overview` 和 `plan`。按 `source`、`start`、`end` 回到获准分章核对。 |
| 目录树、章节安排 | 顺序遍历 `sections`，用 `kind` 和 `level` 选择范围和层级。单独说明前后置和附录是否计入。概述中的前后置标题来自清单，不能据此断言实际分章或 Word 目录一定相同。 |
| 检查结构是否合理 | 对照[标题与组织](writing/structure.md)核对研究问题、相邻标题、重复和遗漏。先核实项目要求保留的结构性栏目。概述缺失或滞后时回看相关段落，不从标题推断证据。 |
| 指定提交、上一次构建 | 读下文的提交快照。不要用工作稿覆盖指定版本。需要比较时同时列出两份来源。 |

**如何定位本次结果**　命令打印 JSON，`outline` 和 `notes` 相对清单目录，`sections` 为条目数。`created` 表示新建，`reused` 表示已有内容一致。每次查询都应重新运行，按返回路径读取，不要靠目录时间或名字猜最新。分章有新改动后同样重跑。输出位于 `build/overview/<内容摘要前12位>/`，该目录名不是 Git 提交号。这里只保存两份本机文件，不向版本首页登记交付。

**边界**　若用户明确禁止写入，执行 `python -B -X utf8 scripts/query.py --root "<论文根>" overview`，按[只读查询](query.md)取日常稿概述。不要简单去掉 `--build`，原始分章模式还会读取附录。仅获准读个别章时不可用全稿命令。遇到手改、缺件或失败，保留现场并说明缺口，不能回退到旧快照冒充最新稿。引用结构或提出改动意见时说明所用版本，区分已有文本和计划。工作稿查询不改源、不提交、不启动 Office。

## 查阅已构建的版本

打开本机 `build/index.html` 选择提交。Agent 可读取对应的 `build/index.json`。每个已构建版本的文件保存在 `build/<提交号前12位>/`。

| 文件 | 用途 |
| --- | --- |
| `outline.md` | 通读标题和逐节导读，省略内部计划 |
| `notes.json` | 查看器和Agent按标题检索导读、计划、源文件及起止行号 |
| `chapters.json` | 查看字数树和统计明细 |

新构建仅保留一份 Markdown 提纲。旧版已有的 `notes.md` 仍可查阅，查看器从 `notes.json` 读取导读和计划。快照中的行号以**当次提交**为准，链接指向本机工作区。切换版本或改动分章后，请核对对应提交的源文件。快照不含未提交的修改，仅供查阅。查看当前源稿可用下方命令。

## 留意见和落实修改

- **作者**　将具体问题写进相应分章标题下的 [`plan` 注释](#写概述与计划)，在 `HANDOFF.md` 中记录跨节问题和决定。两处均由 Git 跟踪，提交前检查脱敏范围。
- **Agent**　先核对分章、交接意见和依据。改完正文再同步该节 `overview`，更新仍需处理的 `plan`、图件说明、清单的 `outline.change` 和交接记录。复查改动与未决项，获准后再提交、编译。
- **旧稿**　如另存的概览有手改，先保留原件，对照对应分章提取修改意见。核实并转入分章或交接页后再按授权清理。不要批量删除旧稿或把内部批注误作论文正文。

提纲和笔记只从正文、附录及清单的 `outline` 字段取材。运行完整的 [checkpoint](iterations.md#每次提交的成品) 另需整份脱敏稿的读取授权。

## 在安装目录运行

在含 `SKILL.md` 的目录用 Python 3.10 及以上版本试查[公开起步稿](../assets/starter/manifest.json)。

~~~powershell
python -B -X utf8 scripts/overview.py --manifest assets/starter/manifest.json --section 1.1
~~~

结果显示「1.1 研究背景」在[第一章](../assets/starter/chapters/ch01.md)第 4–31 行，第 5 行是概述，第 6 行提示复核两组数量。按行号回到源文件，先核样品记录，再决定是否改写。若显示「概述未标注」，工具仍会列出标题和范围。

## 查标题和待办

- 每次用 `--manifest` 指定清单，不读取 `THESIS_MANIFEST`。不加筛选时，按清单顺序显示正文和附录的各级标题。行号从 1 开始，范围含首尾行和子节。
- `--section` 接受唯一编号或完整标题。改用 `--query 样品` 可检索标题、概述和计划，忽略大小写，不搜索正文。并用时先选章节和子节，再筛选匹配条目。查询无结果会提示，章节不存在或不唯一则报错。
- 默认向终端输出 Markdown。加 `--json` 保留标注原文和行号。用 `--output` 仅可在清单目录树内新建文件，相对路径以清单目录为准。避开计划中的成品路径，分享前检查内部笔记。

## 写概述与计划

在正文或附录的标题之后，单独一行写 HTML 注释。可以跨行或重复，每条归入上方最近的标题。`overview` 是给读者和接手者的导读。用一两句自然的话交代**这部分主要讲什么，写作思路从哪里到哪里**。`plan` 单独记录尚待处理的事。语法允许省略，写作时按标题层级补齐导读。

- 章导读串起各节共同回答的问题，交代起点、中间的关键转折和落点。
- 节导读说明本节怎样推进这个问题。小节可缩到一句，点明用什么材料说明什么关系。短节无需凑足三个步骤。
- 以实际行文为准。只列结论、数字、图表清单或重复标题，都无法说明作者如何展开。必要的关键结果可以作为落点，未验证的结论不能提前写成事实。

例如，“两种方法得到89.6%和90.0%”只报了结果。导读可以写成“本节解释汇总合格率为何有两种算法。从每组等权的平均值出发，改按样品件数加权，再用合并计数核对两种口径的差别。”

~~~markdown
## 1.1 研究背景
<!-- overview: 本节说明如何按编号统计样品。从图中辨认编号位置，再按组计数并合并为样品总数。 -->
<!-- plan:
核对原始记录中的样品数。
补充观察方向的说明。
-->
~~~

使用英文小写标签和半角冒号。注释前后不在同一行放正文，不嵌套注释。缺少标题、内容为空或标记不完整时，工具报告源文件和行号。反引号和围栏代码中的示例按原样保留。

装配时在分版、摘要计数和引文提取之前去除这两种注释。同步分章预览只更新文献区，仍保留源稿中的注释。Markdown 预览由 HTML 注释语法隐藏标注。单篇直接导出不经过分章装配，不要依赖装配步骤过滤内部笔记。

## 供其他检查脚本调用

`overview.parse_overview(text, source="")` 是纯函数，返回去掉标注的文本和按原文顺序排列的章节列表。`strip_overview(text, source="")` 只返回前者。`load_sections(manifest_path)` 从清单读取章节列表，与未过滤的 JSON 输出结构一致。各节包含 `source`、`level`、`title`、`number`、`start`、`end` 和 `notes`。每条标注包含 `kind`、`text`、`start` 和 `end`。不将清理后的文本回写分章。

## 检查概述覆盖

只读标题和导读，检查能否说清各节分别解决什么问题、为什么按这个顺序展开。再对照正文核对起点、过渡和落点。调换段落或合并小节后，同步核对受影响的本级与上级导读。无需逐段总结。

工作稿 `--build` 的 `overview_issues` 以文件和行号指出缺失（`missing`）、占位（`placeholder`）或复述标题（`repeated_title`）的概述。分章统计的 `overview_status` 可定位对应节点。提示供复核，`ok` 也需人工检查内容是否与正文一致。

## 选择提纲层级和导读

只想临时导出一份提纲时，在技能目录运行 `overview.py --build`。默认列出本版全部标题及其导读。标题下的内容来自 `overview` 和前后置的 `summary`，不摘抄论文段落，也不带内部计划。下列命令任选一条，`$manifest` 沿用上文的清单路径。

~~~powershell
# 只看章、节标题
python -B -X utf8 scripts/overview.py --manifest $manifest --build --depth 2 --headings-only

# 保留前三层标题，只在章和节下展示导读
python -B -X utf8 scripts/overview.py --manifest $manifest --build --depth 3 --overview-levels "1,2"

# 跳过二级，只列一、三级，均附导读
python -B -X utf8 scripts/overview.py --manifest $manifest --build --levels "1,3" --with-overview
~~~

`--depth` 和 `--levels` 二选一。`--headings-only`、`--overview-levels` 和 `--with-overview` 三选一。未指定的维度沿用清单设置。级别按原稿的井号数计算，范围为1至6，跳级保留原编号和层次。导读只出现在选中的标题下。开头的版本差异始终保留。

需要后续预览和提交构建沿用同一设置时，把以下两项合入 `manifest.json` 已有的 `outline` 对象，保留原有变动说明等字段。示例保留三级标题，仅为章写导读。

~~~json
{
  "outline": {
    "levels": [1, 2, 3],
    "overview_levels": [1]
  }
}
~~~

`levels` 不能为空。`overview_levels` 设为 `[]` 可关闭全部导读。省略两项即恢复默认。清单与命令行都只控制 `outline.md`，不会删改 Word、Word目录、统计或 `notes.json`。先按版本选择实际章节，再筛选显示层级。`--complete` 恢复默认隐藏的栏目，仍遵循层级设置。

回执的 `outline_view` 表示实际采用的两组层级。工作稿概览的 `outline_sections` 是导出标题数，`sections` 和 `overview_issues` 仍按本版完整笔记统计。需要只读查询时用[查询脚本](query.md)，不改写快照。

## 按提交保存提纲

提交前在清单的 `outline.change` 简述本稿变化。各章、节、小节的标题和 `overview` 注释随分章编辑。要包含前后置内容时可在 `manifest.json` 中增加下列可选字段。每项的 `heading` 和 `summary` 分别给出标题与概述，可选的 `plan` 是待办文字数组。只写公开的编排说明，不写姓名或未公开的个人资料。

~~~json
{
  "outline": {
    "change": "补充分组条件，扩展复核方法。",
    "front": [{"heading": "# 摘要", "summary": "说明问题、试验条件和主要结果。", "plan": ["核对摘要中的试验条件。"]}],
    "back": [{"heading": "# 参考文献", "summary": "按首次引用顺序列出题录。"}],
    "end": [{"heading": "# 在读成果", "summary": "由作者核实后填写。"}]
  }
}
~~~

[按提交编译](iterations.md#每次提交的成品)生成 `build/<提交号前12位>/outline.md`。先写与上个版本的区别，再按所选范围列出前置、正文、后置与最后的成果说明。完整稿还保留附录。提纲不包含内部 `plan` 注释。修改时回到原分章或清单，无需重复编辑快照。一次性查阅仍可用本页的 `overview.py`。
