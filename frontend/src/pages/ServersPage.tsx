import { FormEvent, useEffect, useState } from 'react';
import { api, ApiError } from '../api/client';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../components/StatusBadge';
import { EmptyState, ErrorState, LoadingState, PageHeader } from '../components/StateViews';
import { formatDateTime, shortId } from '../utils/format';
import type { Server, ServerHealth } from '../types';

interface ServerFormState {
  name: string;
  base_url: string;
  credential_ref: string;
  provider_type: 'native' | 'proxy';
  enabled: boolean;
}

const EMPTY_FORM: ServerFormState = {
  name: '',
  base_url: '',
  credential_ref: '',
  provider_type: 'native',
  enabled: true,
};

export function ServersPage() {
  const [servers, setServers] = useState<Server[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<ServerFormState>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [healthMap, setHealthMap] = useState<Record<string, ServerHealth>>({});
  const [testingId, setTestingId] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setServers(await api.servers.list());
    } catch (err) {
      setError(err instanceof Error ? err.message : '服务器列表加载失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const openCreate = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setFormError(null);
    setModalOpen(true);
  };

  const openEdit = (server: Server) => {
    setEditingId(server.id);
    setForm({
      name: server.name,
      base_url: server.base_url,
      credential_ref: server.credential_ref || '',
      provider_type: server.metadata_json?.provider_type === 'native' ? 'native' : 'proxy',
      enabled: server.enabled,
    });
    setFormError(null);
    setModalOpen(true);
  };

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);
    if (!form.name.trim() || !form.base_url.trim()) {
      setFormError('名称和 Base URL 不能为空');
      return;
    }
    if (!/^https?:\/\//.test(form.base_url.trim())) {
      setFormError('Base URL 必须以 http:// 或 https:// 开头');
      return;
    }
    setSaving(true);
    try {
      const payload = {
        name: form.name.trim(),
        base_url: form.base_url.trim().replace(/\/$/, ''),
        credential_ref: form.credential_ref.trim() || null,
        enabled: form.enabled,
        metadata: { provider_type: form.provider_type },
      };
      if (editingId) {
        await api.servers.update(editingId, payload);
      } else {
        await api.servers.create(payload);
      }
      setModalOpen(false);
      await load();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : '保存失败');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (server: Server) => {
    if (!window.confirm(`确认删除服务器「${server.name}」？`)) return;
    try {
      await api.servers.remove(server.id);
      await load();
    } catch (err) {
      window.alert(err instanceof Error ? err.message : '删除失败');
    }
  };

  const handleHealth = async (server: Server) => {
    setTestingId(server.id);
    try {
      const result = await api.servers.health(server.id);
      setHealthMap((current) => ({ ...current, [server.id]: result }));
      await load();
    } catch (err) {
      window.alert(err instanceof Error ? err.message : '连通性测试失败');
    } finally {
      setTestingId(null);
    }
  };

  return (
    <>
      <PageHeader
        title="Servers"
        description="管理原生 ComfyUI 8188 或 comfy-api-proxy 地址。页面只保存凭证引用名，不保存真实 Token。"
        actions={<button type="button" className="btn" onClick={openCreate}>新增服务器</button>}
      />
      {loading && <LoadingState />}
      {error && <ErrorState message={error} onRetry={() => void load()} />}
      {!loading && !error && servers.length === 0 && (
        <EmptyState title="暂无服务器" description="新增 comfy-api-proxy 地址后可进行连通性测试。" action={<button className="btn" onClick={openCreate}>新增服务器</button>} />
      )}
      {!loading && !error && servers.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>名称</th><th>模式</th><th>Base URL</th><th>凭证引用</th><th>状态</th><th>最近检测</th><th>操作</th>
              </tr>
            </thead>
            <tbody>
              {servers.map((server) => {
                const health = healthMap[server.id];
                return (
                  <tr key={server.id}>
                    <td><strong>{server.name}</strong><div className="muted">{shortId(server.id)}</div></td>
                    <td>
                      <span className="badge">{server.metadata_json?.provider_type === 'native' ? 'native 8188' : 'proxy v2'}</span>
                    </td>
                    <td>{server.base_url}</td>
                    <td>{server.credential_ref || <span className="muted">匿名/无引用</span>}</td>
                    <td>
                      <StatusBadge status={health?.status || server.status} />
                      {health?.latency_ms != null && <div className="muted">{health.latency_ms} ms</div>}
                    </td>
                    <td>{formatDateTime(server.last_checked_at)}</td>
                    <td>
                      <div className="row-actions">
                        <button className="btn secondary small" disabled={testingId === server.id} onClick={() => void handleHealth(server)}>
                          {testingId === server.id ? '测试中…' : '连通测试'}
                        </button>
                        <button className="btn ghost small" onClick={() => openEdit(server)}>编辑</button>
                        <button className="btn danger small" onClick={() => void handleDelete(server)}>删除</button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <Modal open={modalOpen} title={editingId ? '编辑服务器' : '新增服务器'} onClose={() => setModalOpen(false)}>
        <form onSubmit={handleSave}>
          {formError && <div className="login-error" role="alert">{formError}</div>}
          <div className="field">
            <label htmlFor="server-name">名称</label>
            <input id="server-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
          </div>
          <div className="field">
            <label htmlFor="server-mode">连接模式</label>
            <select
              id="server-mode"
              value={form.provider_type}
              onChange={(e) => setForm({ ...form, provider_type: e.target.value as 'native' | 'proxy' })}
            >
              <option value="native">原生 ComfyUI（默认 http://127.0.0.1:8188）</option>
              <option value="proxy">comfy-api-proxy v2（默认 http://127.0.0.1:8189）</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="server-url">Base URL</label>
            <input
              id="server-url"
              value={form.base_url}
              placeholder={form.provider_type === 'native' ? 'http://127.0.0.1:8188' : 'http://127.0.0.1:8189'}
              onChange={(e) => setForm({ ...form, base_url: e.target.value })}
              required
            />
            <span className="hint">
              {form.provider_type === 'native'
                ? '直连 ComfyUI 内置 /prompt、/history、/view；仅建议绑定本机或可信内网。'
                : '指向 comfy-api-proxy v2，不要把公网 8188 直接暴露。'}
            </span>
          </div>
          <div className="field">
            <label htmlFor="server-credential">凭证引用名</label>
            <input id="server-credential" value={form.credential_ref} placeholder={form.provider_type === 'native' ? '通常留空' : 'COMFY_API_TOKEN'} onChange={(e) => setForm({ ...form, credential_ref: e.target.value })} />
            <span className="hint">仅保存环境变量或密钥引用名称；真实 Token 由后端解析。</span>
          </div>
          <label className="checkbox-row">
            <input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />
            启用该服务器
          </label>
          <div className="modal-footer">
            <button type="button" className="btn secondary" onClick={() => setModalOpen(false)}>取消</button>
            <button type="submit" className="btn" disabled={saving}>{saving ? '保存中…' : '保存'}</button>
          </div>
        </form>
      </Modal>
    </>
  );
}
