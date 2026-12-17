<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router';
import { hasPermission } from '../../../shared/auth';
</script>

<template>
  <div class="identity-admin">
    <nav class="identity-menu" aria-label="身份管理">
      <RouterLink v-if="hasPermission('user:manage')" :to="{ name: 'd-admin-users' }">用户管理</RouterLink>
      <RouterLink v-if="hasPermission('role:manage')" :to="{ name: 'd-admin-roles' }">角色管理</RouterLink>
    </nav>
    <RouterView />
  </div>
</template>

<style scoped>
.identity-admin { max-width: 76rem; margin-inline: auto; min-width: 0; }
.identity-menu { display: flex; gap: 1.5rem; margin-bottom: 1.5rem; border-bottom: 1px solid var(--color-border); }
.identity-menu a {
  display: inline-flex; align-items: center; min-height: 44px; padding: .5rem .2rem;
  border-bottom: 3px solid transparent; color: var(--color-muted); text-decoration: none;
}
.identity-menu a[aria-current="page"] { border-color: var(--color-brand); color: var(--color-brand); font-weight: 650; }
</style>
