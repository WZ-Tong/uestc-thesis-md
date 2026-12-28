# 样品分组与合格率

两张图截自同一页 Word 正文，使用 20 件虚构样品演示排版。图中没有封面、校徽或作者信息。

[图 1 · 并排分图与题注](../screenshots/word-panels.png)展示正文中对子图的引用、两幅 SVG 的独立分题和共用总题。青色对勾、橙色叉号与空圈分别表示合格、不合格和空位。

[图 2 · 三线表与编号公式](../screenshots/word-table-equation.png)展示表题、等宽列、公式编号和交叉引用。两组合计 18 件合格，空位不计入分母，总体合格率为 90.0%。

## 复现

在技能根目录打开 PowerShell 7，使用 Python 3.10 或更高版本。下列命令建立临时工作区，沿用[起步工程清单](../starter/manifest.json)，换入[演示分章](thesis/chapters/ch01.md)、两幅 SVG 和[素材清单](materials/figures.json)，并设置四列等宽。分章中的 `../figures/samples/` 在合稿中自动改为 `figures/samples/`。

~~~powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ("uestc-demo-" + [guid]::NewGuid())
Copy-Item -LiteralPath assets/starter -Destination $work -Recurse
$work
Copy-Item -LiteralPath assets/demo/thesis/chapters/ch01.md -Destination "$work/thesis/chapters/ch01.md" -Force
Copy-Item -LiteralPath assets/demo/materials/figures.json -Destination "$work/materials/figures.json" -Force
New-Item -ItemType Directory -Force -Path "$work/thesis/figures/samples","$work/templates" | Out-Null
Copy-Item -LiteralPath assets/demo/thesis/figures/samples/group-a.svg,assets/demo/thesis/figures/samples/group-b.svg -Destination "$work/thesis/figures/samples"
$config = Get-Content -LiteralPath "$work/word_config.json" -Raw -Encoding utf8 | ConvertFrom-Json
$config.column_widths = @{ '表1-1' = @(1,1,1,1) }
$config | ConvertTo-Json -Depth 50 | Set-Content -LiteralPath "$work/word_config.json" -Encoding utf8NoBOM
~~~

按[模板说明](../../references/word.md)准备校方文件，在 `$work/templates/` 放入 `uestc-master-cover.docx` 和 `uestc-thesis-guidelines-zh.docx`。也可将工作副本的 `paths.template_dir` 设为已有的模板目录。模板由使用者在本机提供。

在同一个 PowerShell 会话中运行以下命令。这次只导出无附录版，以省去正文中的附录指引。查看 `$work/build/thesis_no_appendix.docx` 第一章的 1.1 节和 1.2 节。分章统计保存在 `$work/counts/` 下的 `index.html` 和 `chapters.json`。

~~~powershell
python -B -X utf8 scripts/export_editions.py --manifest "$work/manifest.json" --edition no_appendix --embed-images --strict-cover --stats-dir counts
~~~

截图取自 Microsoft Word 16 的实际页面，仅用于展示版式。导出命令本身不启动 Word。字体、阅读器和版本差异可能改变换行位置。
