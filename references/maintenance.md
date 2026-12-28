# 技能包发布检查

在技能仓库根目录运行以下任一命令。使用 Python 3.10 或更高版本和标准库，结果写到终端。无需 Word、模板或网络。

~~~sh
python -B -X utf8 scripts/check_skill.py
python -B -X utf8 scripts/check_skill.py --json
~~~

仅检查技能包根目录的文件、`agents/`、`scripts/`、`references/` 以及 `assets/` 的顶层文件和 `starter/`、`demo/`、`screenshots/` 三个子目录。不要把真实稿件、个人资料或本机导出放入技能目录。论文源稿预检见[稿件检查](checks.md)。

- 核对 Markdown 相对链接的路径、大小写和常用标题锚点，跳过代码示例、注释和外部网址。按文档所在目录解析路径，不跟随文件系统链接。
- 检查 `assets/screenshots/` 中 PNG 的尺寸、区块和 CRC，确保每张图都嵌入首页。只提供下载链接不算展示。
- 提示个人档案、模板和成品等不应分发的文件，扫描公开文档、Python 脚本（含示例准备脚本）、YAML、JSON、SVG 和 HTML 中的用户目录与部分凭据特征，核对起步稿的封面字段是否留空。诊断不回显原文。发布前仍需人工检查截图、示例身份信息和引用授权。

退出码 `0` 表示通过，`1` 表示发现问题，`2` 表示参数错误。JSON 含 `ok`、`stats` 和 `errors`，每个问题列出相对路径 `file`、行号 `line`、类型 `code` 和建议 `message`。文件级问题用第 1 行。检查器不实现完整的 GitHub Markdown 渲染，也不识别截图内文字。

## 回归测试

第一条只用临时样例测试发布检查，第二条独立运行全部可发现的单元测试。两者都不需要实际论文项目。依赖作者模板和装配稿的 [Word 专项核验](word.md) 单独执行。

~~~sh
python -B -X utf8 scripts/test_check_skill.py
python -B -X utf8 -m unittest discover -s scripts -p "test_*.py"
~~~
