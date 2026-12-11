<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { m1Api, type BookingSettings } from '../api';
import { errorMessage } from '../../../shared/api/client';
import RequestState from '../../../shared/components/RequestState.vue';

const settings = ref<BookingSettings>();
const loading = ref(false);
const saving = ref(false);
const error = ref('');
const saveError = ref('');
const message = ref('');

async function load() {
  loading.value = true;
  error.value = '';
  try { settings.value = await m1Api.settings(); }
  catch (cause) { error.value = errorMessage(cause); }
  finally { loading.value = false; }
}

async function save() {
  if (!settings.value || saving.value) return;
  saving.value = true;
  message.value = '';
  saveError.value = '';
  try {
    settings.value = await m1Api.updateSettings(settings.value);
    message.value = '预约设置已保存。';
  } catch (cause) { saveError.value = errorMessage(cause); }
  finally { saving.value = false; }
}

onMounted(load);
</script>
<template>
  <div>
    <header class="feature-header"><h1>预约设置</h1></header>
    <RequestState :loading="loading" :error="error" @retry="load" />
    <form v-if="settings && !loading && !error" class="feature-panel ui-panel" @submit.prevent="save">
      <fieldset :disabled="saving">
        <label class="feature-field">单次预约最长小时数
          <input v-model.number="settings.maxReservationHours" type="number" min="1" max="8" step="1" required />
        </label>
        <label class="feature-field">可提前预约天数
          <input v-model.number="settings.bookingHorizonDays" type="number" min="1" max="14" step="1" required />
        </label>
        <label class="feature-field">每人未开始预约数上限
          <input v-model.number="settings.maxUpcomingReservations" type="number" min="1" max="10" step="1" required />
        </label>
        <button class="ui-button ui-button--primary">{{ saving ? '正在保存…' : '保存设置' }}</button>
      </fieldset>
      <p v-if="message" class="feature-success" role="status">{{ message }}</p>
      <p v-if="saveError" class="feature-error" role="alert">{{ saveError }}</p>
    </form>
  </div>
</template>
<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>fieldset { border: 0; margin: 0; padding: 0; }</style>
