import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { ErrorState, LoadingState, PageHeader } from '../components/StateViews';
import { formatDateTime } from '../utils/format';
import type { ModelProvider, ModelProviderTestResult } from '../types';

interface ProviderFormState {
  name: string;
  vendor: string;
  mode: string;
  base_url: string;
  api_key: string;
  default_model: string;
  is_default: boolean;
  enabled: boolean;
}

const EMPTY_FORM: ProviderFormState = {
  name: '',
  vendor: 'deepseek',
  mode: 'direct',
  base_url: 'https://api.deepseek.com/v1',
  api_key: '',
  default_model: 'deepseek-chat',
  is_default: true,
  enabled: true,
};

const VENDOR_PRESETS: Record<string, { base_url: string; default_model: string; mode: string }> = {
  deepseek: { base_url: 'https://api.deepseek.com/v1', default_model: 'deepseek-chat', mode: 'direct' },
  volcengine: { base_url: 'https://ark.cn-beijing.volces.com/api/v3', default_model: 'ep-xxxxxxxx', mode: 'direct' },
  bailian: { base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', default_model: 'qwen-plus', mode: 'direct' },
  newapi: { base_url: 'http://127.0.0.1:3000/v1', default_model: 'gpt-4o-mini', mode: 'gateway' },
  openai_compatible: { base_url: 'https://api.openai.com/v1', default_model: 'gpt-4o-mini', mode: 'direct' },
};

export function SettingsPage() {
  const { user, hasRole } = useAuth();
  const isAdmin = hasRole('admin');
  const [health, setHealth] = useState<string>('');
  const [gateway, setGateway] = useState<string>('');
  const [providers, setProviders] = useState<ModelProvider[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState<ProviderFormState>(EMPTY_FORM);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [formMessage, setFormMessage] = useState<string | null>(null);
  const [testLoadingId, setTestLoadingId] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, ModelProviderTestResult>>({});

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const results = await Promise.allSettled([
        api.health(),
        api.gatewayHealth(),
        isAdmin ? api.modelProviders.list() : Promise.resolve([]),
      ]);
      setHealth(results[0].status === 'fulfilled' ? results[0].value.status : '不可用');
      setGateway(results[1].status === 'fulfilled' ? results[1].value.status : '未启用或不可用');
      if (results[2].status === 'fulfilled') setProviders(results[2].value);
    } catch (err) {
      setError(err instanceof Error ? err.message : '设置加载失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [isAdmin]);

  const updateForm = <K extends keyof ProviderFormState>(key: K, value: ProviderFormState[K]) => {
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  const applyVendorPreset = (vendor: string) => {
    const preset = VENDOR_PRESETS[vendor];
    setForm((prev) => ({
      ...prev,
      vendor,
      mode: preset.mode,
      base_url: preset.base_url,
      default_model: preset.default_model,
    }));
  };

  const resetForm = () => {
    setForm(EMPTY_FORM);
    setEditingId(null);
    setFormMessage(null);
  };

  const startEdit = (provider: ModelProvider) => {
    setEditingId(provider.id);
    setForm({
      name: provider.name,
      vendor: provider.vendor,
      mode: provider.mode,
      base_url: provider.base_url,
      api_key: '',
      default_model: provider.default_model,
      is_default: provider.is_default,
      enabled: provider.enabled,
    });
    setFormMessage('正在编辑；API Key 留空表示不修改。');
  };

  const saveProvider = async () => {
    if (!form.name.trim() || !form.base_url.trim() || !form.default_model.trim()) {
      setFormMessage('请填写名称、Base URL 和默认模型。');
      return;
    }
    setSaving(true);
    setFormMessage(null);
    try {
      const payload = {
        name: form.name.trim(),
        vendor: form.vendor,
        mode: form.mode,
        base_url: form.base_url.trim(),
        default_model: form.default_model.trim(),
        is_default: form.is_default,
        enabled: form.enabled,
      };
      if (form.api_key.trim()) {
        Object.assign(payload, { api_key: form.api_key.trim() });
      }
      if (editingId) {
        await api.modelProviders.update(editingId, payload);
        setFormMessage('Provider 已更新。');
      } else {
        await api.modelProviders.create(payload);
        setFormMessage('Provider 已创建。');
      }
      await load();
      resetForm();
    } catch (err) {
      setFormMessage(err instanceof Error ? err.message : '保存失败');
    } finally {
      setSaving(false);
    }
  };

  const testProvider = async (providerId: string) => {
    setTestLoadingId(providerId);
    try {
      const result = await api.modelProviders.test(providerId);
      setTestResults((prev) => ({ ...prev, [providerId]: result }));
    } catch (err) {
      setTestResults((prev) => ({
        ...prev,
        [providerId]: { ok: false, status: 'request_failed', latency_ms: null, models: [], message: err instanceof Error ? err.message : '测试失败' },
      }));
    } finally {
      setTestLoadingId(null);
    }
  };

  const removeProvider = async (provider: ModelProvider) => {
    if (!window.confirm(`确定删除模型 Provider「${provider.name}」吗？`)) return;
    await api.modelProviders.remove(provider.id);
    if (editingId === provider.id) resetForm();
    await load();
  };

  if (loading) return <LoadingState label="正在加载设置…" />;
  if (error) return <ErrorState message={error} onRetry={() => void load()} />;

  return (
    <>
      <PageHeader title="设置" description="接入模型平台、查看运行状态与本地安全边界。" />

      {isAdmin && (
        <section className="panel">
          <h2 className="panel-title">模型 Provider（DeepSeek / 火山 / 百炼 / New API）</h2>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="provider-name">显示名称</label>
              <input id="provider-name" value={form.name} onChange={(e) => updateForm('name', e.target.value)} placeholder="例如：DeepSeek 主力" />
            </div>
            <div className="field">
              <label htmlFor="provider-vendor">平台类型</label>
              <select id="provider-vendor" value={form.vendor} onChange={(e) => applyVendorPreset(e.target.value)}>
                <option value="deepseek">DeepSeek 直连</option>
                <option value="volcengine">火山方舟直连</option>
                <option value="bailian">阿里百炼直连</option>
                <option value="newapi">New API / One API 网关</option>
                <option value="openai_compatible">OpenAI 兼容接口</option>
                <option value="custom">自定义</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="provider-mode">接入模式</label>
              <select id="provider-mode" value={form.mode} onChange={(e) => updateForm('mode', e.target.value)}>
                <option value="direct">直连 Provider</option>
                <option value="gateway">New API 网关模式</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="provider-model">默认模型</label>
              <input id="provider-model" value={form.default_model} onChange={(e) => updateForm('default_model', e.target.value)} placeholder="deepseek-chat / qwen-plus / ep-xxx" />
            </div>
            <div className="field full">
              <label htmlFor="provider-base-url">Base URL</label>
              <input id="provider-base-url" value={form.base_url} onChange={(e) => updateForm('base_url', e.target.value)} placeholder="https://api.deepseek.com/v1" />
            </div>
            <div className="field full">
              <label htmlFor="provider-key">API Key{editingId ? '（留空表示不修改）' : ''}</label>
              <input id="provider-key" type="password" autoComplete="off" value={form.api_key} onChange={(e) => updateForm('api_key', e.target.value)} placeholder="sk-..." />
            </div>
            <div className="field">
              <label className="checkbox-label">
                <input type="checkbox" checked={form.is_default} onChange={(e) => updateForm('is_default', e.target.checked)} />
                设为默认 Provider
              </label>
            </div>
            <div className="field">
              <label className="checkbox-label">
                <input type="checkbox" checked={form.enabled} onChange={(e) => updateForm('enabled', e.target.checked)} />
                启用
              </label>
            </div>
          </div>
          <div className="toolbar">
            <button type="button" className="btn" disabled={saving} onClick={() => void saveProvider()}>{saving ? '保存中…' : editingId ? '保存修改' : '添加 Provider'}</button>
            {editingId && <button type="button" className="btn ghost" onClick={resetForm}>取消编辑</button>}
          </div>
          {formMessage && <div className="inline-message">{formMessage}</div>}

          <div className="table-wrap" style={{ marginTop: 16 }}>
            <table>
              <thead>
                <tr><th>名称</th><th>平台/模式</th><th>Base URL</th><th>模型</th><th>Key</th><th>状态</th><th>操作</th></tr>
              </thead>
              <tbody>
                {providers.map((provider) => {
                  const test = testResults[provider.id];
                  return (
                    <tr key={provider.id}>
                      <td>{provider.name}{provider.is_default && <span className="badge">默认</span>}</td>
                      <td>{provider.vendor} / {provider.mode}</td>
                      <td>{provider.base_url}</td>
                      <td>{provider.default_model}</td>
                      <td>{provider.api_key_masked || '未设置'}</td>
                      <td>{provider.enabled ? '启用' : '停用'}</td>
                      <td>
                        <div className="toolbar" style={{ marginBottom: 0 }}>
                          <button type="button" className="btn secondary small" onClick={() => startEdit(provider)}>编辑</button>
                          <button type="button" className="btn secondary small" disabled={testLoadingId === provider.id} onClick={() => void testProvider(provider.id)}>
                            {testLoadingId === provider.id ? '测试中' : '测试连接'}
                          </button>
                          <button type="button" className="btn danger small" onClick={() => void removeProvider(provider)}>删除</button>
                        </div>
                        {test && (
                          <div className={`test-result ${test.ok ? 'ok' : 'fail'}`}>
                            {test.ok ? `成功 ${test.latency_ms ?? ''}ms：${test.message}` : `失败：${test.message}`}
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
                {providers.length === 0 && (
                  <tr><td colSpan={7} className="muted">尚未添加模型 Provider。</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {!isAdmin && (
        <section className="panel">
          <h2 className="panel-title">模型 Provider</h2>
          <p className="muted">模型 API 配置仅管理员可修改；当前账号可在 AI 助手页使用已启用的 Provider。</p>
        </section>
      )}

      <section className="panel">
        <h2 className="panel-title">当前会话</h2>
        <div className="kv-grid">
          <div className="kv"><span>用户名</span><strong>{user?.username}</strong></div>
          <div className="kv"><span>角色</span><strong>{user?.role_name || user?.role_id}</strong></div>
          <div className="kv"><span>用户 ID</span><strong>{user?.id}</strong></div>
          <div className="kv"><span>最近登录</span><strong>{formatDateTime(user?.last_login_at)}</strong></div>
        </div>
      </section>
      <section className="panel">
        <h2 className="panel-title">服务状态</h2>
        <div className="kv-grid">
          <div className="kv"><span>后端健康检查</span><strong>{health}</strong></div>
          <div className="kv"><span>Token 网关健康检查</span><strong>{gateway}</strong></div>
          <div className="kv"><span>API Base URL</span><strong>{import.meta.env.VITE_API_BASE_URL || '同源 /api/v1（Vite 代理）'}</strong></div>
          <div className="kv"><span>任务更新方式</span><strong>前端轮询 + 后端 SSE 接口预留</strong></div>
        </div>
      </section>
      <section className="panel">
        <h2 className="panel-title">安全边界</h2>
        <ul className="muted" style={{ lineHeight: 1.9, paddingLeft: 18 }}>
          <li>桌面本地版会把 Provider Key 保存在本机 SQLite；界面只显示脱敏值，生产/多人部署应改用环境变量或密钥管理。</li>
          <li>平台登录令牌仅保存在浏览器 sessionStorage，关闭标签页后失效。</li>
          <li>原生 ComfyUI 8188 通常无内置鉴权，只应绑定 127.0.0.1 或可信内网，不要直接暴露公网。</li>
          <li>Servers 页面只保存 credential_ref 引用名，不接收或展示真实 Bearer Token。</li>
          <li>Tokens 页面签发的是本平台内部 LLM 令牌；明文仅在创建成功后展示一次。</li>
        </ul>
      </section>
    </>
  );
}
