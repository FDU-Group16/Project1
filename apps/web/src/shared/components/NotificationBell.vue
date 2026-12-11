<script setup lang="ts">
// D-03-02：顶栏通知铃铛。只依赖公共 HTTP 客户端，不 import 业务模块；通知页通过 notifications:changed 事件通知它刷新。
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { RouterLink } from 'vue-router';
import { request } from '../api/client';
import { auth } from '../auth';

const count = ref(0);
let timer: number | undefined;
let controller: AbortController | undefined;

async function refresh() {
  if (!auth.session || document.visibilityState !== 'visible') return;
  controller?.abort();
  controller = new AbortController();
  try {
    count.value = (await request<{ count: number }>('d', '/api/v1/notifications/unread-count', { signal: controller.signal })).count;
  } catch {
    // 铃铛只是提示：失败时保留上一次的数字，不打断当前页面。
  }
}
function stop() {
  if (timer !== undefined) window.clearInterval(timer);
  timer = undefined;
  controller?.abort();
}
function start() {
  stop();
  void refresh();
  timer = window.setInterval(refresh, 30_000);
}
function onVisibility() {
  if (document.visibilityState === 'visible') void refresh();
}
onMounted(() => {
  start();
  document.addEventListener('visibilitychange', onVisibility);
  window.addEventListener('notifications:changed', refresh);
});
onBeforeUnmount(() => {
  stop();
  document.removeEventListener('visibilitychange', onVisibility);
  window.removeEventListener('notifications:changed', refresh);
});
watch(() => auth.session?.accessToken, () => { count.value = 0; start(); });
</script>
<template>
  <RouterLink to="/notifications" class="notification-bell" :aria-label="count ? `通知，${count} 条未读` : '通知'">
    <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
      <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
    </svg>
    <span v-if="count" class="notification-badge">{{ count > 99 ? '99+' : count }}</span>
  </RouterLink>
</template>
<style scoped>
.notification-bell { position: relative; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 50%; color: var(--color-brand); text-decoration: none; }
.notification-bell:hover { background: #f2f7f7; }
.notification-bell:focus-visible { outline: 2px solid var(--color-brand); outline-offset: 2px; }
.notification-badge { position: absolute; top: 4px; right: 2px; min-width: 18px; height: 18px; padding: 0 5px; border-radius: 9px; background: var(--color-danger); color: #fff; font-size: 11px; font-weight: 700; line-height: 18px; text-align: center; }
</style>
