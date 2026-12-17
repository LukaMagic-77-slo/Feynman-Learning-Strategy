# 从一次点踩查回问答

[项目首页](../README.md) · [问答执行过程](../agent/README.md) · [聊天历史](HISTORY_README.md) · [排障练习](../tests/README.md)

## 先看一条时间线

在仓库根目录运行。没有真实反馈时，可先用本地模拟工单，输入 `trace`、`evidence`，最后用 `q` 退出。

```powershell
uv run python -X utf8 -m tests.trace_lab --feedback
```

已有记录时，用下面任一条命令。将示例账号 UUID 和目标 ID 替换为同一账号的实际值。第一条从反馈定位被评价的回答，第二条适合查没有最终回答的超时请求。

```powershell
uv run python -X utf8 -m monitoring.trace_view --owner-id 11111111-1111-4111-8111-111111111111 --feedback-id 12
uv run python -X utf8 -m monitoring.trace_view --owner-id 11111111-1111-4111-8111-111111111111 --session-id 22222222-2222-4222-8222-222222222222
```

命令使用 `DATABASE_URL` 直接读库。`--owner-id` 是过滤条件，使用者需有相应数据访问权限。默认隐藏提问、查询词和回答，可信终端可加 `--show-content` 展示保存的文本。完整 Prompt 和工具参数不会打印。

## 为什么要查两次

假设用户点踩了模型记录 #102。只查 #102 可以读到最终答案。要知道这条答案用了什么资料，还要找回同一轮更早的事件。

```text
feedback.id = 12
  └─ feedback.conversation_id = 102
       └─ conversations.id = 102 → owner_id + session_id
            ├─ 模型 #101    要求检索
            ├─ 工具 call1   search 返回 k2、k1
            └─ 模型 #102    生成被评价的回答
```

[trace_query.py](trace_query.py) 先核对反馈来源、账号与 `qa_answer` 用途，再按账号和轮次从两张表读事件。[trace_view.py](trace_view.py) 合并展示。按 `session_id` 查时不附带反馈。相同聊天的上一轮有自己的 `session_id`。

| 字段 | 可以回答的问题 |
| --- | --- |
| `feedback.id` | 哪一次反馈？同一记录、来源和用户改票时更新原行。 |
| `conversations.id` | 被评价的是哪次模型调用？Web 返回的 `record_id` 指向最终回答记录。 |
| `owner_id` + `session_id` | 属于谁的哪一轮问答？ |
| `tool_call_id` | 哪条工具消息对应这次请求？在同一轮中核对。 |
| `chat_id` | 哪些问答属于同一段[聊天](HISTORY_README.md)？ |

## 如何判断哪一步出了问题

1. **看查询词。** 对照用户原问和必要历史，检查检索目标有没有遗漏。没有工具事件时，也要确认写入是否成功、该轮是否发生在工具监控上线前。
2. **看工具状态和返回 ID。** `success` 且 `result_ids=[]` 表示执行成功、没有命中。`timeout` 或 `error` 时通常为 SQL `NULL`，没有记录可用结果。
3. **看模型实际收到的材料。** 工具记录只保存结果 ID。排障练习中的 `evidence` 读取末次模型输入快照里的工具消息。若调用中断，没有后续模型快照，就无法由该快照证明模型收到了资料。
4. **核对最终回答。** 检索命中并不保证模型正确应用了公式或覆盖了所有问题。工具成功率、Token 总数都无法单独衡量回答质量。

时间线按记录生成时间排序，条长相对于本轮最慢的一步。模型与工具分别计时，各自的累计值不能当作用户等待时间。每个有记录的工具调用都计入成功率的分母，成功返回空列表也算执行成功。

## 写入、失败与费用

| 环节 | 实现 |
| --- | --- |
| 采集 | [模型与工具中间件](../agent/langchain_monitor.py) 分别追加 `LLMCallRecord` 和 `ToolCallRecord`。 |
| 保存 | [AgentWithRecord](assistant.py) 在 `finally` 调用 `_persist_calls()`，[save_record.py](save_record.py) 写入 `conversations` 和 `tool_calls`。已有 ID 的记录跳过。 |
| 展示 | `last_call` 汇总本轮模型用量，不额外插入。Web 看板统计已保存的模型调用，工具详情见终端。 |
| 反馈 | [save_feedback.py](save_feedback.py) 保存赞踩。Web 会先核对记录归属。练习评价也可反馈，当前问答时间线仅查询 `qa_answer`。 |

模型或工具抛错时，包装层仍尝试保存已收集的事件。模型请求在返回响应前失败，可能没有对应模型记录。强制结束进程也可能丢失未写入的数据。

若回答已生成，监控保存失败时仍返回答案并给出 `save_warning`。最终记录保存失败时没有可用于反馈的 ID。部分记录失败时，时间线可能不完整。

[calculate_cost](call_record.py) 目前仅对模型名包含 `qwen3.8-flash` 的调用估算费用。其他模型可能显示 0，完整费用及重试以服务商账单为准。

## 脱敏范围

[redaction.py](redaction.py) 处理监控副本中的常见手机号、邮箱、身份证号、`sk-` 密钥及指定敏感字段。中间件先处理消息快照和工具参数，轮次结束时再处理问题，提交 SQL 前再次检查。原始模型输入、工具执行参数和返回给用户的答案保持原样。

规则仅覆盖已识别格式和新写入的监控数据。历史数据、业务聊天、练习快照、外部服务和其他日志需要分别管理。分享排障材料前仍需人工检查。

## 初始化与自检

已有数据库先备份。从仓库根目录执行以下命令，初始化脚本依次准备监控、反馈、历史、Web 和工具表。保留默认参数，`drop=True` 会尝试删除已有表。

```powershell
uv run python monitoring/init_db.py
uv run python -X utf8 -m unittest tests.test_agent_monitor tests.test_redaction tests.test_trace_view -v
```

要验证真实的账号隔离、反馈关联和 PostgreSQL 写入，见[数据库集成测试](../tests/README.md)。
