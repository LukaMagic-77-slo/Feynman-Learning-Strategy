# Web 接口与账号

[项目首页](README.md) · [前端开发](frontend/README.md) · [聊天历史](monitoring/HISTORY_README.md) · [部署手册](deployment/README.md)

[api.py](api.py) 提供 FastAPI 接口和构建后的 React 页面。首次运行见[安装步骤](README.md#首次安装)。已有数据库和前端构建时，在仓库根目录启动服务。

```powershell
uv run uvicorn api:app --host 127.0.0.1 --port 8000
```

[页面](http://127.0.0.1:8000) · [交互式 API 文档](http://127.0.0.1:8000/docs) · [就绪检查](http://127.0.0.1:8000/readyz)

## 接口速查

| 操作 | 接口 |
| --- | --- |
| 注册、登录、退出 | `GET /api/registration`、`POST /api/register`、`POST /api/login`、`POST /api/logout` |
| 确认账号和服务状态 | `GET /api/session`、`GET /api/health` |
| 发送问题 | `POST /api/qa` |
| 列出聊天、加载明细 | `GET /api/chats`、`GET /api/chats/{chat_id}/history` |
| 查章节和主题 | `GET /api/sections`、`GET /api/topics?section=...` |
| 出题、恢复最近练习 | `POST /api/practice/questions`、`GET /api/practice/current` |
| 提交解释 | `POST /api/practice/{exercise_id}/judge` |
| 赞踩、查看统计 | `POST /api/feedback`、`GET /api/dashboard` |

## 一次问答的返回值

每次 `POST /api/qa` 都会新建助手。提供 `chat_id` 时，API 先读取该账号的聊天历史，再追加当前问题。以下字段有不同粒度。

| 字段 | 前端如何使用 |
| --- | --- |
| `answer`、`sources` | 展示答案正文及其中的引用。当前 `sources` 固定为空列表，实际检索次数看[工具记录](monitoring/README.md)。 |
| `record_id` | 最后一次模型调用的数据库 ID。反馈传该 ID 和 `score`，点赞为 1，点踩为 -1。 |
| `usage` | 本轮所有已采集模型调用的用量汇总。 |
| `history_id` | 成功写入聊天历史时返回的行 ID。 |
| `save_warning`、`history_warning` | 分别检查监控与历史保存情况。已有回答仍可展示，缺少 `record_id` 时无法评价该回答。 |

同账号对同一条记录改票会更新已有反馈。Web 看板按已保存的模型调用汇总，普通账号只看个人数据，管理员可查看全库及模型输入快照和系统指令。

## 登录与重复提交

- 本地 HTTP 配置 `FEYNMAN_COOKIE_SECURE=false`，HTTPS 部署使用 `true`。会话有效期为 24 小时。密钥和数据库连接串只放在后端。
- 设置 `FEYNMAN_ALLOW_REGISTRATION=false` 可关闭自助注册。用 `uv run python -m web_auth student01` 创建普通账号，管理员用 `uv run python -m web_auth operator --admin`。
- 问答、出题和评价使用 `request_id`。同账号重试同一操作时保留 ID 和请求内容，可取回已完成结果。若上次调用结果不明，服务会阻止以相同 ID 重发。具体逻辑见 [web_state.py](web_state.py)。
- 练习换题后，旧 `exercise_id` 提交评价会收到 409。恢复最新题目再提交，详见[练习生命周期](practice/README.md)。

## 常见问题

| 现象 | 检查项 |
| --- | --- |
| 首页 503，接口可用 | 从根目录运行 `npm --prefix frontend run build`，首次构建后重启后端以挂载静态资源。 |
| `GET /readyz` 成功，但监控保存失败 | 就绪检查只覆盖部分 Web 表和知识数据。确认连接的库已执行 `uv run python monitoring/init_db.py` 并具备 `tool_calls` 表。 |
| 收到 429 | 检查同一账号有无进行中的模型任务、当前进程是否达到并发上限。登录请求另有限流。 |
| 第一次检索慢 | 嵌入模型在进程首次使用时加载，首次下载也会增加耗时。 |
