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
import { ago, KIND_PREFIX, seenAt, type FeedKind } from './antsUtil';

// 개미 (2026-12-01): 그록봇처럼 개미 목록 → 개미마다 방.
// 2026-12-03: 위쪽 탭은 [조직 | 사원]. 조직 = 부서(실전·모의)와 팀과 대기 사원 (OrgView), 사원 = 개미 목록과 개미 방. 팀 하나는 /ants/team/:id (TeamRoom)
/** 주소 /ants 와 /ants/:id. 휴대폰은 목록 → 방으로 넘어가고, PC 는 왼쪽 목록 + 오른쪽 방을 같이 보여 준다 */
export function AntsRoute() {
  const { id = '' } = useParams();
  const mobile = useIsMobile();
  return mobile && id ? <AntRoom /> : <AntsPage selected={id} />;
}

export default function AntsPage({ selected = '' }: { selected?: string }) {
  const mobile = useIsMobile();
  const h = useHarness();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get('tab') === 'people' ? 'people' : 'org';
  usePageTitle(tab === 'people' ? '사원' : '조직');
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
  if (sp.get('tab') === 'accounts') return <Navigate to={sp.get('a') ? `/ants/team/${encodeURIComponent(sp.get('a')!)}?tab=account` : '/ants'} replace />;
  const setTab = (t: 'org' | 'people') => {
    const n = new URLSearchParams(sp);
    if (t === 'org') n.delete('tab');
    else n.set('tab', t);
    setSp(n, { replace: true });
  };
  const active = x.ants.filter((a) => a.status === 'active').length;
  const sel = x.ants.find((a) => a.id === selected) ?? [...x.ants].filter((a) => a.status === 'active').sort(byRecent)[0];
  return (
    <div className="assets harness ants-page">
      <div className="seg al-tabs" role="group" aria-label="개미 화면 고르기">
        <button type="button" aria-pressed={tab === 'org'} onClick={() => setTab('org')}>
          조직 · 팀 {x.accounts.length}
        </button>
        <button type="button" aria-pressed={tab === 'people'} onClick={() => setTab('people')}>
          사원 {active}
        </button>
      </div>
      {tab === 'org' ? (
        <OrgView x={x} reload={h.reload} />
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
  const open = (id: string) => nav(`/ants/${id}`);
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
        <ul className="al-list">
          {active.map((a) => (
            <AntRow key={a.id} a={a} role={roleName(a)} selected={a.id === selected} onOpen={() => open(a.id)} />
          ))}
        </ul>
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
