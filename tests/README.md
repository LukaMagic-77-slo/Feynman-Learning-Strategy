# 后端测试

测试用于检查数据格式、业务连接和接口行为，不用于证明模型教学效果。

## 运行

从项目根目录执行：

```bash
uv run python -m unittest discover -s tests -v
```

运行 Web 集成测试前设置 FEYNMAN_TEST_DATABASE_URL 指向临时 PostgreSQL。测试创建并清理独立 schema，验证真实 SQL 和迁移。未配置该变量时跳过数据库集成测试。

## 交互练习：学生点踩了一条回答

启动本机 Docker 的 `feynman-pg`，在 `feynman-web` 目录执行：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.trace_lab --feedback
```

这是虚构工单，不是历史错答的真实轨迹。登录、问答、点踩、监控入库和查表使用真实代码。学生留言是情景设定，反馈表存的是点踩；模型输出、Token 和检索策略是模拟的。仅在本机开发库的独立测试 schema 中运行。

1. 先读反馈，写一个可以被证据推翻的猜测。输入 `trace`，从本次工单的反馈 ID 找到最终回答，再按账号和轮次查看时间线。时间戳是记录生成时间，不是每一步的开始时间。
2. 输入 `evidence`，对照工具记录中的 ID 和末次输入中的 ToolMessage 原文。输入 `prompt` 查看当轮系统指令。区分工具是否执行、材料是否充分、回答是否忠实。
3. 输入 `replay`，写下第一处偏差和验证方法，选择一条检索规则作为 B 版。对照工单和反例，记录目标定义覆盖是否变化。可以再次输入 `replay` 从原版 A 重新比较。
4. 输入 `q` 退出并清理测试数据。若判断应该改 Prompt，先写出单条修改和验收标准；脚本的模型响应固定，不能验证真实 Prompt 的效果。

## 第一周独立排障工单

启动本机 Docker 的 `feynman-pg`，从 `feynman-web` 运行：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.trace_lab --exam
```

从学生留言开始，输入 `trace` 查询被点踩的那一轮。按需使用 `context` 查看该轮第一次模型调用收到的对话、`evidence` 查看末次模型输入中的工具消息、`prompt` 查看当轮系统指令。先记下证据再用 `q` 退出，退出后清理临时 schema。

模型响应、检索选择和用量由脚本模拟，知识点来自项目本地知识库。问答、反馈、监控和 PostgreSQL 查询经过项目实际代码。`OK` 表示练习链路通过检查，回答质量由你判断。

## 本机异常定位练习

启动 Docker 中的 `feynman-pg`，在 `feynman-web` 目录运行。这个入口只接受 `.env` 中本机端口 5434 的 `feynman` 开发库，自动配置本次测试的连接，创建并清理独立 schema，不需要另开 Web 服务。模型和检索均为模拟。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.trace_lab
```

先对照两次 HTTP 状态、模型记录数、工具状态和返回值。写下你的判断后，再加 `--stack` 复跑，从异常末行往上读项目调用栈。每次复跑是新的一轮，不能用上次的 session_id 跨次关联。终端的 `OK` 表示异常处理符合断言，不代表两个请求都成功。

## 第一周：从点踩找回一轮问答

在本地测试环境配置好 `FEYNMAN_TEST_DATABASE_URL` 后，从 `feynman-web` 目录运行：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p test_web_api.py -k test_trace -v
```

两条测试都应显示 `ok`。`OK (skipped=2)` 表示没有运行 PostgreSQL 验证。测试用虚构账号登录，经过真实的 FastAPI 路由、Agent 中间件和数据库写入，只模拟模型与知识检索。测试表在独立 schema 中，不会给日常使用的 `public` 建表。

- **点踩第一轮**：同一个聊天先检索再直接回答。重发第一轮请求只检索一次。点踩第一条回答，从 `feedback.conversation_id` 找到最后一次模型调用，按 `owner_id + session_id` 核对这一轮的两次模型调用和一次搜索，确认检索顺序及第二轮隔离。
- **空结果和超时**：检索成功但没命中时，`result_ids` 为 JSON 数组 `[]`，模型继续回答。超时时接口返回 503，仍保留已完成的一次模型调用和一条 `timeout` 记录，`result_ids` 为 SQL `NULL`。

### 在本机 Docker 中复跑

仅当本机 `5434` 上的 `feynman` 是允许建临时 schema 的开发库时，才用下面的 PowerShell 示例。它从当前目录的 `.env` 读取连接配置，只在本次 Python 进程中指定测试库。使用 IPv4 避免部分 Windows 环境下 `localhost` 建连等待。

```powershell
@'
import os, unittest
from dotenv import dotenv_values
from psycopg.conninfo import conninfo_to_dict, make_conninfo

config = conninfo_to_dict(dotenv_values(".env")["DATABASE_URL"])
if (config.get("host") not in ("localhost", "127.0.0.1") or config.get("port") != "5434"
        or config.get("dbname") != "feynman" or "hostaddr" in config or "service" in config):
    raise SystemExit("不是预期的本机开发库，停止测试")
config["host"] = "127.0.0.1"
os.environ["FEYNMAN_TEST_DATABASE_URL"] = make_conninfo(**config)
unittest.main(module=None, argv=["unittest", "discover", "-s", "tests", "-p", "test_web_api.py", "-k", "test_trace", "-v"])
'@ | .\.venv\Scripts\python.exe -X utf8 -
```

动手练习：在 `test_trace_downvote_recovers_only_the_rated_turn` 的 `self.assertEqual(tools, ...)` 之前临时加上 `print(rated_id, session_id, [row[:2] for row in calls], tools)`，运行后移除。找出被踩的模型记录 ID、同轮的两次 Token 数和实际返回的知识点顺序。不要打印完整 Prompt 或数据库连接串。

## 文件职责

- test_pipeline.py：本地数据与 RAG 链路的基础检查。
- test_practice_topic.py：练习知识选择和主题关联的回归检查。
- test_web_api.py 检查登录、账号隔离、练习恢复、重复请求、反馈和 Dashboard。
- test_agent_monitor.py 使用 LangChain 的模型替身测试工具调用和监控。

模型调用使用替身。账号、反馈、练习和 Dashboard 集成测试使用真实 PostgreSQL。

前端浏览器交互测试位于 [frontend/tests](../frontend/tests/README.md)。

## 添加测试

修复缺陷时优先添加能够复现的测试。重点检查所选知识不能串主题、题目与解释评分不能错配、保存失败不吞掉已生成答案，以及重复投票不能不断新增记录。

使用虚构问题和模型响应，不把真实密钥、用户解释、数据库快照或完整错误日志放进测试。

