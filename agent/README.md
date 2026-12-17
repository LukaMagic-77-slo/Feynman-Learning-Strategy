# Agent 如何回答一次提问

[项目首页](../README.md) · [监控与反馈](../monitoring/README.md) · [离线评估](../evaluation/README.md)

从 [LangChainRAG.rag()](langchain_framework.py) 开始读。一次调用接收已有对话和一个新问题，返回最后一条消息的正文。模型决定是否检索，因此一轮可能只有一次模型调用，也可能包含多次检索。

## 跟一次带搜索的问答

```text
用户提问
  ├─ 模型调用 1    请求 search，正文可以为空
  ├─ 工具调用 1    用 query 查库，返回知识点
  └─ 模型调用 2    收到工具消息，给出回答或继续查询
```

| 步骤 | 源码入口 | 看什么 |
| --- | --- | --- |
| 组装对话 | [langchain_framework.py](langchain_framework.py) | `rag()` 复制历史、追加当前问题，生成本轮 `session_id`。系统指令见 `SYSTEM_INSTRUCTIONS`。 |
| 模型决策 | [langchain_monitor.py](langchain_monitor.py) | `create_monitor` 包住模型调用，记录输入快照、文本、Token、耗时和估算费用。 |
| 执行检索 | [langchain_tools.py](langchain_tools.py) | `search` 使用缓存的向量存储对象，在概率论课程中最多取 5 条。工具描述会影响模型怎样构造查询。 |
| 记录结果 | [langchain_monitor.py](langchain_monitor.py) | `create_tool_monitor` 单独计时，记录工具 ID、参数、状态、结果 ID 和异常类型。 |
| 收尾 | [assistant.py](../monitoring/assistant.py) | 父类在 `finally` 补齐记录归属。Web 包装层再逐条保存并汇总。 |

系统指令要求覆盖多个检索目标、结合历史理解追问，并在缺少证据时补查。要核实模型是否照做，可以将工具参数与最后一次模型输入中的 `ToolMessage` 对照。工具参数记录实际提交的查询词，监控没有单独保存每一步改写过程。

## 哪些入口会写库

| 入口 | 对象与生命周期 | 结果去向 |
| --- | --- | --- |
| [FastAPI](../api.py) | 每次问答新建 `AgentWithRecord` | 模型和工具记录入库，带 `chat_id` 时另存历史 |
| [Streamlit](../app.py) | 页面会话内复用助手，串行调用 | 通过监控包装保存 |
| [命令行](../main.py) | `LangChainRAG` | 打印答案，调用记录留在内存 |
| [离线生成](../evaluation/run_answers_gen.py) | `generate_answer()` 每题新建 `LangChainRAG` | 主线程写答案 CSV |

**不要让并发任务共用一个助手。** 中间件闭包引用实例的 `call_record` 和 `tool_record`。下一轮会清空这两个列表并重设 `session_id`，可能覆盖未完成任务的记录。共享的向量存储对象与每题独立的监控列表用途不同。

跨轮上下文由调用方显式传入。Web 从 [chat_history](../monitoring/HISTORY_README.md) 读取过去的提问与最终回答，上一轮的内部工具消息不会自动进入下一轮。

## 本地验证

在仓库根目录运行。以下测试模拟模型和搜索，可验证调用顺序、超时、保存和并发隔离。

```powershell
uv run python -X utf8 -m unittest tests.test_agent_monitor tests.test_answers_gen -v
```

想比较不同实现，可依次看 [固定检索的 RAG](../rag.py)、[手写 Agent 循环](agentloop.py) 和 [LangChain 版本](langchain_framework.py)。当前 Web 问答使用最后一种。
