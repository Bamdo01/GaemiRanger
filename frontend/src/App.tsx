import { lazy, Suspense, useEffect, useState } from 'react';
import { Link, Navigate, NavLink, Route, Routes, useLocation, useParams } from 'react-router-dom';
import { post, useMode, useServer, useStream } from './api';
import Login from './Login';
import { useCardTables } from './cardTables';
import { usePalette } from './hooks';
import { NO_GAME_KEY } from './game/prefs';
import Icon from './Icon';

// 2026-12-16 속도: 화면(라우트)마다 코드를 따로 받는다. 처음엔 열린 화면 것만, 나머지는 한가할 때 미리 받아 둬서 눌렀을 때 바로 열린다
const pages = {
  home: () => import('./HomePage'),
  market: () => import('./MarketPage'),
  assets: () => import('./AssetsPage'),
  order: () => import('./OrderPage'),
  rules: () => import('./RulesPage'),
  log: () => import('./LogPage'),
  ants: () => import('./AntsPage'),
  team: () => import('./TeamRoom'),
  stock: () => import('./StockPage'),
  settings: () => import('./SettingsPage'),
};
// 홈 숨김 (2026-12-17): pages.home 은 미리 불러오기 목록에만 남김
const MarketPage = lazy(pages.market);
const AssetsPage = lazy(pages.assets);
const OrderPage = lazy(pages.order);
const RulesPage = lazy(pages.rules);
const LogPage = lazy(pages.log);
const AntsRoute = lazy(() => pages.ants().then((m) => ({ default: m.AntsRoute })));
const TeamRoom = lazy(pages.team);
const StockPage = lazy(pages.stock);
const StockHome = lazy(() => pages.stock().then((m) => ({ default: m.StockHome })));
const SettingsPage = lazy(pages.settings);
const Assistant = lazy(() => import('./Assistant'));

const MENU: [string, string][] = [
  // 2026-12-17 사용자: 홈은 일단 숨긴다 (코드는 남김, /home 은 내 자산으로)
  ['market', '시장'],
  ['stock', '종목'],
  ['order', '주문'],
  ['assets', '내 자산'],
  ['rules', '규칙'],
  ['ants', '팀'],
  ['log', '기록'],
  ['settings', '설정'],
];

export default function App({ embedded = false }: { embedded?: boolean } = {}) {
  const palette = usePalette();
  const { status, live, checked, refresh } = useServer();
  const mode = useMode();
  const [more, setMore] = useState(false);
  const loc = useLocation();
  useEffect(() => setMore(false), [loc.pathname]);
  useCardTables(); // 폰에서 표를 카드로 보여 줄 칸 이름 (company.css)
  // 한가할 때 나머지 화면 코드를 미리 받아 둔다 (눌렀을 때 바로 열림)
  useEffect(() => {
    const run = () => Object.values(pages).forEach((f) => void f());
    const ric = (window as Window & { requestIdleCallback?: (cb: () => void) => number }).requestIdleCallback;
    if (typeof ric === 'function') ric.call(window, run);
    else {
      const id = window.setTimeout(run, 1500);
      return () => window.clearTimeout(id);
    }
  }, []);
  if (!checked) return null;
  // 서버가 있는데 로그인 안 했으면 로그인 화면만 (계좌 정보 보호)
  if (status.server && !status.loggedIn) return <Login />;
  const bot = status.kis?.bot;
  const usBot = status.kis?.usBot;
  const note = !status.server ? '예시 데이터 (서버 없음)' : !status.kis?.configured ? '예시 데이터 (한투 키 미설정)' : null;
  return (
    <div className="app">
      <header className="top">
        <Link to="/assets" className="brand" aria-label="개미레인저 처음으로">
          개미레인저
        </Link>
        <span className="top-title">{MENU.find(([id]) => loc.pathname.startsWith(`/${id}`))?.[1] ?? ''}</span>
        <nav aria-label="주 메뉴" className="nav">
          {MENU.map(([id, label]) => (
            <NavLink key={id} to={`/${id}`}>
              {label}
            </NavLink>
          ))}
        </nav>
        <span className="grow" />
        {/* 2026-12-17 사용자: 게임으로 가는 길이 없다 → 넓은 화면에서 다시 보인다 (게임 안 컴퓨터 창에서는 숨김) */}
        {!embedded && (
          <a href="#/game" className="btn sm top-game" title="게임 화면으로 보기" onClick={() => localStorage.removeItem(NO_GAME_KEY)}>
            게임으로 보기
          </a>
        )}
        {bot && bot.mode !== 'off' && (
          <Link to="/ants?bot=1" className={`badge bot ${bot.halted ? 'halt' : bot.mode}`} aria-label={`한투 국내 ${bot.mode === 'live' ? '자동' : '꺼짐'}${bot.halted ? ', 정지됨' : ''}. 눌러서 열기`}>
            국내 {bot.mode === 'live' ? '자동' : '꺼짐'}
            {bot.halted ? ' · 정지' : ''}
          </Link>
        )}
        {usBot && usBot.mode !== 'off' && (
          <Link to="/ants?bot=us" className={`badge bot ${usBot.halted ? 'halt' : usBot.mode}`} aria-label={`한투 미국 ${usBot.mode === 'live' ? '자동' : '꺼짐'}${usBot.halted ? ', 정지됨' : ''}. 눌러서 열기`}>
            미국 {usBot.mode === 'live' ? '자동' : '꺼짐'}
            {usBot.halted ? ' · 정지' : ''}
          </Link>
        )}
        <span className={`badge ${live ? 'live' : ''}${live && mode.real ? ' real' : ''}`} title={status.kis?.lastError ?? undefined}>
          {live ? `${mode.name} · 한투 연결` : '예시 데이터'}
        </span>
        {status.server && (
          <button
            type="button"
            className="btn sm top-logout"
            onClick={async () => {
              await post('/api/logout', {}).catch(() => undefined);
              await refresh();
            }}
          >
            로그아웃
          </button>
        )}
      </header>
      {note && <p className="notice">{note}</p>}
      {status.kis?.limits?.emergency && (
        <p className="emergency-banner" role="alert">
          비상 정지 중: 새 주문·정정이 막혀 있고 규칙이 멈춰 있습니다.{' '}
          <Link to="/settings" className="btn sm">
            설정에서 풀기
          </Link>
        </p>
      )}
      {bot?.halted && bot.mode !== 'off' && (
        <p className={bot.kind === 'day' ? 'pending-banner' : 'emergency-banner'} role="alert">
          {bot.kind === 'day' ? '국내 자동매매가 오늘은 쉽니다' : '국내 자동매매가 멈췄습니다'}: {bot.why}{' '}
          <Link to="/ants?bot=1" className="btn sm">
            열어 보기
          </Link>
        </p>
      )}
      {usBot?.halted && usBot.mode !== 'off' && (
        <p className={usBot.kind === 'day' ? 'pending-banner' : 'emergency-banner'} role="alert">
          {usBot.kind === 'day' ? '미국 자동매매가 오늘은 쉽니다' : '미국 자동매매가 멈췄습니다'}: {usBot.why}{' '}
          <Link to="/ants?bot=us" className="btn sm">
            열어 보기
          </Link>
        </p>
      )}
      <PendingBanner />
      <main className="main">
        <Suspense fallback={null}>
        <Routes>
          <Route path="/" element={<Navigate to="/assets" replace />} />
          <Route path="/home" element={<Navigate to="/assets" replace />} />
          <Route path="/market" element={<MarketPage palette={palette} />} />
          <Route path="/assets" element={<AssetsPage palette={palette} />} />
          <Route path="/account" element={<Navigate to="/assets" replace />} />
          <Route path="/stock" element={<StockHome />} />
          <Route path="/stock/:code" element={<StockPage />} />
          <Route path="/order" element={<OrderPage />} />
          <Route path="/rules" element={<RulesPage />} />
          <Route path="/log" element={<LogPage />} />
          <Route path="/ants" element={<AntsRoute />} />
          <Route path="/ants/team/:tid" element={<TeamRoom />} />
          <Route path="/ants/people/:id" element={<AntsRoute />} />
          <Route path="/ants/:id" element={<OldAntRedirect />} />
          <Route path="/harness" element={<HarnessRedirect />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/:menu" element={<MenuSoon />} />
        </Routes>
        </Suspense>
      </main>
      {status.server && !embedded && (
        <Suspense fallback={null}>
          <Assistant />
        </Suspense>
      )}
      {/* 휴대폰: 아래 탭 (자주 쓰는 4개 + 더보기). 위쪽 메뉴는 숨긴다 */}
      <nav className="tabbar" aria-label="주 메뉴 (휴대폰)">
        {TABS.map(([id, label, icon]) => (
          <NavLink key={id} to={`/${id}`}>
            <Icon name={icon} />
            {label}
          </NavLink>
        ))}
        <button type="button" className={MORE.some(([id]) => loc.pathname.startsWith(`/${id}`)) ? 'active' : undefined} aria-expanded={more} onClick={() => setMore(!more)}>
          <Icon name="menu" />
          더보기
        </button>
      </nav>
      {more && (
        <div className="sheet-back" onClick={() => setMore(false)}>
          <div className="sheet" role="dialog" aria-label="더보기" onClick={(e) => e.stopPropagation()}>
            {MORE.map(([id, label]) => (
              <NavLink key={id} to={`/${id}`} className="sheet-item">
                {label}
              </NavLink>
            ))}
            {status.server && (
              <button
                type="button"
                className="sheet-item"
                onClick={async () => {
                  await post('/api/logout', {}).catch(() => undefined);
                  await refresh();
                }}
              >
                로그아웃
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

const TABS: [string, string, string][] = [
  ['assets', '내 자산', 'wallet'],
  ['market', '시장', 'grid'],
  ['stock', '종목', 'chart'],
  ['ants', '팀', 'ant'],
];
const MORE: [string, string][] = [
  ['rules', '규칙'],
  ['order', '주문'],
  ['log', '기록'],
  ['settings', '설정'],
];


/** 옛 주소 /harness 는 개미 화면으로 (?m=개미 → 그 개미 방, ?v=ants → 사원 목록, ?a=계좌 → 그 팀 방, 그 밖 → 조직도) */
function HarnessRedirect() {
  const p = new URLSearchParams(useLocation().search);
  const m = p.get('m');
  if (m) return <Navigate to={`/ants/people/${encodeURIComponent(m)}`} replace />;
  if (p.get('v') === 'ants') return <Navigate to="/ants?tab=people" replace />;
  const a = p.get('a');
  return <Navigate to={a ? `/ants/team/${encodeURIComponent(a)}?tab=perf` : '/ants'} replace />;
}

/** 옛 주소 /ants/:id (개미 방) 는 /ants/people/:id 로 (2026-12-07 리메이크) */
function OldAntRedirect() {
  const { id = '' } = useParams();
  const q = useLocation().search;
  return <Navigate to={`/ants/people/${encodeURIComponent(id)}${q}`} replace />;
}

function MenuSoon() {
  const { menu = '' } = useParams();
  const label = MENU.find(([id]) => id === menu)?.[1] ?? menu;
  return (
    <div className="soon">
      <h1>{label}</h1>
      <p>아직 정의하지 않은 페이지입니다. 시장 → 종목 순서로 하나씩 정의하고 만듭니다.</p>
      <Link to="/market" className="btn">
        시장으로
      </Link>
    </div>
  );
}

/** 규칙이 발동해 확인을 기다리면 어느 화면에서든 위에 알린다 (5분 안에 눌러야 나가므로) */
function PendingBanner() {
  const { rulesPending } = useStream();
  const loc = useLocation();
  if (!rulesPending || (loc.pathname === '/rules' && new URLSearchParams(loc.search).get('tab') === 'mine')) return null;
  return (
    <p className="pending-banner" role="alert">
      규칙이 발동해 확인을 기다리는 주문이 {rulesPending}건 있습니다. 5분 안에 확인하지 않으면 취소됩니다.{' '}
      <Link to="/rules?tab=mine" className="btn sm pri">
        확인하러 가기
      </Link>
    </p>
  );
}
