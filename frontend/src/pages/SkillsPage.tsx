import { FormEvent, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, ApiError } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../components/StatusBadge';
import { EmptyState, ErrorState, LoadingState, PageHeader } from '../components/StateViews';
import { formatDateTime, parseJsonText, prettyJson, shortId } from '../utils/format';
import type { DependencyReport, Job, Server, Skill, SkillAsset, SkillPayload } from '../types';

interface SkillFormState {
  name: string;
  description: string;
  runtime_type: string;
  server_id: string;
  timeout: number;
  max_concurrency: number;
  enabled: boolean;
  argsSchemaText: string;
  defaultsText: string;
  parameterMappingText: string;
}

const EMPTY_FORM: SkillFormState = {
  name: '',
  description: '',
  runtime_type: 'mock',
  server_id: '',
  timeout: 300,
  max_concurrency: 1,
  enabled: true,
  argsSchemaText: '{\n  "type": "object",\n  "required": ["prompt"],\n  "properties": {\n    "prompt": { "type": "string", "minLength": 1 }\n  }\n}',
  defaultsText: '{}',
  parameterMappingText: '{}',
};

export function SkillsPage() {
  const { user, hasRole } = useAuth();
  const navigate = useNavigate();
  const canWrite = hasRole('admin', 'operator');
  const [skills, setSkills] = useState<Skill[]>([]);
  const [servers, setServers] = useState<Server[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [formOpen, setFormOpen] = useState(false);
  const [editingSkill, setEditingSkill] = useState<Skill | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [form, setForm] = useState<SkillFormState>(EMPTY_FORM);
  const [workflowText, setWorkflowText] = useState('{\n  "1": { "class_type": "KSampler", "inputs": {} }\n}');
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [testSkill, setTestSkill] = useState<Skill | null>(null);
  const [testArgsText, setTestArgsText] = useState('{}');
  const [testResult, setTestResult] = useState<Job | null>(null);
  const [testLoading, setTestLoading] = useState(false);
  const [testError, setTestError] = useState<string | null>(null);

  const [depsSkill, setDepsSkill] = useState<Skill | null>(null);
  const [depsReport, setDepsReport] = useState<DependencyReport | null>(null);
  const [depsLoading, setDepsLoading] = useState(false);

  const [optimizeModel, setOptimizeModel] = useState('deepseek-chat');
  const [optimizePrompt, setOptimizePrompt] = useState('');
  const [optimizeLoading, setOptimizeLoading] = useState(false);
  const [optimizeError, setOptimizeError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadedAsset, setUploadedAsset] = useState<SkillAsset | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [skillList, serverList] = await Promise.all([
        api.skills.list(),
        api.servers.list().catch(() => []),
      ]);
      setSkills(skillList);
      setServers(serverList);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Skill 列表加载失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const serverOptions = useMemo(() => servers.map((server) => ({ value: server.id, label: `${server.name} (${server.base_url})` })), [servers]);

  const openCreate = () => {
    setEditingSkill(null);
    setForm(EMPTY_FORM);
    setFormError(null);
    setFormOpen(true);
  };

  const openEdit = (skill: Skill) => {
    setEditingSkill(skill);
    setForm({
      name: skill.name,
      description: skill.description,
      runtime_type: skill.runtime_type,
      server_id: skill.server_id || '',
      timeout: skill.timeout,
      max_concurrency: skill.max_concurrency,
      enabled: skill.enabled,
      argsSchemaText: prettyJson(skill.args_schema),
      defaultsText: prettyJson(skill.defaults),
      parameterMappingText: prettyJson(skill.parameter_mapping || {}),
    });
    setFormError(null);
    setFormOpen(true);
  };

  const buildPayload = (): SkillPayload => {
    const args_schema = parseJsonText(form.argsSchemaText, 'JSON Schema');
    const defaults = parseJsonText(form.defaultsText, '默认参数');
    const parameter_mapping = parseJsonText(form.parameterMappingText, '参数映射');
    if (args_schema.type !== 'object') {
      throw new Error('JSON Schema 顶层必须是 type=object');
    }
    if (
      parameter_mapping !== null &&
      (typeof parameter_mapping !== 'object' || Array.isArray(parameter_mapping))
    ) {
      throw new Error('参数映射必须是 JSON 对象，例如 {"prompt":"6.text"}');
    }
    return {
      name: form.name.trim(),
      description: form.description.trim(),
      args_schema,
      defaults,
      parameter_mapping:
        parameter_mapping && Object.keys(parameter_mapping).length > 0 ? parameter_mapping : null,
      runtime_type: form.runtime_type,
      server_id: form.server_id || null,
      timeout: Number(form.timeout),
      max_concurrency: Number(form.max_concurrency),
      enabled: form.enabled,
    };
  };

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);
    try {
      const payload = buildPayload();
      if (editingSkill) {
        await api.skills.update(editingSkill.id, payload);
      } else {
        await api.skills.create(payload);
      }
      setFormOpen(false);
      await load();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : '保存失败');
    } finally {
      setSaving(false);
    }
  };

  const handleImport = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);
    try {
      const payload = buildPayload();
      const workflow = parseJsonText(workflowText, '工作流 JSON');
      await api.skills.importWorkflow({ ...payload, workflow });
      setImportOpen(false);
      await load();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : '导入失败');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (skill: Skill) => {
    if (!window.confirm(`确认删除 Skill「${skill.name}」？`)) return;
    try {
      await api.skills.remove(skill.id);
      await load();
    } catch (err) {
      window.alert(err instanceof Error ? err.message : '删除失败');
    }
  };

  const openTest = (skill: Skill) => {
    setTestSkill(skill);
    setTestArgsText(prettyJson(skill.defaults || {}));
    setTestResult(null);
    setTestError(null);
    setOptimizePrompt(typeof skill.defaults?.prompt === 'string' ? skill.defaults.prompt : '');
    setOptimizeError(null);
    setUploadError(null);
    setUploadedAsset(null);
  };

  const buildMergedTestArgs = (patch: Record<string, unknown>): Record<string, unknown> => {
    let current: Record<string, unknown> = {};
    try {
      const parsed = parseJsonText(testArgsText, '测试参数');
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        current = parsed as Record<string, unknown>;
      }
    } catch {
      current = {};
    }
    return { ...current, ...patch };
  };

  const mergeTestArgs = (patch: Record<string, unknown>) => {
    setTestArgsText(JSON.stringify(buildMergedTestArgs(patch), null, 2));
  };

  const handleOptimizePrompt = async (): Promise<string | null> => {
    if (!testSkill) return null;
    const prompt = optimizePrompt.trim();
    if (!prompt) {
      setOptimizeError('请先输入需要优化的提示词');
      return null;
    }
    setOptimizeLoading(true);
    setOptimizeError(null);
    try {
      const response = await api.llm.chat({
        model: optimizeModel.trim() || 'deepseek-chat',
        messages: [
          {
            role: 'system',
            content:
              '你是 ComfyUI 提示词优化助手。请把用户输入改写为适合图像/视频生成模型的提示词，保留主体、风格、构图、光线和质量词，只输出优化后的提示词本身。',
          },
          { role: 'user', content: prompt },
        ],
        temperature: 0.7,
      });
      const optimized = response.choices?.[0]?.message?.content?.trim();
      if (!optimized) throw new Error('模型未返回有效提示词');
      setOptimizePrompt(optimized);
      mergeTestArgs({ prompt: optimized });
      return optimized;
    } catch (err) {
      setOptimizeError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : '提示词优化失败');
      return null;
    } finally {
      setOptimizeLoading(false);
    }
  };

  const handleUploadAsset = async () => {
    const file = fileInputRef.current?.files?.[0];
    if (!file) {
      setUploadError('请先选择要上传的文件');
      return;
    }
    setUploading(true);
    setUploadError(null);
    try {
      const asset = await api.skills.uploadAsset(file, true);
      setUploadedAsset(asset);
      if (asset.comfy_input_error) {
        setUploadError(`文件已保存，但复制到 ComfyUI input 失败：${asset.comfy_input_error}`);
      }
    } catch (err) {
      setUploadError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : '文件上传失败');
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const fillAssetIntoArgs = () => {
    if (!uploadedAsset) return;
    mergeTestArgs({ image: uploadedAsset.comfy_input_filename || uploadedAsset.filename });
  };

  const handleInvoke = async (argsOverride?: Record<string, unknown>) => {
    if (!testSkill) return;
    setTestLoading(true);
    setTestError(null);
    setTestResult(null);
    try {
      const args = argsOverride ?? (parseJsonText(testArgsText, '测试参数') as Record<string, unknown>);
      const result = await api.skills.invoke(testSkill.id, args, testSkill.server_id || undefined);
      setTestResult(result);
    } catch (err) {
      setTestError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : '测试调用失败');
    } finally {
      setTestLoading(false);
    }
  };

  const handleOptimizeAndInvoke = async () => {
    if (!testSkill || optimizeLoading || testLoading) return;
    const optimized = await handleOptimizePrompt();
    if (!optimized) return;
    const nextArgs = buildMergedTestArgs({ prompt: optimized });
    await handleInvoke(nextArgs);
  };

  const handleSubmit = async () => {
    if (!testSkill) return;
    setTestLoading(true);
    setTestError(null);
    try {
      const args = parseJsonText(testArgsText, '测试参数');
      const job = await api.skills.submit(testSkill.id, args, testSkill.server_id || undefined);
      navigate(`/jobs?job=${job.id}`);
    } catch (err) {
      setTestError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : '异步提交失败');
    } finally {
      setTestLoading(false);
    }
  };

  const openDependencies = async (skill: Skill) => {
    setDepsSkill(skill);
    setDepsReport(null);
    setDepsLoading(true);
    try {
      setDepsReport(await api.skills.dependencies(skill.id));
    } catch (err) {
      window.alert(err instanceof Error ? err.message : '依赖检查失败');
    } finally {
      setDepsLoading(false);
    }
  };

  const renderTestOutputs = (outputs: unknown[]) =>
    outputs.map((output, index) => {
      if (output && typeof output === 'object') {
        const item = output as Record<string, unknown>;
        const url = typeof item.url === 'string' ? item.url : '';
        const contentType = typeof item.content_type === 'string' ? item.content_type : '';
        const filename = typeof item.filename === 'string' ? item.filename : url;
        if (url && contentType.startsWith('image/')) {
          return <img key={index} src={url} alt={filename} style={{ maxWidth: '100%', marginBottom: 8 }} />;
        }
        if (url && contentType.startsWith('video/')) {
          return <video key={index} src={url} controls style={{ maxWidth: '100%', marginBottom: 8 }} />;
        }
        if (url && contentType.startsWith('audio/')) {
          return <audio key={index} src={url} controls style={{ width: '100%', marginBottom: 8 }} />;
        }
        if (url) {
          return (
            <a key={index} href={url} target="_blank" rel="noreferrer" style={{ display: 'block', marginBottom: 8 }}>
              {filename}
            </a>
          );
        }
      }
      return <pre key={index} className="json-view">{prettyJson(output)}</pre>;
    });

  return (
    <>
      <PageHeader
        title="Skills"
        description="将 ComfyUI 工作流封装为带 JSON Schema 的可调用 Skill。"
        actions={canWrite && (
          <>
            <button type="button" className="btn secondary" onClick={() => setImportOpen(true)}>导入工作流</button>
            <button type="button" className="btn" onClick={openCreate}>创建 Skill</button>
          </>
        )}
      />

      {loading && <LoadingState />}
      {error && <ErrorState message={error} onRetry={() => void load()} />}
      {!loading && !error && skills.length === 0 && (
        <EmptyState title="暂无 Skill" description="创建 Skill 或导入 ComfyUI 工作流后开始测试调用。" action={canWrite && <button className="btn" onClick={openCreate}>创建 Skill</button>} />
      )}

      {!loading && !error && skills.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>名称</th><th>运行时</th><th>服务器</th><th>状态</th><th>超时/并发</th><th>更新时间</th><th>操作</th></tr>
            </thead>
            <tbody>
              {skills.map((skill) => (
                <tr key={skill.id}>
                  <td><strong>{skill.name}</strong><div className="muted">{shortId(skill.id)} · v{skill.version}</div></td>
                  <td>{skill.runtime_type}</td>
                  <td>{skill.server_id ? shortId(skill.server_id) : <span className="muted">默认</span>}</td>
                  <td><StatusBadge status={skill.enabled ? 'succeeded' : 'canceled'} />{!skill.enabled && <div className="muted">已停用</div>}</td>
                  <td>{skill.timeout}s / {skill.max_concurrency}</td>
                  <td>{formatDateTime(skill.updated_at)}</td>
                  <td>
                    <div className="row-actions">
                      <button className="btn secondary small" onClick={() => openTest(skill)}>测试调用</button>
                      <button className="btn ghost small" onClick={() => void openDependencies(skill)}>依赖</button>
                      {canWrite && <button className="btn ghost small" onClick={() => openEdit(skill)}>编辑</button>}
                      {canWrite && <button className="btn danger small" onClick={() => void handleDelete(skill)}>删除</button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal open={formOpen} title={editingSkill ? '编辑 Skill' : '创建 Skill'} onClose={() => setFormOpen(false)} wide>
        <form onSubmit={handleSave}>
          {formError && <div className="login-error" role="alert">{formError}</div>}
          <div className="form-grid">
            <div className="field"><label>名称</label><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></div>
            <div className="field"><label>运行时</label>
              <select value={form.runtime_type} onChange={(e) => setForm({ ...form, runtime_type: e.target.value })}>
                <option value="mock">mock</option><option value="comfy_api">comfy_api</option><option value="cli">cli</option>
              </select>
            </div>
            <div className="field full"><label>描述</label><textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
            <div className="field">
              <label>Server ID</label>
              {serverOptions.length > 0 ? (
                <select value={form.server_id} onChange={(e) => setForm({ ...form, server_id: e.target.value })}>
                  <option value="">默认服务器</option>
                  {serverOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
              ) : (
                <input value={form.server_id} placeholder="可选，填写 server_id" onChange={(e) => setForm({ ...form, server_id: e.target.value })} />
              )}
            </div>
            <div className="field"><label>超时秒数</label><input type="number" min={1} max={3600} value={form.timeout} onChange={(e) => setForm({ ...form, timeout: Number(e.target.value) })} /></div>
            <div className="field"><label>最大并发</label><input type="number" min={1} max={100} value={form.max_concurrency} onChange={(e) => setForm({ ...form, max_concurrency: Number(e.target.value) })} /></div>
            <label className="checkbox-row"><input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />启用</label>
            <div className="field full"><label>args_schema（JSON Schema）</label><textarea rows={10} value={form.argsSchemaText} onChange={(e) => setForm({ ...form, argsSchemaText: e.target.value })} /></div>
            <div className="field full"><label>defaults（默认参数 JSON）</label><textarea rows={5} value={form.defaultsText} onChange={(e) => setForm({ ...form, defaultsText: e.target.value })} /></div>
            <div className="field full">
              <label>parameter_mapping（参数 → ComfyUI 节点字段映射）</label>
              <textarea
                rows={5}
                value={form.parameterMappingText}
                onChange={(e) => setForm({ ...form, parameterMappingText: e.target.value })}
                placeholder='{"prompt":"6.text","seed":"3.seed","width":"5.width"}'
              />
              <small className="muted">键是 Skill 参数名，值是 ComfyUI API JSON 中的“节点ID.字段名”。</small>
            </div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn secondary" onClick={() => setFormOpen(false)}>取消</button>
            <button type="submit" className="btn" disabled={saving}>{saving ? '保存中…' : '保存'}</button>
          </div>
        </form>
      </Modal>

      <Modal open={importOpen} title="导入工作流并创建 Skill" onClose={() => setImportOpen(false)} wide>
        <form onSubmit={handleImport}>
          {formError && <div className="login-error" role="alert">{formError}</div>}
          <div className="form-grid">
            <div className="field"><label>Skill 名称</label><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></div>
            <div className="field"><label>运行时</label>
              <select value={form.runtime_type} onChange={(e) => setForm({ ...form, runtime_type: e.target.value })}>
                <option value="mock">mock</option><option value="comfy_api">comfy_api</option><option value="cli">cli</option>
              </select>
            </div>
            <div className="field full"><label>描述</label><textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
            <div className="field full"><label>ComfyUI 工作流 JSON</label><textarea rows={10} value={workflowText} onChange={(e) => setWorkflowText(e.target.value)} /></div>
            <div className="field full"><label>args_schema</label><textarea rows={8} value={form.argsSchemaText} onChange={(e) => setForm({ ...form, argsSchemaText: e.target.value })} /></div>
            <div className="field full"><label>defaults</label><textarea rows={4} value={form.defaultsText} onChange={(e) => setForm({ ...form, defaultsText: e.target.value })} /></div>
            <div className="field full">
              <label>parameter_mapping（参数 → ComfyUI 节点字段映射）</label>
              <textarea
                rows={5}
                value={form.parameterMappingText}
                onChange={(e) => setForm({ ...form, parameterMappingText: e.target.value })}
                placeholder='{"prompt":"6.text","seed":"3.seed"}'
              />
            </div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn secondary" onClick={() => setImportOpen(false)}>取消</button>
            <button type="submit" className="btn" disabled={saving}>{saving ? '导入中…' : '导入并创建'}</button>
          </div>
        </form>
      </Modal>

      <Modal open={Boolean(testSkill)} title={`测试调用：${testSkill?.name || ''}`} onClose={() => setTestSkill(null)} wide>
        {testError && <div className="login-error" role="alert">{testError}</div>}
        <div className="field">
          <label>提示词优化（调用已配置的模型网关）</label>
          <div style={{ display: 'flex', gap: 8, marginBottom: 8 }}>
            <input
              style={{ flex: 1 }}
              value={optimizeModel}
              onChange={(e) => setOptimizeModel(e.target.value)}
              placeholder="模型名，如 deepseek-chat"
            />
            <button
              type="button"
              className="btn secondary"
              disabled={optimizeLoading || testLoading}
              onClick={() => void handleOptimizePrompt()}
            >
              {optimizeLoading ? '优化中…' : '优化并填入 prompt'}
            </button>
            <button
              type="button"
              className="btn"
              disabled={optimizeLoading || testLoading}
              onClick={() => void handleOptimizeAndInvoke()}
            >
              {testLoading ? '调用中…' : '优化并同步调用'}
            </button>
          </div>
          <textarea
            rows={3}
            value={optimizePrompt}
            onChange={(e) => setOptimizePrompt(e.target.value)}
            placeholder="输入原始提示词，优化结果会写入测试参数 prompt"
          />
          {optimizeError && <div className="login-error" role="alert">{optimizeError}</div>}
        </div>
        <div className="field">
          <label>参考文件上传（图片 / 视频 / 音频，可选）</label>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <input ref={fileInputRef} type="file" accept="image/*,video/*,audio/*,.json,.txt" />
            <button
              type="button"
              className="btn secondary"
              disabled={uploading}
              onClick={() => void handleUploadAsset()}
            >
              {uploading ? '上传中…' : '上传到平台'}
            </button>
          </div>
          {uploadError && <div className="login-error" role="alert">{uploadError}</div>}
          {uploadedAsset && (
            <div style={{ marginTop: 8, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <span className="muted">
                已上传：{uploadedAsset.filename}（{uploadedAsset.size_bytes} bytes）
                {uploadedAsset.comfy_input_filename
                  ? `；已复制到 ComfyUI input：${uploadedAsset.comfy_input_filename}`
                  : ''}
              </span>
              <button type="button" className="btn ghost small" onClick={fillAssetIntoArgs}>
                填入 image 参数
              </button>
            </div>
          )}
        </div>
        <div className="field">
          <label>测试参数 JSON</label>
          <textarea rows={10} value={testArgsText} onChange={(e) => setTestArgsText(e.target.value)} />
        </div>
        <div className="row-actions" style={{ marginBottom: 12 }}>
          <button className="btn" disabled={testLoading} onClick={() => void handleInvoke()}>{testLoading ? '执行中…' : '同步测试调用'}</button>
          <button className="btn secondary" disabled={testLoading} onClick={() => void handleSubmit()}>异步提交并查看 Job</button>
        </div>
        {testResult && (
          <div>
            <div className="panel-title">执行结果 <StatusBadge status={testResult.status} /></div>
            {testResult.error && <pre className="json-view">{prettyJson(testResult.error)}</pre>}
            {renderTestOutputs(testResult.outputs)}
          </div>
        )}
      </Modal>

      <Modal open={Boolean(depsSkill)} title={`依赖检查：${depsSkill?.name || ''}`} onClose={() => setDepsSkill(null)}>
        {depsLoading ? <LoadingState label="正在检查模型与节点…" /> : depsReport && (
          <div>
            <div className="panel-title"><StatusBadge status={depsReport.status} /> {depsReport.message}</div>
            <div className="kv-grid">
              <div className="kv"><span>缺失模型</span><strong>{depsReport.missing_models.join(', ') || '无'}</strong></div>
              <div className="kv"><span>缺失节点</span><strong>{depsReport.missing_nodes.join(', ') || '无'}</strong></div>
              <div className="kv"><span>可用模型</span><strong>{depsReport.available_models.join(', ') || '无'}</strong></div>
              <div className="kv"><span>可用节点</span><strong>{depsReport.available_nodes.join(', ') || '无'}</strong></div>
            </div>
          </div>
        )}
      </Modal>
    </>
  );
}
