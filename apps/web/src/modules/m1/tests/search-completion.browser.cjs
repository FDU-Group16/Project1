// Run against a built Web app. Only HTTP responses are fixtures.
const assert = require('node:assert/strict');
const path = require('node:path');
const { webkit } = require('playwright');
const dist = path.resolve(process.argv[2] || path.join(__dirname, '../../../../dist'));
const origin = 'http://seat-filter.test';
const user = { id: 'student', displayName: '测试学生', departmentId: 'CS', permissions: ['seat:reserve', 'repair:report'] };
const room = { id: 'r3', code: 'H3-101', name: '三教101', building: '第三教学楼', active: true, retired: false, seatReservable: true, departmentId: null };
const rooms = [
  room, { ...room, id: 'r2', code: 'H2-301', name: '二教301', building: '第二教学楼', departmentId: 'cs' },
  { ...room, id: 'r4', name: '跨院系房间', departmentId: 'EE' }, { ...room, id: 'r5', name: '已停用', active: false },
];
const seats = ['A-2', 'A-10'].map(number => ({
  id: 'seat-' + number, number, roomId: room.id, roomName: room.name, roomCode: room.code, building: room.building,
  openHour: 8, closeHour: 22, departmentId: null, hasSocket: true, socketType: 'RAIL',
}));

async function test_M1_02_AC8_mobile_search() {
  const browser = await webkit.launch();
  try {
    const page = await browser.newPage({ viewport: { width: 360, height: 800 } });
    const errors = [];
    const queries = [];
    page.on('pageerror', error => errors.push(error.message));
    page.setDefaultTimeout(6000);
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname === '/m1') return route.fulfill({ path: path.join(dist, 'index.html') });
      if (url.pathname.startsWith('/assets/')) return route.fulfill({ path: path.join(dist, 'assets', path.basename(url.pathname)) });
      if (url.pathname === '/api/d/api/v1/auth/me') return route.fulfill({ json: user });
      if (url.pathname === '/api/d/api/v1/notifications/unread-count') return route.fulfill({ json: { count: 0 } });
      if (url.pathname === '/api/d/api/v1/rooms') return route.fulfill({ json: { items: rooms } });
      if (url.pathname === '/api/m1/api/v1/settings') return route.fulfill({ json: { maxReservationHours: 4 } });
      if (url.pathname === '/api/m1/api/v1/seats') {
        const query = Object.fromEntries(url.searchParams);
        queries.push(query);
        if (query.socket === 'FIXED') return route.fulfill({ json: { items: [], userConflict: true, conflict: {
          id: 'my-booking', roomName: '二教301', seatNumber: 'B-7', startsAt: query.startsAt, endsAt: query.endsAt,
        } } });
        if (query.socket === 'ANY') return route.fulfill({ json: { items: [], userConflict: false } });
        if (query.socket === 'ANY_SOCKET') return route.fulfill({ status: 422, json: { code: 'OUTSIDE_OPENING_HOURS', detail: '该自习室开放时间为 08:00–22:00' } });
        return route.fulfill({ json: { items: seats, userConflict: false } });
      }
      return route.fulfill({ status: 404, body: '' });
    });
    await page.addInitScript(student => {
      const expiresAt = new Date(Date.now() + 60000).toISOString();
      sessionStorage.setItem('campus.session.v1', JSON.stringify({ user: student, accessToken: 'seat-fixture', expiresAt }));
    }, user);
    await page.goto(origin + '/m1?date=2099-01-02&start=10&end=12', { waitUntil: 'networkidle' });
    const building = page.getByLabel(/^楼宇/);
    const location = page.getByLabel(/^房间/);
    const socket = page.getByLabel(/^电源/);
    const search = page.getByRole('button', { name: '查询座位', exact: true });
    assert.equal(await location.locator('option').count(), 3, 'Only eligible rooms plus the unrestricted option');
    await building.selectOption(room.building);
    assert.equal(await location.locator('option').count(), 2);
    await location.selectOption(room.id);
    await socket.selectOption('RAIL');
    await search.click();
    const seat = page.getByRole('button', { name: '三教101 A-2号座位，导轨插座' });
    await seat.waitFor();
    assert.deepEqual(queries[0], {
      socket: 'RAIL', building: room.building, roomId: room.id,
      startsAt: '2099-01-02T02:00:00.000Z', endsAt: '2099-01-02T04:00:00.000Z',
    });
    assert.match(await page.locator('summary').innerText(), /08:00–22:00/);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    await seat.click();
    const confirm = page.getByRole('button', { name: '确认预约', exact: true });
    await confirm.waitFor();
    await socket.selectOption('FIXED');
    assert.equal(await confirm.count(), 0);
    await search.click();
    await page.getByText('您在该时段已预约 二教301 B-7').waitFor();
    assert.equal(await page.getByRole('link', { name: '查看预约详情' }).getAttribute('href'), '/m1/reservations/my-booking');
    await socket.selectOption('ANY_SOCKET');
    await search.click();
    await page.getByRole('alert').filter({ hasText: '该自习室开放时间为 08:00–22:00' }).waitFor();
    await building.selectOption('第二教学楼');
    assert.equal(await location.inputValue(), '');
    await socket.selectOption('ANY');
    await search.click();
    await page.getByText('该时段没有可预约的座位，试试调整时间或房间').waitFor();
    assert.equal(queries.at(-1).roomId, undefined);
    assert.deepEqual(errors, []);
    console.log('PASS M1-02-AC8: 360px room filters, seat selection, conflict link, opening hours, empty results');
  } finally {
    await browser.close();
  }
}
test_M1_02_AC8_mobile_search().catch(error => { console.error(error); process.exitCode = 1; });
