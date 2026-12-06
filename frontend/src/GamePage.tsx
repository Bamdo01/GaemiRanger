import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { MemoryRouter } from 'react-router-dom';
import App from './App';
import Login from './Login';
import { useHoldings, useMarket } from './hooks';
import { fmt, signPct, tone } from './lib';
import { useMode, useServer, useStream, usePoll } from './api';
import { COL, portraitUrl, SEAT } from './game/art';
import { createGame, setTvBars, setTvText, type GTeam, type LogLine, type Target } from './game/engine';
import { assignRooms, HOMES, SLOTS, swapIn } from './game/rooms';
import { NO_GAME_KEY } from './game/prefs';
import { pctText, ROLE_NAME, stamp, TRUST_NAME, useCompany, type Member, type Meeting, type MeetingPage, type TeamGraphData } from './company';
import './game.css';

type Game = ReturnType<typeof createGame>;
const SIDE_KEY = 'gaemi.gameSide';
const ROOMS_KEY = 'gaemi.gameRooms';
const SEATOF: Record<string, string> = { strategist: 'find', analyst: 'dig', risk: 'no', manager: 'go' };
const MENU: [string, string][] = [['시세', '/market'], ['자산', '/assets'], ['주문', '/order'], ['개미', '/ants'], ['규칙', '/rules'], ['기록', '/log'], ['설정', '/settings']];

/** 게임 화면 (넓은 화면 전용). 로그인 전에는 로그인 화면만 보여 준다 */
export default function GameRoot() {
  const { status, checked } = useServer();
  if (!checked) return null;
  if (status.server && !status.loggedIn) return <Login />;
  return <GamePage />;
}

/** 게임에 나오는 팀 한 곳. 실전 팀은 봇의 진짜 기록(미국·국내 회의, 오늘 손익)을 쓴다 */
type Entry = { base: string; key: string; link: string; name: string; live: boolean; members: Member[]; enabled: boolean; halted: boolean; pnl: string; tone: 'up' | 'dn' | ''; sub: string };
const money = (n: number) => `${n > 0 ? '+' : n < 0 ? '-' : ''}${Math.abs(Math.round(n)).toLocaleString('ko-KR')}원`;
const toneOf = (v: number | null | undefined) => (!v ? '' : v > 0 ? 'up' : 'dn');
const JOB: Record<string, string> = { strategist: '시장 보는 중', analyst: '종목 찾는 중', risk: '위험 검토 중', manager: '결재 대기' };
/** 명패 둘째 줄: 손익과 다음 회의 시각 (서버 일정 그대로) */
const plateOf = (e: Entry, agenda: { text: string }[] | undefined) => {
  const m = (agenda ?? []).map((x) => x.text).find((x) => x.startsWith(`${e.base} 다음`))?.match(/다음 (\S+) 회의 (\S+)/);
  return [e.pnl, m ? `다음 ${m[2]}` : ''].filter(Boolean).join(' · ');
};
const toG = (e: Entry, agenda: { text: string }[] | undefined): GTeam => ({
  id: e.key,
  name: e.name,
  plate: plateOf(e, agenda),
  halted: !!e.halted,
  on: e.enabled && !e.halted,
  members: e.members.slice(0, HOMES.length).map((m) => ({ id: m.id, n: m.name, s: SEATOF[m.role] ?? 'find', c: ((m.color % 8) + 8) % 8, job: JOB[m.role] })),
});

function GamePage() {
  const { status } = useServer();
  const mode = useMode();
  const { rulesPending } = useStream();
  const co = useCompany();
  const mk = useMarket();
  const hold = useHoldings();
  const mine = hold.holdings.filter((h) => h.price && h.prev).map((h) => ({ n: h.name ?? h.code, v: h.qty * (h.price as number), p: (((h.price as number) - (h.prev as number)) / (h.prev as number)) * 100 })).sort((a, b) => b.v - a.v).slice(0, 5);
  const day = hold.holdings.reduce((a, h) => a + (h.price && h.prev ? h.qty * (h.price - h.prev) : 0), 0);
  const cvRef = useRef<HTMLCanvasElement>(null);
  const uiRef = useRef<HTMLCanvasElement>(null);
  const game = useRef<Game | null>(null);
  const [panel, setPanel] = useState<Target | null>(null);
  const [pc, setPc] = useState<string | null>(null);
  const [walk, setWalk] = useState('');
  const [toast, setToast] = useState<{ text: string; to: string } | null>(null);
  const [side, setSide] = useState(() => localStorage.getItem(SIDE_KEY) !== '0');
  const [logs, setLogs] = useState<Record<number, { log: LogLine[]; phase: string }>>({});
  const walkTo = useRef('');

  const entries = useMemo<Entry[]>(() => {
    const lv = co.data?.live;
    const out = (co.data?.teams ?? []).map<Entry>((t) => {
      const live = t.stage === 'live' && !!lv;
      if (live && lv)
        return { base: t.name, key: 'live', link: t.id, name: `${t.name} (실전)`, live: true, members: lv.members, enabled: lv.mode !== 'off', halted: !!lv.halt, pnl: lv.pnlDay == null ? '' : `오늘 ${money(lv.pnlDay)}`, tone: toneOf(lv.pnlDay), sub: `실전 · ${lv.modeName}` };
      return { base: t.name, key: t.id, link: t.id, name: t.name, live: false, members: t.members, enabled: t.enabled, halted: !!t.halted, pnl: pctText(t.m.pnlPct), tone: toneOf(t.m.pnlPct), sub: '모의' };
    });
    return out.sort((a, b) => Number(b.live) - Number(a.live));
  }, [co.data]);
  const [saved, setSaved] = useState<string[]>(() => {
    try {
      return JSON.parse(localStorage.getItem(ROOMS_KEY) ?? '[]');
    } catch {
      return [];
    }
  });
  const roomKeys = useMemo(() => assignRooms(entries.map((e) => e.key), saved), [entries, saved]);
  const slots = roomKeys.map((k) => entries.find((e) => e.key === k)!);
  const gteams = useMemo(() => slots.map((e) => toG(e, co.data?.agenda)), [slots, co.data?.agenda]);
  const moveIn = (key: string) => {
    const next = swapIn(roomKeys, key);
    localStorage.setItem(ROOMS_KEY, JSON.stringify(next));
    setSaved(next);
  };

  const onInteract = useCallback((t: Target) => {
    if (t.t === 'pc') visit('/market');
    else setPanel(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const cv = cvRef.current!;
    const ui = uiRef.current!;
    const g = createGame(cv, ui, { onInteract, onLog: (team, log, phase) => setLogs((l) => ({ ...l, [team]: { log, phase } })) });
    game.current = g;
    const fit = () => g.resize(window.innerWidth, window.innerHeight, window.devicePixelRatio || 1);
    fit();
    window.addEventListener('resize', fit);
    return () => {
      window.removeEventListener('resize', fit);
      g.destroy();
      game.current = null;
    };
  }, [onInteract]);

  useEffect(() => {
    game.current?.setTeams(gteams);
  }, [gteams]);
  useEffect(() => {
    game.current?.setBusy(pc !== null || walk !== '');
  }, [pc, walk]);
  useEffect(() => {
    game.current?.setInset(side ? 304 : 0);
    window.dispatchEvent(new Event('resize'));
  }, [side]);
  useEffect(() => {
    const pct = (i: { prev: number; value: number }) => (i.prev ? ((i.value - i.prev) / i.prev) * 100 : 0);
    setTvBars(mk.indices.slice(0, 8).map(pct));
    setTvText(mk.indices.slice(0, 3).map((i) => `${i.name} ${signPct(pct(i))}`).join(' · '));
  }, [mk.indices]);

  // 진짜 회의가 새로 생기면 개미들이 탁자에서 다시 말하고, 사장은 컴퓨터로 걸어간다
  const m0 = usePoll<MeetingPage>(slots[0] ? `/api/teams/${encodeURIComponent(slots[0].key)}/meetings` : null, 20_000);
  const m1 = usePoll<MeetingPage>(slots[1] ? `/api/teams/${encodeURIComponent(slots[1].key)}/meetings` : null, 20_000);
  const g0 = usePoll<TeamGraphData>(slots[0] ? `/api/teams/${encodeURIComponent(slots[0].key)}/graph` : null, 60_000);
  const g1 = usePoll<TeamGraphData>(slots[1] ? `/api/teams/${encodeURIComponent(slots[1].key)}/graph` : null, 60_000);
  const latest = [m0.data?.items[0] ?? null, m1.data?.items[0] ?? null];
  const graphs = [g0.data, g1.data];
  const seen = useRef<Record<number, string>>({});

  const play = useCallback((slot: number, m: Meeting, edges: TeamGraphData['edges']) => {
    const lines = [...m.talk.map((t) => ({ id: t.who, text: t.text })), { id: m.decision.who, text: m.decision.view || '' }].filter((l) => l.text);
    const d = m.decision;
    const report = d.error ? '판단에 실패했습니다' : `${d.orders.length ? d.orders.map((o) => `${o.side === 'buy' ? '매수' : '매도'} ${o.code}`).join(', ') : '주문 없음'}. ${d.view}`;
    return game.current?.replay(slot, lines, edges, `사장님, 결과 보고: ${report}`) ?? false;
  }, []);

  useEffect(() => {
    latest.forEach((m, slot) => {
      if (!m || !gteams[slot]) return;
      const key = `${gteams[slot].id}:${m.id}`;
      if (!(slot in seen.current)) {
        seen.current[slot] = key;
        return;
      }
      if (seen.current[slot] === key) return;
      seen.current[slot] = key;
      play(slot, m, graphs[slot]?.edges ?? []);
      const to = `/ants/team/${encodeURIComponent(slots[slot].link)}`;
      setToast({ text: `${slots[slot].name} 새 회의`, to });
      if (!pc) game.current?.goPc(() => undefined);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [m0.data, m1.data]);

  // 사장이 컴퓨터까지 걸어간 뒤 웹 화면을 연다. 걷는 중에 또 누르면 바로 연다.
  function visit(path: string) {
    const g = game.current;
    if (!g || pc !== null || g.atPc()) {
      g?.cancelWalk();
      setWalk('');
      setPc(path);
      return;
    }
    if (walkTo.current) {
      g.cancelWalk();
      walkTo.current = '';
      setWalk('');
      setPc(path);
      return;
    }
    walkTo.current = path;
    setWalk(path);
    setToast(null);
    if (!g.goPc(() => { const p = walkTo.current; walkTo.current = ''; setWalk(''); setPc(p); })) {
      walkTo.current = '';
      setWalk('');
      setPc(path);
    }
  }

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (pc !== null) setPc(null);
      else setPanel(null);
    };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [pc]);

  const bot = status.kis?.bot;
  const usBot = status.kis?.usBot;
  const emergency = !!status.kis?.limits?.emergency;
  const toWeb = () => {
    localStorage.setItem(NO_GAME_KEY, '1');
    window.location.hash = '#/market';
  };
  const openNow = (p: string) => {
    game.current?.cancelWalk();
    walkTo.current = '';
    setWalk('');
    setPc(p);
  };
  const toggleSide = () => {
    setSide((v) => {
      localStorage.setItem(SIDE_KEY, v ? '0' : '1');
      return !v;
    });
  };
  const logOf = (team: number) => logs[team] ?? { log: [], phase: 'idle' };

  return (
    <div className="game">
      <canvas ref={cvRef} className="g-base" aria-label="개미 회사 사무실" />
      <canvas ref={uiRef} className="g-ui" />
      <div className="g-hud">
        <b className="g-logo">개미레인저</b>
        <span className="g-chip">{status.server ? (status.kis?.configured ? `${mode.name} · 한투 연결` : '예시 데이터') : '예시 데이터 (서버 없음)'}</span>
        {bot && bot.mode !== 'off' && (
          <button type="button" className={`g-chip btn ${bot.halted ? 'halt' : ''}`} onClick={() => openNow('/ants?bot=1')}>
            봇 {bot.mode === 'live' ? '자동' : '지켜보기'}
            {bot.halted ? ' · 정지' : ''}
          </button>
        )}
        {usBot && usBot.mode !== 'off' && (
          <button type="button" className={`g-chip btn ${usBot.halted ? 'halt' : ''}`} onClick={() => openNow('/ants?bot=us')}>
            미국 봇 {usBot.mode === 'live' ? '자동' : '지켜보기'}
            {usBot.halted ? ' · 정지' : ''}
          </button>
        )}
        {emergency && (
          <button type="button" className="g-chip btn halt" onClick={() => openNow('/settings')}>
            비상 정지 중
          </button>
        )}
        {rulesPending > 0 && (
          <button type="button" className="g-chip btn halt" onClick={() => openNow('/rules?tab=mine')}>
            확인 기다리는 주문 {rulesPending}건
          </button>
        )}
        <span className="g-grow" />
        {MENU.map(([n, p]) => (
          <button key={p} type="button" className={`g-chip btn ${walk === p ? 'on' : ''}`} onClick={() => visit(p)}>
            {n}
          </button>
        ))}
        <button type="button" className="g-chip btn" onClick={toWeb}>
          웹앱으로 보기
        </button>
      </div>
      {walk && <div className="g-help">사장이 컴퓨터로 걸어갑니다 · 한 번 더 누르면 바로 엽니다</div>}
      {toast && !walk && (
        <div className="g-toast" role="status">
          {toast.text}
          <button type="button" className="g-chip btn" onClick={() => { openNow(toast.to); setToast(null); }}>
            열기
          </button>
          <button type="button" className="g-chip btn" aria-label="닫기" onClick={() => setToast(null)}>
            ×
          </button>
        </div>
      )}

      <button type="button" className="g-side-tog" aria-expanded={side} onClick={toggleSide}>
        {side ? '현황 숨기기' : '현황 보기'}
      </button>
      {side && (
        <aside className="g-side" aria-label="회사 현황">
          {(co.data?.agenda?.length ?? 0) > 0 && (
            <>
              <h2>지금</h2>
              <ul className="g-now">
                {co.data?.agenda?.map((x, i) => (
                  <li key={i} className={x.tone}>
                    {x.text}
                  </li>
                ))}
              </ul>
            </>
          )}
          <h2 style={{ marginTop: 8 }}>결재함 {co.data?.inbox?.length ? `(${co.data.inbox.length})` : ''}</h2>
          {co.data?.inbox?.length ? (
            co.data.inbox.map((x, i) => (
              <button key={i} type="button" className={`g-inbox ${x.kind}`} onClick={() => visit(x.to)}>
                {x.text}
              </button>
            ))
          ) : (
            <div className="g-sec">사장이 지금 할 일은 없습니다</div>
          )}
          <h2 style={{ marginTop: 8 }}>주식</h2>
          <div className="g-sec">국내 {mk.status.kr.label} · 미국 {mk.status.us.label}</div>
          <div className="g-mk">
            {mk.indices.slice(0, 4).map((i) => {
              const p = i.prev ? ((i.value - i.prev) / i.prev) * 100 : 0;
              return (
                <div key={i.id}>
                  <span>{i.name}</span>
                  <b className={`g-pnl ${p > 0 ? 'up' : p < 0 ? 'dn' : ''}`}>{signPct(p)}</b>
                </div>
              );
            })}
          </div>
          {mine.length > 0 && (
            <>
              <div className="g-sec">
                내 주식 · 오늘 <b className={`g-pnl ${tone(day) === 'up' ? 'up' : tone(day) === 'dn' ? 'dn' : ''}`}>{day > 0 ? '+' : day < 0 ? '-' : ''}{fmt(Math.abs(day))}원</b>
              </div>
              <div className="g-mk">
                {mine.map((h) => (
                  <div key={h.n}>
                    <span>{h.n}</span>
                    <b className={`g-pnl ${h.p > 0 ? 'up' : h.p < 0 ? 'dn' : ''}`}>{signPct(h.p)}</b>
                  </div>
                ))}
              </div>
            </>
          )}
          <button type="button" className="g-btn" onClick={() => visit('/market')}>
            시세 화면
          </button>
          <h2 style={{ marginTop: 10 }}>우리 회사</h2>
          {!entries.length && <p className="g-sec">{status.server ? '아직 팀이 없습니다. 개미 메뉴에서 만들 수 있습니다.' : '서버가 없어 팀을 못 봅니다.'}</p>}
          {entries.map((t) => {
            const i = roomKeys.indexOf(t.key);
            return (
              <section key={t.key} className="g-team">
                <div className="g-team-head">
                  <b>{t.name}</b>
                  <span className={`g-pnl ${t.tone}`}>{t.pnl}</span>
                </div>
                <div className="g-sec">
                  {t.sub} · {t.halted ? '멈춤' : t.enabled ? '일하는 중' : '쉬는 중'}
                  {i >= 0 && latest[i] ? ` · 마지막 회의 ${stamp(latest[i]!.at)}` : ''}
                </div>
                <div className="g-ppl">
                  {t.members.map((m, k) => (
                    <button key={m.id} type="button" className="g-ant" title={`${m.name} · ${ROLE_NAME[m.role] ?? m.role}`} disabled={i < 0 || k >= HOMES.length} onClick={() => setPanel({ t: 'ant', team: i, idx: k })}>
                      <img alt="" src={portraitUrl({ s: SEATOF[m.role] ?? 'find', c: ((m.color % 8) + 8) % 8 })} />
                      <span>{m.name}</span>
                    </button>
                  ))}
                </div>
                <div className="g-row2">
                  {i >= 0 ? (
                    <>
                      <button type="button" className="g-btn" onClick={() => setPanel({ t: 'table', team: i })}>
                        회의
                      </button>
                      <button type="button" className="g-btn" onClick={() => setPanel({ t: 'shelf', team: i })}>
                        연결
                      </button>
                    </>
                  ) : (
                    <button type="button" className="g-btn" onClick={() => moveIn(t.key)}>
                      사무실 방으로 부르기
                    </button>
                  )}
                  <button type="button" className="g-btn" onClick={() => visit(`/ants/team/${encodeURIComponent(t.link)}`)}>
                    팀 화면
                  </button>
                </div>
              </section>
            );
          })}
          {entries.length > SLOTS && <p className="g-sec">사무실 방은 둘이라 나머지 팀은 "방으로 부르기"로 바꿔 들입니다.</p>}
        </aside>
      )}

      {panel && slots[panel.t === 'pc' ? 0 : panel.team] && (
        <aside className="g-panel" role="dialog" aria-label="안내 창">
          <button type="button" className="g-x" onClick={() => setPanel(null)} aria-label="닫기">
            ×
          </button>
          {panel.t === 'ant' && <AntPanel e={slots[panel.team]} idx={panel.idx} m={latest[panel.team]} onSay={(t) => game.current?.say(panel.team, panel.idx, t)} />}
          {panel.t === 'shelf' && <ShelfPanel e={slots[panel.team]} g={graphs[panel.team]} onEdit={() => visit(`/ants/team/${encodeURIComponent(slots[panel.team].link)}?tab=members`)} />}
          {panel.t === 'table' && (
            <TablePanel
              e={slots[panel.team]}
              m={latest[panel.team]}
              phase={logOf(panel.team).phase}
              onPlay={() => latest[panel.team] && play(panel.team, latest[panel.team]!, graphs[panel.team]?.edges ?? [])}
            />
          )}
        </aside>
      )}

      {pc !== null && (
        <div className="g-win-back" onClick={() => setPc(null)}>
          <div className="g-win" role="dialog" aria-label="사장실 컴퓨터" onClick={(e) => e.stopPropagation()}>
            <div className="g-win-bar">
              <span className="g-led" />
              <b>사장실 컴퓨터</b>
              <span className="g-grow" />
              <button type="button" className="g-chip btn" onClick={() => setPc(null)}>
                닫기 (Esc)
              </button>
            </div>
            <div className="g-win-body">
              {/* 지금 웹앱 그대로: 같은 로그인, 같은 안전장치. 게임이 새 주문 길을 만들지 않는다 */}
              <MemoryRouter initialEntries={[pc]}>
                <App embedded />
              </MemoryRouter>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function AntPanel({ e, idx, m, onSay }: { e: Entry; idx: number; m: Meeting | null; onSay: (t: string) => void }) {
  const mem = e.members[idx];
  if (!mem) return null;
  const c = ((mem.color % 8) + 8) % 8;
  const s = SEATOF[mem.role] ?? 'find';
  const said = m?.talk.find((t) => t.who === mem.id)?.text ?? (m?.decision.who === mem.id ? m.decision.view : '');
  return (
    <div>
      <div className="g-who">
        <img alt="" src={portraitUrl({ s, c })} style={{ background: COL[c] + '33' }} />
        <div>
          <h2>{mem.name}</h2>
          <div className="g-sec">
            {ROLE_NAME[mem.role] ?? SEAT[s]} · {e.name}
          </div>
        </div>
      </div>
      <p className="g-sec">{mem.job}</p>
      <p className="g-sec">성격: {mem.temper} · 판단 성적: {mem.hit == null ? '채점 전' : `${mem.n}번 중 ${mem.hit}% 맞음`}</p>
      {said ? (
        <>
          <p className="g-sec">마지막 회의에서 ({m ? stamp(m.at) : ''})</p>
          <p>{said}</p>
          <button type="button" className="g-btn p" onClick={() => onSay(said.length > 70 ? said.slice(0, 68) + '…' : said)}>
            다시 말하게 하기
          </button>
        </>
      ) : (
        <p className="g-sec">아직 회의에서 한 말이 없습니다.</p>
      )}
    </div>
  );
}

function ShelfPanel({ e: team, g, onEdit }: { e: Entry; g: TeamGraphData | null; onEdit: () => void }) {
  const nm = (id: string) => team.members.find((m) => m.id === id)?.name ?? id;
  return (
    <div>
      <h2>누가 누구 의견을 보나</h2>
      <p className="g-sec">{team.name}{g && !g.custom ? ' · 기본 순서' : ''}</p>
      {g?.edges.length ? (
        g.edges.map((e) => (
          <div className="g-row" key={`${e.from}-${e.to}`}>
            <span>
              {nm(e.from)} → {nm(e.to)}
            </span>
            <div className="g-bar">
              <i style={{ width: `${e.w * 33}%` }} />
            </div>
            <span className="g-sec">{TRUST_NAME[e.w]}</span>
          </div>
        ))
      ) : (
        <p className="g-sec">{g ? '서로 보지 않고 각자 의견을 냅니다.' : '불러오는 중…'}</p>
      )}
      {g?.editable && (
        <button type="button" className="g-btn p" onClick={onEdit}>
          보고 체계 보기·고치기
        </button>
      )}
    </div>
  );
}

function TablePanel({ e, m, phase, onPlay }: { e: Entry; m: Meeting | null; phase: string; onPlay: () => void }) {
  return (
    <div>
      <h2>{e.name} 회의</h2>
      {m ? (
        <>
          <p className="g-sec">
            {stamp(m.at)} · {m.why}
          </p>
          <button type="button" className="g-btn p" disabled={phase !== 'idle'} onClick={onPlay}>
            {phase === 'idle' ? '다시 보기' : '회의 중…'}
          </button>
          <div className="g-log" aria-live="polite">
            {m.talk.map((t, i) => (
              <p key={i}>
                <b>{t.name}</b> {t.text}
              </p>
            ))}
            <p>
              <b>{m.decision.name}</b> {m.decision.view}
            </p>
          </div>
        </>
      ) : (
        <p className="g-sec">아직 회의가 없습니다.</p>
      )}
    </div>
  );
}
