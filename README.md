# ComfySkill Platform · 一句话生成 ComfyUI 画布

一个面向 ComfyUI 的 AI 创作工作台：在设置页接入任意 OpenAI 兼容的大模型 API（DeepSeek、火山方舟、阿里百炼、New API / One API 网关等），在深色无限画布上输入一句话，由模型优化提示词并自动调用本机 ComfyUI 生成图像。

当前版本：**v0.3.0（Comfy Canvas）**

![画布结果](docs/screenshots/canvas-result.png)

## 下载

- [GitHub Releases · v0.3.0](https://github.com/Like6666666666/comfy-skill-platform/releases/tag/v0.3.0)
- [Windows x64 便携版（含画布）](https://github.com/Like6666666666/comfy-skill-platform/releases/download/v0.3.0/ComfySkill-Platform-0.3.0-win-x64-portable.zip)
  - SHA-256：`65fad8db753ba67dc6a1c87cb581b856c12b66ee1a9f3dd963df3bc420aec7f0`
  - 解压后运行 `ComfySkill Platform.exe`，默认管理员账号 `admin / admin12345`（首次登录后请修改）

## 核心功能

- **一句话生成画布**：输入提示词 → Enter 发送 → 自动构造 ComfyUI 文生图工作流 → 轮询结果 → 在画布上显示结果节点。
- **模型 API 接入**：支持 OpenAI 兼容 `POST {Base URL}/chat/completions` 与 `GET /models` 连接测试，内置 DeepSeek、火山方舟、阿里百炼、New API/One API、OpenAI 兼容与自定义预设。
- **模型优化提示词**：可让已接入的对话模型把自然语言改写成适合文生图的正向 / 负向提示词；模型未配置或调用失败时自动回退原提示词并在结果中说明。
- **自动工作流与本地 Skill**：默认读取 ComfyUI `/object_info` 获取第一个 Checkpoint 并构造标准 7 节点文生图工作流；也可选择本地 Skill 包注入自定义 `workflow_json`。
- **画布交互**：无限点阵画布、拖动节点组、滚轮平移、Ctrl+滚轮缩放、适配视图、1:1、图片放大预览、下载、重生成、删除、清空，以及 `localStorage` 本地持久化。
- **一键连接本机 ComfyUI**：画布空状态提供“一键连接本机 8188”，自动创建/复用 native 服务器并做健康检查。
- **平台能力**：用户登录与 RBAC、模型 Provider 管理、本地 Skill 包上传与管理、服务器管理、审计与任务记录，以及 Electron 桌面壳。

## 界面预览

| 画布空状态 | 生成中 |
| --- | --- |
| ![画布空状态](docs/screenshots/canvas-empty.png) | ![生成中](docs/screenshots/canvas-generating.png) |

| 多节点组适配 | 图片放大预览 |
| --- | --- |
| ![双结果](docs/screenshots/canvas-two-results.png) | ![放大预览](docs/screenshots/canvas-lightbox.png) |

## 快速开始

### 1. 启动后端

要求 Python 3.11+。

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

开发 / 本地运行常用环境变量：

```bash
export DATABASE_URL=sqlite:///./data/skills.db
export AUTO_INIT_DB=true
export AUTO_SEED_ADMIN=true
export PLATFORM_JWT_SECRET=replace-with-long-random-secret
export SEED_ADMIN_USERNAME=admin
export SEED_ADMIN_PASSWORD=admin12345
export UPLOAD_STORAGE_DIR=./data/uploads
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

> 示例中的 `admin12345` 仅用于本机首次体验，请在正式使用前修改 `SEED_ADMIN_PASSWORD` 与 `PLATFORM_JWT_SECRET`。

### 2. 启动前端

```bash
cd frontend
npm install
npm run dev
```

打开 Vite 输出的地址，使用管理员账号登录后默认进入 `/canvas` 画布页。

### 3. 接入模型与 ComfyUI

1. 打开左侧 **设置**，新增模型 Provider：
   - Base URL 填到 `/v1` 一级，例如 `https://api.deepseek.com/v1`、`https://ark.cn-beijing.volces.com/api/v3`、百炼兼容地址或 New API 网关地址；
   - 填入对应 API Key 与默认模型；
   - 点击“测试连接”，确认 `/models` 可访问。
2. 在画布空状态点击 **一键连接本机 ComfyUI**（默认 `http://127.0.0.1:8188`），或到“服务器”页手动添加 native 类型 ComfyUI 并做健康检查。
3. 回到画布，在底部输入框输入一句话，选择模型与尺寸，按 Enter 生成。

> 大模型 API 仅用于提示词优化 / 对话，不负责生成图片；图片生成由本机 ComfyUI 及其已安装的 Checkpoint 完成。

## 项目结构

```text
.
├── backend/                 FastAPI 后端
│   ├── app/
│   │   ├── canvas/          v0.3.0 画布服务：生成、优化、自动工作流、一键连接
│   │   ├── providers/comfy/ ComfyUI native 客户端与代理客户端
│   │   ├── settings/        模型 Provider 管理
│   │   ├── local_skills/    本地 Skill 包管理
│   │   ├── assistant/       AI 助手接口
│   │   └── orchestration/   用户、RBAC、服务器、任务等
│   ├── tests/               pytest 测试（v0.3.0 共 69 项通过）
│   └── alembic/             数据库迁移
├── frontend/                React + Vite + TypeScript
│   └── src/
│       ├── pages/CanvasPage.tsx  无限画布页面
│       ├── canvas.css            画布样式
│       └── pages/SettingsPage.tsx 模型 Provider / 本地 Skill 设置
├── desktop/                 Electron 桌面壳与 Windows/macOS 打包脚本
├── docs/                    LLM 接入指南、旧版说明与截图
├── docker-compose.yml       一体化 Docker 编排
└── .env.example             Docker Compose 环境变量示例
```

## 画布 API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/v1/canvas/generate` | 输入提示词生成图片；可带 `provider_id`、`skill_id`、`width/height`、`steps/cfg/seed`、`optimize_prompt` 等参数 |
| `POST` | `/api/v1/canvas/quick-connect` | 管理员一键创建/复用 `http://127.0.0.1:8188` 本机 ComfyUI 服务器并做健康检查 |
| `GET` | `/api/v1/skills/assets/{asset_id}` | 带登录鉴权读取生成的图片/视频资产 |

未配置原生 ComfyUI 服务器时，`/canvas/generate` 返回 `code="setup_required"`，画布会引导用户一键连接或去服务器页配置。

## 测试与构建

```bash
# 后端
cd backend && python -m pytest -q

# 前端
cd frontend && npm test -- --run
cd frontend && npm run build

# Windows 桌面打包（在 Windows 或可运行 electron-builder 的环境）
cd desktop
npm install
npm run dist:win
```

## 文档

- [LLM 与 ComfyUI 接入指南](docs/LLM与ComfyUI接入指南.md)
- [AI 助手与本地 Skill 使用说明（v0.2.0 旧版）](docs/legacy/AI助手与本地Skill使用说明-v0.2.0.md)

## 已知限制

- 当前画布默认走自动文生图工作流；图生图、视频工作流可通过本地 Skill 的 `workflow_json` 注入，但画布 UI 尚未提供可视化节点编辑。
- 模型提示词优化依赖 OpenAI 兼容的 `/chat/completions`；Claude 原生 `/v1/messages` 与 Gemini 原生协议需经 New API / One API 等网关转换。
- NSIS 安装包需要 Wine 或 Windows 打包环境；无 Wine 的 Linux 环境可产出 `win-unpacked` 便携目录。
- 演示/测试环境不内置真实 ComfyUI 权重与大模型 Key，需要用户自行配置。