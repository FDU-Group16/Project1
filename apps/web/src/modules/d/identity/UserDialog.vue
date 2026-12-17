<script lang="ts">
import type { ManagedUser } from './userApi';

export type UserOperation = { kind: 'create' } | {
  kind: 'edit' | 'enable' | 'disable' | 'reset';
  user: ManagedUser;
};
</script>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { errorMessage } from '../../../shared/api/client';
import { newRequestKey } from './identityKey';
import { hasPermission } from '../../../shared/auth';
import type { Role } from './roleApi';
import { changeUserStatus, createUser, resetUserPassword, updateUser, type UserProfile, type UserType } from './userApi';

const props = defineProps<{
  operation: UserOperation;
  roles: Role[];
  loadingRoles: boolean;
  departments: Map<string, string>;
  knownRoles: string[];
}>();
const emit = defineEmits<{ close: [message?: string] }>();
const op = props.operation;
const creating = op.kind === 'create';
const editing = op.kind === 'edit';
const labels = { create: '新建用户', edit: '编辑用户', disable: '停用账号', enable: '启用账号', reset: '重置密码' };
const target = op.kind === 'create' ? undefined : op.user;
const username = ref(target?.username ?? '');
const displayName = ref(target?.displayName ?? '');
const userType = ref<UserType>(target?.userType ?? 'STUDENT');
const department = ref(target?.departmentId ?? '');
const email = ref(target?.email ?? '');
const selectedRoles = ref(target?.roles.slice() ?? []);
const roleText = ref(selectedRoles.value.join('、'));
const useRoleList = computed(() => hasPermission('role:manage') && props.roles.length > 0);
const dialog = ref<HTMLDialogElement>();
const doneButton = ref<HTMLButtonElement>();
const busy = ref(false);
const error = ref('');
const password = ref('');
let savedMessage = '';
let createAttempt: { body: string; key: string } | undefined;
let disposed = false;

function close() {
  if (busy.value) return;
  password.value = '';
  dialog.value?.close();
  emit('close', savedMessage);
}

async function showPassword(value: string) {
  password.value = value;
  await nextTick();
  doneButton.value?.focus();
}

async function submit() {
  if (busy.value) return;
  error.value = '';
  busy.value = true;
  try {
    if (op.kind === 'create' || op.kind === 'edit') {
      const roleCodes = useRoleList.value ? selectedRoles.value : roleText.value.trim().split(/[\s,，、]+/).filter(Boolean);
      const roles = [...new Set(roleCodes)].sort();
      if (!roles.length || roles.some(code => !/^[A-Z_]{2,32}$/.test(code))) {
        error.value = '请选择至少一个角色，角色编码为 2 至 32 位大写字母或下划线。';
        return;
      }
      const profile: UserProfile = {
        displayName: displayName.value.trim(), departmentId: department.value.trim(),
        userType: userType.value, email: email.value.trim() || null, roles,
      };
      if (op.kind === 'create') {
        const body = JSON.stringify({ username: username.value, ...profile });
        if (createAttempt?.body !== body) createAttempt = { body, key: newRequestKey() };
        const result = await createUser(username.value, profile, createAttempt.key);
        if (disposed) return;
        savedMessage = '已创建用户 ' + result.username + '。';
        await showPassword(result.initialPassword);
        return;
      }
      // Only patch edited fields so an unrelated change made by another administrator survives.
      const changes: Partial<UserProfile> = {};
      if (profile.displayName !== op.user.displayName) changes.displayName = profile.displayName;
      if (profile.departmentId !== op.user.departmentId) changes.departmentId = profile.departmentId;
      if (profile.userType !== op.user.userType) changes.userType = profile.userType;
      if (profile.email !== op.user.email) changes.email = profile.email;
      if (roles.join(',') !== [...op.user.roles].sort().join(',')) changes.roles = roles;
      if (Object.keys(changes).length) {
        await updateUser(op.user.id, changes);
        savedMessage = '已保存 ' + op.user.username + ' 的修改。';
      }
    } else if (op.kind === 'reset') {
      const result = await resetUserPassword(op.user.id);
      if (disposed) return;
      savedMessage = '已重置 ' + op.user.username + ' 的密码。';
      await showPassword(result.initialPassword);
      return;
    } else {
      await changeUserStatus(op.user.id, op.kind);
      savedMessage = '已' + (op.kind === 'disable' ? '停用' : '启用') + '账号 ' + op.user.username + '。';
    }
  } catch (cause) {
    if (!disposed) error.value = errorMessage(cause);
    return;
  } finally {
    busy.value = false;
  }
  if (!disposed) close();
}

function pageHidden() {
  // A browser may preserve this document in its back-forward cache.
  disposed = true;
  password.value = '';
  dialog.value?.close();
  emit('close', savedMessage);
}
onMounted(() => {
  dialog.value?.showModal();
  window.addEventListener('pagehide', pageHidden);
});
onBeforeUnmount(() => {
  disposed = true;
  password.value = '';
  window.removeEventListener('pagehide', pageHidden);
});
</script>

<template>
  <dialog ref="dialog" aria-labelledby="user-dialog-title" @cancel.prevent="close">
    <h2 id="user-dialog-title">{{ password ? '一次性初始密码' : labels[op.kind] }}</h2>
    <template v-if="password">
      <p>请将以下密码转交给用户 <strong>{{ username }}</strong>。关闭后如需新密码，请使用重置密码。</p>
      <output aria-label="一次性初始密码" class="initial-password">{{ password }}</output>
      <div class="feature-actions"><button ref="doneButton" class="ui-button ui-button--primary" type="button" @click="close">已记录，关闭</button></div>
    </template>

    <form v-else @submit.prevent="submit">
      <fieldset :disabled="busy">
        <template v-if="creating || editing">
          <div class="feature-grid">
            <label class="feature-field">用户名<input v-model.trim="username" autocomplete="off" :disabled="editing" required minlength="3" maxlength="32" /></label>
            <label class="feature-field">姓名<input v-model.trim="displayName" required maxlength="40" /></label>
            <label class="feature-field">用户类型
              <select v-model="userType"><option value="STUDENT">学生</option><option value="STAFF">教职工</option></select>
            </label>
            <label class="feature-field">院系编码<input v-model.trim="department" required maxlength="80" list="user-edit-depts" placeholder="如 CS" /></label>
            <datalist id="user-edit-depts"><option v-for="[id, name] in departments" :key="id" :value="id">{{ name }}</option></datalist>
            <label class="feature-field">邮箱（选填）<input v-model.trim="email" type="email" maxlength="254" /></label>
          </div>
          <p v-if="loadingRoles" role="status">正在加载角色…</p>
          <fieldset v-else-if="useRoleList" class="role-list">
            <legend>分配角色</legend>
            <label v-for="role in roles" :key="role.code" class="feature-check">
              <input v-model="selectedRoles" type="checkbox" :value="role.code" />
              {{ role.name }}（{{ role.code }}）
            </label>
          </fieldset>
          <label v-else class="feature-field role-input">角色编码
            <input v-model.trim="roleText" required list="user-edit-roles" placeholder="多个角色以逗号分隔" />
            <datalist id="user-edit-roles"><option v-for="code in knownRoles" :key="code" :value="code" /></datalist>
          </label>
        </template>
        <p v-else-if="op.kind === 'reset'">重置 {{ username }} 的密码并退出其所有已登录会话？</p>
        <p v-else-if="op.kind === 'disable'">停用 {{ username }} 并退出其所有已登录会话？</p>
        <p v-else>允许 {{ username }} 重新登录校园资源平台？</p>
      </fieldset>
      <p v-if="error" class="feature-error" role="alert">{{ error }}</p>
      <div class="feature-actions">
        <button class="ui-button" type="button" :disabled="busy" @click="close">取消</button>
        <button class="ui-button ui-button--primary" type="submit" :disabled="busy || ((creating || editing) && loadingRoles)">
          {{ busy ? '正在提交…' : creating ? '创建用户' : editing ? '保存修改' : '确认' + labels[op.kind] }}
        </button>
      </div>
    </form>
  </dialog>
</template>

<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
dialog { width: min(38rem, calc(100% - 2rem)); max-height: 85dvh; overflow: auto; color: var(--color-text); padding: clamp(18px, 3vw, 30px); border: 1px solid var(--color-border); border-radius: var(--radius); }
dialog::backdrop { background: rgb(20 45 51 / 38%); }
fieldset { border: 0; margin: 0; padding: 0; min-width: 0; }
.role-list, .role-input { margin-top: 18px; }
.role-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr)); column-gap: 12px; }
.role-list legend { font-size: 13px; }
.feature-check { overflow-wrap: anywhere; }
.feature-check input { flex: none; }
.initial-password { display: block; padding: 14px; font-family: ui-monospace, monospace; font-size: 1.2rem; background: var(--color-brand-soft); border-radius: 8px; user-select: all; }
</style>
