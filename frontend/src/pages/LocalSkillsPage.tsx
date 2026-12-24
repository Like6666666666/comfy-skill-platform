import { useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import { ErrorState, LoadingState, PageHeader } from '../components/StateViews';
import type { LocalSkillPackage } from '../types';

export function LocalSkillsPage() {
  const [packages, setPackages] = useState<LocalSkillPackage[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadMessage, setUploadMessage] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setPackages(await api.localSkills.list());
    } catch (err) {
      setError(err instanceof Error ? err.message : '本地 Skill 加载失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    setUploadMessage(null);
    try {
      await api.localSkills.upload(file, true);
      setUploadMessage(`已导入：${file.name}`);
      if (fileInputRef.current) fileInputRef.current.value = '';
      await load();
    } catch (err) {
      setUploadMessage(err instanceof Error ? err.message : 'Skill 导入失败');
    } finally {
      setUploading(false);
    }
  };

  const toggleEnabled = async (item: LocalSkillPackage) => {
    try {
      const updated = await api.localSkills.setEnabled(item.id, !item.enabled);
      setPackages((prev) => prev.map((pkg) => (pkg.id === updated.id ? updated : pkg)));
    } catch (err) {
      setUploadMessage(err instanceof Error ? err.message : '状态更新失败');
    }
  };

  const remove = async (item: LocalSkillPackage) => {
    if (!window.confirm(`确定删除本地 Skill「${item.name}」吗？本地文件也会被移除。`)) return;
    try {
      await api.localSkills.remove(item.id);
      setPackages((prev) => prev.filter((pkg) => pkg.id !== item.id));
    } catch (err) {
      setUploadMessage(err instanceof Error ? err.message : '删除失败');
    }
  };

  if (loading) return <LoadingState label="正在加载本地 Skill…" />;
  if (error) return <ErrorState message={error} onRetry={() => void load()} />;

  return (
    <>
      <PageHeader title="本地 Skill 库" description="导入下载好的 Skill 文件包；AI 助手只读取本机已导入的包，不连接在线市场。" />

      <section className="panel">
        <div className="toolbar">
          <input
            ref={fileInputRef}
            type="file"
            accept=".zip,.json,.md,.markdown,.txt,.yaml,.yml"
            onChange={(event) => void upload(event.target.files?.[0])}
            disabled={uploading}
          />
          <button type="button" className="btn" disabled={uploading} onClick={() => fileInputRef.current?.click()}>
            {uploading ? '导入中…' : '选择 Skill 文件包'}
          </button>
          <button type="button" className="btn secondary" onClick={() => void load()}>刷新</button>
        </div>
        <p className="muted">
          支持 zip 包、单个 SKILL.md/README.md、JSON 工作流或 YAML/TXT 说明。zip 内建议包含
          <code> SKILL.md </code>、<code>manifest.json</code> 和 <code>workflow.json</code>；
          含 ComfyUI API 图（节点带 class_type）的工作流可被助手用于生成。
        </p>
        {uploadMessage && <div className="inline-message">{uploadMessage}</div>}
      </section>

      {packages.length === 0 ? (
        <section className="panel">
          <h2 className="panel-title">还没有本地 Skill</h2>
          <p className="muted">把下载好的 Skill 压缩包或工作流 JSON 拖入/选择上传即可。导入后可在 AI 助手页选择它。</p>
        </section>
      ) : (
        <div className="skill-card-grid">
          {packages.map((item) => (
            <section key={item.id} className="panel skill-card">
              <div className="skill-card-head">
                <div>
                  <h2 className="panel-title">{item.name}</h2>
                  <p className="muted">{item.description || '暂无描述'}</p>
                </div>
                <label className="switch-label">
                  <input type="checkbox" checked={item.enabled} onChange={() => void toggleEnabled(item)} />
                  <span>{item.enabled ? '已启用' : '已停用'}</span>
                </label>
              </div>
              <div className="kv-grid">
                <div className="kv"><span>版本</span><strong>{item.version}</strong></div>
                <div className="kv"><span>来源文件</span><strong>{item.source_filename}</strong></div>
                <div className="kv"><span>ComfyUI 工作流</span><strong>{item.has_workflow ? '已识别' : '未识别'}</strong></div>
              </div>
              <details>
                <summary>查看 AI 读取内容</summary>
                <pre className="skill-markdown">{item.skill_markdown || '（无 Markdown 说明）'}</pre>
                {item.workflow_json && (
                  <pre className="skill-markdown">{JSON.stringify(item.workflow_json, null, 2).slice(0, 12000)}</pre>
                )}
              </details>
              <div className="toolbar" style={{ marginBottom: 0, marginTop: 12 }}>
                <button type="button" className="btn danger small" onClick={() => void remove(item)}>删除</button>
              </div>
            </section>
          ))}
        </div>
      )}
    </>
  );
}
