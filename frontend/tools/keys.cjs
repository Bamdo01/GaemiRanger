// 키보드 점검: `/` 로 검색칸 열기, 한글 입력 뒤 Esc 로 닫기, 홈 입력창 Enter, 포커스 표시. 종목 화면과 홈에서.
const { chromium } = require('playwright');
const BASE = process.env.BASE || 'http://127.0.0.1:8002';
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1280, height: 800 } });
  await p.goto(BASE + '/');
  await p.evaluate(() => fetch('/api/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ password: 'test-password-1234' }) }));
  const ok = (n, v) => console.log((v ? 'OK   ' : 'FAIL ') + n);
  await p.goto(BASE + '/?v=1#/stock/005930'); await p.waitForTimeout(1500);
  await p.keyboard.press('/');
  ok('/ 로 검색칸 포커스', await p.evaluate(() => document.activeElement?.id === 'st-q'));
  ok('/ 글자는 입력칸에 안 들어감', (await p.inputValue('#st-q')) === '');
  await p.keyboard.type('삼성'); await p.waitForTimeout(500);
  ok('결과 목록', !!(await p.$('.st-hits li')));
  await p.keyboard.press('Escape');
  ok('Esc 로 비우고 닫기', (await p.inputValue('#st-q')) === '' && !(await p.$('.st-hits')) && (await p.evaluate(() => document.activeElement?.id !== 'st-q')));
  await p.focus('#st-q'); await p.keyboard.type('/');
  ok('입력 중 / 는 글자로 들어감', (await p.inputValue('#st-q')) === '/');
  await p.goto(BASE + '/?v=2#/home'); await p.waitForTimeout(1500);
  await p.focus('.home-ask textarea');
  const ring = await p.evaluate(() => getComputedStyle(document.querySelector('.home-ask')).boxShadow);
  ok('홈 입력창 포커스 표시', ring !== 'none');
  await p.keyboard.type('안녕'); await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  ok('Enter 로 보내기 → 대화방', (await p.url()).includes('/ants/'));
  await p.focus('.cb-in'); await p.keyboard.type('하나'); await p.keyboard.press('Shift+Enter'); await p.keyboard.type('둘');
  ok('Shift+Enter 줄바꿈', (await p.inputValue('.cb-in')).includes('\n'));
  // 홈: 쓰던 글 유지, 고른 봇 기억, 오류 때 글 남음
  await p.goto(BASE + '/?v=3#/home'); await p.waitForTimeout(1500);
  const pills = await p.$$('.home-pill');
  if (pills.length > 1) {
    const name = (await pills[1].innerText()).trim();
    await pills[1].click();
    await p.fill('.home-ask textarea', '새로고침 시험');
    await p.waitForTimeout(200);
    await p.goto(BASE + '/?v=4#/home'); await p.waitForTimeout(1500);
    ok('새로고침해도 글 유지', (await p.inputValue('.home-ask textarea')) === '새로고침 시험');
    ok('고른 봇 기억', (await p.$eval('.home-pill[aria-pressed=true]', (e) => e.textContent.trim())) === name);
    await p.route('**/api/ants/*/chat', (r) => r.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"시험 오류"}' }));
    await p.press('.home-ask textarea', 'Enter'); await p.waitForTimeout(1200);
    ok('오류 때 글이 남음', (await p.inputValue('.home-ask textarea')) === '새로고침 시험' && !!(await p.$('.o-warn')));
    await p.unroute('**/api/ants/*/chat');
    await p.press('.home-ask textarea', 'Enter'); await p.waitForTimeout(2500);
    await p.goto(BASE + '/?v=5#/home'); await p.waitForTimeout(1500);
    ok('보낸 뒤 글 비움', (await p.inputValue('.home-ask textarea')) === '');
  } else ok('봇이 2마리 이상', false);
  await b.close();
})();
