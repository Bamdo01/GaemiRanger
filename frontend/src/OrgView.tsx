import { useState } from 'react';
import { botName } from './HarnessPage';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { post } from './api';
import AntFace from './AntFace';
import type { View } from './HarnessPage';
import { TeamBuilder } from './TeamBuilder';
import { suggestTeam, teamError } from './teamRules';
import { pctText, toneOf, useCompany, type LiveDept, type Member, type TeamCard } from './company';
import { signed } from './lib';
import { ErrorBox, Loading } from './ui';
import { useLiveOnly } from './viewPrefs';

// 조직도 (2026-12-03 사용자: 부서·사원 개념. 사원 = 개미, 개미를 모아 팀, 팀은 가상 돈으로 검증하다 쓸만하면 실전 부서로).
// 실전 부서 = 진짜 돈(실계좌 봇, 한 번에 한 팀) / 모의 부서 = 가상 돈 팀들. 같은 개미가 여러 팀에 들어갈 수 있어 '대기 사원'은 두지 않는다 (2026-12-03 사용자)

/** 개미 얼굴을 겹쳐서 한 줄로 */
export function Faces({ members, size = 34 }: { members: Member[]; size?: number }) {
  return (
    <span className="co-faces" aria-label={`봇 ${members.map((m) => botName(m.name)).join(', ')}`}>
      {members.slice(0, 6).map((m) => (
        <AntFace key={m.id} color={m.color} role={m.role} temper={m.temper} face={m.face} size={size} />
      ))}
    </span>
  );
}

export default function OrgView({ x, reload }: { x: View; reload: () => void }) {
  const c = useCompany();
  const [adding, setAdding] = useState(false);
  const [liveOnly, setLiveOnly] = useLiveOnly();
  const [sp] = useSearchParams();
  const nav = useNavigate();
  if (!c.data) return c.error ? <ErrorBox msg={c.error} onRetry={c.reload} /> : <Loading rows={4} label="조직도를 불러오는 중" />;
  const o = c.data;
  const done = (id?: string) => {
    setAdding(false);
    c.reload();
    reload();
    return id;
  };
  // 옛 봇 링크(?bot=1, ?bot=us: 위쪽 배지·알림·게임)는 실전 팀 방의 '실전' 탭으로
  if (sp.get('bot') && o.live) return <Navigate to={`/ants/team/${o.live.teamFrom}?tab=settings`} replace />;
  const pending = (o.inbox ?? []).find((i) => i.kind === 'order');
  return (
    <div className="co-org">
      {/* 2026-12-07 사용자: 결재함·지금 칸은 필요 없다 → 뺌. 놓치면 취소되는 '확인 기다리는 주문'만 한 줄 띠로 남긴다. 다음 회의는 팀 카드 안에 */}
      {pending && (
        <button type="button" className="co-pending" onClick={() => nav(pending.to)}>
          {pending.text} · 5분 안에 확인하지 않으면 취소됩니다 →
        </button>
      )}
      {/* 2026-12-07 사용자: 실전 부서·모의 부서가 아니라 그냥 팀. 모의·실전은 팀 설정 → 팀 목록 하나, 실전 팀이 맨 위 */}
      <section className="co-dept" aria-labelledby="h-co-teams">
        <header>
          <h2 id="h-co-teams">팀</h2>
          <span className="grow" />
          {o.live && o.teams.some((t) => t.stage === 'paper') && (
            <button type="button" className="btn sm" aria-pressed={!liveOnly} onClick={() => setLiveOnly(!liveOnly)}>
              {liveOnly ? `지켜보기 ${o.teams.filter((t) => t.stage === 'paper').length}개 보기` : '실전만 보기'}
            </button>
          )}
          <button type="button" className={`btn sm${adding ? '' : ' pri'}`} aria-expanded={adding} onClick={() => setAdding(!adding)}>
            {adding ? '닫기' : '＋ 새 팀'}
          </button>
        </header>
        {adding && <NewTeam x={x} done={done} />}
        {o.teams.length === 0 && !adding ? (
          <p className="co-none">팀이 없습니다</p>
        ) : (
          <ul className="co-teams">
            {o.live && (
              <li>
                <LiveCard l={o.live} next={o.teams.find((t) => t.id === o.live!.teamFrom)?.next} />
              </li>
            )}
            {o.teams
              .filter((t) => t.stage === 'paper' && !(liveOnly && o.live))
              .map((t) => (
                <li key={t.id}>
                  <TeamCardView t={t} />
                </li>
              ))}
          </ul>
        )}
      </section>

    </div>
  );
}

/** 팀 카드 (2026-12-07 줄임): 얼굴 · 이름 · 모의/실전 · 숫자 하나 · 마지막 회의 한 줄. 누르면 팀 방 */
function TeamCardView({ t }: { t: TeamCard }) {
  const nav = useNavigate();
  const status = t.halted ? '정지' : t.enabled && t.check.ready ? '검증 통과' : '';
  return (
    <button type="button" className="co-team co-team-slim" onClick={() => nav(`/ants/team/${t.id}`)} aria-label={`${t.name} 팀 방 열기`}>
      <Faces members={t.members} size={30} />
      <span className="co-slim-main">
        <b>{t.name}</b>
        <span className="co-slim-sub">
          <span className="co-chip">{t.enabled ? '지켜보기' : '꺼짐'}</span>
          {status && <span className={`co-chip ${t.check.ready ? 'ok' : 'bad'}`}>{status}</span>}
          <span className="co-slim-last">{t.pending ? '' : t.last ? (t.last.error ? '판단 실패' : t.last.view || '') : '회의 전'}</span>
        </span>
      </span>
      <b className={`co-slim-v ${toneOf(t.pending ? null : t.m.ret)}`}>{t.pending || t.m.ret === null ? '–' : pctText(t.m.ret)}</b>
    </button>
  );
}

function LiveCard({ l }: { l: LiveDept; next?: string }) {
  const nav = useNavigate();
  const tone = l.mode === 'live' ? 'bad' : l.mode === 'watch' ? 'warn' : '';
  return (
    <button type="button" className={`co-team co-team-slim co-live ${l.halt ? 'halted' : ''}`} onClick={() => nav(`/ants/team/${l.teamFrom}`)} aria-label={`${l.teamName} 팀 방 열기`}>
      <Faces members={l.members} size={30} />
      <span className="co-slim-main">
        <b>{l.teamName}</b>
        <span className="co-slim-sub">
          <span className="co-chip bad">실전</span>
          <span className={`co-chip ${tone}`}>국내 {l.halt ? '정지' : l.modeName}</span>
          {l.us && <span className={`co-chip ${l.us.halt || l.us.mode === 'live' ? 'bad' : l.us.mode === 'watch' ? 'warn' : ''}`}>미국 {l.us.halt ? '정지' : l.us.same ? l.us.modeName : '꺼짐'}</span>}
        </span>
      </span>
      <b className={`co-slim-v ${toneOf(l.pnlDay)}`}>{l.pnlDay === null || l.mode === 'off' ? '–' : `${signed(l.pnlDay)}원`}</b>
    </button>
  );
}

/** 새 팀: 개미를 고르고 이름을 정하면 꺼진 채로 만든다. 설정에서 지켜보기를 눌러 금액을 넣으면 돈다 */
function NewTeam({ x, done }: { x: View; done: (id?: string) => string | undefined }) {
  const nav = useNavigate();
  const [name, setName] = useState('');
  const [ids, setIds] = useState<string[]>([]);
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const bad = teamError(ids, (id) => x.ants.find((a) => a.id === id));
  const make = async () => {
    setBusy(true);
    setMsg('');
    try {
      const r = await post<{ id: string }>('/api/harness', { name, ants: ids });
      done();
      nav(`/ants/team/${r.id}?tab=settings`);
    } catch (e) {
      setMsg(`안 됨: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="co-new">
      <label className="dr-field">
        <span>팀 이름</span>
        <input className="in" value={name} maxLength={20} placeholder="팀 이름" onChange={(e) => setName(e.target.value)} />
      </label>
      <div className="co-new-bar">
        <button type="button" className="btn sm" onClick={() => setIds(suggestTeam(x.ants))} disabled={x.ants.length === 0}>
          추천 구성으로 채우기
        </button>
      </div>
      <TeamBuilder ants={x.ants} roles={x.catalog.roles} value={ids} onChange={setIds} edit />
      {ids.length > 0 && bad && <p className="o-warn">{bad}</p>}
      {msg && <p className="o-warn">{msg}</p>}
      <div className="em-form">
        <button type="button" className="btn pri" disabled={!!bad || busy} onClick={make}>
          {busy ? '만드는 중…' : '팀 만들기'}
        </button>
      </div>
    </div>
  );
}
