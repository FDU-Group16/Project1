import type { RouteRecordRaw } from 'vue-router';

const applicant = { requiresAuth: true, permission: 'application:create' };
export const applyRoutes: RouteRecordRaw[] = [
  { path: '/m2', name: 'm2-home', component: () => import('./pages/ModuleHome.vue'), meta: applicant },
  { path: '/m2/apply', name: 'm2-apply', component: () => import('./pages/ApplicationForm.vue'), meta: applicant },
  { path: '/m2/applications', name: 'm2-applications', component: () => import('./pages/ApplicationsPage.vue'), meta: applicant },
  { path: '/m2/applications/:id', name: 'm2-application', component: () => import('./pages/ApplicationDetail.vue'), meta: applicant },
  { path: '/m2/applications/:id/retry-sync', name: 'm2-sync-action', component: () => import('./pages/ApplicationDetail.vue'), meta: { requiresAuth: true, permissionsAny: ['approval:venue', 'config:manage'] } },
  { path: '/m2/draft', name: 'm2-draft', component: () => import('./pages/DraftPage.vue'), meta: { title: '准备整室申请' } },
];
