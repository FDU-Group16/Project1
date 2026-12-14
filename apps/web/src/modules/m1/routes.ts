import type { RouteRecordRaw } from 'vue-router';

import { captureScan } from './scan';

export const m1Routes: RouteRecordRaw[] = [
  {
    path: '/m1/rooms/:roomId/checkin-screen', name: 'm1-checkin-screen',
    component: () => import('./pages/CheckinScreenPage.vue'),
    meta: { title: '现场签到', section: 'm1', requiresAuth: true, permission: 'room:manage' },
  },
  // Remove the fragment before the shared login guard constructs a return URL.
  {
    path: '/m1/checkin',
    redirect: to => {
      captureScan(to.hash);
      return { path: '/m1/checkin/confirm', query: {}, hash: '', replace: true };
    },
  },
  {
    path: '/m1/checkin/confirm',
    component: () => import('./pages/ScanCheckInPage.vue'),
    meta: { title: '扫码签到', section: 'm1', requiresAuth: true, permission: 'seat:reserve' },
  },
  { path: '/m1/breaches', component: () => import('./pages/BreachesPage.vue'), meta: { title: '失约记录', section: 'm1', requiresAuth: true, permission: 'seat:reserve' } },
  { path: '/m1/settings', component: () => import('./pages/SettingsPage.vue'), meta: { title: '预约设置', section: 'm1', requiresAuth: true, permission: 'config:manage' } },
  { path: '/m1/operations', component: () => import('./pages/OperationsPage.vue'), meta: { title: '使用统计', section: 'm1', requiresAuth: true, permissionsAny: ['operations:read', 'room:manage'] } },
  { path: '/m1/rooms/:roomId/provenance', component: () => import('./pages/RoomStatusPage.vue'), meta: { title: '房间状态来源', section: 'm1', requiresAuth: true, permissionsAny: ['operations:read', 'room:manage'] } },
  {
    path: '/m1',
    name: 'm1-home',
    component: () => import('./pages/SeatSearchPage.vue'),
    meta: { title: '座位搜索', section: 'm1', requiresAuth: true, permission: 'seat:reserve' },
  },
  {
    path: '/m1/preview',
    name: 'm1-preview',
    component: () => import('./pages/ModuleHome.vue'),
    props: { preview: true },
    meta: { title: '座位界面示例', section: 'm1', preview: true },
  },
  {
    path: '/m1/reservations',
    name: 'm1-reservations',
    component: () => import('./pages/LiveReservationsPage.vue'),
    meta: { title: '我的预约', section: 'm1', requiresAuth: true, permission: 'seat:reserve' },
  },
  {
    path: '/m1/preview/reservations',
    name: 'm1-preview-reservations',
    component: () => import('./pages/ReservationsPage.vue'),
    props: { preview: true },
    meta: { title: '预约记录示例', section: 'm1', preview: true },
  },
  {
    path: '/m1/reservations/:id',
    name: 'm1-reservation-detail',
    component: () => import('./pages/LiveReservationDetailPage.vue'),
    meta: { title: '预约详情', section: 'm1', requiresAuth: true, permission: 'seat:reserve' },
  },
  {
    path: '/m1/preview/reservations/:id',
    name: 'm1-preview-reservation-detail',
    component: () => import('./pages/ReservationDetailPage.vue'),
    props: { preview: true },
    meta: { title: '预约详情示例', section: 'm1', preview: true },
  },
];
