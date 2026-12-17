import type { RouteRecordRaw } from 'vue-router';

export const m3Routes: RouteRecordRaw[] = [
  {
    path: '/m3',
    meta: { section: 'm3', requiresAuth: true, permissionsAny: ['repair:report', 'repair:dispatch', 'repair:work'] },
    component: () => import('./pages/M3Shell.vue'),
    children: [
      { path: '', alias: 'orders', name: 'm3-home', component: () => import('./pages/ModuleHome.vue') },
      { path: 'new', name: 'm3-new', meta: { permission: 'repair:report' }, component: () => import('./pages/NewOrder.vue') },
      { path: 'orders/:id', alias: 'work-orders/:id', name: 'm3-detail', component: () => import('./pages/WorkOrderDetail.vue') },
    ],
  },
];
