# 电子科技大学研究生院原始模板

来源为[研究生院2022年1月修订的撰写规范及附件](https://gr.uestc.edu.cn/info/1074/4090.htm)。下表中的原件只调整了本地文件名。原件、校徽与文内示例的权利归各自权利人所有，不适用本项目的MIT许可证。

| 原件 | 用途 | 校验值 |
| --- | --- | --- |
| [学术学位硕士封面及扉页](uestc-master-cover.docx) | 学硕封面和中英文扉页 | [模板预设](../word/template.json) |
| [专业学位硕士封面及扉页](uestc-professional-master-cover.docx) | 专硕封面和中英文扉页，按专业设置决定是否保留领域行 | [专业学位预设](../word/professional.json) |
| [中国学生学位论文撰写规范](uestc-thesis-guidelines-zh.docx) | 查阅格式和示例，生成声明及授权页 | [模板预设](../word/template.json) |

[原件索引](metadata.json)记录校方下载链接。SHA-256以对应预设为准，避免两处维护。每次导出只需匹配的封面和共用规范。个人信息填入项目的本机档案，请勿在此编辑、另存或替换原件。

在Skill根运行 `python -B -X utf8 scripts/check_skill.py` 可离线核验三份原件。文件缺失时优先从同一版本的Git记录恢复。校方更新附件后，先核对新旧版的封面栏位、声明页和排版规则，再更新预设与回归测试。项目专用模板按[目录优先级](../../references/word.md#模板文件名与指纹)另行指定。
