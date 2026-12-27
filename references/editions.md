# 同一组分章生成多个版本

每章只有一份编辑源。分章预览默认展示完整内容。合稿、三个目录、正文引用、尾注、统计和导出报告按各版保留的章节与文句分别生成。参考文献表、致谢、在读成果等继续按清单原顺序保留。只有 `kind` 为 `appendix` 的整份文件随附录开关排除。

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

## 输出路径

[起步清单](../assets/starter/manifest.json)中 `editions` 的键为版本名。每版须指定布尔值 `include_appendices`。可分别覆盖 `draft`、`docx`、`audit_dir` 和 `outputs`。后者包含 `toc` 与 `captions`。未覆盖项继承同目录配置及清单。各版的合稿放在同一目录，以复用原图相对路径。各输出文件和报告目录不得重名。未声明版本表时默认只有 `full`。以下命令在技能根目录沿用[运行设置](../SKILL.md#运行)的变量。

~~~powershell
& $python -B -X utf8 scripts/assemble_md.py --manifest $env:THESIS_MANIFEST --check-preview
& $python -B -X utf8 scripts/export_editions.py --manifest $env:THESIS_MANIFEST --embed-images --strict-cover --tests
& $python -B -X utf8 scripts/export_editions.py --manifest $env:THESIS_MANIFEST --embed-images --strict-cover --check
~~~

先使用只包含输入资料的**新工作副本**。逐条核实退出码。需要更新分章脚注预览时，先在有备份的副本用 `--sync-preview`，再用 `--check-preview`。这两项操作不写合稿。多个版本始终按完整分章的引用生成预览定义。

- 新副本首次导出用第二条命令。各版分别构建和逐部件重建核对，运行独立审查和正文统计。附加 `--tests` 执行回归。需要单一版本时加 `--edition no_appendix` 或 `--edition full`，可重复指定。仅需 Markdown 时把第二条命令的嵌图、封面和测试参数全部换成 `--assemble-only`。可复用已装配的合稿和目录，要求全部文件齐备且逐字节符合源稿。若目标 Word 已经存在或报告目录非空，会在写文件前中止。
- 只读核对现有原始导出用第三条命令，正文和历史报告保持不变。只读比对已装配的合稿和目录用 `--assemble-only --check`。发生错误时保留失败现场，在新副本处理。已有合稿或 Word 上的独立修改必须先保全并合回分章。
- `assembly.json` 记录各版条件范围、文献映射和附录指代。它可能含无附录成品中已经省略的原句，属于内部审稿材料。`figure_check.json` 记录逐图预检。`edition.json` 给出各自指纹和计数。核对 `word_audit.json` 中的 `unreferenced`、`section_mentions` 和警告。单版样式、缺项与域规则见[导出核验](word.md)。
- 完整版和无附录版的共同图片必须保留相同的嵌入字节、显示范围和尺寸，共同表格列宽亦须一致。自动分配列宽受到文字内容影响，省略附录指代后引起差异时，在原配置用 `column_widths` 明定相应表格的列宽权重。
