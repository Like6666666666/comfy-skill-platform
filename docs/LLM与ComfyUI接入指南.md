# LLM、Skill、文件上传与 ComfyUI 接入指南（v0.1.2 初步版）

## 1. 桌面版登录账户

Windows 桌面测试包首次启动后的本地平台账号是：

- 用户名：`admin`
- 密码：`admin12345`

这是平台自身 SQLite 数据库的管理员账号，不是 New API、ComfyUI 或模型供应商的 Key。登录后请尽快修改密码。

> 未签名安装包在开启 Windows 11 智能应用控制（SAC）的机器上可能被直接拦截；SAC 没有“仍要运行”的单应用例外，测试机需要关闭 SAC、使用虚拟机，或后续使用代码签名安装包。

## 2. 当前完整链路

```text
桌面/浏览器 UI
  → FastAPI 平台鉴权（JWT / 平台 API Key / LLM 内部 Token）
  → /api/v1/llm/chat/completions
  → New API / One API 或 OpenAI 兼容网关
  → DeepSeek / OpenAI / 其他模型平台

Skills 测试弹窗
  → 提示词优化（LLM）
  → 测试参数 JSON
  → Skill invoke / submit
  → 参数映射 parameter_mapping
  → comfy-api-proxy v2
  → ComfyUI 工作流（图像/视频）
```

本轮已经补齐的是“最小可运行闭环”：

- LLM 代理支持平台 JWT/API Key，也支持 LLM 内部 Token。
- ComfyUI 服务器可从数据库 `servers` 表读取，并按 `credential_ref` 解析环境变量密钥。
- Skill 表单支持编辑 `parameter_mapping`，把用户输入写入 ComfyUI 节点字段。
- Skills 测试弹窗支持提示词优化、优化后填入、优化并同步调用。
- 支持上传图片/视频/音频/JSON/TXT 文件，并可复制到本机 ComfyUI `input` 目录。
- 测试结果中的图片、视频、音频输出会尝试直接预览，其他输出显示 JSON。

## 3. 接入其他模型平台 API

### 3.1 推荐方式：New API / One API 网关

平台当前的 LLM 客户端按 OpenAI 兼容协议调用：

- `POST /v1/chat/completions`
- `GET /v1/models`

推荐先部署 New API 或 One API，再在网关里接入 DeepSeek、OpenAI、Claude、通义、豆包等渠道。这样平台不需要为每家供应商单独写适配器，也能统一记录 Token 用量。

在 New API/One API 中完成：

1. 添加模型渠道，例如 DeepSeek、OpenAI 兼容渠道。
2. 确认渠道里的模型名，例如 `deepseek-chat`、`gpt-4o-mini`。
3. 创建一个网关 Token，例如 `sk-xxxxxxxx`。
4. 保证该 Token 可访问 `/v1/chat/completions` 和 `/v1/models`。

然后给平台后端配置环境变量：

```bash
TOKEN_GATEWAY_MOCK=false
TOKEN_GATEWAY_BASE_URL=http://127.0.0.1:3000
TOKEN_GATEWAY_API_KEY=sk-xxxxxxxx
```

重启后端或桌面应用后，在 **Skills → 测试调用 → 提示词优化** 中输入 New API 里的模型名，例如 `deepseek-chat`，即可调用。

### 3.2 直接接 OpenAI 兼容模型服务

如果模型平台本身提供 OpenAI 兼容接口，也可以暂时直接把 `TOKEN_GATEWAY_BASE_URL` 指向该服务根地址，例如：

```bash
TOKEN_GATEWAY_MOCK=false
TOKEN_GATEWAY_BASE_URL=https://api.deepseek.com
TOKEN_GATEWAY_API_KEY=sk-xxxxxxxx
```

注意：当前客户端固定请求 `/v1/chat/completions` 和 `/v1/models`，因此目标服务必须支持这两个路径。生产环境仍建议使用 New API/One API，以便统一渠道、额度、审计和重试。

### 3.3 Tokens 页面的内部令牌是什么

**Tokens** 页面签发的是“本平台 LLM 代理”的内部令牌，用于外部 Agent、脚本或 Skill 调用平台的 `/api/v1/llm/...` 接口；它不是上游模型供应商 Key。

- 前端页面登录后使用平台 JWT，不需要手动粘贴内部 Token。
- 外部程序可使用 Tokens 页面创建的 `sk-...` 令牌调用平台 LLM 代理。
- 上游供应商 Key 应放在 New API 渠道或后端环境变量/密钥管理中，不要硬编码到前端或 Skill JSON。

## 4. 接入 ComfyUI 生成图像或视频

### 4.1 重要：当前对接的是 comfy-api-proxy v2

当前后端 ComfyUI 执行器调用的是 **comfy-api-proxy v2** 协议：

- `GET /api/v2/health`
- `POST /api/v2/jobs`
- `GET /api/v2/jobs/{job_id}`
- `GET /api/v2/assets/.../content`

因此不能把原生 ComfyUI 的 `http://127.0.0.1:8188` 直接填到 Servers 页面。应先在 ComfyUI 前面运行 comfy-api-proxy，例如：

```text
ComfyUI 原生服务：http://127.0.0.1:8188
comfy-api-proxy：http://127.0.0.1:8189
```

### 4.2 配置 ComfyUI 服务器

管理员进入 **Servers → 新增服务器**：

- 名称：例如 `本机 ComfyUI Proxy`
- Base URL：`http://127.0.0.1:8189`
- 凭证引用名：`COMFY_API_TOKEN`
- 启用：勾选

真实 Token 不写进数据库，只写引用名。后端从环境变量读取：

```bash
SKILL_EXECUTOR=comfy_api
COMFY_API_BASE_URL=http://127.0.0.1:8189
COMFY_API_TOKEN=comfy-proxy-token
COMFY_ALLOW_ANONYMOUS=false
```

如果代理只监听本机且明确不使用鉴权，可临时设置：

```bash
COMFY_ALLOW_ANONYMOUS=true
```

生产或局域网访问时必须给代理配置 Token、防火墙或反向代理访问控制，不要把 ComfyUI 原生 8188 直接暴露到公网。

### 4.3 导入工作流并配置参数映射

在 **Skills → 导入工作流** 中导入 ComfyUI 导出的 API JSON。创建或编辑 Skill 时填写 `parameter_mapping`，格式示例：

```json
{
  "prompt": "6.text",
  "negative_prompt": "7.text",
  "seed": "3.seed",
  "width": "5.width",
  "height": "5.height",
  "steps": "3.steps",
  "cfg": "3.cfg"
}
```

含义是：

- 左边 `prompt`、`seed`、`width` 等是平台测试参数名。
- 右边 `6.text` 表示 ComfyUI API JSON 中节点 ID `6` 的 `text` 字段。
- 节点 ID 和字段名必须与你导入的工作流 JSON 一致。

在 Skill 表单中选择对应的 ComfyUI 服务器，然后进入 **测试调用**：

1. 输入原始提示词。
2. 选择模型名并点击“优化并填入 prompt”，或直接点击“优化并同步调用”。
3. 检查测试参数 JSON。
4. 点击“同步测试调用”等待结果，或点击“异步提交并查看 Job”进入任务时间线。

### 4.4 视频生成

视频生成复用同一套 Skill → ComfyUI 工作流执行链路，但还需要：

- ComfyUI 中已安装视频节点和对应模型；
- 导入的工作流包含视频采样、VAE、视频保存/输出节点；
- comfy-api-proxy v2 支持该工作流的任务提交和资产读取。

如果输出资产元数据包含 `url` 和 `content_type=video/*`，前端会尝试显示视频播放器；否则仍可在 Job 详情或输出 JSON 中查看资产信息。

## 5. 上传参考文件

在 **Skills → 测试调用 → 参考文件上传** 中可选择：

- 图片：`png/jpg/jpeg/webp/gif/bmp`
- 视频：`mp4/webm/mov/mkv`
- 音频：`wav/mp3/flac`
- 文本：`json/txt`

默认单文件上限 50MB，可通过 `ASSET_MAX_BYTES` 调整。

上传后：

1. 文件保存到后端 `UPLOAD_STORAGE_DIR`，桌面版默认位于 `<userData>/data/uploads`。
2. 如果配置了 `COMFY_INPUT_DIR`，且上传时允许复制到 ComfyUI input，后端会把文件复制到该目录。
3. 点击“填入 image 参数”，会把 ComfyUI input 文件名写入测试参数，例如 `image`。

本机 ComfyUI 示例：

```bash
COMFY_INPUT_DIR=C:\ComfyUI\input
```

当前限制：文件上传是“平台本地存储 + 可选复制到本机 ComfyUI input 目录”，尚未实现向远程 comfy-api-proxy 上传资产的协议转发。远程 ComfyUI 场景需要后续在上传接口中增加代理资产转发。

## 6. Windows 桌面版如何设置真实服务环境变量

v0.1.2 桌面版默认仍是 Mock：

```text
SKILL_EXECUTOR=mock
TOKEN_GATEWAY_MOCK=true
```

要连接真实 New API 和 ComfyUI，可在 Windows 命令提示符中临时设置后启动：

```bat
set TOKEN_GATEWAY_MOCK=false
set TOKEN_GATEWAY_BASE_URL=http://127.0.0.1:3000
set TOKEN_GATEWAY_API_KEY=sk-xxxxxxxx
set SKILL_EXECUTOR=comfy_api
set COMFY_API_BASE_URL=http://127.0.0.1:8189
set COMFY_API_TOKEN=comfy-proxy-token
set COMFY_INPUT_DIR=C:\ComfyUI\input
"C:\Program Files\ComfySkill Platform\ComfySkill Platform.exe"
```

若希望长期生效，可用 `setx` 写入用户环境变量，然后重新启动应用：

```bat
setx TOKEN_GATEWAY_MOCK false
setx TOKEN_GATEWAY_BASE_URL http://127.0.0.1:3000
setx TOKEN_GATEWAY_API_KEY sk-xxxxxxxx
setx SKILL_EXECUTOR comfy_api
setx COMFY_API_BASE_URL http://127.0.0.1:8189
setx COMFY_API_TOKEN comfy-proxy-token
setx COMFY_INPUT_DIR C:\ComfyUI\input
```

桌面版数据目录：

- 数据库：`<userData>/data/skills.db`
- 工作流：`<userData>/data/workflows`
- 上传文件：`<userData>/data/uploads`
- 后端日志：`<userData>/logs/backend.log`
- Worker 日志：`<userData>/logs/worker.log`

## 7. 服务端/Docker 部署配置

服务端部署时可复制 `backend/.env.example` 为 `.env`，重点配置：

```bash
TOKEN_GATEWAY_MOCK=false
TOKEN_GATEWAY_BASE_URL=http://new-api:3000
TOKEN_GATEWAY_API_KEY=sk-xxxxxxxx

SKILL_EXECUTOR=comfy_api
COMFY_API_BASE_URL=http://comfy-api-proxy:8189
COMFY_API_TOKEN=comfy-proxy-token
COMFY_ALLOW_ANONYMOUS=false

UPLOAD_STORAGE_DIR=/data/uploads
COMFY_INPUT_DIR=/data/comfy-input
ASSET_MAX_BYTES=52428800
```

Docker Compose 中应把 `UPLOAD_STORAGE_DIR`、`COMFY_INPUT_DIR`、`WORKFLOW_STORAGE_DIR` 和 SQLite/PostgreSQL 数据目录挂载到持久化卷。

## 8. 本轮验证结果

- 后端全量测试：`Ran 55 tests ... OK`
- 前端生产构建：`tsc --noEmit && vite build` 成功
- 前端测试：4 个测试文件、9 个用例全部通过

尚未在真实 Windows、真实 New API/One API、真实 comfy-api-proxy 和真实 ComfyUI 上完成端到端冒烟；云主机自动化测试不能替代这些外部服务验证。

## 9. 下一步建议

1. 先启动 New API/One API，确认 `/v1/models` 可访问。
2. 启动 comfy-api-proxy v2，确认 `/api/v2/health` 返回 200。
3. 在 Servers 页面添加代理并做连通测试。
4. 导入一个最简单的文生图工作流，先验证 `prompt`、`seed`、`width`、`height` 映射。
5. 再接入参考图、视频工作流和远程资产上传。
6. 最后把桌面版环境变量配置做成 Settings 页面图形化表单，避免手工设置系统环境变量。
