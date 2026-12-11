import { RouterView, type RouteRecordRaw } from 'vue-router';
import { hasPermission } from '../../../shared/auth';

export const identityRoutes: RouteRecordRaw[] = [
  {
    path: '/admin',
    component: () => import('./IdentityLayout.vue'),
    meta: { requiresAuth: true },
    children: [
      {
        path: '',
        component: RouterView,
        beforeEnter: () => hasPermission('user:manage') ? '/admin/users' : '/admin/roles',
      },
      {
        path: 'users',
        name: 'd-admin-users',
        component: () => import('./UsersPage.vue'),
        meta: { title: '用户管理', permission: 'user:manage' },
      },
      {
        path: 'roles',
        name: 'd-admin-roles',
        component: () => import('./RolesPage.vue'),
        meta: { title: '角色管理', permission: 'role:manage' },
      },
    ],
  },
];
