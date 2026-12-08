# 后端测试

测试用于检查数据格式、业务连接和接口行为，不用于证明模型教学效果。

## 运行

从项目根目录执行：

```bash
uv run python -m unittest discover -s tests -v
```

运行 Web 集成测试前设置 FEYNMAN_TEST_DATABASE_URL 指向临时 PostgreSQL。测试创建并清理独立 schema，验证真实 SQL 和迁移。未配置该变量时跳过数据库集成测试。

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

