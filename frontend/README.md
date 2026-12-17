# React 学习界面

[项目首页](../README.md) · [后端接口](../WEB_README.md) · [浏览器测试](tests/README.md)

页面使用 React、Vite 和 Tailwind，回答用 Markdown 与 KaTeX 渲染。修改页面时运行 Vite。日常使用时，FastAPI 可以直接提供构建后的静态文件。

## 开发时开两个终端

首次运行先按[安装说明](../README.md#首次安装)准备数据库、后端配置和 Node.js 22.12+。本机 HTTP 登录需要后端 `FEYNMAN_COOKIE_SECURE=false`。

**终端一**　在仓库根目录启动后端。

```powershell
uv run uvicorn api:app --host 127.0.0.1 --port 8000
```

**终端二**　在 `frontend/` 目录安装依赖并启动页面。依赖已安装且锁文件未变时可跳过 `npm ci`。

```powershell
npm ci
npm run dev
```

打开 [开发页面](http://127.0.0.1:5173)。[Vite 配置](vite.config.js) 将 `/api` 请求转发到本机 8000 端口。模型密钥和数据库连接串只放在后端。

## 改动对应哪些文件

| 功能 | 阅读入口 | 易混淆的地方 |
| --- | --- | --- |
| 问答与反馈 | [App.jsx](src/App.jsx) | 回答中的引用由模型生成。独立 `sources` 为空时仍可能调用过搜索，查[时间线](../monitoring/README.md)确认。 |
| 聊天侧栏 | [HistorySidebar.jsx](src/components/HistorySidebar.jsx) | `chat_id` 关联多轮，页面从后端恢复[聊天历史](../monitoring/HISTORY_README.md)。 |
| 费曼练习 | [练习流程](../practice/README.md) | 换题时清空旧题状态，提交时带上对应的 `exercise_id`。 |
| 学习记录 | [Dashboard 接口](../api.py) | 普通账号查看个人记录，管理员可查全库。一次提问可能贡献多次模型调用。 |
| 公式和样式 | [studentMath.js](src/studentMath.js) · [styles.css](src/styles.css) | 修改后检查数学符号、长文本和窄屏布局。 |

## 构建与测试

在 `frontend/` 运行 `npm run build` 生成 `dist/`。首次构建后重启 FastAPI，再打开 [正式构建页面](http://127.0.0.1:8000)。如果只修改了源文件却没有重新构建，8000 端口仍会显示旧页面。

`node --test tests/student-math.test.js` 可以单独检查公式渲染。登录、历史、反馈等交互用 [Playwright](tests/README.md) 验证。提交源码和锁文件，保留本地生成的 `dist/`、`node_modules/` 和测试报告在版本库之外。
