export type Role = 'admin' | 'operator' | 'viewer';

export interface AuthUser {
  id: string;
  username: string;
  role_id: string;
  role_name?: string;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: AuthUser;
}

export interface Skill {
  id: string;
  name: string;
  description: string;
  workflow_path: string | null;
  args_schema: Record<string, unknown>;
  defaults: Record<string, unknown>;
  parameter_mapping: Record<string, unknown> | null;
  runtime_type: 'mock' | 'comfy_api' | 'cli' | string;
  server_id: string | null;
  timeout: number;
  max_concurrency: number;
  enabled: boolean;
  version: number;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface SkillPayload {
  name: string;
  description?: string;
  workflow_path?: string | null;
  args_schema: Record<string, unknown>;
  defaults?: Record<string, unknown>;
  parameter_mapping?: Record<string, unknown> | null;
  runtime_type?: string;
  server_id?: string | null;
  timeout?: number;
  max_concurrency?: number;
  enabled?: boolean;
}

export interface DependencyReport {
  skill_id: string;
  status: 'available' | 'missing' | 'unknown';
  required_models: string[];
  required_nodes: string[];
  custom_nodes: string[];
  available_models: string[];
  available_nodes: string[];
  missing_models: string[];
  missing_nodes: string[];
  message: string;
}

export interface Job {
  id: string;
  skill_id: string;
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'canceled' | 'timeout' | string;
  input_args: Record<string, unknown>;
  normalized_args: Record<string, unknown>;
  outputs: unknown[];
  error: { code?: string; message?: string; details?: unknown } | null;
  external_job_id: string | null;
  server_id: string | null;
  attempt: number;
  max_attempts: number;
  retry_count: number;
  actor_id: string | null;
  cancel_requested: boolean;
  timeout_seconds: number;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface JobEvent {
  id: string;
  job_id: string;
  event_type: string;
  status: string;
  message: string | null;
  payload: Record<string, unknown>;
  actor_id: string | null;
  created_at: string;
}

export interface Server {
  id: string;
  name: string;
  base_url: string;
  credential_ref: string | null;
  enabled: boolean;
  status: string;
  last_checked_at: string | null;
  metadata_json: Record<string, unknown>;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface ServerHealth {
  server_id: string;
  healthy: boolean;
  status: string;
  latency_ms: number | null;
  checked_at: string | null;
  error: Record<string, unknown> | null;
}

export interface LlmToken {
  id: string;
  name: string;
  subject_type: string;
  subject_id: string;
  purpose: string;
  token_prefix: string;
  gateway_credential_ref: string | null;
  quota_limit: number | null;
  used_quota: number;
  used_tokens: number;
  expires_at: string | null;
  revoked_at: string | null;
  last_used_at: string | null;
  created_by: string | null;
  created_at: string;
}

export interface LlmTokenCreated extends LlmToken {
  token: string;
}

export interface TokenUsage {
  id: string;
  token_id: string | null;
  token_prefix: string | null;
  subject_type: string | null;
  subject_id: string | null;
  purpose: string | null;
  model: string;
  endpoint: string;
  status: string;
  http_status: number | null;
  latency_ms: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  error_code: string | null;
  error_message: string | null;
  request_id: string | null;
  created_at: string;
}

export interface AuditLog {
  id: string;
  actor_type: string;
  actor_id: string | null;
  skill_id: string | null;
  job_id: string | null;
  action: string;
  args_summary: Record<string, unknown>;
  status: string;
  error_code: string | null;
  request_id: string | null;
  ip: string | null;
  created_at: string;
}

export interface HealthResponse {
  status: string;
}

export interface GatewayHealthResponse {
  status: string;
  models?: number;
}

export interface SkillAsset {
  id: string;
  filename: string;
  stored_filename: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
  comfy_input_filename: string | null;
  comfy_input_error: string | null;
}

export interface LlmChatMessage {
  role: 'system' | 'user' | 'assistant' | string;
  content: string;
}

export interface LlmChatCompletionResponse {
  id?: string;
  choices: Array<{
    message: {
      role: string;
      content: string;
    };
  }>;
  usage?: Record<string, number>;
}

export interface ModelProvider {
  id: string;
  name: string;
  vendor: string;
  mode: string;
  base_url: string;
  api_key_masked: string;
  has_api_key: boolean;
  default_model: string;
  is_default: boolean;
  enabled: boolean;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface ModelProviderPayload {
  name: string;
  vendor: string;
  mode: string;
  base_url: string;
  api_key?: string;
  default_model: string;
  is_default?: boolean;
  enabled?: boolean;
  metadata?: Record<string, unknown>;
}

export interface ModelProviderTestResult {
  ok: boolean;
  status: string;
  latency_ms: number | null;
  models: string[];
  message: string;
}

export interface LocalSkillPackage {
  id: string;
  name: string;
  description: string;
  version: string;
  source_filename: string;
  manifest_json: Record<string, unknown>;
  skill_markdown: string;
  workflow_json: Record<string, unknown> | null;
  has_workflow: boolean;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface AssistantChatMessage {
  role: 'user' | 'assistant' | 'system';
  content: string;
}

export interface AssistantToolEvent {
  name: string;
  status: 'success' | 'error' | 'running';
  summary: string;
  details: Record<string, unknown>;
}

export interface AssistantOutput {
  asset_id: string;
  url: string;
  filename: string;
  content_type: string;
  size_bytes: number;
}

export interface AssistantChatResponse {
  reply: string;
  provider_id: string;
  provider_name: string;
  model: string;
  tool_events: AssistantToolEvent[];
  outputs: AssistantOutput[];
}

export interface CanvasGenerateRequest {
  prompt: string;
  negative_prompt?: string;
  provider_id?: string | null;
  server_id?: string | null;
  skill_id?: string | null;
  model?: string | null;
  width?: number;
  height?: number;
  steps?: number;
  cfg?: number;
  seed?: number | null;
  timeout?: number;
  optimize_prompt?: boolean;
}

export interface CanvasOutput {
  asset_id: string;
  url: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  width: number | null;
  height: number | null;
}

export interface CanvasGenerateResponse {
  request_id: string;
  status: string;
  original_prompt: string;
  final_prompt: string;
  negative_prompt: string;
  provider_id: string | null;
  provider_name: string | null;
  model: string | null;
  optimized_by_model: boolean;
  enhance_note: string | null;
  server_id: string;
  server_name: string;
  skill_id: string | null;
  skill_name: string | null;
  workflow_source: string;
  checkpoint: string | null;
  seed: number;
  width: number;
  height: number;
  elapsed_seconds: number;
  outputs: CanvasOutput[];
  workflow_preview: Record<string, unknown> | null;
}

export interface CanvasQuickConnectResponse {
  server: Server;
  health: ServerHealth;
  created: boolean;
}
