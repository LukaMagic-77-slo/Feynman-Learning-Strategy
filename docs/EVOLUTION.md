# 从固定检索到可追踪的 Agent

[项目首页](../README.md) · [当前问答流程](../agent/README.md) · [监控与反馈](../monitoring/README.md)

如果你刚接手项目，先读 [api.py](../api.py) 的 `qa()`、[assistant.py](../monitoring/assistant.py) 的 `AgentWithRecord` 和 [langchain_framework.py](../agent/langchain_framework.py) 的 `rag()`。下面按开发顺序解释这些职责为什么分开。

## 1. 用一条知识回答问题

[data_ingest.py](../data_ingest.py) 校验知识条目，[vector.py](../vector.py) 负责向量入库与搜索。最早的 [rag.py](../rag.py) 固定执行检索、组织上下文、请求模型。今天仍共用知识和检索实现，Web 问答的执行顺序由 Agent 决定。

## 2. 分开评估检索和回答

[检索评估](../evaluation/run_eval.py) 用目标 ID 计算 Hit Rate@5 和 MRR@5。[生成脚本](../evaluation/run_answers_gen.py) 保存参考内容与回答，[裁判脚本](../evaluation/run_llm_judge.py) 再给出评分和理由。这样可以分别定位检索遗漏、回答偏差和裁判依据不足。看结果前先确认[题集覆盖和续跑规则](../evaluation/README.md)。

## 3. 让用户解释给 AI 听

[费曼练习](../practice/README.md) 已知课程、章节和主题，可以直接用 SQL 取资料。出题时留存快照，评价时使用同一份资料。这个流程独立于问答的工具循环。

## 4. 分清调用、反馈与历史

一次用户提问可能产生多条模型记录。`conversations` 记录调用，`feedback` 关联被评价的那一条，`chat_history` 保存用户看到的一问一答。三者的关系见[历史示例](../monitoring/HISTORY_README.md)。

## 5. 从手写工具循环迁移到 LangChain

| 关注点 | 手写版，供学习对照 | Web 当前实现 |
| --- | --- | --- |
| 工具如何暴露给模型 | [注册表](../agent/register_tools.py) 和 [工具实现](../agent/tools.py) | [langchain_tools.py](../agent/langchain_tools.py) 的 `@tool` |
| 谁负责决定下一步和回传工具结果 | [agentloop.py](../agent/agentloop.py) 处理模型返回的工具请求 | [langchain_framework.py](../agent/langchain_framework.py) 使用 `create_agent` 组织循环 |
| 如何保存用量 | 早期基础 RAG 包装见 [call_record.py](../monitoring/call_record.py) | [中间件](../agent/langchain_monitor.py) 采集，[外层助手](../monitoring/assistant.py) 保存 |

当前没有运行时版本选择器。CLI 和离线答案生成使用 `LangChainRAG`，Web 问答使用带持久化的 `AgentWithRecord`，费曼练习使用 `PracticeWithRecord`。

## 6. 从一条点踩还原整个执行过程

[第一周基线 5ea5d5f](https://github.com/LukaMagic-77-slo/Feynman-Learning-Strategy/commit/5ea5d5f1bff8ee7fc0e20e438161c482f4dbbff4) 补齐了工具记录、反馈反查、脱敏与并发隔离。

1. 模型与工具分别计时。工具状态可以区分命中、成功但为空、超时和其他异常。
2. 监控副本在采集和保存时[脱敏](../monitoring/redaction.py)。业务历史独立保存。
3. [查询](../monitoring/trace_query.py) 从反馈定位最终模型记录，按账号和轮次读回两类事件，再由[终端时间线](../monitoring/trace_view.py) 合并展示。
4. [离线生成](../evaluation/run_answers_gen.py) 每题创建独立助手，[并发测试](../tests/test_answers_gen.py) 验证线程复用时记录仍按题隔离。

想自己定位一次失败，从[交互练习](../tests/README.md#交互练习)开始。
