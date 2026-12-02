import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { api, post, put, refreshAll, usePoll } from './api';
import AntFace from './AntFace';
import { AccountPanels, useHarness, type Acct, type View } from './HarnessPage';
import { Faces } from './OrgView';
import { TeamPanel } from './TeamBuilder';
import { dayLabel, MARKET_NAME, pctText, ROLE_NAME, stamp, toneOf, useCompany, type Criterion, type CurvePt, type Meeting, type MeetingPage, type TeamCard, type Talk, type Verify } from './company';
import { fmt } from './lib';
import Icon from './Icon';
import { Empty, ErrorBox, Loading, Modal, Progress, usePageTitle } from './ui';

// 팀 방 (2026-12-03): 팀 하나의 회의(개미들의 대화) · 검증(성적과 점검표, 실전 부서로 보내기) · 구성 · 계좌
type Tab = 'meetings' | 'verify' | 'members' | 'account';
const TABS: [Tab, string][] = [
  ['meetings', '회의'],
  ['verify', '검증'],
  ['members', '구성'],
  ['account', '계좌'],
];
const err = (e: unknown) => `안 됨: ${e instanceof Error ? e.message : String(e)}`;

export default function TeamRoom() {
  const { tid = '' } = useParams();
  const h = useHarness();
  if (!h.live)
    return (
      <div className="soon">
        <h1>팀</h1>
        <p>서버에 연결됐을 때 볼 수 있습니다.</p>
      </div>
    );
  if (!h.data)
    return (
      <div className="co-page">
        {h.error ? <ErrorBox msg={h.error} onRetry={h.reload} /> : <Loading rows={4} />}
      </div>
    );
  const a = h.data.accounts.find((g) => g.id === tid);
  if (!a)
    return (
      <div className="soon">
        <h1>없는 팀입니다</h1>
        <p>
          <Link className="btn" to="/ants">
            조직도로
          </Link>
        </p>
      </div>
    );
  return <TeamRoomView x={h.data} a={a} reload={h.reload} />;
}

function TeamRoomView({ x, a, reload }: { x: View; a: Acct; reload: () => void }) {
  const [sp, setSp] = useSearchParams();
  const tab: Tab = TABS.find(([k]) => k === sp.get('tab'))?.[0] ?? 'meetings';
  const setTab = (t: Tab) => {
    const n = new URLSearchParams(sp);
    n.set('tab', t);
    setSp(n, { replace: true });
  };
  const co = useCompany();
  const card = co.data?.teams.find((t) => t.id === a.id);
  const isLive = card?.stage === 'live';
  usePageTitle(a.name);
  const [renaming, setRenaming] = useState(false);
  const [name, setName] = useState(a.name);
  const [msg, setMsg] = useState('');
  useEffect(() => setName(a.name), [a.name]);
  const saveName = async () => {
    try {
      await put(`/api/teams/${a.id}/name`, { name });
      setRenaming(false);
      setMsg('');
      reload();
      co.reload();
    } catch (e) {
      setMsg(err(e));
    }
  };
  const members = card?.members ?? a.team.map((m) => ({ id: m.id, name: m.name, role: m.role, temper: m.temper, color: m.color, face: m.face ?? null }));
  const live = co.data?.live;
  return (
    <div className={`co-page co-room ${tab === 'meetings' ? 'co-room-chat' : ''}`}>
      <header className="co-room-head">
        <Link to="/ants" className="ar-back" aria-label="조직도로">
          <Icon name="back" />
        </Link>
        <Faces members={members} size={36} />
        <div className="co-room-who">
          {renaming ? (
            <form
              className="co-rename"
              onSubmit={(e) => {
                e.preventDefault();
                void saveName();
              }}
            >
              <input className="in" value={name} maxLength={20} aria-label="팀 이름" autoFocus onChange={(e) => setName(e.target.value)} />
              <button type="submit" className="btn sm pri" disabled={!name.trim()}>
                저장
              </button>
              <button type="button" className="btn sm" onClick={() => { setRenaming(false); setName(a.name); }}>
                취소
              </button>
            </form>
          ) : (
            <b>
              {a.name}{' '}
              <button type="button" className="co-pencil" onClick={() => setRenaming(true)} aria-label="팀 이름 고치기">
                고치기
              </button>
            </b>
          )}
          <span className="co-room-sub">
            <span className={`co-chip ${isLive ? (live?.mode === 'live' ? 'bad' : 'warn') : ''}`}>{isLive ? `실전 부서 · ${live?.modeName ?? ''}` : '모의 부서'}</span>
            {card && <span className={toneOf(card.m.ret)}>{card.m.ret === null ? '수익률 집계 전' : pctText(card.m.ret)}</span>}
            <span>{members.length}마리</span>
            <span>모의 평가 {fmt(a.value.total)}원</span>
          </span>
        </div>
      </header>
      {msg && <p className="o-warn">{msg}</p>}
      <div className="seg co-tabs" role="group" aria-label="팀 방 탭">
        {TABS.map(([k, label]) => (
          <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>
            {label}
          </button>
        ))}
      </div>
      {tab === 'meetings' && (co.data || co.error ? <MeetingsTab a={a} x={x} isLive={!!isLive} reload={reload} /> : <Loading rows={4} label="회의 기록을 불러오는 중" />)}
      {tab === 'verify' && <VerifyTab a={a} card={card} onDone={() => { co.reload(); reload(); }} />}
      {tab === 'members' && <MembersTab a={a} x={x} reload={() => { reload(); co.reload(); }} />}
      {tab === 'account' && <AccountPanels a={a} x={x} reload={reload} />}
    </div>
  );
}

/* ---------- 회의: 개미들의 대화 ---------- */
const newer = (a: Meeting, b: Meeting) => (a.at === b.at ? 0 : a.at < b.at ? 1 : -1);

function MeetingsTab({ a, x, isLive, reload }: { a: Acct; x: View; isLive: boolean; reload: () => void }) {
  const [src, setSrc] = useState<'live' | 'paper'>(isLive ? 'live' : 'paper');
  useEffect(() => setSrc(isLive ? 'live' : 'paper'), [isLive, a.id]);
  const key = src === 'live' ? 'live' : a.id;
  const first = usePoll<MeetingPage>(`/api/teams/${key}/meetings?limit=6`, 30_000);
  const [older, setOlder] = useState<{ key: string; items: Meeting[]; next: string | null }>({ key, items: [], next: null });
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const bottom = useRef<HTMLDivElement>(null);
  const scrolled = useRef('');
  const mine = older.key === key ? older : { key, items: [], next: null };
  const seen = new Set<string>();
  const list = [...(first.data?.items ?? []), ...mine.items].filter((m) => (seen.has(m.id) ? false : (seen.add(m.id), true))).sort(newer);
  const next = mine.next === null ? first.data?.next ?? '' : mine.next;
  useEffect(() => {
    if (first.data && scrolled.current !== key) {
      scrolled.current = key;
      bottom.current?.scrollIntoView({ block: 'end' });
    }
  }, [first.data, key]);
  const more = async () => {
    setBusy('more');
    setMsg('');
    try {
      const p = await api<MeetingPage>(`/api/teams/${key}/meetings?limit=6&before=${encodeURIComponent(next)}`);
      setOlder({ key, items: [...mine.items, ...p.items], next: p.next });
    } catch (e) {
      setMsg(err(e));
    } finally {
      setBusy('');
    }
  };
  const run = async (m: 'kr' | 'us') => {
    setBusy(m);
    setMsg('개미들이 회의 중입니다… (30초~1분)');
    try {
      const r = await post<{ error: string; results: string[] }>(`/api/harness/${a.id}/decide`, { market: m });
      setMsg(r.error ? `회의는 열렸지만 판단에 실패했습니다: ${r.error}` : '회의가 끝났습니다');
      refreshAll();
      reload();
    } catch (e) {
      setMsg(err(e));
    } finally {
      setBusy('');
    }
  };
  const canRun = (m: 'kr' | 'us') => !busy && !x.running && x.ai && x.sessions[m].code === 'regular';
  let lastDay = '';
  return (
    <section className="co-meet" aria-label={`${a.name} 회의 기록`}>
      {isLive && (
        <div className="seg co-src" role="group" aria-label="어느 회의를 볼까요">
          <button type="button" aria-pressed={src === 'live'} onClick={() => setSrc('live')}>
            실전 부서 (진짜 돈)
          </button>
          <button type="button" aria-pressed={src === 'paper'} onClick={() => setSrc('paper')}>
            모의 (가상 돈)
          </button>
        </div>
      )}
      {src === 'live' && <p className="sub co-src-note">실전 부서의 회의는 봇이 15분마다 엽니다. 개미는 글만 쓰고, 주문은 서버가 내 한도로 걸러서 냅니다.</p>}
      {!first.data ? (
        first.error ? <ErrorBox msg={first.error} /> : <Loading rows={5} label="회의 기록을 불러오는 중" />
      ) : list.length === 0 ? (
        <Empty title="아직 회의가 없습니다">
          {src === 'live' ? '봇을 켜고 정규장이 열리면 첫 회의를 합니다. 지켜보기 상태에서도 회의는 열립니다.' : '정규장이 열리고 30분 뒤에 첫 회의를 합니다. 아래 단추로 지금 열 수도 있습니다.'}
        </Empty>
      ) : (
        <>
          {next && (
            <button type="button" className="btn sm co-more" disabled={busy === 'more'} onClick={more}>
              {busy === 'more' ? '불러오는 중…' : '이전 회의 더 보기'}
            </button>
          )}
          <ol className="co-meetings">
            {[...list].reverse().map((m) => {
              const d = m.at.slice(0, 10);
              const head = d !== lastDay;
              lastDay = d;
              return (
                <li key={m.id}>
                  {head && <div className="co-day">{dayLabel(m.at)}</div>}
                  <MeetingView m={m} />
                </li>
              );
            })}
          </ol>
        </>
      )}
      {msg && <p className={msg.startsWith('안 됨') || msg.includes('실패') ? 'o-warn' : 'o-ok'} role="status">{msg}</p>}
      <div ref={bottom} />
      {src === 'paper' && (
        <div className="co-meet-bar">
          <span className="sub">{x.ai ? '지금 회의 열기 (정규장일 때만)' : 'AI 가 연결돼 있지 않아 회의를 못 엽니다'}</span>
          {(['kr', 'us'] as const).map((m) => (
            <button key={m} type="button" className="btn" disabled={!canRun(m)} title={x.sessions[m].code !== 'regular' ? `${MARKET_NAME[m]} ${x.sessions[m].label}: 정규장에만` : undefined} onClick={() => run(m)}>
              {busy === m ? '회의 중…' : `${MARKET_NAME[m]} 회의`}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

const TEMPER: Record<string, string> = { cons: '보수', mid: '중립', aggr: '공격' };

function Bubble({ t }: { t: Talk }) {
  return (
    <li className={`co-say role-${t.role}`}>
      <AntFace color={t.color} role={t.role} temper={t.temper} face={t.face} size={36} />
      <div className="co-bubble">
        <div className="co-bubble-head">
          <b>{t.name}</b>
          <small>{ROLE_NAME[t.role] ?? t.role}</small>
          <small>{TEMPER[t.temper] ?? ''}</small>
          {t.stance && <span className="co-pill">비중 {t.stance}</span>}
        </div>
        <p>{t.text || '(말이 없었습니다)'}</p>
        {t.picks.length > 0 && (
          <ul className="co-picks">
            {t.picks.map((p, i) => (
              <li key={i}>
                <b className={p.side === 'buy' ? 'up' : 'dn'}>{p.side === 'buy' ? '매수' : '매도'} {p.code}</b>
                {p.reason && <span>{p.reason}</span>}
              </li>
            ))}
          </ul>
        )}
        {t.block.length > 0 && <p className="co-block dn">매수 반대: {t.block.join(', ')}</p>}
      </div>
    </li>
  );
}

function MeetingView({ m }: { m: Meeting }) {
  const d = m.decision;
  const title = m.kind === 'full' ? '팀 회의' : m.kind === 'follow' ? '결정자 재판단' : '혼자 판단';
  return (
    <article className="co-meeting" aria-label={`${stamp(m.at)} ${MARKET_NAME[m.market]} ${title}`}>
      <header className="co-meeting-head">
        <time dateTime={m.at}>{m.at.slice(11, 16)}</time>
        <span className="co-chip">{MARKET_NAME[m.market] ?? m.market}</span>
        <b>{title}</b>
        {m.why !== '정기' && <small>{m.why}</small>}
        {m.kind === 'follow' && m.debateAt && <small>아침 토론({m.debateAt.slice(11, 16)}) 기준</small>}
      </header>
      {m.talk.length > 0 && (
        <ul className="co-talk">
          {m.talk.map((t, i) => (
            <Bubble key={i} t={t} />
          ))}
        </ul>
      )}
      <div className="co-say role-manager co-decision">
        <AntFace color={d.color} role="manager" temper={d.temper} face={d.face} size={36} />
        <div className="co-bubble">
          <div className="co-bubble-head">
            <b>{d.name || '결정자'}</b>
            <small>최종 판단</small>
          </div>
          {d.error ? <p className="o-warn">판단에 실패했습니다: {d.error}</p> : <p>{d.view || '(판단 글이 없습니다)'}</p>}
          {d.limits.length > 0 && <p className="sub">한도 바꿈: {d.limits.join(', ')}{d.limitsWhy ? ` · ${d.limitsWhy}` : ''}</p>}
          {d.limitsIgnored && <p className="sub">개미가 한도를 바꾸려 했지만 실전 한도는 내 것이라 읽지 않았습니다.</p>}
          {d.orders.length > 0 ? (
            <ul className="co-orders">
              {d.orders.map((o, i) => (
                <li key={i} className={o.result.startsWith('체결') || o.result.startsWith('접수') ? 'ok' : 'no'}>
                  <b className={o.side === 'buy' ? 'up' : 'dn'}>{o.side === 'buy' ? '매수' : '매도'} {o.code}</b>
                  <span>{o.amountKrw ? `${fmt(o.amountKrw)}원` : o.qty ? `${o.qty === 'all' ? '전량' : `${o.qty}주`}` : ''}</span>
                  {o.reason && <span className="sub">{o.reason}</span>}
                  <em>{o.result || '결과 기록 없음'}</em>
                </li>
              ))}
            </ul>
          ) : (
            !d.error && <p className="sub">주문 없이 지켜봅니다</p>
          )}
        </div>
      </div>
    </article>
  );
}

/* ---------- 검증: 성적, 점검표, 실전 부서로 보내기 ---------- */
function VerifyTab({ a, card, onDone }: { a: Acct; card?: TeamCard; onDone: () => void }) {
  const v = usePoll<Verify>(`/api/teams/${a.id}/verify`, 60_000, true);
  const [ask, setAsk] = useState(false);
  if (!v.data) return v.error ? <ErrorBox msg={v.error} /> : <Loading rows={5} label="검증 성적을 불러오는 중" />;
  const d = v.data;
  const m = d.m;
  const pro = d.promote;
  return (
    <section className="co-verify" aria-label={`${a.name} 검증`}>
      <div className="co-tiles">
        <Tile k="수익률" v={pctText(m.ret)} tone={toneOf(m.ret)} s={m.ret === null ? '기록이 쌓이는 중' : '첫 기록일부터 · 옮긴 돈 뺌'} />
        <Tile k="시장 대비" v={m.vs === null ? '–' : `${m.vs > 0 ? '+' : m.vs < 0 ? '-' : ''}${Math.abs(m.vs).toFixed(2)}%p`} tone={toneOf(m.vs)} s={m.vs === null ? '지수 기록을 모으는 중' : `지수 평균 ${pctText(m.bench)}`} />
        <Tile k="최대 낙폭" v={m.mdd === null ? '–' : `${m.mdd.toFixed(2)}%`} tone={m.mdd !== null && m.mdd < -5 ? 'dn' : 'flat'} s="고점에서 가장 크게 빠진 폭" />
        <Tile k="청산 승률" v={m.winRate === null ? '–' : `${m.winRate.toFixed(0)}%`} tone="flat" s={`청산 ${m.sells}건 · 수수료·세금 ${fmt(m.fees)}원`} />
      </div>
      <section className="card co-card">
        <div className="card-head">
          <h2>성적 곡선</h2>
          <span className="sub">첫 기록일 = 100 · 하루 단위</span>
        </div>
        <Chart pts={d.curve} />
      </section>
      <section className="card co-card" aria-labelledby="h-co-check">
        <div className="card-head">
          <h2 id="h-co-check">실전 투입 점검표</h2>
          <span className={`co-chip ${d.check.ready ? 'ok' : ''}`}>
            {d.check.passed}/{d.check.total} 채움
          </span>
        </div>
        <Progress value={d.check.passed} max={d.check.total} label={`점검표 ${d.check.passed}/${d.check.total}`} />
        <ul className="co-checks">
          {d.checklist.map((c) => (
            <CheckRow key={c.key} c={c} />
          ))}
        </ul>
        <p className="sub co-foot">참고용입니다. 실전에 넣을지는 내가 정합니다. 기준 숫자는 [규칙]의 전체 규칙에서 볼 수 있습니다.</p>
      </section>
      <section className="card co-card co-promote" aria-labelledby="h-co-pro">
        <div className="card-head">
          <h2 id="h-co-pro">실전 부서로 보내기</h2>
        </div>
        {pro.live ? (
          <>
            <p>
              이 팀은 지금 <b>실전 부서</b>에 있습니다 ({pro.since ? `${stamp(pro.since)}부터 · ` : ''}봇 {pro.modeName}).
            </p>
            <Link to="/ants?bot=1" className="btn">
              실계좌 봇 설정 열기
            </Link>
          </>
        ) : (
          <>
            <p>{pro.liveTeam ? `지금 실전 부서에는 '${pro.liveTeam}' 팀이 있습니다. 이 팀으로 바꿀 수 있습니다.` : '실전 부서가 비어 있습니다.'} 보낸다고 봇이 켜지지는 않습니다.</p>
            <p className="sub">{pro.style}</p>
            <button type="button" className="btn pri" onClick={() => setAsk(true)}>
              {pro.liveTeam ? '이 팀으로 바꾸기' : '실전 부서로 보내기'}
            </button>
          </>
        )}
      </section>
      {ask && <PromoteDialog d={d} name={a.name} card={card} onClose={() => setAsk(false)} onDone={() => { setAsk(false); onDone(); refreshAll(); }} />}
    </section>
  );
}

function Tile({ k, v, s, tone }: { k: string; v: string; s: string; tone: string }) {
  return (
    <div className="co-tile">
      <span>{k}</span>
      <b className={tone}>{v}</b>
      <small>{s}</small>
    </div>
  );
}

const MARK = { ok: '✓', no: '✕', wait: '…' } as const;
const STATE_TEXT = { ok: '채움', no: '못 채움', wait: '기록 모으는 중' } as const;
function CheckRow({ c }: { c: Criterion }) {
  return (
    <li className={`co-check ${c.state}`}>
      <span className="co-mark" aria-hidden="true">
        {MARK[c.state]}
      </span>
      <div>
        <b>{c.label}</b>
        <span className="co-check-line">
          기준 {c.need} · 지금 <em>{c.have}</em>
          <span className="sr"> ({STATE_TEXT[c.state]})</span>
        </span>
        {c.note && <small>{c.note}</small>}
      </div>
    </li>
  );
}

/** 성적 곡선: 팀(노랑)과, 있으면 코스피·S&P500 평균(회색 점선). 시작을 같은 높이에서 */
function Chart({ pts }: { pts: CurvePt[] }) {
  if (pts.length < 2) return <p className="sub co-chart-none">하루 기록이 2개 이상 쌓이면 곡선이 그려집니다.</p>;
  const W = 640;
  const H = 190;
  const P = { l: 44, r: 10, t: 12, b: 24 };
  const bi = pts.findIndex((p) => p.kospi && p.sp500);
  const bench: (number | null)[] = pts.map((p, i) => (bi >= 0 && i >= bi && p.kospi && p.sp500 && pts[bi].kospi && pts[bi].sp500 ? pts[bi].idx * (((p.kospi / pts[bi].kospi!) + (p.sp500 / pts[bi].sp500!)) / 2) : null));
  const all = [...pts.map((p) => p.idx), ...bench.filter((b): b is number => b !== null), 100];
  let lo = Math.min(...all);
  let hi = Math.max(...all);
  const pad = Math.max((hi - lo) * 0.15, 0.3);
  lo -= pad;
  hi += pad;
  const X = (i: number) => P.l + (i / (pts.length - 1)) * (W - P.l - P.r);
  const Y = (v: number) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  const line = (vals: (number | null)[]) => vals.map((v, i) => (v === null ? '' : `${X(i).toFixed(1)},${Y(v).toFixed(1)}`)).filter(Boolean).join(' ');
  const last = pts[pts.length - 1].idx;
  const ticks = [hi - pad, 100, lo + pad].filter((t, i, arr) => arr.findIndex((u) => Math.abs(u - t) < (hi - lo) * 0.12) === i);
  return (
    <>
    <svg className="co-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`성적 곡선: 첫 기록일 대비 ${(last - 100).toFixed(2)}%`}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={P.l} x2={W - P.r} y1={Y(t)} y2={Y(t)} className={Math.abs(t - 100) < 0.001 ? 'base' : 'grid'} />
          <text x={P.l - 6} y={Y(t) + 4} textAnchor="end">{`${t - 100 >= 0 ? '+' : ''}${(t - 100).toFixed(1)}%`}</text>
        </g>
      ))}
      <line x1={P.l} x2={W - P.r} y1={Y(100)} y2={Y(100)} className="base" />
      {bi >= 0 && <polyline className="bench" points={line(bench)} />}
      <polyline className="team" points={line(pts.map((p) => p.idx))} />
      <circle cx={X(pts.length - 1)} cy={Y(last)} r="4" className="dot" />
      <text x={P.l} y={H - 6} textAnchor="start">{pts[0].day.slice(5).replace('-', '/')}</text>
      <text x={W - P.r} y={H - 6} textAnchor="end">{pts[pts.length - 1].day.slice(5).replace('-', '/')}</text>
    </svg>
    {bi >= 0 && (
      <p className="co-legend">
        <span><i className="t" aria-hidden="true" />이 팀</span>
        <span><i className="b" aria-hidden="true" />코스피·S&amp;P500 평균 (같은 날부터)</span>
      </p>
    )}
    </>
  );
}

function PromoteDialog({ d, name, card, onClose, onDone }: { d: Verify; name: string; card?: TeamCard; onClose: () => void; onDone: () => void }) {
  const nav = useNavigate();
  const [pw, setPw] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const unmet = d.checklist.filter((c) => c.state !== 'ok');
  const go = async () => {
    setBusy(true);
    setMsg('');
    try {
      await post(`/api/teams/${d.id}/promote`, { password: pw });
      onDone();
      nav('/ants?bot=1');
    } catch (e) {
      setMsg(err(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title="실전 부서로 보내기" onClose={onClose} busy={busy}>
      <div className="co-dlg">
        <p className="co-dlg-team">
          {card && <Faces members={card.members} size={32} />}
          <b>{name}</b>
        </p>
        {unmet.length > 0 ? (
          <div className="co-dlg-warn">
            <b>아직 못 채운 기준 {unmet.length}개</b>
            <ul>
              {unmet.map((c) => (
                <li key={c.key}>
                  {c.label} <small>({c.have})</small>
                </li>
              ))}
            </ul>
            <p>그래도 보낼 수 있습니다. 실전에는 진짜 돈이 걸립니다.</p>
          </div>
        ) : (
          <p className="o-ok">점검표를 모두 채웠습니다.</p>
        )}
        <ul className="co-dlg-steps">
          <li>이 팀의 구성이 실계좌 봇의 결정 팀이 됩니다.</li>
          <li>봇은 지금 상태({d.promote.modeName}) 그대로입니다. 켜는 것은 따로, 직접 합니다: 지켜보기 → 자동.</li>
          <li>자동으로 켤 때는 비밀번호와 시작 전 점검이 필요하고, 한도는 내가 정한 값 그대로입니다.</li>
        </ul>
        <p className="sub">{d.promote.style}</p>
        {d.promote.needPassword && (
          <label className="dr-field">
            <span>봇이 자동으로 도는 중이라 비밀번호가 필요합니다</span>
            <input className="in" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} />
          </label>
        )}
        {msg && <p className="o-warn">{msg}</p>}
        <div className="em-form">
          <button type="button" className="btn pri" disabled={busy || (d.promote.needPassword && !pw)} onClick={go}>
            {busy ? '보내는 중…' : '실전 부서로 보내기'}
          </button>
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            취소
          </button>
        </div>
      </div>
    </Modal>
  );
}

/* ---------- 구성 ---------- */
function MembersTab({ a, x, reload }: { a: Acct; x: View; reload: () => void }) {
  const nav = useNavigate();
  const [reviewing, setReviewing] = useState(false);
  const [msg, setMsg] = useState('');
  const review = async () => {
    setReviewing(true);
    setMsg('채점하고 교훈을 고쳐 쓰는 중입니다…');
    try {
      const r = await post<{ reviewed: string[] }>(`/api/harness/${a.id}/review`, {});
      setMsg(r.reviewed.length ? `복기 끝: ${r.reviewed.join(', ')}` : '채점은 했지만 교훈을 고칠 만큼 판단이 쌓인 팀원이 없습니다 (5번부터)');
    } catch (e) {
      setMsg(err(e));
    } finally {
      setReviewing(false);
      reload();
    }
  };
  return (
    <div className="co-members">
      <TeamPanel aid={a.id} team={a.agents} ants={x.ants} roles={x.catalog.roles} onOpen={(id) => nav(`/ants/${id}`)} reload={reload} reviewing={reviewing} onReview={review} />
      {msg && <p className={msg.startsWith('안 됨') ? 'o-warn' : 'o-ok'}>{msg}</p>}
      <p className="sub">팀 구성을 바꾸면 모의 팀의 다음 회의부터 새 구성이 토론합니다. 실전 부서에는 [실전 부서로 보내기]를 다시 눌러야 반영됩니다.</p>
    </div>
  );
}

