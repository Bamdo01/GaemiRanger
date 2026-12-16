// 첫 화면 속도 재기 (2026-12-16): `node frontend/tools/perf.cjs` (시험 서버 8002). 화면마다 처음 열 때(캐시 없음) 걸린 시간·받은 바이트·요청 수.
const { chromium } = require('playwright');
const ROUTES = ['/home', '/market', '/stock/005930', '/assets', '/rules', '/ants', '/settings'];
(async () => {
  const b = await chromium.launch();
  const rows = [];
  for (const r of ROUTES) {
    const ctx = await b.newContext({ viewport: { width: 1280, height: 800 } });
    const p = await ctx.newPage();
    await p.goto('http://127.0.0.1:8002/');
    await p.evaluate(() => fetch('/api/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ password: 'test-password-1234' }) }));
    let bytes = 0, reqs = 0, js = 0;
    p.on('response', async (res) => {
      const u = res.url();
      if (!u.startsWith('http://127.0.0.1:8002')) return;
      reqs++;
      try { const n = (await res.body()).length; bytes += n; if (u.endsWith('.js')) js += n; } catch {}
    });
    const t0 = Date.now();
    await p.goto('http://127.0.0.1:8002/?v=' + Date.now() + '#' + r, { waitUntil: 'commit' });
    await p.waitForSelector('.nav a', { timeout: 15000 });
    const tNav = Date.now() - t0;
    await p.waitForFunction(() => document.querySelector('.main')?.innerText.trim().length > 30, null, { timeout: 15000 }).catch(() => {});
    const tMain = Date.now() - t0;
    const fcp = await p.evaluate(() => (performance.getEntriesByName('first-contentful-paint')[0] || {}).startTime | 0);
    rows.push({ route: r, 메뉴: tNav, 내용: tMain, fcp, 요청: reqs, KB: Math.round(bytes / 1024), jsKB: Math.round(js / 1024) });
    await ctx.close();
  }
  console.table(rows);
  const p = await (await b.newContext()).newPage();
  await p.goto('http://127.0.0.1:8002/');
  await p.evaluate(() => fetch('/api/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ password: 'test-password-1234' }) }));
  const api = await p.evaluate(async () => {
    const out = {};
    for (const u of ['/api/status', '/api/harness', '/api/market', '/api/rules', '/api/rulebook', '/api/stock/005930', '/api/ants/ant1/feed?limit=30']) {
      const t = performance.now(); const r = await fetch(u); await r.text(); out[u] = Math.round(performance.now() - t) + 'ms ' + r.status;
    }
    return out;
  });
  console.log(api);
  await b.close();
})();
