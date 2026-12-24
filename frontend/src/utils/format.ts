import { ApiError } from '../api/client';

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString('zh-CN', { hour12: false });
}

export function shortId(value: string | null | undefined, length = 8): string {
  if (!value) return '—';
  return value.slice(0, length);
}

export function prettyJson(value: unknown): string {
  if (value === undefined || value === null) return '{}';
  return JSON.stringify(value, null, 2);
}

export function parseJsonText(text: string, label: string): Record<string, unknown> {
  if (!text.trim()) return {};
  try {
    const parsed = JSON.parse(text);
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      throw new Error(`${label} 必须是 JSON 对象`);
    }
    return parsed as Record<string, unknown>;
  } catch (error) {
    if (error instanceof Error && error.message.includes(label)) throw error;
    throw new Error(`${label} 不是合法 JSON：${error instanceof Error ? error.message : '解析失败'}`);
  }
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.details && typeof error.details === 'object' ? JSON.stringify(error.details) : '';
    return detail ? `${error.message}（${detail}）` : error.message;
  }
  if (error instanceof Error) return error.message;
  return '未知错误';
}
