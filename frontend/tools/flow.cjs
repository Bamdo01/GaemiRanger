// 사용자 흐름 점검: 홈 → 봇에게 묻기 → 대화방 → 종목 → 주문 화면. 주문·전송 확정 단추는 누르지 않는다(질문 입력까지만).
const { chromium } = require('playwright');
const fs = require('fs');
const out = process.argv[2] || 'flow-shots';
const BASE = process.env.BASE || 'http://127.0.0.1:8002';
fs.mkdirSync(out, { recursive: true });
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1280, height: 800 } });
  const errs = [];
  p.on('console', (m) => { if (m.type() === 'error' && !/ERR_TUNNEL|Failed to load resource/.test(m.text())) errs.push(m.text()); });
  p.on('pageerror', (e) => errs.push(String(e)));
  const log = (s) => console.log(s);
  await p.goto(BASE + '/');
  await p.evaluate(() => fetch('/api/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ password: 'test-password-1234' }) }));
  await p.goto(BASE + '/?v=1#/home'); await p.waitForTimeout(1500);
  await p.screenshot({ path: `${out}/1_home.png` });
  const btns = await p.$$eval('button, a', (els) => els.filter((e) => e.offsetParent).map((e) => (e.innerText || e.getAttribute('aria-label') || '').trim().slice(0, 20)).filter(Boolean));
  log('홈 단추: ' + btns.join(' | '));
  // 질문 칩
  const chip = await p.$('.home-chips button');
  log('질문 칩: ' + (chip ? 'ok' : '없음'));
  if (chip) { await chip.click(); await p.waitForTimeout(2500); log('칩 뒤 주소: ' + (await p.url()).split('#')[1]); await p.screenshot({ path: `${out}/2_after_chip.png` }); }
  // 입력창 직접
  await p.goto(BASE + '/#/home'); await p.waitForTimeout(1000);
  const ta = await p.$('textarea, input[type=text]');
  log('입력창: ' + (ta ? 'ok' : '없음'));
  if (ta) { await ta.fill('삼성전자 어때?'); await ta.press('Enter'); await p.waitForTimeout(3000); log('Enter 뒤 주소: ' + (await p.url()).split('#')[1]); await p.screenshot({ path: `${out}/3_chat.png` }); }
  // 종목 → 주문
  await p.goto(BASE + '/#/stock/005930'); await p.waitForTimeout(1500);
  const ask = await p.$('text=봇에게 묻기');
  log('종목 봇에게 묻기: ' + (ask ? 'ok' : '없음'));
  if (ask) { await ask.click(); await p.waitForTimeout(1200); log('→ ' + (await p.url()).split('#')[1]); const v = await (await p.$('textarea, input[type=text]'))?.inputValue(); log('미리 채운 글: ' + v); }
  await p.goto(BASE + '/#/stock/005930'); await p.waitForTimeout(1500);
  for (const t of ['정보', '내 보유', '차트']) { const el = await p.$(`text=${t}`); if (el) { await el.click(); await p.waitForTimeout(500); } else log('탭 없음: ' + t); }
  await p.screenshot({ path: `${out}/4_stock.png` });
  await p.goto(BASE + '/#/order'); await p.waitForTimeout(1500); await p.screenshot({ path: `${out}/5_order.png` });
  // 상단 메뉴 전부 눌러 보기
  for (const t of ['홈', '시장', '종목', '주문', '내 자산', '규칙', '봇', '기록', '설정']) {
    const el = await p.$(`nav >> text="${t}"`) || await p.$(`header >> text="${t}"`);
    if (!el) { log('메뉴 없음: ' + t); continue; }
    await el.click(); await p.waitForTimeout(700);
    const len = (await p.evaluate(() => document.body.innerText.trim().length));
    log(`메뉴 ${t} → ${(await p.url()).split('#')[1]} (글 ${len})`);
  }
  log(errs.length ? '오류: ' + JSON.stringify(errs.slice(0, 5)) : '콘솔 오류 없음');
  await b.close();
})();
