# 同一组分章生成多个版本

每章只有一份编辑源。分章预览默认展示完整内容。合稿、三个目录、正文引用、尾注、统计和导出报告按各版保留的章节与文句分别生成。参考文献表、致谢、在读成果等继续按清单原顺序保留。只有 `kind` 为 `appendix` 的整份文件随附录开关排除。

**分享前请先脱敏。** 普通装配和导出不查找个人档案，但会带入清单中的致谢和成果。题名与封面资料由作者按[本机填写与导出](private.md)单独管理。

## 标记可省略部分

把只对完整版有意义的文字和可省略的标点一起包在两条 HTML 注释里。每个标记对位于一行内，或用两条独占一行的标记包住完整普通段落。

~~~markdown
试验重复了三次<!-- appendix-only -->，各次条件见表A-1<!-- /appendix-only -->。三组数据均采用同一判据。

<!-- appendix-only -->
附录A.1列出各组的参数与采样方法。
<!-- /appendix-only -->
~~~

完整版保留原句，无附录版首段读作“试验重复了三次。三组数据均采用同一判据。”。独立段落整段省略。一个段落可含多个互相独立的行内条件。可在表格单元格内包住可省略的词句。两种合稿均不含版本标记。

- 正文应自足。先把必要事实与限制条件写入共有文字，再标记补充说明。读两遍检查省略后主谓、标点、数量与指代。避免仅包住图表编号而留下“如所示”或“详见”等残句。
- 不嵌套条件，不把标题、题注、编号对象或跨列分隔符包进条件。附录文件本身不需要包裹标记。素材注释不嵌套标记，涉及附录的整条编务注释将从无附录合稿移除，保留在源文件和审阅记录中。
- 未配对、空条件、可识别的附录指向残留、未找到附录标题或图表式书签时应回到源稿处理。图表式引用是 REF 域，普通章节指代按标题核对。机器无法判断“后文另述”一类没有编号的语意指向。

## 选择版本

在[起步清单](../assets/starter/manifest.json)中显式声明非空的 `editions`。键是自定的版本名，每项的 `include_appendices` 必须是布尔值。默认只处理其中唯一一个值为 `true` 的完整版。若有多个或没有含附录版，需明确选择。键名、声明顺序和输出文件名均不决定默认版。

| 目标 | 添加的参数 |
| --- | --- |
| 唯一完整版 | 不加选版参数 |
| 指定一个版本 | `--edition no_appendix` |
| 指定多个版本 | `--edition full --edition no_appendix` |
| 清单中的全部版本 | `--all-editions` |

表中名称来自起步示例，使用时换成实际清单键。`--edition` 可重复选择不同键，与 `--all-editions` 互斥。以下命令以安装目录为起点，沿用[运行设置](../SKILL.md#运行)。单独运行 `assemble_md.py` 时只选一个版本。批量装配、Word 导出和统计使用 `export_editions.py`。

## 输出路径

每版可单独覆盖 `draft`、`docx`、`audit_dir` 和 `outputs`。后者包含 `toc` 与 `captions`。未覆盖项继承配置及清单。各版的合稿放在同一目录，以共用原图相对路径。各输出文件和报告目录不得重名。

先用仅含输入资料的新工作副本。第一条只读核对章末预览文献。第二条导出默认完整版并核对，第三条用于日后只读复核同一成品。需要全部版本时，在导出和复核命令上都加 `--all-editions`。

~~~powershell
& $python -B -X utf8 scripts/assemble_md.py --manifest $env:THESIS_MANIFEST --check-preview
& $python -B -X utf8 scripts/export_editions.py --manifest $env:THESIS_MANIFEST --embed-images --strict-cover
& $python -B -X utf8 scripts/export_editions.py --manifest $env:THESIS_MANIFEST --embed-images --strict-cover --check
~~~

目标 Word 必须不存在，报告目录为空或不存在。已有合稿和目录须齐备且与源稿装配结果逐字节一致。独立修改应先保留并合回分章。失败时保留现场，在新工作副本处理。需要同步分章预览时，在已备份副本中使用 `assemble_md.py --sync-preview`，随后用 `--check-preview` 复核。

## 选择产物

下面列出追加在 `export_editions.py --manifest <清单>` 后的参数。按需任选一行，选版参数可叠加。

| 需要的内容 | 参数 |
| --- | --- |
| 仅分章统计，标准输出为 JSON | `--stats-only` |
| 仅分章统计，标准输出为 Markdown 表 | `--stats-only --format md` |
| 网页、JSON、CSV 和 Markdown 统计文件 | `--stats-only --stats-dir counts/read --format csv --format md` |
| 仅合稿和各目录 | `--assemble-only` |
| 合稿、各目录及分章统计网页与 JSON | `--assemble-only --stats-dir counts/draft` |
| Word、合稿、目录、核验报告及分章统计网页与 JSON | `--embed-images --strict-cover --stats-dir counts/release` |
| 只读核对合稿和目录 | `--assemble-only --check` |

- `--stats-only` 只需清单和相关分章，不依赖合稿、Word 或模板。它与 `--check`、`--assemble-only` 和 Word 专用参数互斥。只读复核 `--check` 不写统计目录。
- `--stats-dir` 指定清单目录内尚不存在的新目录。纯统计不读取 Word 配置，只能自动避开清单中显式声明的输入和输出。选择报告目录时，请自行避开从 Word 配置继承、未在清单中列出的路径。目录中始终有 `index.html` 与 `chapters.json`。可重复加 `--format csv` 和 `--format md`，分别增加 `chapters.csv` 和 `chapters.md`。不指定目录时，只能在 `--stats-only` 下用一种格式输出到终端。
- 普通 Word 导出始终在每版报告目录生成 `body_stats.json` 与 `BODY_STATS.md`，统计成品的正文。加 `--stats-dir` 后同时统计 Markdown 并核对两边的正文汉字数。只看某一节时使用[分章统计命令](chapter-stats.md)。加 `--tests` 可对 Word 导出执行回归。
- `assembly.json` 记录各版条件范围、文献映射和附录指代。它可能含无附录成品中已经省略的原句，属于内部审稿材料。`figure_check.json` 记录逐图预检。`edition.json` 给出各自指纹和计数。核对 `word_audit.json` 中的 `unreferenced`、`section_mentions` 和警告。单版样式、缺项与域规则见[导出核验](word.md)。
- 完整版和无附录版的共同图片必须保留相同的嵌入字节、显示范围和尺寸，共同表格列宽亦须一致。自动分配列宽受到文字内容影响，省略附录指代后引起差异时，在原配置用 `column_widths` 明定相应表格的列宽权重。
