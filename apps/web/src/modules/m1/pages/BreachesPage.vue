<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { m1Api, formatTime, type Breach, type BreachSummary } from '../api';
import { errorMessage } from '../../../shared/api/client';
import RequestState from '../../../shared/components/RequestState.vue';

const offset = ref(0);
const summary = ref<BreachSummary>();
const items = ref<Breach[]>([]);
const loading = ref(false);
const error = ref('');

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const [page, counts] = await Promise.all([m1Api.breaches(offset.value), m1Api.breachesSummary()]);
    items.value = page.items;
    summary.value = counts;
  } catch (cause) {
    error.value = errorMessage(cause);
  } finally {
    loading.value = false;
  }
}

onMounted(load);
function page(next: number) { offset.value = next; void load(); }
</script>

<template>
  <div>
    <header class="feature-header">
      <p class="ui-eyebrow">ATTENDANCE HISTORY</p>
      <h1>失约记录</h1>
      <p>仅统计本人的违约。预约开始时自习室处于维修限制的，未签到也不计入违约。</p>
    </header>
    <div v-if="summary && !loading && !error">
      <div class="feature-metrics" aria-label="个人违约统计">
        <div class="feature-metric ui-panel"><strong>{{ summary.last30Days }}</strong><span>近 30 天违约次数</span></div>
        <div class="feature-metric ui-panel"><strong>{{ summary.total }}</strong><span>累计违约次数</span></div>
      </div>
      <p class="feature-note">30 天内第 3 次违约时会收到提醒，预约权限不受影响。计划有变时，请在预约开始前取消。</p>
    </div>
    <RequestState :loading="loading" :error="error" :empty="!items.length" empty-text="目前没有失约记录" @retry="load" />
    <div v-if="!loading && !error" class="feature-list">
      <article v-for="item in items" :key="item.id" class="feature-panel ui-panel">
        <div class="feature-row">
          <div>
            <h2>{{ item.roomName }} · {{ item.seatNumber }} 号座位</h2>
            <p>{{ formatTime(item.occurredAt) }} · 北京时间</p>
          </div>
          <span class="ui-badge">{{ item.reason === 'NO_SHOW' ? '未按时签到' : item.reason }}</span>
        </div>
        <RouterLink :to="'/m1/reservations/' + encodeURIComponent(item.reservationId)" class="ui-link">查看关联预约</RouterLink>
      </article>
    </div>
    <div v-if="!loading && !error && summary && summary.total > 10" class="feature-actions" aria-label="分页">
      <button class="ui-button" :disabled="offset === 0" @click="page(offset - 10)">上一页</button>
      <span>{{ Math.floor(offset / 10) + 1 }} / {{ Math.ceil(summary.total / 10) }}</span>
      <button class="ui-button" :disabled="offset + 10 >= summary.total" @click="page(offset + 10)">下一页</button>
    </div>
  </div>
</template>
<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
.feature-row { margin-bottom: 16px; overflow-wrap: anywhere; }
.feature-note { margin: 0 0 20px; }
</style>
