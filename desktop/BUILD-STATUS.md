# 桌面打包状态（2026-12-06，v0.1.1）

## Windows

- 产物：`dist/ComfySkill-Platform-0.1.1-win-x64-setup.exe`
- 仓库内路径：`desktop/release/ComfySkill Platform Setup 0.1.1.exe`
- 大小：约 120 MB
- SHA-256：`639dfd353ac783fe4a035631d1d08e4ca5747da6d7ed8465641d24269b1e1331`
- 类型：PE32 executable (GUI), Nullsoft Installer self-extracting archive
- 构建环境：Ubuntu 22.04.5 LTS、Node.js v22.23.4、npm 10.9.9、electron-builder 25.1.8、wine 6.0.3 + wine32
- 构建命令：

```bash
cd desktop
npm run build:frontend
CSC_IDENTITY_AUTO_DISCOVERY=false npx electron-builder --win nsis
```

该安装包为**未签名、未公证本地测试包**。已验证 NSIS 安装器生成、PE 文件头、内置 Python 运行时、后端/前端资源和最新桌面修复文件；尚未在真实 Windows 机器上执行安装与启动验证。

## v0.1.1 修复

- 全新桌面 SQLite 首次启动时自动建表并 seed 本地管理员，避免 `/health` 正常但登录/业务表不存在。
- Electron 现在同时启动 Skill Worker，非阻塞 `submit` 任务可由本地 Worker 消费并更新到 `succeeded`。
- Electron 退出时先向后端/Worker 发送 SIGTERM，超时后 SIGKILL，并等待子进程退出。
- 新增 Python 父进程看门狗：Electron 被强杀或异常消失后，uvicorn/Worker 会自动退出，避免端口和进程残留。
- 桌面日志新增 `worker.log`。

## 已执行验证

```bash
# 后端自动化测试
cd backend
python3 -m unittest discover -s tests
# 结果：Ran 47 tests ... OK

# 前端构建与组件测试
cd frontend
npm run build
npm test -- --run
# 结果：构建成功；4 个测试文件、7 个用例全部通过
```

额外执行了真实 HTTP 冒烟（临时 SQLite + uvicorn + Worker）：

- `/health` 与前端静态资源 200；
- admin 登录、`/auth/me`、未登录访问 Skills 返回 401；
- 创建 Skill、阻塞 invoke 成功；
- 非法参数返回 422；
- 非阻塞 submit 返回 `job_id`，Worker 轮询后任务变为 `succeeded`；
- Skill 审计日志和统一审计接口可查询。

Electron 无头冒烟（xvfb + 隔离 HOME）：

- Electron 主进程启动，后端 `/health`、首页和 JS/CSS 资源均返回 200；
- Electron 启动的后端和 Worker 完成同一套 HTTP 闭环；
- 向 Electron 主进程发送 SIGTERM 后，后端与 Worker 均正常退出；
- 强杀 Electron 主进程后，Python 看门狗在约 2 秒内终止残留子进程。

## macOS

本次未生成 `.dmg`。在线 MacBook Air 上的 `npm install` 授权被拒绝，因此没有绕过授权继续安装依赖。

在 macOS 上授权安装依赖后，可执行：

```bash
cd desktop
npm install
npm run dist:mac          # Apple Silicon
# 或 Intel Mac：
npm run dist:mac:x64
```

产物位于 `desktop/release/*.dmg`。未签名包首次打开时可能需要在“系统设置 → 隐私与安全性”中允许。

## 内置后端与数据目录

Electron 主进程会启动内置 FastAPI/Uvicorn，仅监听 `127.0.0.1` 的空闲端口：

- Windows 运行时：`resources/python/python.exe`
- macOS 运行时：`resources/python/bin/python3`
- 数据库：`<userData>/data/skills.db`
- 工作流目录：`<userData>/data/workflows`
- 后端日志：`<userData>/logs/backend.log`
- Worker 日志：`<userData>/logs/worker.log`

本地测试默认管理员：`admin / admin12345`。该密码仅用于未签名桌面测试包的首次启动，登录后应修改。桌面版默认使用 Mock ComfyUI 与 Mock Token Gateway；真实 ComfyUI、comfy-api-proxy、New API 需通过环境变量或后续设置页配置。

## 已知限制

- 未做 Apple Developer 签名/公证，也未做 Windows 代码签名。
- 未在真实 Windows/macOS 桌面环境完成安装、启动、登录和任务闭环 E2E；Linux 交叉构建与 xvfb 冒烟不能替代原生桌面验证。
- 桌面版默认 SQLite，不内置 PostgreSQL/Redis；适合单机测试，不替代 Docker Compose 服务端部署。
- 早期只读审查记录的服务端架构问题（如内部 Token 与 RBAC 双重拦截、Docker Compose 可选 profile、Worker 租约/超时终态等）仍需在服务端部署前按 P0/P1 清单继续修复。
