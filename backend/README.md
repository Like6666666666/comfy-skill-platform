# ComfyUI Provider Layer

本目录实现 ComfyUI 调用层，通过 `comfy-api-proxy` 的 Comfy API v2 提交、轮询、取消任务并下载产物。

## 配置

复制 `.env.example` 为 `.env`，至少配置：

```bash
COMFY_API_BASE_URL=http://127.0.0.1:8189
COMFY_API_TOKEN=replace-with-comfy-proxy-token
```

`COMFY_API_BASE_URL` 应指向 comfy-api-proxy，不应直接指向 ComfyUI 原生 `8188` 端口。生产环境中 proxy 必须配置 `--token` 或前置鉴权。

## 基本用法

```python
import asyncio
from app.providers.comfy import ComfyClient

async def main():
    async with ComfyClient.from_env() as client:
        health = await client.health_check()
        print(health.to_dict())

        submitted = await client.submit_workflow({
            "1": {"class_type": "KSampler", "inputs": {}}
        })
        result = await client.wait_for_job(submitted.job_id, timeout=300)
        print(result.to_dict())

asyncio.run(main())
```

## 多服务器路由

`ServerConfig` 是未来 `servers` 表行的内存映射；`ServerRegistry` 是数据库适配器的扩展点。当前可使用 `InMemoryServerRegistry` 和 `ComfyClientRouter`：

```python
from app.providers.comfy import ComfyClientRouter, InMemoryServerRegistry, ServerConfig

registry = InMemoryServerRegistry([
    ServerConfig(server_id="gpu-1", base_url="http://comfy-proxy-gpu-1:8189", token="..."),
])
router = ComfyClientRouter(registry)
client = await router.get_client("gpu-1")
```

数据库阶段可新增 `SqlAlchemyServerRegistry`，实现 `ServerRegistry.get()` 与 `list()`，并通过 `credential_ref` 从环境变量、Docker Secrets 或 KMS 解析令牌。

## 测试

```bash
cd backend
python3 -m unittest discover -s tests -v
```

测试使用 `httpx.MockTransport`，不依赖真实 ComfyUI 或网络。

## Skill 层

Skill 层提供 Skill CRUD、工作流导入、JSON Schema 校验、阻塞/非阻塞执行、Jobs、审计日志、依赖检查和 Worker。

### 初始化数据库

开发环境可使用 SQLite：

```bash
cd backend
python -m scripts.init_db
```

生产环境使用 PostgreSQL，设置：

```bash
DATABASE_URL=postgresql+psycopg://user:password@postgres:5432/comfy_skills
```

生产迁移使用 Alembic：

```bash
alembic upgrade head
python -m scripts.seed
```

`python -m scripts.init_db` 仅用于本地 SQLite 快速开发和测试。

### 启动 API

```bash
uvicorn app.main:app --reload
```

主要接口：

- `POST /api/v1/skills`
- `GET /api/v1/skills`
- `GET/PUT/DELETE /api/v1/skills/{skill_id}`
- `POST /api/v1/skills/import-workflow`
- `POST /api/v1/skills/{skill_id}/invoke`
- `POST /api/v1/skills/{skill_id}/submit`
- `GET /api/v1/jobs`
- `GET /api/v1/jobs/{job_id}`
- `POST /api/v1/jobs/{job_id}/cancel`
- `GET /api/v1/skills/{skill_id}/dependencies`
- `GET /api/v1/audit-logs`

### 启动 Worker

```bash
python -m app.skills.worker_main
```

非阻塞 `submit` 会写入 `jobs` 表，Worker 认领 `queued` 任务后执行并更新状态。

### 安全约束

- Skill 参数必须通过 JSON Schema 白名单校验，默认禁止额外字段。
- 工作流文件只保存在 `WORKFLOW_STORAGE_DIR` 受控目录，拒绝绝对路径和 `..` 穿越。
- CLI 执行使用参数数组，不使用 `shell=True`。
- 审计日志对 token、key、secret、password、authorization 等字段脱敏。
- 并发限制、超时、重试、取消和失败状态均写入 `jobs` 表。

## Token 网关层

Token 层将 New API / One API 作为外部 LLM 网关，本系统只负责内部令牌、调用代理、配额和审计，不保存上游供应商 Key。

### 集成边界

- New API 管理面板负责渠道配置、供应商 Key、模型路由和上游令牌管理。
- `api_tokens.gateway_credential_ref` 只保存环境变量名或密钥引用；真实 New API Token 在请求时由 `EnvGatewayCredentialProvider` 或未来的 KMS Provider 解析。
- 本系统签发的内部令牌只保存 SHA-256 哈希和短前缀，明文仅在创建响应中返回一次。
- 本轮不调用未确认的 New API 管理 API 来自动签发上游令牌；上游令牌可先在 New API 面板创建，再通过环境变量或密钥管理注入。
- LLM 调用走 OpenAI 兼容接口：`POST /v1/chat/completions`，并预留 `/v1/models`。

### 本地 Mock 模式

默认 `TOKEN_GATEWAY_MOCK=true`，无需真实 New API：

```bash
TOKEN_GATEWAY_MOCK=true
TOKEN_GATEWAY_BASE_URL=http://127.0.0.1:3000
```

### 接入真实网关

```bash
TOKEN_GATEWAY_MOCK=false
TOKEN_GATEWAY_BASE_URL=http://127.0.0.1:3000
TOKEN_GATEWAY_API_KEY=replace-with-new-api-token
```

`TOKEN_GATEWAY_API_KEY` 只允许来自环境变量、Docker Secrets 或 KMS，禁止写入代码、日志、异常文本或数据库。

### Token API

- `POST /api/v1/tokens`：为 Agent / Skill / 环境签发内部令牌
- `GET /api/v1/tokens`：查询令牌列表
- `GET /api/v1/tokens/{token_id}`：查询令牌详情
- `POST /api/v1/tokens/{token_id}/revoke`：吊销令牌
- `GET /api/v1/tokens/{token_id}/usage`：查询指定令牌调用审计
- `GET /api/v1/usage-logs`：查询全部 LLM 调用审计
- `POST /api/v1/llm/chat/completions`：使用内部令牌代理调用 LLM
- `GET /api/v1/llm/models`：通过网关查询模型
- `GET /api/v1/gateway/health`：网关连通性检查

审计记录包含模型、内部令牌 ID、耗时、状态、HTTP 状态码、prompt/completion/total token 用量、错误码和请求 ID；不记录 Authorization 头或上游 Key。

### 可选 New API Docker Compose

```bash
docker compose -f docker-compose.token-gateway.yml --profile gateway up -d
```

该 Compose 文件只把 New API 的 `3000` 端口绑定到 `127.0.0.1`，生产环境应再通过反向代理、TLS 和访问控制暴露。启动前需在 `.env` 中设置 `NEW_API_DB_PASSWORD`、`NEW_API_SESSION_SECRET` 和 `NEW_API_CRYPTO_SECRET`。

### Token 层测试

```bash
python3 -m unittest discover -s tests/tokens -v
```

测试覆盖成功调用、401、429 重试、超时、额度不足、熔断、内部令牌哈希、过期/吊销、审计落库和密钥不落库。

## 统一编排后端

统一编排层把 Skill、ComfyUI 服务器、工作流、任务事件、平台用户/API Key 和审计聚合到同一 FastAPI 应用中。

### 鉴权与 RBAC

公开接口：

- `GET /health`
- `POST /api/v1/auth/login`

登录成功后返回 JWT，后续请求使用：

```http
Authorization: Bearer <access_token>
```

也可以使用平台 API Key：

```http
Authorization: Bearer sk-platform-...
```

平台 API Key 只在创建时返回一次明文，数据库仅保存 SHA-256 哈希和短前缀。角色权限：

- `viewer`：只读查询；
- `operator`：创建/调用 Skill、提交/取消 Job、管理 Workflow、调用 LLM；
- `admin`：管理用户、平台 API Key、ComfyUI Server 和 LLM 内部 Token。

主要编排接口：

- `GET /api/v1/auth/me`
- `POST/GET /api/v1/auth/api-keys`，`DELETE /api/v1/auth/api-keys/{key_id}`
- `POST/GET /api/v1/users`
- `POST/GET/PUT/DELETE /api/v1/workflows`
- `POST/GET/PUT/DELETE /api/v1/servers`
- `POST /api/v1/servers/{server_id}/health`
- `POST/GET /api/v1/jobs`
- `GET /api/v1/jobs/{job_id}`
- `POST /api/v1/jobs/{job_id}/cancel`
- `GET /api/v1/jobs/{job_id}/events`
- `GET /api/v1/jobs/{job_id}/events/stream`（SSE）
- `GET /api/v1/audit`
- `GET /api/v1/audit/llm`

任务状态机为：`queued -> running -> succeeded/failed/canceled/timeout`。`job_events` 保存每次状态迁移，SSE 接口在终态后关闭。

### 数据库迁移与种子

```bash
cd backend
alembic upgrade head
python -m scripts.seed
```

种子脚本幂等创建 `admin/operator/viewer` 角色和管理员用户。管理员密码来自 `SEED_ADMIN_PASSWORD`；未配置时为新管理员生成一次性随机密码并打印，代码中不保存真实密码。

### Docker Compose

根目录 `docker-compose.yml` 默认启动：

- `api`：FastAPI，启动时执行 `alembic upgrade head` 和 seed；
- `worker`：Skill Worker；
- `postgres`：PostgreSQL 16；
- `redis`：预留 Redis 队列/分布式限流；
- `comfy-api-proxy`：可选 profile `comfy`，默认不启动；
- `new-api`：可选 profile `gateway`，默认不启动。

在仓库根目录执行：

```bash
cp .env.example .env
# 填写 POSTGRES_PASSWORD、PLATFORM_JWT_SECRET、SEED_ADMIN_PASSWORD
docker compose up -d
docker compose --profile gateway up -d new-api
docker compose --profile comfy up -d comfy-api-proxy
```

所有端口默认只绑定 `127.0.0.1`。ComfyUI 原生 `8188` 不得直接暴露公网；`comfy-api-proxy` 必须配置 Bearer Token 或前置鉴权。

### 编排层测试

```bash
python3 -m unittest discover -s tests/integration -v
```

集成测试覆盖健康检查、未认证 401、viewer/operator RBAC、Skill 创建、Job 提交与 Worker 执行、`queued -> running -> succeeded` 事件、审计查询、平台 API Key 登录/吊销、Workflow CRUD、Server 管理员限制和 SSE 终态。
