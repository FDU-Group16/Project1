// Build apps/web first. Run with Playwright and WebKit installed (optional argument: dist directory).
const assert = require('node:assert/strict');
const path = require('node:path');
const { webkit } = require('playwright');

const dist = path.resolve(process.argv[2] || path.join(__dirname, '../../../../dist'));
const origin = 'http://seat-search.test';
const student = { id: 'student', displayName: '测试学生', departmentId: null, permissions: ['seat:reserve'] };
const seats = ['01', '02'].map(number => ({
  id: 'seat-' + number, number, roomId: 'test-room', roomName: '测试自习室',
  departmentId: null, hasSocket: false, socketType: 'NONE',
}));
const uuidV4 = /^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/i;

async function main() {
  const browser = await webkit.launch();
  try {
    const page = await browser.newPage();
    const submissions = [];
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
    page.setDefaultTimeout(5000);

    // Serve the actual build at an untrusted HTTP origin. Only the service responses are synthetic.
    await page.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname === '/m1') return route.fulfill({ path: path.join(dist, 'index.html') });
      if (url.pathname.startsWith('/assets/')) return route.fulfill({ path: path.join(dist, 'assets', path.basename(url.pathname)) });
      if (url.pathname === '/api/d/api/v1/auth/me') return route.fulfill({ json: student });
      if (url.pathname === '/api/d/api/v1/notifications/unread-count') return route.fulfill({ json: { count: 0 } });
      if (url.pathname === '/api/m1/api/v1/settings') return route.fulfill({ json: { maxReservationHours: 4 } });
      if (url.pathname === '/api/m1/api/v1/seats') return route.fulfill({ json: { items: seats } });
      if (url.pathname === '/api/m1/api/v1/reservations' && request.method() === 'POST') {
        submissions.push({ body: request.postDataJSON(), key: await request.headerValue('Idempotency-Key') });
        return route.fulfill({ status: 503, json: { detail: '测试重试 ' + submissions.length } });
      }
      return route.fulfill({ status: 404, body: '' });
    });
    await page.addInitScript(user => {
      const expiresAt = new Date(Date.now() + 60000).toISOString();
      sessionStorage.setItem('campus.session.v1', JSON.stringify({ user, accessToken: 'ui-test', expiresAt }));
    }, student);
    await page.goto(origin + '/m1', { waitUntil: 'networkidle' });
    assert.deepEqual(await page.evaluate(() => [isSecureContext, typeof crypto.randomUUID]), [false, 'undefined']);
    const search = page.getByRole('button', { name: '查询座位', exact: true });
    await search.waitFor().catch(error => { throw new Error([error.message, ...errors].join('\n')); });
    await search.click();

    const confirm = page.getByRole('button', { name: '确认预约', exact: true });
    for (const [index, chosen] of ['01', null, '02'].entries()) {
      if (chosen) await page.getByRole('button', { name: '测试自习室 ' + chosen + '号座位，无插座' }).click();
      await confirm.click();
      await page.getByRole('alert').filter({ hasText: '测试重试 ' + (index + 1) }).waitFor();
    }
    assert.deepEqual(submissions.map(({ body }) => body.seatId), ['seat-01', 'seat-01', 'seat-02']);
    for (const { key } of submissions) assert.match(key, uuidV4);
    assert.deepEqual(submissions[0], submissions[1], 'Retry must preserve both the key and the reservation payload');
    assert.notEqual(submissions[1].key, submissions[2].key, 'Selecting another seat must generate a new key');
    console.log('PASS HTTP seat search, UUIDv4, retry and changed seat');
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
