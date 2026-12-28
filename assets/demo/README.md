# 样品分组与合格率

两张图截自同一页 Word 正文，使用 20 件虚构样品演示排版。图中没有封面、校徽或作者信息。

[图 1 · 并排分图与题注](../screenshots/word-panels.png)展示正文中对子图的引用、两幅 SVG 的独立分题和共用总题。青色对勾、橙色叉号与空圈分别表示合格、不合格和空位。

[图 2 · 三线表与编号公式](../screenshots/word-table-equation.png)展示表题、等宽列、公式编号和交叉引用。两组合计 18 件合格，空位不计入分母，总体合格率为 90.0%。

## 复现

在技能根目录打开 PowerShell 7，使用 Python 3.10 或更高版本。以下命令把[起步工程](../starter/manifest.json)复制到临时目录下的新工作区，打印工作区位置，并用演示文件替换分章与素材清单。保留 `thesis/figures/` 相对位置。示例表的四列等宽，配置为 `"column_widths": {"表1-1": [1, 1, 1, 1]}`。

~~~powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ("uestc-demo-" + [guid]::NewGuid())
Copy-Item -LiteralPath assets/starter -Destination $work -Recurse
$work
Copy-Item -LiteralPath assets/demo/thesis/chapter.md -Destination "$work/thesis/chapter.md" -Force
Copy-Item -LiteralPath assets/demo/materials/figures.json -Destination "$work/materials/figures.json" -Force
New-Item -ItemType Directory -Force -Path "$work/thesis/figures","$work/templates" | Out-Null
Copy-Item -LiteralPath assets/demo/thesis/figures/group-a.svg,assets/demo/thesis/figures/group-b.svg -Destination "$work/thesis/figures"
$config = Get-Content -LiteralPath "$work/word_config.json" -Raw -Encoding utf8 | ConvertFrom-Json
$config.column_widths = @{ '表1-1' = @(1,1,1,1) }
$config | ConvertTo-Json -Depth 50 | Set-Content -LiteralPath "$work/word_config.json" -Encoding utf8NoBOM
~~~

按[模板说明](../../references/word.md)准备校方文件，在 `$work/templates/` 放入 `uestc-master-cover.docx` 和 `uestc-thesis-guidelines-zh.docx`。也可将工作副本的 `paths.template_dir` 设为已有的模板目录。模板由使用者在本机提供。

在同一个 PowerShell 会话中运行以下命令。查看 `$work/build/thesis_no_appendix.docx` 第一章的 1.1 节和 1.2 节。只导出无附录版，以省去正文中的附录指引。

~~~powershell
python -B -X utf8 scripts/export_editions.py --manifest "$work/manifest.json" --edition no_appendix --embed-images --strict-cover
~~~

截图取自 Microsoft Word 16 的实际页面，仅用于展示版式。导出命令本身不启动 Word。字体、阅读器和版本差异可能改变换行位置。
