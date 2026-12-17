<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { errorMessage } from '../../../shared/api/client';
import RequestState from '../../../shared/components/RequestState.vue';
import RoleEditor from './RoleEditor.vue';
import { deleteRole, listPermissions, listRoles, type Permission, type Role } from './roleApi';

const pageSize = 20;
const offset = ref(0);
const total = ref(0);
const items = ref<Role[]>([]);
const catalogue = ref<Permission[]>([]);
const loading = ref(true);
const loadError = ref('');
const notice = ref('');
const editing = ref(false);
const editedRole = ref<Role | null>(null);
const deletionDialog = ref<HTMLDialogElement | null>(null);
const deletion = ref<Role | null>(null);
const deleting = ref(false);
const deleteError = ref('');
let currentLoad: AbortController | undefined;
let disposed = false;

const page = computed(() => Math.floor(offset.value / pageSize) + 1);
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize)));

async function load(start = offset.value) {
  if (disposed) return;
  currentLoad?.abort();
  const controller = new AbortController();
  currentLoad = controller;
  loading.value = true;
  loadError.value = '';
  try {
    const [result, permissions] = await Promise.all([
      listRoles(start, pageSize, controller.signal),
      listPermissions(controller.signal),
    ]);
    if (controller.signal.aborted) return;
    // Another administrator may have deleted the last row of this page.
    if (!result.items.length && start > 0) {
      await load(Math.max(0, (Math.ceil(result.total / pageSize) - 1) * pageSize));
      return;
    }
    offset.value = start;
    total.value = result.total;
    items.value = result.items;
    catalogue.value = permissions.items;
  } catch (cause) {
    if (!controller.signal.aborted) loadError.value = errorMessage(cause);
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

function edit(role: Role | null) {
  notice.value = '';
  editedRole.value = role;
  editing.value = true;
}

function saved(role: Role) {
  notice.value = editedRole.value ? `已保存「${role.name}」` : `已新建角色「${role.name}」`;
  editing.value = false;
  void load();
}

function confirmDelete(role: Role) {
  notice.value = '';
  deletion.value = role;
  deleteError.value = '';
  deletionDialog.value?.showModal();
}

async function remove() {
  const role = deletion.value;
  if (!role || role.builtin || deleting.value) return;
  deleting.value = true;
  deleteError.value = '';
  try {
    await deleteRole(role.code);
    deletionDialog.value?.close();
    notice.value = `已删除角色「${role.name}」`;
    await load();
  } catch (cause) {
    deleteError.value = errorMessage(cause);
  } finally {
    deleting.value = false;
  }
}

onMounted(() => { void load(0); });
onBeforeUnmount(() => {
  disposed = true;
  currentLoad?.abort();
});
</script>

<template>
  <section>
    <header class="feature-header feature-row">
      <h1>角色管理</h1>
      <button type="button" class="ui-button ui-button--primary" :disabled="loading || Boolean(loadError)" @click="edit(null)">新建角色</button>
    </header>
    <p v-if="notice" class="feature-success" role="status">{{ notice }}</p>
    <RequestState :loading="loading" :error="loadError" :empty="!items.length" empty-text="暂无角色" @retry="load()" />
    <div v-if="!loading && !loadError && items.length" class="ui-panel feature-panel">
      <div class="feature-table-wrap">
        <table class="feature-table" aria-label="角色列表">
          <thead>
            <tr><th scope="col">角色</th><th scope="col">类型</th><th scope="col">权限数</th><th scope="col">操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="role in items" :key="role.code">
              <td class="role-name"><strong>{{ role.name }}</strong><small>{{ role.code }}</small></td>
              <td>{{ role.builtin ? '预置' : '自定义' }}</td>
              <td>{{ role.permissions.length }}</td>
              <td>
                <div class="row-actions">
                  <button type="button" class="ui-button" :aria-label="`编辑 ${role.name}`" @click="edit(role)">编辑</button>
                  <button v-if="!role.builtin" type="button" class="ui-button danger" :aria-label="`删除 ${role.name}`" @click="confirmDelete(role)">删除</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <nav class="feature-actions pager" aria-label="角色分页">
        <span>共 {{ total }} 个角色 · 第 {{ page }} / {{ pageCount }} 页</span>
        <button type="button" class="ui-button" :disabled="page <= 1" @click="load(offset - pageSize)">上一页</button>
        <button type="button" class="ui-button" :disabled="page >= pageCount" @click="load(offset + pageSize)">下一页</button>
      </nav>
    </div>
    <RoleEditor v-if="editing" :role="editedRole" :catalogue="catalogue" @close="editing = false" @saved="saved" />
    <dialog ref="deletionDialog" aria-labelledby="delete-role-title" class="confirm ui-panel"
            @cancel="deleting && $event.preventDefault()" @close="deletion = null">
      <h2 id="delete-role-title">删除角色</h2>
      <p>确认删除「{{ deletion?.name }}」（{{ deletion?.code }}）？</p>
      <p v-if="deleteError" class="feature-error" role="alert">{{ deleteError }}</p>
      <div class="feature-actions">
        <button type="button" class="ui-button" autofocus :disabled="deleting" @click="deletionDialog?.close()">取消</button>
        <button type="button" class="ui-button danger" :disabled="deleting" @click="remove">{{ deleting ? '正在删除…' : '确认删除' }}</button>
      </div>
    </dialog>
  </section>
</template>

<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
.role-name small { display: block; color: var(--color-muted); font-size: .75rem; }
.role-name { white-space: normal; overflow-wrap: anywhere; min-width: 6rem; }
.row-actions { display: flex; flex-wrap: wrap; gap: .5rem; }
.danger { color: var(--color-danger); }
.pager { justify-content: flex-end; }
.pager span { margin-right: auto; font-size: .875rem; }
.confirm { width: min(28rem, calc(100% - 2rem)); padding: 1.5rem; color: var(--color-text); overflow-wrap: anywhere; }
.confirm h2 { margin-top: 0; }
.confirm::backdrop { background: rgba(32, 48, 53, .42); }
@media (max-width: 40rem) {
  .feature-panel { padding: .75rem; }
  .feature-table th, .feature-table td { padding: .6rem .35rem; }
  .pager span { flex-basis: 100%; }
}
</style>
