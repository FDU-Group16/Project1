import { request, jsonBody } from '../api/client';
import { auth, clearSession, setSession, storedSession, type Identity, type Session } from './session';
export { auth, hasPermission } from './session';
let restorePromise: Promise<void> | undefined;
export function restoreIdentity() {
  if (auth.restored) return Promise.resolve();
  if (restorePromise) return restorePromise;
  restorePromise = (async () => {
    const session = storedSession();
    if (session) {
      setSession(session);
      try { const user = await request<Identity>('d', '/api/v1/auth/me'); setSession({ ...session, user }); }
      catch { clearSession('身份服务暂时不可用，无法恢复登录。请重试。'); }
    }
    auth.restored = true;
  })();
  return restorePromise;
}
export async function login(account: string, password: string, signal?: AbortSignal) {
  const result = await request<Session>('d', '/api/v1/auth/login', { method: 'POST', body: jsonBody({ username: account, password }), signal });
  signal?.throwIfAborted();
  if (!result.accessToken || !result.user?.id || !Array.isArray(result.user.permissions) || Date.parse(result.expiresAt) <= Date.now() || !Number.isFinite(Date.parse(result.expiresAt))) throw new Error('Invalid session response');
  setSession({ accessToken: result.accessToken, expiresAt: result.expiresAt, user: result.user });
}
export async function logout(options: { requireRevocation?: boolean } = {}) {
  const epoch = auth.epoch;
  let revoked = false;
  try {
    if (auth.session) await request('d', '/api/v1/auth/logout', { method: 'POST' });
    revoked = true;
  } finally {
    if (epoch === auth.epoch && (revoked || !options.requireRevocation)) clearSession();
  }
}
