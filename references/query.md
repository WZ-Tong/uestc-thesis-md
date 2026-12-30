# 查询工作稿

**先确定范围。** `query.py` 读取全部公开正文，筛选只限制输出。仅获准读一章时用[局部审读](review.md#选范围)，仅限片段时直接读指定片段。默认排除附录及附录专用文字，获准且需要时才加 `--complete`。不读取作者档案、致谢、成果或参考文献全文。前后置名称和概述来自清单。

“最新”指已保存的工作稿，含未提交修改。允许写入时，查最新提纲或概述先[生成概述快照](overview.md#先构建再阅读)，按回执读结果。指定历史版本时查[对应快照](overview.md#查阅已构建的版本)。失败时说明缺口，不以旧稿代替。

## 查询速查表

在[安装目录](agent-start.md#运行设置)执行 `python -B -X utf8 scripts/query.py --root "<根>"`，将 `<根>` 换成含 `manifest.json` 的工作目录，命令末尾追加下表任一组参数。输出JSON，不写文件，不调用Word，不查网络。

| 用户意图 | 查询参数 |
| --- | --- |
| 概述与计划、两级目录 | `overview`、`outline --depth 2` |
| 定位章节、各章字数与图表数 | `section 2.1`、`stats --depth 1` |
| 列图、查文件与引用、列某章表格 | `figures --brief`、`figures --id 2-1`、`tables --section 2` |
| 编号公式、引文、缺图与待补 | `equations`、`citations`、`pending` |

省略 `--id` 和 `--section` 时列出该模式全部对象。先用脚本定位，再按行号读对应版本的原文。不要用sed、awk、rg或正则代替清单装配、编号解析和统计。

## 先定位再精读

在安装目录试读[虚构起步稿](../assets/starter/manifest.json)。换稿时把 `$root` 改为实际路径。

~~~powershell
$root = 'assets/starter'
python -B -X utf8 scripts/query.py --root $root section 1.1
python -B -X utf8 scripts/query.py --root $root figures --section 1 --brief
python -B -X utf8 scripts/query.py --root $root figures --id '图{样品的观察方向}'
python -B -X utf8 scripts/query.py --root $root stats --depth 1
python -B -X utf8 scripts/query.py --root $root pending
~~~

起步稿的图1-2为一组两幅待绘图，正文同一行有两次引用。图组只占一个编号。查指定编号用 `--id 1-2`，跨版本跟踪宜用稳定键。不同章同名时优先给编号。

- `overview` 返回概述与计划，`outline` 只列标题和位置，`section 1.1` 定位本节和下级。按 `source` 和从1开始、含两端的 `start/end` 回看原文。计划不代表已经完成。需要目录中的概述时选 `overview`。
- `stats` 中 `direct` 为直属，`total` 含下级。按[统计口径](chapter-stats.md#计数口径)解读。全稿正文汉字数只加 `kind=chapter` 且 `level=1` 的 `total.prose_han`。去重文献数不可跨章直接相加。
- `figures`、`tables`、`equations` 返回题注或公式、编号、键、源行、引用次数。按定义所在节筛选，引用位置仍覆盖所选版本全部公开章节。大稿先用 `--brief` 列出编号、题名、位置、引用次数和图片状态，再用 `--id` 细查。图件含分题、相对地址及可用的素材说明。引用按文本出现次数统计，排除自身定义、代码、编辑注释和预览文献。需要核对导出域时另查[Word核验](word.md)。
- `citations` 按正文顺序列出引文键及所在行，不推断文献真实性或最终尾注号。按键去重可统计所选范围的不同文献数。
- `pending` 列出待补行、空图位和明确缺失的图件。仅检查 `figures/` 下图片及图表数据文件的路径状态。空地址为 `pending`，本地存在为 `present`，找不到为 `missing`，其他路径或无法安全判断为 `unchecked`。未核实项单独查 `figures`。文件存在不能证明内容正确。检查素材出处、尺寸或印前问题见[图件检查](figures.md)。

## 范围与失败处理

只读查询不改变导出的提纲。要指定导出的标题级别或关闭标题下的导读，见[提纲导出选项](overview.md#选择提纲层级和导读)。

分章查询中，`--section` 选子树，`--depth` 为绝对标题层级。单篇稿不套用分章查询。

成功时看 `scope`、`hidden_sections`、`count` 和 `items`。命令出错先查退出码及标准错误，核对清单、参数和标识。没有匹配的清单项与脚本执行失败应分开说明。
