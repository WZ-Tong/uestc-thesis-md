# 分章字数与交互报告

查日常稿先用 `python -B -X utf8 scripts/query.py --root "<论文根>" stats --depth 1`。去掉 `--depth 1` 查看各级。此[只读入口](query.md)默认不读附录。下文的独立报表命令默认统计含附录版。

## 按章、节和小节核对资源

在查看器切换直属与累计，或读 JSON 中节点的 `editions[版别].direct` 和 `total`。每组包含图题数 `figures`、其中待绘图位 `figures_pending`、表题数 `tables`、编号公式 `equations`、引文次数 `citations`、去重文献数 `unique_citations` 及可见待补行 `stubs`。图组算一个父题，任一分图地址为空即计一个待绘图位。非空路径仍要另做[占位和文件检查](checks.md#写稿时检查占位)。节点另列[概述状态](overview.md#检查概述覆盖)。

按 `summary[版别]` 分别读 `chapter`、`appendix`、`combined`。文献按引用键在各范围内取并集，不能直接累加各节去重数。历史数据缺字段时显示“—”，不能当作零。

在技能安装目录用 Python 3.10 及以上版本试算[起步稿](../assets/starter/manifest.json)的 1.1 节。无需合稿、Word 或模板，这条命令只在终端显示结果。

~~~powershell
python -B -X utf8 scripts/chapter_stats.py --manifest assets/starter/manifest.json --section 1.1 --format md
~~~

看到「1.1 研究背景」和来源 `chapters/ch01.md` 即可核对。本例未改动时有 53 个正文汉字、2 段。该节没有子节，所以直属和累计相同。父节的累计值包含所有下级，**可加指标求总数时只加直属值**，或直接读 JSON 的 `summary`。

## 统计工作稿

按[运行设置](agent-start.md#运行设置)把 `$manifest` 指向自己的清单。默认统计唯一的含附录版。脚本读取全部 `kind: chapter` 文件，选版包含附录时还读全部 `kind: appendix`。仅做统计不需要致谢、成果、文献表或图件。保存报告时会校验配置的输出路径，如含 `{title}` 还会读取题名首行以防止重名。先确认分类及路径正确。`--section` 在读完这些文件后才筛选，不能用来限制读取权限。

~~~powershell
& $python -B -X utf8 scripts/chapter_stats.py --manifest $manifest
& $python -B -X utf8 scripts/chapter_stats.py --manifest $manifest --out-dir counts/review-1
~~~

第一条向终端输出 JSON。第二条在清单目录下新建 `counts/review-1/`，写入 `chapters.json`。按提交编译的稿件可从[统一查看器](iterations.md#如何查阅历次交付)选择字数树。独立试算不生成网页。

- 限定统计范围时，`--section` 后跟唯一编号、完整标题或节点 `id`，合计按该节和所有下级重算。网页内搜索只改变显示范围。
- `--out-dir` 要用清单目录树内未使用的新路径，不能越界、经过链接或覆盖已有目录。脚本只避开清单中显式声明的输入和输出，请另行避开从 Word 配置继承的路径。
- 字数 JSON 不含原段落或写作计划。标题、相对文件名、行号和分章指纹仍可能敏感，分享前先检查。

## 计数口径

只计各章普通段落的汉字。按[分章语法](markdown.md)每个普通段落独占一行。排除标题、表格、表注、图片、题注、独立公式、代码块、独立待补块、引文标号和行内公式对象。概述、计划及预览文献定义不计入。普通段落中自然描述的研究局限照常计数。附录按同样规则单列，永不计入正文。

每份分章须以唯一的一级标题开头，注释、版本条件和代码围栏须配对。图片与题录可以稍后再补。若分章与成品计数不同，先核对选版、表注前缀和段落写法。正式交付以[成品正文统计](word.md#正文汉字统计)为准。

图题、表题和表注前缀分别取自清单的 `captions.figure`、`captions.table`、`captions.table_note`，缺省时使用[统计默认值](../assets/chapter-stats.json)。单独统计时，`--table-note` 可覆盖表注前缀。通过 `export_editions.py --stats-only` 统计使用清单和默认值，随装配或 Word 导出统计时则优先使用配置的 `sections.table_note`。两处应保持一致。源稿统计沿用导出器的行内标记和 `body_stats.py` 的汉字、混合单位规则。

## 比较版本和选择格式

清单 `editions` 中的 `include_appendices: true` 表示含附录版。有多个含附录版或没有含附录版时，请用 `--edition` 明确选择，可重复指定不同版本及顺序。`--all-editions` 按清单顺序统计全部，与 `--edition` 互斥。无附录版仍有未标记的附录指向时，可先统计完整版，再补[版本条件](editions.md#标记可省略部分)。

~~~powershell
& $python -B -X utf8 scripts/chapter_stats.py --manifest $manifest --all-editions --out-dir counts/compare-1 --format csv --format md
~~~

正文合计不含附录。需要比较两版时按相同标题和统计口径核对 JSON 或 CSV，缺失的附录不记作零字。

不指定目录时，`--format` 只能选一种终端格式 `json`、`csv` 或 `md`。指定目录后始终生成 JSON，上例再加 `chapters.csv` 和 `chapters.md`。CSV 和 Markdown 每版每节一行，包含标题层级、直属与累计汉字和段数、出处及行号。CSV 另含节点标识、上级和混合计数。CSV 文件使用带 BOM 的 UTF-8，对可能被表格软件当作公式的单元格加单引号。需要原始文本时读取 JSON。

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
| `prose_han`、`paragraphs`、`mixed_units` | 普通段落汉字数、段落数、汉字数加英文字母与数字串数（中间的点或短横线可连接成一串） |
| `comparison`、`nodes[].delta` | 恰好选择两版时的正文合计差值和两版共有节点的各项差值 |
| `source_sha256` | 本次展示的分章完整原文件指纹，选节时仍以整份文件计算 |
