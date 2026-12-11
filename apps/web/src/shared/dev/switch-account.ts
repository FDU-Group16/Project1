import { ref, watch } from 'vue';
import { router } from '../../router';
import { demoAccountsLink } from './link';
import { errorMessage } from '../api/client';
import { auth, login, logout } from '../auth';

// Module memory belongs to this tab. Ordinary logout, expiry and refresh forget the password.
let password = '';
export const unlocked = ref(false);
export const switching = ref(false);
export const switchError = ref('');
let attempt: AbortController | undefined;

// A successful logout remounts RouterView within the same route, even during a pending switch.
watch(() => router.currentRoute.value.path, (_to, from) => {
  if (from === demoAccountsLink?.to) {
    attempt?.abort();
    switchError.value = '';
  }
}, { flush: 'sync' });

export function lock() {
  password = '';
  unlocked.value = false;
}
watch(() => auth.session, session => { if (!session) lock(); }, { flush: 'sync' });

export async function switchAccount(username: string, enteredPassword: string) {
  if (switching.value) return false;
  const credential = enteredPassword || password;
  if (!credential) return false;
  attempt = new AbortController();
  const { signal } = attempt;
  switching.value = true;
  switchError.value = '';
  try {
    if (auth.session) {
      try { await logout({ requireRevocation: true }); }
      catch {
        if (!signal.aborted) switchError.value = '未能确认上一账号已退出。请重试切换。';
        return false;
      }
    }
    signal.throwIfAborted();
    await login(username, credential, signal);
    password = credential;
    unlocked.value = true;
    return true;
  } catch (error) {
    if (!signal.aborted) switchError.value = errorMessage(error);
    return false;
  } finally {
    attempt = undefined;
    switching.value = false;
  }
}
