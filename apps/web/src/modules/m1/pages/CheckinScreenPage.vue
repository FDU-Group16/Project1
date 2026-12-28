<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { errorMessage } from '../../../shared/api/client';
import { m1Api } from '../api';
import { checkinQr } from '../checkinQr';

const roomId = String(useRoute().params.roomId);
const router = useRouter();
const back = '/m1/rooms/' + encodeURIComponent(roomId) + '/provenance';
const dialog = ref<HTMLDialogElement>();
const screen = ref<Awaited<ReturnType<typeof m1Api.code>>>();
const error = ref('');
const busy = ref(false);
const now = ref(Date.now());
const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', hourCycle: 'h23', hour: '2-digit', minute: '2-digit', second: '2-digit',
});
const qr = computed(() => {
  if (!screen.value) return null;
  const url = new URL(router.resolve('/m1/checkin').href, window.location.origin);
  url.hash = new URLSearchParams({ room: roomId, code: screen.value.code }).toString();
  return checkinQr(url.href);
});
let timer: number;
let refreshAt = 0;

async function refresh() {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  refreshAt = Date.now() + 60_000;
  try {
    const result = await m1Api.code(roomId);
    if (result.roomId !== roomId || !/^[0-9A-F]{10}$/.test(result.code)
        || !(Date.parse(result.expiresAt) > Date.now())) {
      error.value = '签到码不可用，请检查设备时间并刷新。';
      screen.value = undefined;
    } else {
      screen.value = result;
    }
  } catch (cause) {
    screen.value = undefined;
    error.value = errorMessage(cause);
  } finally {
    busy.value = false;
  }
}

function tick() {
  now.value = Date.now();
  if (screen.value && now.value >= Date.parse(screen.value.expiresAt)) {
    screen.value = undefined;
    refreshAt = 0;
  }
  if (now.value >= refreshAt && !document.hidden) void refresh();
}
onMounted(() => {
  dialog.value?.showModal();
  tick();
  timer = window.setInterval(tick, 1000);
  document.addEventListener('visibilitychange', tick);
});
onBeforeUnmount(() => {
  window.clearInterval(timer);
  document.removeEventListener('visibilitychange', tick);
  dialog.value?.close();
});
</script>

<template>
  <dialog ref="dialog" class="display" aria-label="现场签到" @cancel.prevent="router.push(back)">
    <div class="stage">
      <header>
        <span>校园资源服务平台　/　现场签到</span>
        <RouterLink :to="back">退出大屏</RouterLink>
      </header>
      <main v-if="screen">
        <section>
          <h1>{{ screen.roomName }}</h1>
          <p>今日签到码</p>
          <strong class="digits">{{ screen.code.slice(0, 5) }}-{{ screen.code.slice(5) }}</strong>
          <p>可提前 15 分钟签到，开始后满 15 分钟截止。<br />请扫码确认或在「我的预约」中输入上方签到码。</p>
        </section>
        <figure v-if="qr">
          <svg :viewBox="'0 0 ' + qr.size + ' ' + qr.size" shape-rendering="crispEdges" role="img" aria-label="本房间签到二维码">
            <rect width="100%" height="100%" fill="white" />
            <path :d="qr.path" fill="black" />
          </svg>
          <figcaption>用手机相机扫码签到</figcaption>
        </figure>
        <p v-else>链接过长，请手动输入签到码。</p>
      </main>
      <section v-else-if="error" role="alert">
        <h1>暂时无法展示签到码</h1>
        <p>{{ error }}</p>
        <button class="ui-button" @click="refresh">重新获取</button>
      </section>
      <p v-else role="status">正在获取今日签到码…</p>
      <footer>
        <span>{{ screen?.date }}　北京时间 <time>{{ clock.format(now) }}</time></span>
        <span>每日零点换码，请勿转发</span>
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
.display { position:fixed; inset:0; width:100%; height:100%; max-width:none; max-height:none; border:none;
  padding:0; margin:0; color:#f5fbff; background:#0c2833; font-variant-numeric:tabular-nums; }
.stage { display:flex; flex-direction:column; min-height:100%; padding:4vh 6vw; gap:4vh; justify-content:space-between; }
header,footer,main { display:flex; justify-content:space-between; align-items:center; gap:1rem; }
header,footer { flex-wrap:wrap; font-size:clamp(14px,1.5vw,24px); color:#d7e8ed; }
header { border-bottom:1px solid #46626c; padding-bottom:3vh; }
footer { border-top:1px solid #46626c; padding-top:3vh; }
a { color:inherit; text-decoration:underline; text-underline-offset:5px; }
time { font-size:1.25em; color:white; }
section { min-width:0; overflow-wrap:anywhere; }
h1 { font-size:clamp(28px,4vw,86px); color:white; margin:0 0 .8em; }
.digits { display:block; color:#98f5d2; font:bold 6.6vw/1.35 ui-monospace,monospace; white-space:nowrap; }
p,figcaption { font-size:clamp(16px,1.7vw,32px); line-height:1.65; color:#d7e8ed; margin:.6em 0; }
figure { margin:0; flex:none; text-align:center; }
svg { width:min(32vw,52vh); display:block; }
@media(max-width:760px) {
  main { flex-direction:column; text-align:center; }
  .digits { font-size:11.5vw; }
  svg { width:min(64vw,36vh); }
  header,footer { font-size:13px; }
  .stage { gap:24px; }
}
</style>
