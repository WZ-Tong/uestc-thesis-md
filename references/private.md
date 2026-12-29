# 作者在本机填写与导出

本页供**作者本人**将真实题名和封面资料合入分章工程。Agent 可说明用法，或按明确要求补建虚构示例。请由作者填写档案，构建脚本在本地合入。无需在聊天中粘贴个人资料。

准备好自己的[分章清单与配置](getting-started.md#工作目录)。只填写资料时，保存一份 `profile.json` 即可。要检查或导出，还需所选版本的分章、图件和[两份校方模板](word.md#模板文件名与指纹)。检查通过后可停下，导出成功后请到独立输出目录核对新 Word。

| 要填写的内容 | 保存位置 | 哪些输出会带入 |
| --- | --- | --- |
| 真实中英文题名、姓名、学号等封面字段 | 作者另存或初始化的 `profile.json` | 本机Word构建、预览及提交钩子读取受保护的项目档案。独立个人导出可回退到用户级。统计、合稿和状态查询不读 |
| 致谢、科研成果 | [清单指定的 Markdown 分章](#3-在论文分章中写致谢和成果) | 普通合稿、普通 Word 和作者导出都会包含 |

## 日常Word与严格个人导出

将 `build/profile.example.json` 另存为项目根 `profile.json`。本机Word预览和提交构建在隔离副本中使用两个题名和封面字段。已有示例原样保留，缺失或空的封面项采用带【示例】标记的虚构值，缺失的题名回退公开题名。文件名仍使用公开题名。档案不存在时沿用公开封面。错误格式和未受Git保护的档案不能用作本机封面。

在技能根目录运行 `python -B -X utf8 scripts/checkpoint.py --root "<论文根>" --preview` 可查看新档案的效果。检查返回的 `local_cover` 和 `stub_count`。修改档案会生成新的工作稿预览，已有提交交付保持原状。另加 `--public-cover` 可忽略档案，但不会清除正文、致谢或成果中的身份信息。档案与实名Word均不得提交。分享或同步前核对实际内容。

下文的 `private_export.py check` 和 `export` 用于严格的个人定稿，要求替换示例，允许使用用户级档案。日常Word不主动跨项目读取用户级资料。

## 1. 选择保存位置

| 使用范围 | 初始化选项 | 文件 |
| --- | --- | --- |
| 同一论文的多次迭代 | `--scope project` | 迭代根目录下的 `profile.json` |
| 本机用户的各个工程 | `--scope user` | `~/.uestc/profile.json`，PowerShell 中为 `$HOME/.uestc/profile.json` |

项目档案默认与清单同目录。作者可用 `--root` 将项目根显式指定为清单所在目录或其上级目录。脚本只查该项目根和用户级固定位置，不逐层搜索。

**先确认保存位置是否安全。** 工程会同步或共享时优先选用户级。新建或迁入工程已在 `.gitignore` 中加入 `/profile.json`。在 Git 项目使用项目级档案前，用 `status.py` 或 `project.py inspect` 确认根目录的 `profile.json` 已忽略且未受跟踪。整稿预检 `check_project.py` 也核对这项 Git 保护，三者均不读档案内容。另选 `--root` 时单独核对实际路径。忽略规则不能撤回已提交的内容，也不防同步或整目录打包。

**已有档案**　检查和导出先用迭代根的档案，仅当它不存在时才用用户级档案。两份不合并。选中档案无效或必填项不全时会报错，不会改用另一份。两处都没有时，`check` 和 `export` 会明确警告并提示初始化，继续使用公开题名和空白封面。检查通过也不代表已填入个人资料。已初始化的档案需要替换示例并填完必填项才能通过检查。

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

### 只取填写示例

新建项目和写入迁移稿时自动生成 `build/profile.example.json`，中英文题名和全部封面字段均有[虚构示例](../assets/profile.example.json)，不创建真实档案。`word_config.json` 受 Git 跟踪，封面字段由[模板预设](../assets/word/template.json)定义。切勿在这两处填写个人资料。

初次克隆或旧项目缺少示例时，用下方命令补建。它使用清单和[配置输入](word-config.md)，无需个人档案、正文或 Word 模板。

~~~powershell
& $python -B -X utf8 $tool template @project
~~~

可用 `--out` 指定清单目录或其 `build/` 下的 `profile.example.json`。示例不覆盖同名文件，不参与档案选择，也不会挡住用户级回退。不要直接在示例中填写身份资料。作者可将示例另存到选定的个人档案位置并命名为 `profile.json`，或用下方命令初始化，二者任选其一。已有档案先核对，避免覆盖。

### 首次初始化

下面在迭代根新建带示例的档案。希望放到用户目录时，将最后一个词改为 `user`。`--scope` 只决定新文件位置，不改变之后的读取顺序。已有同名文件不会被覆盖。

~~~powershell
& $python -B -X utf8 $tool init @project --scope project
~~~

## 2. 填写题名和封面

在本机文本编辑器中打开 `profile.json`，用 UTF-8 保存。保留全部键及 JSON 层级，逐项替换双引号内包含【示例】的整个值。仅删除前缀会保留虚构内容。姓名、学号等示范值原样保留时也会被拒绝。旧版空档案可对照上方示例填写，无需覆盖已有信息。学号等数字也用字符串，保留前导零。每项只填一行，不插制表符，不用「待填」「待补」代替必填信息。

**题名**　填最外层的 `title_zh` 和 `title_en`，两项都必填，直接写题名，不加 Markdown 标题符。个人导出以这两项为准。若还要修改公开文件名和公开题名，同步更新清单指定的题名分章和引用题名的提纲条目。导出时在临时副本替换公开题名文件里的中英文题名，自动分行。公开稿保留旧题名或占位，摘要和正文中手写的旧题名不会随之替换，需另行核对。

**学院名称**　大学中英文校名已在模板中固定。按本人的培养单位填写学院正式名称，英文名称沿用学院官方写法，即使名称以 School 开头也填在 `college_en`。学院沿用旧键的档案在 `cover` 内把 `school` 改为 `college_zh`，把 `school_en` 改为 `college_en`。如新旧字段同时存在，先核对内容再保留新字段，切勿用示例覆盖实填信息。

**封面与扉页**　展开 `cover`。按[模板字段](../assets/word/template.json)的 `cover_fields`，学术学位默认18个字段均需填写，专业学位按所选类别与领域使用18或19个字段。示例按封面填写顺序将同一内容的中英文放在一起。其他工程以自己的 `template.required_fields` 和 `template.unfilled_tokens` 为准。按校方核定的内容和格式填写，未确认的项目请先核实。

| 填写内容 | `cover` 下的键 |
| --- | --- |
| 学号 | `student_id` |
| 学术学位的学科专业中英文名 | `discipline`、`discipline_en` |
| 专业学位的类别中英文名 | `degree_category_zh`、`degree_category_en`，代替上行两项 |
| 专业学位领域中文名 | 仅在[设有领域](word-config.md#学位类型)时填写 `professional_field`，其余情况不使用该键 |
| 作者姓名、英文姓名 | `author`、`author_en` |
| 导师中文姓名、中文职称、完整英文署名 | `supervisor_name`、`supervisor_title`、`supervisor_en` |
| 学院中文名、英文名 | `college_zh`、`college_en` |
| 分类号、密级、UDC | `classification`、`security`、`udc` |
| 提交、答辩、授予日期 | `date_submit`、`date_defense`、`date_award` |
| 答辩委员会主席、评阅人 | `chair`、`reviewers` |

**英文专业**　只填写英文全称，导出按模板栏宽自动分行。旧档案将 `discipline_en_1` 和 `discipline_en_2` 的内容按原顺序合成一个 `discipline_en`，两个单词之间留一个空格。第二行为空时沿用第一行。不要把示例片段带入真实专业名。移除旧键。

**导师**　中文封面将姓名与职称合排，中文扉页分别放在两格。英文页只有一个署名栏，按本人核定的英文称谓和姓名完整填写，例如 `Prof. Zhixing Gu`。脚本不猜测职称译法或姓名顺序。

## 3. 在论文分章中写致谢和成果

按 `manifest.json` 的 `body` 找到 `kind` 为 `acknowledgements` 和 `achievements` 的两项，直接编辑其 `file` 指向的 Markdown，保留一级标题，替换待写、待核定的正文。起步工程见[致谢示例](../assets/starter/backmatter/acknowledgements.md)和[科研成果示例](../assets/starter/backmatter/achievements.md)。不需要给 JSON 增加这两项，也不在档案目录另存一份。

**致谢和科研成果分章受 Git 跟踪。即使没有个人档案，普通合稿与 Word 也会包含这两章。** 共享、提交到仓库或交给 Agent 检查前，先制作脱敏稿，核对分章、合稿、成品与附件。可在仓库外的独立工作副本填写实名段落，避免写入已跟踪的分章与提交历史。写作协助只提供本人授权的脱敏提纲，成果只润色已核实的事实，不推断署名、归属或发表状态。

## 4. 检查和导出

### 先检查输入

清单和配置同放在技能目录外的工作稿根目录，`paths.project_root` 为 `.`。默认使用[技能本机模板](word.md#模板文件名与指纹)，如需覆盖可在 `paths.template_dir` 指定稿内相对目录。作者命令不接受绝对模板路径、联接或符号链接。

检查与导出都会读取所选版本的前置、正文、后置和引用图件。默认导出隐藏图目录、表目录、主要符号表、缩略词表和附录，保留正文目录。需其他版本时先看[选版方法](#选择其他版本或输出目录)。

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

`export` 在临时副本中替换题名、合入封面、嵌入图件并核验。它不改源稿、不上传、不启动 Office，成功后只保留选定版本的 Word。到 `$HOME/.uestc/exports/` 查找刚生成的 `export-随机串/`。新建工程默认在该文件夹的 `build/` 下按中文题名命名。以选中版本的 `docx` 为准，省略时沿用配置的 `paths.docx`。

### 选择其他版本或输出目录

完整稿使用 `& $python -B -X utf8 $tool export @project --complete`。只在导出时添加此选项，不能同时指定分版。显式指定清单版本时按其原有范围导出。

- 选全部版本时，把检查命令第一行改为 `$versions = @('--all-editions')`。选某一版时用 `$versions = @('--edition', 'no_appendix')`，将示例键换成实际清单键。可重复传不同的 `--edition`，没有唯一含附录版时必须明确选择。
- 仅 `export` 可追加 `--out-dir` 和外部目录路径。父目录须已存在，成品仍放在新建的 `export-随机串/` 内。用户级档案目录和成品目录应独立于工程、技能及 Git 仓库，不能经过联接或符号链接。个人档案不得是硬链接。

## 隐私与提交前检查

- Word 中的封面、扉页及正文可能包含身份信息。脚本把中文题名写入文档属性 `docProps/core.xml`，Office 另存还可能加入作者或最后修改者。发送前本人检查「文件 → 信息 → 属性」、正文、图片、域、分页和收件对象。程序不核验身份和事实，也不保证匿名。
- 档案、临时文件和输出均为明文。请限制访问，避免同步和上传。正常结束或受控失败后清理临时区。若断电或强制终止，请在程序退出后检查导出目录内的 `.work-*` 残留。程序不提供加密、磁盘安全擦除或备份管理。
