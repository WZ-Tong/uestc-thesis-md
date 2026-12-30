---
name: uestc-thesis-md
description: 辅助AI Agent构思、撰写和审读电子科技大学（UESTC）学硕、专硕论文，查询提纲、图表与字数，核验证据，将Markdown按校方格式导出Word并管理Git迭代。
---

# 电子科技大学硕士论文写作与排版

按任务选读。只给路径或技能名时保持只读。保护私人资料和用户手改，局部任务不扩读。直接运行安装目录的脚本，不用sed、awk或自写正则替代结构化查询。

## 按任务查阅

| 任务 | 先读什么 | 主要脚本 |
| --- | --- | --- |
| 接手、查进度、改稿前 | **必读**[工作根、权限与批注](references/agent-start.md) | `status.py` |
| 查概述、目录、图表、字数、引用、待补 | [查询范围与参数](references/query.md) | `query.py` |
| 生成最新提纲、查历史稿 | [概述快照](references/overview.md) | `overview.py` |
| 新建、迁入 | [选模板](references/agent-start.md#确认模板) · [建稿](references/getting-started.md) · [迁移](references/migration.md) | `project.py` · `migrate_project.py` |
| 构思、改稿、审读 | **动笔前必读**[写作流程](references/agent-writing.md) · [基础风格](references/writing-style.md) · [局部检查](references/review.md) | `review.py` |
| 标题、编号、公式 | [Markdown与交叉引用](references/markdown.md) | `check_sections.py` |
| 插图、图表、素材缺口 | [图件](references/figures.md) · [留位示例](references/agent-writing.md#写稿遇到缺图缺数据或缺文献) | `check_figures.py` |
| 文献、数据 | [题录](references/library.md) · [证据](references/evidence.md) | `reference_library.py` · `check_evidence.py` |
| 个人资料、版式 | [隐私](references/private.md) · [配置](references/word-config.md) | — |
| 改稿后、导出前 | **必读**[预览与交付](references/agent-delivery.md) · [整稿核验](references/checks.md) | `checkpoint.py` |
| Git、同步批注 | [迭代](references/iterations.md) · [同步](references/intents.md) | `status.py` |
| 维护Skill | [更新与自检](references/maintenance.md) | `check_skill.py` |
