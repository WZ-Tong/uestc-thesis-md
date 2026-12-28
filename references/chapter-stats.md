# 分章字数与交互报告

从安装目录运行。只需 Python 3.10 及以上版本、明确指定的清单和对应 Markdown 分章，无需模板、合稿或已导出的 Word。

~~~powershell
python -B -X utf8 scripts/chapter_stats.py --manifest assets/starter/manifest.json --section 1.1
~~~

默认向标准输出写 JSON，不生成文件。下面的 `$manifest` 指向工作副本的清单。第一条统计单版，第二条在清单目录下生成双版报告。

~~~powershell
python -B -X utf8 scripts/chapter_stats.py --manifest $manifest --edition full
python -B -X utf8 scripts/chapter_stats.py --manifest $manifest --edition full --edition no_appendix --out-dir counts/review-1
~~~

- 默认采用清单的全部版本。未声明版本时只统计 `full`。可重复使用 `--edition` 指定顺序。两版差值为前者减后者，未收录的附录显示「—」。
- `--section` 可用编号、完整标题或节点 `id` 唯一选取子树。只选一节会重算本次合计。网页内搜索仅改变显示范围。
- `--out-dir` 必须指向清单目录树中尚不存在的目录。相对路径以清单所在目录为准。拒绝越界、链接及覆盖。换稿后另用新目录。双击 `index.html` 离线查看，搜索编号、标题或文件名，展开章节，勾选「显示出处」查看源行范围。旁边的 `chapters.json` 与网页共用一份数据。
- 只读取清单声明的正文与所选版本需要的附录，不读取封面配置、致谢、成果、文献表、图件或其他目录。无需先补齐图片和题录。正文分章须有一级标题，版本条件和代码围栏须配对。写作中尚有未标记的附录指向时，可先统计完整版。
- 两个文件均包含标题、相对文件名、行号、计数和分章指纹，不包含原段落或写作计划。标题、文件名也可能包含敏感信息，交给 AI 前请先检查。

## 计数口径

只计各章普通段落的汉字。按[分章语法](markdown.md)每个普通段落独占一行。排除标题、表格、表注、图片、题注、独立公式、代码块、独立待补块、引文标号和行内公式对象。概述、计划及预览文献定义不计入。普通段落中自然描述的研究局限照常计数。附录按同样规则单列，永不计入正文。

表注前缀默认 `注：`。如工作配置改过 `sections.table_note`，需用 `--table-note` 显式给出同一前缀。源稿统计沿用导出器的行内标记和 `body_stats.py` 的汉字、混合单位规则。未完成稿中的非标准排版可能改变实际导出结果。最终交付以[导出后核验](word.md#正文汉字统计)为准。

## 读取 JSON

`schema` 为 `chapter-stats/1`。按下列顺序取值，避免父节与子节重复求和。

| 字段 | 含义 |
| --- | --- |
| `editions` | 版本名到是否包含附录的映射 |
| `summary.full.chapter.prose_han` | 本次范围内完整版正文汉字总数。换用实际版本键，附录另查 `appendix` |
| `heading_counts.chapter` | 按原始标题层级统计的正文标题数 |
| `nodes[]` | 源稿顺序的节点。用 `id` 和 `parent` 复原树，根节点的 `parent` 为空。节点编号按本稿顺序生成，跨稿比较须核对标题与出处 |
| `kind`、`number`、`title`、`level` | 节点所属正文或附录、编号、完整标题、标题级别 |
| `source`、`start`、`end` | 相对清单的源文件名、含首尾的原文行号，从 1 开始。范围涵盖子树 |
| `editions.full.direct`、`editions.full.total` | 节点的直属计数和含全部下级的累计计数。只对各节点的直属值求和，或只加根节点累计值 |
| `prose_han`、`paragraphs`、`mixed_units` | 普通段落汉字数、段落数、汉字数加连续拉丁字母与数字串数 |
| `comparison`、`nodes[].delta` | 恰好选择两版时的正文合计差值和两版共有节点的各项差值 |
| `source_sha256` | 本次展示的分章原文件指纹 |
