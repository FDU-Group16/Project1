import { ApiError } from '../api/client';
import { auth, isValidSession, type Session } from '../auth/session';

export async function requestDemoSession(username: string, signal: AbortSignal): Promise<Session> {
  const headers = new Headers({ 'Content-Type': 'application/json', Accept: 'application/json' });
  if (auth.session) headers.set('Authorization', `Bearer ${auth.session.accessToken}`);
  const response = await fetch('/test/session', {
    method: 'POST', body: JSON.stringify({ username }), headers,
    mode: 'same-origin', credentials: 'omit', redirect: 'error', cache: 'no-store', signal,
  });
  if (!response.ok) {
    const message = response.status === 401 || response.status === 403
      ? '所选演示账号暂不可用，可能已停用。'
      : response.status === 404 ? '此环境没有开放测试账号切换。' : '账号切换失败，请稍后重试。';
    throw new ApiError(response.status, 'DEMO_SESSION_FAILED', message);
  }
  const result: Session | null = await response.json().catch(() => null);
  if (!isValidSession(result)) throw new ApiError(0, 'INVALID_SESSION', '服务未返回有效会话，请重试。');
  return result;
}
