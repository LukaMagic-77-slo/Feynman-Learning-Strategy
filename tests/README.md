# 后端测试与排障练习

[项目首页](../README.md) · [监控时间线](../monitoring/README.md) · [浏览器测试](../frontend/tests/README.md)

在仓库根目录运行。测试使用模型替身，适合验证代码和数据流。要判断真实模型的回答有没有改善，见[离线评估](../evaluation/README.md)。

## 选一个入口

| 想验证什么 | 运行方式 | 需要 PostgreSQL |
| --- | --- | --- |
| 发现并运行后端测试 | `uv run python -X utf8 -m unittest discover -s tests -v` | 未配置测试库时跳过 Web 集成测试 |
| 监控、脱敏、时间线、并发隔离 | `uv run python -X utf8 -m unittest tests.test_agent_monitor tests.test_redaction tests.test_trace_view tests.test_answers_gen -v` | 否 |
| 数据、历史、练习选题 | `uv run python -X utf8 -m unittest tests.test_pipeline tests.test_history tests.test_practice_topic -v` | 否 |
| 真实账号归属、反馈入库和恢复 | [数据库集成测试](#数据库集成测试) | 是 |
| 从一条投诉开始排查 | [交互练习](#交互练习) | 是，本机开发库 |

## 交互练习

启动本机 `feynman-pg`，检查根目录 `.env` 中的 `DATABASE_URL`。[trace_lab.py](trace_lab.py) 只接受 `localhost` 或 `127.0.0.1` 上的 `5434` 端口、`feynman` 库。每次运行创建独立 schema，正常结束后清理。无需另开 Web 服务。

### 从点踩追查一轮问答

```powershell
uv run python -X utf8 -m tests.trace_lab --feedback
```

登录、问答、反馈、监控与查表使用实际代码。留言是虚构情景，数据库保存点踩。模型输出、用量和检索策略由脚本模拟。

| 输入 | 可以看到什么 |
| --- | --- |
| `trace` | 从反馈 ID 定位被评价的回答，显示当轮模型和工具时间线 |
| `evidence` | 末次模型输入里的工具消息，可与检索结果 ID 对照 |
| `prompt` | 当轮系统指令 |
| `replay` | 输入假设，对比两种模拟检索策略的目标覆盖，同时检查反例 |
| `q` | 退出并清理本次数据 |

先用 `trace` 定位记录，再查看其他信息。回放只比较模拟检索的覆盖情况，无法据此推断真实向量检索或 Prompt 改动的收益。

### 独立排查另一张工单

```powershell
uv run python -X utf8 -m tests.trace_lab --exam
```

同样从 `trace` 开始。此练习提供 `context` 查看本轮开始时模型收到的对话，保留 `evidence` 和 `prompt`，没有 `replay`。退出前记下最早能确认的偏差、支持证据、仍需验证的假设和一项改动建议。

### 比较空结果与超时

```powershell
uv run python -X utf8 -m tests.trace_lab
uv run python -X utf8 -m tests.trace_lab --stack
```

比较两次请求的 HTTP 状态、工具状态、返回值和后续模型记录。第二条命令附带项目调用栈，每次复跑会重新生成轮次 ID。`OK` 表示实际行为符合断言，预期中的超时也能通过测试。

## 数据库集成测试

[test_web_api.py](test_web_api.py) 使用 FastAPI TestClient 和临时 PostgreSQL schema。仅使用允许建表和清理临时 schema 的测试库。若已在当前进程设置 `FEYNMAN_TEST_DATABASE_URL`，可直接运行 `uv run python -X utf8 -m unittest tests.test_web_api -v`。看到 `skipped` 时检查配置。

<details>
<summary>使用本机 Docker 开发库运行完整后端测试（PowerShell）</summary>

下例只在测试进程中设置连接。沿用本机 `.env` 的配置，并检查库名、地址和端口。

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
unittest.main(module=None, argv=["unittest", "discover", "-s", "tests", "-v"])
'@ | .\.venv\Scripts\python.exe -X utf8 -
```

</details>

## 按问题找回归用例

| 现象 | 测试文件 |
| --- | --- |
| 空检索与超时混淆、失败后漏记或重复计费 | [test_agent_monitor.py](test_agent_monitor.py) |
| 并发任务串用记录或答案顺序改变 | [test_answers_gen.py](test_answers_gen.py) |
| 查询词、快照或 SQL 参数中遗漏脱敏 | [test_redaction.py](test_redaction.py) · [test_agent_monitor.py](test_agent_monitor.py) |
| 时间线顺序、默认隐藏内容或统计异常 | [test_trace_view.py](test_trace_view.py) |
| 登录、点踩归属、重复请求、练习恢复 | [test_web_api.py](test_web_api.py) |
| 历史显示、主题错配或检索数据问题 | [test_history.py](test_history.py) · [test_practice_topic.py](test_practice_topic.py) · [test_pipeline.py](test_pipeline.py) |

新增用例使用虚构账号、问题和模型回答。不要提交真实聊天、密钥、数据库快照或完整错误日志。
