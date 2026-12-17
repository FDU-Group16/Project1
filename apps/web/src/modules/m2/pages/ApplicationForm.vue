<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue';
import { RouterLink, useRoute, useRouter } from 'vue-router';
import { auth } from '../../../shared/auth/session';
import { errorMessage } from '../../../shared/api/client';
import { m2Api, utcFromShanghai, type Room } from '../api';
const route = useRoute(), router = useRouter();
const rooms = ref<Room[]>([]), roomId = ref(typeof route.query.room === 'string' ? route.query.room : '');
const title = ref(''), description = ref(''), activityType = ref('MEETING'), attendeeCount = ref(1), start = ref(typeof route.query.start === 'string' ? route.query.start : ''), end = ref(typeof route.query.end === 'string' ? route.query.end : '');
const loading = ref(true), submitting = ref(false), error = ref('');
const selected = computed(() => rooms.value.find(r => r.id === roomId.value));
const controller = new AbortController();
let fingerprint = '', key = '';
onMounted(async () => { try { rooms.value = (await m2Api.rooms({}, controller.signal)).items; } catch (e) { if (!controller.signal.aborted) error.value = errorMessage(e); } finally { loading.value = false; } });
onBeforeUnmount(() => controller.abort());
watch(() => auth.epoch, () => { controller.abort(); title.value = ''; description.value = ''; rooms.value = []; fingerprint = ''; key = ''; });
const alert = ref<HTMLElement>();
function fieldError() {
  const room = selected.value;
  if (!room) return '请先选择可申请教室。';
  if (!title.value.trim() || Array.from(title.value.trim()).length > 50) return '活动名称须为 1 至 50 个字符。';
  if (Array.from(description.value.trim()).length > 500) return '说明不能超过 500 个字符。';
  if (!Number.isInteger(attendeeCount.value) || attendeeCount.value < 1 || attendeeCount.value > room.capacity) return '请填写教室容量以内的正整数人数。';
  if (!start.value || !end.value) return '请选择开始和结束整点。';
  const hour = 3600000;
  try {
    const begins = Date.parse(utcFromShanghai(start.value)), ends = Date.parse(utcFromShanghai(end.value));
    const duration = (ends - begins) / hour;
    if (duration < 1 || duration > 12) return '请选择 1 至 12 小时的整点时段。';
    const lead = (begins - Date.now()) / hour;
    if (lead < 24) return '需至少提前 24 小时申请。';
    if (lead > 30 * 24) return '最多提前 30 天申请。';
    const midnight = Date.parse(start.value.slice(0, 10) + 'T00:00:00+08:00');
    const weekday = (new Date(midnight + 8 * hour).getUTCDay() + 6) % 7;
    if (!room.weekdays.includes(weekday) || begins < midnight + room.openHour * hour || ends > midnight + room.closeHour * hour) return '该时段超出教室开放时间。';
  } catch { return '开始和结束时间须为整点。'; }
  return '';
}
const feedback = computed(() => selected.value && title.value && start.value && end.value ? fieldError() : '');
async function submit() {
  error.value = '';
  try {
    const invalid = fieldError();
    if (invalid) throw new Error(invalid);
    const body = { roomId: roomId.value, startsAt: utcFromShanghai(start.value), endsAt: utcFromShanghai(end.value), title: title.value.trim(), activityType: activityType.value, attendeeCount: attendeeCount.value, description: description.value.trim() };
    const serialized = JSON.stringify(body);
    if (serialized !== fingerprint) { fingerprint = serialized; key = crypto.randomUUID(); }
    submitting.value = true;
    const result = await m2Api.submit(body, key);
    await router.push(`/m2/applications/${result.id}`);
  } catch (e) { error.value = e instanceof Error && !('status' in e) ? e.message : errorMessage(e); await nextTick(); alert.value?.focus(); }
  finally { submitting.value = false; }
}
</script>
<template>
  <section class="application-form">
    <RouterLink to="/m2">返回教室列表</RouterLink><h1>提交教室申请</h1><p>时间均为北京时间。教室预占确认后进入两级审批，结果可在“我的申请”查看。</p>
    <p v-if="loading" role="status">正在读取教室资料…</p>
    <form v-else class="ui-panel" @submit.prevent="submit">
      <div v-if="error" ref="alert" role="alert" class="error" tabindex="-1">{{ error }}</div>
      <fieldset :disabled="submitting"><legend>教室与活动</legend>
        <label>教室<select v-model="roomId" required><option disabled value="">请选择教室</option><option v-for="room in rooms" :key="room.id" :value="room.id">{{ room.name }}（{{ room.capacity }}人）</option></select></label>
        <label>活动名称<input v-model="title" required aria-describedby="title-count" /><span id="title-count">{{ Array.from(title.trim()).length }}/50 字符</span></label>
        <label>活动类型<select v-model="activityType"><option value="LECTURE">讲座</option><option value="MEETING">会议</option><option value="CLASS">课程辅导</option><option value="STUDENT_ACTIVITY">学生活动</option><option value="OTHER">其他</option></select></label>
        <label>参加人数<input v-model.number="attendeeCount" type="number" min="1" :max="selected?.capacity" required /></label>
      </fieldset>
      <fieldset :disabled="submitting"><legend>使用时段（北京时间）</legend><div class="time-row"><label>开始时间<input v-model="start" type="datetime-local" step="3600" required /></label><label>结束时间<input v-model="end" type="datetime-local" step="3600" required /></label></div><p v-if="selected">开放时间 {{ selected.openHour }}:00–{{ selected.closeHour }}:00；提交时将校验提前时间、时长、容量与审批人。</p></fieldset>
      <fieldset :disabled="submitting"><legend>活动说明</legend><label>补充说明（选填）<textarea v-model="description" rows="4" aria-describedby="description-count" /><span id="description-count">{{ Array.from(description.trim()).length }}/500 字符</span></label></fieldset>
      <p v-if="feedback && !error" role="status">{{ feedback }}</p>
      <button class="ui-button ui-button--primary" :disabled="submitting || !rooms.length">{{ submitting ? '正在提交…' : '提交并预占教室' }}</button><RouterLink to="/m2/applications" class="mine">查看我的申请</RouterLink>
    </form>
  </section>
</template>
<style scoped>
.application-form{max-width:820px;margin:auto}h1{margin:22px 0 10px}p,span{color:var(--color-muted);line-height:1.7}form{padding:28px;margin-top:24px}fieldset{border:0;border-bottom:1px solid var(--color-border);padding:0 0 22px;margin:0 0 24px}legend{font-weight:600;font-size:18px;margin-bottom:18px}label{display:grid;gap:8px;margin-bottom:18px}input,select,textarea{width:100%;font:inherit;padding:10px 12px;background:var(--color-surface);color:inherit;border:1px solid var(--color-border);border-radius:6px}textarea{resize:vertical}input:focus-visible,select:focus-visible,textarea:focus-visible{outline:2px solid var(--color-brand);outline-offset:2px}.time-row{display:grid;grid-template-columns:1fr 1fr;gap:20px}.error{border-left:3px solid #b33b32;padding:12px;margin-bottom:24px;background:var(--color-page)}.mine{margin-left:18px}span{font-size:13px}@media(max-width:560px){form{padding:18px}.time-row{grid-template-columns:1fr;gap:0}.mine{display:block;margin:18px 0 0}}
</style>
