# Web 部署与恢复

[本机开发](../README.md) · [Web 接口](../WEB_README.md) · [监控排障](../monitoring/README.md)

下列 Bash 命令从仓库根目录运行。[Compose](compose.yaml) 默认把 Web 绑定到 `127.0.0.1:8000`，数据库只在容器网络内可见。先在隔离环境演练，备份与恢复命令使用二进制重定向，请在 Bash 中执行。

## 发布前配置

在部署机器创建访问受限的 `deployment/.env.release`。从 [.env.example](../.env.example) 复制模型与嵌入配置，再核对以下变量。不要把部署配置和数据库备份提交到 Git。

| 变量 | 设置 |
| --- | --- |
| `FEYNMAN_WEB_IMAGE` | 与构建标签一致，例如 `feynman-web:trace-v1`。每次发布使用独立标签，公共环境优先使用已验证的镜像摘要。 |
| `FEYNMAN_DB_PASSWORD` | 为新库生成独立密码。已有数据卷不会因为修改这个变量自动换密。 |
| `DATABASE_URL` | `postgresql://feynman:<URL 编码后的数据库密码>@db:5432/feynman`，主机使用 Compose 服务名 `db`。 |
| `FEYNMAN_COOKIE_SECURE` | HTTPS 设为 `true`，仅本机 HTTP 演练时设为 `false`。 |
| `FORWARDED_ALLOW_IPS` | 使用反向代理时填入实际可信代理地址，确保登录限流能识别客户端。 |
| `FEYNMAN_ALLOW_REGISTRATION` | 定向发放账号时设为 `false`。管理员通过命令行创建。 |

## 首次部署

[Dockerfile](Dockerfile) 构建 React 静态页面并安装锁定的 Python 依赖。先启动数据库，再创建业务表、导入知识并创建管理员。

```bash
docker build -f deployment/Dockerfile -t feynman-web:trace-v1 .
docker compose --env-file deployment/.env.release -f deployment/compose.yaml up -d --wait db
docker compose --env-file deployment/.env.release -f deployment/compose.yaml run --rm web python monitoring/init_db.py
docker compose --env-file deployment/.env.release -f deployment/compose.yaml run --rm web python vector.py ingest
docker compose --env-file deployment/.env.release -f deployment/compose.yaml run --rm web python -m web_auth operator --admin
docker compose --env-file deployment/.env.release -f deployment/compose.yaml up -d --wait web
```

关闭自助注册时，用同样的 `run --rm web python -m web_auth student01` 创建普通账号。追加 `--reset-password` 可为已有账号重设密码并撤销其旧会话。

## 从旧版升级

1. 保存旧镜像摘要和配置，暂停写入，按下方步骤完成备份。构建新镜像并更新 `FEYNMAN_WEB_IMAGE`。
2. 用新镜像执行上面的 `monitoring/init_db.py` 命令。脚本先准备 Web 账号表，再创建 `tool_calls` 及索引。旧的匿名记录保持无归属，旧问答无法自动补回工具事件。
3. 只有知识源变化时才需要再次运行 `vector.py ingest`，沿用原嵌入模型。按知识 ID 更新或新增，未出现在 JSON 中的旧记录会保留。
4. 执行 `up -d --wait web`。检查 `/readyz`、账号隔离、章节菜单、问答历史、练习恢复和退出登录。

**单独检查工具表。** `/readyz` 只检查部分 Web 表和知识数据。以下只读查询应返回 `tool_calls`，若为空，请检查迁移使用的数据库。

```bash
docker compose --env-file deployment/.env.release -f deployment/compose.yaml exec -T db psql -U feynman -d feynman -c "SELECT to_regclass('tool_calls')"
```

再用测试账号发起一次实际调用了 `search` 的问答，检查保存警告和[反馈时间线](../monitoring/README.md)。模型用量可能产生费用。监控规则只覆盖部分敏感格式，访问聊天、快照和备份仍需授权。

## 回滚

1. 升级前保存当前镜像摘要及环境配置，暂停写入后做完整数据库备份。使用权限受限的目录存放备份。

   ```bash
   docker compose --env-file deployment/.env.release -f deployment/compose.yaml exec -T db pg_dump -U feynman -d feynman -Fc > /private/feynman-pre-release.dump
   ```

2. 代码故障优先将 `FEYNMAN_WEB_IMAGE` 改回上一个**已验证带账号权限**的版本，再执行 `up -d --wait web`。新增表与列保留。初次从匿名版本升级时，旧版只可在隔离环境运行。若该次上线失败，先关闭对外入口再恢复。
3. 若必须恢复数据库，使用兼容的 PostgreSQL 大版本和 pgvector 扩展，在同一隔离数据库实例上创建一个新数据库并还原备份。

   ```bash
   docker compose --env-file deployment/.env.release -f deployment/compose.yaml exec -T db createdb -U feynman feynman_restore
   docker compose --env-file deployment/.env.release -f deployment/compose.yaml exec -T db pg_restore -U feynman -d feynman_restore --exit-on-error < /private/feynman-pre-release.dump
   ```

4. 用独立进程把 `DATABASE_URL` 指到恢复库，验证账号权限、知识检索、历史和练习。确认恢复点后再切换 Web 服务的连接地址。备份时间之后产生的记录需要另行核对，保留原库供核验。

## 并发与上线验收

Web 默认一个 worker，每个 worker 默认允许 4 个学习请求进入模型流程。PostgreSQL 按账号为模型请求加锁。同账号并发或本 worker 达到上限时返回 429。进程间共享账号状态，但总模型并发会随 worker 数增加。扩容前先取得供应商 RPM、TPM 和连接配额，实测后再定总并发。数据库操作锁需要保持物理会话，接入连接池时须验证锁释放与事务边界。

本机验证使用 PostgreSQL 和固定 500 ms 延迟的模型替身。4 个账号同时发请求时全部成功，12 个账号同时发请求时 4 个成功、8 个收到 429。这组结果验证了超限行为，生产吞吐需用真实模型和实际部署环境测量。

先在预发布用独立账号并发执行问答、出题、评分和重复提交。分别预热与冷启动，记录完成吞吐、429 和 5xx、p50/p95、每轮模型次数、Token、数据库连接数和 CPU/内存。随后用真实模型小流量验证，再根据瓶颈决定是否接数据库连接池、独立嵌入服务或跨实例总限额。公开上线前补齐按用户的持续配额、用量告警、真实模型断连演练、备份恢复演练和扩展知识的人工抽样评估。
