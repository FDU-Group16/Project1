<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { m1Api, formatTime, type Reservation } from '../api';
import { takeScan } from '../scan';
import { errorMessage } from '../../../shared/api/client';

const scan = takeScan();
const booking = ref<Reservation>();
const busy = ref(false);
const error = ref('');
const rescan = '请重新扫描自习室大屏上的二维码，或在预约详情中输入签到码。';

async function requestBooking(confirm = false) {
  if (busy.value) return;
  if (!scan || Date.now() >= scan.expiresAt) {
    error.value = rescan;
    booking.value = undefined;
    return;
  }
  busy.value = true;
  error.value = '';
  try {
    booking.value = confirm
      ? await m1Api.checkInByRoom(scan.roomId, scan.code)
      : await m1Api.checkInCandidate(scan.roomId);
  } catch (cause) {
    error.value = errorMessage(cause);
  } finally {
    busy.value = false;
  }
}
onMounted(() => requestBooking());
</script>

<template>
  <section class="scan">
    <header class="feature-header">
      <p class="ui-eyebrow">CHECK IN</p>
      <h1>{{ booking?.checkedInAt ? '签到成功' : '扫码签到' }}</h1>
      <p>请核对现场的自习室和座位。可提前 15 分钟签到，预约开始后满 15 分钟截止。</p>
    </header>
    <div class="feature-panel ui-panel">
      <p v-if="busy && !booking" role="status">正在查找本人的预约…</p>
      <template v-if="booking">
        <h2>{{ booking.roomName }} · {{ booking.seatNumber }} 号座位</h2>
        <p class="feature-note">{{ formatTime(booking.startsAt) }} – {{ formatTime(booking.endsAt) }}（北京时间）</p>
        <p v-if="booking.checkedInAt" class="feature-success" role="status">已于 {{ formatTime(booking.checkedInAt) }} 签到</p>
      </template>
      <p v-if="error" class="feature-error" role="alert">{{ error }}</p>
      <div class="feature-actions">
        <button v-if="booking?.status === 'RESERVED'" class="ui-button ui-button--primary" :disabled="busy" @click="requestBooking(true)">
          {{ busy ? '正在签到…' : '确认签到' }}
        </button>
        <button v-if="!booking && error && error !== rescan" class="ui-button" :disabled="busy" @click="requestBooking()">重新查找</button>
        <RouterLink to="/m1/reservations" class="ui-button">我的预约</RouterLink>
      </div>
    </div>
  </section>
</template>

<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
.scan { max-width: 580px; margin: auto; overflow-wrap: anywhere; }
h2 { margin: 0 0 12px; font-size: 20px; }
</style>
