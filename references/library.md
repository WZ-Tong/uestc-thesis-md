# 文献库与原件

每个来源只登记一次。用稳定键连接正文和题录，用可选的附件路径、来源网址和文件指纹追溯原件。改文件名或引用位置时保留稳定键。显示编号由当前版中第一次引用的位置决定。把论文下载到目录不会自动把它列入参考文献。

## 登记一个来源

在清单中用 `references_library` 指向 `references/metadata.json`。参考文献分章只保留一级标题。以下是格式示例，不能直接当作真实题录使用。

~~~json
{
  "records": {
    "sample2025report": {
      "citation": "作者. 已核对的题名与完整出版信息.",
      "url": "https://example.org/record",
      "attachments": []
    }
  }
}
~~~

1. 键用汉字或英文字母开头，后续可含字母、汉字、数字、下划线或短横线。同作者同年有多篇时补主题词。区分不同版本，避免大小写变体和重复著录。保留可核实的完整单行 `citation`，不加序号。题录再格式化由作者核定。
2. 正文在断言旁写 `[^ref-sample2025report]`，复引使用同一键。相邻文献连续写。脚本按本版实际首引顺序创建 Word 原生尾注和复引域，省略未引用项。附录只复引正文已经引过的文献。解释性脚注沿用[独立数字键](markdown.md#尾注和脚注)。
3. 可选 `url` 指向出版社、DOI 或原始发布页。核对作者、题名、年份、版次、支持具体论点的节页和证据范围。作者稿、预印本、厂商页面等各自注明版本。页面能访问或者附件指纹一致，均不能证明引文支持结论。无法核实的说法标待核。
4. 只在获准时保存合法取得的原件。在本机 `references/` 内保存 PDF 或原始网页导出。附件记录使用相对库目录的 `path`（如 `sample2025report.pdf`）与完整小写 `sha256`，可用 `url` 记录实际下载源。文件路径不是文献编号。不要把附件和作者资料提交到仓库。缺原件仍可按著录排版，报告实际核对范围。

## 暂时无法核实的来源

只知道来源线索时，在 `records` 中保留稳定键，显式写 `status` 为 `stub`，用 `title` 记录便于找回的临时名称。不要猜测作者、年份、页码或出版信息。

~~~json
{
  "records": {
    "projectReport": {
      "status": "stub",
      "title": "项目阶段报告"
    }
  }
}
~~~

- 正文写 `[^ref-projectReport]`。实际引用后，尾注显示“【待核文献】项目阶段报告（题录待补）”，复引仍指向同一尾注。未引用项只留在库里。拼错或未登记的键仍报错。
- 常规预检和整稿审查报告 `reference-stub` 警告。提交后构建照常进行，装配和交付报告在 `reference_warnings` 列出本版实际引用的占位键。严格检查会把警告视为未通过。
- 占位项可加 `url` 或 `scope` 保存核对线索。核实后保留键，去掉 `status` 和临时名，补齐 `citation`，重新检查并同步分章预览。正式提交论文前逐条处理占位引文。
- 题录已核实、仅原件不能获取或不能提交时，保留完整 `citation`，附件可省略。已登记但本机缺少的附件只在 `check --verify-files` 中列入 `missing`，不阻塞构建。

## 归整原件和导出单条题录

`references/metadata.json` 是唯一题录源。增补附件时先核验版本和来源，记录文件当前相对路径及指纹。在技能根沿用[运行设置](agent-start.md#运行设置)。以下两条命令默认只预览。确认预览和权限后，给需要执行的命令加 `--write`。

~~~powershell
& $python -B -X utf8 scripts/reference_library.py rename --manifest $manifest
& $python -B -X utf8 scripts/reference_library.py items --manifest $manifest
~~~

- `rename` 只整理已登记且直接放在 `references/` 的文件。首件以稳定键命名，同一来源的后续附件依次加 `-2`、`-3`，保留扩展名。预览会读取附件并比对 SHA-256。实际改名要求附件齐全，拒绝重名、链接、路径越界与指纹不符。不会从文件名推断题录，也不改正文引用键。
- 脚本先核对新副本，再更新题录中的相对路径。旧题录和改名前的原件保存在返回的 `backup` 目录（`build/references/backup-…/`）。执行后查看 `warnings`，确认文件归档，重新核对附件并刷新本机索引。若中断，先比对当前题录和备份，保留所有版本。
- `items` 从正式库导出每条记录，包括尚未引用项，仅用于单条查阅或交接。输出位于 `build/references/items/<库指纹前16位>/<键>.json`，含键、原记录和库的完整 SHA-256。附件路径仍以正式库为基准。重复执行不会覆盖手改内容。编辑题录时改正式库，再按需导出。装配不读取快照。
- 新工程默认忽略 `references/*.pdf`、`references/catalog.md` 和 `build/`。其他格式先按需排除原名及更名后的文件，提交前用 `git check-ignore` 核对。`README.md`、`metadata.json` 与 `catalog.md` 为保留文件名。

## 查错与迁移

在技能根沿用[运行设置](agent-start.md#运行设置)。检查读取清单、库、正文和附录，仅当获准读这些文件时使用。只检查一篇文献时，直接核对该条与引用片段。

~~~powershell
& $python -B -X utf8 scripts/reference_library.py check --manifest $manifest
& $python -B -X utf8 scripts/reference_library.py check --manifest $manifest --verify-files
~~~

追加 `--format md` 可生成按首引排列、带附件链接的阅读索引。若要保存，先确认目标可写且没有独立修改，将 UTF-8 输出放在 `references/catalog.md`，链接从元数据所在目录起算。默认只读元数据。

第二条额外读取已登记的本机附件并比对指纹。区分未登记、已登记但缺件、字节不符与已核对。缺件不虚报通过，内容变动先核对来源。正文或章节调整后重新装配每个导出版别，复核首引映射、文献数和尾注跳转。

旧稿先保留版本，运行下列命令预览原编号到稳定键的映射。可用 `--keys` 提供 JSON 对象，例如 `{"ref-01":"sample2025report"}`，用 `--metadata` 提供已有候选库。把预览和原题录逐条比对。正式改写须加 `--write`，完成后检查 Git 差异、预览定义及 Word 尾注。

~~~powershell
& $python -B -X utf8 scripts/reference_library.py migrate --manifest $manifest
~~~

默认导出不联网、不把附件嵌入文献表。若要复查正式版本与已存原件是否相同，应由获授权的读者对原文逐项核对。
