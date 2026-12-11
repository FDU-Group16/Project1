<script setup lang="ts">
import { computed } from 'vue';
import { RouterView, useRoute, useRouter } from 'vue-router';
import AppLayout from './shared/layouts/AppLayout.vue';
import { auth } from './shared/auth';
import { canAccessRoute } from './shared/auth/route-access';

const route = useRoute();
const router = useRouter();
const available = (item: { to: string }) => canAccessRoute(router.resolve(item.to).meta);
const onPath = (path: string) => route.path === path || route.path.startsWith(path + '/');
const isM1 = computed(() => route.meta.section === 'm1');
const preview = computed(() => route.meta.preview === true);

const navigation = computed(() => {
  const seats = [
    { label: '座位预约', to: '/m1' },
    { label: '使用统计', to: '/m1/operations' },
    { label: '预约设置', to: '/m1/settings' },
  ].find(available);
  const approvals = onPath('/m2/tasks') || onPath('/m2/records');
  return [
    { label: '首页', to: router.resolve({ name: 'home' }).path, current: route.name === 'home' },
    ...(seats ? [{ ...seats, current: isM1.value }] : []),
    ...[
      { label: '整室申请', to: '/m2', current: onPath('/m2') && !approvals },
      { label: '审批待办', to: '/m2/tasks', current: approvals },
      { label: '报修工单', to: '/m3', current: onPath('/m3') },
      { label: '空间管理', to: '/d/rooms', current: onPath('/d/rooms') },
      { label: '用户管理', to: '/admin/users', current: onPath('/admin/users') },
    ].filter(available),
  ];
});

const sidebar = computed(() => {
  if (route.meta.section === 'd') return [{ label: '房间与座位', to: '/d/rooms', icon: 'building' }].filter(available);
  if (!isM1.value) return [];
  if (preview.value) return [
    { label: '座位搜索', to: '/m1/preview', icon: 'search' },
    { label: '我的预约', to: '/m1/preview/reservations', icon: 'calendar' },
  ];
  return [
    { label: '座位搜索', to: '/m1', icon: 'search' },
    { label: '我的预约', to: '/m1/reservations', icon: 'calendar' },
    { label: '失约记录', to: '/m1/breaches', icon: 'clock' },
    { label: '使用统计', to: '/m1/operations', icon: 'grid' },
    { label: '预约设置', to: '/m1/settings', icon: 'shield' },
  ].filter(available);
});
</script>

<template>
  <AppLayout
    :navigation="navigation"
    :sidebar="sidebar"
    :section-title="isM1 ? '座位预约' : route.meta.section === 'd' ? '空间管理' : undefined"
    :section-description="isM1 ? '为每一段专注，找到合适的位置。' : undefined"
    :compact="route.name === 'login'"
    :preview="preview"
  >
    <RouterView :key="`${auth.epoch}:${route.path}`" />
  </AppLayout>
</template>
