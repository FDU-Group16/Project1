import { createRouter, createWebHistory } from 'vue-router';
import { nextTick, watch } from 'vue';
import { auth, restoreIdentity, hasPermission } from '../shared/auth';
import { activateFromAddress } from '../shared/dev/switch-account';
import { demoAccountsLink } from '../shared/dev/link';
import { dRoutes } from '../modules/d/routes';
import { m1Routes } from '../modules/m1/routes';
import { m2Routes } from '../modules/m2/routes';
import { m3Routes } from '../modules/m3/routes';

if (import.meta.env.MODE === 'staging') activateFromAddress();

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'home',
      component: () => import('../shared/pages/HomePage.vue'),
      meta: { title: '首页' },
    },
    // Gate the dynamic import itself so production emits no account-panel chunk.
    ...(import.meta.env.MODE === 'staging' ? [{
      path: demoAccountsLink!.to,
      component: () => import('../shared/dev/DemoAccountsPage.vue'),
      meta: { title: demoAccountsLink!.label },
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
  // Already-open tabs may receive another invite through a same-document link.
  if (import.meta.env.MODE === 'staging' && /^\/test\/?$/.test(to.path) && new URLSearchParams(to.hash.slice(1)).has('invite')) {
    activateFromAddress();
    return { path: to.path, query: to.query, hash: '', replace: true };
  }
  if (import.meta.env.MODE === 'staging' && /^\/test\/?$/.test(to.path) && !window.isSecureContext) return;
  await restoreIdentity();
  if (to.meta.requiresAuth && !auth.session) return { path: '/login', query: { redirect: to.fullPath } };
  if (Array.isArray(to.meta.permissionsAny) && !to.meta.permissionsAny.some(permission => typeof permission === 'string' && hasPermission(permission))) return '/403';
  if (typeof to.meta.permission === 'string' && !hasPermission(to.meta.permission)) return '/403';
});
watch(() => auth.epoch, () => {
  if (!auth.session && router.currentRoute.value.meta.requiresAuth) void router.replace({ path: '/login', query: { redirect: router.currentRoute.value.fullPath } });
});

router.afterEach(async (to, from, failure) => {
  if (failure) return;
  document.title = `${typeof to.meta.title === 'string' ? to.meta.title : '校园服务'} · 校园资源服务平台`;
  if (from.matched.length && to.path !== from.path) {
    await nextTick();
    document.getElementById('main-content')?.focus({ preventScroll: true });
  }
});
