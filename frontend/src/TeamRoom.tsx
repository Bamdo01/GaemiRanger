import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { api, post, put, refreshAll, usePoll } from './api';
import AntFace from './AntFace';
import { AccountPanels, useHarness, type Acct, type View, botName } from './HarnessPage';
import { Faces } from './OrgView';
import { GraphTab } from './TeamGraph';
import { OutcomeList } from './CompanyStatus';
import { TeamPanel } from './TeamBuilder';
import AutoTradeCard from './AutoTradeCard';
import LivePerf from './LivePerf';
import { MoveMoney } from './HarnessParts';
import { dayLabel, MARKET_NAME, pctText, ROLE_NAME, stamp, toneOf, useCompany, type BossNote, type Criterion, type CurvePt, type Meeting, type MeetingPage, type TeamCard, type Talk, type Verify } from './company';
import { fmt, signed } from './lib';
import Icon from './Icon';
import { Empty, ErrorBox, Loading, Modal, Progress, scrollToEnd, usePageTitle } from './ui';

// 팀 방 (2026-12-03): 팀 하나의 회의(개미들의 대화) · 검증 · 구성 · 계좌.
// 2026-12-07 리메이크: 탭 셋 [회의 | 성적 | 구성]. 업무 흐름은 회의 기록과 같아 회의로, 검증과 계좌는 성적으로, 보고 체계는 구성으로 합쳤다
// 2026-12-07: [회의 | 성적 | 설정]. 성적은 실전(진짜 돈)과 지켜보기를 나눠 보인다.
// 설정 = 운용 방식(꺼짐 | 지켜보기 | 실전, 2026-12-08 사용자: 지켜보기를 누르면 그때 금액을 적고 돌린다) + 국내·미국 봇 + 구성
type Tab = 'meetings' | 'perf' | 'settings';
const TABS: [Tab, string][] = [
  ['meetings', '회의'],
  ['perf', '성적'],
  ['settings', '설정'],
];
/** 옛 탭 이름 → 새 탭 (게임·알림·옛 링크) */
const OLD_TAB: Record<string, Tab> = { graph: 'meetings', verify: 'perf', account: 'perf', live: 'settings', members: 'settings' };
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
  const q = sp.get('tab') ?? '';
  const tab: Tab = TABS.find(([k]) => k === q)?.[0] ?? OLD_TAB[q] ?? 'meetings';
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
      <div className="co-room-top">
        <header className="co-room-head">
          <Link to="/ants?tab=team" className="ar-back" aria-label="팀 목록으로">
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
              <span className={`co-chip ${isLive ? (live?.mode === 'live' ? 'bad' : 'warn') : ''}`}>{isLive ? `실전 · 국내 ${live?.modeName ?? ''}${live?.us?.same ? ` · 미국 ${live.us.modeName}` : ''}` : a.enabled ? '지켜보기' : '꺼짐'}</span>
              {card && !a.pending && <span className={toneOf(card.m.ret)}>{card.m.ret === null ? '수익률 집계 전' : pctText(card.m.ret)}</span>}
              <span>{members.length}마리</span>
              {isLive && live && live.equity !== null && (
                <span>
                  <span className="badge real">진짜 돈</span> 평가 {fmt(live.equity)}원{live.pnlDay !== null ? ` · 오늘 ${signed(live.pnlDay)}원` : ''}
                </span>
              )}
              {!a.pending && <span className={isLive ? 'sub' : ''}>지켜보기 {fmt(a.value.total)}원</span>}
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
      </div>
      {/* 머리와 탭은 고정, 이 안만 스크롤된다 */}
      <div className="co-room-body" data-scroll>
        {tab === 'meetings' && (co.data || co.error ? <MeetingsTab a={a} x={x} isLive={!!isLive} reload={reload} /> : <Loading rows={4} label="회의 기록을 불러오는 중" />)}
        {tab === 'perf' && <PerfTab a={a} x={x} isLive={!!isLive} card={card} reload={reload} onDone={() => { co.reload(); reload(); }} />}
        {tab === 'settings' && <SettingsTab a={a} x={x} isLive={!!isLive} card={card} reload={() => { reload(); co.reload(); }} />}
      </div>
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
  const [nv, setNv] = useState(0);
  const [say, setSay] = useState('');
  const notes = usePoll<{ items: BossNote[]; hours: number }>(src === 'paper' ? `/api/teams/${a.id}/notes?v=${nv}` : null, 30_000);
  const bottom = useRef<HTMLDivElement>(null);
  const scrolled = useRef('');
  const mine = older.key === key ? older : { key, items: [], next: null };
  const seen = new Set<string>();
  const list = [...(first.data?.items ?? []), ...mine.items].filter((m) => (seen.has(m.id) ? false : (seen.add(m.id), true))).sort(newer);
  const next = mine.next === null ? first.data?.next ?? '' : mine.next;
  useEffect(() => {
    if (first.data && scrolled.current !== key) {
      scrolled.current = key;
      scrollToEnd(bottom.current);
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
    setMsg('회의 중… (30초~1분)');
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
  const sendNote = async () => {
    const t = say.trim();
    if (!t) return;
    setBusy('note');
    try {
      await post(`/api/teams/${a.id}/notes`, { text: t });
      setSay('');
      setNv((n) => n + 1);
      setMsg(`한마디를 남겼습니다. 다음 회의에서 봇들이 읽습니다 (${notes.data?.hours ?? 36}시간 안)`);
      scrollToEnd(bottom.current);
    } catch (e) {
      setMsg(err(e));
    } finally {
      setBusy('');
    }
  };
  const canRun = () => !busy && !x.running && x.ai; // 장이 닫혀 있어도 열 수 있다 (주문만 거절됨)
  let lastDay = '';
  type Item = { at: string; m?: Meeting; n?: BossNote };
  const items: Item[] = [...[...list].reverse().map((m) => ({ at: m.at, m })), ...(src === 'paper' ? (notes.data?.items ?? []).map((n) => ({ at: n.at, n })) : [])].sort((p, q) => (p.at < q.at ? -1 : p.at > q.at ? 1 : 0));
  return (
    <section className="co-meet" aria-label={`${a.name} 회의 기록`}>
      {isLive && (
        <div className="seg co-src" role="group" aria-label="어느 회의를 볼까요">
          <button type="button" aria-pressed={src === 'live'} onClick={() => setSrc('live')}>
            실전 (진짜 돈)
          </button>
          <button type="button" aria-pressed={src === 'paper'} onClick={() => setSrc('paper')}>
            지켜보기
          </button>
        </div>
      )}
      {!first.data ? (
        first.error ? <ErrorBox msg={first.error} /> : <Loading rows={5} label="회의 기록을 불러오는 중" />
      ) : list.length === 0 ? (
        <Empty title="아직 회의가 없습니다" />
      ) : (
        <>
          {next && (
            <button type="button" className="btn sm co-more" disabled={busy === 'more'} onClick={more}>
              {busy === 'more' ? '불러오는 중…' : '이전 회의 더 보기'}
            </button>
          )}
          <ol className="co-meetings">
            {items.map((it) => {
              const d = it.at.slice(0, 10);
              const head = d !== lastDay;
              lastDay = d;
              return (
                <li key={it.m ? it.m.id : `n${it.at}`}>
                  {head && <div className="co-day">{dayLabel(it.at)}</div>}
                  {it.m ? (
                    <MeetingView m={it.m} />
                  ) : (
                    <div className="co-say boss">
                      <div className="co-bubble">
                        <div className="co-bubble-head">
                          <b>사장</b>
                          <small>{it.at.slice(11, 16)}</small>
                        </div>
                        <p>{it.n?.text}</p>
                      </div>
                    </div>
                  )}
                  {!it.m && it.n?.reply && (
                    <div className="co-say">
                      <div className="co-bubble">
                        <div className="co-bubble-head">
                          <b>{botName(it.n.reply.name)}</b>
                          <small>{it.n.reply.at.slice(11, 16)}</small>
                        </div>
                        <p>{it.n.reply.text}</p>
                      </div>
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        </>
      )}
      {msg && <p className={msg.startsWith('안 됨') || msg.includes('실패') ? 'o-warn' : 'o-ok'} role="status">{msg}</p>}
      <div ref={bottom} />
      {src === 'paper' && !a.pending && (
        <div className="co-meet-bar">
        <form className="co-boss-bar" onSubmit={(e) => { e.preventDefault(); void sendNote(); }}>
          <textarea className="in" rows={1} maxLength={200} value={say} placeholder="사장 한마디 (참고만 합니다. 한도·주문은 못 바꿉니다)" aria-label="사장 한마디" onChange={(e) => setSay(e.target.value)} />
          <button type="submit" className="btn pri" disabled={!say.trim() || busy === 'note'}>
            보내기
          </button>
        </form>

          {!x.ai && <span className="sub">AI 가 연결돼 있지 않아 회의를 못 엽니다</span>}
          {(['kr', 'us'] as const).map((m) => (
            <button key={m} type="button" className="btn" disabled={!canRun()} onClick={() => run(m)}>
              {busy === m ? '회의 중…' : `${MARKET_NAME[m]} 회의`}
              {x.sessions[m].code !== 'regular' && busy !== m && <small className="co-meet-closed"> · {x.sessions[m].label}</small>}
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
      <p className="co-concl">
        <b>결론</b>
        <span className={d.error ? 'dn' : ''}>{d.error ? '판단 실패' : d.orders.length ? d.orders.map((o) => `${o.side === 'buy' ? '매수' : '매도'} ${o.code}`).join(', ') : '주문 없음'}</span>
        {!d.error && d.view && <small>{d.view}</small>}
      </p>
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
            <b>{d.name ? botName(d.name) : '결정자'}</b>
            <small>최종 판단</small>
          </div>
          {d.error ? <p className="o-warn">판단에 실패했습니다: {d.error}</p> : <p>{d.view || '(판단 글이 없습니다)'}</p>}
          {d.limits.length > 0 && <p className="sub">한도 바꿈: {d.limits.join(', ')}{d.limitsWhy ? ` · ${d.limitsWhy}` : ''}</p>}
          {d.limitsIgnored && <p className="sub">한도 변경 시도는 무시됨</p>}
          {d.boss && <p className="sub">사장 한마디 → {d.noteReply || '답 없음'}</p>}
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
            !d.error && <p className="sub">주문 없음</p>
          )}
        </div>
      </div>
      <OutcomeList list={m.outcomes} />
    </article>
  );
}

/* ---------- 검증: 성적, 점검표, 실전 부서로 보내기 ---------- */
/** 성적: 실전 팀이면 [실전 | 지켜보기] 전환 (기본 실전). 지켜보기 쪽에는 띠를 붙여 섞이지 않게 */
function PerfTab({ a, x, isLive, card, reload, onDone }: { a: Acct; x: View; isLive: boolean; card?: TeamCard; reload: () => void; onDone: () => void }) {
  const [src, setSrc] = useState<'live' | 'paper'>(isLive ? 'live' : 'paper');
  useEffect(() => setSrc(isLive ? 'live' : 'paper'), [isLive, a.id]);
  return (
    <>
      {isLive && (
        <div className="seg co-src" role="group" aria-label="어느 성적을 볼까요">
          <button type="button" aria-pressed={src === 'live'} onClick={() => setSrc('live')}>
            실전 (진짜 돈)
          </button>
          <button type="button" aria-pressed={src === 'paper'} onClick={() => setSrc('paper')}>
            지켜보기
          </button>
        </div>
      )}
      {src === 'live' ? (
        <LivePerf tid={a.id} />
      ) : a.pending ? (
        <Empty title="지켜보기를 시작하면 성적이 쌓입니다" />
      ) : (
        <>
          <p className="co-paper-band">지켜보기 · 진짜 돈 아님</p>
          <VerifyTab a={a} card={card} part="perf" onDone={onDone} />
          <h2 className="co-sec-h">지켜보기 계좌</h2>
          <AccountPanels a={a} x={x} reload={reload} />
        </>
      )}
    </>
  );
}

/** 설정 탭: 운용 방식 [꺼짐 | 지켜보기 | 실전] → (실전이면) 국내·미국 봇 / (아니면) 실전 투입 점검표 → 구성.
 *  지켜보기 = 진짜 돈 없이 넣은 금액으로 돌린다. 처음 누르면 금액을 먼저 받는다 */
type Mode = 'off' | 'watch' | 'live';
const MODE_NAME: [Mode, string][] = [['off', '꺼짐'], ['watch', '지켜보기'], ['live', '실전 (진짜 돈)']];

function SettingsTab({ a, x, isLive, card, reload }: { a: Acct; x: View; isLive: boolean; card?: TeamCard; reload: () => void }) {
  const [promote, setPromote] = useState(false);
  const [down, setDown] = useState<'off' | 'watch' | null>(null); // 실전에서 내리기 확인 창
  const [amountAsk, setAmountAsk] = useState(false);
  const [amount, setAmount] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const cur: Mode = isLive ? 'live' : a.enabled ? 'watch' : 'off';
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setMsg('');
    try {
      await fn();
      setDown(null);
      setAmountAsk(false);
      refreshAll();
      reload();
    } catch (e) {
      setMsg(err(e));
    } finally {
      setBusy(false);
    }
  };
  const enable = (on: boolean) => post(`/api/harness/${a.id}/enabled`, { on });
  const pick = (m: Mode) => {
    setMsg('');
    setAmountAsk(false);
    setDown(null);
    if (m === cur) return;
    if (m === 'live') return setPromote(true);
    if (isLive) return setDown(m);
    if (m === 'off') return void act(() => enable(false));
    if (a.pending) return setAmountAsk(true);
    void act(() => enable(true));
  };
  const leaveLive = () =>
    act(async () => {
      const to = down;
      await post(`/api/teams/${a.id}/demote`, {});
      if (to === 'off') await enable(false);
      else if (!a.pending) await enable(true);
    });
  const won = Number(amount.replace(/[^0-9]/g, ''));
  const start = () => act(() => post(`/api/harness/${a.id}/start`, { amount: won }));
  return (
    <div className="co-settings">
      <section className="card co-card" aria-labelledby="h-co-mode">
        <div className="card-head">
          <h2 id="h-co-mode">운용 방식</h2>
        </div>
        <div className="seg co-mode" role="group" aria-label="운용 방식">
          {MODE_NAME.map(([m, label]) => (
            <button key={m} type="button" aria-pressed={cur === m} disabled={busy} onClick={() => pick(m)}>
              {label}
            </button>
          ))}
        </div>
        {!a.pending && !amountAsk && (
          <div className="co-watch-line">
            <span>지켜보기 금액</span>
            <b className="num">{fmt(a.start)}원</b>
            <span className="sub">{a.createdAt.slice(0, 10)} 시작</span>
            <span className="grow" />
            <button type="button" className="btn sm" onClick={() => { setAmount(''); setAmountAsk(true); }}>
              새 금액으로 다시 시작
            </button>
          </div>
        )}
        {amountAsk && (
          <form
            className="co-confirm"
            onSubmit={(e) => {
              e.preventDefault();
              void start();
            }}
          >
            {!a.pending && <p>지금 기록은 보관하고 처음부터 다시 시작합니다.</p>}
            <div className="em-form">
              <input className="in" inputMode="numeric" autoFocus aria-label="지켜보기 금액(원)" placeholder="금액(원)" value={won ? fmt(won) : ''} onChange={(e) => setAmount(e.target.value)} />
              {[1_000_000, 5_000_000, 10_000_000].map((v) => (
                <button key={v} type="button" className="btn sm" onClick={() => setAmount(String(v))}>
                  {fmt(v / 10_000)}만
                </button>
              ))}
              <button type="submit" className="btn pri" disabled={busy || won < 100_000}>
                {busy ? '시작 중…' : '지켜보기 시작'}
              </button>
              <button type="button" className="btn" disabled={busy} onClick={() => setAmountAsk(false)}>
                취소
              </button>
            </div>
          </form>
        )}
        {down && (
          <div className="co-confirm" role="dialog" aria-label="실전에서 내리기">
            <p>실전에서 내리고 {down === 'off' ? '끌까요' : '지켜보기로 돌릴까요'}? 국내·미국 봇이 모두 꺼져 있어야 합니다.</p>
            <div className="em-form">
              <button type="button" className="btn pri" disabled={busy} onClick={leaveLive}>
                {busy ? '바꾸는 중…' : '실전에서 내리기'}
              </button>
              <button type="button" className="btn" disabled={busy} onClick={() => setDown(null)}>
                취소
              </button>
            </div>
          </div>
        )}
        {msg && <p className="o-warn">{msg}</p>}
        {a.halted && <p className="o-warn">정지됨: {a.halted}</p>}
      </section>
      {isLive ? (
        <div className="co-livetab">
          <AutoTradeCard teamId={a.id} />
          <AutoTradeCard market="us" teamId={a.id} />
        </div>
      ) : (
        <VerifyTab a={a} card={card} part="live" forceAsk={promote} onAskClose={() => setPromote(false)} onDone={reload} />
      )}
      {!a.pending && <MoveMoney tid={a.id} accounts={x.accounts.filter((t) => !t.pending).map((t) => ({ id: t.id, name: t.name, cash: t.value.cash }))} reload={reload} />}
      <h2 className="co-sec-h">구성</h2>
      <MembersTab a={a} x={x} live={isLive} reload={reload} />
    </div>
  );
}

/** part='perf': 성적 숫자와 곡선 / part='live': 실전 투입 점검표와 실전으로 바꾸기 */
function VerifyTab({ a, card, part, onDone, forceAsk = false, onAskClose }: { a: Acct; card?: TeamCard; part: 'perf' | 'live'; onDone: () => void; forceAsk?: boolean; onAskClose?: () => void }) {
  const v = usePoll<Verify>(`/api/teams/${a.id}/verify`, 60_000, true);
  const [askIn, setAskIn] = useState(false);
  const ask = askIn || forceAsk;
  const setAsk = (b: boolean) => {
    setAskIn(b);
    if (!b) onAskClose?.();
  };
  if (!v.data) return v.error ? <ErrorBox msg={v.error} /> : <Loading rows={5} label="검증 성적을 불러오는 중" />;
  const d = v.data;
  const m = d.m;
  const pro = d.promote;
  return (
    <section className="co-verify" aria-label={`${a.name} ${part === 'perf' ? '지켜보기 성적' : '실전 투입'}`}>
      {part === 'perf' && (
      <>
      <div className="co-tiles">
        <Tile k="수익률" v={pctText(m.ret)} tone={toneOf(m.ret)} s={m.ret === null ? '기록 모으는 중' : ''} />
        <Tile k="시장 대비" v={m.vs === null ? '–' : `${m.vs > 0 ? '+' : m.vs < 0 ? '-' : ''}${Math.abs(m.vs).toFixed(2)}%p`} tone={toneOf(m.vs)} s={m.vs === null ? '기록 모으는 중' : `지수 평균 ${pctText(m.bench)}`} />
        <Tile k="최대 낙폭" v={m.mdd === null ? '–' : `${m.mdd.toFixed(2)}%`} tone={m.mdd !== null && m.mdd < -5 ? 'dn' : 'flat'} s="" />
        <Tile k="청산 승률" v={m.winRate === null ? '–' : `${m.winRate.toFixed(0)}%`} tone="flat" s={`청산 ${m.sells}건 · 수수료·세금 ${fmt(m.fees)}원`} />
      </div>
      <section className="card co-card">
        <div className="card-head">
          <h2>성적 곡선</h2>
        </div>
        <Chart pts={d.curve} />
      </section>
      </>
      )}
      {part === 'live' && (
      <>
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
      </section>
      <section className="card co-card co-promote" aria-labelledby="h-co-pro">
        <div className="card-head">
          <h2 id="h-co-pro">실전으로 바꾸기</h2>
        </div>
        {pro.live ? (
          <>
            <p>
              <b>실전</b> · 국내 봇 {pro.modeName}
              {pro.since ? ` · ${stamp(pro.since)}부터` : ''}
            </p>
            <p className="sub">국내·미국 봇은 이 설정 탭에서 켜고 끕니다.</p>
          </>
        ) : (
          <>
            <p>{pro.liveTeam ? `지금 실전 팀: ${pro.liveTeam} (이 팀을 실전으로 바꾸면 그 팀은 지켜보기로 돌아갑니다)` : '지금 실전 팀이 없습니다'}</p>
            <button type="button" className="btn pri" onClick={() => setAsk(true)}>
              실전으로 바꾸기
            </button>
          </>
        )}
      </section>
      </>
      )}
      {ask && <PromoteDialog d={d} name={a.name} card={card} onClose={() => setAsk(false)} onDone={() => { setAsk(false); onDone(); refreshAll(); }} />}
    </section>
  );
}

function Tile({ k, v, s, tone }: { k: string; v: string; s: string; tone: string }) {
  return (
    <div className="co-tile">
      <span>{k}</span>
      <b className={tone}>{v}</b>
      {s && <small>{s}</small>}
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
  if (pts.length < 2) return <p className="sub co-chart-none">기록 모으는 중</p>;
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
      nav(`/ants/team/${d.id}?tab=settings`);
    } catch (e) {
      setMsg(err(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title="실전으로 바꾸기" onClose={onClose} busy={busy}>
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
            <p>그래도 바꿀 수 있습니다. 실전에는 진짜 돈이 걸립니다.</p>
          </div>
        ) : (
          <p className="o-ok">점검표를 모두 채웠습니다.</p>
        )}
        <p>국내·미국 실계좌 봇이 이 팀의 판단을 따릅니다{d.promote.liveTeam ? ` (${d.promote.liveTeam} 은(는) 지켜보기로 돌아갑니다)` : ''}. 봇은 지금 상태({d.promote.modeName}) 그대로입니다.</p>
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
            {busy ? '바꾸는 중…' : '실전으로 바꾸기'}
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
function MembersTab({ a, x, live, reload }: { a: Acct; x: View; live: boolean; reload: () => void }) {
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
      <TeamPanel aid={a.id} team={a.agents} ants={x.ants} roles={x.catalog.roles} onOpen={(id) => nav(`/ants/people/${id}?from=${encodeURIComponent(a.id)}`)} reload={reload} reviewing={reviewing} onReview={review} />
      {msg && <p className={msg.startsWith('안 됨') ? 'o-warn' : 'o-ok'}>{msg}</p>}
      <details className="co-flow">
        <summary>보고 체계: 누가 누구 의견을 읽나</summary>
        <GraphTab tid={a.id} live={live} />
      </details>
    </div>
  );
}

