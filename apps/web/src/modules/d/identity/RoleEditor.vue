<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { newRequestKey } from './identityKey';
import { errorMessage } from '../../../shared/api/client';
import { createRole, updateRole, type Permission, type Role, type RoleChanges } from './roleApi';

const props = defineProps<{ role: Role | null; catalogue: Permission[] }>();
const emit = defineEmits<{ close: []; saved: [role: Role] }>();

const dialog = ref<HTMLDialogElement | null>(null);
const code = ref(props.role?.code ?? '');
const name = ref(props.role?.name ?? '');
const description = ref(props.role?.description ?? '');
const selected = ref([...(props.role?.permissions ?? [])]);
const saving = ref(false);
const error = ref('');
let createAttempt: { body: string; key: string } | undefined;

const changes = computed<Partial<RoleChanges>>(() => {
  const result: Partial<RoleChanges> = {};
  const original = props.role;
  if (name.value.trim() !== original?.name) result.name = name.value.trim();
  if (description.value.trim() !== original?.description) result.description = description.value.trim();
  const permissions = [...selected.value].sort();
  if (permissions.join(',') !== [...(original?.permissions ?? [])].sort().join(',')) {
    result.permissions = permissions;
  }
  return result;
});

function isRequired(code: string) {
  return props.role?.code === 'SYS_ADMIN' && ['user:manage', 'role:manage'].includes(code);
}

async function save() {
  if (saving.value) return;
  error.value = '';
  if (!name.value.trim()) { error.value = '请输入角色名称'; return; }
  if (!selected.value.length) { error.value = '请至少选择一项权限'; return; }
  saving.value = true;
  try {
    let role: Role;
    if (props.role) {
      role = await updateRole(props.role.code, changes.value);
    } else {
      const record = { code: code.value, name: name.value.trim(), description: description.value.trim(), permissions: [...selected.value].sort() };
      const body = JSON.stringify(record);
      if (createAttempt?.body !== body) {
        createAttempt = { body, key: newRequestKey() };
      }
      role = await createRole(record, createAttempt.key);
    }
    emit('saved', role);
  } catch (cause) {
    error.value = errorMessage(cause);
  } finally {
    saving.value = false;
  }
}

onMounted(() => dialog.value?.showModal());
</script>

<template>
  <dialog ref="dialog" class="role-editor ui-panel" aria-labelledby="role-editor-title"
          @cancel.prevent="!saving && emit('close')">
    <form @submit.prevent="save">
      <h2 id="role-editor-title">{{ role ? '编辑角色' : '新建角色' }}</h2>
      <fieldset class="form-body" :disabled="saving">
        <div class="feature-grid">
          <label class="feature-field">
            角色编码
            <input v-model.trim="code" :readonly="Boolean(role)" required pattern="[A-Z_]{2,32}" maxlength="32"
                   title="2 至 32 位大写字母或下划线" :placeholder="role ? '' : '大写字母或下划线，2–32 位'" />
          </label>
          <label class="feature-field">角色名称<input v-model="name" required maxlength="20" /></label>
        </div>
        <label class="feature-field">角色说明（可选）<textarea v-model="description" maxlength="100" rows="2" /></label>
        <fieldset class="permission-list">
          <legend>权限（至少选择一项）</legend>
          <label v-for="permission in catalogue" :key="permission.code" class="feature-check permission">
            <input v-model="selected" type="checkbox" :value="permission.code" :disabled="isRequired(permission.code)" />
            <span>{{ permission.description }}<small>{{ permission.code }}<template v-if="isRequired(permission.code)"> · 必选</template></small></span>
          </label>
        </fieldset>
      </fieldset>
      <p v-if="error" role="alert" class="feature-error">{{ error }}</p>
      <footer class="feature-actions">
        <button class="ui-button ui-button--primary" type="submit"
                :disabled="saving || (role !== null && !Object.keys(changes).length)">{{ saving ? '正在保存…' : '保存角色' }}</button>
        <button class="ui-button" type="button" :disabled="saving" @click="emit('close')">取消</button>
      </footer>
    </form>
  </dialog>
</template>

<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
.role-editor { width: min(38rem, calc(100% - 2rem)); max-height: 88vh; padding: clamp(1rem, 4vw, 2rem); color: var(--color-text); }
.role-editor::backdrop { background: rgba(32, 48, 53, .42); }
h2 { margin: 0 0 1rem; }
.form-body { display: grid; gap: 1rem; min-width: 0; padding: 0; border: 0; }
.permission-list { padding: .5rem .85rem; margin: 0; border: 1px solid var(--color-border); border-radius: .5rem; }
.permission-list legend { font-size: .85rem; }
.permission { padding: .3rem 0; }
.permission + .permission { border-top: 1px solid var(--color-border); }
.permission input { flex: none; }
.permission small { display: block; color: var(--color-muted); overflow-wrap: anywhere; }
</style>
