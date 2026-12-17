<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue';
import { RouterLink } from 'vue-router';
import { auth } from '../../../shared/auth/session';
import { errorMessage } from '../../../shared/api/client';
import { m2Api, statusText, syncText, formatTime, type ApplicationView } from '../api';
const items = ref<ApplicationView[]>([]), status = ref(''), offset = ref(0), total = ref(0), loading = ref(false), error = ref('');
let controller = new AbortController();
async function load() {
  controller.abort(); controller = new AbortController(); const active = controller;
  loading.value = true; error.value = ''; items.value = [];
  try { const page = await m2Api.list(status.value, offset.value, active.signal); items.value = page.items; total.value = page.total; }
  catch (e) { if (!active.signal.aborted) error.value = errorMessage(e); }
  finally { if (!active.signal.aborted) loading.value = false; }
}
function filter() { offset.value = 0; void load(); }
function page(change: number) { offset.value += change; void load(); }
watch(() => auth.epoch, () => { controller.abort(); items.value = []; total.value = 0; });
onMounted(load); onBeforeUnmount(() => controller.abort());
</script>
<template>
  <section class="applications-page"><header><h1>我的申请</h1><RouterLink to="/m2" class="ui-button ui-button--primary">申请教室</RouterLink></header>
    <label class="filter">申请状态<select v-model="status" @change="filter"><option value="">全部</option><option value="PENDING">审批中</option><option value="APPROVED">已批准</option><option value="FINISHED">已结束</option><option value="FAILED">未通过或已终止</option></select></label>
    <p v-if="loading" role="status">正在加载申请…</p><div v-else-if="error" role="alert"><p>{{ error }}</p><button class="ui-button" @click="load">重新加载</button></div>
    <p v-else-if="!items.length" class="ui-panel empty">当前没有申请记录。<RouterLink to="/m2">选择教室</RouterLink></p>
    <ul v-else><li v-for="item in items" :key="item.id" class="ui-panel"><div><small>{{ item.number }}</small><h2><RouterLink :to="`/m2/applications/${item.id}`">{{ item.title }}</RouterLink></h2><p>{{ item.roomName }} · {{ formatTime(item.startsAt) }} 至 {{ formatTime(item.endsAt) }}</p></div><div class="state"><strong>{{ statusText[item.status] || item.status }}</strong><p>{{ item.m1Sync ? syncText[item.m1Sync] : '' }}</p></div></li></ul>
    <nav v-if="!error && total" aria-label="申请分页"><button class="ui-button" :disabled="offset === 0 || loading" @click="page(-20)">上一页</button><span>共 {{ total }} 项 · 第 {{ offset / 20 + 1 }} 页</span><button class="ui-button" :disabled="offset + 20 >= total || loading" @click="page(20)">下一页</button></nav>
  </section>
</template>
<style scoped>
.applications-page{max-width:1040px;margin:auto}header,li,nav{display:flex;justify-content:space-between;align-items:center;gap:20px}header{margin-bottom:24px}h1{margin:0}.filter{display:flex;align-items:center;gap:12px;margin-bottom:24px}select{font:inherit;padding:10px;background:var(--color-surface);color:inherit;border:1px solid var(--color-border);border-radius:6px}ul{list-style:none;padding:0;display:grid;gap:14px}li{padding:24px}li h2{font-size:19px;margin:8px 0}p,small,nav span{color:var(--color-muted);line-height:1.7}.state{min-width:160px}.empty{padding:24px}nav{margin-top:24px;flex-wrap:wrap}@media(max-width:620px){li,header{flex-direction:column;align-items:stretch}.state{border-top:1px solid var(--color-border);padding-top:14px}}
</style>
