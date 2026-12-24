# ComfySkill Platform Admin Frontend

React 18 + Vite 5 + TypeScript + React Router 6 管理前端，用于管理 ComfyUI 服务器、Skill、任务、内部 LLM 令牌与审计日志。

## 启动

```bash
cd frontend
npm install
npm run dev
```

开发服务器默认监听 `http://127.0.0.1:5173`，`/api` 与 `/health` 由 Vite 代理到后端：

```bash
VITE_BACKEND_TARGET=http://127.0.0.1:8000 npm run dev
```

生产构建：

```bash
npm run build
npm run preview
```

可选环境变量：

| 变量 | 说明 |
| --- | --- |
| `VITE_API_BASE_URL` | API 基础地址。默认空字符串，表示使用同源相对路径 `/api/v1`；也可配置为 `http://api.example.com`。 |
| `VITE_BACKEND_TARGET` | 仅 Vite 开发代理使用，默认 `http://127.0.0.1:8000`。 |

前端只保存平台登录令牌到 `sessionStorage`，不保存 New API / ComfyUI 供应商 Key。

## 页面与 API 对接表

| 页面 | 路由 | 权限 | 主要 API |
| --- | --- | --- | --- |
| 登录 | `/login` | 公开 | `POST /api/v1/auth/login`、`GET /api/v1/auth/me` |
| Jobs | `/jobs` | 登录用户 | `GET /api/v1/jobs`、`GET /api/v1/jobs/{id}`、`GET /api/v1/jobs/{id}/events`、`POST /api/v1/jobs/{id}/cancel` |
| Skills | `/skills` | 登录用户；写操作由后端 RBAC 控制 | `GET/POST/PUT/DELETE /api/v1/skills`、`POST /api/v1/skills/import-workflow`、`GET /api/v1/skills/{id}/dependencies`、`POST /api/v1/skills/{id}/invoke`、`POST /api/v1/skills/{id}/submit` |
| Servers | `/servers` | admin | `GET/POST/PUT/DELETE /api/v1/servers`、`POST /api/v1/servers/{id}/health` |
| Tokens | `/tokens` | admin | `GET/POST /api/v1/tokens`、`POST /api/v1/tokens/{id}/revoke`、`GET /api/v1/tokens/{id}/usage` |
| Audit | `/audit` | 登录用户；数据范围由后端控制 | `GET /api/v1/audit`、`GET /api/v1/audit/llm` |
| Settings | `/settings` | 登录用户 | `GET /health`、`GET /api/v1/gateway/health`、`GET /api/v1/auth/me` |

## 交互与状态约定

- 登录成功后保存平台 JWT；API 客户端自动附加 `Authorization: Bearer <token>`。
- 任意请求返回 401 时清除本地令牌并回到登录页。
- `admin` 可访问 Servers 与 Tokens；`operator`、`viewer` 看不到对应导航，直接访问路由也会被前端守卫拦截。后端仍会执行最终 RBAC 校验。
- Jobs 列表每 4 秒自动刷新；活动任务详情每 1.5 秒轮询任务状态与事件，终态后停止。后端已提供 SSE，但浏览器 `EventSource` 不便携带 Authorization header，因此当前前端优先使用轮询。
- 所有列表页均包含加载态、空状态、错误态与重试入口；弹窗支持 Escape 关闭和遮罩关闭。
- 表单错误优先展示后端返回的 `message`，并保留 `code` 与 `request_id` 到 `ApiError`，便于与后端错误码对应。

## 测试

```bash
npm test
```

当前组件测试覆盖：

- 登录成功保存令牌、登录失败展示后端错误；
- Skills 创建表单提交 JSON Schema、同步测试调用并展示输出；
- Jobs 打开详情并展示事件时间线；
- Tokens 对 viewer 隐藏、admin 可查看列表。

测试使用 Vitest + jsdom + Testing Library，API 层通过 `vi.mock('../api/client')` 注入，不依赖真实后端。

## 手工验收闭环

1. 启动后端与前端，使用 seed 账号登录。
2. 进入 Skills，创建一个 Skill 并填写 `args_schema`、`defaults` 与工作流配置。
3. 在 Skills 列表点击“测试调用”，确认同步返回 `succeeded` 或可查看标准化错误。
4. 进入 Jobs，打开对应任务，查看状态、事件时间线、输出和错误。
5. 进入 Audit，按 `job_id`、`skill_id` 或动作筛选审计记录。
6. 使用 viewer 账号确认 Tokens 与 Servers 入口不可见；直接访问 `/tokens` 也显示无权限。

## 安全边界

- 不在前端代码、`localStorage`、`sessionStorage` 中保存供应商 Key。
- Tokens 页面签发的是本平台内部 LLM 令牌；明文只在创建响应中展示一次，后端仅保存哈希与短前缀。
- 前端不拼接 shell 命令，也不直接访问 ComfyUI 8188 端口；所有外部调用均经过后端。
- 生产环境应通过 HTTPS、后端 CORS 白名单和反向代理访问，不应把 Vite 开发服务器直接暴露到公网。
