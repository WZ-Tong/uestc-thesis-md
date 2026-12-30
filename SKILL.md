---
name: uestc-thesis-md
description: 辅助AI Agent构思、撰写和审读电子科技大学（UESTC）学硕、专硕论文，查询提纲、图表与字数，核验证据，将Markdown按校方格式导出Word并管理Git迭代。
---

# 电子科技大学硕士论文写作与排版

只给路径或技能名时保持只读。保护隐私与手改，局部任务不扩读。直接运行安装目录脚本，不用sed、awk或自写正则替代查询。

**构建或交付前必读[答复要求](references/agent-delivery.md#导出与答复)。回复按回执 `hidden_sections` 逐项列出未包含的内容。** 默认保留正文目录，隐藏图目录、表目录、主要符号表、缩略词表和附录。完整稿用 `--complete`。

`overview` 写导读，讲什么、从哪里讲到哪里。待办写 `plan`。

## 按任务查阅

| 任务 | 先读什么 | 主要脚本 |
| --- | --- | --- |
| 接手、查进度、改稿前 | **必读**[范围与权限](references/agent-start.md) | `status.py` |
| 查概述、图表、字数等 | [查询](references/query.md) | `query.py` |
| 提纲层级、导读、历史稿 | [导出选项](references/overview.md#选择提纲层级和导读) | `overview.py` |
| 新建、迁入 | [选模板](references/agent-start.md#确认模板) · [建稿](references/getting-started.md) · [迁移](references/migration.md) | `project.py` · `migrate_project.py` |
| 写作、审读 | **动笔前必读**[写作流程](references/agent-writing.md) · [基础风格](references/writing-style.md) · [局部检查](references/review.md) | `review.py` |
| 编号、公式 | [Markdown](references/markdown.md) | `check_sections.py` |
| 图表与素材缺口 | [图件](references/figures.md) · [留位示例](references/agent-writing.md#写稿遇到缺图缺数据或缺文献) | `check_figures.py` |
| 文献、数据 | [题录](references/library.md) · [证据](references/evidence.md) | `reference_library.py` · `check_evidence.py` |
| 个人资料、版式 | [隐私](references/private.md) · [配置](references/word-config.md) | — |
| 改稿与导出 | **必读**[预览与交付](references/agent-delivery.md) · [整稿核验](references/checks.md) | `checkpoint.py` |
| Git、同步批注 | [迭代](references/iterations.md) · [同步](references/intents.md) | `status.py` |
| 维护Skill | [更新与自检](references/maintenance.md) | `check_skill.py` |
