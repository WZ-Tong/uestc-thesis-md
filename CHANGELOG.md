# 24.0.0 日常导出与封面填写

- 实质改稿后按[磁盘预览](references/iterations.md#工作稿预览)构建，模板可由技能本机统一提供。
- 写作入口提供[占位检查](references/checks.md#写稿时检查占位)。统计树增加图表、待绘、编号公式、引文、待补行和概述状态。

- 日常构建与作者默认导出保留正文目录，隐藏图目录、表目录、主要符号表、缩略词表和附录。交付时说明实际范围。按提交加 `--complete` 可另存完整稿。
- 英文专业改填 `discipline_en`，由模板宽度决定是否分行。旧档案按[填写说明](references/private.md#2-填写题名和封面)合并两行。中英文相关项相邻，导师中文姓名与职称保留独立字段。
- 工作稿提纲和概述继续覆盖完整结构。[默认稿与完整稿](references/editions.md#日常构建与完整稿)分别保留成品、统计与回执。

# 23.0.0 学院名称与工作稿概述

- 查最新概述或论文目录时，先用 [overview.py --build](references/overview.md#先构建再阅读) 生成或复用工作稿提纲与结构化概述，无需导出 Word。
- 学院中文名和英文名分别使用 `cover.college_zh`、`cover.college_en`。大学校名由校方模板提供。
- 已有档案需将 `cover.school` 改名为 `cover.college_zh`，将 `cover.school_en` 改名为 `cover.college_en`。只改键名，保留学院名称。详见[填写说明](references/private.md#2-填写题名和封面)。
- 普通构建沿用公开题名，个人导出使用所选档案的中英文题名。

# 22.1.0 自动列宽、作者示例与分主题写作指导

- 默认自动分配列宽，优先保留数字和单位的完整性，尝试让短表保持在同页。可只给例外表格指定权重。章节检查也只按需启用。
- 新建项目和初始化档案使用[虚构填写示例](assets/profile.example.json)。作者检查和导出会提示替换残留示例。普通构建继续使用公开题名和空白封面。
- [写作入口](references/writing-style.md)按任务引导阅读。区分可以核验的规范、工作习惯和写法示例。

# 22.0.0 按用途拆分 Word 配置

- 校方版式、样式、分节编号、模板定义、工具路径和测试数据随技能分开维护。项目选择预设，只写本稿需要的差异。
- 表格列宽和必备章节检查分别保存为可选输入。个人资料仍由作者单独保存。详见[修改论文版式](references/word-config.md)。
- 新建与迁入使用精简格式。读取本稿配置时使用 `word_config.load`，不直接假定根文件包含全部字段。提交构建核对项目输入与预设。

# 21.8.0 作者资料与 Git 检查

- 新建和迁移工程时，按公开配置生成被忽略的 `build/profile.example.json`，不创建会影响用户级回退的空白 `profile.json`。
- 接手和检查时核对项目档案的 Git 忽略、跟踪与暂存情况。整稿检查提醒公开封面配置中的非空字段，报告不列出这些值。
- 参阅[作者填写说明](references/private.md)了解个人档案、受跟踪的致谢与科研成果分章，以及各自的使用范围。

# 21.7.0 统一查看器与写作指导

- 工程 Git 管理唯一的 `build/index.html`。通过版本和内容选择器查看本机数据。查询参数可定位具体提交和内容。新交付不再逐版生成网页。
- 初始化和迁移安装静态入口。核对时报告缺失或差异，显式授权后再恢复。索引、离线数据与文档留在本机。
- 增加[基础写作指导](references/writing-style.md)。首次动笔先确认作者已有的要求和写作 Skill，已确认的偏好沿用。

# 21.6.0 精简源稿与构建目录

- 概述和计划在分章与清单中维护。初始化、迁移、索引与自动构建不再创建独立工作概览和批注基线。旧稿如有人工批注，先核对并转入分章或交接记录。
- 在本机 `build/index.html` 查阅按提交生成的成品、提纲、概述和计划。工具读取同级 `index.json`。
- `status.py` 同时提示 Git 改动与本机交付差异。用 `build_changes.py` 按需对比提纲、笔记或另存手改副本。
- 作者可单独生成空白的 `profile.example.json`。作者导出先用项目资料，再尝试用户级资料。普通编译不加载个人信息。

# 21.5.0 按需节选与简短版本号

- 从已核验的完整版 Word 按需生成独立阅读稿。根清单可保存常用范围，默认编译不变。版本首页与版本数据同时列出完整稿和节选。
- 通过提交与交接页记录进度。标签改用可选的简短版本号，仅在用户明确要求或同意后创建。

# 21.4.0 可编辑概览与版本查阅

- 初次建稿提供 `build/index.html` 与 `index.json`。各提交的 `chapters.html` 和 `chapters.json` 共享分章字数数据，`notes.md` 和 `notes.json` 包含概述与计划。
- 用[本机概览](references/overview.md)收集用户批注。保留手工修改，按需提取可提交的意见差量。接手时先检查手改状态，改完正文后同步更新概述与计划。

# 21.3.0 由源稿生成提纲和图件说明

- 按提交保留[逐节提纲](references/overview.md#按提交保存提纲)和[图件说明](references/figures.md)供查阅。图件说明可由相邻素材注释还原时，新建和迁移无需再存一份索引。

# 21.2.0 旧稿迁移与待核文献

- 提供[已有分章或 Markdown 正文迁移](references/migration.md)，先预览，再写入新工程。普通建稿在交接页保留本机启停说明。
- [待核文献](references/library.md#暂时无法核实的来源)进入诊断和尾注，保留稳定引用键。拼写错误仍须更正。
- 仅在 Harness 直接给出相邻消息间隔且满足更新条件时，按[接手说明](references/maintenance.md#本机技能更新)尝试更新技能。

# 21.1.0 本机自动构建

- 使用 Harness 安装的独立技能，构建回执保留工具版本和脚本指纹。论文工程无需内置技能。
- 新增可选的[提交后构建](references/iterations.md#本机自动构建)。初始化和现有项目都默认关闭。接手检查只报告本机状态。

# 21.0.0 稿件目录与版本追溯

- 新建稿默认保留附录，按中文题名命名 Word，支持[指定交付文件名](references/editions.md#输出路径)。演示稿仅在明确要求时增加第二版。
- 分离导航与交接记录，忽略规则只针对工程使用的私有资料和生成物。结构检查和状态报告区分[迁入基线、审阅稿和收轮标签](references/iterations.md#用提交记录一轮)。
- [新建工程](references/getting-started.md#工作目录)集中管理正文、图件、文献与编译依赖。支持文献原件批量改名和图件追溯核验。
- 每次提交配套[可读诊断和查阅索引](references/iterations.md#如何查阅历次交付)，对照字数与待核项。

# 20.1.0 对话入口、文献库和印前筛查

- 在[对话入口](references/intents.md)区分状态、编译、只读预览和落实修改意见。新增本地状态检查，按上游缓存报告差异，提示提交供审阅。
- 以[文献库](references/library.md)维护来源、稳定引用键和附件指纹。按首引生成尾注，成品只包含实际引用的条目。
- 为[印前筛查](references/figures.md#印前筛查)保存实际图幅、裁边与图件指纹。电子版和彩色打印优先保留原件，黑白输出另查灰度、细线和可见边距。

# 20.0.0 用 Git 保存工作源，按提交编译论文

- [新建分章工程](references/getting-started.md#首次建稿)自动创建或复用独立空 Git 仓库，分章和图件移到根目录。移除按轮复制工程、`--mode` 与根据上层目录名推断档案位置的逻辑。已发布的旧稿沿用当时的技能版本。
- [自动编号](references/markdown.md#自动编号)按章序和出现位置解析图、表、公式、分图引用与列宽配置。提供只读预览和显式迁移命令。章标题及文字中的节号仍需人工核对。
- [按提交编译](references/iterations.md#每次提交的成品)从 HEAD 构建含附录版和统计，保留本地可查阅成品。明确普通提交和验收标签的时机，补充双语摘要中对比较条件的审读。

# 19.3.1 只给论文根路径即可接手

- 增加[跨工具的最短示例](references/getting-started.md)，说明如何从总导航定位当前工作根，按[下一步只读核对](references/iterations.md#从哪里接手)并说明缺失依据。仅更新说明。

# 19.3.0 用 Git 标签标记整轮验收

- 区分[小迭代与整轮](references/iterations.md#用提交记录一轮)。Git 模式用普通提交记录小迭代，验收提交用唯一且不可移动的 `thesis-turn-1`、`thesis-turn-2` 等标签标记，下一轮沿用原路径。目录模式仍按轮留存。
- [`project.py inspect`](references/getting-started.md#辨认已有工程) 只从当前第一父链的本地标签查找最近收轮，`last_turn` 包含轮号、标签名和提交号。提交尾注不再用作轮次依据。

# 19.2.0 按目录或 Git 提交管理论文轮次

- 新增 [`project.py init`](references/getting-started.md#首次建稿)，为普通空目录或独立空 Git 仓库准备分章工程、接手说明与模板目录。[`inspect`](references/getting-started.md#辨认已有工程) 只读辨认已有结构，不迁移旧稿。
- 说明[轮内多次修订与收轮](references/iterations.md#用提交记录一轮)。Git 模式通过收轮提交的 `Thesis-Turn` 尾注找回历史。建稿和检查均不自动提交或推送。
- 明确[工作源、试导出与冻结依据](references/iterations.md#跨稿共享与归档)，保留实际交付件的核验结果和存档位置，个人资料与 Word 不进入公开仓库。

# 19.1.2 项目续作与收轮

- 在[技能入口](SKILL.md#接续已有论文先读什么)说明项目续作的阅读顺序。单章或片段任务仍按授权范围处理。
- [轮内记录](references/iterations.md#一轮怎么做)保留每次小迭代的结果与当时建议，当前建议只维护一处。[收轮清单](references/iterations.md#何时收轮)区分冻结稿件和结束一轮，说明未决项去向与入口切换，另补[导出重试](references/iterations.md#文件放在哪里)指引。仅更新文档。

# 19.1.1 使用与核验说明

- 重排入门导读。先按[获准读取范围](references/review.md#选范围)选择命令，再用起步稿演示如何定位诊断，区分指定分章与[概览筛选](references/overview.md)。
- 核对[安装与模板获取](references/getting-started.md)、[演示](assets/demo/README.md)、[单篇](references/word.md)与[分版](references/editions.md)的命令和复核范围。
- 补充[新旧稿并存时的交接示例](references/iterations.md)和[发布前核查](references/maintenance.md#发布前复核)说明。本次仅更新文档。

# 19.1.0 写后自检与技能维护

- [写后自检](references/review.md)支持指定章节、单篇或脱敏整稿。当前会话直接核对脚本提示，回读行文和结论依据。仅在明确委托时安排[独立评审](references/iterations.md#审阅交接与回应)。
- [技能自检](references/maintenance.md)核对公开分发文件的链接、锚点、截图和潜在隐私风险，无需论文工程。

# 19.0.1 排版示例与目录修复

- [公开示例](assets/demo/README.md)补全封面、双语摘要、单图、分图、三线表、公式、脚注、尾注与附录，配有 [Word 实际排版截图](README.md)和复现步骤。
- [分章统计](references/chapter-stats.md)网页以可读名称展示版别，保留清单中的版本标识。
- [Word 目录](references/word.md)一级条目改为齐左，下级仍使用悬挂缩进。实测刷新目录后，“致谢”等短标题的页码与其他条目右对齐。
- 导入已刷新目录的 Word 副本时，按段落与样式实际生效的间距核对版式。Word 另存时省略相同的段距设置不再导致页码导入失败。

# 19.0.0 分章目录与统一输入规范

- [起步与演示工程](references/getting-started.md#工作目录)分开存放前置、正文、附录、后置和主题图件。同一稿的不同版本共用一套输入。[跨稿归档](references/iterations.md#跨稿共享与归档)保留交付 Word 与原始证据，无需用新版复建旧稿。
- [图片](references/figures.md)和普通文件链接一律相对分章，装配时重定位。待绘图使用空地址的 Markdown 图片。模板直接配置实际目录。按合稿解释分章链接的模式、引用块式图位及模板联接均不再支持。
- 装配、预览、Word 生成和对应的只读核对统一执行[公式检查](references/checks.md#公式诊断)。

# 18.4.0 单一作者档案与分章填写

- [作者导出](references/private.md)只用一份 `profile.json` 保存题名和封面。依次查找迭代根和用户目录，两处均缺失时输出占位稿，已选档案无效时停止。初始化按 `--scope project` 或 `--scope user` 选择位置。
- 致谢、科研成果回到清单指定的 Markdown 分章，普通导出也会带入。分享、提交和交给 Agent 处理前请先脱敏。
- [快速开始](references/getting-started.md)介绍 Codex Skill 安装、对话用法与终端命令的区别。

# 18.3.1 本机填写与隐私提示

- [技能入口](SKILL.md)按任务指向相应指南，单篇命令移入 [Word 导出](references/word.md#单篇稿件)。
- [本机填写指南](references/private.md)列明中英文题名、封面各项和私有导出位置，补充文档属性检查。私有检查按公开字段名提示缺项，避免遗漏未在清单中声明的后置材料。

# 18.3.0 默认完整版与按需统计

- **默认行为变化**　[版本选择](references/editions.md)按清单中唯一的 `include_appendices: true` 确定完整版。需要全部版本时显式传 `--all-editions`，也可重复传 `--edition`。清单须声明版本表。
- [导出与字数统计](references/chapter-stats.md)支持仅统计、仅装配或与 Word 一起生成统计报告。除交互网页和 JSON 外，按需输出 CSV 和 Markdown。
- [本机私有导出](references/private.md)只保留所选 Word，并在独立私有输出目录使用配置中的相对文件路径。

# 18.2.0 分章字数报告与公式检查

- [分章统计](references/chapter-stats.md)直接读取 Markdown，按层级比较各版的直属和累计汉字数、段数与差值。默认输出 JSON，可在新目录同时生成离线交互网页和 `chapters.json`。
- 新稿装配、预览同步和 Word 生成自动检查[行内关系与独立公式](references/markdown.md#表格及公式)。旧稿只读核对沿用原有兼容行为。

# 18.1.0 分章概览、项目检查与本机私有导出

- [分章概览](references/overview.md)支持按章节或关键词定位原文。分章源中的 `overview` 和 `plan` 注释在装配时移除，同步文献预览时保留。
- [项目检查](references/checks.md)只读检查分章、引文、图表、标记和本地路径。支持 JSON 输出及严格模式。
- [私有导出](references/private.md)由作者在本机合入题名、封面字段、致谢与成果，将成品写入独立私有目录。
- 新工程采用[两个简短的模板文件名](references/word.md#模板文件名与指纹)，文件指纹保持不变。旧工程沿用原配置。
- 新增[可复现的 Word 排版示例](assets/demo/README.md)，补充[版本归档与审阅交接](references/iterations.md)说明。

# 18.0.1 离线公式核验修订

在上一份可复建版本的基础上，仅调整 `scripts/audit_word.py` 的数学文本核验。保留全部原有文档、示例、构建代码与其他核验。新增版本标识、本记录及 `scripts/test_math_audit.py`。本包不含论文原稿、模板、成品或私人素材。

- 转义的 `\{` 与 `\}` 是需要核对的可见集合括号。普通分组括号和上下标控制字符不计作可见文字。
- 识别 `\ge`、`\geq` 及转换器支持的其他命名符号、转义标点、分段表达式和间距命令。未知命令会报错。正文中的 Office Math 保持原来的生成方式。
- 核验根据源公式独立取得应有的符号与操作数次序，和文档的数学文本比较。它不能判断数学结论、分式布局、分页或实际字形。

在工具根目录使用 Python 3.10 及以上版本运行测试。各项仅依赖标准库。

~~~powershell
python -B -X utf8 -m unittest discover -s scripts -p "test_*.py" -v
~~~

若更新已发布项目的核验环境，先保留原工具指纹和项目输入。原件的复核沿用其原工具。修订版在新的工作副本中使用。
