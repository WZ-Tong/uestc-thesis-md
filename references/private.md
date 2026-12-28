# 作者在本机填写与导出

本页供**作者本人**将真实题名和封面资料合入分章工程。Agent 只解释步骤，不查找档案、不代填或代跑。不要把档案、实名稿或截图发给 Agent。

准备好自己的[分章清单与配置](getting-started.md#工作目录)。只填写资料时，保存一份 `profile.json` 即可。要检查或导出，还需所选版本的分章、图件和[两份校方模板](word.md#模板文件名与指纹)。检查通过后可停下，导出成功后请到独立输出目录核对新 Word。

| 要填写的内容 | 保存位置 | 哪些输出会带入 |
| --- | --- | --- |
| 真实中英文题名、姓名、学号等封面字段 | 由下面的初始化命令创建一份个人档案 | 仅作者导出读取档案，普通装配、导出和统计不会自动查找 |
| 致谢、科研成果 | [清单指定的 Markdown 分章](#3-在论文分章中写致谢和成果) | 普通合稿、普通 Word 和作者导出都会包含 |

## 1. 选择保存位置

| 使用范围 | 初始化选项 | 文件 |
| --- | --- | --- |
| 同一论文的多次迭代 | `--scope project` | 迭代根目录下的 `profile.json` |
| 本机用户的各个工程 | `--scope user` | `~/.uestc/profile.json`，PowerShell 中为 `$HOME/.uestc/profile.json` |

按[首次建稿](getting-started.md#首次建稿)的目录模式，`论文根/turn01/work/manifest.json` 对应的项目档案是 `论文根/profile.json`，同一论文的后续轮次可直接复用。Git 模式中清单与项目档案都在仓库根。脚本按路径定位，清单上两级名为 `turn` 加数字时，选该轮目录的父目录，否则选清单所在目录。若 Git 仓库直接放在 `turnNN/` 下，作者应显式用 `--root` 指向仓库根，避免误选上级档案。自选迭代根时，须使用清单所在目录或其上级，不能位于技能目录内。

**先确认保存位置是否安全。** 若工程会同步或共享，优先选用户级。若选项目级且项目在 Git 仓库内，先确认项目档案已被忽略且未受跟踪。新工程已有忽略规则，旧工程缺少时可在迭代根的 `.gitignore` 增加 `/profile.json`。忽略规则不会撤回已提交的文件，也不防同步或整目录打包。

**已有档案**　检查和导出先用迭代根的档案，仅当它不存在时才用用户级档案。两份不合并。选中档案无效或必填项不全时会报错，不会改用另一份。两处都没有时，会提示初始化，沿用原稿题名和空白封面字段生成占位稿。已初始化的空档案必须填完整后才能通过检查。

### 设置本次会话

在技能根目录打开 PowerShell 7，使用 Python 3.10 或更高版本。输入自己工程的分章清单绝对路径，不加引号。重开终端时重新执行这一段。已有档案可跳过初始化。

~~~powershell
$python = 'python'
$tool = Join-Path $PWD 'scripts/private_export.py'
$manifest = Read-Host '分章清单 manifest.json 的绝对路径'
$project = @('--manifest', $manifest)
~~~

若需自选迭代根，在同一终端追加这一行。其余工程跳过。

~~~powershell
$project += @('--root', (Read-Host '迭代根目录的绝对路径'))
~~~

### 首次初始化

下面在迭代根新建空白档案。希望放到用户目录时，将最后一个词改为 `user`。`--scope` 只决定新文件位置，不改变之后的读取顺序。已有同名文件不会被覆盖。

~~~powershell
& $python -B -X utf8 $tool init @project --scope project
~~~

## 2. 填写题名和封面

在本机文本编辑器中打开 `profile.json`，用 UTF-8 保存。只改双引号内的值，保留全部键及 JSON 层级。学号等数字也用字符串，保留前导零。每项只填一行，不插制表符，不用「待填」「待补」代替必填信息。

**题名**　填最外层的 `title_zh` 和 `title_en`，两项都必填，直接写题名，不加 Markdown 标题符。定稿改题时更新这两项即可。导出时在临时副本替换公开题名文件里的中英文题名，自动分行。公开稿保留旧题名或占位，摘要和正文中手写的旧题名不会随之替换，需另行核对。

**封面与扉页**　展开 `cover`。按[起步配置](../assets/starter/word_config.json)，以下 19 项仅 `discipline_en_2` 可留空。其他工程以自己的 `template.required_fields` 和 `template.unfilled_tokens` 为准。按校方核定的内容和格式填写，未确认的项目请先核实。

| 填写内容 | `cover` 下的键 |
| --- | --- |
| 分类号、密级、UDC | `classification`、`security`、`udc` |
| 学号、作者姓名、英文姓名 | `student_id`、`author`、`author_en` |
| 导师姓名、职称、英文栏 | `supervisor_name`、`supervisor_title`、`supervisor_en` |
| 学科专业与英文专业 | `discipline`、`discipline_en_1`、`discipline_en_2`。可将完整英文名填在第一行，第二行留 `""` 以自动分行。 |
| 培养单位中英文名称 | `school`、`school_en` |
| 提交、答辩、授予日期 | `date_submit`、`date_defense`、`date_award` |
| 答辩委员会主席、评阅人 | `chair`、`reviewers` |

## 3. 在论文分章中写致谢和成果

按 `manifest.json` 的 `body` 找到 `kind` 为 `acknowledgements` 和 `achievements` 的两项，直接编辑其 `file` 指向的 Markdown，保留一级标题，替换待写、待核定的正文。起步工程见[致谢示例](../assets/starter/thesis/backmatter/acknowledgements.md)和[科研成果示例](../assets/starter/thesis/backmatter/achievements.md)。不需要给 JSON 增加这两项，也不在档案目录另存一份。

**普通合稿与 Word 也会带入致谢和成果，即使没有个人档案。** 共享、提交到仓库或交给 Agent 检查前，先制作脱敏稿，核对分章、合稿、成品与附件。Git 模式下可在仓库外的独立工作副本填写实名段落，避免写入已跟踪的分章与提交历史。写作协助只提供本人授权的脱敏提纲，成果只润色已核实的事实，不推断署名、归属或发表状态。

## 4. 检查和导出

### 先检查输入

清单和配置同放在技能目录外的工作稿根目录，`paths.project_root` 为 `.`。模板填在配置的 `paths.template_dir` 中，使用稿内相对目录（如 `templates`），或共享目录 `../shared/templates`、`../../shared/templates`。共享目录下可再指定一级版本。作者命令不接受绝对模板路径、联接或符号链接。

检查与导出都会读取所选版本的前置、正文、后置和引用图件。默认选择清单中唯一的含附录版，需其他版本时先看[选版方法](#选择其他版本或输出目录)。

~~~powershell
$versions = @()
& $python -B -X utf8 $tool check @project @versions
~~~

`check` 核对档案字段、模板指纹、封面容量估算和输入范围，不生成 Word。错误按公开字段名或模板位置提示，不回显实填值。若终端提示「使用公开题名和占位封面」，即使检查通过也不会生成实名封面。想导出实名稿时，先核对所选档案层级和保存位置。

### 导出并找到成品

检查通过且档案层级符合预期时，在同一终端运行。

~~~powershell
& $python -B -X utf8 $tool export @project @versions
~~~

`export` 在临时副本中替换题名、合入封面、嵌入图件并核验。它不改源稿、不上传、不启动 Office，成功后只保留选定版本的 Word。到 `$HOME/.uestc/exports/` 查找刚生成的 `export-随机串/`。按起步配置，完整版在该文件夹的 `build/thesis.docx`，无附录版在 `build/thesis_no_appendix.docx`。其他工程以选中版本的 `docx` 为准，省略时沿用配置的 `paths.docx`。

### 选择其他版本或输出目录

- 选全部版本时，把检查命令第一行改为 `$versions = @('--all-editions')`。选某一版时用 `$versions = @('--edition', 'no_appendix')`，将示例键换成实际清单键。可重复传不同的 `--edition`，没有唯一含附录版时必须明确选择。
- 仅 `export` 可追加 `--out-dir` 和外部目录路径。父目录须已存在，成品仍放在新建的 `export-随机串/` 内。用户级档案目录和成品目录应独立于工程、技能及 Git 仓库，不能经过联接或符号链接。个人档案不得是硬链接。

## 隐私与提交前检查

- Word 中的封面、扉页及正文可能包含身份信息。脚本把中文题名写入文档属性 `docProps/core.xml`，Office 另存还可能加入作者或最后修改者。发送前本人检查「文件 → 信息 → 属性」、正文、图片、域、分页和收件对象。程序不核验身份和事实，也不保证匿名。
- 档案、临时文件和输出均为明文。请限制访问，避免同步和上传。正常结束或受控失败后清理临时区。若断电或强制终止，请在程序退出后检查导出目录内的 `.work-*` 残留。程序不提供加密、磁盘安全擦除或备份管理。
