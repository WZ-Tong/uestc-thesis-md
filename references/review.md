# 写后审读

`scripts/review.py` 把写完一章后常做的检查汇总到一个只读命令。它按物理行定位，不改稿、不装配、不生成报告文件，也不启动 Word、联网或调用其他 Agent。请先确认所选文件已获授权、可供审读。

## 选范围

在技能安装目录使用 Python 3.10 或更高版本。以下示例使用公开的[起步清单](../assets/starter/manifest.json)。

~~~powershell
python -B -X utf8 scripts/review.py --manifest assets/starter/manifest.json --chapter 1
python -B -X utf8 scripts/review.py --manifest assets/starter/manifest.json --chapter 1 --chapter A --json
python -B -X utf8 scripts/review.py --manifest assets/starter/manifest.json
python -B -X utf8 scripts/review.py --manifest assets/starter/manifest.json --project --strict
python -B -X utf8 scripts/review.py --source assets/demo/thesis/chapters/ch02.md
~~~

| 输入 | 读取与检查范围 |
| --- | --- |
| `--manifest` | 只读取清单和其中的正文章节。不会打开配置、前置、附录、致谢、成果、文献、模板或图件。 |
| 加 `--chapter 2` 或 `--chapter A` | 以清单顺序分别为正文和附录编号，1 为第一章，A 为第一份附录。可重复指定。只打开所选分章，其他分章缺失不影响本次读取。 |
| 加 `--project` | **只用于已授权且整套脱敏的工程。** 直接运行[项目检查](checks.md)，会读取配置、前后置材料（含致谢和成果）、正文、附录、参考文献，并核对链接、图件、模板等。另对正文和附录执行行文巡检。不能与选章合用。 |
| `--source` | 读取明确指定的一个 Markdown **全文**。单章直接检查。单篇合稿按“第…章”“附录 A”等一级标题选出正文和附录做行文巡检，即使只输出这些部分，打开时仍会读入前后置材料。只获准读一章时请给出单章文件。 |

清单必须显式传入，不自动发现工程或个人档案。分章地址相对清单，不接受越界、目录联接、软链接或多重硬链接源稿。局部检查不会读其他章补齐跨章引用，未发现问题也不能推断整稿已通过。脚本检查源稿中现有内容，含标为附录专用的句子，分版引用另由整稿预检核对。

## 读结果

- **错误**包括源稿不可读、章号或小节层级异常、概述或计划标记损坏、公式语法错误。整稿模式同时报告项目检查的错误。
- **警告**包括只有标题的空节、空图位及待填文字。起步稿故意留有示例占位。
- **建议**用于定位可复查的文字。默认提示普通正文不足 120 个汉字的末级小节。带下级标题的父节和“小结”不作短节处理。可用 `--min-han 80` 改阈值或用 `--min-han 0` 关闭。短节可能依靠图表说明问题，保留与否由作者判断。
- 有多个小节却未识别出小结标题时，检查末节是否已收束论点。对不少于 30 个非空白字符的重复普通段落，回指首次出现的文件和行号。行内代码、代码块、公式内容及编辑注释不作为审读文字。公式格式单独检查。
- 核对编务痕迹、待查来源和强结论。脚本用词语与同段线索筛选，可能漏掉未标记的断言，也可能将已有相邻证据的内容列为建议。保留待核事实，回到原始材料核对。题录真实性、数据可靠性、学术贡献和论证是否充分仍需人工判断。

`--json` 在标准输出返回范围 `scope`、行文巡检文件 `files`、已执行 `performed`、未执行 `skipped`、需人工复核 `manual` 及诊断 `issues`。每条诊断含 `level`、`code`、`file`、从 1 开始的 `line` 和 `message`。重复段另有 `related`。诊断不摘录正文，文件名和文献键仍需在对外分享前检查。

存在错误时返回 1。加 `--strict` 后警告也返回 1，建议不影响退出码。参数冲突返回 2。其余返回 0。返回值只代表脚本的检查结果，不能标作独立审阅通过。
