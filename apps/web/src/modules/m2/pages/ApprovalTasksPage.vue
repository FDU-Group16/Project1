<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { errorMessage } from '../../../shared/api/client';
import RequestState from '../../../shared/components/RequestState.vue';
import { approvalApi, type ApprovalTask } from '../approvalApi';

const items = ref<ApprovalTask[]>([]);
const total = ref(0);
const offset = ref(0);
const limit = 20;
const loading = ref(false);
const error = ref('');

function isUrgent(deadlineAt: string): boolean {
  const diffMs = Date.parse(deadlineAt) - Date.now();
  return diffMs < 4 * 60 * 60 * 1000;
}

function remainingLabel(deadlineAt: string): string {
  const diffMs = Date.parse(deadlineAt) - Date.now();
  if (diffMs <= 0) return '已超时';
  const totalMinutes = Math.floor(diffMs / 60000);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return hours > 0 ? `剩余 ${hours} 小时 ${minutes} 分钟` : `剩余 ${minutes} 分钟`;
}

function formatTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString('zh-CN', { hour12: false });
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const page = await approvalApi.listTasks('PENDING', offset.value, limit);
    items.value = page.items;
    total.value = page.total;
  } catch (cause) {
    error.value = errorMessage(cause);
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div>
    <header class="feature-header">
      <p class="ui-eyebrow">APPROVAL QUEUE</p>
      <h1>审批待办</h1>
      <p>按截止时间升序展示待处理的整教室申请，剩余不足 4 小时的任务标红提示。</p>
      <RouterLink to="/m2/records" class="ui-button">查看我的审批记录</RouterLink>
    </header>

    <RequestState :loading="loading" :error="error" :empty="!items.length" empty-text="当前没有待审批任务" @retry="load" />

    <div v-if="!loading && !error && items.length" class="feature-list">
      <article v-for="task in items" :key="task.id" class="feature-panel ui-panel">
        <div class="feature-row">
          <div>
            <h2>{{ task.application.code || task.applicationId }} · {{ task.application.title }}</h2>
            <p>
              教室：{{ task.application.roomName || task.application.roomId }} ·
              院系：{{ task.application.applicantDepartmentId }} ·
              人数：{{ task.application.attendeeCount }}
            </p>
          </div>
          <span class="ui-badge">{{ task.level === 'DEPT' ? '一级（院系）' : '二级（场地）' }}</span>
        </div>
        <p class="feature-note">
          使用时段：{{ formatTime(task.application.startsAt) }} ～ {{ formatTime(task.application.endsAt) }}
        </p>
        <p class="deadline" :class="{ urgent: isUrgent(task.deadlineAt) }">
          截止时间：{{ formatTime(task.deadlineAt) }}（{{ remainingLabel(task.deadlineAt) }}）
        </p>
        <RouterLink :to="`/m2/tasks/${task.id}`" class="ui-button ui-button--primary">进入审批</RouterLink>
      </article>
    </div>
  </div>
</template>

<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
.deadline { margin: 8px 0 14px; font-size: 14px; }
.deadline.urgent { color: #b91c1c; font-weight: 600; }
</style>
