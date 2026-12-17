import type { RouteRecordRaw } from 'vue-router';

export const auditRoutes: RouteRecordRaw[] = [
  {
    path: '/admin/audit',
    name: 'd-admin-audit',
    component: () => import('./AuditPage.vue'),
    meta: { title: '操作审计', section: 'd', requiresAuth: true, permission: 'audit:read' },
  },
];
