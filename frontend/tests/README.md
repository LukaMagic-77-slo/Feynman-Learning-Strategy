# 前端交互测试

Playwright 覆盖登录、练习刷新恢复、退出、问答、赞踩、章节切换、聊天历史和移动端布局。

先安装依赖并准备 Playwright Chromium。可用已启动的 FastAPI 静态站点，或在 frontend/ 运行 `npm run build` 后启动 `npm run preview`。再执行：

```bash
PLAYWRIGHT_BASE_URL=http://127.0.0.1:4173 npm run test:ui
```

浏览器测试模拟 API 响应并验证可见交互。真实数据库行为由后端集成测试覆盖。

截图和报告写入 test-results/ 等临时目录，不提交 GitHub。调整页面时保留语义标签与可访问按钮名称，避免通过删除断言让测试表面通过。

