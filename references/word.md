# Word导出、结构检查和版面风险

已有一份完整的 [Markdown 合稿](markdown.md#合稿顺序)时，用本页的单篇命令。按清单维护分章时，直接用[分版导出](editions.md)，每版独立生成目录、题注、交叉引用和文献尾注。两个入口都不启动 Word，也不自动刷新目录页码。

## 单篇稿件

**准备工作副本**　按[起步配置](../assets/starter/word_config.json)，工作目录中需要 `word_config.json`、完整的 `draft.md` 和[两份已核对指纹的模板](#模板文件名与指纹)。若配置指定裁边表或要嵌入图片，还须准备对应文件。无需分章清单。

单篇导出读取整份合稿，题名、封面、致谢和成果都会进入成品。请只用获准处理的脱敏副本。此命令不会查找个人档案，作者本机填写见[个人资料说明](private.md)。

在技能安装目录用 PowerShell 7 和 Python 3.10 及以上版本运行。新终端无需设置环境变量。核对以下路径指向本稿，避免沿用上一次导出的文件名。下例包含图片嵌入和封面容量检查。

~~~powershell
$python = 'python'
$work = (Resolve-Path -LiteralPath (Read-Host '脱敏工作目录')).Path
$config = Join-Path $work 'word_config.json'
$paths = & $python -B -X utf8 scripts/word_config.py --config $config --paths | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or -not $paths) { throw '请核对版式配置及其引用的文件。' }
$draft = [IO.Path]::GetFullPath($paths.draft, $work)
$docx = [IO.Path]::GetFullPath($paths.docx, $work)
$build = @('--config', $config, '--from-draft', $draft, '--embed-images', '--strict-cover')
~~~

**生成新稿**　使用只有输入资料的工作副本。`build_word.py --out` 可以替换已有文件，故先检查目标。以下命令逐条执行，每步退出码为 0 再继续。若只保留图位，从 `$build` 中删除 `--embed-images`，可跳过图片预检。

~~~powershell
if (Test-Path -LiteralPath $docx) { throw '请使用新输出路径，保留原始成品' }
& $python -B -X utf8 scripts/check_figures.py --config $config $draft
& $python -B -X utf8 scripts/build_word.py @build --out $docx
~~~

**复核原始成品**　若只检查已有 DOCX，完成初始化后直接执行本组。保留同一份源稿、配置、模板和选项。`--check` 后须给出成品路径，与 `--out` 互斥。它不修改 DOCX，但会写核验 JSON。审查和统计也会更新报告，需保留的旧报告请先归档。曾导入页码的成品请按[页码复核流程](#单独请求时可选的页码复核流程)检查。

~~~powershell
& $python -B -X utf8 scripts/build_word.py @build --check $docx
& $python -B -X utf8 scripts/audit_word.py --config $config --source $draft --docx $docx
& $python -B -X utf8 scripts/body_stats.py --config $config --docx $docx
~~~

**判定结果**　确认每步退出码均为 0，再核对下表。新建工程按[题名或指定路径](editions.md#输出路径)命名，公开示例固定为 `build/thesis.docx`，报告在 `validation/`。导出成功仍可能有待补图片或待填封面。

| 在哪里看 | 核对什么 |
| --- | --- |
| `word.json` 和 `word_check.json` | 两份报告的 `ok` 均为真，`docx_sha256` 与本次成品一致。路径分别由 `paths.build_report` 和 `paths.check_report` 指定 |
| 构建报告中的 `cover_pending_fields`、`image_status`、`image_counts`、`panel_layout` | 是否还有待填字段、缺图或图组数量与预期不符 |
| `WORD_AUDIT.md` 和 `word_audit.json` | 复查独立核验的错误和警告，尤其是引用、题注和图片 |
| `BODY_STATS.md` 和 `body_stats.json` | 确认统计覆盖全部正文章节，`current.sha256` 对应成品 |

后两组报告写在 `paths.audit_dir`。以上结果只反映离线结构、内容与计数。实际分页、字体替代和目录换行需另行核对。

## 正文汉字统计

`body_stats.py` 读取当前 DOCX，核查第一章至致谢前的正文章节是否连续。`body_stats.json` 的 `current.sha256` 绑定文件，`current.prose_han` 给出正文汉字总数，`current.chapters` 逐章记录。

只算各章普通段落中的汉字，排除各级标题、图表及分题、独立公式、待补块、脚尾注、引文标号和行内数学对象。普通段落中的证据限制照计。前置、致谢、文献、附录和成果不计。`mixed_units` 还含字母数字串，`chapter_han` 包含章内标题、题注和表格等汉字。各项均不等同于 Word 内置字数。未导出时可用[分章统计](chapter-stats.md)。

默认不读取历史分页证据。`--previous-docx` 可对比上一稿的正文计数，不要求有页码。若环境中有 `THESIS_PREVIOUS_DOCX`，省略参数时也会读该文件，切换稿件前先检查。

## 模板文件名与指纹

从[研究生院规范页](https://gr.uestc.edu.cn/info/1074/4090.htm)查找附件，按内容确认用途。[原下载入口](https://gr.uestc.edu.cn/xiazai/114/3917)仅供追溯。在线附件可能已更新，文件名相同也不保证与登记的 SHA-256 一致。

| 校方文档及用途 | 配置字段 | 起步文件名 |
| --- | --- | --- |
| 学术学位硕士研究生学位论文封面及扉页 | `template.cover_file` | `uestc-master-cover.docx` |
| 专业学位硕士研究生学位论文封面及扉页 | `template.cover_file` | `uestc-professional-master-cover.docx` |
| 中国学生研究生学位论文撰写规范，提取独创性声明与论文使用授权页 | `template.declaration_file` | `uestc-thesis-guidelines-zh.docx` |

[按学位类型](word-config.md#学位类型)选上述两份封面之一，另备共用撰写规范。专业学位封面使用[单独的指纹与领域行](../assets/word/professional.json)。

1. 新下载的文件可按表命名。若保留下载原名，在新稿配置中填写实际文件名，同步修改 `template.sha256` 中的键，单纯改名不改变指纹值。
2. 默认从[随Skill提供的三份校方原件](../assets/templates/README.md)选用两份，多个项目共用。项目根已有 `templates/` 时优先使用该目录。若显式配置其他 `paths.template_dir`，只采用指定目录，分章工程路径相对项目根。覆盖目录缺件或指纹异常时先修复，不能混搭两处原件。使用真实目录和文件，不经符号链接或联接。
3. 用 `Get-FileHash -Algorithm SHA256 -LiteralPath $file` 逐份核对，`$file` 为模板实际路径。若不匹配，先核实来源、模板版本、提取范围、说明行和 `slots` 字段位置，再决定是否更新新稿配置。封面按页、行、单元格、段落定位，序号从 1 开始。

## 配置

从[最小配置](../assets/starter/word_config.json)开始，按[文件分工](word-config.md)补充本稿设置。公开稿由预设生成空白封面字段，空值按模板规则显示待填标记。题名取合稿开头的两级标题。

- **封面**　`title_break_before.zh` 和 `.en` 默认 `auto`，按栏宽、字号和估算字宽分行。可指定第二行开头的唯一文本固定断点，空字符串保留单行。英文专业只填 `discipline_en`，长名称在导出时自动分行。不用制表符、手工换行或空格定位。预估折行时会适当缩减模板空行。
- **必填与容量**　`--strict-cover` 在 `cover_layout.overflow` 非空时拒绝生成或复核，题名长度建议等一般警告不触发拒绝。改用 `--require-cover` 会同时核查 `template.required_fields` 是否为空或含 `unfilled_tokens` 列出的标记。字段齐全仍需作者核对内容。
- **目录与分节**　Word 的 `toc_depth` 可选 1 至 4，起步值为 3。各章使用“下一页”Word 分节符，章首另起页，不强制奇数页。章内二至四级标题不因此另起页。中文摘要起用大写罗马数字编页，第一章改用阿拉伯数字从 1 重新起算。正文偶页页眉取 `even_header`。单面印刷、空白背面及实际起纸位置需另行核对。
- **图表**　`source/table-widths.json` 可按表标识指定列宽比例，如 `{"表{样品分组与检测结果}":[2,3,4]}`。使用数字合稿单篇导出时，按展开的表号设置列宽或[传入装配报告](editions.md#输出路径)。权重为正，数量须与列数相同。起步配置的 `image_max_mm` 为 `[150, 170]`，上限由 `layout.placeholder_image_limit_mm` 指定。改变图幅或 [PNG 裁边](figures.md#png-的可见范围与限宽)后重新预检和导出。

如需单独核查必须保留的二级栏目，在 `source/section-checks.json` 数组中按章填写章序 `chapter`、按顺序排列的无编号标题数组 `titles` 和可选布尔值 `last`。后者为真时，末项须为该章最后一个二级标题。独立审查只核对，不改稿。

## 编号与交叉引用

装配后的 Markdown 保留可读编号。章标题可写“第一章 绪论”或“第1章 绪论”，Word 按起步配置显示中文章序。二至四级标题用 1.1、1.1.1、1.1.1.1，附录用 A 至 Z 及 A.1 等。移动章节后同步修改源标题、节号和章节指代。分章稿中的[图表与公式标识](markdown.md#自动编号)保持不变，装配会自动重排显示编号。各级从 1 开始连续编号，不越级。

正文一至四级标题绑定同一套 Word 多级列表。一级用中文章序，下级用阿拉伯数字并随上级重排。附录单独按字母编排，致谢、参考文献和成果标题不编号。章节交叉引用用 `REF 书签 \n \t \h` 读取标题段的列表编号。奇页页眉分别读取一级标题的编号和文字。

图、表及公式先用 `STYLEREF 1 \s` 读取当前一级标题序号。此域返回“一”等中文数字，单加 `\* ARABIC` 仍会显示中文，因此导出时嵌入 `IF` 域转换为阿拉伯数字。附录直接取字母。转换覆盖全稿章数，至少十章，每十章一组以限制嵌套深度。在 Word 中新增章节超出转换范围后，须同步修改源稿并重新导出。`numbering.captions` 只定义图、表、式各自的章内序列名。例如 `SEQ 图 \s 1 \* ARABIC` 在一级标题后从 1 开始。

图、表及公式在正文中的 `REF` 域指向编号书签，包含章号、连接号和章内序号。目录跳转使用独立的完整题名书签。普通“第几节”文字和分图字母仍需人工核对。有效修改应带回 Markdown 并重新导出。

文献尾注按 `sectEnd` 定位，正文至致谢各节用 `w:noEndnote` 顺延至参考文献节。正文首引和文末题录编号使用 Word 原生尾注标记，双击标记可在正文与尾注间切换。首引书签 `_RefNoteN` 只覆盖原生标记。复引使用 `NOTEREF` 域按首引取号，域自身的 `\h` 开关指向正文首引，不保证直达文末。引用和题录编号均不再包裹额外超链接，方括号是独立文字。题录采用五号字，按校方示例将悬挂缩进和左制表位均设为26.25磅。在 Word 中手动增删尾注后，选中正文并按 F9 更新复引域。脚注独立按页重排，不要把域或原生标记替换成静态编号。

## 报告和排错

- **重建不一致**　先核对源、配置、模板、嵌图选项和页码缓存。`--check` 逐部件比较，Word 另存或刷新域后部件可能变化，应使用首次导出的原件。
- **标题、题注或引文异常**　`audit_word.py` 独立核对标题与段落、Office Math 符号、分节眉脚、编号、三线表、题注、书签、尾注和引文键。原文比对忽略部分空白并统一圆括号，符号核对不判断推导是否正确。查看 `directory_entries`、`caption_styles` 和 `artwork`。图目录只收父题，各分题单独居中。表格统计含前置符号表和缩略词表。`cover_pending_fields` 列出未填源字段，`cover_pending_positions` 统计实际占位次数，同一字段可能出现多次。
- **估算跨页风险**　仅在用户明确要求估算时运行 `& $python -B -X utf8 scripts/page_risk.py --config $config --docx $docx`。它根据版心、字号、图高和表格列宽估算跨页及留白风险。版心高度 25% 等阈值仅供排查。实际页码、字体替代、目录换行、跨页表格、双面印刷和封面居中须在获准排版后另查。
- **额外的导出回归**　`test_word.py` 可在已装配的工作副本运行回归，用[预设用例](../assets/word/tests.json)、模板及临时文件检查封面、原生图片、域和错误路径。它会按源稿地址复制本地图件到临时目录。实际稿件仍须单独复核。

## 单独请求时可选的页码复核流程

普通构建的 `pagination.status` 为 `disabled`。目录、图目录和表目录带有可跳转的标题或题注文字，默认不写目录页码，也不强制打开时刷新全部域。一级目录齐左，避免“致谢”等短标题后的页码停在悬挂缩进位置。下级目录保留各自的悬挂宽度，各级页码均使用带点引导符的右制表位。

**仅在用户要求导入分页证据时使用。** 需要同稿在 Word 中刷新三个目录后另存的副本，保留原始导出。以下只适用于 `build_word.py`，分版入口不接受页码参数。沿用[单篇初始化](#单篇稿件)，使用新的工作副本和独立输出路径，逐条执行，失败即停止。

~~~powershell
$saved = (Resolve-Path -LiteralPath (Read-Host '刷新三个目录后另存的 DOCX')).Path
$cache = [IO.Path]::GetFullPath($paths.page_cache, $work)
if ((Test-Path -LiteralPath $docx) -or (Test-Path -LiteralPath $cache)) { throw '请为新成品和缓存选择未用路径' }
& $python -B -X utf8 scripts/build_word.py @build --out $docx --pages-from $saved --page-cache $cache --require-pages
& $python -B -X utf8 scripts/build_word.py @build --check $docx --page-cache $cache --require-pages
& $python -B -X utf8 scripts/audit_word.py --config $config --source $draft --docx $docx
& $python -B -X utf8 scripts/body_stats.py --config $config --docx $docx --saved-docx $saved
~~~

- `--pages-from` 仅限生成时，只读导入保存稿。成功时写缓存 JSON。`--check` 不可带该参数，须复用同一 `--page-cache`。只读缓存时省略 `--pages-from`。使用 `--pages-from` 或 `--require-pages` 而未指定缓存路径时，默认取 `paths.page_cache`。缓存路径要与配置、报告、裁边表等其他文件分开。
- 导入会比对题名、正文、原图和版式等信息，优先采用与跳转目标匹配的 `PAGEREF` 结果。目录项缺页码时，仅在前后已知页码与分页标记推导一致且位置无歧义时补入。缺少可靠依据的位置留空。核对 `pagination.status`、`warnings` 和 `missing`。`matched`、`partial`、`fallback` 分别表示匹配、部分缺失和不可用。`--require-pages` 要求匹配且无缺项，否则不发布新 DOCX 或不通过复核。
- 正文页数另由 `body_stats.py` 核验。`--saved-docx` 显式启用分页对照，`--with-pages` 可使用 `THESIS_SAVED_DOCX` 或复查已有证据。只有来源、章及致谢书签、第一章页码、连续编号和分页标记等检查通过，保存稿才可作为页数参考。还须检查 `saved_text_matches` 和各章起始页，不能把旧稿页数当成本稿页数。符合条件时才写入 `body_snapshot.json`，复用前核对当前导出和配置所指的缓存指纹。

## 参数优先级与边界

`build_word.py` 的 `--config`、`--project-root`、`--from-draft`、`--out` 分别优先于 `THESIS_CONFIG`、`THESIS_PROJECT_ROOT`、`THESIS_DRAFT`、`THESIS_DOCX`。必须给出配置，其他未覆盖路径取配置 `paths`。`--json` 可另指定报告文件。

单篇命令的相对路径从运行目录起算。配置内的相对路径从配置文件目录起算，`template_dir` 相对于 `project_root`。`audit_word.py`、`body_stats.py` 和 `page_risk.py` 支持 `--config`、`--docx`、`--out`，这里的 `--out` 指报告目录。审查可用 `--source` 指定合稿。切换工作副本前检查旧环境变量，避免参照其他稿件。
