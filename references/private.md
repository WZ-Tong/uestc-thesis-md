# 作者在本机填写与导出

已按[快速开始](../README.md#快速开始)准备好分章工程后，只需在本机填一次资料，以后改稿复用。普通导出使用公开稿。以下三步由作者自己操作，**不要向 Agent 提供私人文件、截图、成品或内容**。只使用可信的技能、清单、配置和[校方模板](word.md#模板文件名与指纹)。

## 1. 建立独立目录

在安装目录打开 PowerShell 7，使用 Python 3.10 及以上版本。运行第一段，在提示处粘贴本机脱敏稿 `manifest.json` 的绝对路径，不加引号。以下示例使用 Windows 本机应用数据目录下的独立文件夹。若这个位置会同步、共享或已用于其他论文，先换成新的私有绝对路径。

~~~powershell
$python = 'python'
$tool = Join-Path $PWD 'scripts/private_export.py'
$manifest = Read-Host '分章清单 manifest.json 的绝对路径'
$personal = Join-Path $env:LOCALAPPDATA 'uestc-thesis-private'
~~~

仅首次使用时执行初始化。已有资料请跳过本段。每次重开终端只需重新设置上面的四个变量。

~~~powershell
& $python -B -X utf8 $tool init --manifest $manifest --private $personal
if ($LASTEXITCODE -eq 0) { Invoke-Item -LiteralPath $personal }
~~~

成功后打开的文件夹中有三份空白文件。同名文件已存在时停止，不覆盖。父目录须存在，路径不能经过符号链接或联接，私有目录须在稿件工程、技能和 Git 仓库之外，不能与它们互相包含。按批次建稿时放到整个工程之外。勿把姓名、学号或题名写进路径、命令行或环境变量。

## 2. 作者自己填写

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

**致谢与成果**　分别在 `acknowledgements.md` 和 `achievements.md` 填正文。非空内容整段替换清单对应章节，保留由配置生成的一级标题。不要加入一级标题、图片或注释。清单须声明相应章节。文件留空或缺失时沿用公开稿内容，包括仍未填写的占位。导出后本人逐项核对。

如需写作协助，只分享自己授权的脱敏提纲，列出事实、可用称谓占位和不得补写的内容。致谢可按授权起草，成果只润色所给事实，不推断署名、归属或发表状态。作者在本机核定并还原真实称谓。

## 3. 检查，随后导出

保存文件，沿用第一步的 PowerShell 变量。下面先检查，通过后才导出。只检查时运行前两行即可。

~~~powershell
$versions = @()
& $python -B -X utf8 $tool check --manifest $manifest --private $personal @versions
if ($LASTEXITCODE -eq 0) {
    & $python -B -X utf8 $tool export --manifest $manifest --private $personal @versions
    if ($LASTEXITCODE -eq 0) { Invoke-Item -LiteralPath $personal }
}
~~~

默认只选清单中唯一的含附录版。要全部版本，把第一行改为 `$versions = @('--all-editions')`。要指定某版，改为 `$versions = @('--edition', 'no_appendix')`，换成实际清单键，可重复传入不同键。没有唯一含附录版时必须明确选择。初始化不传选版参数。

- `check` 核对字段、模板指纹、封面容量和输入范围，不生成 Word。按提示修正相应键，脚本不打印实填值。若导出失败，先检查公开稿能否独立装配，再核对模板和私有正文。
- `export` 在私有目录的临时副本中运行 `export_editions.py --embed-images --require-cover`。核验通过后，新建 `export-随机串/`，其中仅保存所选 Word，不改公开稿，不上传或启动 Office。分章字数另用[公开稿统计](chapter-stats.md)。
- **去哪里取成品**　打开私有目录里刚生成的 `export-…` 文件夹。内层路径取该版本的 `docx`，未指定时取配置的 `paths.docx`。起步示例的完整版在 `build/thesis.docx`，选中无附录版时还有 `build/thesis_no_appendix.docx`。每次导出使用新目录。

## 隐私与提交前检查

- 封面、扉页及填写的正文含身份信息。Word 的「文件 → 信息 → 属性」也可能暴露身份。脚本把题名写入文档属性 `docProps/core.xml`，Office 另存还可能加入作者或最后修改者。不要给 JSON 增添自定义属性。发送前请本人核对题名、属性、正文、图片、域、分页和收件对象。脚本不判断身份或内容真实性，不保证匿名。
- 私有输入、临时文件和输出都是明文。限制本机访问权限，避免同步、共享或提交到仓库。正常结束和受控失败会清理临时区。若意外断电或强制终止，请在程序退出后检查 `.work-*` 残留。程序不加密，不执行磁盘安全擦除，也不控制系统备份。
- 清单与配置放在稿件根，`paths.project_root` 为 `.`。使用本地模板或工程 `shared/templates` 中经 SHA-256 核对的两份模板。历史 Windows 模板联接只接受明确指向对应共享目录的情况。其他输入不得越界或经链接跳转，私有输入不得用硬链接。
