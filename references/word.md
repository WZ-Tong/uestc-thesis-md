# Word导出、结构检查和版面风险

需独立导出完整版和无附录版时，使用[多版本装配](editions.md)。每版重新生成三个目录及域缓存，按本版实际引用构建尾注。未使用的附录正文样式不会写进无附录稿。PNG 的 `figure_crops` 参数见[图件说明](figures.md#png-的可见范围与限宽)。

## 单篇稿件

单篇稿直接使用配置中的 `paths.draft`。沿用[运行设置](../SKILL.md#运行)中的环境变量即可，跳过分章命令。先核对输入和输出路径，保全已有稿件。仅检查原始导出时跳过生成命令。检查图片、生成、复核和统计时每步退出码为 0 再继续。

~~~powershell
$cfg = Get-Content -LiteralPath $env:THESIS_CONFIG -Encoding utf8 -Raw | ConvertFrom-Json
$docx = [IO.Path]::GetFullPath($cfg.paths.docx, $work)
$images = @('--embed-images')
& $python -B -X utf8 scripts/check_figures.py --config $env:THESIS_CONFIG ([IO.Path]::GetFullPath($cfg.paths.draft, $work))
& $python -B -X utf8 scripts/build_word.py --strict-cover @images
& $python -B -X utf8 scripts/build_word.py --check $docx @images
& $python -B -X utf8 scripts/audit_word.py
& $python -B -X utf8 scripts/body_stats.py
~~~

只需占位时将 `$images` 设为 `@()`，生成和复核的选项保持一致。检查构建报告中的 `cover_pending_fields`、`image_status`、`image_counts` 及 `panel_layout`，再查看 `WORD_AUDIT.md`、`BODY_STATS.md` 和配套 JSON。

## 配置

公开稿的 `cover` 只留空值或脱敏占位，题名取合稿前两行标题。分章作者的题名和封面资料按[本机填写步骤](private.md)单独保存。普通导出不会自动查找档案，稿件中的致谢和成果会随正文导出。新工作副本沿用完整的 [word_config.json](../assets/starter/word_config.json) 键名，缺项保留待填标记，不猜测。

- `title_break_before.zh`和`.en`默认`auto`。导出器按模板实际栏宽、字号和估算字宽分配两行，优先空格或词边界。指定第二行开头的唯一文本可固定断点，空字符串保留单行。英文专业第二行为空时自动拆分长名称。
- 使用模板表格与段落居中，不靠手工空格或制表符定位。长字段允许Word自然换行，按估算所需高度适量收回模板空行，保留原始内容。查看生成报告的`cover_layout`和`cover_pending`。加`--strict-cover`可在预估溢出时停止写入；它不检查身份字段是否全部填写。
- `toc_depth`可选1至4，通常为3。`even_header`默认电子科技大学硕士学位论文。正文每章另起页，不强制奇数页。封面至声明单面，摘要至缩略词表各部分分别起纸，奇数页时在实际印刷中留出空白背面，避免改变前置页码。
- `column_widths`可按表名指定列宽比例，例如`{"表2-1":[2,3,4]}`。数量须与列数一致，采用正权重，避免极窄列。`image_max_mm`默认宽150、高170毫米，其上限由 `layout.placeholder_image_limit_mm` 指定。需要调整图高时可在工作副本中使用 `"image_max_mm": [150, 200]`。调整后重新预检、导出并核验。

`structural_sections` 可按稿件指定必须独立保留的二级栏目，默认空数组。每项包含章序 `chapter`、按顺序列出的无编号标题数组 `titles` 和可选布尔值 `last`。后者为真时列表末项应为本章最后一个二级标题。按用户指定的组织结构填写，审查程序只核对，不改稿。

## 模板文件名与指纹

从[电子科技大学研究生院](https://gr.uestc.edu.cn/xiazai/114/3917)下载后，先按文档内容确认用途。新工程的[起步配置](../assets/starter/word_config.json)采用以下短名。

| 校方文档及用途 | 配置字段 | 默认文件名 |
| --- | --- | --- |
| 学术学位硕士研究生学位论文封面及扉页 | `template.cover_file` | `uestc-master-cover.docx` |
| 中国学生研究生学位论文撰写规范，提取独创性声明与论文使用授权页 | `template.declaration_file` | `uestc-thesis-guidelines-zh.docx` |

新下载的文件可按表命名。已有[共享模板](iterations.md)时，用相对 `paths.project_root` 的 `paths.template_dir` 指向原目录，只读使用。要保留下载原名，在新稿配置中填写实际文件名，同步修改 `template.sha256` 中对应的键。单纯改名不改指纹值。模板使用实际目录，不经联接或符号链接。

用 `Get-FileHash -Algorithm SHA256 -LiteralPath <模板路径>` 逐份比对配置中的指纹。若不匹配，先核实来源、模板版本、页面范围及字段位置，确认兼容后再更新新稿配置。

## 编号与交叉引用

Markdown保留可读的各级序号。章标题可用“第一章 绪论”或“第1章 绪论”，Word中均以中文章序显示。二至四级标题用1.1、1.1.1、1.1.1.1等，附录依次使用A至Z及A.1等。移动附录时要先重编源标题、节号、题注、公式标签和正文指代。导出前核查每级从1开始且连续，无越级。默认目录只收前三层。

配置中的numbering分别定义章、附录、各层节序及图表式序列名。所有名称必须互异。章名用“SEQ ThesisChapter \* CHINESENUM3”递增，图表式及小节以“SEQ ThesisChapter \c \* ARABIC”重复读取当前值。附录读取字母序列。图、表、公式的章内序号分别用各自的SEQ序列，在一级标题处重置。每级节序在上一级标题后重新起算。奇页页眉用STYLEREF引用一级标题。

正文REF引用编号书签，包含章号、连接号和本章序号。目录留有独立的整题跳转书签。Markdown中的普通“第几节”文字仍须编辑时核对。若重排章次后直接修改Word，必须检查引用是否仍指向原意的对象。将修改带回Markdown并重新导出，避免后续丢失。

## 报告和排错

1. 先核对源、配置、模板指纹。构建报告中的`ok`只表明导出和内置核对通过。`--check`重新构建并逐部件比较，Word打开另存或刷新域后可能不同，应保留首份导出用于比较。
2. 运行`audit_word.py`，核对标题与原文段落、Office Math符号、分节眉脚和编号、三线表、题注、书签、尾注及引文键。该工具对原文比对会忽略空白并统一圆括号，数学符号比对不判断推导正确性。初次生成的文档中，目录含缓存文字和内部链接，页码依赖Word排版。若出现悬空引用，先检查图、表、式号和正文是否匹配。检查报告的 `directory_entries` 与 `caption_styles`。图目录按顺序收录所有父题，各分题单独居中、零缩进，不另编序号。目录缓存应可见，文档默认显示域结果。
3. 仅在用户明确请求估算版面时运行`page_risk.py`检查字号、表格列宽、图高和同页组合的预计占用。重点复核摘要、跨行图表标题、长表续表、窄列、超高行、图片与题注同页及大块留白。宽度估算和版心25%提示阈值是排查工具，未模拟Word分页。遇到大块留白可调整列宽比例、自然拆分长表或调整图片限幅，避免批量插入空行、手工断页或压缩正文行距。
4. 参考文献尾注定位采用文档级`sectEnd`，正文至致谢各节用`w:noEndnote`顺延到参考文献节，首次真实尾注的编号由Word产生，复引用`NOTEREF`。脚注独立按页重排。域代码和原生标记不可替换成静态编号。
5. 正式交付前，若用户授权使用Word排版，应在副本更新目录及所有域，复查页码、字体替代、目录换行、引文跳转、尾注位置、双面印刷、表格跨页和封面实际居中情况。用户限制渲染时止于离线报告。
6. 可用 `test_word.py` 在已装配的工作副本中运行回归测试。它使用配置的 `tests` 参数、模板及临时文件检查封面、原生图片、域和错误路径。测试会按源稿中的地址复制本地图件至临时目录，核对嵌入字节和 SVG 后备数量。实际稿件仍须独立执行 `build_word.py --check` 和 `audit_word.py`。

## 正文汉字统计

`body_stats.py` 直接读取当前 DOCX，检查从第一章至致谢前是否为连续正文章节。用 `body_stats.json` 中的 `current.sha256` 绑定文件，`current.prose_han` 给出正文汉字总数，`current.chapters` 逐章记录。只算各章普通段落中的汉字，排除各级标题、图表及分题、独立公式、待补块、脚尾注、引文标号和行内数学对象。普通段落中的证据限制仍计入。前置、致谢、文献、附录和成果不计。`mixed_units` 还含字母数字串，`chapter_han` 包含章内标题、题注及表格等汉字。各项均不等同于 Word 内置字数。

通过 `--previous-docx` 对比上一稿的正文汉字数，无需页码。默认不读取历史分页证据。旧文件只能作为带版本的对照。

## 单独请求时可选的页码复核流程

普通构建默认不读取缓存，pagination.status为disabled。以下流程只适用于用户单独要求读取保存页码的情形。环境变量THESIS_SAVED_DOCX仅在统计时显式追加--with-pages才生效。

生成时使用独立的目录跳转书签和正文引用书签。前者覆盖完整标题，后者只包围图表编号。正文各级标题左缩进、首行缩进均清零。一级目录齐左，避免“致谢”等短标题后的页码停在悬挂缩进位置。下级目录保留各自的悬挂宽度，各级页码均使用带点引导符的右制表位。打开文件时不强制刷新全部域。Word刷新图目录可能移除旧文件的图号书签，保留原始导出和用户保存稿两份文件。

已有用户在Word更新目录后保存的文件时，确认新导出路径与该文件不同。将以下示例中的路径替换为实际位置。用第一行构建命令代替普通生成命令，复查后再做统计。无需引入历史导出时省略--previous-docx。

~~~powershell
$cache = Join-Path $work $cfg.paths.page_cache
$saved = 'D:\用户另存\已更新目录.docx'
& $python -B -X utf8 scripts/build_word.py --strict-cover --pages-from $saved --page-cache $cache @images
& $python -B -X utf8 scripts/build_word.py --check $docx --page-cache $cache @images
& $python -B -X utf8 scripts/body_stats.py --saved-docx $saved --previous-docx 'D:\原始导出\上一稿.docx'
~~~

优先读取PAGEREF。表目录缺页码时，只采用前后两个已知页码与保存分页标记推导一致的位置。不得跨越尾注节插值。导入后保留paths.page_cache指定的JSON，显式使用--page-cache时复核其内容指纹及版式条件。若显式使用--page-cache，生成与校验须传入同一路径。建议直接配置paths.page_cache以便正文统计同步跟踪。pagination.status为matched、partial或fallback，分别表示可用、部分缺失及不可用。发生变化时保留跳转文字，缺证据的页码留空。核对warnings和missing，不得自行填入估算值。

正文统计默认读取当前导出。--docx可改为已保存的Word稿。仅将第一章起始页为1、各章与致谢书签匹配、连续编号且分章分页标记与页差相符的Word保存稿列为有效证据。--saved-docx提供对照稿，--previous-docx提供上一份导出用于比较正文汉字变化。若要通过环境变量传入，分别使用THESIS_DOCX、THESIS_SAVED_DOCX、THESIS_PREVIOUS_DOCX。首轮复核后报告目录的body_snapshot.json绑定本次导出和页码缓存指纹，复用前重新验证。内容变动时历史分页不再作为本稿依据。

## 参数优先级与边界

构建可用--config、--project-root、--from-draft、--out显式覆盖THESIS_CONFIG、THESIS_PROJECT_ROOT、THESIS_DRAFT、THESIS_DOCX。未覆盖时取配置paths。--check后跟要比较的DOCX，--json单独指定报告文件。独立审查和版面估算支持--config、--docx、--out，最后一项指定报告目录。审查可用--source指定合稿。所有指令中的相对命令行路径以运行目录为起点，配置中相对路径以配置文件目录为起点，template_dir例外，它相对于project_root。切换工作副本时核对旧的环境变量，避免写错输出。

修改模板时核对template中的文件指纹、提取片段、说明行及slots。封面位置用页、行、列、段落定位，序号从1开始。单行题名不保留多余的空白续行。cover_pending_fields按未填源字段计数，独立报告的cover_pending_positions按实际输出中的占位位置计数，同一字段可使用多次。样式与尺寸由typography、layout控制，独立审查仍以校方规范核实。表格总数包括前置符号表及缩略词表，正文编号表单列。
