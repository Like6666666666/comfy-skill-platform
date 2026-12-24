import { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../api/client';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../components/StatusBadge';
import { EmptyState, ErrorState, LoadingState, PageHeader } from '../components/StateViews';
import { formatDateTime, prettyJson, shortId } from '../utils/format';
import type { Job, JobEvent } from '../types';

const ACTIVE_STATUSES = ['queued', 'running'];
const STATUS_OPTIONS = ['', 'queued', 'running', 'succeeded', 'failed', 'canceled', 'timeout'];

export function JobsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState('');
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [selectedId, setSelectedId] = useState<string | null>(searchParams.get('job'));
  const [job, setJob] = useState<Job | null>(null);
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [canceling, setCanceling] = useState(false);

  const loadJobs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setJobs(await api.jobs.list(statusFilter || undefined));
    } catch (err) {
      setError(err instanceof Error ? err.message : '任务列表加载失败');
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadJobs();
  }, [loadJobs]);

  useEffect(() => {
    if (!autoRefresh) return;
    const timer = window.setInterval(() => void loadJobs(), 4000);
    return () => window.clearInterval(timer);
  }, [autoRefresh, loadJobs]);

  useEffect(() => {
    if (!selectedId) {
      setJob(null);
      setEvents([]);
      setDetailError(null);
      return;
    }
    let cancelled = false;
    let timer = 0;

    const tick = async () => {
      try {
        const [currentJob, currentEvents] = await Promise.all([
          api.jobs.get(selectedId),
          api.jobs.events(selectedId),
        ]);
        if (cancelled) return;
        setJob(currentJob);
        setEvents(currentEvents);
        setDetailError(null);
        if (ACTIVE_STATUSES.includes(currentJob.status)) {
          timer = window.setTimeout(tick, 1500);
        }
      } catch (err) {
        if (!cancelled) setDetailError(err instanceof Error ? err.message : '任务详情加载失败');
      }
    };

    void tick();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [selectedId]);

  const openJob = (jobId: string) => {
    setSelectedId(jobId);
    setSearchParams({ job: jobId }, { replace: true });
  };

  const closeJob = () => {
    setSelectedId(null);
    setSearchParams({}, { replace: true });
  };

  const handleCancel = async () => {
    if (!selectedId) return;
    setCanceling(true);
    try {
      const canceled = await api.jobs.cancel(selectedId);
      setJob(canceled);
      await loadJobs();
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : '取消任务失败');
    } finally {
      setCanceling(false);
    }
  };

  const filteredJobs = useMemo(() => jobs, [jobs]);
  const isActive = job ? ACTIVE_STATUSES.includes(job.status) : false;

  return (
    <>
      <PageHeader
        title="Jobs"
        description="查看任务状态、事件时间线、输出与错误；活动任务自动轮询。"
        actions={
          <label className="checkbox-row" style={{ margin: 0 }}>
            <input type="checkbox" checked={autoRefresh} onChange={(e) => setAutoRefresh(e.target.checked)} />
            自动刷新列表
          </label>
        }
      />
      <section className="panel">
        <div className="toolbar">
          <div className="field" style={{ margin: 0, minWidth: 160 }}>
            <label htmlFor="job-status">状态筛选</label>
            <select id="job-status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              {STATUS_OPTIONS.map((status) => (
                <option key={status || 'all'} value={status}>{status || '全部状态'}</option>
              ))}
            </select>
          </div>
          <button className="btn secondary" onClick={() => void loadJobs()}>刷新</button>
        </div>
      </section>

      {loading && <LoadingState />}
      {error && <ErrorState message={error} onRetry={() => void loadJobs()} />}
      {!loading && !error && filteredJobs.length === 0 && (
        <EmptyState title="暂无任务" description="在 Skills 页面发起同步测试或异步提交后，任务会显示在这里。" />
      )}
      {!loading && !error && filteredJobs.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Job ID</th><th>Skill</th><th>状态</th><th>尝试</th><th>发起人</th><th>创建时间</th><th>操作</th></tr>
            </thead>
            <tbody>
              {filteredJobs.map((item) => (
                <tr key={item.id}>
                  <td><button className="btn ghost small" onClick={() => openJob(item.id)}>{shortId(item.id)}</button></td>
                  <td>{shortId(item.skill_id)}</td>
                  <td><StatusBadge status={item.status} /></td>
                  <td>{item.attempt}/{item.max_attempts}</td>
                  <td>{item.actor_id || '—'}</td>
                  <td>{formatDateTime(item.created_at)}</td>
                  <td><button className="btn secondary small" onClick={() => openJob(item.id)}>查看详情</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal open={Boolean(selectedId)} title="任务详情" onClose={closeJob} wide>
        {detailError && <div className="login-error" role="alert">{detailError}</div>}
        {!job && !detailError && <LoadingState label="正在加载任务详情…" />}
        {job && (
          <div>
            <div className="kv-grid" style={{ marginBottom: 14 }}>
              <div className="kv"><span>Job ID</span><strong>{job.id}</strong></div>
              <div className="kv"><span>状态</span><strong><StatusBadge status={job.status} /></strong></div>
              <div className="kv"><span>Skill ID</span><strong>{job.skill_id}</strong></div>
              <div className="kv"><span>服务器</span><strong>{job.server_id || '默认'}</strong></div>
              <div className="kv"><span>创建时间</span><strong>{formatDateTime(job.created_at)}</strong></div>
              <div className="kv"><span>完成时间</span><strong>{formatDateTime(job.finished_at)}</strong></div>
            </div>

            {isActive && (
              <div className="row-actions" style={{ marginBottom: 14 }}>
                <button className="btn danger" disabled={canceling} onClick={() => void handleCancel()}>
                  {canceling ? '取消中…' : '取消任务'}
                </button>
              </div>
            )}

            <h3 className="panel-title">事件时间线</h3>
            {events.length === 0 ? <p className="muted">暂无事件。</p> : (
              <ul className="timeline">
                {events.map((event) => (
                  <li key={event.id} className={event.status}>
                    <div className="timeline-title">
                      <span>{event.event_type} · <StatusBadge status={event.status} /></span>
                      <time>{formatDateTime(event.created_at)}</time>
                    </div>
                    {event.message && <div>{event.message}</div>}
                  </li>
                ))}
              </ul>
            )}

            {job.error && (
              <>
                <h3 className="panel-title">错误信息</h3>
                <pre className="json-view">{prettyJson(job.error)}</pre>
              </>
            )}

            <h3 className="panel-title">输出预览</h3>
            {job.outputs.length === 0 ? <p className="muted">任务尚未产生输出。</p> : (
              <pre className="json-view">{prettyJson(job.outputs)}</pre>
            )}
          </div>
        )}
      </Modal>
    </>
  );
}
