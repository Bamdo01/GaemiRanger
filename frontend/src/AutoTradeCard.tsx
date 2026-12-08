import { useEffect, useRef, useState, type ReactNode } from 'react';
import { api, post, put, usePoll, useServer, refreshAll } from './api';
import { fmt, fmt2, signed, tone } from './lib';

// 실계좌 봇 (2026-12-02): 개미 팀이 사용자 한도 안에서 하루 안에 사고판다. 켜는 것(자동)만 비밀번호.
// 2026-12-03: 같은 카드를 미국 봇(autotrade_us.py)도 쓴다: market='us' 이면 주소·돈 모양(달러)·시간 글자만 바뀐다.
// 개미 > 계좌 탭 맨 위. 서버 autotrade.py 의 한도표(fields)를 그대로 그려서 화면과 서버가 어긋나지 않는다.
type Field = { key: string; label: string; unit: string; group: string; min: number | string; max: number | string; step: number; kind: 'int' | 'float' | 'time' };
type Pos = { code: string; name: string; qty: number; avg: number; price: number; stopPct: number; targetPct: number; since: string };
type Ord = { at: string; side: 'buy' | 'sell'; code: string; name: string; qty: number; price: number; kind: string; ok: boolean; msg: string; by: string; reason: string; shadow: boolean; stopPct?: number; targetPct?: number };
type Dec = { at: string; view: string; orders: { side?: string; code?: string; amountKrw?: number }[]; results: string[]; error: string; manager?: string; limitsIgnored?: boolean };
type Check = { name: string; ok: boolean; detail: string; block: boolean };
type Halt = { kind: 'day' | 'bot'; at: string; why: string; flat: boolean };
/** 실전 하루 한 줄 (서버 autotrade._close_day) */
export type DayRow = { day: string; mode: string; start: number; end: number; pnl: number; realized: number; closed: number; orders: number };
export type Auto = {
  mode: 'off' | 'watch' | 'live';
  modeName: string;
  limits: Record<string, number | string>;
  fields: Field[];
  halt: Halt | null;
  cooling?: string;
  day: { day: string; start: number | null; orders: number; buys: number; soft: boolean; realized: number; closed: number };
  last: { at?: string; equity?: number; cash?: number; pnlDay?: number; dd?: number; kind?: string; positions?: Pos[]; foreign?: { code: string; name: string; qty: number }[] };
  stats: { n: number; win: number; pnl: number };
  history?: DayRow[];
  ramp?: { days: number; need: number; factor: number };
  clock?: { since_open: number; to_close: number; ny: string };
  effPos: number;
  orders: Ord[];
  decisions: Dec[];
  team: { id: string; name: string; role: string }[];
  teamFrom: string;
  teams: { id: string; name: string; n: number }[];
  ai: boolean;
  telegram: boolean;
  deciding: boolean;
  blockWhy: string;
  session: { code: string; label: string };
  global: { orderLimit: number; dailyMaxOrders: number; dailyMaxAmount: number; allowMarket: boolean; emergency: boolean };
  shadow: { cash: number; pos: number } | null;
  lastError: string;
};

const t16 = (iso: string) => iso.slice(11, 16);
const err = (e: unknown) => `안 됨: ${e instanceof Error ? e.message : String(e)}`;
const BY: Record<string, string> = { ai: '개미', stop: '손절', target: '목표', time: '시간 정리', eod: '마감 청산', kill: '한도 청산', user: '직접 청산', blind: '시세 끊김' };
/** 눌렀을 때 아래에 열리는 확인 칸. 열리면 화면 가운데로 끌어온다 (안 그러면 폰에서 화면 밖에 열려 못 본다) */
function Ask({ label, msg, children }: { label: string; msg: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.scrollIntoView?.({ block: 'center', behavior: 'smooth' });
  }, []);
  return (
    <div ref={ref} className="at-ask" role="dialog" aria-label={label}>
      {children}
      {msg.startsWith('안 됨') && <p className="o-warn">{msg}</p>}
    </div>
  );
}

const MODES: [Auto['mode'], string][] = [['off', '꺼짐'], ['watch', '주문 멈춤'], ['live', '자동']];

/** teamId 를 주면 팀 방 '실전' 탭 안: 결정 팀 고르기 대신 '이 팀에 맡기기' (2026-12-07: 국내·미국은 한 팀이 맡는다) */
export default function AutoTradeCard({ market = 'kr', teamId = '' }: { market?: 'kr' | 'us'; teamId?: string }) {
  const us = market === 'us';
  const base = us ? '/api/autotrade-us' : '/api/autotrade';
  /** 돈 모양: 국내는 원, 미국은 달러 */
  const won = (x: number) => (us ? `$${fmt2(x)}` : `${fmt(x)}원`);
  const { live } = useServer();
  const d = usePoll<Auto>(live ? base : null, 15_000, true);
  const a = d.data;
  const [msg, setMsg] = useState('');
  const [pw, setPw] = useState('');
  const [ask, setAsk] = useState<'live' | 'resume' | 'limits' | null>(null);
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [edit, setEdit] = useState<Record<string, string> | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  if (!a) return null;

  const run = async (fn: () => Promise<unknown>, ok = '') => {
    setBusy(true);
    try {
      const r = await fn();
      setMsg(ok || (typeof r === 'object' && r && 'msg' in r ? String((r as { msg: string }).msg) : ''));
      refreshAll();
      return true;
    } catch (e) {
      setMsg(err(e));
      const c = (e as { code?: string }).code;
      if (c === 'PREFLIGHT') void loadChecks();
      return false;
    } finally {
      setBusy(false);
    }
  };
  const loadChecks = async () => {
    try {
      setChecks((await api<{ checks: Check[] }>(`${base}/preflight`)).checks);
    } catch (e) {
      setMsg(err(e));
    }
  };
  const setMode = async (m: Auto['mode'], force = false) => {
    if (m === a.mode) return;
    if (m === 'live') {
      setMsg('');
      setAsk('live');
      void loadChecks();
      return;
    }
    const ok = await run(() => post(`${base}/mode`, { mode: m, force }), `${MODES.find((x) => x[0] === m)?.[1]}(으)로 바꿨습니다`);
    if (!ok && a.last.positions?.length) setMsg(`보유 ${a.last.positions.length}종목이 남아 있습니다. 먼저 [전량 청산]을 하거나, 그대로 두려면 아래 [보유를 두고 바꾸기]`);
  };
  const L = a.limits;
  const n = (k: string) => Number(L[k]);
  const pnl = a.last.pnlDay ?? 0;
  const dayLoss = n(us ? 'dailyLossUsd' : 'dailyLossWon');
  const stateText = a.halt ? (a.halt.kind === 'day' ? '오늘 정지' : '정지') : a.cooling ? '쉬는 중' : a.mode === 'live' ? '자동 운전 중' : a.mode === 'watch' ? '지켜보는 중' : '꺼짐';
  const groups = [...new Set(a.fields.map((f) => f.group))];

  return (
    <section className="card at-card" aria-labelledby="h-at">
      <div className="card-head">
        <h2 id="h-at">
          {us ? '미국 봇' : '실계좌 봇'} <span className="badge real">실전</span>
        </h2>
        <span className={`hn-state${a.mode === 'live' && !a.halt ? ' on' : ''}${a.halt ? ' at-halt' : ''}`}>{stateText}</span>
      </div>

      <div className="seg at-mode" role="group" aria-label="봇 모드">
        {MODES.map(([m, label]) => (
          <button key={m} type="button" aria-pressed={a.mode === m} disabled={busy} onClick={() => setMode(m)}>
            {label}
          </button>
        ))}
      </div>
      {a.mode === 'live' && <p className="o-warn at-hint">진짜 돈으로 주문 중입니다</p>}

      {a.halt && (
        <div className="at-alert" role="alert">
          <b>{a.halt.kind === 'day' ? '오늘은 쉽니다' : '봇이 멈췄습니다'}</b>
          <span>{a.halt.why}</span>
          <small className="sub">
            {t16(a.halt.at)} · {a.halt.kind === 'day' ? '다음 거래일에 다시 돕니다' : '다시 켜려면 비밀번호가 필요합니다'}
            {a.halt.flat ? ' · 보유는 전량 청산' : ' · 보유 종목의 손절·마감 청산은 계속'}
          </small>
          {a.halt.kind === 'bot' && (
            <button type="button" className="btn sm" onClick={() => { setMsg(''); setAsk('resume'); }}>
              다시 켜기
            </button>
          )}
        </div>
      )}
      {!a.halt && a.cooling && <p className="o-warn">{a.cooling}</p>}
      {a.mode !== 'off' && !a.ai && <p className="o-warn">AI 가 연결돼 있지 않아 새 판단을 못 합니다. 손절·마감 청산은 AI 없이 돕니다.</p>}

      {a.mode !== 'off' && (
        <dl className="lim-grid at-sum">
          <div>
            <dt>평가 {a.mode === 'watch' ? '(주문 멈춤)' : ''}</dt>
            <dd className="num">{a.last.equity ? won(a.last.equity) : '-'}</dd>
          </div>
          <div>
            <dt>오늘 손익</dt>
            <dd className={`num ${tone(pnl)}`}>
              {us ? signed(pnl, fmt2) : signed(pnl)}{us ? '달러' : '원'}<small className="sub at-lim">한도 -{won(dayLoss)}</small>
            </dd>
          </div>
          <div>
            <dt>고점 대비</dt>
            <dd className="num">
              -{won(a.last.dd ?? 0)}<small className="sub at-lim">한도 -{won(n(us ? 'ddUsd' : 'ddWon'))}</small>
            </dd>
          </div>
          <div>
            <dt>오늘 주문 / 매수</dt>
            <dd className="num">
              {a.day.orders}/{n('maxOrdersDay')}번 · {a.day.buys}/{n('maxBuysDay')}번
            </dd>
          </div>
          <div>
            <dt>한 번 매수 상한</dt>
            <dd className="num">
              {won(a.effPos)}{a.ramp && a.ramp.factor < 1 ? <small className="sub at-lim">시작 사다리 {a.ramp.days}/{a.ramp.need}일</small> : null}
              {a.day.soft ? <small className="sub at-lim">경고선을 넘어 절반</small> : null}
            </dd>
          </div>
          <div>
            <dt>판단</dt>
            <dd>{a.deciding ? '판단 중…' : a.blockWhy || '곧'}</dd>
          </div>
        </dl>
      )}

      {a.last.positions && a.last.positions.length > 0 && (
        <>
          <h3 className="at-h">봇이 가진 종목</h3>
          <ul className="at-pos">
            {a.last.positions.map((p) => {
              const pct = p.avg ? (p.price / p.avg - 1) * 100 : 0;
              return (
                <li key={p.code}>
                  <b>{p.name}</b> <span className="num">{p.qty}주 · 진입 {won(p.avg)}</span>
                  <span className={`num ${tone(pct)}`}>
                    {pct >= 0 ? '+' : ''}
                    {pct.toFixed(2)}%
                  </span>
                  <small className="sub">
                    손절 -{p.stopPct}% · 목표 +{p.targetPct}%{p.since ? ` · ${t16(p.since)} 부터` : ''}
                  </small>
                </li>
              );
            })}
          </ul>
        </>
      )}
      {a.last.foreign && a.last.foreign.length > 0 && (
        <p className="sub at-foreign">
          봇이 건드리지 않는 보유: {a.last.foreign.map((f) => `${f.name} ${f.qty}주`).join(', ')} · 이 계좌에서 직접 사고팔지 마세요
        </p>
      )}

      <div className="at-actions">
        <button type="button" className="btn sm danger" disabled={busy || a.mode === 'off' || !!a.halt} onClick={() => run(() => post(`${base}/halt`, {}), '봇을 멈췄습니다')}>
          정지
        </button>
        <button
          type="button"
          className="btn sm"
          disabled={busy || a.mode === 'off' || !a.last.positions?.length}
          onClick={() => {
            if (window.confirm('봇이 가진 종목을 지금 전부 시장가로 팝니다. 계속할까요?')) void run(() => post(`${base}/flatten`, {}), '전량 청산을 요청했습니다');
          }}
        >
          전량 청산
        </button>
        <button type="button" className="btn sm" disabled={busy || a.mode === 'off' || a.deciding} onClick={() => run(() => post(`${base}/decide`, {}), '판단했습니다. 아래 기록을 보세요')}>
          지금 판단
        </button>
        {a.mode !== 'off' && a.last.positions && a.last.positions.length > 0 && (
          <button type="button" className="btn sm" disabled={busy} onClick={() => setMode('off', true)}>
            보유를 두고 끄기
          </button>
        )}
      </div>
      {msg && !ask && <p className={msg.startsWith('안 됨') ? 'o-warn' : 'o-ok'}>{msg}</p>}

      {ask === 'live' && (
        <Ask label="자동으로 올리기" msg={msg}>
          <b>자동으로 올리기: 진짜 돈으로 주문합니다</b>
          <ul className="at-checks">
            {(checks ?? []).map((c) => (
              <li key={c.name} className={c.ok ? 'ok' : c.block ? 'bad' : 'warn'}>
                <span aria-hidden="true">{c.ok ? '✓' : '✕'}</span> {c.name} <small className="sub">{c.detail}</small>
              </li>
            ))}
            {!checks && <li className="sub">점검하는 중…</li>}
          </ul>
          <label className="dr-field">
            <span>비밀번호</span>
            <input className="in" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} />
          </label>
          <div className="em-form">
            <button
              type="button"
              className="btn pri"
              disabled={busy || !pw || (checks ?? []).some((c) => !c.ok && c.block)}
              onClick={async () => {
                if (await run(() => post(`${base}/mode`, { mode: 'live', password: pw }), '자동으로 올렸습니다')) {
                  setAsk(null);
                  setPw('');
                }
              }}
            >
              자동으로 올리기
            </button>
            <button type="button" className="btn" onClick={() => { setAsk(null); setPw(''); setMsg(''); }}>
              취소
            </button>
          </div>
        </Ask>
      )}
      {ask === 'resume' && (
        <Ask label="정지 풀기" msg={msg}>
          <b>정지 풀기: 지금 평가를 새 기준으로 다시 시작합니다</b>
          <label className="dr-field">
            <span>비밀번호</span>
            <input className="in" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} />
          </label>
          <div className="em-form">
            <button
              type="button"
              className="btn pri"
              disabled={busy || !pw}
              onClick={async () => {
                if (await run(() => post(`${base}/resume`, { password: pw }), '정지를 풀었습니다')) {
                  setAsk(null);
                  setPw('');
                }
              }}
            >
              풀기
            </button>
            <button type="button" className="btn" onClick={() => { setAsk(null); setPw(''); setMsg(''); }}>
              취소
            </button>
          </div>
        </Ask>
      )}

      <h3 className="at-h">결정 팀</h3>
      <div className="at-team">
        {teamId ? (
          a.teamFrom === teamId ? (
            <b>이 팀이 맡고 있습니다</b>
          ) : a.mode === 'live' ? (
            <span className="o-warn">지금은 {a.teams.find((t) => t.id === a.teamFrom)?.name ?? '다른 팀'} 이(가) 맡고 있습니다. 바꾸려면 먼저 주문 멈춤이나 꺼짐으로 돌리세요</span>
          ) : (
            <button type="button" className="btn pri sm" onClick={() => run(() => put(`${base}/team`, { source: teamId }), '이 팀에 맡겼습니다')}>
              이 팀에 맡기기
            </button>
          )
        ) : a.mode === 'live' ? (
          <b>{a.teams.find((t) => t.id === a.teamFrom)?.name ?? '(팀 없음)'}</b>
        ) : (
          <select className="dd" aria-label="결정 팀 고르기" value={a.teamFrom} onChange={(e) => e.target.value && run(() => put(`${base}/team`, { source: e.target.value }), '팀을 바꿨습니다')}>
            <option value="">팀을 고르세요</option>
            {a.teams.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} ({t.n}마리)
              </option>
            ))}
          </select>
        )}
        <small className="sub">{a.team.length ? a.team.map((m) => m.name).join(' · ') : '팀 없음'}</small>
      </div>

      <h3 className="at-h">
        오늘 주문 <small className="sub">{a.orders.length}건</small>
      </h3>
      {a.orders.length === 0 ? (
        <p className="sub">아직 주문이 없습니다.</p>
      ) : (
        <ul className="at-orders">
          {[...a.orders].reverse().map((o, i) => (
            <li key={o.at + i} className={o.ok ? '' : 'at-fail'}>
              <span className="num">{t16(o.at)}</span> <b className={o.side === 'buy' ? 'up' : 'dn'}>{o.side === 'buy' ? '매수' : '매도'}</b> {o.name} {o.qty}주{' '}
              <span className="num">{o.kind === 'market' ? '시장가' : won(o.price)}</span> <small className="sub">{o.shadow ? '멈춤 · ' : ''}{BY[o.by] ?? o.by}{o.ok ? '' : ` · 거절: ${o.msg}`}</small>
              {o.reason && <small className="sub at-why">{o.reason}</small>}
            </li>
          ))}
        </ul>
      )}

      <h3 className="at-h">
        최근 판단 <small className="sub">{a.decisions.length}건</small>
      </h3>
      {a.decisions.length === 0 ? (
        <p className="sub">아직 판단이 없습니다.</p>
      ) : (
        <ul className="at-orders">
          {[...a.decisions].reverse().slice(0, 4).map((x, i) => (
            <li key={x.at + i}>
              <span className="num">{t16(x.at)}</span> {x.manager && <b>{x.manager}</b>} <span>{x.view || '(판단 없음)'}</span>
              {x.results.map((r, j) => (
                <small key={j} className="sub at-why">
                  {r}
                </small>
              ))}
              {x.error && <small className="o-warn">{x.error}</small>}
              {x.limitsIgnored && <small className="sub at-why">한도를 바꾸려는 말은 읽지 않았습니다</small>}
            </li>
          ))}
        </ul>
      )}
      {a.lastError && <p className="o-warn">{a.lastError}</p>}

      <div className="card-head at-lim-head">
        <h3 className="at-h">한도표</h3>
        <button type="button" className="btn sm" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? '접기' : '펼치기'}
        </button>
      </div>
      {open && (
        <>
          {groups.map((g) => (
            <div key={g}>
              <h4 className="at-grp">{g}</h4>
              <dl className="lim-grid">
                {a.fields
                  .filter((f) => f.group === g)
                  .map((f) => (
                    <div key={f.key}>
                      <dt>{f.label}</dt>
                      <dd>
                        {edit ? (
                          <input
                            className="in"
                            aria-label={f.label}
                            type={f.kind === 'time' ? 'time' : 'number'}
                            step={f.kind === 'float' ? 0.1 : f.step || undefined}
                            min={f.kind === 'time' ? undefined : Number(f.min)}
                            max={f.kind === 'time' ? undefined : Number(f.max)}
                            value={edit[f.key] ?? ''}
                            onChange={(e) => setEdit({ ...edit, [f.key]: e.target.value })}
                          />
                        ) : (
                          <span className="num">
                            {f.kind === 'time' ? String(L[f.key]) : f.kind === 'float' ? Number(L[f.key]).toLocaleString('ko-KR', { maximumFractionDigits: 2 }) : fmt(Number(L[f.key]))}
                            {f.unit}
                          </span>
                        )}
                      </dd>
                    </div>
                  ))}
              </dl>
            </div>
          ))}
          <div className="at-actions">
            {edit ? (
              <>
                <button type="button" className="btn sm pri" onClick={() => { setMsg(''); setAsk('limits'); }}>
                  저장
                </button>
                <button type="button" className="btn sm" onClick={() => setEdit(null)}>
                  취소
                </button>
              </>
            ) : (
              <button type="button" className="btn sm" onClick={() => setEdit(Object.fromEntries(Object.entries(L).map(([k, v]) => [k, String(v)])))}>
                직접 바꾸기
              </button>
            )}
          </div>
          {ask === 'limits' && edit && (
            <Ask label="한도 저장" msg={msg}>
              <b>한도를 바꿉니다</b>
              <label className="dr-field">
                <span>비밀번호</span>
                <input className="in" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} />
              </label>
              <div className="em-form">
                <button
                  type="button"
                  className="btn pri"
                  disabled={busy || !pw}
                  onClick={async () => {
                    const body = Object.fromEntries(a.fields.map((f) => [f.key, f.kind === 'time' ? edit[f.key] : Number(edit[f.key])]));
                    if (await run(() => put(`${base}/limits`, { password: pw, limits: body }), '한도를 저장했습니다')) {
                      setAsk(null);
                      setEdit(null);
                      setPw('');
                    }
                  }}
                >
                  저장
                </button>
                <button type="button" className="btn" onClick={() => { setAsk(null); setPw(''); setMsg(''); }}>
                  취소
                </button>
              </div>
            </Ask>
          )}
          <p className="sub">
            전역 주문 한도(설정): 1회 {fmt(a.global.orderLimit)}원 · 하루 {a.global.dailyMaxOrders}번 · 하루 {fmt(a.global.dailyMaxAmount)}원{us ? '' : ` · 시장가 ${a.global.allowMarket ? '허용' : '막음'}`} · 비상 정지 {a.global.emergency ? '켜짐' : '꺼짐'}
          </p>
        </>
      )}
      <p className="sub at-note">
        판단 {String(L.decideEveryMin)}분마다 · {us ? `신규 매수 마감 ${String(L.noBuyBeforeCloseMin)}분 전까지 · 마감 ${String(L.flatBeforeCloseMin)}분 전부터 전량 청산` : `신규 매수 ${String(L.noBuyFrom)}까지 · ${String(L.flatFrom)}부터 전량 청산`} · 텔레그램 {a.telegram ? '연결됨' : '연결 안 됨'}
      </p>
    </section>
  );
}
