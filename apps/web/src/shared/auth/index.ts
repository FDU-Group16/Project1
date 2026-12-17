import { request, jsonBody } from '../api/client';
import { auth, clearSession, isValidSession, setSession, storedSession, type Identity, type Session } from './session';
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
export async function login(account: string, password: string) {
  const result = await request<Session>('d', '/api/v1/auth/login', { method: 'POST', body: jsonBody({ username: account, password }) });
  if (!isValidSession(result)) throw new Error('Invalid session response');
  setSession({ accessToken: result.accessToken, expiresAt: result.expiresAt, user: result.user });
}
export async function logout() {
  const epoch = auth.epoch;
  try { if (auth.session) await request('d', '/api/v1/auth/logout', { method: 'POST' }); }
  finally { if (epoch === auth.epoch) clearSession(); }
}
