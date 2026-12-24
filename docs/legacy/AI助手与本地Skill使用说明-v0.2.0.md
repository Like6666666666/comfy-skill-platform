# ComfySkill v0.2.0 初步改造说明：AI 助手 + 本地 Skill + 原生 ComfyUI

本轮把原来的管理后台向“AI 助手式桌面软件”推进了一版：用户在对话页输入提示词，模型通过工具调用本地 Skill 和原生 ComfyUI 8188；Skill 采用本地文件包导入，不做在线市场。

## 一、已完成功能

### 1. AI 助手主页

- 路由：`/assistant`，登录后默认进入。
- 支持选择模型 Provider、ComfyUI 服务器和本地 Skill。
- 对话式输入，Enter 发送、Shift+Enter 换行。
- 展示模型工具调用事件、生成图片/视频预览和下载链接。
- 后端接口：`POST /api/v1/assistant/chat`。

助手当前内置工具：

- `list_local_skills`：列出已启用的本地 Skill。
- `read_local_skill`：读取 Skill 说明和工作流摘要。
- `list_comfy_servers`：列出 ComfyUI 服务器。
- `comfy_server_health`：检查原生 ComfyUI 连接。
- `comfy_generate`：读取 Skill 工作流、注入参数、提交 ComfyUI、轮询历史、下载输出并保存到后端资产目录。

### 2. 模型 Provider 设置

- 路由：`/settings`，仅 admin 可写。
- 支持 DeepSeek、火山方舟、阿里百炼、New API/One API、OpenAI 兼容接口和自定义 Provider。
- 支持两种接入模式：
  - `direct`：直连模型平台 OpenAI 兼容接口。
  - `gateway`：通过 New API/One API 网关访问。
- 支持默认 Provider、启用/停用、连接测试、Key 脱敏显示。
- 编辑时 API Key 留空表示不修改。
- 后端表：`model_providers`；接口前缀：`/api/v1/settings/model-providers`。

注意：桌面本地第一版把 Key 保存在本机 SQLite 中，界面不回显明文。多人服务器部署应改用环境变量、Docker Secrets 或密钥管理服务。

### 3. 原生 ComfyUI 8188 直连

- 新增 `NativeComfyClient`，直接调用：
  - `GET /system_stats`
  - `POST /prompt`
  - `GET /history/{prompt_id}`
  - `GET /view`
- Servers 页面新增“连接模式”：
  - `native 8188`：原生 ComfyUI。
  - `proxy v2`：原有 comfy-api-proxy。
- 原生模式下服务器 `metadata_json.provider_type = "native"`。
- 原生 ComfyUI 通常没有内置鉴权，只建议绑定 `127.0.0.1` 或可信内网，不要直接暴露公网。

### 4. 本地 Skill 包库

- 路由：`/local-skills`。
- 支持导入：
  - `.zip` Skill 包。
  - 单个 `.json` ComfyUI 工作流。
  - `.md` / `.markdown` / `.txt` 说明文件。
  - `.yaml` / `.yml` 说明文件（第一版主要保存为文本，不做 YAML Manifest 深度解析）。
- zip 内建议结构：

```text
my-skill.zip
├── SKILL.md            # 给 AI 阅读的使用说明
├── manifest.json       # 可选：name/version/parameter_mapping
└── workflow.json       # ComfyUI API 格式工作流，节点带 class_type
```

`manifest.json` 示例：

```json
{
  "name": "文生图演示 Skill",
  "version": "0.1.0",
  "parameter_mapping": {
    "prompt": "6.text",
    "negative_prompt": "7.text",
    "seed": "3.seed",
    "width": "5.width",
    "height": "5.height"
  }
}
```

映射值格式为 `节点ID.字段名`，例如 `6.text` 表示工作流 JSON 中节点 `6` 的 `inputs.text`。

### 5. 顺带修复的运行问题

- 修复侧边栏角色过滤失败：后端 `/auth/me` 和登录响应补充 `role_name`，前端优先使用角色名。
- 修复 React 子路由刷新 404：非 API 的 GET 深链回退到 `index.html`。
- 登录页和浏览器标题更新为 AI 助手工作台。
- 前端版本号更新为 `0.2.0`。

## 二、本地运行方式

### 1. 启动后端

```bash
cd backend
python -m pip install -r requirements.txt

DATABASE_URL=sqlite:///./data/skills.db \
AUTO_INIT_DB=true \
AUTO_SEED_ADMIN=true \
SEED_ADMIN_USERNAME=admin \
SEED_ADMIN_PASSWORD=admin12345 \
FRONTEND_DIST_DIR=../frontend/dist \
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

默认本地管理员：`admin / admin12345`，仅用于未签名本地测试包。

### 2. 构建前端

```bash
cd frontend
npm install
npm run build
```

构建产物在 `frontend/dist`，后端会同源托管。开发模式也可以运行：

```bash
cd frontend
npm run dev
```

## 三、第一次使用流程

1. 启动本机 ComfyUI，例如：

```bash
python main.py --listen 127.0.0.1 --port 8188
```

2. 打开软件，进入 **Servers**：
   - 新增服务器。
   - 连接模式选择 **原生 ComfyUI（默认 http://127.0.0.1:8188）**。
   - Base URL 填 `http://127.0.0.1:8188`。
   - 原生模式通常不需要凭证引用名。
   - 点击“连通测试”。

3. 进入 **设置**：
   - 选择 DeepSeek / 火山 / 百炼 / New API。
   - 填写 Base URL、API Key、默认模型。
   - 点击“测试连接”。
   - 设为默认 Provider。

4. 进入 **本地 Skill**：
   - 导入下载好的 Skill zip、工作流 JSON 或 Markdown 文件。
   - 确认卡片显示“已识别工作流”。

5. 进入 **AI 助手**：
   - 选择 Provider、ComfyUI 服务器和本地 Skill。
   - 输入例如：“用文生图 Skill 生成一张赛博朋克城市夜景，1024x1024。”
   - 模型会调用 `comfy_generate`，完成后在对话中显示图片/视频输出。

## 四、测试与验证

本轮已执行：

- 后端全量测试：`63 passed`。
- 前端测试：`9 passed`。
- 前端生产构建：`npm run build` 成功。
- 本地后端冒烟：
  - `/health` 返回 200。
  - 管理员登录成功。
  - Provider、本地 Skill 列表接口可访问。
  - 未配置 Provider 时助手返回明确错误。
  - `/assistant` 深链返回前端 `index.html`。
- 已新增测试覆盖：
  - Provider 创建、脱敏、默认切换。
  - 本地 Skill zip/JSON 导入解析。
  - 原生 ComfyUI 提交、轮询、下载输出。
  - ComfyUI 工作流参数注入。

## 五、当前边界与下一步

1. **没有做在线 Skill 市场**：按确认，第一版只支持本地文件包导入。
2. **真实外部端到端尚未验证**：需要有效 DeepSeek/火山/百炼 Key、可运行的 ComfyUI 8188 和含输出节点的工作流。
3. **模型必须支持 function calling/工具调用**：不同平台和模型的工具能力不同；若模型不支持工具，助手无法自动调用 ComfyUI。
4. **视频生成依赖 ComfyUI 工作流和节点**：后端会解析 `images/gifs/videos` 输出，但具体视频节点、编码和文件格式仍需真实工作流验证。
5. **Windows v0.2.0 安装包尚未重新构建**：本轮先完成代码、测试和本地冒烟；确认体验后再重新打包 Electron。
6. **Mac 仅用于测试**：按既有偏好，不在 Mac 上改代码；本轮代码在云主机 Linux 环境完成。
