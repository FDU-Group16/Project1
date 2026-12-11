import { ref } from 'vue';
import { ApiError, errorMessage } from '../api/client';
import { auth, type Session } from '../auth/session';

export const activating = ref(false);
export const activationError = ref('');
let activationRequest: AbortController | undefined;
const insecureMessage = '当前地址未开放安全测试入口，请使用团队提供的测试链接。';

async function post(path: string, data: object, signal: AbortSignal, bearer?: string) {
  if (!window.isSecureContext) throw new ApiError(0, 'PICKER_UNAVAILABLE', insecureMessage);
  const headers = new Headers({ 'Content-Type': 'application/json', Accept: 'application/json' });
  if (bearer) headers.set('Authorization', `Bearer ${bearer}`);
  const response = await fetch(path, {
    method: 'POST', headers, body: JSON.stringify(data), signal,
    mode: 'same-origin', credentials: 'same-origin', redirect: 'error', cache: 'no-store', referrerPolicy: 'origin',
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    const code = problem?.error?.code ?? problem?.code;
    const message = code === 'PICKER_UNAVAILABLE' ? insecureMessage
      : code === 'PICKER_ACCOUNT_UNAVAILABLE' ? '所选演示账号当前不可用。'
      : [401, 403].includes(response.status) ? '请从团队测试链接进入' : '测试服务暂时不可用，请稍后重试。';
    throw new ApiError(response.status, 'TEST_SESSION_FAILED', message);
  }
  return response;
}

// Scrub the address before Vue Router snapshots it or the exchange starts.
export function activateFromAddress() {
  if (!/^\/test\/?$/.test(location.pathname)) return;
  const invites = new URLSearchParams(location.hash.slice(1)).getAll('invite');
  if (!invites.length) return;
  const clean = location.pathname + location.search;
  history.replaceState(history.state ? { ...history.state, current: clean } : null, '', clean);
  activationRequest?.abort();
  activationRequest = undefined;
  activationError.value = '';
  const invite = invites.length === 1 && invites[0];
  if (!invite) {
    activating.value = false;
    activationError.value = '请从团队测试链接进入';
    return;
  }
  const controller = new AbortController();
  activationRequest = controller;
  activating.value = true;
  const timeout = setTimeout(() => controller.abort('timeout'), 15_000);
  void post('/test/activate', { invite }, controller.signal).catch(cause => {
    if (activationRequest === controller) {
      activationError.value = controller.signal.reason === 'timeout' ? '测试链接验证超时，请重新打开团队测试链接。' : errorMessage(cause);
    }
  }).finally(() => {
    clearTimeout(timeout);
    if (activationRequest === controller) {
      activationRequest = undefined;
      activating.value = false;
    }
  });
}

export async function requestDemoSession(username: string, signal: AbortSignal): Promise<Session> {
  const response = await post('/test/session', { username }, signal, auth.session?.accessToken);
  const value: Session | null = await response.json().catch(() => null);
  if (typeof value?.accessToken !== 'string' || !value.accessToken || typeof value.user?.id !== 'string' || !value.user.id
      || !Array.isArray(value.user.permissions) || !value.user.permissions.every(permission => typeof permission === 'string')
      || !(Date.parse(value.expiresAt) > Date.now())) {
    throw new ApiError(0, 'INVALID_SESSION', '服务未返回有效会话，请重试。');
  }
  return { accessToken: value.accessToken, expiresAt: value.expiresAt, user: value.user };
}
