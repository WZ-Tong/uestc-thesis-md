# 作者在本机填写与导出

**中英文题名和封面资料只填一份 `profile.json`。致谢和科研成果直接写进论文分章。** 普通装配、Word 导出和统计不会自动查找个人档案。只有作者本人在本机运行 `private_export.py` 时才按以下规则使用它。不要把档案、实名稿或截图发给 Agent。

## 1. 选择保存位置

按[快速开始](getting-started.md#快速开始)在技能目录外准备分章工程。两个位置任选其一。

| 使用范围 | 初始化选项 | 文件 |
| --- | --- | --- |
| 同一论文的多次迭代 | `--scope project` | 迭代根目录下的 `profile.json` |
| 本机用户的各个工程 | `--scope user` | `~/.uestc/profile.json`，PowerShell 中为 `$HOME/.uestc/profile.json` |

清单位于 `论文根/turnNN/工作稿/manifest.json` 时，迭代根是「论文根」，其中 NN 表示数字。其他结构默认取清单所在目录。要指定其他迭代根，给下面的 `init`、`check`、`export` 都加上同一组 `--root` 和实际路径。它必须是清单所在目录或其上级，不能位于技能目录内。

**先确认保存位置是否安全。** 若工程会同步或共享，优先选用户级。若选项目级且项目在 Git 仓库内，先在迭代根的 `.gitignore` 加一行 `/profile.json`，并确认文件未受跟踪。忽略规则不会撤回已提交的文件，也不防同步或整目录打包。

从安装目录打开 PowerShell 7，使用 Python 3.10 及以上版本。运行下段并输入清单绝对路径，不加引号。

~~~powershell
$python = 'python'
$tool = Join-Path $PWD 'scripts/private_export.py'
$manifest = Read-Host '分章清单 manifest.json 的绝对路径'
~~~

**首次初始化**　下面在迭代根生成一份空白 JSON。希望放到用户目录时，将最后一个词改为 `user`。已有档案就跳过这段，程序不会覆盖现有文件。重开终端只需重新设置上面的变量。

~~~powershell
& $python -B -X utf8 $tool init --manifest $manifest --scope project
~~~

检查和导出自动选用迭代根的档案。仅当它不存在时，才使用用户级档案。**两份不合并。** 选中的文件无效或必填项不完整时，程序报错并停止。两处都没有时，程序会提示如何初始化，保留稿件题名，清空封面字段并使用占位。此时检查可以通过，导出的是占位稿。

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

**普通合稿与 Word 也会带入致谢和成果，即使没有个人档案。** 共享、提交到仓库或交给 Agent 检查前，先制作脱敏稿，核对分章、合稿、成品与附件。写作协助只提供本人授权的脱敏提纲，成果只润色已核实的事实，不推断署名、归属或发表状态。

## 4. 检查和导出

准备好[两份校方模板](word.md#模板文件名与指纹)，保存编辑内容。检查和导出都不传 `--scope`。只检查时执行前两行。

~~~powershell
$versions = @()
& $python -B -X utf8 $tool check --manifest $manifest @versions
if ($LASTEXITCODE -eq 0) {
    & $python -B -X utf8 $tool export --manifest $manifest @versions
}
~~~

默认只选清单中唯一的含附录版。要全部版本，把第一行改为 `$versions = @('--all-editions')`。要指定某版，改为 `$versions = @('--edition', 'no_appendix')`，换成实际清单键，可重复传入不同键。没有唯一含附录版时必须明确选择。

- `check` 核对档案字段、模板指纹、封面容量和输入范围，不生成 Word。先看终端提示的档案层级或占位状态。错误按公开字段名或模板位置提示，不回显实填值。
- `export` 在临时工作副本中嵌入本地图件、核验并仅保留选定的 Word，不改工作稿，不上传或启动 Office。输出在 `~/.uestc/exports/export-随机串/` 内，每次新建目录。内层路径取该版本的 `docx`，未指定时取配置的 `paths.docx`。起步示例的完整版为 `build/thesis.docx`，无附录版为 `build/thesis_no_appendix.docx`。
- 仅 `export` 可追加 `--out-dir` 和外部目录路径，替换默认的 `~/.uestc/exports`，仍会在其下新建 `export-随机串/`。父目录须已存在。用户级档案目录和成品目录应独立于工程、技能及 Git 仓库，不能经过联接或符号链接。个人档案不得是硬链接。

## 隐私与提交前检查

- Word 中的封面、扉页及正文可能包含身份信息。脚本把中文题名写入文档属性 `docProps/core.xml`，Office 另存还可能加入作者或最后修改者。发送前本人检查「文件 → 信息 → 属性」、正文、图片、域、分页和收件对象。程序不核验身份和事实，也不保证匿名。
- 档案、临时文件和输出均为明文。请限制访问，避免同步和上传。正常结束或受控失败后清理临时区。若断电或强制终止，请在程序退出后检查导出目录内的 `.work-*` 残留。程序不提供加密、磁盘安全擦除或备份管理。
- 清单和配置放在工作稿目录，`paths.project_root` 为 `.`。只使用可信的配置和模板。允许读取模板目录或工程 `shared/templates` 内经 SHA-256 核对的模板。模板直接指定实际目录，不经联接或符号链接。其他输入不得越界或经链接跳转。
