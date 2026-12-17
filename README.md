# 费曼学习平台 · Feynman Platform

一个可以向 AI 提问、也可以把知识讲给 AI 听的概率论学习平台。随仓库提供 **8 章、99 条知识**。Web 界面使用 React 和 FastAPI，数据保存在 PostgreSQL，向量检索使用 pgvector。

[首次安装](#首次安装) · [日常启动](#日常启动) · [从点踩查原因](#从点踩查原因) · [模块导航](#模块导航) · [部署与恢复](deployment/README.md)

| 我想做什么 | 从哪里开始 |
| --- | --- |
| 问一个知识点，比如“概率密度能大于 1 吗？” | **知识问答**。LangChain Agent 可以直接回答，也可以调用 `search` 检索资料，必要时继续查询。 |
| 检验自己能不能讲清楚 | **费曼练习**。选章节和主题，AI 根据该主题的资料出题。提交解释后，查看遗漏、错误和建议。 |
| 排查一次不满意的回答 | **问答时间线**。从一条反馈找回该轮的模型调用、检索词、返回的知识点 ID 和耗时。 |

## 日常启动

已有前端构建时，在仓库根目录（包含 `api.py` 和 `frontend/` 的目录）运行以下命令。数据库已运行时跳过第一条。

```powershell
docker start feynman-pg
uv run uvicorn api:app --host 127.0.0.1 --port 8000
```

打开 [学习平台](http://127.0.0.1:8000) 或 [API 文档](http://127.0.0.1:8000/docs)。本地 HTTP 使用 `FEYNMAN_COOKIE_SECURE=false`。

**从旧版升级**　先备份数据库。在启动新版服务前执行 `uv sync --locked` 和 `uv run python -X utf8 monitoring/init_db.py`，补建 `tool_calls` 表和索引。旧问答无法自动补回工具记录。知识源没有变化时，无需重新编码。

## 首次安装

需要 Python 3.13+、uv、Docker 和 Node.js 22.12+。下面使用 PowerShell，所有步骤从仓库根目录开始。

### 1. 配置后端

```powershell
uv sync --locked
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

按 [.env.example](.env.example) 编辑本地 `.env`，已有配置可以直接复用。

| 配置项 | 如何填写 |
| --- | --- |
| `DASHSCOPE_API_KEY`、`DASHSCOPE_BASE_URL`、`DASHSCOPE_MODEL` | 填写同一区域的密钥、兼容接口地址和可用模型。问答需要工具调用，练习和离线裁判还用到 Responses API 与结构化输出。 |
| `DATABASE_URL` | 与下方容器的账号、密码、端口和库名一致。示例密码只用于本机开发。 |
| `EMBEDDING_MODEL` | 首次使用会下载嵌入模型。已有库应使用建库时相同的模型和维度。 |

### 2. 准备数据库和知识库

仅在首次创建本机开发库时执行下面这条命令。已有同名容器时用 `docker start feynman-pg`。

```powershell
docker run -d --name feynman-pg -e POSTGRES_USER=user -e POSTGRES_PASSWORD=change_me -e POSTGRES_DB=feynman -p 127.0.0.1:5434:5432 -v feynman_pgdata:/var/lib/postgresql/data pgvector/pgvector:pg17
```

等 `docker exec feynman-pg pg_isready -U user -d feynman` 显示 `accepting connections` 后执行以下命令。

```powershell
uv run python -X utf8 vector.py validate
uv run python -X utf8 vector.py ingest
uv run python -X utf8 monitoring/init_db.py
```

第一条只检查本地 JSON，第二条编码并写入知识，第三条初始化账号、历史、监控和反馈表。数据库内容不会随 Git 克隆。

### 3. 构建页面并启动

```powershell
npm --prefix frontend ci
npm --prefix frontend run build
uv run uvicorn api:app --host 127.0.0.1 --port 8000
```

在 [登录页](http://127.0.0.1:8000) 注册普通账号。若关闭了自助注册，可在另一个终端执行 `uv run python -m web_auth student01`。页面打不开时先检查 `frontend/dist`，再看 [服务就绪状态](http://127.0.0.1:8000/readyz)。

## 从点踩查原因

想先体验排查过程，可以用本机开发库运行一张模拟工单。它会创建临时数据库 schema，使用虚构账号和模拟模型，不需要启动网页或调用付费模型。

```powershell
uv run python -X utf8 -m tests.trace_lab --feedback
```

输入 `trace` 看模型与工具的执行顺序，输入 `evidence` 核对最后一次模型调用收到的资料，输入 `q` 退出并清理。**工具成功只说明调用完成**，还要核对检索是否覆盖问题、回答是否正确使用了证据。

- 有真实反馈 ID 时，按[监控说明](monitoring/README.md)查询有权限查看的记录。
- 想复现超时、空结果或独立排查新工单，见[后端测试与练习](tests/README.md)。
- 普通账号的 Web 看板显示个人记录，管理员可看全库。看板按已保存的模型调用统计，一次提问可能计入多次。

## 模块导航

| 想了解什么 | 阅读入口 |
| --- | --- |
| 一次提问为什么会多次调用模型 | [Agent 执行过程](agent/README.md) · [从基础 RAG 到调用追踪](docs/EVOLUTION.md) |
| 知识如何组织、导入和检索 | [知识库与数据文件](data/README.md) · [检索实现](vector.py) |
| 反馈、调用记录和历史怎样关联 | [监控与脱敏](monitoring/README.md) · [聊天历史](monitoring/HISTORY_README.md) |
| 如何出题和评价解释 | [费曼练习](practice/README.md) |
| 如何比较检索与回答质量 | [离线评估](evaluation/README.md) |
| 如何调接口、改页面 | [Web 接口](WEB_README.md) · [React 开发](frontend/README.md) |
| 如何验证和发布 | [后端测试](tests/README.md) · [浏览器测试](frontend/tests/README.md) · [部署与回滚](deployment/README.md) |

还可以用 `uv run python -X utf8 main.py "概率密度为什么可以大于 1？"` 直接问模型，或用 `uv run streamlit run app.py` 启动保留的本地界面。命令行问答会消耗模型额度，只在内存中收集调用记录。

## 贡献与许可

欢迎提交可复现的问题、独立评测题和带来源的知识条目。提交前检查 `git diff --cached`，移除密钥、个人对话、数据库备份和敏感诊断信息。代码采用 [MIT 许可证](LICENSE)，引用资料与贡献数据需另行确认使用权限。
