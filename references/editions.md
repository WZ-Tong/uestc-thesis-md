# 同一组分章生成多个版本

日常构建保留正文目录，隐藏图目录、表目录、主要符号表、缩略词表和附录。如需临时隐藏整组内容，可直接[导出节选阅读稿](#按需导出节选阅读稿)。有额外交付要求时再配置其他版本。已有整篇 Markdown 且不需要分版时，直接按[单篇稿件](word.md#单篇稿件)处理。

## 日常构建与完整稿

[整篇图表样式](word-config.md#整篇图表样式)可在根配置中指定。用 `checkpoint.py --root $root --chart-style mono` 临时切换黑白时，自动生成磁盘稿的独立预览，正文范围不变。

在技能目录运行。两条命令都从论文仓库当前提交构建，按需选一条。输出使用同一中文题名，各自有独立目录、回执和字数报告。

~~~powershell
$root = Read-Host '论文仓库根的绝对路径'
python -B -X utf8 scripts/checkpoint.py --root $root
python -B -X utf8 scripts/checkpoint.py --root $root --complete
~~~

| 范围 | 存放位置 | 核对方式 |
| --- | --- | --- |
| 默认稿 | `build/<提交号前12位>/` | `hidden_sections` 列出五项，正文目录、图表本体、编号与引用仍保留。 |
| 完整稿 | `build/complete/<提交号前12位>/` | `hidden_sections` 为空，按清单恢复所有已提供的部分。 |

交付时明确说明实际隐藏项、正文目录是否保留和文件路径。源稿保留所有章节。Word、提纲、分章笔记、图件说明、统计和审阅使用相同范围。隐藏部分不参与本次检查，不为此产生警告。回执 `hidden_sections` 说明范围，`editorial_scope: selected` 表明审阅与所选版本一致。历史回执没有这项时，提纲和诊断可能包含未导出的章节。若正文引用附录，请用[分版条件](markdown.md)标出整段指代，避免隐藏附录时留下悬空引用。检查失败时核对原文，不擅自删掉正文或改交完整稿。

下方 `assemble_md.py` 与 `export_editions.py` 是按原始清单核验正式版本的底层工具，不自动套用日常稿的五项省略。日常 `build` 使用上面的提交构建入口。

## 输出路径

`project.py init` 为新建工程配置 `word_config.json` 中的 `paths.docx`。默认值 `build/{title}.docx` 取清单 `title` 所指分章的中文题名。日常改名只改题名分章。交付方要求固定文件名时，可写 `build/thesis.docx`。显式配置的版本级 `docx` 优先。使用 `checkpoint.py` 时，Word 置于 `build/<提交号前12位>/` 中。文件名不自动附加版别、稿号或轮次。

题名分章以 `# 中文题名` 开头。单篇稿取合稿首行，作者私有导出取实际使用的题名。`{title}` 只可在相对路径的文件名中出现一次。不能用于文件名的连续符号会替换为下划线。若题名为空、生成保留名、文件名超过 255 个 UTF-8 字节或目标重名，先改用安全且独立的固定路径。

在技能安装目录沿用[运行设置](agent-start.md#运行设置)，让 `$manifest` 指向[新工作副本](getting-started.md#快速开始)的清单。准备好清单、Word 配置和全部分章。普通装配会读取题名、致谢、文献表和成果，不查找个人档案。请先确认整套工作稿可读且已脱敏。作者个人信息另见[本机填写与导出](private.md)。

**先核对 Markdown**　没有校方模板也可完成这一步。默认只选清单中唯一的含附录版。第一条命令装配，第二条只读比对派生文件。

~~~powershell
& $python -B -X utf8 scripts/export_editions.py --manifest $manifest --assemble-only
& $python -B -X utf8 scripts/export_editions.py --manifest $manifest --assemble-only --check
~~~

两条命令都以退出码 0 结束，表示合稿及两份清单与源稿装配结果一致。按[起步清单](../assets/starter/manifest.json)可在工作目录中检查以下文件。

| 文件 | 打开后核对 |
| --- | --- |
| `draft.md` | 合稿中的章序、附录、图表引用及文献定义 |
| `generated/toc.md` | 标题层级及收录范围 |
| `generated/captions.md` | 图表编号、题名和待绘内容 |

只要已有其中一份，就必须三份齐备且与装配结果逐字节一致。若合稿曾独立修改，先保留并合回分章。改完分章后可在新工作副本重新装配，或确认派生文件可覆盖后用[单版装配命令](markdown.md#分章装配与预览)更新。章末预览文献可选，尚未同步也能装配。

**再导出 Word**　备齐[两份模板](word.md#模板文件名与指纹)后，可以沿用以上已核对的 Markdown，也可直接从仅含输入资料的新工作副本运行。目标 DOCX 必须不存在，报告目录为空或不存在。

~~~powershell
& $python -B -X utf8 scripts/export_editions.py --manifest $manifest --embed-images --strict-cover
& $python -B -X utf8 scripts/export_editions.py --manifest $manifest --embed-images --strict-cover --check
~~~

第一条导出并核验。确认退出码为 0 后再使用成品。按公开示例的固定配置，成品在 `build/thesis.docx`，核对 `validation/edition.json` 中的 `ok`、`docx_sha256`、`prose_han`、`images` 和 `cover_pending_fields`。第二条供日后复核同一原始成品，诊断只写临时目录。导出失败可能留下部分文件，不能只凭 DOCX 存在判定成功。排查后用新工作副本重试。

`--embed-images` 启用本地图片嵌入，复核时保留同一开关。`--strict-cover` 在预估封面或扉页溢出时拒绝生成或复核，不检查字段是否填齐。改用 `--require-cover` 可同时要求必填字段完整。原始导出不带历史页码，也不自动启动 Word 刷新目录。

使用[稳定标识](markdown.md#自动编号)时，分版导出会将本版题注映射传给 Word 构建和检查脚本。列宽配置键与表题使用相同标识。手工调用 `build_word.py` 或 `test_word.py` 处理这类列宽时，另传 `--assembly` 指向该版的 `assembly.json`。合稿指纹须与映射一致。

## 选择版本

在[起步清单](../assets/starter/manifest.json)中显式声明非空的 `editions`。键是自定的版本名（以英文字母开头，最多 49 个字符，只用英文字母、数字、下划线或短横线），每项的 `include_appendices` 必须是布尔值。默认只处理其中唯一一个值为 `true` 的完整版。若有多个或没有含附录版，需明确选择。键名、声明顺序和输出文件名均不决定默认版。

| 目标 | 添加的参数 |
| --- | --- |
| 唯一完整版 | 不加选版参数 |
| 指定一个版本 | `--edition no_appendix` |
| 指定多个版本 | `--edition full --edition no_appendix` |
| 清单中的全部版本 | `--all-editions` |

起步清单只有 `full`。如确需第二版，可把[特殊版示例](../assets/demo/no_appendix.json)的键值合入清单的 `editions` 对象，为各版指定独立输出。表中名称换成实际清单键。`--edition` 可重复指定不同键，与 `--all-editions` 互斥。导出与复核都带相同选版参数。`assemble_md.py` 一次只处理一版，`export_editions.py` 可批量装配、导出和统计。

每版可单独覆盖配置 `paths` 中的 `draft`、`docx`、`audit_dir`，还可整体覆盖清单的 `outputs`，此时须同时给出 `toc` 与 `captions`。相对路径从清单所在目录起算，使用正斜线。所有版本的合稿与配置中 `paths.draft` 在同一目录，以共用原图相对路径。即使只装配一版，仍会核对所有版本的路径是否重名，比较时忽略大小写。

## 标记可省略部分

无附录版跳过 `kind` 为 `appendix` 的整份文件，致谢、文献表和成果继续留在原位。合稿、三个目录、正文引用及尾注按各版实际内容生成。

把只对完整版有意义的文字和可省略的标点一起包在两条 HTML 注释里。每个标记对位于一行内，或用两条独占一行的标记包住完整普通段落。

~~~markdown
试验重复了三次<!-- appendix-only -->，各次条件见表A-1<!-- /appendix-only -->。三组数据均采用同一判据。

<!-- appendix-only -->
附录A.1列出各组的参数与采样方法。
<!-- /appendix-only -->
~~~

完整版保留原句，无附录版首段读作“试验重复了三次。三组数据均采用同一判据。”独立段落整段省略。一个段落可含多个互相独立的行内条件。可在表格单元格内包住可省略的词句。两种合稿均不含版本标记。

- 正文应自足。先把必要事实与限制条件写入共有文字，再标记补充说明。读两遍检查省略后主谓、标点、数量与指代。避免仅包住图表编号而留下“如所示”或“详见”等残句。
- 不嵌套条件，不把标题、题注、编号对象或跨列分隔符包进条件。附录文件本身不需要包裹标记。素材注释不嵌套标记，涉及附录的整条编务注释将从无附录合稿移除，保留在源文件和审阅记录中。
- 未配对、空条件、可识别的附录指向残留、未找到附录标题或图表式书签时应回到源稿处理。图表式引用是 REF 域，普通章节指代按标题核对。机器无法判断“后文另述”一类没有编号的语意指向。

同一次导出或复核多个 Word 版本时，共同图片必须保留相同的嵌入字节、显示范围和尺寸，共同表格列宽亦须一致。自动分配列宽受到文字内容影响，省略附录指代后引起差异时，在[列宽表](word-config.md)中明定相应表格的列宽权重。

## 选择产物

下面列出追加在 `export_editions.py --manifest <清单>` 后的参数。按需任选一行，选版参数可叠加。

| 需要的内容 | 参数 |
| --- | --- |
| 仅分章统计，标准输出为 JSON | `--stats-only` |
| 仅分章统计，标准输出为 Markdown 表 | `--stats-only --format md` |
| JSON、CSV 和 Markdown 统计文件 | `--stats-only --stats-dir counts/read --format csv --format md` |
| 仅合稿、目录清单和图表清单 | `--assemble-only` |
| 合稿、各目录及分章统计 JSON | `--assemble-only --stats-dir counts/draft` |
| Word、合稿、目录、核验报告及分章统计 JSON | `--embed-images --strict-cover --stats-dir counts/release` |
| 只读核对合稿和目录 | `--assemble-only --check` |

- `--stats-only` 只需清单和相关分章，与 `--check`、`--assemble-only` 互斥。`--assemble-only` 还需配置、题名、前置和后置等源文件，无需 Word 模板。两种模式都不能加 `--embed-images`、`--strict-cover`、`--require-cover` 或 `--tests`。`--check` 不能加 `--stats-dir`。
- `--stats-dir` 指定清单目录内尚不存在的新目录。目录限制与文件格式同[分章统计](chapter-stats.md)，默认生成 JSON，可另加 CSV 与 Markdown。未指定目录时，只有 `--stats-only` 可用 `--format`，限一种格式。
- 普通 Word 导出始终在每版报告目录生成 `body_stats.json` 与 `BODY_STATS.md`，统计成品的正文。加 `--stats-dir` 后同时统计 Markdown 并核对两边的正文汉字数。加 `--tests` 可对 Word 导出执行回归。
- `assembly.json` 记录各版条件范围、文献映射和附录指代。它可能含无附录成品中已经省略的原句，属于内部审稿材料。启用 `--embed-images` 才生成逐图核验记录 `figure_check.json`。`edition.json` 给出各自指纹和计数。核对 `word_audit.json` 中的 `unreferenced`、`section_mentions` 和警告。单版样式、缺项与域规则见[导出核验](word.md)。

## 按需导出节选阅读稿

只想少看几个部分时，可直接从当前提交已核验的完整 Word 生成独立副本。比如暂时隐藏附录、缩略词表或独创性声明。**节选阅读稿仅供阅读，不能作为提交稿或匿名评审稿。** 需要正式无附录版和重新排好的目录时，请按上节配置 `editions` 并重新装配。

在受信任的技能安装目录执行。只看支持的键无需指定工程。加上 `--root` 可一并列出该工程清单中的方案，无需提交或 Word。

~~~powershell
$root = 'D:\work\paper'
python -B -X utf8 scripts/reading.py --list
python -B -X utf8 scripts/reading.py --root $root --list --json
~~~

可在工作区 `manifest.json` **根级**声明以下 `reading_copies`。它与 `editions` 同级，不改变正式稿的装配范围，也不会让提交钩子自动生成节选稿。

~~~json
{
  "reading_copies": {
    "brief": {"exclude": ["appendices"]},
    "front": {"exclude": ["chapters", "appendices", "acknowledgements", "references", "achievements"]}
  }
}
~~~

`brief` 省略全部附录，`front` 保留原来的封面、扉页、声明、中英文摘要、符号表和缩略词表等前置内容。两者均省略目录、图目录和表目录。清单未声明方案时，可直接用 `--exclude` 临时指定。下列命令按需任选一条。

~~~powershell
python -B -X utf8 scripts/reading.py --root $root --name brief
python -B -X utf8 scripts/reading.py --root $root --name front
python -B -X utf8 scripts/reading.py --root $root --exclude appendices abbreviations
python -B -X utf8 scripts/reading.py --root $root --name preview --exclude declaration,appendices --json
~~~

- `--name` 单独使用时必须对应清单方案。临时排除可用空格、逗号或重复的 `--exclude`。未命名时自动按排除组合生成稳定名称。名称以英文字母开头，最多 49 个字符，可含英文字母、数字、短横线和下划线，避开设备名和已有方案名。
- 可选键为 `cover`、`declaration`、`abstract_zh`、`abstract_en`、`directories`、`symbols`、`abbreviations`、`chapters`、`acknowledgements`、`references`、`appendices`、`achievements`。`body` 是 `chapters` 的别名，排除正文时一并省略参考文献。按整个部分排除，不能单独点选某一小节。原稿没有所选部分或仅余封面和声明时会停止。
- 实际导出要先获准读取该整份脱敏 Word。使用当前工作区清单中的节选方案，输入优先使用当前提交 `build/complete/<提交号前12位>/checkpoint.json` 所列完整 Word，也可使用旧版完整交付。脚本核对提交号和文件指纹，未提交的正文不会进入副本。缺少完整 Word、原文件被改动或分节结构无法识别时停止。不会启动 Word、读取个人档案或自动重建正式稿。
- 成品和 `reading.json` 放在完整来源目录内的 `reading/<名称>/`。文件名在原 Word 主名后加 `-<名称>.docx`。同一组输入和未改动的副本可安全复用。若需改变排除条件、发现副本被手改或目录已占用，请保留原件并另取名称。成功后尝试更新 [版本索引](iterations.md#每次提交的成品)，索引无法更新时可按命令返回的路径打开副本。
- 阅读前查看回执中的显式排除项、联动省略项和警告。副本带节选提示，保留的图表、公式和引文沿用原稿编号。交叉引用可能指向已经省略的内容。脚本不核实分页，亦不会自动删除正文里提及所省略内容的句子。
