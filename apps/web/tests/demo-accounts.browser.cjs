// NODE_PATH=<Playwright modules> node apps/web/tests/demo-accounts.browser.cjs <staging dist> <production dist>
const { webkit } = require('playwright');
const assert = require('node:assert/strict');
const { randomBytes } = require('node:crypto');
const { createServer } = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

const [staging, production] = process.argv.slice(2);
const invite = randomBytes(24).toString('base64url');
const accounts = ['stu-cs-01', 'stu-cs-02', 'stu-ee-01', 'leader-cs', 'teacher-cs', 'approver-cs', 'approver-ee',
  'venue-admin', 'room-admin', 'ops-admin', 'dispatcher', 'tech-01', 'tech-02', 'sysadmin'];
const key = 'campus.session.v1';

async function main() {
  assert.ok(staging && production, 'Pass both built dist directories');
  for (const file of fs.readdirSync(path.join(production, 'assets'))) {
    assert.doesNotMatch(file, /DemoAccountsPage/);
    const asset = fs.readFileSync(path.join(production, 'assets', file), 'utf8');
    assert.doesNotMatch(asset, /["']\/test["']|\/test\/(activate|session)|切换演示账号|stu-cs-01/);
  }
  let dir = production;
  let allowedAdminToken;
  let activations = 0;
  let attempts = 0;
  let fail = false;
  let hold;
  let issued = 0;
  const sessions = new Map();
  const makeSession = username => {
    const user = { id: username, displayName: username, departmentId: null, permissions: username === 'sysadmin' ? ['room:manage'] : ['seat:reserve'] };
    const session = { user, accessToken: 'fixture-' + ++issued, expiresAt: new Date(Date.now() + 3600000).toISOString() };
    sessions.set(session.accessToken, session);
    return session;
  };
  // Real HTTP delivery lets WebKit enforce HttpOnly and the cookie's path scope. Service data is synthetic.
  const server = createServer(async (req, res) => {
    try {
      const pathname = new URL(req.url, 'http://fixture.invalid').pathname;
      const bearer = (req.headers.authorization || '').replace(/^Bearer /, '');
      const cookie = (req.headers.cookie || '').includes('tester=fixture');
      const send = (status, body) => { res.writeHead(status, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(body)); };
      assert.ok(!req.url.includes(invite) && !(req.headers.referer || '').includes(invite));
      if (req.method === 'POST') {
        const parts = [];
        for await (const chunk of req) parts.push(chunk);
        const input = JSON.parse(Buffer.concat(parts).toString() || '{}');
        if (pathname.startsWith('/test/') && req.headers.origin !== 'http://' + req.headers.host) {
          return send(403, { code: 'PICKER_ORIGIN_DENIED' });
        }
        if (pathname === '/test/activate') {
          activations++;
          assert.deepEqual(Object.keys(input), ['invite']);
          if (input.invite !== invite) return send(403, {});
          res.setHeader('Set-Cookie', 'tester=fixture; Path=/test; HttpOnly; SameSite=Strict');
          return send(204);
        }
        if (pathname === '/test/session') {
          attempts++;
          const { username } = input;
          assert.deepEqual(input, { username });
          assert.ok(accounts.includes(username));
          if (!cookie && !(bearer && bearer === allowedAdminToken)) return send(403, {});
          if (fail) return send(503, {});
          if (hold) await hold;
          const next = makeSession(username);
          sessions.delete(bearer);
          return send(200, next);
        }
        if (pathname.endsWith('/auth/logout')) { sessions.delete(bearer); return send(204); }
        return send(404, {});
      }
      if (pathname.startsWith('/api/')) {
        assert.equal(cookie, false, 'Tester cookie should be confined to /test');
        if (pathname.endsWith('/auth/me')) return send(sessions.has(bearer) ? 200 : 401, sessions.get(bearer)?.user || {});
        if (pathname.endsWith('/unread-count')) return send(200, { count: 0 });
        if (pathname.endsWith('/settings')) return send(200, { maxReservationHours: 4 });
        return send(200, { items: [] });
      }
      const file = pathname.startsWith('/assets/') ? path.join(dir, 'assets', path.basename(pathname)) : path.join(dir, 'index.html');
      const types = { '.js': 'application/javascript', '.css': 'text/css', '.html': 'text/html' };
      res.writeHead(200, { 'Content-Type': types[path.extname(file)] || 'application/octet-stream' });
      res.end(fs.readFileSync(file));
    } catch (error) { res.destroy(); throw error; }
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = 'http://127.0.0.1:' + server.address().port;
  let browser;
  try {
    browser = await webkit.launch();
    const page = await browser.newPage({ viewport: { width: 320, height: 800 } });
    page.setDefaultTimeout(5000);
    await page.addInitScript(() => {
      const fetchRequest = window.fetch;
      window.fetch = function(input, options) {
        if (input === '/test/activate') window.inviteScrubbedAtExchange = !location.hash;
        return fetchRequest.call(this, input, options);
      };
    });
    const choose = username => page.getByRole('button', { name: new RegExp(' · ' + username + ' ') }).click();
    const panel = () => page.getByRole('link', { name: '切换演示账号', exact: true }).click();
    const stored = () => page.evaluate(k => JSON.parse(sessionStorage.getItem(k)), key);
    const heading = page.getByRole('heading', { name: '切换演示账号' });

    await page.goto(origin + '/test');
    await page.getByRole('heading', { name: '这个页面暂时找不到' }).waitFor();
    await page.goto(origin + '/login');
    await page.getByLabel('密码', { exact: true }).waitFor();
    assert.equal(await page.getByRole('link', { name: '切换演示账号' }).count(), 0);
    dir = staging;
    await page.reload();
    await panel();
    await heading.waitFor();
    assert.equal(await page.locator('input').count(), 0);
    assert.deepEqual(await page.locator('.account-option strong').allTextContents().then(labels => labels.map(label => label.split(' · ')[1])), accounts);
    await choose('sysadmin');
    await page.getByRole('alert').filter({ hasText: '请从团队测试链接进入' }).waitFor();
    assert.equal(await stored(), null);

    const failedActivation = page.waitForResponse(r => r.url().endsWith('/test/activate'));
    await page.evaluate(() => { location.hash = 'invite=invalid-fixture'; });
    assert.equal((await failedActivation).status(), 403);
    await page.waitForURL(origin + '/test');
    await page.goto(origin + '/test?source=team#invite=' + invite);
    await page.waitForURL(origin + '/test?source=team');
    await heading.waitFor();
    await page.waitForFunction(() => window.inviteScrubbedAtExchange === true);
    await choose('sysadmin');
    await page.waitForURL(origin + '/');
    const first = await stored();
    await page.getByRole('link', { name: '空间管理' }).waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.equal(activations, 2);
    assert.equal(await page.evaluate(secret => JSON.stringify([sessionStorage, localStorage, history.state]).includes(secret), invite), false);
    await panel();
    assert.equal(await page.evaluate(() => document.cookie.includes('tester=')), false);
    await page.reload();
    await heading.waitFor();
    assert.equal(activations, 2, 'Refreshing the cleaned URL must not replay the invitation');
    fail = true;
    await choose('stu-cs-01');
    await page.getByRole('alert').waitFor();
    assert.deepEqual(await stored(), first);
    fail = false;
    await choose('stu-cs-01');
    await page.waitForURL(origin + '/');
    const second = await stored();
    assert.equal(second.user.id, 'stu-cs-01');
    assert.equal(sessions.has(first.accessToken), false);
    await page.goto(origin + '/m1');
    await page.getByRole('button', { name: '查询座位' }).waitFor();
    await page.context().clearCookies();
    await panel();
    await choose('sysadmin');
    await page.getByRole('alert').filter({ hasText: '请从团队测试链接进入' }).waitFor();
    assert.deepEqual(await stored(), second);

    const admin = makeSession('sysadmin');
    allowedAdminToken = admin.accessToken;
    await page.evaluate(([k, value]) => sessionStorage.setItem(k, JSON.stringify(value)), [key, admin]);
    await page.reload();
    await heading.waitFor();
    const before = attempts;
    let release;
    hold = new Promise(resolve => { release = resolve; });
    const started = page.waitForRequest(req => req.url().endsWith('/test/session'));
    await page.getByRole('button', { name: / · tech-01 / }).evaluate(button => { button.click(); button.click(); });
    await started;
    assert.equal(await page.locator('.account-option:enabled').count(), 0);
    await page.getByRole('link', { name: '校园资源平台首页' }).click();
    await page.waitForURL(origin + '/');
    release();
    await page.waitForLoadState('networkidle');
    assert.equal(attempts, before + 1);
    assert.deepEqual(await stored(), admin, 'A late result must not install a different user');
    assert.ok([...sessions.values()].some(s => s.user.id === 'tech-01'), 'Existing admin could select a role without an invitation cookie');
    const insecure = await browser.newPage();
    const sent = [];
    await insecure.addInitScript(([k, value]) => sessionStorage.setItem(k, JSON.stringify(value)), [key, admin]);
    await insecure.route('http://picker.test/**', route => {
      const p = new URL(route.request().url()).pathname;
      if (route.request().isNavigationRequest()) return route.fulfill({ path: path.join(staging, 'index.html') });
      if (p.startsWith('/assets/')) return route.fulfill({ path: path.join(staging, 'assets', path.basename(p)) });
      sent.push(p);
      return route.fulfill({ status: 403, json: {} });
    });
    await insecure.goto('http://picker.test/test?team=1#invite=blocked-fixture');
    await insecure.waitForURL('http://picker.test/test?team=1');
    assert.equal(await insecure.evaluate(() => isSecureContext), false);
    await insecure.getByRole('button', { name: / · sysadmin / }).click();
    await insecure.getByRole('alert').filter({ hasText: '当前地址未开放安全测试入口' }).waitFor();
    assert.deepEqual(sent, [], 'No invitations or Bearer requests over insecure public HTTP');
    console.log('PASS invitation exchange, URL cleanup, HttpOnly cookie, role gate, shared session, retry, cancellation and production exclusion');
  } finally {
    if (browser) await browser.close();
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  }
}

main().catch(error => { console.error(error.message.replaceAll(invite, '[redacted]')); process.exitCode = 1; });
