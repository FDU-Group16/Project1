import { jsonBody, request } from '../../../shared/api/client';

export type UserType = 'STUDENT' | 'STAFF';
export type UserStatus = 'ACTIVE' | 'DISABLED';

export interface UserProfile {
  displayName: string;
  userType: UserType;
  departmentId: string;
  email: string | null;
  roles: string[];
}

export interface ManagedUser extends UserProfile {
  id: string;
  username: string;
  departmentName: string;
  status: UserStatus;
}

export interface UserFilters {
  q: string;
  departmentId: string;
  role: string;
  status: UserStatus | '';
}

export const userPageSize = 20;
const path = '/api/v1/users';
const userPath = (id: string) => path + '/' + encodeURIComponent(id);

export function listUsers(filters: UserFilters, offset: number, signal: AbortSignal) {
  const params = new URLSearchParams({ offset: String(offset), limit: String(userPageSize) });
  for (const [key, value] of Object.entries(filters)) {
    if (value.trim()) params.set(key, value.trim());
  }
  return request<{ items: ManagedUser[]; total: number }>('d', path + '?' + params, { signal });
}

export function createUser(username: string, profile: UserProfile, key: string) {
  return request<ManagedUser & { initialPassword: string }>('d', path, {
    method: 'POST', headers: { 'Idempotency-Key': key }, body: jsonBody({ username, ...profile }),
  });
}

export function updateUser(id: string, changes: Partial<UserProfile>) {
  return request<ManagedUser>('d', userPath(id), { method: 'PATCH', body: jsonBody(changes) });
}

export function changeUserStatus(id: string, action: 'disable' | 'enable') {
  return request<ManagedUser>('d', userPath(id) + '/' + action, { method: 'POST' });
}

export function resetUserPassword(id: string) {
  return request<{ id: string; initialPassword: string }>('d', userPath(id) + '/reset-password', { method: 'POST' });
}
