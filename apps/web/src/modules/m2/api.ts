import { ApiError, fetchApi, jsonBody } from '../../shared/api/client';
import { auth, clearSession } from '../../shared/auth/session';

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const epoch = auth.epoch;
  const headers = new Headers(options.headers);
  headers.set('Accept', 'application/json');
  if (auth.session) headers.set('Authorization', 'Bearer ' + auth.session.accessToken);
  if (options.body) headers.set('Content-Type', 'application/json');
  const timeout = AbortSignal.timeout(15000);
  const response = await fetchApi('/m2' + path, { ...options, headers, cache: 'no-store',
    signal: options.signal ? AbortSignal.any([options.signal, timeout]) : timeout });
  const body = await response.json().catch(() => undefined);
  if (epoch !== auth.epoch) throw new ApiError(0, 'SESSION_CHANGED', '身份已变更，请重新打开页面。');
  if (response.status === 401) clearSession('登录已过期，请重新登录。');
  if (!response.ok || !body) throw new ApiError(response.status, body?.code ?? 'HTTP_ERROR', body?.detail ?? '服务暂不可用。');
  return body as T;
}

export interface Room { id: string; code: string; name: string; building: string; capacity: number; facilities: string[]; openHour: number; closeHour: number; weekdays: number[] }
export interface ApplicationInput { roomId: string; startsAt: string; endsAt: string; activityType: string; title: string; attendeeCount: number; description: string }
export interface ApplicationView extends ApplicationInput { id: string; number: string; roomName: string; status: string; version: number; m1Sync: string | null; deadline: string | null; createdAt: string; updatedAt: string; allowedActions: string[]; timeline?: { label: string; occurredAt: string; message: string; actorName: string }[] }
export const statusText: Record<string, string> = { SUBMITTING: '提交处理中', PENDING_DEPT: '院系审批中', PENDING_VENUE: '场地审批中', APPROVED: '已批准', FINISHED: '已结束', CONFLICT: '时段冲突', SUBMIT_FAILED: '提交失败', REJECTED: '已驳回', WITHDRAWN: '已撤回', EXPIRED: '已超时撤销', CANCELLED: '已取消' };
export const syncText: Record<string, string> = { HELD: '教室已预占', RELEASING: '正在释放教室', RELEASED: '教室已释放', RELEASE_FAILED: '释放失败，等待管理员处理' };
export const formatTime = (value: string) => new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date(value));
export function utcFromShanghai(value: string): string {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:00$/.test(value)) throw new Error('开始和结束时间须为整点。');
  const stamp = new Date(`${value}:00+08:00`);
  if (!Number.isFinite(stamp.getTime())) throw new Error('请选择有效时间。');
  return stamp.toISOString().replace('.000Z', 'Z');
}
export const m2Api = {
  rooms: (filters: Record<string, string> = {}, signal?: AbortSignal) => request<{ items: Room[] }>(`/v1/rooms?${new URLSearchParams(filters)}`, { signal }),
  submit: (body: ApplicationInput, key: string) => request<ApplicationView>('/v1/applications', { method: 'POST', headers: { 'Idempotency-Key': key }, body: jsonBody(body) }),
  list: (status = '', offset = 0, signal?: AbortSignal) => request<{ items: ApplicationView[]; total: number; offset: number; limit: number }>(`/v1/applications?${new URLSearchParams({ status, offset: String(offset), limit: '20' })}`, { signal }),
  detail: (id: string, signal?: AbortSignal) => request<ApplicationView>(`/v1/applications/${encodeURIComponent(id)}`, { signal }),
  withdraw: (id: string, version: number, reason: string) => request<ApplicationView>(`/v1/applications/${encodeURIComponent(id)}/withdraw`, { method: 'POST', body: jsonBody({ version, reason }) }),
  retry: (id: string) => request<{ id: string; m1Sync: 'RELEASING' }>(`/v1/applications/${encodeURIComponent(id)}/retry-sync`, { method: 'POST' }),
};
