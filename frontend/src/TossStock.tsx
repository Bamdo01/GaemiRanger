import { useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMode, usePoll, useServer } from './api';
import type { Candle } from './data';
import { useMarket } from './hooks';
import { arrow, fmt, fmt2, krSession, shares, signed, signPct, tone, usSession, won } from './lib';
import OrderSheet from './OrderSheet';
import { usePortfolio } from './portfolio';
import SearchBox from './Search';
import { Empty, Loading, usePageTitle } from './ui';

// 종목 화면 (2026-12-03 사용자: 토스 증권을 그대로). 국내·미국이 같은 모양.
// 머리(이름·가격·등락) → 기간 탭이 있는 선 차트 → [차트·호가 | 종목정보 | 뉴스 | 거래현황] → 내 투자 → 아래 고정 [판매하기][구매하기] → 주문 창.
// 토스에서 가져온 것은 구성과 동작이고, 색(오르면 초록·내리면 빨강)과 어두운 바탕은 이 앱 것이다. 커뮤니티·애널리스트·동종업계·실적 예상치는 자료가 없어 뺐다.
const WATCH_KEY = 'gaemiranger.watch';
const LAST_KEY = 'gaemiranger.lastStock';

export type Sv = {
  market: 'kr' | 'us';
  code: string;
  name: string;
  sub: string;
  price: number;
  prev: number;
  open: number;
  high: number;
  low: number;
  w52h: number;
  w52l: number;
  vol: number;
  val: number;
  rows: [string, string][];
  moving: boolean;
  sessionLabel: string;
  tradable: boolean;
  fx: number;
  upper?: number;
  lower?: number;
};

type Us = {
  code: string; name: string; excd: string; exName: string; sector: string; price: number; prev: number; open: number; high: number; low: number;
  w52h: number; w52l: number; per: number; pbr: number; eps: number; capUsd: number; fx: number; priceKrw: number; tradable: boolean;
};
type Pt = { label: string; v: number };

const usd = (n: number) => `$${fmt2(n)}`;
function usdBig(n: number) {
  if (n >= 1e12) return `$${(n / 1e12).toFixed(2)}조`;
  if (n >= 1e8) return `$${fmt(n / 1e8)}억`;
  return `$${fmt(n)}`;
}
const dash = (n: number, f: (x: number) => string) => (n ? f(n) : '–');

/** 시장별로 다른 것(주소·글자·돈 모양)을 한곳에 모은다 */
export function moneyOf(market: 'kr' | 'us') {
  return market === 'us' ? usd : (n: number) => `${fmt(n)}원`;
}

function useSv(market: 'kr' | 'us', code: string): { sv: Sv | null; error: string; live: boolean } {
  const { live } = useServer();
  const { stocks } = useMarket();
  const kr = usePoll<import('./data').Stock>(live && market === 'kr' ? `/api/stock/${code}` : null, 5000, true);
  const sess = usSession();
  const us = usePoll<Us>(live && market === 'us' ? `/api/us/${encodeURIComponent(code)}` : null, sess.code !== 'closed' ? 5000 : 60_000, true);
  return useMemo(() => {
    if (market === 'kr') {
      const s = (live ? kr.data : undefined) ?? stocks.find((x) => x.code === code);
      if (!s) return { sv: null, error: kr.error, live };
      const k = krSession();
      return {
        live,
        error: '',
        sv: {
          market, code, name: s.name, sub: `${s.code} · ${s.sector}`, price: s.price, prev: s.prev, open: s.open ?? 0, high: s.high ?? 0, low: s.low ?? 0, w52h: s.w52h ?? 0, w52l: s.w52l ?? 0, vol: s.vol ?? 0, val: s.val ?? 0,
          rows: [
            ['시가', dash(s.open ?? 0, fmt)], ['고가', dash(s.high ?? 0, fmt)], ['저가', dash(s.low ?? 0, fmt)], ['전일 종가', fmt(s.prev)],
            ['52주 최고', dash(s.w52h ?? 0, fmt)], ['52주 최저', dash(s.w52l ?? 0, fmt)], ['거래량', shares(s.vol ?? 0)], ['거래대금', won(s.val ?? 0)],
            ['시가총액', s.cap ? `${s.cap.toFixed(1)}조원` : '–'], ['PER', s.per ? `${s.per.toFixed(2)}배` : '–'], ['PBR', s.pbr ? `${s.pbr.toFixed(2)}배` : '–'], ['상한가·하한가', s.upper ? `${fmt(s.upper)} · ${fmt(s.lower ?? 0)}` : '–'],
          ],
          moving: k.code !== 'closed', sessionLabel: k.label, tradable: true, fx: 1, upper: s.upper, lower: s.lower,
        },
      };
    }
    const d = us.data;
    if (!d) return { sv: null, error: us.error, live };
    return {
      live,
      error: '',
      sv: {
        market, code: d.code, name: d.name, sub: `${d.code} · ${d.exName}`, price: d.price, prev: d.prev, open: d.open, high: d.high, low: d.low, w52h: d.w52h, w52l: d.w52l, vol: 0, val: 0,
        rows: [
          ['시가', dash(d.open, usd)], ['고가', dash(d.high, usd)], ['저가', dash(d.low, usd)], ['전일 종가', usd(d.prev)],
          ['52주 최고', dash(d.w52h, usd)], ['52주 최저', dash(d.w52l, usd)], ['시가총액', dash(d.capUsd, usdBig)], ['원화 환산가', d.priceKrw ? `${fmt(d.priceKrw)}원` : '–'],
          ['PER', d.per ? `${d.per.toFixed(2)}배` : '–'], ['PBR', d.pbr ? `${d.pbr.toFixed(2)}배` : '–'], ['EPS', d.eps ? usd(d.eps) : '–'], ['업종', d.sector || '–'],
        ],
        moving: sess.code !== 'closed', sessionLabel: sess.label, tradable: d.tradable, fx: d.fx || 0,
      },
    };
  }, [market, code, live, kr.data, kr.error, us.data, us.error, stocks, sess.code, sess.label]);
}

/* ---------- 차트 ---------- */
const PERIODS: [string, string][] = [
  ['1d', '1일'], ['1w', '1주'], ['1m', '1달'], ['3m', '3달'], ['1y', '1년'], ['5y', '5년'],
];
const TAKE: Record<string, [string, number]> = { '1w': ['D', 5], '1m': ['D', 22], '3m': ['D', 66], '1y': ['W', 52], '5y': ['M', 60] };

function usePoints(base: string, live: boolean, period: string): { pts: Pt[]; loading: boolean } {
  const min = usePoll<{ candles: { t: string; c: number }[] }>(live && period === '1d' ? `${base}/minute` : null, 30_000);
  const per = TAKE[period]?.[0] ?? 'D';
  const day = usePoll<{ candles: Candle[] }>(live && period !== '1d' ? `${base}/candles?period=${per}` : null, 60_000);
  return useMemo(() => {
    if (period === '1d') return { pts: (min.data?.candles ?? []).map((c) => ({ label: c.t, v: c.c })), loading: !min.data && !min.error };
    const n = TAKE[period][1];
    return { pts: (day.data?.candles ?? []).slice(-n).map((c) => ({ label: c.t, v: c.c })), loading: !day.data && !day.error };
  }, [period, min.data, min.error, day.data, day.error]);
}

function LineChart({ pts, base, onHover, name }: { pts: Pt[]; base: number; onHover: (i: number | null) => void; name: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [hi, setHi] = useState<number | null>(null);
  const W = 360;
  const H = 190;
  const P = 16;
  if (pts.length < 2) return <div className="ts-chart ts-chart-none">차트 자료가 없습니다</div>;
  const vs = pts.map((p) => p.v);
  const lo = Math.min(...vs);
  const hiV = Math.max(...vs);
  const span = hiV - lo || 1;
  const x = (i: number) => (i / (pts.length - 1)) * W;
  const y = (v: number) => P + (1 - (v - lo) / span) * (H - 2 * P);
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(p.v).toFixed(1)}`).join(' ');
  const up = pts[pts.length - 1].v >= pts[0].v;
  const move = (e: RPointerEvent) => {
    const r = box.current?.getBoundingClientRect();
    if (!r || !r.width) return;
    const i = Math.max(0, Math.min(pts.length - 1, Math.round(((e.clientX - r.left) / r.width) * (pts.length - 1))));
    setHi(i);
    onHover(i);
  };
  const leave = () => {
    setHi(null);
    onHover(null);
  };
  const iMax = vs.indexOf(hiV);
  const iMin = vs.indexOf(lo);
  const tag = (i: number, v: number, pos: 'top' | 'bottom') => (
    <span className={`ts-tag ${pos}`} style={{ left: `${Math.min(88, Math.max(2, (x(i) / W) * 100))}%` }}>
      {v >= 1000 ? fmt(v) : fmt2(v)}
    </span>
  );
  return (
    <div className={`ts-chart ${up ? 'up' : 'dn'}`} ref={box} onPointerMove={move} onPointerDown={move} onPointerLeave={leave} onPointerCancel={leave} role="img" aria-label={`${name} 가격 차트, 처음 ${fmt2(pts[0].v)}에서 끝 ${fmt2(pts[pts.length - 1].v)}`}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
        <defs>
          <linearGradient id="ts-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="currentColor" stopOpacity="0.22" />
            <stop offset="1" stopColor="currentColor" stopOpacity="0" />
          </linearGradient>
        </defs>
        {base >= lo && base <= hiV && <line className="ts-base" x1="0" x2={W} y1={y(base)} y2={y(base)} />}
        <path d={`${line} L${W} ${H} L0 ${H} Z`} fill="url(#ts-fill)" />
        <path className="ts-line" d={line} />
        {hi !== null && <line className="ts-cursor" x1={x(hi)} x2={x(hi)} y1="0" y2={H} />}
      </svg>
      {tag(iMax, hiV, 'top')}
      {tag(iMin, lo, 'bottom')}
      {hi !== null && <i className="ts-dot" style={{ left: `${(x(hi) / W) * 100}%`, top: `${(y(pts[hi].v) / H) * 100}%` }} />}
    </div>
  );
}

/* ---------- 호가·체결 ---------- */
type Lv = { p: number; q: number };
function Book({ sv, base, live, onPick }: { sv: Sv; base: string; live: boolean; onPick: (p: number) => void }) {
  const money = moneyOf(sv.market);
  const srv = usePoll<{ asks: Lv[]; bids: Lv[] }>(live ? `${base}/book` : null, 3000, true);
  const { asks, bids } = srv.data ?? { asks: [], bids: [] };
  if (!live) return <Empty title="서버에 연결하면 호가가 보입니다" />;
  if (!srv.data) return <Loading rows={4} label="호가를 불러오는 중" />;
  if (!asks.length && !bids.length) return <Empty title="호가가 없습니다" />;
  const max = Math.max(1, ...asks.map((a) => a.q), ...bids.map((b) => b.q));
  const row = (side: 'ask' | 'bid', x: Lv) => {
    const r = sv.prev ? ((x.p - sv.prev) / sv.prev) * 100 : 0;
    return (
      <li key={side + x.p} className={`ts-bk ${side}`}>
        <span className="ts-bq">{side === 'ask' && <><i style={{ width: `${(x.q / max) * 100}%` }} />{fmt(x.q)}</>}</span>
        <button type="button" className={`ts-bp ${tone(x.p - sv.prev)}${x.p === sv.price ? ' cur' : ''}`} onClick={() => onPick(x.p)}>
          {money(x.p)}
          <small>{signPct(r)}</small>
        </button>
        <span className="ts-bq r">{side === 'bid' && <><i style={{ width: `${(x.q / max) * 100}%` }} />{fmt(x.q)}</>}</span>
      </li>
    );
  };
  return (
    <ul className="ts-book" aria-label="호가">
      {asks.map((a) => row('ask', a))}
      {bids.map((b) => row('bid', b))}
    </ul>
  );
}

function Trades({ code, live }: { code: string; live: boolean }) {
  const srv = usePoll<{ rows: { t: string; p: number; v: number; d: number }[] }>(live ? `/api/stock/${code}/ccnl` : null, 3000, true);
  const rows = srv.data?.rows ?? [];
  if (!rows.length) return null;
  return (
    <section className="ts-sec" aria-label="체결">
      <h2>체결</h2>
      <ul className="ts-trades">
        {rows.map((r, i) => (
          <li key={r.t + i}>
            <time>{r.t}</time>
            <b className={tone(r.d)}>{fmt(r.p)}원</b>
            <span>{fmt(r.v)}주</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Flow({ code, live }: { code: string; live: boolean }) {
  const srv = usePoll<{ rows: { date: string; person: number; foreign: number; inst: number }[] }>(live ? `/api/stock/${code}/investor` : null, 60_000);
  if (!live) return <Empty title="서버에 연결하면 보입니다" />;
  if (!srv.data) return <Loading rows={4} />;
  if (!srv.data.rows.length) return <Empty title="투자자별 거래 자료가 없습니다" />;
  const max = Math.max(1, ...srv.data.rows.flatMap((r) => [Math.abs(r.person), Math.abs(r.foreign), Math.abs(r.inst)]));
  const bar = (n: number) => (
    <span className="ts-fl">
      <i className={tone(n)} style={{ width: `${(Math.abs(n) / max) * 100}%` }} />
      <b className={tone(n)}>
        {arrow(n)} {fmt(Math.abs(n))}
      </b>
    </span>
  );
  return (
    <section className="ts-sec" aria-label="투자자별 순매수">
      <h2>투자자별 순매수 (주)</h2>
      <ul className="ts-flow">
        {srv.data.rows.map((r) => (
          <li key={r.date}>
            <time>{r.date.slice(5).replace('-', '/')}</time>
            <dl>
              <div><dt>개인</dt><dd>{bar(r.person)}</dd></div>
              <div><dt>외국인</dt><dd>{bar(r.foreign)}</dd></div>
              <div><dt>기관</dt><dd>{bar(r.inst)}</dd></div>
            </dl>
          </li>
        ))}
      </ul>
    </section>
  );
}

function News({ base, live }: { base: string; live: boolean }) {
  const srv = usePoll<{ news: { at: string; title: string; src: string }[] }>(live ? `${base}/news` : null, 120_000);
  if (!live) return <Empty title="서버에 연결하면 뉴스가 보입니다" />;
  if (!srv.data) return srv.error ? <Empty title="뉴스를 불러오지 못했습니다" /> : <Loading rows={5} />;
  if (!srv.data.news.length) return <Empty title="뉴스가 없습니다" />;
  return (
    <ul className="ts-news">
      {srv.data.news.map((n, i) => (
        <li key={n.at + i}>
          <b>{n.title}</b>
          <small>{[n.src, n.at].filter(Boolean).join(' · ')}</small>
        </li>
      ))}
    </ul>
  );
}

/* ---------- 화면 ---------- */
type TabKey = 'chart' | 'info' | 'news' | 'flow';

export default function TossStock({ market, code }: { market: 'kr' | 'us'; code: string }) {
  const navigate = useNavigate();
  const mode = useMode();
  const { stocks } = useMarket();
  const { sv, error, live } = useSv(market, code);
  const base = market === 'kr' ? `/api/stock/${code}` : `/api/us/${encodeURIComponent(code)}`;
  const [period, setPeriod] = useState('1d');
  const [tab, setTab] = useState<TabKey>('chart');
  const [hover, setHover] = useState<number | null>(null);
  const [searching, setSearching] = useState(false);
  const [order, setOrder] = useState<'buy' | 'sell' | null>(null);
  const [pick, setPick] = useState(0);
  const [watch, setWatch] = useState<string[]>(() => {
    try {
      return JSON.parse(localStorage.getItem(WATCH_KEY) ?? '[]') as string[];
    } catch {
      return [];
    }
  });
  const { pts, loading } = usePoints(base, live, period);
  const port = usePortfolio(stocks, 'kis');
  const held = port.rows.find((r) => r.code === (market === 'kr' ? code : `us:${code}`));
  usePageTitle(sv?.name ?? code);
  useEffect(() => {
    setPeriod('1d');
    setTab('chart');
    setHover(null);
    setOrder(null);
    try {
      localStorage.setItem(LAST_KEY, code);
    } catch {
      /* 무시 */
    }
  }, [code, market]);
  useEffect(() => {
    try {
      localStorage.setItem(WATCH_KEY, JSON.stringify(watch));
    } catch {
      /* 무시 */
    }
  }, [watch]);

  if (!sv)
    return (
      <div className="ts">
        <div className="ts-top">
          <button type="button" className="ts-icon" onClick={() => navigate(-1)} aria-label="뒤로">‹</button>
        </div>
        {live && !error ? <Loading rows={5} label="종목을 불러오는 중" /> : <Empty title={live ? '불러오지 못했습니다' : '서버에 연결하면 볼 수 있습니다'}>{error}</Empty>}
      </div>
    );

  const money = moneyOf(market);
  const watched = watch.includes(code);
  const h = hover !== null ? pts[hover] : null;
  const first = pts.length ? pts[0].v : sv.prev;
  const price = h ? h.v : sv.price;
  const from = h || period !== '1d' ? first : sv.prev;
  const d = price - from;
  const pct = from ? (d / from) * 100 : 0;
  const tabs: [TabKey, string][] = [['chart', '차트·호가'], ['info', '종목정보'], ['news', '뉴스'], ...(market === 'kr' ? ([['flow', '거래현황']] as [TabKey, string][]) : [])];
  const chartBase = period === '1d' ? sv.prev : first;

  return (
    <div className="ts">
      <div className="ts-top">
        <button type="button" className="ts-icon" onClick={() => navigate(-1)} aria-label="뒤로">‹</button>
        <span className="ts-top-name">{sv.name}</span>
        <span className="grow" />
        <button type="button" className={`ts-icon${watched ? ' on' : ''}`} aria-pressed={watched} aria-label={watched ? '관심에서 빼기' : '관심에 담기'} onClick={() => setWatch(watched ? watch.filter((c) => c !== code) : [...watch, code])}>
          {watched ? '★' : '☆'}
        </button>
        <button type="button" className="ts-icon" aria-label="종목 찾기" aria-expanded={searching} onClick={() => setSearching(!searching)}>⌕</button>
      </div>
      {searching && (
        <div className="ts-search">
          <SearchBox stocks={stocks} onGo={(c) => { setSearching(false); navigate(`/stock/${c}`); }} />
        </div>
      )}

      <header className="ts-hero">
        <span className="ts-logo" aria-hidden="true">{sv.name.replace(/\s/g, '').slice(0, market === 'us' ? 1 : 2)}</span>
        <h1>{sv.name}</h1>
        <p className="ts-sub">{sv.sub}</p>
        <p className={`ts-price num ${tone(d)}`}>{money(price)}</p>
        <p className={`ts-chg num ${tone(d)}`}>
          {h ? h.label : period === '1d' ? '어제보다' : PERIODS.find(([k]) => k === period)![1] + ' 전보다'} {signed(d, market === 'us' ? fmt2 : fmt)}
          {market === 'us' ? '달러' : '원'} ({signPct(pct)}) {arrow(d)}
        </p>
        <span className={`ts-sess${sv.moving ? ' on' : ''}`}>{sv.sessionLabel}</span>
      </header>

      <section className="ts-chart-wrap" aria-label="차트">
        {loading ? <div className="ts-chart ts-chart-none">불러오는 중…</div> : <LineChart pts={pts} base={chartBase} onHover={setHover} name={sv.name} />}
        <div className="ts-periods" role="group" aria-label="차트 기간">
          {PERIODS.map(([k, l]) => (
            <button key={k} type="button" aria-pressed={period === k} onClick={() => { setPeriod(k); setHover(null); }}>{l}</button>
          ))}
        </div>
      </section>

      <nav className="ts-tabs" aria-label="종목 정보">
        {tabs.map(([k, l]) => (
          <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</button>
        ))}
      </nav>

      <div className="ts-body">
        {tab === 'chart' && (
          <>
            <section className="ts-sec" aria-label="호가">
              <h2>호가</h2>
              <Book sv={sv} base={base} live={live} onPick={(p) => { setPick(p); setOrder('buy'); }} />
            </section>
            {market === 'kr' && <Trades code={code} live={live} />}
          </>
        )}
        {tab === 'info' && (
          <section className="ts-sec" aria-label="종목 정보">
            <dl className="ts-grid">
              {sv.rows.map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd className="num">{v}</dd>
                </div>
              ))}
            </dl>
          </section>
        )}
        {tab === 'news' && <News base={base} live={live} />}
        {tab === 'flow' && market === 'kr' && <Flow code={code} live={live} />}

        {held && (
          <section className="ts-sec ts-mine" aria-label="내 투자">
            <h2>내 투자</h2>
            <dl className="ts-grid">
              <div><dt>보유 수량</dt><dd className="num">{fmt(held.qty)}주</dd></div>
              <div><dt>평가금액</dt><dd className="num">{fmt(held.amt)}원</dd></div>
              <div><dt>평균 단가</dt><dd className="num">{fmt(held.avg)}원</dd></div>
              <div><dt>평가손익</dt><dd className={`num ${tone(held.pnl)}`}>{arrow(held.pnl)} {signed(held.pnl)}원 ({signPct(held.profit)})</dd></div>
              <div><dt>오늘</dt><dd className={`num ${tone(held.todayPnl)}`}>{arrow(held.todayPnl)} {signed(held.todayPnl)}원 ({signPct(held.today)})</dd></div>
            </dl>
          </section>
        )}
      </div>

      <div className="ts-cta">
        <button type="button" className="ts-sell" disabled={!sv.tradable || !live} onClick={() => { setPick(0); setOrder('sell'); }}>판매하기</button>
        <button type="button" className="ts-buy" disabled={!sv.tradable || !live} onClick={() => { setPick(0); setOrder('buy'); }}>구매하기</button>
      </div>
      <p className="ts-foot">{live ? (mode.real ? '한투 실전 계좌' : '한투 모의투자 계좌') : '예시 데이터'}</p>

      {order && live && <OrderSheet sv={sv} side={order} initPrice={pick} heldQty={Math.floor(held?.sellable ?? 0)} real={mode.real} onClose={() => setOrder(null)} />}
    </div>
  );
}
