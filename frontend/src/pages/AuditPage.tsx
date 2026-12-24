import { useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../components/StatusBadge';
import { EmptyState, ErrorState, LoadingState, PageHeader } from '../components/StateViews';
import { formatDateTime, prettyJson, shortId } from '../utils/format';
import type { AuditLog, TokenUsage } from '../types';

type AuditTab = 'skill' | 'llm';

export function AuditPage() {
  const [tab, setTab] = useState<AuditTab>('skill');
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [usageLogs, setUsageLogs] = useState<TokenUsage[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [action, setAction] = useState('');
  const [status, setStatus] = useState('');
  const [actorId, setActorId] = useState('');
  const [keyword, setKeyword] = useState('');
  const [selected, setSelected] = useState<AuditLog | TokenUsage | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      if (tab === 'skill') {
        setLogs(await api.audit.list({ action: action || undefined, status: status || undefined, actor_id: actorId || undefined }));
      } else {
        setUsageLogs(await api.audit.llm({ status: status || undefined }));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '审计日志加载失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [tab, action, status, actorId]);

  const filteredSkillLogs = useMemo(() => {
    const normalized = keyword.trim().toLowerCase();
    if (!normalized) return logs;
    return logs.filter((log) =>
      [log.action, log.actor_id, log.job_id, log.skill_id, log.request_id, JSON.stringify(log.args_summary)]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(normalized)),
    );
  }, [logs, keyword]);

  const filteredUsageLogs = useMemo(() => {
    const normalized = keyword.trim().toLowerCase();
    if (!normalized) return usageLogs;
    return usageLogs.filter((log) =>
      [log.model, log.token_prefix, log.token_id, log.purpose, log.error_code, log.request_id]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(normalized)),
    );
  }, [usageLogs, keyword]);

  return (
    <>
      <PageHeader title="Audit" description="查看 Skill 调用、HTTP 写操作和 LLM 调用审计；敏感字段已由后端脱敏。" />
      <div className="tabs">
        <button className={`tab ${tab === 'skill' ? 'active' : ''}`} onClick={() => setTab('skill')}>Skill / HTTP 审计</button>
        <button className={`tab ${tab === 'llm' ? 'active' : ''}`} onClick={() => setTab('llm')}>LLM 用量</button>
      </div>

      <section className="panel">
        <div className="toolbar">
          {tab === 'skill' && (
            <>
              <div className="field" style={{ margin: 0, minWidth: 180 }}>
                <label htmlFor="audit-action">动作</label>
                <input id="audit-action" value={action} placeholder="skill.submit / http.post..." onChange={(e) => setAction(e.target.value)} />
              </div>
              <div className="field" style={{ margin: 0, minWidth: 150 }}>
                <label htmlFor="audit-actor">Actor ID</label>
                <input id="audit-actor" value={actorId} onChange={(e) => setActorId(e.target.value)} />
              </div>
            </>
          )}
          <div className="field" style={{ margin: 0, minWidth: 140 }}>
            <label htmlFor="audit-status">状态</label>
            <select id="audit-status" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">全部</option>
              <option value="success">success</option>
              <option value="failed">failed</option>
              <option value="queued">queued</option>
              <option value="succeeded">succeeded</option>
            </select>
          </div>
          <div className="field" style={{ margin: 0, minWidth: 220 }}>
            <label htmlFor="audit-keyword">关键词</label>
            <input id="audit-keyword" value={keyword} placeholder="job_id / request_id / model..." onChange={(e) => setKeyword(e.target.value)} />
          </div>
          <button className="btn secondary" onClick={() => void load()}>查询</button>
        </div>
      </section>

      {loading && <LoadingState />}
      {error && <ErrorState message={error} onRetry={() => void load()} />}

      {!loading && !error && tab === 'skill' && (
        filteredSkillLogs.length === 0 ? <EmptyState title="暂无审计记录" /> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>时间</th><th>Actor</th><th>动作</th><th>状态</th><th>Job/Skill</th><th>Request ID</th><th>IP</th><th>详情</th></tr></thead>
              <tbody>
                {filteredSkillLogs.map((log) => (
                  <tr key={log.id}>
                    <td>{formatDateTime(log.created_at)}</td>
                    <td>{log.actor_type}<div className="muted">{shortId(log.actor_id)}</div></td>
                    <td>{log.action}</td>
                    <td><StatusBadge status={log.status} /></td>
                    <td><div>{log.job_id ? shortId(log.job_id) : '—'}</div><div className="muted">{log.skill_id ? shortId(log.skill_id) : ''}</div></td>
                    <td><code>{shortId(log.request_id, 12)}</code></td>
                    <td>{log.ip || '—'}</td>
                    <td><button className="btn ghost small" onClick={() => setSelected(log)}>查看</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}

      {!loading && !error && tab === 'llm' && (
        filteredUsageLogs.length === 0 ? <EmptyState title="暂无 LLM 调用记录" /> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>时间</th><th>令牌</th><th>模型</th><th>状态</th><th>HTTP</th><th>耗时</th><th>Token</th><th>错误</th><th>详情</th></tr></thead>
              <tbody>
                {filteredUsageLogs.map((log) => (
                  <tr key={log.id}>
                    <td>{formatDateTime(log.created_at)}</td>
                    <td><code>{log.token_prefix || shortId(log.token_id)}</code></td>
                    <td>{log.model}</td>
                    <td><StatusBadge status={log.status} /></td>
                    <td>{log.http_status ?? '—'}</td>
                    <td>{log.latency_ms ?? '—'} ms</td>
                    <td>{log.total_tokens ?? '—'}</td>
                    <td>{log.error_code || log.error_message || '—'}</td>
                    <td><button className="btn ghost small" onClick={() => setSelected(log)}>查看</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}

      <Modal open={Boolean(selected)} title="审计详情" onClose={() => setSelected(null)} wide>
        {selected && <pre className="json-view">{prettyJson(selected)}</pre>}
      </Modal>
    </>
  );
}
