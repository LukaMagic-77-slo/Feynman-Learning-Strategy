# Web 部署与恢复

先在隔离环境演练。这套 Compose 默认只将 Web 绑定到本机回环地址，PostgreSQL 位于容器网络内。用 HTTPS 反向代理接入时，将实际代理地址填入 `FORWARDED_ALLOW_IPS`，确保登录限流从受信的请求来源获取客户端 IP。

## 首次启动

在仓库根目录，创建仅部署机器可读的 `deployment/.env.release`。从 `.env.example` 复制模型配置，再添加 `FEYNMAN_WEB_IMAGE` 和 `FEYNMAN_DB_PASSWORD`。将 `DATABASE_URL` 设为 Compose 网络中的 `postgresql://feynman:<URL 编码后的数据库密码>@db:5432/feynman`，在 HTTPS 环境保持 `FEYNMAN_COOKIE_SECURE=true`。本机 HTTP 演练时用 `false`。每次构建使用独立镜像标签，公共环境应使用已验证的镜像摘要。

```bash
docker build -f deployment/Dockerfile -t feynman-web:auth-v1 .
docker compose --env-file deployment/.env.release -f deployment/compose.yaml up -d --wait db
docker compose --env-file deployment/.env.release -f deployment/compose.yaml run --rm web python monitoring/init_db.py
docker compose --env-file deployment/.env.release -f deployment/compose.yaml run --rm web python vector.py ingest
docker compose --env-file deployment/.env.release -f deployment/compose.yaml run --rm web python -m web_auth operator --admin
docker compose --env-file deployment/.env.release -f deployment/compose.yaml run --rm web python -m web_auth student01
docker compose --env-file deployment/.env.release -f deployment/compose.yaml up -d --wait web
```

旧数据库先做备份，再用同一嵌入模型运行入库。按知识点 ID 执行增量更新，原有 40 条记录沿用同一 ID。Web 迁移以事务新增表、归属字段和索引，旧的匿名记录保持无归属，仅管理员看板可见。需要认领旧记录时，先核实归属并单独迁移。Streamlit 仍可用于本机开发，Web 发布只运行 FastAPI。

检查 `/readyz`、章节菜单、账号隔离、问答历史、练习恢复和退出登录。已有账号可通过 `python -m web_auth 用户名 --reset-password` 重设密码并注销该账号的所有旧会话。服务重启后，未过期的登录会话和最近练习可恢复。模型请求若在返回前中断，重复提交同一个请求 ID 会返回无法确认状态，已保存的完成结果可以按原 ID 重取。

普通账号可在登录页注册。如果内测采用定向发放账号，可将 `FEYNMAN_ALLOW_REGISTRATION=false` 写入部署配置，再用命令行发放。管理员账号由命令行创建。

## 回滚

1. 升级前保存当前镜像摘要及环境配置，暂停写入后做完整数据库备份。使用权限受限的目录存放备份。

   ```bash
   docker compose --env-file deployment/.env.release -f deployment/compose.yaml exec -T db pg_dump -U feynman -d feynman -Fc > /private/feynman-pre-release.dump
   ```

2. 代码故障优先将 `FEYNMAN_WEB_IMAGE` 改回上一个**已验证带账号权限**的版本，再执行 `up -d --wait web`。新增表与列保留。初次从匿名版本升级时，旧版只可在隔离环境运行。若该次上线失败，先关闭对外入口再恢复。
3. 若必须恢复数据库，用相同大版本的 pgvector，在同一隔离数据库实例上创建一个新数据库并还原备份。

   ```bash
   docker compose --env-file deployment/.env.release -f deployment/compose.yaml exec -T db createdb -U feynman feynman_restore
   docker compose --env-file deployment/.env.release -f deployment/compose.yaml exec -T db pg_restore -U feynman -d feynman_restore --exit-on-error < /private/feynman-pre-release.dump
   ```

4. 用独立进程把 `DATABASE_URL` 指到恢复库，验证账号权限、知识检索、历史和练习。确认恢复点后再切换 Web 服务的连接地址。备份时间之后产生的记录需要另行核对，保留原库供核验。

## 并发与上线验收

Web 默认一个 worker，每个 worker 默认允许 4 个学习请求进入模型流程。PostgreSQL 按账号为模型请求加锁。同账号并发或本 worker 达到上限时返回 429。进程间共享账号状态，但总模型并发会随 worker 数增加。扩容前先取得供应商 RPM、TPM 和连接配额，实测后再定总并发。数据库操作锁需要保持物理会话，接入连接池时须验证锁释放与事务边界。

本机验证使用 PostgreSQL 和固定 500 ms 延迟的模型替身。4 个账号同时发请求时全部成功，12 个账号同时发请求时 4 个成功、8 个收到 429。这组结果验证了超限行为，生产吞吐需用真实模型和实际部署环境测量。

先在预发布用独立账号并发执行问答、出题、评分和重复提交。分别预热与冷启动，记录完成吞吐、429 和 5xx、p50/p95、每轮模型次数、Token、数据库连接数和 CPU/内存。随后用真实模型小流量验证，再根据瓶颈决定是否接数据库连接池、独立嵌入服务或跨实例总限额。公开上线前补齐按用户的持续配额、用量告警、真实模型断连演练、备份恢复演练和扩展知识的人工抽样评估。
