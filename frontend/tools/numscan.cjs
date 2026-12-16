// 숫자 표기 점검: 화면 글에서 NaN/undefined/Infinity, -0, 쉼표 없는 4자리 이상 수, 0 인데 부호 붙은 값, 이상한 통화 표기를 찾는다.
const { chromium } = require('playwright');
const BASE = process.env.BASE || 'http://127.0.0.1:8002';
const ROUTES = ['/home', '/market', '/stock/005930', '/stock/AAPL', '/order', '/assets', '/rules', '/rules?tab=mine', '/ants', '/ants?tab=team', '/ants/people/ant1', '/ants/team/paper1', '/log', '/settings'];
const CHECKS = [
  ['NaN/undefined/Infinity/null', /\b(NaN|undefined|Infinity|null)\b/],
  ['-0 표기', /(^|[\s(])[-−]0(\.0+)?(%|원|\s|$)/],
  ['+0 표기', /\+0(\.0+)?(%|원)/],
  ['쉼표 없는 큰 수', /(?<![\d,.:\-/#A-Za-z])[1-9]\d{3,}(?![\d,:\-/]|\.\d{3})(?=\s*(원|주|건|달러|\$|배|%))/],
  ['원 기호', /₩/],
  ['$ 뒤 쉼표 없음', /\$[1-9]\d{3,}(?![\d,])/],
  ['소수 너무 김', /\d\.\d{5,}/],
];
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1280, height: 800 } });
  await p.goto(BASE + '/');
  await p.evaluate(() => fetch('/api/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ password: 'test-password-1234' }) }));
  let n = 0;
  for (const r of ROUTES) {
    await p.goto(BASE + '/?v=' + Date.now() + '#' + r);
    await p.waitForTimeout(1600);
    const text = await p.evaluate(() => document.body.innerText);
    for (const line of text.split('\n')) {
      for (const [name, re] of CHECKS) {
        if (re.test(line)) { n++; console.log(`${r.padEnd(18)} [${name}] ${line.trim().slice(0, 90)}`); }
      }
    }
  }
  console.log(n ? `발견 ${n}건` : '숫자 표기 문제 없음');
  await b.close();
})();
