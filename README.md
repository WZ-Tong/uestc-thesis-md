# uestc-thesis-md

用于电子科技大学学术学位硕士论文的 Markdown 编辑、分章装配、Word 导出和结构核验。此项目由个人维护。

把仓库内容放入名为 `uestc-thesis-md` 的技能目录。按 [SKILL.md](SKILL.md) 直接调用安装目录中的脚本。新建稿件时只从[示例工程](assets/starter/)取所需的配置、清单和示例，已有稿件沿用原工作源。

接手时先读论文根 `README.md` 顶部的「接手」。版本归档、审阅交接、逐条回应和独立复核见[论文迭代与交接](references/iterations.md)。

转换脚本使用 Python 标准库。已有 `shared/templates/` 时，新稿核对文件名和指纹后直接引用共享模板。缺少封面及声明页所需的校方 Word 模板时，请从 [电子科技大学研究生院](https://gr.uestc.edu.cn/xiazai/114/3917) 获取。模板、文件名与指纹的配置方式见 [Word 导出与核验](references/word.md)。
