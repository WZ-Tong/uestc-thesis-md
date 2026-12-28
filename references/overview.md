# 分章概览与定位

在正文或附录的标题之后，单独一行写 HTML 注释。可以跨行或重复，每条归入上方最近的标题。概述记录这一节已经写了什么，计划记录尚待处理的事。两者都可省略。详见[分章示例](../assets/starter/thesis/chapter.md)。

~~~markdown
## 1.1 研究背景
<!-- overview: 说明样品编号与分组的对应关系。 -->
<!-- plan:
核对原始记录中的样品数。
补充观察方向的说明。
-->
~~~

使用英文小写标签和半角冒号。注释前后不在同一行放正文，不嵌套注释。缺少标题、内容为空或标记不完整时，工具报告源文件和行号。反引号和围栏代码中的示例按原样保留。

## 在安装目录运行

~~~powershell
& $python -B -X utf8 scripts/overview.py --manifest $env:THESIS_MANIFEST
& $python -B -X utf8 scripts/overview.py --manifest $env:THESIS_MANIFEST --section 1.1
& $python -B -X utf8 scripts/overview.py --manifest $env:THESIS_MANIFEST --query 样品 --json
& $python -B -X utf8 scripts/overview.py --manifest $env:THESIS_MANIFEST --section A --output generated/appendix-a.md
~~~

- 默认只向终端输出 Markdown。按清单顺序只读 `body` 中的 `chapter` 和 `appendix`，无需 Word 配置或模板。保留标题层次并显示相对清单的文件名、标题至子树末尾的原文行号、每条标注的位置。行号从 1 开始，含首尾行。未写概述时明确标出，不从正文推测。
- `--section` 按唯一编号或完整标题选取该节和全部子节。`--query` 在选定范围内匹配标题与两类标注，忽略大小写，不检索正文。用 `--json` 取得原文标注和行号。指定 `--output` 时，相对路径以清单目录为基准，仅在该目录树内新建文件，不能覆盖源稿或已有文件。
- 装配时在分版、摘要计数和引文提取之前去除这两种注释。同步分章预览只更新文献区，仍保留源稿中的注释。Markdown 预览由 HTML 注释语法隐藏标注。单篇直接导出不经过分章装配。源稿与概览仍含内部笔记，交付前核对范围。

## 供其他检查脚本调用

`overview.parse_overview(text, source="")` 是纯函数，返回去掉标注的文本和按原文顺序排列的章节列表。`strip_overview(text, source="")` 只返回前者。`load_sections(manifest_path)` 从清单读取章节列表，与未过滤的 JSON 输出结构一致。各节包含 `source`、`level`、`title`、`number`、`start`、`end` 和 `notes`。每条标注包含 `kind`、`text`、`start` 和 `end`。不将清理后的文本回写分章。
