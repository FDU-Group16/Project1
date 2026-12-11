// NODE_PATH=<Playwright modules> node apps/web/tests/demo-accounts.browser.cjs <staging dist> <production dist> <sandbox dist>
const { webkit } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const origin = 'http://accounts.test';
const [staging, production, sandbox] = process.argv.slice(2);
const accounts = ['stu-cs-01', 'stu-cs-02', 'stu-ee-01', 'leader-cs', 'teacher-cs', 'approver-cs', 'approver-ee',
  'venue-admin', 'room-admin', 'ops-admin', 'dispatcher', 'tech-01', 'tech-02', 'sysadmin'];
const rootKey = 'campus.session.v1';
const sandboxKey = 'campus.sandbox.session.v1';
const student = { id: 'stu-cs-01', displayName: 'stu-cs-01', departmentId: 'CS', permissions: ['seat:reserve', 'repair:report'] };
// Include permission combinations beyond the built-in role defaults to catch checks based on role names.
const fixturePermissions = {
  'stu-ee-01': ['user:manage'],
  'tech-01': ['repair:work', 'repair:report'],
  'tech-02': ['repair:work'],
  'teacher-cs': ['application:create', 'repair:report'],
  'approver-cs': ['application:create', 'approval:dept', 'room:manage'],
  'approver-ee': ['approval:dept'],
  'ops-admin': ['operations:read'],
  'room-admin': ['room:manage'],
  'sysadmin': ['config:manage'],
  'leader-cs': [],
};


async function main() {
  assert.ok(staging && production && sandbox, 'Pass staging, production and sandbox dist directories');
  for (const directory of [staging, production]) {
    for (const file of fs.readdirSync(path.join(directory, 'assets'))) {
      assert.doesNotMatch(file, /DemoAccountsPage/);
      const asset = fs.readFileSync(path.join(directory, 'assets', file), 'utf8');
      for (const marker of ['/test/session', 'stu-cs-01']) assert.ok(!asset.includes(marker), file + ' contains ' + marker);
      if (directory === production) assert.doesNotMatch(asset, /["']\/test["']|切换演示账号/);
    }
  }
  const browser = await webkit.launch();
  try {
    const requests = [];
    const repairKeys = [];
    const tokens = new Map();
    let fail = 0;
    let hold;
    let sequence = 0;
    const session = (user, accessToken) => ({ user, accessToken, expiresAt: new Date(Date.now() + 3600000).toISOString() });
    const rootSession = session({ ...student, id: 'team', displayName: 'Team' }, 'team-fixture');
    const page = await browser.newPage({ viewport: { width: 320, height: 800 } });
    page.setDefaultTimeout(5000);
    // Three real Web builds, two independent service fixtures, all served in the same browser origin.
    let rootBuild = production;
    await page.route('**/*', async route => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.origin !== origin) return route.abort();
      const p = url.pathname;
      const inSandbox = rootBuild === staging && (p === '/test' || p.startsWith('/test/'));
      const dir = inSandbox ? sandbox : rootBuild;
      if (p.includes('/assets/')) return route.fulfill({ path: path.join(dir, 'assets', path.basename(p)) });
      if (req.isNavigationRequest()) return route.fulfill({ path: path.join(dir, 'index.html') });
      const bearer = (await req.headerValue('Authorization') || '').replace(/^Bearer /, '');
      requests.push({ path: p, source: new URL(req.frame().url()).pathname, bearer });
      if (p === '/test/session') {
        assert.equal(req.method(), 'POST');
        const { username } = req.postDataJSON();
        assert.deepEqual(req.postDataJSON(), { username }, 'Picker may send only the selected username in the body');
        assert.ok(accounts.includes(username));
        assert.ok(!bearer || tokens.has(bearer), 'Picker received a token outside the sandbox');
        if (hold) await hold;
        if (fail) return route.fulfill({ status: fail, json: {} });
        const permissions = fixturePermissions[username] ?? student.permissions;
        const user = { ...student, id: username, displayName: username, permissions };
        const next = session(user, 'sandbox-fixture-' + ++sequence);
        if (bearer) tokens.delete(bearer);
        tokens.set(next.accessToken, user);
        return route.fulfill({ json: next });
      }
      if (p.endsWith('/auth/me')) {
        const user = inSandbox ? tokens.get(bearer) : (bearer === rootSession.accessToken && rootSession.user);
        return route.fulfill({ status: user ? 200 : 401, json: user || {} });
      }
      if (p.endsWith('/auth/logout')) {
        assert.ok(inSandbox && tokens.delete(bearer));
        return route.fulfill({ status: 204 });
      }
      if (p.endsWith('/notifications/unread-count')) return route.fulfill({ json: { count: 0 } });
      if (p.endsWith('/settings')) return route.fulfill({ json: { maxReservationHours: 4 } });
      if (p.endsWith('/m3/v1/rooms')) return route.fulfill({ json: { items: [{ id: 'r', name: 'Demo' }] } });
      if (p.endsWith('/m3/v1/work-orders') && req.method() === 'POST') {
        repairKeys.push(await req.headerValue('Idempotency-Key'));
        return route.fulfill({ status: 503, json: {} });
      }
      if (p.endsWith('/m3/v1/me')) return route.fulfill({ json: { id: 'reporter', name: 'Reporter', role: 'reporter' } });
      return route.fulfill({ json: { items: [], total: 0 } });
    });
    const heading = page.getByRole('heading', { name: '切换演示账号' });
    const panel = () => page.getByRole('link', { name: '切换演示账号', exact: true }).click();
    const choose = name => page.getByRole('button', { name: new RegExp(' · ' + name + ' ') }).click();
    const read = key => page.evaluate(k => JSON.parse(sessionStorage.getItem(k)), key);
    const primaryNav = page.getByRole('navigation', { name: '主导航', exact: true });
    async function expectModules(expected, base = '/test') {
      const links = await primaryNav.getByRole('link').evaluateAll(nodes =>
        nodes.map(link => [link.textContent.trim(), link.getAttribute('href')])
          .filter(([label]) => label !== '首页' && label !== '切换演示账号'));
      assert.deepEqual(new Map(links), new Map(expected.map(([label, path]) => [label, base + path])));
    }
    const seats = ['座位预约', '/m1'];
    const applications = ['整室申请', '/m2'];
    const approvals = ['审批待办', '/m2/tasks'];
    const repairs = ['报修工单', '/m3'];
    const stats = ['使用统计', '/m1/operations'];
    const settings = ['预约设置', '/m1/settings'];
    const rooms = ['空间管理', '/d/rooms'];


    await page.goto(origin + '/test');
    await page.getByRole('heading', { name: '这个页面暂时找不到' }).waitFor();
    await page.goto(origin + '/login');
    await page.getByLabel('密码', { exact: true }).waitFor();
    assert.equal(await page.getByRole('link', { name: '切换演示账号' }).count(), 0);
    rootBuild = staging;
    await page.goto(origin + '/test');
    await heading.waitFor();
    assert.equal(await page.evaluate(() => window.isSecureContext), false, 'Exercise plain public HTTP');
    assert.equal(await read(rootKey), null);
    assert.equal(await read(sandboxKey), null);
    assert.equal(await page.locator('input').count(), 0);
    await choose('tech-01');
    await page.waitForURL(origin + '/test/home');
    await expectModules([repairs]);
    assert.equal(await page.locator('main a[href="/test/m1"], main a[href="/test/m2"]').count(), 0);
    const technicianRequests = requests.length;
    for (const target of ['/m1', '/m1/reservations', '/m1/reservations/example', '/m2']) {
      await page.goto(origin + '/test' + target);
      await page.waitForURL(origin + '/test/403');
    }
    assert.ok(!requests.slice(technicianRequests).some(req => /^\/test\/api\/m[12]\//.test(req.path)),
      'Denied deep links must not start seat or application API requests');
    await panel();
    await choose('sysadmin');
    await page.waitForURL(origin + '/test/home');
    assert.equal((await read(sandboxKey)).user.id, 'sysadmin');
    await expectModules([settings]);

    await panel();
    await choose('stu-ee-01');
    await page.waitForURL(origin + '/test/home');
    await expectModules([['用户管理', '/admin/users']]);
    await primaryNav.getByRole('link', { name: '用户管理', exact: true }).click();
    await page.waitForURL(origin + '/test/admin/users');
    await page.getByRole('button', { name: '新建用户', exact: true }).click();
    const createUser = page.getByRole('dialog', { name: '新建用户', exact: true });
    await createUser.getByRole('textbox', { name: '用户名', exact: true }).waitFor();
    await page.keyboard.press('Escape');
    await createUser.waitFor({ state: 'hidden' });
    assert.equal(await read(rootKey), null);
    assert.equal(requests.some(req => req.path === '/test/activate'), false);
    await page.locator('.account-link').click();
    await page.getByRole('button', { name: '退出登录' }).click();
    await heading.waitFor();
    await page.goto(origin + '/login');
    await page.getByLabel('密码', { exact: true }).waitFor();
    assert.equal(await page.getByRole('link', { name: '切换演示账号' }).getAttribute('href'), '/test');
    await page.evaluate(([key, value]) => sessionStorage.setItem(key, JSON.stringify(value)), [rootKey, rootSession]);
    await page.goto(origin + '/');
    await page.locator('.account-link').filter({ hasText: 'Team' }).waitFor();
    await panel();
    await heading.waitFor();
    assert.equal(await page.locator('input').count(), 0);
    assert.deepEqual(await page.locator('.account-option strong').allTextContents().then(labels => labels.map(label => label.split(' · ')[1])), accounts);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '320px picker overflows');
    assert.equal(await read(sandboxKey), null);
    assert.equal(await page.getByText('Team', { exact: true }).count(), 0);

    await choose('approver-cs');
    await page.waitForURL(origin + '/test/home');
    await primaryNav.getByRole('link', { name: '空间管理' }).waitFor();
    await expectModules([stats, applications, approvals, rooms]);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '320px navigation overflows');
    const first = await read(sandboxKey);
    assert.ok(first && first.accessToken !== rootSession.accessToken);
    for (const [location, endpoint] of [['/m2', '/m2/v1/rooms'], ['/m2/tasks', '/m2/v1/approval-tasks']]) {
      const queried = page.waitForRequest(req => new URL(req.url()).pathname === '/test/api' + endpoint);
      await page.goto(origin + '/test' + location);
      await queried;
    }
    await panel();
    for (const status of [403, 503]) {
      fail = status;
      await choose('stu-cs-01');
      await page.getByRole('alert').waitFor();
      assert.deepEqual(await read(sandboxKey), first);
    }
    fail = 0;
    await choose('stu-cs-01');
    await page.waitForURL(origin + '/test/home');
    const second = await read(sandboxKey);
    assert.notEqual(first.accessToken, second.accessToken);
    assert.equal(tokens.has(first.accessToken), false);
    await expectModules([seats, repairs]);
    assert.equal(await page.getByRole('link', { name: '空间管理' }).count(), 0);
    for (const [location, endpoint] of [['/m1', '/m1/api/v1/settings'], ['/m3', '/m3/v1/me']]) {
      const queried = page.waitForRequest(req => new URL(req.url()).pathname === '/test/api' + endpoint);
      await page.goto(origin + '/test' + location);
      await queried;
    }

    await page.goto(origin + '/test/m3/new');
    await page.locator('select').first().selectOption('r');
    await page.locator('input[type=text]').fill('Desk light');
    await page.locator('textarea').fill('The reading lamp does not turn on.');
    for (let attempt = 0; attempt < 2; attempt++) {
      const sent = page.waitForResponse(r => r.url().endsWith('/test/api/m3/v1/work-orders') && r.request().method() === 'POST');
      await page.locator('button[type=submit]').click();
      await sent;
      await page.getByRole('alert').waitFor();
    }
    assert.match(repairKeys[0], /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    assert.equal(repairKeys[1], repairKeys[0], 'Retry must reuse the repair request ID');

    await page.setViewportSize({ width: 1280, height: 900 });
    for (const [username, expected] of [
      ['teacher-cs', [applications, repairs]],
      ['approver-ee', [approvals]],
      ['ops-admin', [stats]],
      ['room-admin', [stats, rooms]],
      ['tech-02', [repairs]],
      ['leader-cs', []],
    ]) {
      await panel();
      await choose(username);
      await page.waitForURL(origin + '/test/home');
      await expectModules(expected);
    }
    const emptyRequests = requests.length;
    for (const target of ['/m3', '/m3/orders/sample']) {
      await page.goto(origin + '/test' + target);
      await page.waitForURL(origin + '/test/403');
    }
    assert.ok(!requests.slice(emptyRequests).some(req => req.path.startsWith('/test/api/m3/')),
      'Identities without repair permissions must not start work-order API requests');

    await page.locator('.account-link').click();
    await page.getByRole('button', { name: '退出登录' }).click();
    await heading.waitFor();
    assert.equal(await read(sandboxKey), null);
    assert.deepEqual(await read(rootKey), rootSession);
    const before = requests.filter(req => req.path === '/test/session').length;
    let release;
    hold = new Promise(resolve => { release = resolve; });
    const pending = page.waitForRequest(req => req.url().endsWith('/test/session'));
    await page.getByRole('button', { name: / · sysadmin / }).evaluate(button => { button.click(); button.click(); });
    await pending;
    assert.equal(await page.locator('.account-option:enabled').count(), 0);
    assert.equal(requests.filter(req => req.path === '/test/session').length, before + 1);
    await page.getByRole('link', { name: '校园资源平台首页' }).click();
    await page.waitForURL(origin + '/test/home');
    release();
    await page.waitForLoadState('networkidle');
    assert.equal(await read(sandboxKey), null, 'An abandoned successful switch must not install a session');
    assert.deepEqual(await read(rootKey), rootSession);
    await page.goto(origin + '/');
    await page.locator('.account-link').filter({ hasText: 'Team' }).waitFor();
    await expectModules([seats, repairs], '');
    rootBuild = production;
    await page.goto(origin + '/');
    await page.locator('.account-link').filter({ hasText: 'Team' }).waitFor();
    await expectModules([seats, repairs], '');
    for (const { path: p, source, bearer } of requests) {
      if (source === '/test' || source.startsWith('/test/')) {
        assert.ok(p.startsWith('/test/'), 'Sandbox requested main site API ' + p);
        assert.notEqual(bearer, rootSession.accessToken);
      } else {
        assert.ok(!p.startsWith('/test/'), 'Main SPA requested sandbox API ' + p);
        assert.ok(!bearer.startsWith('sandbox-fixture-'));
      }
    }
    console.log('PASS three builds, password-free picker, separate sessions, role navigation and deep links, all service URL prefixes, errors, pending and logout');
  } finally { await browser.close(); }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
