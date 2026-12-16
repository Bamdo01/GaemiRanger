// 화면 전체 훑기 (2026-12-16): 시험 서버(8002)를 띄운 상태에서 `node frontend/tools/sweep.cjs <사진 폴더>`
// 화면마다 콘솔 오류, 가로 넘침, 빈 화면, 잘린 글자(말줄임 아닌 넘침)를 센다. 주문·보내기 단추는 누르지 않는다.
const { chromium } = require('playwright');
const fs = require('fs');
const out = process.argv[2] || 'sweep-shots';
const BASE = process.env.BASE || 'http://127.0.0.1:8002';
fs.mkdirSync(out, { recursive: true });
const ROUTES = ['/home', '/market', '/stock/005930', '/stock/AAPL', '/order', '/assets', '/rules', '/rules?tab=mine', '/ants', '/ants?tab=team', '/ants?tab=people', '/ants/people/ant1', '/ants/team/paper1', '/log', '/settings'];
(async () => {
  const b = await chromium.launch();
  const bad = [];
  const SIZES = (process.env.SIZES || '1280x800,1024x768,1920x1080').split(',').map((x) => x.split('x').map(Number)); // 예: SIZES=853x600,2560x1440
  for (const [w, h] of SIZES) {
    const p = await b.newPage({ viewport: { width: w, height: h } });
    const errs = [];
    p.on('console', (m) => { if (m.type() === 'error' && !/ERR_TUNNEL|Failed to load resource/.test(m.text())) errs.push(m.text()); });
    p.on('pageerror', (e) => errs.push(String(e)));
    await p.goto(BASE + '/');
    await p.evaluate(() => fetch('/api/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ password: 'test-password-1234' }) }));
    for (const r of ROUTES) {
      errs.length = 0;
      await p.goto(BASE + '/?v=' + Date.now() + '#' + r);
      await p.waitForTimeout(1500);
      const info = await p.evaluate(() => {
        const de = document.documentElement;
        const over = [];
        document.querySelectorAll('body *').forEach((el) => {
          const cs = getComputedStyle(el);
          if (cs.position === 'fixed' || cs.visibility === 'hidden' || cs.display === 'none') return;
          const r = el.getBoundingClientRect();
          if (r.width && r.right > innerWidth + 1 && !el.closest('.mbar-run')) over.push(el.tagName + '.' + String(el.className).slice(0, 30));
        });
        // 서로 겹치는 칸: 패널·카드끼리 (한쪽이 다른 쪽 안에 든 것은 제외) 면적 200px² 넘게 겹치면
        const boxes = [...document.querySelectorAll('.st3-col, .panel, .card, .home-card, .co-team, .al-group, .sum-item, .st-head, .stock-order, .rl-group')]
          .filter((el) => { const cs = getComputedStyle(el); return cs.display !== 'none' && cs.visibility !== 'hidden' && cs.position !== 'fixed' && el.offsetWidth > 20 && el.offsetHeight > 20; });
        const lap = [];
        for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
          const a = boxes[i], b = boxes[j];
          if (a.contains(b) || b.contains(a)) continue;
          const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
          const w = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left), h = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
          if (w > 8 && h > 8 && w * h > 200) lap.push(String(a.className).slice(0, 18) + '×' + String(b.className).slice(0, 18));
        }
        const text = document.body.innerText.trim();
        return { lap: [...new Set(lap)].slice(0, 3), hScroll: de.scrollWidth > innerWidth + 1, over: [...new Set(over)].slice(0, 4), len: text.length, ants: (text.match(/개미/g) || []).length };
      });
      const name = `${w}${r.replace(/[\/?=&]/g, '_')}.png`;
      await p.screenshot({ path: `${out}/${name}` });
      if (errs.length || info.hScroll || info.len < 40 || info.lap.length) bad.push({ w, r, errs: errs.slice(0, 2), hScroll: info.hScroll, over: info.over, len: info.len, lap: info.lap });
      if (info.ants) console.log(`참고 ${w} ${r}: '개미' 글자 ${info.ants}개`);
    }
    await p.close();
  }
  console.log(bad.length ? 'PROBLEMS\n' + JSON.stringify(bad, null, 1) : 'ALL CLEAN');
  await b.close();
})();
