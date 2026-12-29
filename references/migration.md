# 从已有工程或 Markdown 正文迁入

先确认来源为受信任、已脱敏的本地副本。分章迁移会读取清单列出的全部内容，包括致谢、成果等后置章节，以及相对链接所指向的本地图件。仅在全部获准时使用。只获准处理部分章节时，请先准备范围明确的正文副本。工具不会自动判断文本、文件名和图件中的个人信息。

## 先看计划

分章工程沿用源清单指定的版式配置，不传 `--degree`。迁入单篇Markdown前，如用户未明确模板，先问一次[学位类型](word-config.md#学位类型)。预览和写入都须传入同一个 `--degree`。以下单篇示例假设作者已确认采用设有领域的专业学位模板。

在可信技能目录运行。目标的父目录须存在，目标本身须不存在，放在源工程和其他 Git 工作树之外。请使用绝对路径或不含 `..` 的相对路径。

```powershell
python -B -X utf8 scripts/migrate_project.py --source D:\work\old --dest D:\work\paper --json
python -B -X utf8 scripts/migrate_project.py --source D:\work\draft\body.md --dest D:\work\paper --degree professional-field
```

二选一。默认只读预览，先核对模板类型（JSON 中的 `degree`），再检查章数、识别的图片数、输入指纹及未映射提示。预览不创建目标，也不运行目标工程预检。核对源稿授权范围和提示后，用同一条命令追加 `--write`。

```powershell
python -B -X utf8 scripts/migrate_project.py --source D:\work\old --dest D:\work\paper --write
```

## 输入边界

- 分章工程给出根目录或其中的 `manifest.json`。须有配套清单、空白封面配置和按文件自身位置解释的链接。按清单角色将旧稿和已有 `source/` 稿归入 `source/{frontmatter,chapters,backmatter,appendices}`。同一目录内重名或路径不明时，先由作者或获准的 Agent 核对映射。
- 单篇 UTF-8 Markdown 仅接收正文，每章以独立的 `# 第一章 绪论`、`# 第2章 方法` 等一级标题开始。不推断题名、摘要、致谢、参考文献或附录的边界。混排、其他标题格式、参考式图片、非标准图表和特殊公式请逐项核对。保留原稿，经授权后另作分章映射。前置和后置保留待填项。
- 不读取 Word 文档。域、修订、批注和版面等内容需要另行核对，不能保证无损转换。
- 仅处理源根内的本地相对图片链接，单篇稿以所在目录为根。SVG、PNG、JPEG 按原字节复制到 `figures/`。重算可识别的图片和分章链接，不下载网络资源。无法映射的链接保留原文，迁移后可能失效。未引用素材保留在原处。
- 按清单将 `library/metadata.json` 等题录迁至 `references/metadata.json`。未声明文献库时保留原有题录，后续再核对引用键。附件留在原处，旧附件目录与文献记录须另行核对。图件说明若能从分章注释完整恢复则不另存副本。旧版独立说明若含独有信息则保留，迁移后按提示核对，同步配置声明的裁边表和已有 `figures/sources.json` 登记的同名 Draw.io 母版。
- 使用[精简配置](word-config.md)，按需保留列宽和章节检查。使用新工程的本机模板路径、按题名生成的 Word 文件名和含附录的源稿配置，日常导出按[默认范围](editions.md#日常构建与完整稿)隐藏五项。特殊版本按需重新配置。不会复制个人档案、本机模板、旧构建产物或仓库设置。写入时生成 [虚构示例](private.md#只取填写示例) `build/profile.example.json`，自动忽略 `/profile.json`，不创建真实档案。

## 写入后核对

`--write` 初始化独立 Git 仓库，不继承历史、自动提交、启用 Hook、联网或导出。若源根有 Git，`MIGRATION.json` 记录来源提交号和工作区变动提示，迁入的是当前磁盘内容。状态不含忽略项和子模块内部变化。报告使用相对输入路径和 SHA-256，不记录来源绝对路径、远端地址或提交者。预检完成后安装可纳入 Git 的静态 `build/index.html` 并生成本机 `index.json` 和 `data.js`，首次构建前没有版本成品。旧稿若有另存的概览、修改意见或批注，先保留原件，逐条核对后将待办写入分章 `plan` 注释或 `HANDOFF.md`。确认意见已提取后再清理旧副本。

`ok` 仅表示迁移操作完成。逐项检查 `MIGRATION.json` 的 `notices`、`preflight.errors`、`preflight.warnings` 和 `preflight.issues`，在新工程补齐题名、摘要、图表、题录与授权模板。核对脱敏范围后再决定是否提交。若写入中断，保留原稿与已写文件供核对，再选新的空路径重试。
