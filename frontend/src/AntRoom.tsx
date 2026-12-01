import { useEffect, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { api, post, usePoll } from './api';
import AntFace from './AntFace';
import { useHarness, type View } from './HarnessPage';
import { AntForm, AntStats, type Ant } from './AntsDex';
import { markSeen, type FeedKind } from './antsUtil';
import Icon from './Icon';

// 개미 한 마리의 방 (2026-12-01): 위에 얼굴·이름, 탭 [소식 | 프로필 | 루틴 | 성적]
type Tab = 'feed' | 'profile' | 'routines' | 'stats';
const TABS: [Tab, string][] = [
  ['feed', '소식'],
  ['profile', '프로필'],
  ['routines', '루틴'],
  ['stats', '성적'],
];
const MK: Record<string, string> = { kr: '국내', us: '미국' };
const t16 = (iso: string) => `${iso.slice(5, 10).replace('-', '/')} ${iso.slice(11, 16)}`;
const err = (e: unknown) => `안 됨: ${e instanceof Error ? e.message : String(e)}`;

export default function AntRoom() {
  const { id = '' } = useParams();
  const [sp, setSp] = useSearchParams();
  const h = useHarness();
  const tab: Tab = TABS.find(([k]) => k === sp.get('tab'))?.[0] ?? 'feed';
  const setTab = (t: Tab) => {
    const n = new URLSearchParams(sp);
    if (t === 'feed') n.delete('tab');
    else n.set('tab', t);
    setSp(n, { replace: true });
  };
  const [msg, setMsg] = useState('');
  if (!h.live)
    return (
      <div className="soon">
        <h1>개미</h1>
        <p>서버에 연결됐을 때 볼 수 있습니다.</p>
      </div>
    );
  if (!h.data)
    return (
      <div className="soon">
        <p>{h.error ? `불러오지 못했습니다: ${h.error}` : '불러오는 중…'}</p>
      </div>
    );
  const x = h.data;
  const a = x.ants.find((g) => g.id === id);
  if (!a)
    return (
      <div className="soon">
        <h1>없는 개미입니다</h1>
        <p>
          <Link className="btn" to="/ants">
            개미 목록으로
          </Link>
        </p>
      </div>
    );
  const status = a.status === 'rest' ? '휴직 중' : a.teams.length ? `근무 중 · ${a.teams.map((t) => t.name).join(', ')}` : '대기 중 · 소속 없음';
  return (
    <div className="ar">
      <header className="ar-head">
        <Link to="/ants" className="ar-back" aria-label="개미 목록으로">
          <Icon name="back" />
        </Link>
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
              h.reload();
            } catch (e) {
              setMsg(err(e));
            }
          }}
        >
          {a.status === 'rest' ? '복귀' : '휴직'}
        </button>
      </header>
      {msg && <p className="o-warn">{msg}</p>}
      <div className="seg ar-tabs" role="group" aria-label="개미 방 탭">
        {TABS.map(([k, label]) => (
          <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>
            {label}
          </button>
        ))}
      </div>
      {tab === 'feed' && <AntFeed a={a} />}
      {tab === 'profile' && <AntProfile a={a} x={x} reload={h.reload} />}
      {tab === 'routines' && (
        <section className="card" aria-label="루틴">
          <h2>루틴</h2>
          <p className="sub">정해진 시간에 이 개미가 알아서 글을 쓰는 기능입니다. 준비 중입니다.</p>
        </section>
      )}
      {tab === 'stats' && <AntStats a={a} />}
    </div>
  );
}

/* ---------- 소식 ---------- */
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
};
type Page = { items: FeedItem[]; next: string };

function AntFeed({ a }: { a: Ant }) {
  const first = usePoll<Page>(`/api/ants/${a.id}/feed?limit=30`, 20_000);
  const [older, setOlder] = useState<{ id: string; items: FeedItem[]; next: string | null }>({ id: a.id, items: [], next: null });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const bottom = useRef<HTMLDivElement>(null);
  const scrolled = useRef('');
  const mine = older.id === a.id ? older : { id: a.id, items: [], next: null };
  const head = first.data?.items ?? [];
  const merged = [...head, ...mine.items.filter((o) => !head.some((h) => h.id === o.id))]; // 새것부터
  const next = mine.next === null ? first.data?.next ?? '' : mine.next;
  const newest = head[0]?.at;
  useEffect(() => {
    if (newest) markSeen(a.id, newest);
  }, [a.id, newest]);
  // 처음 열면 맨 아래(가장 새 소식)로
  useEffect(() => {
    if (first.data && scrolled.current !== a.id) {
      scrolled.current = a.id;
      bottom.current?.scrollIntoView({ block: 'end' });
    }
  }, [first.data, a.id]);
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
  if (!first.data) return <p className="sub">{first.error ? `불러오지 못했습니다: ${first.error}` : '소식을 불러오는 중…'}</p>;
  return (
    <section className="fd-wrap" aria-label={`${a.name} 소식`}>
      {next && (
        <button type="button" className="btn sm fd-more" disabled={busy} onClick={more}>
          {busy ? '불러오는 중…' : '이전 소식 더 보기'}
        </button>
      )}
      {msg && <p className="o-warn">{msg}</p>}
      {merged.length === 0 ? (
        <p className="sub fd-empty">아직 소식이 없습니다. 팀에 들어가 토론하거나 판단하면 여기에 쌓입니다.</p>
      ) : (
        <ul className="fd">
          {[...merged].reverse().map((it) => (
            <FeedRow key={it.id} it={it} a={a} />
          ))}
        </ul>
      )}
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
        <div className="fd-bubble">{it.text}</div>
        <time className="fd-time">{t16(it.at)}</time>
      </li>
    );
  if (it.kind === 'system')
    return (
      <li className="fd-sys">
        {it.text} · {t16(it.at)}
      </li>
    );
  const tag = it.kind === 'say' ? '토론 발언' : it.kind === 'decision' ? '최종 판단' : it.kind === 'review' ? '복기' : '루틴';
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

/* ---------- 프로필 ---------- */
function Field({ k, v }: { k: string; v?: string }) {
  return (
    <div className="pf-card">
      <div className="pf-k">{k}</div>
      {v ? <p className="pf-v">{v}</p> : <p className="pf-v pf-empty">비어 있음</p>}
    </div>
  );
}

function Tags({ k, v }: { k: string; v: string[] }) {
  return (
    <div className="pf-card">
      <div className="pf-k">{k}</div>
      {v.length ? (
        <div className="pf-tags">
          {v.map((t) => (
            <span key={t} className="pf-tag">
              {t}
            </span>
          ))}
        </div>
      ) : (
        <p className="pf-v pf-empty">비어 있음</p>
      )}
    </div>
  );
}

function AntProfile({ a, x, reload }: { a: Ant; x: View; reload: () => void }) {
  const [edit, setEdit] = useState(false);
  const temper = x.catalog.tempers[a.temper]?.name ?? '';
  return (
    <section className="pf" aria-label={`${a.name} 프로필`}>
      <div className="pf-top">
        <span className="sub">
          {a.title} · {a.by === '본부' ? '운용 본부가 뽑음' : a.by === '기본' ? '처음부터 있던 개미' : '내가 만듦'} · {a.createdAt.slice(0, 10)}
        </span>
        <span className="grow" />
        <button type="button" className="btn sm" onClick={() => setEdit(!edit)} aria-expanded={edit}>
          고치기
        </button>
      </div>
      {edit && (
        <section className="card" aria-label="개미 고치기">
          <AntForm
            catalog={x.catalog}
            ai={x.ai}
            ant={a}
            done={() => {
              setEdit(false);
              reload();
            }}
          />
        </section>
      )}
      <Field k="한 줄 소개" v={a.tagline} />
      <Field k="맡은 일" v={a.job} />
      <Field k="성격" v={a.personality} />
      <Field k="말투" v={a.voice} />
      <Field k="말버릇" v={a.motto ? `“${a.motto}”` : ''} />
      <Field k="배경 이야기" v={a.backstory} />
      <Tags k="좋아하는 것" v={a.likes} />
      <Tags k="싫어하는 것" v={a.dislikes} />
      <div className="pf-card">
        <div className="pf-k">
          위험 성향 · {temper} ({a.risk}/100)
        </div>
        <div className="pf-risk" role="img" aria-label={`위험 성향 ${a.risk}`}>
          <i style={{ left: `${a.risk}%` }} />
        </div>
        <div className="pf-risk-ends">
          <span>보수</span>
          <span>공격</span>
        </div>
      </div>
      <Field k="투자 철학" v={a.philosophy} />
      <div className="pf-card">
        <div className="pf-k">소속 팀</div>
        <p className="pf-v">{a.teams.length ? a.teams.map((t) => t.name).join(', ') : '없음'}</p>
      </div>
    </section>
  );
}
