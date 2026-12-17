# 前端交互测试

[前端开发](../README.md) · [后端集成测试](../../tests/README.md)

从 `frontend/` 目录运行。Playwright 拦截业务 API 并模拟返回，可以直接对构建后的页面测试，无需真实模型或 PostgreSQL。

## 先准备页面

```powershell
npm ci
npx playwright install chromium
npm run build
npm run preview
```

保持预览运行，在另一个 PowerShell 终端进入 `frontend/`，按预览实际端口设置地址。

```powershell
$env:PLAYWRIGHT_BASE_URL = "http://127.0.0.1:4173"
npm run test:ui
```

若已有 FastAPI 提供最新构建，直接使用默认地址 `http://127.0.0.1:8000` 即可。可在新终端运行 `npm run test:ui`。自定义浏览器路径见 [playwright.config.js](../playwright.config.js) 的 `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`。

## 按改动选测试

| 文件 | 验证内容 |
| --- | --- |
| [login.spec.js](login.spec.js) | 登录、刷新恢复练习、退出 |
| [history.spec.js](history.spec.js) | 侧栏、历史切换与继续聊天 |
| [flows.spec.js](flows.spec.js) | 问答、赞踩、切换主题、移动端布局 |
| [student-math.test.js](student-math.test.js) | 单独运行 `node --test tests/student-math.test.js`，无需启动页面 |

这些测试验证界面行为。账号归属、SQL 写入和工具调用记录由[后端测试](../../tests/README.md)验证。
