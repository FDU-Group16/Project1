import type { RouteRecordRaw } from 'vue-router';

const approvalMeta = {
  section: 'm2',
  requiresAuth: true,
  permissionsAny: ['approval:dept', 'approval:venue'],
};

export const approvalRoutes: RouteRecordRaw[] = [
  {
    path: '/m2/tasks',
    name: 'm2-approval-tasks',
    component: () => import('./pages/ApprovalTasksPage.vue'),
    meta: { ...approvalMeta, title: '审批待办' },
  },
  {
    path: '/m2/tasks/:id',
    name: 'm2-approval-task-detail',
    component: () => import('./pages/ApprovalTaskDetailPage.vue'),
    meta: { ...approvalMeta, title: '审批详情' },
  },
  {
    path: '/m2/records',
    name: 'm2-approval-records',
    component: () => import('./pages/ApprovalRecordsPage.vue'),
    meta: { ...approvalMeta, title: '我的审批记录' },
  },
];
