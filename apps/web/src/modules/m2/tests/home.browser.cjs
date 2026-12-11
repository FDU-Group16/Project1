// Test fixture supplies a short-lived applicant session and a real M2 HTTP API.
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const base = process.argv[2];
const token = process.env.M2_BROWSER_FIXTURE_TOKEN;
if (!token || !base || new URL(base).hostname !== '127.0.0.1') throw Error('Local fixture required');

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 360, height: 800 } });
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.addInitScript(({ token }) => {
      sessionStorage.setItem('campus.session.v1', JSON.stringify({
        accessToken: token, expiresAt: new Date(Date.now() + 3600000).toISOString(),
        user: { id: 'restoring', displayName: '验收', departmentId: 'CS', permissions: [] }
      }));
    }, { token });
    await page.goto(base + '/m2');
    await page.getByLabel('开放时段起').fill(process.env.M2_BROWSER_START);
    await page.getByLabel('开放时段止').fill(process.env.M2_BROWSER_END);
    await page.getByRole('button', { name: '筛选教室' }).click();
    const choose = page.getByRole('link', { name: '申请这间教室' });
    await choose.focus();
    await page.keyboard.press('Enter');
    await page.waitForURL('**/m2/apply?**');
    await page.getByLabel('活动名称').fill('并行开发验收');
    await page.getByLabel('参加人数').fill('12');
    assert.equal(await page.getByLabel('开始时间').inputValue(), process.env.M2_BROWSER_START);
    assert.equal(await page.getByLabel('结束时间').inputValue(), process.env.M2_BROWSER_END);
    await page.getByRole('button', { name: '提交并预占教室' }).click();
    await page.waitForURL('**/m2/applications/*');
    await page.getByText('院系审批中', { exact: true }).waitFor();
    await page.getByRole('button', { name: '撤回申请' }).click();
    await page.getByText('已撤回', { exact: true }).waitFor();
    await page.getByText('教室已释放', { exact: true }).waitFor();
    await page.getByRole('link', { name: '返回我的申请' }).click();
    await page.getByRole('link', { name: '并行开发验收' }).waitFor();
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(errors, []);
    console.log('PASS Chrome applicant flow: keyboard, 360px, rooms, submit, detail, withdraw, release, my list');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
