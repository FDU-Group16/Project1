<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { errorMessage } from '../../../shared/api/client';
import RequestState from '../../../shared/components/RequestState.vue';
import { approvalApi, type ApprovalTask } from '../approvalApi';

const route = useRoute();
const router = useRouter();

const task = ref<ApprovalTask | null>(null);
const loading = ref(false);
const error = ref('');
const submitError = ref('');
const submitting = ref(false);
const approveComment = ref('');
const rejectReason = ref('');

function formatTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString('zh-CN', { hour12: false });
}

async function load() {
  const id = String(route.params.id || '');
  if (!id) return;
  loading.value = true;
  error.value = '';
  try {
    task.value = await approvalApi.getTask(id);
  } catch (cause) {
    error.value = errorMessage(cause);
  } finally {
    loading.value = false;
  }
}

async function handleApprove() {
  if (!task.value) return;
  submitting.value = true;
  submitError.value = '';
  try {
    task.value = await approvalApi.approve(task.value.id, task.value.version, approveComment.value);
    router.push('/m2/tasks');
  } catch (cause) {
    submitError.value = errorMessage(cause);
  } finally {
    submitting.value = false;
  }
}

async function handleReject() {
  if (!task.value) return;
  const trimmed = rejectReason.value.trim();
  if (trimmed.length < 5 || trimmed.length > 500) {
    submitError.value = '驳回理由必填，长度需在 5–500 字之间';
    return;
  }
  submitting.value = true;
  submitError.value = '';
  try {
    task.value = await approvalApi.reject(task.value.id, task.value.version, trimmed);
    router.push('/m2/tasks');
  } catch (cause) {
    submitError.value = errorMessage(cause);
  } finally {
    submitting.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div>
    <header class="feature-header">
      <p class="ui-eyebrow">APPROVAL DETAIL</p>
      <h1>审批详情</h1>
      <RouterLink to="/m2/tasks" class="ui-button">返回审批待办</RouterLink>
    </header>

    <RequestState :loading="loading" :error="error" :empty="!task" empty-text="未找到审批任务" @retry="load" />

    <div v-if="!loading && !error && task" class="detail-grid">
      <section class="ui-panel panel-box">
        <h2>{{ task.application.code || task.applicationId }} · {{ task.application.title }}</h2>
        <dl class="meta-list">
          <dt>审批级别</dt><dd>{{ task.level === 'DEPT' ? '一级审批（院系）' : '二级审批（场地）' }}</dd>
          <dt>任务状态</dt><dd>{{ task.status }}</dd>
          <dt>截止时间</dt><dd>{{ formatTime(task.deadlineAt) }}</dd>
          <dt>申请人 / 院系</dt><dd>{{ task.application.applicantId }} / {{ task.application.applicantDepartmentId }}</dd>
          <dt>教室</dt><dd>{{ task.application.roomName || task.application.roomId }}</dd>
          <dt>使用时段</dt><dd>{{ formatTime(task.application.startsAt) }} ～ {{ formatTime(task.application.endsAt) }}</dd>
          <dt>活动类型 / 人数</dt><dd>{{ task.application.activityType || '-' }} · {{ task.application.attendeeCount }} 人</dd>
          <dt>活动说明</dt><dd>{{ task.application.description || '无' }}</dd>
        </dl>
      </section>

      <section v-if="task.status === 'PENDING'" class="ui-panel panel-box">
        <h2>审批意见</h2>
        <p v-if="submitError" class="err-msg">{{ submitError }}</p>

        <div class="action-block">
          <label class="field">
            <span>通过意见（可选，≤ 500 字）</span>
            <textarea v-model="approveComment" rows="3" maxlength="500" placeholder="可填写审批备注"></textarea>
          </label>
          <button type="button" class="ui-button ui-button--primary" :disabled="submitting" @click="handleApprove">
            通过
          </button>
        </div>

        <hr />

        <div class="action-block">
          <label class="field">
            <span>驳回理由（必填，5–500 字）</span>
            <textarea v-model="rejectReason" rows="3" maxlength="500" placeholder="请写明驳回原因（至少 5 字）"></textarea>
          </label>
          <button type="button" class="ui-button ui-button--danger" :disabled="submitting" @click="handleReject">
            驳回并释放预占
          </button>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
.detail-grid { display: grid; gap: 16px; }
.panel-box { padding: 18px; }
.meta-list { display: grid; grid-template-columns: 120px 1fr; gap: 8px 12px; font-size: 14px; }
.meta-list dt { color: var(--muted, #57606a); font-weight: 600; }
.meta-list dd { margin: 0; }
.action-block { display: flex; flex-direction: column; gap: 10px; margin: 12px 0; }
.field { display: flex; flex-direction: column; gap: 6px; font-size: 14px; }
.field textarea { padding: 8px; border: 1px solid var(--border, #d0d7de); border-radius: 6px; }
.err-msg { color: #b91c1c; font-weight: 600; }
.ui-button--danger { background: #dc2626; color: #fff; border-color: #dc2626; }
</style>
