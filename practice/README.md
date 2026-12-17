# 费曼练习

[项目首页](../README.md) · [Web 接口](../WEB_README.md) · [离线问答评估](../evaluation/README.md)

用户选定章节和主题，AI 扮演学生提问。用户用自己的话解释，系统依据**出题时的资料**给出反馈。练习使用 SQL 精确选题和模型 SDK，不经过问答 Agent 的 `search` 工具。

## 从选题到评价

| 阶段 | 实现 | 关键约束 |
| --- | --- | --- |
| 选题 | [get_knowledge.py](get_knowledge.py) | 先列课程章节和主题，再按课程、章节、主题查询 `feynman_knowledge`。需要先完成[入库](../README.md#首次安装)。 |
| 出题 | [practice.py](practice.py) | `feynman()` 使用所选资料生成学生问题。服务端保留题目与知识快照，答题前不向学生展示参考资料。 |
| 恢复 | [web_state.py](../web_state.py) | 按账号保存最近一题。刷新页面后通过 `GET /api/practice/current` 恢复。 |
| 评价 | [judge.py](judge.py) | `judge_answer()` 读取原题、当时的资料和本次解释，返回结构化评价。 |

## 为什么评价时还要核对 exercise_id？

用户可能打开两个页面，出题后又在另一页换题。`POST /api/practice/{exercise_id}/judge` 会核对当前账号的最新练习，题目过期或不匹配时返回 409。此时重新加载当前练习，避免将旧解释交给新题评分。

[PracticeWithRecord](../monitoring/practice_record.py) 负责快照与监控。在同一进程中可先 `ask(section, topic)` 再 `judge(user_answer)`。Web 分两次请求处理，第二次创建包装对象后用 `restore()` 还原出题时的 `snapshot()`，不重新按主题查库。

## 怎样读评价

`score` 可取 `good`、`partial`、`bad` 或 `unjudgeable`。结合 `reasoning`、`missing_points`、`errors` 和 `suggestion` 查看本次解释。材料不足与解释错误应分别记录，网络或结构化输出失败也应单独排查。

出题和评价共享练习的 `session_id`，在 `conversations` 中分别标为 `student_question` 和 `explanation_judge`。评价反馈关联后者。当前问答时间线只查询 `qa_answer`。监控脱敏不覆盖服务端保存的练习快照。

从仓库根目录运行 `uv run python -X utf8 -m unittest tests.test_practice_topic -v` 检查选题逻辑。换题、刷新恢复和账号隔离见[集成测试](../tests/README.md)。
