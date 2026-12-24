import type {
  AssistantChatMessage,
  AssistantChatResponse,
  AuditLog,
  AuthUser,
  CanvasGenerateRequest,
  CanvasGenerateResponse,
  CanvasQuickConnectResponse,
  DependencyReport,
  GatewayHealthResponse,
  HealthResponse,
  Job,
  JobEvent,
  LlmChatCompletionResponse,
  LlmChatMessage,
  LlmToken,
  LlmTokenCreated,
  LocalSkillPackage,
  LoginResponse,
  ModelProvider,
  ModelProviderPayload,
  ModelProviderTestResult,
  Server,
  ServerHealth,
  Skill,
  SkillAsset,
  SkillPayload,
  TokenUsage,
} from '../types';

const TOKEN_STORAGE_KEY = 'comfy_platform_token';
const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;
  requestId?: string;

  constructor(status: number, code: string, message: string, details?: unknown, requestId?: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

export function getAuthToken(): string | null {
  return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setAuthToken(token: string): void {
  window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
}

export function clearAuthToken(): void {
  window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
}

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: () => void): void {
  unauthorizedHandler = handler;
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined | null>;
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const base = API_BASE || window.location.origin;
  const url = new URL(path, base);
  if (query) {
    Object.entries(query).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') {
        url.searchParams.set(key, String(value));
      }
    });
  }
  return API_BASE ? url.toString() : url.pathname + url.search;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const token = getAuthToken();
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (options.body !== undefined && !(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method || 'GET',
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    });
  } catch (error) {
    throw new ApiError(0, 'network_error', '无法连接后端服务，请检查 API 地址或网络');
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  const data = text ? JSON.parse(text) : null;

  if (!response.ok) {
    if (response.status === 401) {
      clearAuthToken();
      unauthorizedHandler?.();
    }
    const body = data as { code?: string; message?: string; details?: unknown; request_id?: string } | null;
    throw new ApiError(
      response.status,
      body?.code || `http_${response.status}`,
      body?.message || `请求失败（${response.status}）`,
      body?.details,
      body?.request_id,
    );
  }

  return data as T;
}

export const api = {
  health: () => request<HealthResponse>('/health'),
  gatewayHealth: () => request<GatewayHealthResponse>('/api/v1/gateway/health'),

  auth: {
    login: (username: string, password: string) =>
      request<LoginResponse>('/api/v1/auth/login', { method: 'POST', body: { username, password } }),
    me: () => request<AuthUser>('/api/v1/auth/me'),
  },

  llm: {
    chat: (payload: {
      model: string;
      messages: LlmChatMessage[];
      temperature?: number;
      max_tokens?: number;
    }) => request<LlmChatCompletionResponse>('/api/v1/llm/chat/completions', { method: 'POST', body: payload }),
  },

  assistant: {
    chat: (payload: {
      message: string;
      history?: AssistantChatMessage[];
      provider_id?: string | null;
      server_id?: string | null;
      local_skill_ids?: string[];
      model?: string | null;
      temperature?: number;
    }) => request<AssistantChatResponse>('/api/v1/assistant/chat', { method: 'POST', body: payload }),
  },

  canvas: {
    generate: (payload: CanvasGenerateRequest) =>
      request<CanvasGenerateResponse>('/api/v1/canvas/generate', { method: 'POST', body: payload }),
    quickConnectLocal: () =>
      request<CanvasQuickConnectResponse>('/api/v1/canvas/quick-connect', { method: 'POST' }),
  },

  modelProviders: {
    list: () => request<ModelProvider[]>('/api/v1/settings/model-providers'),
    create: (payload: ModelProviderPayload) =>
      request<ModelProvider>('/api/v1/settings/model-providers', { method: 'POST', body: payload }),
    update: (id: string, payload: Partial<ModelProviderPayload>) =>
      request<ModelProvider>(`/api/v1/settings/model-providers/${id}`, { method: 'PUT', body: payload }),
    remove: (id: string) => request<void>(`/api/v1/settings/model-providers/${id}`, { method: 'DELETE' }),
    test: (id: string) =>
      request<ModelProviderTestResult>(`/api/v1/settings/model-providers/${id}/test`, { method: 'POST' }),
  },

  localSkills: {
    list: () => request<LocalSkillPackage[]>('/api/v1/local-skills/packages'),
    upload: (file: File, enabled = true) => {
      const form = new FormData();
      form.append('file', file);
      form.append('enabled', String(enabled));
      return request<LocalSkillPackage>('/api/v1/local-skills/packages', { method: 'POST', body: form });
    },
    remove: (id: string) => request<void>(`/api/v1/local-skills/packages/${id}`, { method: 'DELETE' }),
    setEnabled: (id: string, enabled: boolean) =>
      request<LocalSkillPackage>(`/api/v1/local-skills/packages/${id}/enabled`, {
        method: 'PATCH',
        body: { enabled },
      }),
  },

  servers: {
    list: () => request<Server[]>('/api/v1/servers'),
    create: (payload: Partial<Server>) => request<Server>('/api/v1/servers', { method: 'POST', body: payload }),
    update: (id: string, payload: Partial<Server>) =>
      request<Server>(`/api/v1/servers/${id}`, { method: 'PUT', body: payload }),
    remove: (id: string) => request<void>(`/api/v1/servers/${id}`, { method: 'DELETE' }),
    health: (id: string) => request<ServerHealth>(`/api/v1/servers/${id}/health`, { method: 'POST' }),
  },

  skills: {
    list: () => request<Skill[]>('/api/v1/skills'),
    create: (payload: SkillPayload) => request<Skill>('/api/v1/skills', { method: 'POST', body: payload }),
    update: (id: string, payload: Partial<SkillPayload>) =>
      request<Skill>(`/api/v1/skills/${id}`, { method: 'PUT', body: payload }),
    remove: (id: string) => request<void>(`/api/v1/skills/${id}`, { method: 'DELETE' }),
    importWorkflow: (payload: SkillPayload & { workflow: Record<string, unknown> }) =>
      request<Skill>('/api/v1/skills/import-workflow', { method: 'POST', body: payload }),
    dependencies: (id: string) => request<DependencyReport>(`/api/v1/skills/${id}/dependencies`),
    invoke: (id: string, args: Record<string, unknown>, serverId?: string) =>
      request<Job>(`/api/v1/skills/${id}/invoke`, {
        method: 'POST',
        body: { args, server_id: serverId || null },
      }),
    submit: (id: string, args: Record<string, unknown>, serverId?: string) =>
      request<Job>(`/api/v1/skills/${id}/submit`, {
        method: 'POST',
        body: { args, server_id: serverId || null },
      }),
    uploadAsset: (file: File, copyToComfyInput = true) => {
      const form = new FormData();
      form.append('file', file);
      form.append('copy_to_comfy_input', String(copyToComfyInput));
      return request<SkillAsset>('/api/v1/skills/assets/upload', { method: 'POST', body: form });
    },
  },

  jobs: {
    list: (status?: string) => request<Job[]>('/api/v1/jobs', { query: { status, limit: 100 } }),
    get: (id: string) => request<Job>(`/api/v1/jobs/${id}`),
    cancel: (id: string) => request<Job>(`/api/v1/jobs/${id}/cancel`, { method: 'POST' }),
    events: (id: string) => request<JobEvent[]>(`/api/v1/jobs/${id}/events`, { query: { limit: 200 } }),
  },

  tokens: {
    list: () => request<LlmToken[]>('/api/v1/tokens'),
    create: (payload: {
      name: string;
      subject_type: string;
      subject_id: string;
      purpose: string;
      gateway_credential_ref?: string | null;
      quota_limit?: number | null;
      expires_at?: string | null;
    }) => request<LlmTokenCreated>('/api/v1/tokens', { method: 'POST', body: payload }),
    revoke: (id: string) => request<LlmToken>(`/api/v1/tokens/${id}/revoke`, { method: 'POST' }),
    usage: (id: string) => request<TokenUsage[]>(`/api/v1/tokens/${id}/usage`),
  },

  audit: {
    list: (query: { actor_id?: string; action?: string; status?: string; limit?: number } = {}) =>
      request<AuditLog[]>('/api/v1/audit', { query }),
    llm: (query: { token_id?: string; status?: string; limit?: number } = {}) =>
      request<TokenUsage[]>('/api/v1/audit/llm', { query }),
  },
};
