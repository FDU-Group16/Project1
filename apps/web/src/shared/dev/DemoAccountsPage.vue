<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue';
import { onBeforeRouteLeave, useRouter } from 'vue-router';
import { auth, setSession } from '../auth/session';
import { errorMessage } from '../api/client';
import { activating, activationError, requestDemoSession } from './switch-account';

const accounts = [
  ['stu-cs-01', '张同学', '学生', '计算机学院'],
  ['stu-cs-02', '李同学', '学生', '计算机学院'],
  ['stu-ee-01', '王同学', '学生', '电子工程系'],
  ['leader-cs', '赵同学', '学生组织负责人', '计算机学院'],
  ['teacher-cs', '陈老师', '教职工', '计算机学院'],
  ['approver-cs', '刘老师', '教职工、院系审批人', '计算机学院'],
  ['approver-ee', '周老师', '教职工、院系审批人', '电子工程系'],
  ['venue-admin', '场地中心', '场地管理员', '行政与后勤'],
  ['room-admin', '自习室管理员', '教室管理员', '行政与后勤'],
  ['ops-admin', '运营专员', '运营管理员', '行政与后勤'],
  ['dispatcher', '物业调度', '物业调度员', '行政与后勤'],
  ['tech-01', '维修工甲', '维修工', '行政与后勤'],
  ['tech-02', '维修工乙', '维修工', '行政与后勤'],
  ['sysadmin', '系统管理员', '系统管理员', '行政与后勤'],
] as const;
const router = useRouter();
const switching = ref(false);
const switchError = ref('');
let attempt: AbortController | undefined;
onBeforeRouteLeave(() => { attempt?.abort(); });
onBeforeUnmount(() => { attempt?.abort(); });

async function choose(username: string) {
  if (activating.value || switching.value) return;
  switching.value = true;
  switchError.value = '';
  activationError.value = '';
  const epoch = auth.epoch;
  const controller = new AbortController();
  attempt = controller;
  const timeout = setTimeout(() => controller.abort('timeout'), 15_000);
  try {
    const result = await requestDemoSession(username, controller.signal);
    if (controller.signal.aborted || auth.epoch !== epoch) return;
    setSession(result);
    await router.replace('/');
  } catch (cause) {
    if (controller.signal.reason === 'timeout') switchError.value = '切换请求超时，请重试。';
    else if (!controller.signal.aborted && auth.epoch === epoch) switchError.value = errorMessage(cause);
  } finally {
    clearTimeout(timeout);
    attempt = undefined;
    switching.value = false;
  }
}
</script>
<template>
  <section aria-labelledby="accounts-title">
    <header class="feature-header"><h1 id="accounts-title">切换演示账号</h1>
      <p>选择演示账号后进入团队测试站，操作会更新共享测试数据。</p>
    </header>
    <p v-if="auth.session" class="feature-note">当前登录为 {{ auth.session.user.displayName }}。</p>
    <p v-if="activationError || switchError" class="feature-error" role="alert">{{ activationError || switchError }}</p>
    <p v-if="activating || switching" role="status">{{ activating ? '正在验证团队测试链接…' : '正在切换账号…' }}</p>
    <div class="accounts-grid" aria-label="演示账号">
      <button v-for="[username, name, role, dept] in accounts" :key="username" type="button"
        class="ui-button account-option" :disabled="activating || switching" @click="choose(username)">
        <strong>{{ name }} · {{ username }}</strong><span>{{ role }} · {{ dept }}</span>
      </button>
    </div>
  </section>
</template>
<style scoped src="../styles/feature.css"></style>
<style scoped>
.accounts-grid { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 210px), 1fr)); }
.account-option { align-items: flex-start; flex-direction: column; padding: 15px; text-align: left; }
.account-option span { font-size: 12px; color: var(--color-muted); }
</style>
