import { createRouter, createWebHistory } from 'vue-router';
import { nextTick, watch } from 'vue';
import { auth, restoreIdentity, hasPermission } from '../shared/auth';
import { dRoutes } from '../modules/d/routes';
import { m1Routes } from '../modules/m1/routes';
import { m2Routes } from '../modules/m2/routes';
import { m3Routes } from '../modules/m3/routes';

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: import.meta.env.MODE === 'sandbox' ? '/home' : '/',
      name: 'home',
      component: () => import('../shared/pages/HomePage.vue'),
      meta: { title: '首页' },
    },
    // Gate the dynamic import itself so production emits no account-panel chunk.
    ...(import.meta.env.MODE === 'sandbox' ? [{
      path: '/',
      name: 'demo-accounts',
      component: () => import('../shared/dev/DemoAccountsPage.vue'),
      meta: { title: '切换演示账号' },
    }] : []),
    ...m1Routes,
    ...dRoutes,
    ...m2Routes.map(route => ({ ...route, meta: { ...route.meta, title: '整室申请' } })),
    ...m3Routes.map(route => ({ ...route, meta: { ...route.meta, title: '报修工单' } })),
    {
      path: '/login',
      name: 'login',
      component: () => import('../shared/pages/LoginPage.vue'),
      meta: { title: '统一登录' },
    },
    {
      path: '/403',
      name: 'forbidden',
      component: () => import('../shared/pages/ForbiddenPage.vue'),
      meta: { title: '暂无访问权限' },
    },
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('../shared/pages/NotFoundPage.vue'),
      meta: { title: '页面不存在' },
    },
  ],
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) return savedPosition;
    return to.path === from.path ? false : { top: 0 };
  },
});

router.beforeEach(async to => {
  await restoreIdentity();
  if (import.meta.env.MODE === 'sandbox' && !auth.session && (to.name === 'login' || to.meta.requiresAuth)) {
    return { name: 'demo-accounts' };
  }
  if (to.meta.requiresAuth && !auth.session) return { path: '/login', query: { redirect: to.fullPath } };
  if (Array.isArray(to.meta.permissionsAny) && !to.meta.permissionsAny.some(permission => typeof permission === 'string' && hasPermission(permission))) return '/403';
  if (typeof to.meta.permission === 'string' && !hasPermission(to.meta.permission)) return '/403';
});
watch(() => auth.epoch, () => {
  if (import.meta.env.MODE === 'sandbox' && !auth.session && router.currentRoute.value.name === 'login') {
    void router.replace({ name: 'demo-accounts' });
  } else if (!auth.session && router.currentRoute.value.meta.requiresAuth) void router.replace({ path: '/login', query: { redirect: router.currentRoute.value.fullPath } });
});

router.afterEach(async (to, from, failure) => {
  if (failure) return;
  document.title = `${typeof to.meta.title === 'string' ? to.meta.title : '校园服务'} · 校园资源服务平台`;
  if (from.matched.length && to.path !== from.path) {
    await nextTick();
    document.getElementById('main-content')?.focus({ preventScroll: true });
  }
});
