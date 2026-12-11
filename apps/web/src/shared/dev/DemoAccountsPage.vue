<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue';
import { useRouter } from 'vue-router';
import { auth } from '../auth';
import { lock, switchAccount, switchError, switching, unlocked } from './switch-account';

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
const enteredPassword = ref('');
onBeforeUnmount(() => { enteredPassword.value = ''; });

async function choose(username: string) {
  const login = switchAccount(username, enteredPassword.value);
  enteredPassword.value = '';
  if (await login && router.currentRoute.value.path === '/test') await router.replace('/');
}
</script>
<template>
  <section aria-labelledby="accounts-title">
    <header class="feature-header"><h1 id="accounts-title">切换演示账号</h1>
      <p>选择一个账号进入首页，体验该角色的实际权限。</p>
    </header>
    <div class="feature-panel ui-panel">
      <p v-if="auth.session">当前登录为 {{ auth.session.user.displayName }}。切换会先退出当前账号。</p>
      <div v-if="unlocked" class="feature-row"><span>本标签页已解锁</span>
        <button class="ui-button" :disabled="switching" @click="lock">锁定切换面板</button></div>
      <label v-else class="feature-field">演示口令
        <input v-model="enteredPassword" type="password" autocomplete="off" maxlength="200" :disabled="switching" aria-describedby="password-hint" />
      </label>
      <p id="password-hint" class="feature-note">首次选择账号时验证口令。刷新、退出登录或锁定面板后需重新输入。</p>
      <p v-if="switchError" class="feature-error" role="alert">{{ switchError }}</p>
      <p v-if="switching" role="status">正在切换账号…</p>
    </div>
    <div class="accounts-grid" aria-label="演示账号">
      <button v-for="[username, name, role, dept] in accounts" :key="username" type="button"
        class="ui-button account-option" :disabled="switching || (!unlocked && !enteredPassword)" @click="choose(username)">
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
.feature-field { max-width: 28rem; }
</style>
