# React + FastAPI 前端

React 与 FastAPI 使用现有 Python 业务和 PostgreSQL。Streamlit 版本仍可在本机用 `uv run streamlit run app.py` 运行。

## 日常启动

在项目根目录执行。通过本机 HTTP 开发时，在本机 .env 设置 FEYNMAN_COOKIE_SECURE=false。HTTPS 环境设为 true。首次启动先执行数据入库与 Web 迁移，然后在登录页注册普通账号，或用命令行创建。

```bash
docker start feynman-pg
uv run python vector.py ingest
uv run python monitoring/init_db.py
uv run python -m web_auth student01
uv run uvicorn api:app --host 127.0.0.1 --port 8000
```

浏览器打开 http://localhost:8000 。frontend/dist为构建后的前端，FastAPI同时提供静态页面与/api接口，日常运行不需要Node。

## 前端开发

frontend内包含React、Tailwind、Vite、Markdown和数学公式渲染。需要Node.js 22.12+（或支持的较新LTS）。在frontend目录：

```bash
npm ci
npm run dev
```

开发页面 http://localhost:5173 的/api请求通过Vite代理到8000端口。Python后端需同时启动。修改页面后执行`npm run build`，刷新8000端口即可看到新构建。

## 后端接口

- POST /api/login 和 /api/logout：建立和撤销登录会话。GET /api/session 检查当前账号。
- POST /api/register：创建普通账号并登录。GET /api/registration 提供自助注册状态。
- GET /api/sections，GET /api/topics?section=...：数据库精确筛选。
- POST /api/qa：通过 `monitoring.assistant.create_assistant()` 创建 `AgentWithRecord`，包装当前 `LangChainRAG`；返回最终回答、最终模型记录 ID 和整轮用量。当前独立 `sources` 列表为空，不额外执行搜索补来源。
- POST /api/practice/questions：按章节主题出题，并保存资料快照。GET /api/practice/current 恢复当前练习。
- POST /api/practice/{exercise_id}/judge：复用本次练习资料快照进行评价。
- POST /api/feedback：关联当前账号的记录，支持赞踩改票。
- GET /api/dashboard：普通账号读个人统计，管理员读全库统计。

接口交互文档：http://localhost:8000/docs 。模型密钥和DATABASE_URL仅保存在后端.env，不放入React环境变量。

## 行为与边界

练习切换主题时会清空页面上的旧题。后端按账号和 exercise_id 校验当前题，参考资料保存在服务端。已完成的同账号请求可通过相同 request_id 重取结果。提供方调用中断且结果不明时，服务不会用相同 ID 重发模型请求。

登录会话有效期为 24 小时。登录、历史和当前练习存于 PostgreSQL，可跨进程重启恢复。将 FEYNMAN_ALLOW_REGISTRATION 设为 false 可关闭自助注册，改用命令行发放账号。部署与并发建议见 [部署手册](deployment/README.md)。

沿用用户现有导入路径，由api.py配置monitoring、evaluation和根目录路径。Streamlit与Python业务文件不因新前端重写。

每个进程复用嵌入模型，首次问答可能较慢。失败和重试的费用以模型控制台为准。

## 当前后端与历史版本

当前问答链路为 `api.py → monitoring/assistant.py → agent/langchain_framework.py`。`agent/langchain_tools.py` 复用 `vector.py` 搜索；`agent/langchain_monitor.py` 收集逐次模型记录，外层包装统一入库。费曼练习仍使用 `PracticeWithRecord` 与原生模型 client，不跟随问答更换框架。

`rag.py` 和手写 `agent/agentloop.py` 保留用于学习对照，不是当前 API 问答入口。聊天历史仍由 API 查询、传入并保存，不使用框架 checkpointer；一次最终问答写一条 `chat_history`，一次模型调用写一条 `conversations`。完整阅读顺序见 [项目迭代导览](docs/EVOLUTION.md)。
