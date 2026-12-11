import type { RouteRecordRaw } from 'vue-router';

// D-03-02：任何已登录用户都能看本人通知；不设 section，避免出现空间管理侧栏。
export const notificationRoutes: RouteRecordRaw[] = [
  { path: '/notifications', name: 'notifications', component: () => import('./pages/NotificationsPage.vue'), meta: { title: '通知', requiresAuth: true } },
];
