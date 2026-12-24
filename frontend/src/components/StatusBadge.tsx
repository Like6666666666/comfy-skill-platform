const STATUS_LABELS: Record<string, string> = {
  queued: '排队中',
  running: '运行中',
  succeeded: '成功',
  failed: '失败',
  canceled: '已取消',
  timeout: '超时',
  healthy: '健康',
  unhealthy: '异常',
  unknown: '未知',
  available: '可用',
  missing: '缺失',
};

export function StatusBadge({ status }: { status: string }) {
  const normalized = status.toLowerCase();
  return <span className={`badge badge-${normalized}`}>{STATUS_LABELS[normalized] || status}</span>;
}
