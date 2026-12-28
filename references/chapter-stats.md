# 分章字数与交互报告

从安装目录运行。只需 Python 3.10 及以上版本、明确指定的清单和对应 Markdown 分章，无需模板、合稿或已导出的 Word。

~~~powershell
python -B -X utf8 scripts/chapter_stats.py --manifest assets/starter/manifest.json --section 1.1
~~~

默认只统计清单中唯一 `include_appendices: true` 的版本，向标准输出写 JSON。须在清单中定义 `editions`。若没有含附录版或有多个，请用 `--edition` 显式选择，或用 `--all-editions` 统计全部。

下面的 `$manifest` 指向工作副本清单。第一条显示 Markdown 表格，第二条把完整版报告保存为四个文件，第三条导出所有版本的对照网页和 JSON。

~~~powershell
python -B -X utf8 scripts/chapter_stats.py --manifest $manifest --format md
python -B -X utf8 scripts/chapter_stats.py --manifest $manifest --out-dir counts/review-1 --format csv --format md
python -B -X utf8 scripts/chapter_stats.py --manifest $manifest --all-editions --out-dir counts/compare-1
~~~

- 可重复使用 `--edition` 指定版本及顺序，不能和 `--all-editions` 共用。两版差值为前者减后者，未收录的附录显示「—」。
- 不指定目录时，`--format` 可选择一种终端输出格式 `json`、`csv` 或 `md`。指定目录时始终生成 `index.html` 和 `chapters.json`，可用 `--format csv` 和 `--format md` 另加 `chapters.csv` 和 `chapters.md`。
- CSV 和 Markdown 每版每节一行，包含标题层级、直属与累计汉字和段数、出处及行号。CSV 另含节点标识、上级和混合计数。CSV 文件使用带 BOM 的 UTF-8，对可能被表格软件当作公式的单元格加单引号。需要原始文本时读取 JSON。
- `--section` 可用编号、完整标题或节点 `id` 唯一选取子树。只选一节会重算本次合计。网页内搜索仅改变显示范围。
- `--out-dir` 必须指向清单目录树中尚不存在的目录。相对路径以清单所在目录为准。拒绝越界、链接及覆盖。纯统计不读取 Word 配置，只能自动避开清单中显式声明的输入和输出。选择报告目录时，请自行避开从 Word 配置继承、未在清单中列出的路径。换稿后另用新目录。双击 `index.html` 离线查看，搜索编号、标题或文件名，展开章节，勾选「显示出处」查看源行范围。旁边的 `chapters.json` 与网页共用一份数据。
- 只读取清单声明的正文与所选版本需要的附录，不读取封面配置、致谢、成果、文献表、图件或其他目录。无需先补齐图片和题录。正文分章须有一级标题，版本条件和代码围栏须配对。写作中尚有未标记的附录指向时，可先统计完整版。
- 网页和 JSON 均包含标题、相对文件名、行号、计数和分章指纹，不包含原段落或写作计划。标题、文件名也可能包含敏感信息，交给 AI 前请先检查。

网页和 Markdown 按是否含附录显示「完整版」或「无附录版」。同类版本超过一个时按本次选版顺序编号。两版对比时，摘要标明哪一版正文更多，逐节差值按左列减右列计算。附录不参与正文比较。命令行、JSON 和 CSV 仍使用清单中的版本标识。

## 计数口径

只计各章普通段落的汉字。按[分章语法](markdown.md)每个普通段落独占一行。排除标题、表格、表注、图片、题注、独立公式、代码块、独立待补块、引文标号和行内公式对象。概述、计划及预览文献定义不计入。普通段落中自然描述的研究局限照常计数。附录按同样规则单列，永不计入正文。

图题、表题和表注前缀分别取自清单的 `captions.figure`、`captions.table`、`captions.table_note`，缺省时使用[统计默认值](../assets/chapter-stats.json)。显式提供的 `--table-note` 优先。请与导出配置的 `sections.table_note` 保持一致。源稿统计沿用导出器的行内标记和 `body_stats.py` 的汉字、混合单位规则。未完成稿中的非标准排版可能改变实际导出结果。最终交付以[导出后核验](word.md#正文汉字统计)为准。

## 读取 JSON

`schema` 为 `chapter-stats/1`。按下列顺序取值，避免父节与子节重复求和。

| 字段 | 含义 |
| --- | --- |
| `editions` | 版本名到是否包含附录的映射 |
| `summary[版别].chapter.prose_han` | 本次范围内指定版本的正文汉字总数。换用实际版本键，附录另查 `appendix` |
| `heading_counts.chapter` | 按原始标题层级统计的正文标题数 |
| `nodes[]` | 源稿顺序的节点。用 `id` 和 `parent` 复原树，根节点的 `parent` 为空。节点编号按本稿顺序生成，跨稿比较须核对标题与出处 |
| `kind`、`number`、`title`、`level` | 节点所属正文或附录、编号、完整标题、标题级别 |
| `source`、`start`、`end` | 相对清单的源文件名、含首尾的原文行号，从 1 开始。范围涵盖子树 |
| `editions[版别].direct`、`editions[版别].total` | 节点的直属计数和含全部下级的累计计数。只对各节点的直属值求和，或只加根节点累计值 |
| `prose_han`、`paragraphs`、`mixed_units` | 普通段落汉字数、段落数、汉字数加连续拉丁字母与数字串数 |
| `comparison`、`nodes[].delta` | 恰好选择两版时的正文合计差值和两版共有节点的各项差值 |
| `source_sha256` | 本次展示的分章原文件指纹 |
