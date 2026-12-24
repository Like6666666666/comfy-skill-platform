import { FormEvent, useEffect, useState } from 'react';
import { api, ApiError } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../components/StatusBadge';
import { EmptyState, ErrorState, LoadingState, PageHeader } from '../components/StateViews';
import { formatDateTime, shortId } from '../utils/format';
import type { LlmToken, LlmTokenCreated, TokenUsage } from '../types';

interface TokenFormState {
  name: string;
  subject_type: string;
  subject_id: string;
  purpose: string;
  gateway_credential_ref: string;
  quota_limit: string;
  expires_at: string;
}

const EMPTY_FORM: TokenFormState = {
  name: '',
  subject_type: 'agent',
  subject_id: '',
  purpose: '',
  gateway_credential_ref: '',
  quota_limit: '',
  expires_at: '',
};

export function TokensPage() {
  const { hasRole } = useAuth();
  const [tokens, setTokens] = useState<LlmToken[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState<TokenFormState>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [createdToken, setCreatedToken] = useState<LlmTokenCreated | null>(null);
  const [usageToken, setUsageToken] = useState<LlmToken | null>(null);
  const [usage, setUsage] = useState<TokenUsage[]>([]);
  const [usageLoading, setUsageLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setTokens(await api.tokens.list());
    } catch (err) {
      setError(err instanceof Error ? err.message : '令牌列表加载失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (hasRole('admin')) void load();
  }, [hasRole]);

  if (!hasRole('admin')) {
    return (
      <div className="state-box error-state" role="alert">
        <div className="state-title">无访问权限</div>
        <p>Tokens 管理仅对 admin 角色开放。</p>
      </div>
    );
  }

  const openCreate = () => {
    setForm(EMPTY_FORM);
    setFormError(null);
    setCreateOpen(true);
  };

  const handleCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);
    if (!form.name.trim() || !form.subject_id.trim() || !form.purpose.trim()) {
      setFormError('名称、主体 ID 和用途不能为空');
      return;
    }
    setSaving(true);
    try {
      const result = await api.tokens.create({
        name: form.name.trim(),
        subject_type: form.subject_type,
        subject_id: form.subject_id.trim(),
        purpose: form.purpose.trim(),
        gateway_credential_ref: form.gateway_credential_ref.trim() || null,
        quota_limit: form.quota_limit ? Number(form.quota_limit) : null,
        expires_at: form.expires_at ? new Date(form.expires_at).toISOString() : null,
      });
      setCreateOpen(false);
      setCreatedToken(result);
      await load();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : '签发失败');
    } finally {
      setSaving(false);
    }
  };

  const handleRevoke = async (token: LlmToken) => {
    if (!window.confirm(`确认吊销令牌「${token.name}」？吊销后不可恢复。`)) return;
    try {
      await api.tokens.revoke(token.id);
      await load();
    } catch (err) {
      window.alert(err instanceof Error ? err.message : '吊销失败');
    }
  };

  const openUsage = async (token: LlmToken) => {
    setUsageToken(token);
    setUsage([]);
    setUsageLoading(true);
    try {
      setUsage(await api.tokens.usage(token.id));
    } catch (err) {
      window.alert(err instanceof Error ? err.message : '用量加载失败');
    } finally {
      setUsageLoading(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Tokens"
        description="签发访问本平台 LLM 代理的内部令牌；供应商 Key 仍由 New API 管理。"
        actions={<button className="btn" onClick={openCreate}>签发令牌</button>}
      />
      {loading && <LoadingState />}
      {error && <ErrorState message={error} onRetry={() => void load()} />}
      {!loading && !error && tokens.length === 0 && (
        <EmptyState title="暂无内部令牌" description="为 Agent、Skill 或环境签发令牌，并设置用途、额度和过期时间。" action={<button className="btn" onClick={openCreate}>签发令牌</button>} />
      )}
      {!loading && !error && tokens.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>名称</th><th>主体</th><th>用途</th><th>前缀</th><th>额度/已用</th><th>过期时间</th><th>状态</th><th>操作</th></tr>
            </thead>
            <tbody>
              {tokens.map((token) => {
                const revoked = Boolean(token.revoked_at);
                const expired = token.expires_at ? new Date(token.expires_at).getTime() < Date.now() : false;
                return (
                  <tr key={token.id}>
                    <td><strong>{token.name}</strong><div className="muted">{shortId(token.id)}</div></td>
                    <td>{token.subject_type}<div className="muted">{token.subject_id}</div></td>
                    <td>{token.purpose}</td>
                    <td><code>{token.token_prefix}</code></td>
                    <td>{token.quota_limit ?? '不限'} / {token.used_quota}</td>
                    <td>{formatDateTime(token.expires_at)}</td>
                    <td>
                      {revoked ? <StatusBadge status="canceled" /> : expired ? <StatusBadge status="timeout" /> : <StatusBadge status="succeeded" />}
                    </td>
                    <td>
                      <div className="row-actions">
                        <button className="btn secondary small" onClick={() => void openUsage(token)}>用量</button>
                        {!revoked && <button className="btn danger small" onClick={() => void handleRevoke(token)}>吊销</button>}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <Modal open={createOpen} title="签发内部 LLM 令牌" onClose={() => setCreateOpen(false)} wide>
        <form onSubmit={handleCreate}>
          {formError && <div className="login-error" role="alert">{formError}</div>}
          <div className="form-grid">
            <div className="field"><label>令牌名称</label><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></div>
            <div className="field"><label>主体类型</label>
              <select value={form.subject_type} onChange={(e) => setForm({ ...form, subject_type: e.target.value })}>
                <option value="agent">agent</option><option value="skill">skill</option><option value="environment">environment</option><option value="other">other</option>
              </select>
            </div>
            <div className="field"><label>主体 ID</label><input value={form.subject_id} onChange={(e) => setForm({ ...form, subject_id: e.target.value })} placeholder="agent-001 / skill-id / env-name" required /></div>
            <div className="field"><label>用途</label><input value={form.purpose} onChange={(e) => setForm({ ...form, purpose: e.target.value })} required /></div>
            <div className="field"><label>上游凭证引用（可选）</label><input value={form.gateway_credential_ref} onChange={(e) => setForm({ ...form, gateway_credential_ref: e.target.value })} placeholder="TOKEN_GATEWAY_API_KEY" /></div>
            <div className="field"><label>额度上限（可选）</label><input type="number" min={0} value={form.quota_limit} onChange={(e) => setForm({ ...form, quota_limit: e.target.value })} /></div>
            <div className="field full"><label>过期时间（可选）</label><input type="datetime-local" value={form.expires_at} onChange={(e) => setForm({ ...form, expires_at: e.target.value })} /></div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn secondary" onClick={() => setCreateOpen(false)}>取消</button>
            <button type="submit" className="btn" disabled={saving}>{saving ? '签发中…' : '签发'}</button>
          </div>
        </form>
      </Modal>

      <Modal open={Boolean(createdToken)} title="令牌仅展示一次" onClose={() => setCreatedToken(null)}>
        {createdToken && (
          <div>
            <p className="muted">请立即复制并安全保存。关闭后后端只保留哈希和短前缀，无法再次查看明文。</p>
            <div className="copy-token" data-testid="created-token">{createdToken.token}</div>
            <div className="modal-footer">
              <button className="btn" onClick={() => navigator.clipboard?.writeText(createdToken.token)}>复制</button>
              <button className="btn secondary" onClick={() => setCreatedToken(null)}>我已保存</button>
            </div>
          </div>
        )}
      </Modal>

      <Modal open={Boolean(usageToken)} title={`令牌用量：${usageToken?.name || ''}`} onClose={() => setUsageToken(null)} wide>
        {usageLoading ? <LoadingState /> : usage.length === 0 ? <EmptyState title="暂无调用记录" /> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>时间</th><th>模型</th><th>状态</th><th>HTTP</th><th>耗时</th><th>Token</th><th>错误</th></tr></thead>
              <tbody>
                {usage.map((item) => (
                  <tr key={item.id}>
                    <td>{formatDateTime(item.created_at)}</td><td>{item.model}</td><td><StatusBadge status={item.status} /></td>
                    <td>{item.http_status ?? '—'}</td><td>{item.latency_ms ?? '—'} ms</td>
                    <td>{item.total_tokens ?? '—'}</td><td>{item.error_code || item.error_message || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Modal>
    </>
  );
}
