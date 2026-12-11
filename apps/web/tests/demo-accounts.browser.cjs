// NODE_PATH=<Playwright modules> node apps/web/tests/demo-accounts.browser.cjs <staging dist> <production dist>
const { webkit } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { randomBytes } = require('node:crypto');

const origin = 'http://accounts.test';
const [staging, production] = process.argv.slice(2);
const accounts = ['stu-cs-01', 'stu-cs-02', 'stu-ee-01', 'leader-cs', 'teacher-cs', 'approver-cs', 'approver-ee',
  'venue-admin', 'room-admin', 'ops-admin', 'dispatcher', 'tech-01', 'tech-02', 'sysadmin'];
const testPassword = randomBytes(20).toString('hex');

async function openBuild(browser, directory, api) {
  const page = await browser.newPage({ viewport: { width: 320, height: 760 } });
  page.setDefaultTimeout(5000);
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname.startsWith('/api/')) return api(route, url.pathname);
    if (url.pathname.startsWith('/assets/')) return route.fulfill({ path: path.join(directory, 'assets', path.basename(url.pathname)) });
    return route.fulfill({ path: path.join(directory, 'index.html') });
  });
  return page;
}

async function main() {
  assert.ok(staging && production, 'Pass both built dist directories');
  for (const file of fs.readdirSync(path.join(production, 'assets'))) {
    assert.doesNotMatch(file, /DemoAccountsPage/);
    const asset = fs.readFileSync(path.join(production, 'assets', file), 'utf8');
    assert.doesNotMatch(asset, /["']\/test["']/);
    for (const marker of ['切换演示账号', 'stu-cs-01']) assert.ok(!asset.includes(marker), file + ' contains ' + marker);
  }

  // Exercise the real Vue session and router with an isolated D-01 transport fixture.
  const liveTokens = new Map();
  let sequence = 0;
  let revoked = 0;
  let failNextLogout = false;
  let holdLogin;
  const fixture = async (route, endpoint) => {
    const req = route.request();
    const token = (await req.headerValue('Authorization') || '').replace(/^Bearer /, '');
    if (endpoint.endsWith('/auth/login') && req.method() === 'POST') {
      const { username, password } = req.postDataJSON();
      assert.equal(token, '', 'The previous account should already be signed out');
      if (!accounts.includes(username) || password !== testPassword) return route.fulfill({ status: 401, json: { detail: '口令错误' } });
      if (holdLogin) await holdLogin;
      const accessToken = 'fixture-' + ++sequence;
      const user = { id: username, displayName: username, departmentId: null, permissions: username === 'sysadmin' ? ['room:manage'] : ['seat:reserve'] };
      liveTokens.set(accessToken, user);
      return route.fulfill({ json: { user, accessToken, expiresAt: new Date(Date.now() + 60000).toISOString() } });
    }
    if (endpoint.endsWith('/auth/logout') && req.method() === 'POST') {
      if (failNextLogout) {
        failNextLogout = false;
        return route.fulfill({ status: 503, json: {} });
      }
      assert.ok(liveTokens.delete(token), 'Logout should revoke the previous active token');
      revoked++;
      return route.fulfill({ status: 204 });
    }
    if (endpoint.endsWith('/auth/me') && liveTokens.has(token)) return route.fulfill({ json: liveTokens.get(token) });
    if (endpoint.endsWith('/notifications/unread-count')) return route.fulfill({ json: { count: 0 } });
    return route.fulfill({ status: 404, json: {} });
  };
  const browser = await webkit.launch();
  try {
    const prod = await openBuild(browser, production, fixture);
    await prod.goto(origin + '/test');
    await prod.getByRole('heading', { name: '这个页面暂时找不到' }).waitFor();
    await prod.goto(origin + '/login');
    await prod.getByLabel('密码', { exact: true }).waitFor();
    assert.equal(await prod.getByRole('link', { name: '切换演示账号' }).count(), 0);
    await prod.close();

    const page = await openBuild(browser, staging, fixture);
    const panel = () => page.getByRole('link', { name: '切换演示账号', exact: true }).click();
    const input = page.getByLabel('演示口令', { exact: true });
    const choose = username => page.getByRole('button', { name: new RegExp(' · ' + username + ' ') }).click();
    const signedIn = username => page.locator('.account-link').filter({ hasText: username }).waitFor();
    await page.goto(origin + '/login');
    await panel();
    assert.deepEqual(await page.locator('.account-option strong').allTextContents().then(labels => labels.map(label => label.split(' · ')[1])), accounts);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '320px panel overflows');
    await input.fill('wrong');
    await choose('sysadmin');
    await page.getByRole('alert').filter({ hasText: '口令错误' }).waitFor();
    await input.fill(testPassword);
    await choose('sysadmin');
    await signedIn('sysadmin');
    await page.getByRole('link', { name: '空间管理' }).waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '320px signed-in navigation overflows');
    assert.ok(await page.evaluate(secret => ![localStorage, sessionStorage].some(storage => Object.values(storage).some(value => value.includes(secret))), testPassword));

    await panel();
    failNextLogout = true;
    await choose('stu-cs-01');
    await page.getByRole('alert').waitFor();
    const oldToken = await page.evaluate(() => JSON.parse(sessionStorage.getItem('campus.session.v1'))?.accessToken);
    assert.equal(liveTokens.get(oldToken)?.id, 'sysadmin', 'Failed revocation must retain the old token for retry');
    assert.equal(sequence, 1, 'No new login until revocation succeeds');
    await choose('stu-cs-01');
    await signedIn('stu-cs-01');
    assert.equal(revoked, 1);
    assert.equal(await page.getByRole('link', { name: '空间管理' }).count(), 0);
    await panel();
    await page.getByRole('button', { name: '锁定切换面板' }).click();
    await input.waitFor();
    await input.fill(testPassword);
    await choose('tech-01');
    await signedIn('tech-01');
    await panel();
    await page.reload();
    await input.waitFor();
    await input.fill(testPassword);
    await choose('teacher-cs');
    await signedIn('teacher-cs');
    await page.locator('.account-link').click();
    await page.getByRole('button', { name: '退出登录' }).click();
    await page.getByLabel('密码', { exact: true }).waitFor();
    await panel();
    await input.waitFor();
    assert.equal(await input.inputValue(), '');
    assert.equal(liveTokens.size, 0);

    await input.fill(testPassword);
    await choose('stu-cs-02');
    await signedIn('stu-cs-02');
    await panel();
    let release;
    holdLogin = new Promise(resolve => { release = resolve; });
    const started = page.waitForRequest(req => req.url().endsWith('/auth/login'));
    await choose('sysadmin');
    await started;
    await page.getByRole('link', { name: '校园资源平台首页' }).click();
    await page.waitForURL(origin + '/');
    release();
    await page.waitForLoadState('networkidle');
    assert.equal(await page.evaluate(() => sessionStorage.getItem('campus.session.v1')), null);
    console.log('PASS production exclusion, 14 accounts, role change, revocation, lock, reload, logout and navigation cancellation');
  } finally { await browser.close(); }
}

main().catch(error => { console.error(error.message.replaceAll(testPassword, '[redacted]')); process.exitCode = 1; });
