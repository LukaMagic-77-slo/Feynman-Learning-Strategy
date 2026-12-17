# 离线评估

[项目首页](../README.md) · [知识数据](../data/README.md) · [Agent](../agent/README.md) · [用户解释评分](../practice/README.md)

先选要回答的问题。**检索命中、最终回答正确、学生解释得好**是三种不同的判断。

| 想验证什么 | 实现 | 判断依据 |
| --- | --- | --- |
| 检索器能找到指定资料吗？ | [run_eval.py](run_eval.py) | 前五条中是否有目标 ID，排在第几位 |
| Agent 最终说了什么？ | [run_answers_gen.py](run_answers_gen.py) | 保存每题的参考内容和完整回答 |
| 回答是否正确、完整？ | [run_llm_judge.py](run_llm_judge.py) | 裁判比较问题、参考内容和回答，输出理由与 `good` / `bad` |
| 学生的解释有哪些遗漏？ | [practice/judge.py](../practice/judge.py) | 练习业务单独评分，使用当次题目与资料快照 |

## 运行已有题集

从仓库根目录运行，先完成[环境配置与知识入库](../README.md#首次安装)。随仓库提供的 [ground_truth.csv](../data/ground_truth.csv) 有 **200 道题、40 个目标知识点**。当前知识库有 99 条，现有题集只覆盖其中一部分。

只检查检索时，执行下面一条命令即可。它直接调用向量检索器，使用本地嵌入模型和 PostgreSQL，绕过 Agent。

```powershell
uv run python -X utf8 evaluation/run_eval.py
```

- **Hit Rate@5** 表示前五条包含目标 ID 的题目占比。
- **MRR@5** 是目标排名倒数的平均值。例如排第 2 得 0.5，未命中得 0。其他同样能回答问题的条目可能没有被标为目标。

**以下两步会调用付费模型**，默认处理全部待完成题目，各使用 6 个工作线程。先核对题量和模型配额。

```powershell
uv run python -X utf8 evaluation/run_answers_gen.py
uv run python -X utf8 evaluation/run_llm_judge.py
```

答案生成在 `generate_answer()` 内每题新建 `LangChainRAG`。即便线程复用，`session_id`、模型和工具记录也相互独立。主线程按题集顺序保存答案。调用记录只在内存中，本流程不写 Web 监控表。

## 改过 Prompt，为什么重跑没变化？

生成脚本只按 `(id, question)` 判断题目是否完成。改动提示词、模型或检索策略后，原答案仍可能被跳过。裁判另用 `input_hash` 检查题目、参考、回答、模型、服务地址、裁判提示和输出结构。

| `data/` 下的文件 | 内容 |
| --- | --- |
| `aqa_answers_langchain.csv` | `id`、`question`、`answer_orig`、`answer_llm` |
| `aqa_judge_results_langchain.csv` | 评分、理由、输入指纹和用量 |
| `aqa_answers_langchain_errors.csv`、`aqa_judge_errors_langchain.csv` | 分别保存生成和裁判失败的诊断信息，留在本地 |
| `aqa_answers.csv`、`aqa_judge_results.csv` | 早期 RAG 留下的结果 |

**同一配置中断**时重跑原命令。成功项逐条保存，失败项可重试。避免多个进程同时写同一个文件，停止脚本也无法撤回已发出的模型请求。

**比较两个版本**时，先将上一轮答案、评分和错误文件移入独立的本地实验目录，记录代码版本、题集、知识版本、模型和提示词。固定其他条件，只改变一个因素，再运行生成和评分。按同一批题逐条核对改善、持平、退步和未完成项。不要将敏感诊断文件提交到仓库。当前 `data/*_errors.csv` 忽略规则没有覆盖 `aqa_judge_errors_langchain.csv`，请在提交前单独核对。

## 评估边界

- [裁判规则](llm_judge.py) 把参考不足也归入 `bad`，并要求在 `reasoning` 中说明。统计错误原因时，单独标出依据不足的样本。
- 生成脚本每题只传 `question`，不加载上一轮历史。要复现多轮追问，需另行提供对话上下文。模拟工单用固定响应，不能证明真实模型在 Prompt 改动后有所改善。
- 题集与参考来自同一知识库，合成题上的分数不能直接代表真实学生的体验。裁判结论仍需人工抽查。

### 需要重建题集时

[run_gen_data.py](run_gen_data.py) 会调用模型并**覆盖** `data/ground_truth.csv`。先备份题集和对应实验结果。生成题目没有逐题续跑保证。

```powershell
uv run python -X utf8 evaluation/run_gen_data.py
```
