// Keep the code in memory across the SPA login redirect, never in browser storage.
type Scan = { roomId: string; code: string; expiresAt: number };
let pending: Scan | undefined;
let timer: number | undefined;
const lifetime = 5 * 60_000;

export function captureScan(hash: string) {
  window.clearTimeout(timer);
  pending = undefined;
  const params = new URLSearchParams(hash.slice(1));
  const roomId = params.get('room');
  const code = params.get('code');
  if (!roomId || roomId.length > 128 || !code || !/^[0-9A-F]{10}$/i.test(code)) return;
  pending = { roomId, code, expiresAt: Date.now() + lifetime };
  timer = window.setTimeout(() => { pending = undefined; }, lifetime);
}

export function takeScan() {
  const scan = pending;
  pending = undefined;
  window.clearTimeout(timer);
  return scan && Date.now() < scan.expiresAt ? scan : undefined;
}
