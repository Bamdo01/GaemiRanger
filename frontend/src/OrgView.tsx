import { useState } from 'react';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { post } from './api';
import AntFace from './AntFace';
import { HqCard } from './HarnessParts';
import type { View } from './HarnessPage';
import { TeamBuilder } from './TeamBuilder';
import { suggestTeam, teamError } from './teamRules';
import { pctText, toneOf, stamp, MARKET_NAME, useCompany, type LiveDept, type Member, type TeamCard } from './company';
import { fmt } from './lib';
import { ErrorBox, Loading, Progress } from './ui';

// 조직도 (2026-12-03 사용자: 부서·사원 개념. 사원 = 개미, 개미를 모아 팀, 팀은 가상 돈으로 검증하다 쓸만하면 실전 부서로).
// 실전 부서 = 진짜 돈(실계좌 봇, 한 번에 한 팀) / 모의 부서 = 가상 돈 팀들. 같은 개미가 여러 팀에 들어갈 수 있어 '대기 사원'은 두지 않는다 (2026-12-03 사용자)

/** 개미 얼굴을 겹쳐서 한 줄로 */
export function Faces({ members, size = 34 }: { members: Member[]; size?: number }) {
  return (
    <span className="co-faces" aria-label={`개미 ${members.map((m) => m.name).join(', ')}`}>
      {members.slice(0, 6).map((m) => (
        <AntFace key={m.id} color={m.color} role={m.role} temper={m.temper} face={m.face} size={size} />
      ))}
    </span>
  );
}

export default function OrgView({ x, reload }: { x: View; reload: () => void }) {
  const c = useCompany();
  const [adding, setAdding] = useState(false);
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
  if (sp.get('bot') && o.live) return <Navigate to={`/ants/team/${o.live.teamFrom}?tab=live`} replace />;
  const pending = (o.inbox ?? []).find((i) => i.kind === 'order');
  return (
    <div className="co-org">
      {/* 2026-12-07 사용자: 결재함·지금 칸은 필요 없다 → 뺌. 놓치면 취소되는 '확인 기다리는 주문'만 한 줄 띠로 남긴다. 다음 회의는 팀 카드 안에 */}
      {pending && (
        <button type="button" className="co-pending" onClick={() => nav(pending.to)}>
          {pending.text} · 5분 안에 확인하지 않으면 취소됩니다 →
        </button>
      )}
      <section className="co-dept live" aria-labelledby="h-co-live">
        <header>
          <h2 id="h-co-live">실전 부서</h2>
        </header>
        {o.live ? <LiveCard l={o.live} next={o.teams.find((t) => t.id === o.live!.teamFrom)?.next} /> : <NoLive teams={o.teams.length} />}
      </section>

      <section className="co-dept" aria-labelledby="h-co-paper">
        <header>
          <h2 id="h-co-paper">모의 부서</h2>
          <span className="grow" />
          <button type="button" className={`btn sm${adding ? '' : ' pri'}`} aria-expanded={adding} onClick={() => setAdding(!adding)}>
            {adding ? '닫기' : '＋ 새 팀'}
          </button>
        </header>
        {adding && <NewTeam x={x} done={done} />}
        {o.teams.filter((t) => t.stage === 'paper').length === 0 && !adding ? (
          <p className="co-none">팀이 없습니다</p>
        ) : (
          <ul className="co-teams">
            {o.teams
              .filter((t) => t.stage === 'paper')
              .map((t) => (
                <li key={t.id}>
                  <TeamCardView t={t} />
                </li>
              ))}
          </ul>
        )}
      </section>

      <details className="co-hq" open={sp.get('hq') === '1'}>
        <summary>운용 본부 · 주간 회의와 돈 옮기기</summary>
        <HqCard hq={o.hq} accounts={x.accounts.map((a) => ({ id: a.id, name: a.name, cash: a.value.cash }))} ai={o.ai} reload={() => { c.reload(); reload(); }} />
      </details>
    </div>
  );
}

function TeamCardView({ t }: { t: TeamCard }) {
  const nav = useNavigate();
  const go = (tab = '') => nav(`/ants/team/${t.id}${tab ? `?tab=${tab}` : ''}`);
  const status = t.halted ? '정지됨' : !t.enabled ? '꺼짐' : t.check.ready ? '검증 통과' : `${t.m.days}일째`;
  return (
    <article className="co-team">
      <button type="button" className="co-team-main" onClick={() => go()} aria-label={`${t.name} 팀 방 열기`}>
        <span className="co-team-top">
          <Faces members={t.members} />
          <span className={`co-ret ${toneOf(t.m.ret)}`}>{t.m.ret === null ? <small>수익률 집계 전</small> : pctText(t.m.ret)}</span>
        </span>
        <b className="co-team-name">{t.name}</b>
        <span className="co-team-meta">
          <span className={`co-chip ${t.check.ready ? 'ok' : t.halted ? 'bad' : ''}`}>{status}</span>
          <span>{t.members.length}마리</span>
          <span>청산 {t.m.sells}건</span>
          {t.m.mdd !== null && <span>낙폭 {t.m.mdd.toFixed(1)}%</span>}
        </span>
        <span className="co-team-check">
          <Progress value={t.check.passed} max={t.check.total} label={`검증 기준 ${t.check.passed}/${t.check.total}`} />
          <small>검증 {t.check.passed}/{t.check.total}</small>
        </span>
        <span className="co-team-last">{t.last ? `${stamp(t.last.at)} ${MARKET_NAME[t.last.market]} 회의: ${t.last.error ? '판단 실패' : t.last.view || '(글 없음)'}` : '아직 회의 전입니다'}</span>
        {t.next && <span className="co-team-next">{t.next}</span>}
      </button>
      <div className="co-team-btns">
        <button type="button" className="btn sm" onClick={() => go('meetings')}>
          회의 보기
        </button>
        <button type="button" className="btn sm" onClick={() => go('perf')}>
          성적 보기
        </button>
      </div>
    </article>
  );
}

function LiveCard({ l, next }: { l: LiveDept; next?: string }) {
  const nav = useNavigate();
  const tone = l.mode === 'live' ? 'bad' : l.mode === 'watch' ? 'warn' : '';
  return (
    <article className={`co-team co-live ${l.halt ? 'halted' : ''}`}>
      <button type="button" className="co-team-main" onClick={() => nav(`/ants/team/${l.teamFrom}?tab=meetings`)} aria-label={`${l.teamName} 팀 방 열기`}>
        <span className="co-team-top">
          <Faces members={l.members} />
          <span className="co-live-chips">
            <span className={`co-chip ${tone}`}>국내 {l.halt ? (l.halt.kind === 'day' ? '오늘 정지' : '정지') : l.modeName}</span>
            {l.us && <span className={`co-chip ${l.us.halt ? 'bad' : l.us.mode === 'live' ? 'bad' : l.us.mode === 'watch' ? 'warn' : ''}`}>미국 {l.us.halt ? '정지' : l.us.same ? l.us.modeName : '맡기기 전'}</span>}
          </span>
        </span>
        <b className="co-team-name">{l.teamName}</b>
        <span className="co-team-meta">
          <span>{l.members.length}마리</span>
          {l.since && <span>{stamp(l.since)}부터</span>}
          {l.mode !== 'off' && l.pnlDay !== null && <span className={toneOf(l.pnlDay)}>오늘 {l.pnlDay > 0 ? '+' : ''}{fmt(l.pnlDay)}원</span>}
          {l.mode !== 'off' && l.equity ? <span>평가 {fmt(l.equity)}원</span> : null}
        </span>
        {l.halt && <span className="co-team-last dn">{l.halt.why}</span>}
        {l.drift && <span className="co-team-last warn-text">구성이 바뀜 · 실전은 보낼 때의 구성</span>}
        {next && <span className="co-team-next">{next}</span>}
      </button>
      <div className="co-team-btns">
        <button type="button" className="btn sm" onClick={() => nav(`/ants/team/${l.teamFrom}?tab=meetings`)}>
          회의 보기
        </button>
        <button type="button" className="btn sm" onClick={() => nav(`/ants/team/${l.teamFrom}?tab=perf`)}>
          성적 보기
        </button>
        <button type="button" className="btn sm" onClick={() => nav(`/ants/team/${l.teamFrom}?tab=live`)}>
          봇 켜고 끄기
        </button>
      </div>
    </article>
  );
}

function NoLive({ teams }: { teams: number }) {
  return (
    <div className="co-nolive">
      <b>비어 있음</b>
      {teams === 0 && <p>먼저 모의 부서에 팀을 만드세요</p>}
    </div>
  );
}

/** 새 팀: 개미를 고르고 이름을 정하면 가상 돈 1천만 원으로 바로 시작 */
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
      nav(`/ants/team/${r.id}?tab=meetings`);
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
          {busy ? '만드는 중…' : '만들고 가상 돈으로 시작'}
        </button>
      </div>
    </div>
  );
}
