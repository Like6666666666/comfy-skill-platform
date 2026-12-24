# ComfySkill Platform Desktop

Electron 桌面壳，用于把现有 React 管理端和 FastAPI 后端打包为本地桌面应用。

## 架构

- Electron 主进程启动内置 FastAPI/Uvicorn，仅监听 `127.0.0.1`。
- Electron 同时启动 Skill Worker，非阻塞 `submit` 任务由本地 Worker 消费；Worker 日志写入 `worker.log`。
- 首次启动自动创建 SQLite 表并写入本地管理员；Electron 异常退出时，Python 看门狗会在父进程消失后自动退出，避免残留后端进程。
- 桌面端使用 SQLite，数据目录为 Electron `userData/data`。
- 工作流文件写入 `userData/data/workflows`，不写入安装目录。
- 首次启动默认管理员：`admin / admin12345`，仅用于未签名本地测试包；登录后应尽快修改密码。
- 默认使用 Mock ComfyUI 与 Mock Token Gateway，便于无外部服务时体验界面；真实 ComfyUI/New API 仍需通过环境变量或后续设置页配置。

## 开发运行

```bash
cd desktop
npm install
npm run build:frontend
npm start
```

开发模式会使用仓库内的 `backend/` 与 `frontend/dist`，并优先使用系统 `python3`。

## 构建 macOS .dmg

在 Apple Silicon Mac 上执行：

```bash
cd desktop
npm install
npm run dist:mac
```

在 Intel Mac 上执行：

```bash
cd desktop
npm install
npm run dist:mac:x64
```

产物位于 `desktop/release/*.dmg`。当前配置为未签名、未公证本地测试包；首次打开若被 Gatekeeper 拦截，可在“系统设置 → 隐私与安全性”中允许，或对本地测试包执行：

```bash
xattr -dr com.apple.quarantine /Applications/ComfySkill\ Platform.app
```

## 构建 Windows .exe

最稳妥方式是在 Windows 10/11 上执行：

```powershell
cd desktop
npm install
.\scripts\build-windows.ps1
```

产物位于 `desktop/release/*.exe`（NSIS 安装器）。

在 Linux 上也可交叉构建未签名 NSIS 安装器。本仓库已在 Ubuntu 22.04 上验证：需要 `wine64` 与 `wine32`，然后执行：

```bash
cd desktop
npm install
npm run dist:win
```

`prepare-python.mjs` 会下载 Windows 版 Python 3.11，并在 Linux/macOS 主机上通过 `pip download --platform win_amd64` 预取 wheel 后解压到 `resources/python/Lib/site-packages`。Windows 原生构建仍是最稳妥路径；若在 macOS/Linux 交叉构建失败，请使用上面的 PowerShell 脚本或 Windows CI。

## 环境变量

Electron 主进程会为后端注入以下本地默认值：

- `DATABASE_URL=sqlite:///<userData>/data/skills.db`
- `WORKFLOW_STORAGE_DIR=<userData>/data/workflows`
- `FRONTEND_DIST_DIR=<resources>/frontend/dist`
- `PLATFORM_JWT_SECRET`：首次启动随机生成并保存在 `userData/desktop-secret.json`
- `SEED_ADMIN_USERNAME=admin`
- `SEED_ADMIN_PASSWORD=admin12345`
- `SKILL_EXECUTOR=mock`
- `TOKEN_GATEWAY_MOCK=true`
- `COMFY_API_BASE_URL=http://127.0.0.1:8189`
- `TOKEN_GATEWAY_BASE_URL=http://127.0.0.1:3000`
- `AUTO_INIT_DB=true`、`AUTO_SEED_ADMIN=true`：桌面首次启动自动建表和 seed。
- `DESKTOP_PARENT_PID`：Electron 内部注入，供 Python 看门狗检测父进程；通常无需手动设置。

可在启动 Electron 前覆盖这些变量。不要把供应商 Key 写入仓库；真实 Key 应由 New API 网关或系统环境注入。

## 日志与排障

后端与 Worker 日志写入：

- macOS：`~/Library/Application Support/ComfySkill Platform/logs/backend.log`、`worker.log`
- Windows：`%APPDATA%/ComfySkill Platform/logs/backend.log`、`worker.log`

若后端启动失败，Electron 会弹出后端日志路径。

## 尚未包含

- Apple Developer 签名、公证与 Windows 代码签名。
- 自动更新。
- 内置 PostgreSQL/Redis；桌面版默认 SQLite + 内存限流，适合单机测试。
- 真实 ComfyUI、comfy-api-proxy、New API 的安装与启动；桌面应用只负责连接已配置服务或使用 Mock。
