import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { api, del, post, refreshAll, usePoll } from './api';
import AntFace from './AntFace';
import { ChatBar, DraftCard, type RoutineDraft } from './AntChat';
import { AntProfile } from './AntEdit';
import { AntRoutines } from './AntRoutines';
import { AntStats, type Ant } from './AntsDex';
import { fmtAt, markSeen, type FeedKind } from './antsUtil';
import { useHarness, type View } from './HarnessPage';
import Icon from './Icon';
import { scrollToEnd, Pending } from './ui';

// 개미 한 마리의 방 (2026-12-01): 위에 얼굴·이름, 탭 [소식 | 프로필 | 루틴 | 성적].
// 2026-12-07 리메이크: 탭 셋 [소식 | 성적 | 설정], 설정 = 프로필 + 루틴. 팀에서 들어왔으면(?from=팀) 뒤로 가기가 그 팀으로
type Tab = 'feed' | 'stats' | 'settings';
const TABS: [Tab, string][] = [
  ['feed', '소식'],
  ['stats', '성적'],
  ['settings', '설정'],
];
const OLD_TAB: Record<string, Tab> = { profile: 'settings', routines: 'settings' };
const MK: Record<string, string> = { kr: '국내', us: '미국' };
const t16 = (iso: string) => `${iso.slice(5, 10).replace('-', '/')} ${iso.slice(11, 16)}`;
const err = (e: unknown) => `안 됨: ${e instanceof Error ? e.message : String(e)}`;

/** 휴대폰 주소 /ants/:id 용: 데이터를 받아 방 화면을 그린다 */
export default function AntRoom() {
  const { id = '' } = useParams();
  const h = useHarness();
  if (!h.live)
    return (
      <div className="soon">
        <h1>스킬</h1>
        <p>서버에 연결됐을 때 볼 수 있습니다.</p>
      </div>
    );
  if (!h.data)
    return (
      <div className="soon">
        <Pending error={h.error} />
      </div>
    );
  const a = h.data.ants.find((g) => g.id === id);
  if (!a)
    return (
      <div className="soon">
        <h1>없는 스킬입니다</h1>
        <p>
          <Link className="btn" to="/ants?tab=people">
            사원 목록으로
          </Link>
        </p>
      </div>
    );
  return <AntRoomView x={h.data} a={a} reload={h.reload} />;
}

/** 개미 방: 머리(얼굴·이름·상태·휴직), 탭 [소식 | 프로필 | 루틴 | 성적]. embedded 면(PC 오른쪽 칸) 뒤로 가기가 없다 */
export function AntRoomView({ x, a, reload, embedded = false }: { x: View; a: Ant; reload: () => void; embedded?: boolean }) {
  const [sp, setSp] = useSearchParams();
  const q = sp.get('tab') ?? '';
  const tab: Tab = TABS.find(([k]) => k === q)?.[0] ?? OLD_TAB[q] ?? 'feed';
  const from = sp.get('from') ?? '';
  const fromTeam = from ? x.accounts.find((t) => t.id === from) : undefined;
  const setTab = (t: Tab) => {
    const n = new URLSearchParams(sp);
    if (t === 'feed') n.delete('tab');
    else n.set('tab', t);
    setSp(n, { replace: true });
  };
  const [msg, setMsg] = useState('');
  const go = useNavigate();
  const status = a.status === 'rest' ? '휴직 중' : `${a.teams.length ? `근무 중 · ${a.teams.map((t) => t.name).join(', ')}` : '대기 중 · 소속 없음'}${a.nextRoutine ? ` · 다음 루틴 ${fmtAt(a.nextRoutine)}` : ''}`;
  return (
    <div className={`ar ${tab === 'feed' ? 'ar-chat' : ''} ${embedded ? 'ar-embedded' : ''}`}>
      <div className="ar-top">
        {embedded && fromTeam && (
          <Link to={`/ants/team/${fromTeam.id}?tab=settings`} className="ar-from">
            ← {fromTeam.name}
          </Link>
        )}
        <header className="ar-head">
          {!embedded && (
            <Link to={fromTeam ? `/ants/team/${fromTeam.id}?tab=settings` : '/ants?tab=people'} className="ar-back" aria-label={fromTeam ? `${fromTeam.name} 팀으로` : '사원 목록으로'}>
              <Icon name="back" />
            </Link>
          )}
          <AntFace color={a.color} role={a.role} temper={a.temper} face={a.face} size={48} rest={a.status === 'rest'} />
          <div className="ar-who">
            <b>{a.name}</b>
            <span>{a.tagline || a.title}</span>
            <span className="ar-status">{status}</span>
          </div>
          <button
            type="button"
            className="btn sm"
            onClick={async () => {
              setMsg('');
              try {
                await post(`/api/ants/${a.id}/status`, { status: a.status === 'rest' ? 'active' : 'rest' });
                reload();
              } catch (e) {
                setMsg(err(e));
              }
            }}
          >
            {a.status === 'rest' ? '복귀' : '휴직'}
          </button>
          <button
            type="button"
            className="btn sm"
            onClick={async () => {
              if (!window.confirm(`${a.name} 스킬을 지울까요?`)) return;
              setMsg('');
              try {
                await del(`/api/ants/${a.id}`);
                refreshAll();
                go('/ants?tab=people', { replace: true });
              } catch (e) {
                setMsg(err(e));
              }
            }}
          >
            지우기
          </button>
        </header>
        {msg && <p className="o-warn">{msg}</p>}
        <div className="seg ar-tabs" role="group" aria-label="스킬 방 탭">
          {TABS.map(([k, label]) => (
            <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>
              {label}
            </button>
          ))}
        </div>
      </div>
      {/* 머리와 탭은 고정, 이 안만 스크롤된다 (2026-12-03: 대화가 길면 메뉴를 찾으려 끝없이 올려야 했음) */}
      <div className="ar-body" data-scroll>
        {tab === 'feed' && <AntFeed key={a.id} a={a} />}
        {tab === 'stats' && <AntStats a={a} />}
        {tab === 'settings' && (
          <>
            <AntProfile key={a.id} a={a} x={x} reload={reload} />
            <h2 className="co-sec-h">루틴</h2>
            <AntRoutines key={`r${a.id}`} a={a} />
          </>
        )}
      </div>
    </div>
  );
}

/* ---------- 소식과 대화 ---------- */
type FeedItem = {
  id: string;
  at: string;
  kind: FeedKind;
  text: string;
  account?: string;
  market?: 'kr' | 'us';
  stance?: string;
  picks?: { side?: string; code?: string; reason?: string }[];
  block?: string[];
  orders?: string[];
  results?: string[];
  added?: string[];
  removed?: string[];
  hit?: number;
  n?: number;
  routineId?: string;
  name?: string;
  routine?: RoutineDraft;
  routineDone?: string;
};
type Page = { items: FeedItem[]; next: string };
const newer = (x: FeedItem, y: FeedItem) => (x.at === y.at ? (x.id < y.id ? 1 : -1) : x.at < y.at ? 1 : -1);

function AntFeed({ a }: { a: Ant }) {
  const first = usePoll<Page>(`/api/ants/${a.id}/feed?limit=30`, 20_000);
  const [older, setOlder] = useState<{ id: string; items: FeedItem[]; next: string | null }>({ id: a.id, items: [], next: null });
  const [extra, setExtra] = useState<{ id: string; items: FeedItem[] }>({ id: a.id, items: [] }); // 방금 보낸 말과 답 (목록이 새로 오기 전까지)
  const [pending, setPending] = useState<string | null>(null);
  const [left, setLeft] = useState(a.chatLeft);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const bottom = useRef<HTMLDivElement>(null);
  const scrolled = useRef('');
  const mine = older.id === a.id ? older : { id: a.id, items: [], next: null };
  const sent = extra.id === a.id ? extra.items : [];
  const head = first.data?.items ?? [];
  const seen = new Set<string>();
  const merged = [...head, ...mine.items, ...sent].filter((x) => (seen.has(x.id) ? false : (seen.add(x.id), true))).sort(newer); // 새것부터
  const next = mine.next === null ? first.data?.next ?? '' : mine.next;
  const newest = merged[0]?.at;
  useEffect(() => setLeft(a.chatLeft), [a.chatLeft, a.id]);
  useEffect(() => {
    if (newest) markSeen(a.id, newest);
  }, [a.id, newest]);
  // 처음 열면 맨 아래(가장 새 소식)로, 새 말이 생기면 다시 맨 아래로
  useEffect(() => {
    if (first.data && scrolled.current !== a.id) {
      scrolled.current = a.id;
      scrollToEnd(bottom.current);
    }
  }, [first.data, a.id]);
  useEffect(() => {
    if (pending !== null || sent.length) scrollToEnd(bottom.current, true);
  }, [pending, sent.length]);
  const more = async () => {
    setBusy(true);
    setMsg('');
    try {
      const p = await api<Page>(`/api/ants/${a.id}/feed?limit=30&before=${encodeURIComponent(next)}`);
      setOlder({ id: a.id, items: [...mine.items, ...p.items], next: p.next });
    } catch (e) {
      setMsg(err(e));
    } finally {
      setBusy(false);
    }
  };
  const send = async (text: string): Promise<string | null> => {
    setPending(text);
    try {
      const r = await post<{ user: FeedItem; reply: FeedItem; left: number }>(`/api/ants/${a.id}/chat`, { text });
      setExtra({ id: a.id, items: [...sent, r.user, r.reply] });
      setLeft(r.left);
      setPending(null);
      return null;
    } catch (e) {
      setPending(null);
      return e instanceof Error ? e.message : String(e);
    }
  };
  if (!first.data) return <p className="sub">{first.error ? `불러오지 못했습니다: ${first.error}` : '소식을 불러오는 중…'}</p>;
  return (
    <section className="fd-wrap" aria-label={`${a.name} 소식`}>
      {next && (
        <button type="button" className="btn sm fd-more" disabled={busy} onClick={more}>
          {busy ? '불러오는 중…' : '이전 소식 더 보기'}
        </button>
      )}
      {msg && <p className="o-warn">{msg}</p>}
      {merged.length === 0 && pending === null ? (
        <p className="sub fd-empty">아직 소식이 없습니다. 말을 걸어 보거나, 팀에 들어가 토론·판단하면 여기에 쌓입니다.</p>
      ) : (
        <ul className="fd">
          {[...merged].reverse().map((it) => (
            <FeedRow key={it.id} it={it} a={a} />
          ))}
          {pending !== null && (
            <>
              <li className="fd-row me">
                <div className="fd-bubble">{pending}</div>
              </li>
              <li className="fd-row ant" aria-live="polite">
                <AntFace color={a.color} role={a.role} temper={a.temper} face={a.face} size={32} />
                <div className="fd-bubble fd-typing" aria-label={`${a.name}가 쓰는 중`}>
                  <i />
                  <i />
                  <i />
                </div>
              </li>
            </>
          )}
        </ul>
      )}
      <ChatBar a={a} left={left} busy={pending !== null} onSend={send} />
      <div ref={bottom} />
    </section>
  );
}

function FeedRow({ it, a }: { it: FeedItem; a: Ant }) {
  if (it.kind === 'chat_user')
    return (
      <li className="fd-row me">
        <time className="fd-time">{t16(it.at)}</time>
        <div className="fd-bubble">{it.text}</div>
      </li>
    );
  if (it.kind === 'chat_ant')
    return (
      <li className="fd-row ant">
        <AntFace color={a.color} role={a.role} temper={a.temper} face={a.face} size={32} />
        <div className="fd-col">
          <div className="fd-bubble">{it.text}</div>
          {it.routine && <DraftCard a={a} itemId={it.id} draft={it.routine} done={it.routineDone} />}
          {!it.routine && it.routineDone && <div className="fd-draft done">루틴으로 등록했어요 (루틴 탭에서 고칠 수 있어요)</div>}
        </div>
        <time className="fd-time">{t16(it.at)}</time>
      </li>
    );
  if (it.kind === 'system')
    return (
      <li className="fd-sys">
        {it.text} · {t16(it.at)}
      </li>
    );
  const tag = it.kind === 'say' ? '토론 발언' : it.kind === 'decision' ? '최종 판단' : it.kind === 'review' ? '복기' : `루틴${it.name ? ` · ${it.name}` : ''}`;
  return (
    <li className="fd-card">
      <div className="fd-card-head">
        <span className="fd-tag">{tag}</span>
        {it.account && (
          <span>
            {it.account}
            {it.market ? ` · ${MK[it.market]}` : ''}
          </span>
        )}
        {it.kind === 'review' && it.n !== undefined && (
          <span>
            채점 {it.n}번 · 맞힘 {it.hit}%
          </span>
        )}
        {it.stance && <span>비중 {it.stance}</span>}
        <span className="grow" />
        <time className="fd-time">{t16(it.at)}</time>
      </div>
      <p>{it.text}</p>
      {it.picks && it.picks.length > 0 && (
        <p className="hn-picks">
          {it.picks.map((p, k) => (
            <span key={k}>
              <b className={p.side === 'buy' ? 'up' : 'dn'}>
                {p.side === 'buy' ? '매수' : '매도'} {p.code}
              </b>{' '}
              {p.reason}
            </span>
          ))}
        </p>
      )}
      {it.block && it.block.length > 0 && <p className="dn">반대(매수 금지): {it.block.join(', ')}</p>}
      {it.orders && it.orders.length > 0 && (
        <ul className="hn-orders">
          {it.orders.map((o, k) => (
            <li key={k}>
              <b>{o}</b> <span className={it.results?.[k]?.startsWith('체결') ? 'up' : 'sub'}>{it.results?.[k]}</span>
            </li>
          ))}
        </ul>
      )}
      {it.added?.map((t) => (
        <p key={'a' + t} className="up">
          + {t}
        </p>
      ))}
      {it.removed?.map((t) => (
        <p key={'r' + t} className="dn">
          − {t}
        </p>
      ))}
    </li>
  );
}
