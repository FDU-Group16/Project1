<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { RouterLink, useRoute } from 'vue-router';
import { auth } from '../../../shared/auth/session';
import { errorMessage } from '../../../shared/api/client';
import { m2Api, formatTime, statusText, syncText, type ApplicationView } from '../api';
const route = useRoute(), item = ref<ApplicationView | null>(null), error = ref(''), loading = ref(false), acting = ref(false), reason = ref('');
let timer: ReturnType<typeof setTimeout> | undefined, controller = new AbortController();
const retryOnly = computed(() => route.name === 'm2-sync-action');
const retryAccepted = ref(false);
function stop() { clearTimeout(timer); controller.abort(); }
async function load() {
  stop(); controller = new AbortController(); const active = controller;
  loading.value = !item.value; error.value = '';
  try { const result = await m2Api.detail(String(route.params.id), active.signal); item.value = result; if (result.status === 'SUBMITTING' || result.m1Sync === 'RELEASING') timer = setTimeout(load, 3000); }
  catch (e) { if (!active.signal.aborted) error.value = errorMessage(e); }
  finally { if (!active.signal.aborted) loading.value = false; }
}
async function act(action: 'withdraw' | 'retry-sync') {
  if (acting.value || (!item.value && !retryOnly.value)) return;
  const text = reason.value.trim();
  if (action === 'withdraw' && Array.from(text).length > 200) { error.value = '撤回理由最多 200 字。'; return; }
  const id = String(route.params.id);
  acting.value = true; error.value = '';
  try {
    if (action === 'retry-sync') await m2Api.retry(id);
    else if (item.value) await m2Api.withdraw(id, item.value.version, text);
    if (route.params.id !== id) return;
    reason.value = '';
    if (retryOnly.value) retryAccepted.value = true;
    else await load();
  }
  catch (e) { error.value = errorMessage(e); }
  finally { acting.value = false; }
}
watch(() => route.fullPath, () => { stop(); item.value = null; reason.value = ''; error.value = ''; retryAccepted.value = false; if (!retryOnly.value) void load(); }, { immediate: true });
watch(() => auth.epoch, () => { stop(); item.value = null; reason.value = ''; });
onBeforeUnmount(stop);
</script>
<template>
  <section v-if="retryOnly" class="application-detail">
    <h1>重试教室释放</h1>
    <p>申请标识 {{ route.params.id }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="retryAccepted" role="status">已安排重新投递释放请求。</p>
    <button v-else class="ui-button" :disabled="acting" @click="act('retry-sync')">重试资源同步</button>
  </section>
  <section v-else class="application-detail"><RouterLink to="/m2/applications">返回我的申请</RouterLink>
    <p v-if="loading" role="status">正在加载详情…</p><div v-if="error" class="error" role="alert"><p>{{ error }}</p><button class="ui-button" @click="load">刷新详情</button></div>
    <template v-if="item"><header><small>{{ item.number }}</small><h1>{{ item.title }}</h1><strong>{{ statusText[item.status] || item.status }}</strong><p role="status">{{ item.m1Sync ? syncText[item.m1Sync] : (item.status === 'SUBMITTING' ? '提交处理中，可在我的申请中查看结果' : '') }}</p></header>
      <dl class="ui-panel"><div><dt>教室</dt><dd>{{ item.roomName }}</dd></div><div><dt>使用时间</dt><dd>{{ formatTime(item.startsAt) }} 至 {{ formatTime(item.endsAt) }}（北京时间）</dd></div><div><dt>参加人数</dt><dd>{{ item.attendeeCount }} 人</dd></div><div><dt>活动说明</dt><dd>{{ item.description || '未填写' }}</dd></div><div v-if="item.deadline"><dt>当前审批截止</dt><dd>{{ formatTime(item.deadline) }}</dd></div></dl>
      <section class="ui-panel timeline"><h2>申请进度</h2><p v-if="!item.timeline?.length">暂无进度记录。</p><ol v-else><li v-for="(event, index) in item.timeline" :key="index"><time>{{ formatTime(event.occurredAt) }}</time><div><strong>{{ event.label }}</strong> · {{ event.actorName }}<p v-if="event.message">{{ event.message }}</p></div></li></ol></section>
      <form v-if="item.allowedActions.length" class="ui-panel actions" @submit.prevent><h2>申请操作</h2><label v-if="item.allowedActions.includes('withdraw')">操作理由<textarea v-model="reason" rows="3" :disabled="acting" /><span>可选填，最多 200 字。</span></label><div class="buttons"><button v-if="item.allowedActions.includes('withdraw')" class="ui-button" :disabled="acting" @click="act('withdraw')">撤回申请</button><button v-if="item.allowedActions.includes('retry-sync')" class="ui-button" :disabled="acting" @click="act('retry-sync')">重试资源同步</button></div></form>
    </template>
  </section>
</template>
<style scoped>
.application-detail{max-width:900px;margin:auto}header{margin:26px 0}h1{margin:10px 0 16px}h2{font-size:20px;margin:0 0 20px}p,small,dt,time,span{color:var(--color-muted)}dl{padding:24px}dl>div{display:grid;grid-template-columns:130px 1fr;gap:20px;padding:12px 0}dd{margin:0;overflow-wrap:anywhere}.timeline,.actions{padding:26px;margin-top:24px}.timeline ol{list-style:none;margin:0;padding:0}.timeline li{display:grid;grid-template-columns:160px 1fr;gap:24px;padding:14px 0;border-bottom:1px solid var(--color-border)}.timeline p{margin:8px 0;white-space:pre-wrap;overflow-wrap:anywhere}label{display:grid;gap:10px}textarea{font:inherit;width:100%;padding:10px;border:1px solid var(--color-border);background:var(--color-surface);color:inherit;border-radius:6px;resize:vertical}span{font-size:13px}.buttons{display:flex;gap:12px;flex-wrap:wrap;margin-top:20px}.error{padding:16px;border-left:3px solid #b33b32;margin-top:20px}@media(max-width:580px){dl>div,.timeline li{grid-template-columns:1fr;gap:8px}.timeline,.actions,dl{padding:18px}}
</style>
