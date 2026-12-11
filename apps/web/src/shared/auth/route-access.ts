import type { RouteMeta } from 'vue-router';
import { auth, hasPermission } from './session';

export function canAccessRoute(meta: RouteMeta): boolean {
  if (meta.requiresAuth && !auth.session) return false;
  if (typeof meta.permission === 'string' && !hasPermission(meta.permission)) return false;
  return !Array.isArray(meta.permissionsAny)
    || meta.permissionsAny.some(permission => typeof permission === 'string' && hasPermission(permission));
}
