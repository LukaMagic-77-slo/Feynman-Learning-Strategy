# 概率论知识库

[项目首页](../README.md) · [离线评估](../evaluation/README.md) · [练习选题](../practice/README.md)

[knowledge.json](knowledge.json) 是人工维护的知识源。当前共 **99 条、8 章**，保留了首版 40 条记录的 ID。内容包括随机事件与概率、离散与连续随机变量、多维随机变量、数字特征与生成函数、概率不等式与极限定理、随机过程和基础概率理论。

## 修改一条知识后

从仓库根目录运行。校验只读本地 JSON，入库和搜索需要配置好 PostgreSQL 与嵌入模型。

```powershell
uv run python -X utf8 vector.py validate
uv run python -X utf8 vector.py ingest
uv run python -X utf8 vector.py search "指数分布为什么具有无记忆性？"
```

1. [data_ingest.py](../data_ingest.py) 检查字段、内容与 ID。[vector.py](../vector.py) 将课程、章节、主题、正文和关键词合并编码。
2. 入库按知识点 ID 新增或更新 `feynman_knowledge`。从 JSON 删除条目不会自动删除数据库旧行。现有库会检查嵌入模型名和维度。
3. 问答工具按课程过滤并用余弦距离排序，默认取前 5 条。练习按课程、章节、主题精确筛选。两条路径都读取数据库，直接修改 JSON 后需重新入库。

## 六个字段

每条记录是一个 JSON 对象。除关键词外，其他字段使用字符串。

| 字段 | 用途 |
| --- | --- |
| `课程`、`章节`、`主题` | 课程过滤、练习菜单和资料选择 |
| `知识点内容` | 定义、条件、公式、例题或易错点 |
| `关键词` | 字符串列表，参与文本编码 |
| `知识点id` | 稳定且唯一的标识，连接检索返回、监控记录和评测题 |

保留已有 ID，避免打断历史引用。新增资料需注明可核查来源，确认有权使用，补充独立题目并抽查问答和练习。扩展课程时同时检查过滤条件、提示词与前端范围说明。

## 评测文件

- [ground_truth.csv](ground_truth.csv) 包含 `question` 和目标 `id`，当前 200 题覆盖 40 个知识点。新增知识不会自动加入题集。
- [aqa_answers.csv](aqa_answers.csv) 和 [aqa_judge_results.csv](aqa_judge_results.csv) 是早期 RAG 的开发样本。
- 带 `_langchain` 的结果由[评估脚本](../evaluation/README.md)生成。切换版本前保留原题集和结果。失败诊断可能含敏感信息，提交前逐项检查。

## 数学约定与来源

正态分布 N(μ, σ²) 的第二个参数为方差，指数分布 Exp(λ) 使用率参数，尺度为 1/λ。Φ 表示标准正态分布函数。近似结果应标明“约”或 ≈。注意区分概率与密度，连续的分布函数未必存在密度。

下表保留教材原章节编号，便于核对公式和适用条件。项目中的条件截断、平方变换和归一化例题由定义与标准公式推导。

| 主题 | 核对来源 |
| --- | --- |
| 密度、分布函数和面积 | [Penn State STAT 414 第 14 课](https://online.stat.psu.edu/stat414/Lesson14) · [OpenStax 5.1](https://openstax.org/books/introductory-statistics-2e/pages/5-1-continuous-probability-functions) |
| 均匀分布 | [OpenStax 5.2](https://openstax.org/books/introductory-statistics-2e/pages/5-2-the-uniform-distribution) · [Penn State 第 14 课](https://online.stat.psu.edu/stat414/Lesson14) |
| 正态分布 | [Penn State 第 16 课](https://online.stat.psu.edu/stat414/Lesson16) · [OpenStax 6.1](https://openstax.org/books/introductory-statistics-2e/pages/6-1-the-standard-normal-distribution) |
| 指数分布 | [OpenStax 5.3](https://openstax.org/books/introductory-statistics-2e/pages/5-3-the-exponential-distribution) · [Penn State 第 15 课](https://online.stat.psu.edu/stat414/Lesson15) |
| 无记忆性与泊松过程 | [UC Berkeley Probability for Data Science 15.4](https://textbook.prob140.org/notebooks-md/15_04_Exponential_Distribution.html) |
