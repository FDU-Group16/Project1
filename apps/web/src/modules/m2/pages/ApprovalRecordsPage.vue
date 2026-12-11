<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { errorMessage } from '../../../shared/api/client';
import RequestState from '../../../shared/components/RequestState.vue';
import { approvalApi, type ApprovalTask } from '../approvalApi';

const items = ref<ApprovalTask[]>([]);
const total = ref(0);
const offset = ref(0);
const limit = 20;
const loading = ref(false);
const error = ref('');

const hasPrev = computed(() => offset.value > 0);
const hasNext = computed(() => offset.value + items.value.length < total.value);

function formatTime(iso: string | null): string {
  if (!iso) return '-';
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString('zh-CN', { hour12: false });
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const page = await approvalApi.listRecords(offset.value, limit);
    items.value = page.items;
    total.value = page.total;
  } catch (cause) {
    error.value = errorMessage(cause);
  } finally {
    loading.value = false;
  }
}

function prevPage() {
  if (!hasPrev.value) return;
  offset.value = Math.max(0, offset.value - limit);
  load();
}

function nextPage() {
  if (!hasNext.value) return;
  offset.value += limit;
  load();
}

onMounted(load);
</script>

<template>
  <div>
    <header class="feature-header">
      <p class="ui-eyebrow">APPROVAL RECORDS</p>
      <h1>我的审批记录</h1>
      <p>查看本人已处理的审批任务、结果与意见。</p>
      <RouterLink to="/m2/tasks" class="ui-button">返回审批待办</RouterLink>
    </header>

    <RequestState :loading="loading" :error="error" :empty="!items.length" empty-text="暂无审批记录" @retry="load" />

    <div v-if="!loading && !error && items.length" class="feature-list">
      <article v-for="record in items" :key="record.id" class="feature-panel ui-panel">
        <div class="feature-row">
          <div>
            <h2>{{ record.application.code || record.applicationId }} · {{ record.application.title }}</h2>
            <p>级别：{{ record.level === 'DEPT' ? '一级（院系）' : '二级（场地）' }} · 处理时间：{{ formatTime(record.handledAt) }}</p>
          </div>
          <span class="ui-badge">{{ record.status === 'APPROVED' ? '已通过' : '已驳回' }}</span>
        </div>
        <p class="feature-note">审批意见：{{ record.comment || '无' }}</p>
      </article>

      <div class="pager">
        <button type="button" class="ui-button" :disabled="!hasPrev" @click="prevPage">上一页</button>
        <span>共 {{ total }} 条</span>
        <button type="button" class="ui-button" :disabled="!hasNext" @click="nextPage">下一页</button>
      </div>
    </div>
  </div>
</template>

<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
.pager { display: flex; align-items: center; justify-content: flex-end; gap: 12px; margin-top: 12px; }
</style>
