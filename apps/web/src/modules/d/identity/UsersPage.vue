<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { ApiError, errorMessage } from '../../../shared/api/client';
import { hasPermission } from '../../../shared/auth';
import RequestState from '../../../shared/components/RequestState.vue';
import { listRoles, type Role } from './roleApi';
import { listUsers, userPageSize, type ManagedUser, type UserFilters } from './userApi';
import UserDialog, { type UserOperation } from './UserDialog.vue';

const emptyFilters = (): UserFilters => ({ q: '', departmentId: '', role: '', status: '' });
const filters = ref(emptyFilters());
const applied = ref(emptyFilters());
const users = ref<ManagedUser[]>([]);
const roles = ref<Role[]>([]);
const total = ref(0);
const offset = ref(0);
let requestedOffset = 0;
const page = computed(() => Math.floor(offset.value / userPageSize) + 1);
const pages = computed(() => Math.max(1, Math.ceil(total.value / userPageSize)));
const departments = computed(() => new Map(users.value.map(user => [user.departmentId, user.departmentName])));
const knownRoles = computed(() => [...new Set(users.value.flatMap(user => user.roles))].sort());
const operation = ref<UserOperation | null>(null);
const loading = ref(true);
const error = ref('');
const denied = ref(false);
const notice = ref('');
const roleError = ref('');
const loadingRoles = ref(false);
let listController: AbortController | undefined;
let roleController: AbortController | undefined;

async function load(nextOffset = requestedOffset) {
  requestedOffset = nextOffset;
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  error.value = '';
  try {
    const result = await listUsers(applied.value, nextOffset, controller.signal);
    if (controller.signal.aborted) return;
    // A status change can remove the last matching row on this page.
    if (nextOffset > 0 && !result.items.length) {
      const lastOffset = Math.max(0, Math.ceil(result.total / userPageSize) - 1) * userPageSize;
      if (lastOffset < nextOffset) {
        await load(lastOffset);
        return;
      }
    }
    offset.value = nextOffset;
    users.value = result.items;
    total.value = result.total;
    denied.value = false;
  } catch (cause) {
    if (controller.signal.aborted) return;
    users.value = [];
    total.value = 0;
    denied.value = cause instanceof ApiError && cause.status === 403;
    error.value = errorMessage(cause);
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

async function loadRoles() {
  if (!hasPermission('role:manage')) return;
  roleController?.abort();
  const controller = new AbortController();
  roleController = controller;
  loadingRoles.value = true;
  roleError.value = '';
  try {
    const result: Role[] = [];
    let start = 0;
    while (true) {
      const batch = await listRoles(start, 100, controller.signal);
      if (controller.signal.aborted) return;
      result.push(...batch.items);
      start += batch.items.length;
      if (!batch.items.length || start >= batch.total) break;
    }
    roles.value = result;
  } catch (cause) {
    if (!controller.signal.aborted) roleError.value = errorMessage(cause);
  } finally {
    if (!controller.signal.aborted) loadingRoles.value = false;
  }
}

function search() {
  applied.value = { ...filters.value };
  void load(0);
}

function open(value: UserOperation) {
  notice.value = '';
  operation.value = value;
}

function close(message?: string) {
  operation.value = null;
  if (message) {
    notice.value = message;
    void load();
  }
}

onMounted(() => {
  void load();
  void loadRoles();
});
onBeforeUnmount(() => {
  listController?.abort();
  roleController?.abort();
});
</script>

<template>
  <section>
    <header class="feature-header feature-row">
      <h1>用户管理</h1>
      <button v-if="!denied" class="ui-button ui-button--primary" type="button" @click="open({ kind: 'create' })">新建用户</button>
    </header>

    <form class="feature-panel ui-panel" role="search" aria-label="筛选用户" @submit.prevent="search">
      <div class="feature-grid">
        <label class="feature-field">用户名或姓名<input v-model.trim="filters.q" type="search" /></label>
        <label class="feature-field">院系编码<input v-model.trim="filters.departmentId" list="user-filter-depts" /></label>
        <datalist id="user-filter-depts"><option v-for="[id, name] in departments" :key="id" :value="id">{{ name }}</option></datalist>
        <label class="feature-field">角色编码<input v-model.trim="filters.role" list="user-filter-roles" /></label>
        <datalist id="user-filter-roles">
          <option v-for="role in roles" :key="role.code" :value="role.code">{{ role.name }}</option>
          <template v-if="!roles.length"><option v-for="code in knownRoles" :key="code" :value="code" /></template>
        </datalist>
        <label class="feature-field">账号状态
          <select v-model="filters.status"><option value="">全部状态</option><option value="ACTIVE">已启用</option><option value="DISABLED">已停用</option></select>
        </label>
      </div>
      <div class="feature-actions">
        <button class="ui-button ui-button--primary" type="submit">查询</button>
        <button class="ui-button" type="button" @click="filters = emptyFilters(); search()">清除筛选</button>
      </div>
    </form>
    <p v-if="roleError" class="feature-error" role="alert">角色目录加载失败。{{ roleError }} <button type="button" class="ui-button" @click="loadRoles">重试角色目录</button></p>
    <p v-if="notice" class="feature-success" role="status">{{ notice }}</p>
    <RequestState :loading="loading" :error="error" :empty="!users.length" empty-text="没有符合条件的用户" @retry="load()" />

    <div v-if="!loading && !error && users.length" class="feature-panel ui-panel">
      <div class="feature-table-wrap" tabindex="0" role="region" aria-label="用户列表，可横向滚动">
        <table class="feature-table">
          <caption>用户列表 · 共 {{ total }} 人</caption>
          <thead><tr><th scope="col">用户</th><th scope="col">院系</th><th scope="col">角色</th><th scope="col">状态</th><th scope="col">操作</th></tr></thead>
          <tbody><tr v-for="user in users" :key="user.id">
            <th scope="row"><strong>{{ user.displayName }}</strong><small>{{ user.username }}</small></th>
            <td>{{ user.departmentName }}<small>{{ user.departmentId }}</small></td>
            <td class="user-roles">{{ user.roles.join('、') }}</td>
            <td><span class="ui-badge" :class="{ inactive: user.status === 'DISABLED' }">{{ user.status === 'ACTIVE' ? '已启用' : '已停用' }}</span></td>
            <td><div class="row-actions">
              <button type="button" class="ui-button" @click="open({ kind: 'edit', user })">编辑</button>
              <button type="button" class="ui-button" @click="open({ kind: user.status === 'ACTIVE' ? 'disable' : 'enable', user })">{{ user.status === 'ACTIVE' ? '停用' : '启用' }}</button>
              <button type="button" class="ui-button" @click="open({ kind: 'reset', user })">重置密码</button>
            </div></td>
          </tr></tbody>
        </table>
      </div>
      <nav class="feature-actions" aria-label="用户列表分页">
        <button type="button" class="ui-button" :disabled="page === 1" @click="load(offset - userPageSize)">上一页</button>
        <span>第 {{ page }} / {{ pages }} 页</span>
        <button type="button" class="ui-button" :disabled="page >= pages" @click="load(offset + userPageSize)">下一页</button>
      </nav>
    </div>
    <UserDialog v-if="operation && !denied" :operation="operation" :roles="roles" :loading-roles="loadingRoles"
      :departments="departments" :known-roles="knownRoles" @close="close" />
  </section>
</template>

<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
.feature-header h1 { margin: 0; }
.feature-table th small, .feature-table td small { display: block; font-weight: 400; color: var(--color-muted); }
.feature-table .user-roles { min-width: 7rem; max-width: 18rem; white-space: normal; overflow-wrap: anywhere; }
.row-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.row-actions .ui-button { min-height: 36px; padding: 6px 10px; }
.inactive { color: var(--color-muted); background: var(--color-page); }
</style>
