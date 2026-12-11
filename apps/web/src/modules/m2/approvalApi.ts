import { ApiError, fetchApi, jsonBody } from '../../shared/api/client';
import { auth, clearSession } from '../../shared/auth/session';

export interface ApprovalApplicationSummary {
  id: string;
  code: string | null;
  roomId: string;
  roomName: string | null;
  applicantId: string;
  applicantDepartmentId: string;
  activityType: string | null;
  title: string;
  description: string | null;
  attendeeCount: number;
  startsAt: string;
  endsAt: string;
  status: string | null;
}

export interface ApprovalTask {
  id: string;
  applicationId: string;
  level: 'DEPT' | 'VENUE';
  departmentId: string | null;
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'EXPIRED' | 'CLOSED';
  version: number;
  deadlineAt: string;
  handledBy: string | null;
  handledByName: string | null;
  handledAt: string | null;
  comment: string | null;
  createdAt: string;
  application: ApprovalApplicationSummary;
}

export interface ApprovalTaskPage {
  items: ApprovalTask[];
  total: number;
  offset: number;
  limit: number;
}

async function m2Request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set('Accept', 'application/json');
  if (options.body) headers.set('Content-Type', 'application/json');
  if (auth.session) headers.set('Authorization', `Bearer ${auth.session.accessToken}`);
  const response = await fetchApi(`/m2/v1${path}`, { ...options, headers });
  const body = response.status === 204 ? undefined : await response.json().catch(() => undefined);
  if (!response.ok) {
    if (response.status === 401 && auth.session) clearSession('登录已过期或无效，请重新登录。');
    throw new ApiError(
      response.status,
      body?.code ?? 'HTTP_ERROR',
      body?.detail ?? (response.status === 403 ? '当前身份没有此操作权限。' : `服务暂时不可用（${response.status}），请稍后重试。`),
    );
  }
  return body as T;
}

export const approvalApi = {
  listTasks(status = 'PENDING', offset = 0, limit = 20) {
    const q = new URLSearchParams({ status, offset: String(offset), limit: String(limit) });
    return m2Request<ApprovalTaskPage>(`/approval-tasks?${q.toString()}`);
  },
  getTask(id: string) {
    return m2Request<ApprovalTask>(`/approval-tasks/${encodeURIComponent(id)}`);
  },
  approve(id: string, version: number, comment?: string) {
    return m2Request<ApprovalTask>(`/approval-tasks/${encodeURIComponent(id)}/approve`, {
      method: 'POST',
      body: jsonBody({ version, comment: comment?.trim() || undefined }),
    });
  },
  reject(id: string, version: number, reason: string) {
    return m2Request<ApprovalTask>(`/approval-tasks/${encodeURIComponent(id)}/reject`, {
      method: 'POST',
      body: jsonBody({ version, reason: reason.trim() }),
    });
  },
  listRecords(offset = 0, limit = 20) {
    const q = new URLSearchParams({ offset: String(offset), limit: String(limit) });
    return m2Request<ApprovalTaskPage>(`/approval-records?${q.toString()}`);
  },
};
