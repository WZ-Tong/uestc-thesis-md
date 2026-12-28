# uestc-thesis-md · 电子科技大学硕士论文写作 Skill

**这是面向 AI Agent 的 Skill（技能）。** Codex 按 [SKILL.md](SKILL.md) 读取论文规范，协助审稿和改写，调用脚本把 Markdown 分章排成 Word 论文。

**[使用入口 · SKILL.md](SKILL.md)**　·　[演示源稿](assets/demo/thesis/chapters/ch01.md)　·　[复现截图](assets/demo/README.md)　·　[版本记录](CHANGELOG.md)

## Word 排版效果

两张截图取自同一页 Word 正文。20 件样品和检测数据均为虚构。

**并排分图**　正文分别引用图 1-1（a）和（b）。两幅 SVG 各有分题，共用图号和总题。

![Word 中并排的甲乙两组样品分图、独立分题和共用图题](assets/screenshots/word-panels.png)

**三线表与编号公式**　正文交叉引用表 1-1 和式（1-1）。分式可在 Word 中直接编辑，编号靠右。

![Word 中的样品分组统计表、交叉引用和右侧编号的分式](assets/screenshots/word-table-equation.png)

## 同一份分章，两种成稿

[演示稿第 1.2 节](assets/demo/thesis/chapters/ch01.md#12-合格率计算)只写一次。默认完整版保留附录指引，无附录版自动省去对应句子。

| 导出版本 | 正文片段 |
| --- | --- |
| 完整版 | 计算合格率时，空位不计入样品总数。**术语说明见附录A。** |
| 无附录版 | 计算合格率时，空位不计入样品总数。 |

同一流程还可生成文献尾注、[分章字数报告](references/chapter-stats.md)和[核验结果](references/word.md#报告和排错)。

本项目由个人维护，非电子科技大学官方发布。交给 AI 前请先脱敏，真实资料由[作者在本机填写](references/private.md)。
