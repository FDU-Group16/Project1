// Build apps/web first, then run with Playwright Chromium (optional CHROME_PATH and dist argument).
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

const dist = path.resolve(process.argv[2] || path.join(__dirname, '../../../../dist'));
const origin = 'http://attendance.test';
const screenPath = '/m1/rooms/public/checkin-screen';
const m1 = '/api/m1/api/v1';
const codePath = m1 + '/rooms/public/check-in-code';
const student = { id: 'student', displayName: '测试学生', departmentId: null, permissions: ['seat:reserve'] };
const manager = { id: 'manager', displayName: '测试管理员', departmentId: null, permissions: ['room:manage'] };
const session = user => ({ user, accessToken: 'attendance-fixture', expiresAt: '2099-01-01T00:00:00Z' });
const room = { roomId: 'public', roomName: '第三教学楼 101' };
const booking = {
  ...room, id: 'booking1', userId: student.id, seatId: 'seat1', seatNumber: 'B-12', status: 'RESERVED',
  startsAt: '2030-01-16T02:00:00Z', endsAt: '2030-01-16T03:00:00Z',
  createdAt: '2030-01-15T02:00:00Z', checkedInAt: null,
};
const scanCode = 'FACED01234';

// Exercise the actual router, login flow and components. Only requests leaving the app get fixtures.
async function scenario(browser, user, handleM1, run) {
  const viewport = user === manager ? { width: 1366, height: 768 } : { width: 360, height: 800 };
  const page = await browser.newPage({ viewport, timezoneId: 'UTC' });
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  if (user) await page.addInitScript(value => {
    sessionStorage.setItem('campus.session.v1', JSON.stringify(value));
  }, session(user));
  await page.route('**/*', async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== origin) return route.abort();
    const { pathname } = url;
    if ([pathname, url.search, request.headers().referer || ''].some(part => part.includes(scanCode))) {
      errors.push('A scan code leaked into an HTTP URL or referrer');
    }
    if (request.isNavigationRequest()) return route.fulfill({ path: path.join(dist, 'index.html') });
    if (pathname.startsWith('/assets/')) {
      return route.fulfill({ path: path.join(dist, 'assets', path.basename(pathname)) });
    }
    if (pathname === '/api/d/api/v1/auth/context') return route.fulfill({ json: { mode: 'password' } });
    if (pathname === '/api/d/api/v1/auth/login' && request.method() === 'POST') {
      return route.fulfill({ json: session(student) });
    }
    if (pathname === '/api/d/api/v1/auth/me') return route.fulfill({ json: user || student });
    if (pathname === '/api/d/api/v1/notifications/unread-count') return route.fulfill({ json: { count: 0 } });
    if (pathname.startsWith(m1 + '/')) {
      if (request.headers().authorization !== 'Bearer attendance-fixture') errors.push('Missing M1 authorization');
      const response = await handleM1(url, request);
      if (response) return route.fulfill(response);
    }
    if (pathname.startsWith('/api/')) errors.push('Unexpected API call: ' + request.method() + ' ' + pathname);
    return route.fulfill({ status: 404, body: '' });
  });
  try {
    await run(page);
    assert.deepEqual(errors, []);
  } finally {
    await page.close();
  }
}

async function test_M1_07_AC2_screen_permission(browser) {
  await scenario(browser, student, () => null, async page => {
    await page.goto(origin + screenPath);
    await page.waitForURL(origin + '/403');
    await page.getByText('此页面需要相应访问权限').waitFor();
    assert.equal(await page.locator('.digits').count(), 0);
  });
}

async function test_M1_07_AC1_beijing_midnight(browser) {
  let count = 0;
  let release;
  const delayedResponse = new Promise(resolve => { release = resolve; });
  await scenario(browser, manager, async (url, request) => {
    if (url.pathname !== codePath || request.method() !== 'GET') return null;
    count++;
    if (count === 2) await delayedResponse;
    return { json: count === 1
      ? { ...room, date: '2030-01-15', code: 'ABCDE67890', expiresAt: '2030-01-15T16:00:00Z' }
      : { ...room, date: '2030-01-16', code: scanCode, expiresAt: '2030-01-16T16:00:00Z' } };
  }, async page => {
    // A UTC browser should still display Shanghai wall time and discard yesterday's QR at midnight.
    await page.clock.install({ time: new Date('2030-01-15T15:59:30Z') });
    await page.clock.pauseAt(new Date('2030-01-15T15:59:55Z'));
    await page.goto(origin + screenPath);
    const screen = page.getByRole('dialog', { name: '现场签到' });
    const digits = screen.locator('.digits');
    const qr = screen.getByRole('img', { name: '本房间签到二维码' });
    await screen.getByRole('heading', { name: room.roomName, level: 1 }).waitFor();
    assert.equal(await digits.innerText(), 'ABCDE-67890');
    const firstPath = await qr.locator('path').getAttribute('d');
    assert.ok(firstPath && firstPath.length > 1000);
    assert.equal(await screen.locator('time').innerText(), '23:59:55');
    await page.clock.runFor(1000);
    assert.equal(await screen.locator('time').innerText(), '23:59:56');
    assert.equal(count, 1);
    try {
      await Promise.all([page.waitForRequest(origin + codePath), page.clock.runFor(4000)]);
      assert.equal(await screen.locator('time').innerText(), '00:00:00');
      await digits.waitFor({ state: 'hidden' });
      await qr.waitFor({ state: 'hidden' });
    } finally {
      release();
    }
    await digits.waitFor();
    assert.equal(await digits.innerText(), 'FACED-01234');
    assert.notEqual(await qr.locator('path').getAttribute('d'), firstPath);
    await page.clock.runFor(59_000);
    assert.equal(count, 2);
    await Promise.all([page.waitForResponse(origin + codePath), page.clock.runFor(1000)]);
    assert.equal(count, 3);
    assert.equal(await digits.innerText(), 'FACED-01234');
  });
}

async function test_M1_08_AC6_mobile_confirmation(browser, user) {
  const calls = [];
  await scenario(browser, user, (url, request) => {
    if (url.pathname !== m1 + '/check-in') return null;
    calls.push([request.method(), url.search, request.postData() && request.postDataJSON()]);
    return { json: request.method() === 'GET' ? booking
      : { ...booking, status: 'CHECKED_IN', checkedInAt: '2030-01-16T02:03:00Z' } };
  }, async page => {
    await page.goto(origin + '/m1/checkin#room=public&code=' + scanCode);
    if (!user) {
      await page.locator('input[name=username]').waitFor();
      const login = new URL(page.url());
      assert.equal(login.pathname, '/login');
      assert.equal(login.searchParams.get('redirect'), '/m1/checkin/confirm');
      assert.equal(login.hash, '');
      assert.ok(!decodeURIComponent(login.href).includes(scanCode));
      assert.deepEqual(calls, []);
      await page.locator('input[name=username]').fill('student');
      await page.locator('input[name=password]').fill('fixture-only');
      await page.getByRole('button', { name: '登录', exact: true }).click();
    }
    const confirm = page.getByRole('button', { name: '确认签到', exact: true });
    await confirm.waitFor();
    assert.equal(page.url(), origin + '/m1/checkin/confirm');
    assert.equal(await page.evaluate(code => [localStorage, sessionStorage].some(
      store => JSON.stringify(store).includes(code)), scanCode), false);
    await page.getByRole('heading', { name: /第三教学楼 101.*B-12/ }).waitFor();
    assert.deepEqual(calls, [['GET', '?roomId=public', null]], 'Do not sign in before explicit confirmation');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await confirm.click();
    await page.getByRole('heading', { name: '签到成功', exact: true }).waitFor();
    assert.deepEqual(calls.slice(1), [['POST', '', { roomId: 'public', code: scanCode }]]);
    assert.equal(await confirm.count(), 0);
  });
}

async function test_M1_10_AC2_summary_and_retry(browser) {
  let attempts = 0;
  let empty = false;
  const breach = { ...room, id: 'breach1', reservationId: booking.id, seatId: booking.seatId,
    seatNumber: booking.seatNumber, occurredAt: '2030-01-16T02:15:00Z', reason: 'NO_SHOW' };
  await scenario(browser, student, (url, request) => {
    if (request.method() !== 'GET') return null;
    if (url.pathname === m1 + '/breaches/summary') {
      if (++attempts === 1) return { status: 503, json: { detail: '测试汇总暂时无法读取' } };
      return { json: empty ? { last30Days: 0, total: 0 } : { last30Days: 2, total: 18 } };
    }
    if (url.pathname === m1 + '/breaches') {
      return { json: empty ? { items: [], total: 0 } : { items: [breach], total: 18 } };
    }
  }, async page => {
    await page.goto(origin + '/m1/breaches');
    await page.getByRole('alert').filter({ hasText: '测试汇总暂时无法读取' }).waitFor();
    await page.getByRole('button', { name: '重试' }).click();
    const main = page.locator('#main-content');
    await main.getByRole('heading', { name: /第三教学楼 101.*B-12/ }).waitFor();
    const metrics = main.locator('.feature-metric');
    assert.equal(await metrics.filter({ hasText: '近 30 天违约次数' }).locator('strong').innerText(), '2');
    assert.equal(await metrics.filter({ hasText: '累计违约次数' }).locator('strong').innerText(), '18');
    assert.equal(attempts, 2);
    empty = true;
    await page.reload();
    await main.getByRole('heading', { name: '目前没有失约记录' }).waitFor();
    assert.deepEqual(await metrics.locator('strong').allInnerTexts(), ['0', '0']);
    assert.equal(await main.getByText(/第三教学楼 101/).count(), 0);
  });
}

async function test_M1_08_AC1_manual_entry_and_M1_14_AC1_waiver(browser) {
  let waived = false;
  let attempts = 0;
  await scenario(browser, student, (url, request) => {
    const detail = m1 + '/reservations/' + booking.id;
    if (url.pathname === m1 + '/settings') return { json: { maxReservationHours: 4 } };
    if (url.pathname === detail) {
      return { json: waived ? { ...booking, status: 'NO_SHOW', waiverReason: 'WAIVED_ROOM_UNDER_REPAIR' } : booking };
    }
    if (url.pathname === detail + '/check-in' && request.method() === 'POST') {
      attempts++;
      assert.deepEqual(request.postDataJSON(), { code: 'faced-01234' });
      return { json: { ...booking, status: 'CHECKED_IN', checkedInAt: '2030-01-16T01:45:00Z' } };
    }
  }, async page => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.clock.install({ time: new Date('2030-01-16T01:44:30Z') });
    await page.clock.pauseAt(new Date('2030-01-16T01:44:59Z'));
    await page.goto(origin + '/m1/reservations/' + booking.id);
    await page.getByText('签到窗口').waitFor();
    const input = page.getByLabel('签到编码', { exact: true });
    assert.equal(await input.count(), 0);
    await page.getByText(/09:45.*自动显示签到码输入框/).waitFor();
    await page.getByText(/09:45.*10:15.*不含截止时刻/).waitFor();
    await page.clock.runFor(1000);
    const cancel = page.getByRole('button', { name: '取消预约', exact: true });
    await cancel.waitFor();
    await input.fill('faced-01234');
    await page.getByRole('button', { name: '确认签到' }).click();
    await page.getByText('签到时间', { exact: true }).waitFor();
    assert.equal(attempts, 1);
    assert.equal(await cancel.count(), 0);
    assert.equal(await input.count(), 0);
    waived = true;
    await page.reload();
    await page.getByText(/本次未签到不计违约/).waitFor();
    assert.equal(await input.count(), 0);
  });
}

async function test_M1_08_AC2_window_closes_at_deadline(browser) {
  await scenario(browser, student, url => {
    if (url.pathname === m1 + '/reservations/' + booking.id) return { json: booking };
  }, async page => {
    await page.clock.install({ time: new Date('2030-01-16T02:14:30Z') });
    await page.clock.pauseAt(new Date('2030-01-16T02:14:59Z'));
    await page.goto(origin + '/m1/reservations/' + booking.id);
    const input = page.getByLabel('签到编码', { exact: true });
    await input.waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.clock.runFor(1000);
    await input.waitFor({ state: 'hidden' });
  });
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
  try {
    await test_M1_07_AC2_screen_permission(browser);
    await test_M1_07_AC1_beijing_midnight(browser);
    await test_M1_08_AC6_mobile_confirmation(browser, student);
    await test_M1_08_AC6_mobile_confirmation(browser, null);
    await test_M1_10_AC2_summary_and_retry(browser);
    await test_M1_08_AC1_manual_entry_and_M1_14_AC1_waiver(browser);
    await test_M1_08_AC2_window_closes_at_deadline(browser);
    console.log('PASS M1-07 screen permissions, clock and rotation; M1-08 mobile confirmation and login; M1-10 summary, retry and empty view; M1-14 detail and typed entry');
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
