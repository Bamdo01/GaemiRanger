import { useState } from 'react';
import { Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import AntFace from './AntFace';
import AntRoom, { AntRoomView } from './AntRoom';
import { useHarness, type View } from './HarnessPage';
import OrgView from './OrgView';
import { usePageTitle } from './ui';
import { useIsMobile } from './hooks';
import { AntCreate } from './AntEdit';
import type { Ant } from './AntsDex';
import { Journal } from './CompanyStatus';
import { ago, KIND_PREFIX, seenAt, type FeedKind } from './antsUtil';

// 개미 (2026-12-01): 그록봇처럼 개미 목록 → 개미마다 방.
// 2026-12-07 리메이크 (사용자: 중구난방, 사원에서 개미를 누르면 조직으로 튐): 위쪽 탭 [팀 | 사원 | 일지].
// 팀 = 결재함·지금·팀 목록 (OrgView), 사원 = 개미 목록과 개미 방 (/ants/people/:id), 일지 = 회사 업무 일지. 팀 하나는 /ants/team/:id (TeamRoom)
type Top = 'team' | 'people' | 'log';
const TOPS: [Top, string][] = [
  ['team', '팀'],
  ['people', '사원'],
  ['log', '일지'],
];

/** 주소 /ants 와 /ants/people/:id. 휴대폰은 목록 → 방으로 넘어가고, PC 는 왼쪽 목록 + 오른쪽 방을 같이 보여 준다 */
export function AntsRoute() {
  const { id = '' } = useParams();
  const mobile = useIsMobile();
  return mobile && id ? <AntRoom /> : <AntsPage selected={id} />;
}

export default function AntsPage({ selected = '' }: { selected?: string }) {
  const mobile = useIsMobile();
  const h = useHarness();
  const [sp] = useSearchParams();
  const nav = useNavigate();
  const q = sp.get('tab');
  // 개미를 골랐으면 언제나 사원 탭 (이전에는 주소에서 탭이 빠져 조직으로 튀었다)
  const tab: Top = selected || q === 'people' ? 'people' : q === 'log' ? 'log' : 'team';
  usePageTitle(TOPS.find(([k]) => k === tab)![1]);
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
  // 옛 주소 (?tab=accounts&a=paper2) 는 그 팀의 방으로
  if (q === 'accounts') return <Navigate to={sp.get('a') ? `/ants/team/${encodeURIComponent(sp.get('a')!)}?tab=perf` : '/ants'} replace />;
  const setTab = (t: Top) => nav(t === 'team' ? '/ants' : `/ants?tab=${t}`, { replace: true });
  const active = x.ants.filter((a) => a.status === 'active').length;
  const sel = x.ants.find((a) => a.id === selected) ?? [...x.ants].filter((a) => a.status === 'active').sort(byRecent)[0];
  const count: Record<Top, string> = { team: String(x.accounts.length), people: String(active), log: '' };
  return (
    <div className="assets harness ants-page">
      <div className="seg al-tabs" role="group" aria-label="개미 화면 고르기">
        {TOPS.map(([k, label]) => (
          <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>
            {label}
            {count[k] && <small> {count[k]}</small>}
          </button>
        ))}
      </div>
      {tab === 'team' ? (
        <OrgView x={x} reload={h.reload} />
      ) : tab === 'log' ? (
        <LogTab x={x} />
      ) : mobile ? (
        <AntList x={x} reload={h.reload} />
      ) : (
        <div className="ants-split">
          <div className="ants-left">
            <AntList x={x} reload={h.reload} selected={sel?.id} />
          </div>
          <div className="ants-right">{sel ? <AntRoomView key={sel.id} x={x} a={sel} reload={h.reload} embedded /> : <p className="sub">왼쪽에서 개미를 골라 주세요.</p>}</div>
        </div>
      )}
    </div>
  );
}

/** 일지 탭: 회사 전체 업무 일지, 팀으로 거를 수 있다 */
function LogTab({ x }: { x: View }) {
  const [tid, setTid] = useState('');
  return (
    <div className="al-log">
      <label className="al-log-pick">
        <select className="in" value={tid} onChange={(e) => setTid(e.target.value)} aria-label="팀 고르기">
          <option value="">모든 팀</option>
          {x.accounts.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </select>
      </label>
      <Journal tid={tid || undefined} />
    </div>
  );
}

/** 최근 소식이 있는 개미부터 */
function byRecent(a: Ant, b: Ant): number {
  const x = a.last?.at ?? '';
  const y = b.last?.at ?? '';
  return x === y ? a.name.localeCompare(b.name, 'ko') : x < y ? 1 : -1;
}

function AntList({ x, reload, selected = '' }: { x: View; reload: () => void; selected?: string }) {
  const roleName = (a: Ant) => x.catalog.roles[a.role]?.name ?? '';
  const nav = useNavigate();
  const [adding, setAdding] = useState(false);
  const [showRest, setShowRest] = useState(false);
  const active = x.ants.filter((a) => a.status === 'active').sort(byRecent);
  const rest = x.ants.filter((a) => a.status === 'rest').sort(byRecent);
  const open = (id: string) => nav(`/ants/people/${id}`);
  // 팀별로 묶는다. 한 개미가 여러 팀에 있으면 팀마다 나온다
  const groups: { key: string; name: string; ants: Ant[] }[] = [
    ...x.accounts.map((t) => ({ key: t.id, name: t.name, ants: active.filter((a) => a.teams.some((m) => m.id === t.id)) })),
    { key: '-', name: '소속 없음', ants: active.filter((a) => a.teams.length === 0) },
  ].filter((g) => g.ants.length > 0);
  return (
    <div className="al">
      <button type="button" className="al-new" onClick={() => setAdding(!adding)} aria-expanded={adding}>
        ＋ 새 개미
      </button>
      {adding && (
        <section className="card" aria-label="새 개미 만들기">
          <AntCreate
            x={x}
            done={(id) => {
              setAdding(false);
              reload();
              if (id) open(id);
            }}
          />
        </section>
      )}
      {active.length === 0 ? (
        <p className="sub al-empty">일하는 개미가 없습니다. 새 개미를 만들어 보세요.</p>
      ) : (
        groups.map((g) => (
          <section key={g.key} className="al-group" aria-label={g.name}>
            <h2 className="al-group-h">
              {g.name} <small>{g.ants.length}</small>
            </h2>
            <ul className="al-list">
              {g.ants.map((a) => (
                <AntRow key={a.id} a={a} role={roleName(a)} selected={a.id === selected} onOpen={() => open(a.id)} />
              ))}
            </ul>
          </section>
        ))
      )}
      {rest.length > 0 && (
        <>
          <button type="button" className="btn sm al-rest" aria-pressed={showRest} onClick={() => setShowRest(!showRest)}>
            휴직 {rest.length}마리 {showRest ? '숨기기' : '보기'}
          </button>
          {showRest && (
            <ul className="al-list rest">
              {rest.map((a) => (
                <AntRow key={a.id} a={a} role={roleName(a)} selected={a.id === selected} onOpen={() => open(a.id)} />
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

function AntRow({ a, role, selected = false, onOpen }: { a: Ant; role: string; selected?: boolean; onOpen: () => void }) {
  const unread = !!a.last && a.last.at > seenAt(a.id);
  const sub = a.tagline || a.job || (a.motto ? `“${a.motto}”` : a.title);
  const meta = [a.status === 'rest' ? '휴직 중' : a.teams.length ? a.teams.map((t) => t.name).join(', ') : '소속 없음', a.stats.n ? `맞힘 ${a.stats.hit!.toFixed(0)}%` : '채점 전'].join(' · ');
  return (
    <li>
      <button type="button" className={`al-row ${selected ? 'sel' : ''}`} aria-current={selected ? 'true' : undefined} onClick={onOpen}>
        <AntFace color={a.color} role={a.role} temper={a.temper} face={a.face} size={48} rest={a.status === 'rest'} />
        <span className="al-main">
          <span className="al-name">
            <span className="al-n">{a.name}</span>
            <small>{role}</small>
          </span>
          <span className="al-line">{sub}</span>
          <span className="al-line al-last">{a.last ? `${KIND_PREFIX[a.last.kind as FeedKind] ?? ''}${a.last.text}` : '아직 소식이 없습니다'}</span>
          <span className="al-line al-meta">{meta}</span>
        </span>
        <span className="al-side">
          {a.last && <time dateTime={a.last.at}>{ago(a.last.at)}</time>}
          {unread && <i className="al-dot" role="img" aria-label="안 읽은 소식" />}
        </span>
      </button>
    </li>
  );
}
