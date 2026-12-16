// 서버 오류·느린 응답일 때 화면 모양 점검: 로그인 뒤 /api 를 500 으로 막거나(err) 늦춰서(slow) 화면을 찍는다.
const { chromium } = require('playwright');
const fs = require('fs');
const out = process.argv[2] || 'states-shots';
const BASE = process.env.BASE || 'http://127.0.0.1:8002';
fs.mkdirSync(out, { recursive: true });
const ROUTES = ['/market', '/stock/005930', '/order', '/assets', '/rules', '/rules?tab=mine', '/ants', '/ants/people/ant1', '/log', '/settings'];
(async () => {
  const b = await chromium.launch();
  const bad = [];
  for (const mode of ['err', 'slow']) {
    const p = await b.newPage({ viewport: { width: 1280, height: 800 } });
    const errs = [];
    p.on('pageerror', (e) => errs.push(String(e)));
    await p.goto(BASE + '/');
    await p.evaluate(() => fetch('/api/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ password: 'test-password-1234' }) }));
    await p.route('**/api/**', async (r) => {
      if (/\/api\/(login|status)/.test(r.request().url())) return r.continue();
      if (mode === 'err') return r.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"시험 서버 오류"}' });
      await new Promise((x) => setTimeout(x, 4000));
      return r.continue().catch(() => {});
    });
    for (const r of ROUTES) {
      errs.length = 0;
      await p.goto(BASE + '/?v=' + Date.now() + '#' + r);
      await p.waitForTimeout(mode === 'err' ? 1800 : 900);
      const info = await p.evaluate(() => ({ text: document.body.innerText.trim().length, over: document.documentElement.scrollWidth > innerWidth + 1, err: document.querySelectorAll('.ui-error').length, load: document.querySelectorAll('.ui-loading').length }));
      await p.screenshot({ path: `${out}/${mode}${r.replace(/[\/?=&]/g, '_')}.png` });
      console.log(mode.padEnd(5), r.padEnd(18), JSON.stringify(info), errs.length ? 'JSERR ' + errs[0].slice(0, 80) : '');
      if (errs.length || info.over) bad.push({ mode, r });
    }
    await p.close();
  }
  console.log(bad.length ? 'PROBLEMS ' + JSON.stringify(bad) : 'ALL CLEAN');
  await b.close();
})();
