# 聊天历史与连续追问

[Web 接口](../WEB_README.md) · [监控时间线](README.md) · [前端](../frontend/README.md)

**侧栏回答“用户聊过什么”，监控回答“Agent 做过什么”。** 假设同一次聊天里，第一问检索后回答，第二问直接回答。所有记录都保存成功时，数据如下。

| 表 | 第一问 | 第二问 |
| --- | --- | --- |
| `chat_history` | 1 条最终问答 | 1 条最终问答 |
| `conversations` | 2 条模型记录 | 1 条模型记录 |
| `tool_calls` | 1 条检索记录 | 0 条 |

两问共用 `chat_id`，各有独立的 `session_id`。历史中的 `conversation_id` 指向本轮最后一次模型记录，用于恢复页面后的赞踩。`usage_json` 保存当轮用量供页面恢复，Dashboard 从 `conversations` 统计，避免重复计入。

## 发消息和恢复历史

1. [App.jsx](../frontend/src/App.jsx) 首次发送或新建聊天时生成 `chat_id`。点击已有聊天时复用它。
2. [POST /api/qa](../api.py) 按当前账号和 `chat_id` 读取已保存的问答，将全部历史按顺序交给 Agent。长对话会增加上下文消耗。
3. 回答完成后，[save_history.py](save_history.py) 只保存当前提问与最终回答。请求未携带 `chat_id` 时跳过历史读写。
4. [record_query.py](record_query.py) 为 `GET /api/chats` 返回最近活跃的最多 100 段聊天，用最早一条提问作标题。`GET /api/chats/{chat_id}/history` 按插入顺序返回整段历史。
5. 浏览器在 `localStorage` 记住选中的聊天 ID。刷新或切换聊天时从服务端读取消息，不调用模型。

## 为什么侧栏里找不到刚才的问题？

- 新聊天还没有成功保存的问答时，不会出现在列表里。先核对当前登录账号和响应中的 `history_id`、`history_warning`。
- 监控和历史分开写入。即使监控中有调用记录，历史也可能保存失败。旧监控不会自动转为聊天记录，缺少 `chat_id` 的历史不会分组展示。
- 普通账号只能读取自己的对话。练习恢复走 [GET /api/practice/current](../practice/README.md)，不会出现在问答侧栏。

**隐私边界**　聊天历史用于还原实际对话。监控副本上的脱敏规则不会自动清洗这张表。导出或分享前请单独检查。

根目录运行 `uv run python -X utf8 -m unittest tests.test_history -v` 验证历史读写逻辑。真实账号隔离见[后端集成测试](../tests/README.md)，侧栏交互见[浏览器测试](../frontend/tests/README.md)。
