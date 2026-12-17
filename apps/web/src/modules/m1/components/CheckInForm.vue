<script setup lang="ts">
import { ref } from 'vue';
import { m1Api, type Reservation } from '../api';
import { errorMessage } from '../../../shared/api/client';
const props = defineProps<{ reservation: Reservation }>();
const emit = defineEmits<{ updated: [reservation: Reservation] }>();
const code = ref(''); const busy = ref(false); const error = ref('');
async function submit() { if (busy.value) return; busy.value = true; error.value = ''; try { emit('updated', await m1Api.checkIn(props.reservation.id, code.value.trim())); code.value = ''; } catch (cause) { error.value = errorMessage(cause); } finally { busy.value = false; } }
</script>
<template><form class="feature-panel ui-panel" @submit.prevent="submit"><h2>到场签到</h2><p class="feature-note">请输入自习室现场展示的当日签到码。可提前 15 分钟签到，请在预约开始后 15 分钟内完成。</p><label class="feature-field">签到编码<input v-model="code" autocomplete="off" inputmode="text" autocapitalize="characters" spellcheck="false" aria-describedby="m1-checkin-code-hint" required maxlength="64" placeholder="例如 A1B2C3D4E5" /></label><p id="m1-checkin-code-hint" class="feature-note check-in-hint">编码共 10 位，由数字和 A–F 字母组成，大小写均可，可保留空格和连字符。</p><p v-if="error" class="feature-error" role="alert">{{ error }}</p><div class="feature-actions"><button class="ui-button ui-button--primary" :disabled="busy">{{ busy ? '正在签到…' : '确认签到' }}</button></div></form></template>
<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>.check-in-hint{margin-top:12px}</style>
