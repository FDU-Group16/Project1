<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { errorMessage } from '../../../../shared/api/client';
import RequestState from '../../../../shared/components/RequestState.vue';
import { notificationsApi, type NotificationItem } from '../api';

const router = useRouter();
const items = ref<NotificationItem[]>([]);
const total = ref(0);
const unreadOnly = ref(false);
const loading = ref(false);
const loadingMore = ref(false);
const error = ref('');
const actionError = ref('');
const sources: Record<string, string> = { M1: '座位预约', M2: '教室申请', M3: '报修工单', D: '系统' };

function changed() {
  window.dispatchEvent(new Event('notifications:changed'));
}
async function load() {
  loading.value = true; error.value = '';
  try {
    const page = await notificationsApi.list(unreadOnly.value, 0);
    items.value = page.items; total.value = page.total;
  } catch (cause) { error.value = errorMessage(cause); } finally { loading.value = false; }
}
async function loadMore() {
  loadingMore.value = true; actionError.value = '';
  try {
    const page = await notificationsApi.list(unreadOnly.value, items.value.length);
    items.value = [...items.value, ...page.items]; total.value = page.total;
  } catch (cause) { actionError.value = errorMessage(cause); } finally { loadingMore.value = false; }
}
async function open(item: NotificationItem) {
  actionError.value = '';
  try {
    if (!item.readAt) { item.readAt = (await notificationsApi.markRead(item.id)).readAt; changed(); }
  } catch (cause) { actionError.value = errorMessage(cause); return; }
  if (item.link && item.link.startsWith('/') && !item.link.startsWith('//')) await router.push(item.link);
}
async function readAll() {
  actionError.value = '';
  try { await notificationsApi.markAllRead(); changed(); await load(); } catch (cause) { actionError.value = errorMessage(cause); }
}
function setFilter(value: boolean) {
  if (unreadOnly.value === value) return;
  unreadOnly.value = value; void load();
}
const when = (value: string) => new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });
onMounted(load);
</script>
<template>
  <div>
    <header class="feature-header">
      <p class="ui-eyebrow">NOTIFICATIONS</p>
      <h1>通知</h1>
      <p>预约提醒、审批结果和报修进度都会出现在这里，同时发送到你的邮箱。</p>
      <div class="toolbar" role="group" aria-label="筛选通知">
        <button type="button" class="ui-button" :aria-pressed="!unreadOnly" @click="setFilter(false)">全部</button>
        <button type="button" class="ui-button" :aria-pressed="unreadOnly" @click="setFilter(true)">只看未读</button>
        <button type="button" class="ui-button ui-button--primary" :disabled="loading || !items.length" @click="readAll">全部标为已读</button>
      </div>
    </header>
    <p v-if="actionError" class="action-error" role="alert">{{ actionError }}</p>
    <RequestState :loading="loading" :error="error" :empty="!items.length" :empty-text="unreadOnly ? '没有未读通知' : '暂无通知'" @retry="load" />
    <ul v-if="!loading && !error && items.length" class="notification-list">
      <li v-for="item in items" :key="item.id">
        <button type="button" class="notification ui-panel" :class="{ unread: !item.readAt }" @click="open(item)">
          <span class="row">
            <strong>{{ item.title }}</strong>
            <span class="ui-badge">{{ sources[item.sourceSystem] ?? item.sourceSystem }}</span>
          </span>
          <span class="body">{{ item.body }}</span>
          <span class="meta">{{ when(item.createdAt) }}<template v-if="!item.readAt"> · 未读</template></span>
        </button>
      </li>
    </ul>
    <button v-if="!loading && items.length < total" type="button" class="ui-button more" :disabled="loadingMore" @click="loadMore">
      {{ loadingMore ? '正在加载…' : `加载更多（还有 ${total - items.length} 条）` }}
    </button>
  </div>
</template>
<style scoped src="../../../../shared/styles/feature.css"></style>
<style scoped>
.toolbar { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 18px; }
.toolbar .ui-button[aria-pressed='true'] { border-color: var(--color-brand); color: var(--color-brand); font-weight: 650; }
.notification-list { list-style: none; margin: 18px 0 0; padding: 0; display: grid; gap: 12px; }
.notification { display: grid; gap: 6px; width: 100%; padding: 16px 18px; text-align: left; font: inherit; color: var(--color-text); cursor: pointer; }
.notification:focus-visible { outline: 2px solid var(--color-brand); outline-offset: 2px; }
.notification.unread { border-left: 4px solid var(--color-brand); }
.row { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.body { overflow-wrap: anywhere; }
.meta { font-size: 13px; color: var(--color-muted); }
.action-error { color: var(--color-danger); margin: 12px 0 0; }
.more { margin-top: 16px; }
</style>
