<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue';
import { RouterLink } from 'vue-router';
import { auth } from '../../../shared/auth/session';
import { errorMessage } from '../../../shared/api/client';
import { m2Api, utcFromShanghai, type Room } from '../api';
const rooms = ref<Room[]>([]), loading = ref(false), error = ref('');
const capacity = ref(''), building = ref(''), facility = ref('');
const startsAt = ref(''), endsAt = ref('');
const appliedSlot = ref<Record<string, string>>({});
let controller = new AbortController();
async function load() {
  controller.abort(); controller = new AbortController(); const active = controller;
  loading.value = true; error.value = ''; rooms.value = [];
  try {
    let slot = {};
    if (startsAt.value || endsAt.value) {
      if (!startsAt.value || !endsAt.value || startsAt.value >= endsAt.value) throw new Error('请选择有效的开始和结束整点。');
      slot = { startsAt: utcFromShanghai(startsAt.value), endsAt: utcFromShanghai(endsAt.value) };
    }
    rooms.value = (await m2Api.rooms({ ...slot, ...(capacity.value ? { minCapacity: capacity.value } : {}), ...(building.value ? { building: building.value } : {}), ...(facility.value ? { facility: facility.value } : {}) }, active.signal)).items;
    appliedSlot.value = startsAt.value ? { start: startsAt.value, end: endsAt.value } : {};
  }
  catch (e) { if (!active.signal.aborted) error.value = e instanceof Error ? e.message : errorMessage(e); }
  finally { if (!active.signal.aborted) loading.value = false; }
}
watch(() => auth.epoch, () => { controller.abort(); rooms.value = []; });
onMounted(load); onBeforeUnmount(() => controller.abort());
</script>
<template>
  <section class="m2-room-page">
    <header><div><h1>申请教室</h1><p>按活动人数和设施挑选空间，提交后进入院系与场地审批。</p></div><RouterLink to="/m2/applications" class="ui-button">我的申请</RouterLink></header>
    <form class="filters ui-panel" @submit.prevent="load">
      <label>开放时段起（北京时间）<input v-model="startsAt" type="datetime-local" step="3600" /></label><label>开放时段止（北京时间）<input v-model="endsAt" type="datetime-local" step="3600" /></label><label>最少容纳人数<input v-model="capacity" type="number" min="1" inputmode="numeric" /></label><label>楼宇<input v-model="building" placeholder="全部楼宇" /></label><label>设施<input v-model="facility" placeholder="例如：投影" /></label><button class="ui-button ui-button--primary" :disabled="loading">筛选教室</button>
    </form>
    <p v-if="loading" role="status">正在读取可申请教室…</p><div v-else-if="error" role="alert" class="ui-panel notice"><p>{{ error }}</p><button class="ui-button" @click="load">重新加载</button></div><p v-else-if="!rooms.length" class="ui-panel notice">没有符合条件的教室，可调整筛选条件后重试。</p>
    <ul v-else class="room-list"><li v-for="room in rooms" :key="room.id" class="ui-panel room"><div><h2>{{ room.code }} · {{ room.name }}</h2><p>{{ room.building }} · 容纳 {{ room.capacity }} 人</p><p>{{ room.openHour }}:00–{{ room.closeHour }}:00 · {{ room.facilities.join('、') || '暂无设施说明' }}</p></div><RouterLink class="ui-button ui-button--primary" :to="{ path: '/m2/apply', query: { room: room.id, ...appliedSlot } }">申请这间教室</RouterLink></li></ul>
  </section>
</template>
<style scoped>
.m2-room-page{max-width:1040px;margin:auto}header,.room{display:flex;align-items:center;justify-content:space-between;gap:24px}header{margin-bottom:24px}h1{margin:0 0 10px}p{color:var(--color-muted);line-height:1.7}.filters{display:flex;flex-wrap:wrap;align-items:end;gap:16px;padding:22px;margin-bottom:24px}.filters label{display:grid;gap:8px;flex:1 1 180px;min-width:0}input{font:inherit;padding:10px;border:1px solid var(--color-border);border-radius:6px;width:100%;background:var(--color-surface);color:inherit}.room-list{list-style:none;padding:0;display:grid;gap:14px}.room{padding:24px}.room h2{font-size:20px;margin:0}.room p{margin:8px 0}.notice{padding:24px}input:focus-visible{outline:2px solid var(--color-brand);outline-offset:2px}@media(max-width:640px){header,.room,.filters{align-items:stretch;flex-direction:column}.room .ui-button{text-align:center}.filters label{flex:auto}}
</style>
