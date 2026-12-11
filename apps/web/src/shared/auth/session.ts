import { reactive } from 'vue';

export interface Identity { id: string; displayName: string; departmentId: string | null; permissions: string[]; testAccount?: boolean }
export interface Session { accessToken: string; expiresAt: string; user: Identity; synthetic?: false }
const key = import.meta.env.MODE === 'sandbox' ? 'campus.sandbox.session.v1' : 'campus.session.v1';
export const auth = reactive({ session: null as Session | null, epoch: 0, restored: false, notice: '' });
let expiryTimer: ReturnType<typeof setTimeout> | undefined;
export const hasPermission = (permission: string) => Boolean(auth.session?.user.permissions.includes(permission));
export function clearSession(notice = '') {
  clearTimeout(expiryTimer);
  auth.session = null;
  auth.epoch += 1;
  auth.notice = notice;
  sessionStorage.removeItem(key);
}
export function isValidSession(value: (Omit<Session, 'synthetic'> & { synthetic?: boolean }) | null): value is Session {
  return !value?.synthetic && typeof value?.accessToken === 'string' && value.accessToken.length > 0
    && typeof value.user?.id === 'string' && value.user.id.length > 0
    && Array.isArray(value.user.permissions) && value.user.permissions.every(permission => typeof permission === 'string')
    && typeof value.expiresAt === 'string' && Date.parse(value.expiresAt) > Date.now();
}
export function setSession(session: Session) {
  clearSession();
  auth.session = session;
  sessionStorage.setItem(key, JSON.stringify(session));
  const remaining = Date.parse(session.expiresAt) - Date.now();
  expiryTimer = setTimeout(() => clearSession('登录已过期，请重新登录。'), Math.max(0, Math.min(remaining, 2_147_483_647)));
}
export function storedSession(): Session | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) ?? 'null') as (Omit<Session, "synthetic"> & { synthetic?: boolean }) | null;
    if (value?.synthetic) { clearSession(); return null; }
    if (!isValidSession(value)) return null;
    return { accessToken: value.accessToken, expiresAt: value.expiresAt, user: value.user };
  } catch { return null; }
}
