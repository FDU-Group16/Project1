<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue';
import { useRoute, useRouter, type LocationQuery } from 'vue-router';
import AppIcon from '../../../shared/components/AppIcon.vue';
import RequestState from '../../../shared/components/RequestState.vue';
import { auth, hasPermission } from '../../../shared/auth';
import { errorMessage } from '../../../shared/api/client';
import { m1Api, idempotencyKey, formatTime, type Seat, type SearchResult, type SearchRoom } from '../api';
import { beijingDate, filtersFromQuery, filtersToQuery, validateFilters, filterInterval, startHours, endHours, hourLabel } from '../search';
import SeatSearchResults from '../components/SeatSearchResults.vue';

const route = useRoute();
const router = useRouter();
const lifetime = new AbortController();
let currentSearch: AbortController | undefined;
const maxHours = ref(4);
const settingsError = ref('');
const directory = ref<SearchRoom[]>([]);
const directoryError = ref('');
const loading = ref(false);
const error = ref('');
const formError = ref('');
const result = ref<SearchResult>();
const selected = ref<Seat | null>(null);
const reserving = ref(false);
const reservationError = ref('');
let requestKey = '';

function initialFilters(query: LocationQuery) {
  const values = filtersFromQuery(query);
  if (!query.start && !query.end) {
    const nextHour = new Date(Date.now() + 3_600_000);
    const start = Number(new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Shanghai', hour: '2-digit', hourCycle: 'h23' }).format(nextHour));
    if (!query.date) values.date = beijingDate(nextHour);
    values.start = String(start);
    values.end = String(Math.min(24, start + Math.min(maxHours.value, 2)));
  }
  return {
    ...values,
    building: typeof query.building === 'string' ? query.building : '',
    roomId: typeof query.roomId === 'string' ? query.roomId : '',
  };
}

const filters = ref(initialFilters(route.query));
const buildings = computed(() => [...new Set(directory.value.map(room => room.building))]);
const rooms = computed(() => directory.value.filter(room => !filters.value.building || room.building === filters.value.building));
function changeBuilding() {
  if (!rooms.value.some(room => room.id === filters.value.roomId)) filters.value.roomId = '';
}

function resetResults() {
  currentSearch?.abort();
  result.value = undefined;
  selected.value = null;
  loading.value = false;
  error.value = formError.value = reservationError.value = '';
}
watch(filters, resetResults, { deep: true });
watch(() => route.query, query => {
  const next = initialFilters(query);
  if (JSON.stringify(next) !== JSON.stringify(filters.value)) filters.value = next;
});
onBeforeUnmount(() => {
  currentSearch?.abort();
  lifetime.abort();
});

async function loadSettings() {
  const initialEnd = filters.value.end;
  try {
    const settings = await m1Api.settings(lifetime.signal);
    if (lifetime.signal.aborted) return;
    maxHours.value = settings.maxReservationHours;
    if (!route.query.end && filters.value.end === initialEnd && maxHours.value === 1) {
      filters.value.end = String(Number(filters.value.start) + 1);
    }
  } catch (cause) {
    if (!lifetime.signal.aborted) settingsError.value = errorMessage(cause);
  }
}

async function loadRooms() {
  directoryError.value = '';
  try {
    const { items } = await m1Api.searchRooms(lifetime.signal);
    if (lifetime.signal.aborted) return;
    // D also lists repair locations. Only offer rooms within the student's booking scope.
    const department = auth.session?.user.departmentId?.toUpperCase();
    directory.value = items.filter(room => room.seatReservable && room.active && !room.retired
      && (room.departmentId === null || (department && room.departmentId?.toUpperCase() === department)));
  } catch (cause) {
    if (!lifetime.signal.aborted) directoryError.value = errorMessage(cause);
  }
}
onMounted(loadSettings);
onMounted(loadRooms);

async function search() {
  if (reserving.value || loading.value) return;
  resetResults();
  const errors = validateFilters(filters.value, maxHours.value);
  formError.value = errors.date ?? errors.time ?? '';
  if (formError.value) return;
  const { building, roomId, socket } = filters.value;
  const times = filterInterval(filters.value);
  const controller = new AbortController();
  currentSearch = controller;
  loading.value = true;
  try {
    await router.replace({ query: { ...filtersToQuery(filters.value), building: building || undefined, roomId: roomId || undefined } });
    if (controller.signal.aborted) return;
    const response = await m1Api.seats(times.startsAt, times.endsAt, socket, building, roomId, controller.signal);
    if (!controller.signal.aborted) result.value = response;
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause);
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

function select(seat: Seat) {
  if (selected.value?.id === seat.id) return;
  selected.value = seat;
  reservationError.value = '';
  requestKey = idempotencyKey();
}
async function reserve() {
  if (!selected.value || reserving.value) return;
  reserving.value = true;
  reservationError.value = '';
  try {
    const body = { seatId: selected.value.id, roomId: selected.value.roomId, ...filterInterval(filters.value) };
    const booking = await m1Api.reserve(body, requestKey, lifetime.signal);
    if (!lifetime.signal.aborted) await router.push(`/m1/reservations/${encodeURIComponent(booking.id)}`);
  } catch (cause) {
    if (!lifetime.signal.aborted) reservationError.value = `${errorMessage(cause)} 如结果不确定，可再次提交同一选择以安全重试，或前往“我的预约”确认。`;
  } finally {
    reserving.value = false;
  }
}
</script>

<template>
  <div>
    <header class="feature-header">
      <p class="ui-eyebrow">SEAT RESERVATION</p><h1>给专注留一个位置</h1>
      <p>选择自习时段，查找对你开放的房间与座位。</p>
    </header>
    <form class="feature-panel ui-panel" @submit.prevent="search">
      <fieldset :disabled="reserving" class="filter-fieldset">
        <div class="feature-grid">
          <label class="feature-field">预约日期<input v-model="filters.date" type="date" :min="beijingDate()" required /></label>
          <label class="feature-field">开始时间
            <select v-model="filters.start"><option v-for="hour in startHours" :key="hour" :value="hour">{{ hourLabel(hour) }}</option></select>
          </label>
          <label class="feature-field">结束时间
            <select v-model="filters.end"><option v-for="hour in endHours" :key="hour" :value="hour">{{ hourLabel(hour) }}</option></select>
          </label>
        </div>
        <div class="feature-grid">
          <label class="feature-field">楼宇
            <select v-model="filters.building" @change="changeBuilding">
              <option value="">不限楼宇</option>
              <option v-for="building in buildings" :key="building" :value="building">{{ building }}</option>
            </select>
          </label>
          <label class="feature-field">房间
            <select v-model="filters.roomId">
              <option value="">不限房间</option>
              <option v-for="room in rooms" :key="room.id" :value="room.id">{{ room.name }} · {{ room.code }}</option>
            </select>
          </label>
          <label class="feature-field">电源
            <select v-model="filters.socket">
              <option value="ANY">不限</option><option value="ANY_SOCKET">有插座</option>
              <option value="FIXED">固定插座</option><option value="RAIL">导轨插座</option>
            </select>
          </label>
        </div>
        <p v-if="directoryError" role="status" class="feature-error">房间列表加载失败，仍可查询全部可用座位。{{ directoryError }}
          <button type="button" class="ui-link" @click="loadRooms">重载房间</button>
        </p>
        <div class="feature-actions">
          <button class="ui-button ui-button--primary" :disabled="loading">
            <AppIcon name="search" :size="16" />{{ loading ? '正在查询…' : '查询座位' }}
          </button>
          <span class="feature-note">北京时间 · 按整点小时预约 · 单次最长 {{ maxHours }} 小时 · 开始前未签到可取消</span>
        </div>
      </fieldset>
      <p v-if="formError" class="feature-error" role="alert">{{ formError }}</p>
    </form>
    <p v-if="settingsError" class="feature-error" role="status">预约设置加载失败，{{ settingsError }} 当前显示 4 小时参考值，最终以服务端校验为准。</p>
    <RequestState :loading="loading" :error="error" @retry="search" />
    <section v-if="result?.userConflict" class="feature-panel ui-panel" role="status">
      <template v-if="result.conflict">
        <h2>您在该时段已预约 {{ result.conflict.roomName }} {{ result.conflict.seatNumber }}</h2>
        <p>{{ formatTime(result.conflict.startsAt) }} 至 {{ formatTime(result.conflict.endsAt) }} · 北京时间</p>
        <RouterLink class="ui-link" :to="`/m1/reservations/${encodeURIComponent(result.conflict.id)}`">查看预约详情</RouterLink>
      </template>
      <RouterLink v-else class="ui-link" to="/m1/reservations">您在该时段已有预约，查看我的预约</RouterLink>
    </section>
    <SeatSearchResults v-else-if="result?.items.length" :seats="result.items" :selected-id="selected?.id" :busy="reserving" @select="select" />
    <section v-else-if="result" class="feature-panel ui-panel" role="status">该时段没有可预约的座位，试试调整时间或房间</section>
    <section v-else-if="!loading && !error" class="feature-panel ui-panel">
      <h2>从选择时间开始</h2>
      <p class="feature-note">查询结果依据你的院系、开放时间、现有预约、整室占用和维修状态实时筛选。</p>
    </section>
    <section v-if="selected" class="feature-panel ui-panel selection" aria-live="polite">
      <h2>确认预约 {{ selected.roomName }} · {{ selected.number }} 号座位</h2>
      <p>{{ filters.date }} {{ hourLabel(filters.start) }}–{{ hourLabel(filters.end) }} · 北京时间</p>
      <p class="feature-note">可提前 15 分钟签到，开始后满 15 分钟仍未签到将自动取消并记一次违约。</p>
      <p v-if="reservationError" class="feature-error" role="alert">{{ reservationError }}</p>
      <div class="feature-actions">
        <button class="ui-button ui-button--primary" :disabled="reserving || !hasPermission('seat:reserve')" @click="reserve">{{ reserving ? '正在预约…' : '确认预约' }}</button>
        <button class="ui-button" :disabled="reserving" @click="selected = null">重新选择</button>
      </div>
      <p v-if="!hasPermission('seat:reserve')" class="feature-error">当前身份没有个人预约权限。</p>
    </section>
  </div>
</template>

<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
.filter-fieldset { border: 0; margin: 0; padding: 0; min-width: 0; }
.feature-grid + .feature-grid { margin-top: 16px; }
.feature-panel { overflow-wrap: anywhere; }
.feature-panel h2 { font-size: 18px; }
.selection { position: sticky; bottom: 12px; margin-top: 18px; border-color: #8db8bd; z-index: 1; }
.selection h2, .selection p { margin: 0 0 6px; }
.selection .feature-actions { margin-top: 12px; }
@media (max-height: 540px) { .selection { position: static; } }
</style>
