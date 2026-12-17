import { jsonBody, request } from '../../../shared/api/client';

export interface Role {
  code: string;
  name: string;
  description: string;
  builtin: boolean;
  permissions: string[];
}

export interface Permission {
  code: string;
  description: string;
}

export type RoleChanges = Pick<Role, 'name' | 'description' | 'permissions'>;
const rolesPath = '/api/v1/roles';

export function listRoles(offset: number, limit = 20, signal?: AbortSignal) {
  const query = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  return request<{ items: Role[]; total: number }>('d', `${rolesPath}?${query}`, { signal });
}

export function listPermissions(signal?: AbortSignal) {
  return request<{ items: Permission[] }>('d', '/api/v1/permissions', { signal });
}

export function createRole(role: RoleChanges & Pick<Role, 'code'>, key: string) {
  return request<Role>('d', rolesPath, {
    method: 'POST',
    headers: { 'Idempotency-Key': key },
    body: jsonBody(role),
  });
}

export function updateRole(code: string, changes: Partial<RoleChanges>) {
  return request<Role>('d', `${rolesPath}/${encodeURIComponent(code)}`, {
    method: 'PATCH', body: jsonBody(changes),
  });
}

export function deleteRole(code: string) {
  return request<void>('d', `${rolesPath}/${encodeURIComponent(code)}`, { method: 'DELETE' });
}
