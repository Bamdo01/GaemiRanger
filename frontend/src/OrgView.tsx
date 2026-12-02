import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { post } from './api';
import AntFace from './AntFace';
import AutoTradeCard from './AutoTradeCard';
import { HqCard } from './HarnessParts';
import type { View } from './HarnessPage';
import { TeamBuilder } from './TeamBuilder';
import { suggestTeam, teamError } from './teamRules';
import { pctText, toneOf, stamp, MARKET_NAME, useCompany, type Company, type LiveDept, type Member, type TeamCard } from './company';
import { fmt } from './lib';
import { ErrorBox, Loading, Progress } from './ui';

// 조직도 (2026-12-03 사용자: 부서·사원 개념. 사원 = 개미, 개미를 모아 팀, 팀은 가상 돈으로 검증하다 쓸만하면 실전 부서로).
// 실전 부서 = 진짜 돈(실계좌 봇, 한 번에 한 팀) / 모의 부서 = 가상 돈 팀들 / 대기 사원 = 팀이 없는 개미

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
  if (!c.data) return c.error ? <ErrorBox msg={c.error} onRetry={c.reload} /> : <Loading rows={4} label="조직도를 불러오는 중" />;
  const o = c.data;
  const ants = (ids: string[]) => ids.map((id) => x.ants.find((a) => a.id === id)).filter((a): a is NonNullable<typeof a> => !!a);
  const bench = ants(o.bench);
  const resting = ants(o.resting);
  const done = (id?: string) => {
    setAdding(false);
    c.reload();
    reload();
    return id;
  };
  return (
    <div className="co-org">
      <Summary o={o} />
      <div className="co-cols">
        <div className="co-main">
          <section className="co-dept live" aria-labelledby="h-co-live">
            <header>
              <h2 id="h-co-live">실전 부서</h2>
              <span className="sub">진짜 돈 · 한 번에 한 팀 · 한도는 내가 정함</span>
            </header>
            {o.live ? <LiveCard l={o.live} /> : <NoLive teams={o.teams.length} />}
            <details className="co-bot" open={sp.get('bot') === '1'} key={sp.get('bot') ?? ''}>
              <summary>실계좌 봇 설정 · 한도 · 켜고 끄기</summary>
              <AutoTradeCard />
            </details>
          </section>

          <section className="co-dept" aria-labelledby="h-co-paper">
            <header>
              <h2 id="h-co-paper">모의 부서</h2>
              <span className="sub">가상 돈 1천만 원으로 검증 중 · 진짜 돈이 아님</span>
              <span className="grow" />
              <button type="button" className={`btn sm${adding ? '' : ' pri'}`} aria-expanded={adding} onClick={() => setAdding(!adding)}>
                {adding ? '닫기' : '＋ 새 팀'}
              </button>
            </header>
            {adding && <NewTeam x={x} done={done} />}
            {o.teams.filter((t) => t.stage === 'paper').length === 0 && !adding ? (
              <p className="co-none">모의 부서에 팀이 없습니다. 개미를 모아 새 팀을 만들면 가상 돈으로 바로 시작합니다.</p>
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
        </div>

        <aside className="co-side">
          <section className="co-dept" aria-labelledby="h-co-bench">
            <header>
              <h2 id="h-co-bench">대기 사원</h2>
              <span className="sub">팀이 없는 개미 {bench.length}마리</span>
            </header>
            {bench.length === 0 ? (
              <p className="co-none">모든 개미가 팀에 있습니다.</p>
            ) : (
              <ul className="co-bench">
                {bench.map((a) => (
                  <li key={a.id}>
                    <Link to={`/ants/${a.id}`} className="co-ant">
                      <AntFace color={a.color} role={a.role} temper={a.temper} face={a.face} size={40} />
                      <span>
                        <b>{a.name}</b>
                        <small>{x.catalog.roles[a.role]?.name ?? a.role}</small>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            {resting.length > 0 && (
              <p className="sub co-rest">
                휴직 {resting.length}마리: {resting.map((a) => a.name).join(', ')}
              </p>
            )}
            <Link to="/ants?tab=people" className="btn sm co-all">
              사원 전체 보기
            </Link>
          </section>
          <HqCard hq={o.hq} accounts={x.accounts.map((a) => ({ id: a.id, name: a.name, cash: a.value.cash }))} ai={o.ai} reload={() => { c.reload(); reload(); }} />
        </aside>
      </div>
    </div>
  );
}

function Summary({ o }: { o: Company }) {
  const paper = o.teams.filter((t) => t.stage === 'paper').length;
  const ready = o.teams.filter((t) => t.stage === 'paper' && t.check.ready).length;
  const bot = o.botMode === 'live' ? '자동' : o.botMode === 'watch' ? '지켜보기' : '꺼짐';
  return (
    <section className="co-sum" aria-label="회사 요약">
      <div>
        <span>사원</span>
        <b>{o.ants - o.resting.length}마리</b>
        {o.resting.length > 0 && <small className="sub">휴직 {o.resting.length}</small>}
      </div>
      <div>
        <span>모의 팀</span>
        <b>{paper}개</b>
        {ready > 0 && <small className="up">검증 통과 {ready}</small>}
      </div>
      <div>
        <span>실전 부서</span>
        <b>{o.live ? o.live.teamName : '비어 있음'}</b>
      </div>
      <div className={o.botMode === 'live' ? 'hot' : ''}>
        <span>실계좌 봇</span>
        <b>{bot}</b>
        {o.live?.halt && <small className="dn">정지</small>}
      </div>
    </section>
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
      </button>
      <div className="co-team-btns">
        <button type="button" className="btn sm" onClick={() => go('meetings')}>
          회의 보기
        </button>
        <button type="button" className="btn sm" onClick={() => go('verify')}>
          검증 보기
        </button>
      </div>
    </article>
  );
}

function LiveCard({ l }: { l: LiveDept }) {
  const nav = useNavigate();
  const tone = l.mode === 'live' ? 'bad' : l.mode === 'watch' ? 'warn' : '';
  return (
    <article className={`co-team co-live ${l.halt ? 'halted' : ''}`}>
      <button type="button" className="co-team-main" onClick={() => nav(`/ants/team/${l.teamFrom}?tab=meetings`)} aria-label={`${l.teamName} 팀 방 열기`}>
        <span className="co-team-top">
          <Faces members={l.members} />
          <span className={`co-chip ${tone}`}>{l.halt ? (l.halt.kind === 'day' ? '오늘 정지' : '정지') : l.modeName}</span>
        </span>
        <b className="co-team-name">{l.teamName}</b>
        <span className="co-team-meta">
          <span>{l.members.length}마리</span>
          {l.since && <span>{stamp(l.since)}부터</span>}
          {l.mode !== 'off' && l.pnlDay !== null && <span className={toneOf(l.pnlDay)}>오늘 {l.pnlDay > 0 ? '+' : ''}{fmt(l.pnlDay)}원</span>}
          {l.mode !== 'off' && l.equity ? <span>평가 {fmt(l.equity)}원</span> : null}
        </span>
        {l.halt && <span className="co-team-last dn">{l.halt.why}</span>}
        {l.drift && <span className="co-team-last warn-text">모의 팀의 구성이 바뀌었습니다. 실전에는 보낼 때의 구성이 그대로 적용 중입니다.</span>}
        {l.mode === 'off' && <span className="co-team-last">봇이 꺼져 있어 아직 아무 주문도 하지 않습니다. 아래에서 지켜보기로 먼저 확인하세요.</span>}
      </button>
      <div className="co-team-btns">
        <button type="button" className="btn sm" onClick={() => nav(`/ants/team/${l.teamFrom}?tab=meetings`)}>
          회의 보기
        </button>
        <button type="button" className="btn sm" onClick={() => nav(`/ants/team/${l.teamFrom}?tab=verify`)}>
          검증 보기
        </button>
      </div>
    </article>
  );
}

function NoLive({ teams }: { teams: number }) {
  return (
    <div className="co-nolive">
      <b>실전 부서가 비어 있습니다</b>
      <p>{teams > 0 ? '모의 팀의 검증 탭에서 쓸만하다고 판단되면 [실전 부서로 보내기]를 누르세요. 보낸다고 봇이 켜지지는 않습니다.' : '먼저 모의 부서에 팀을 만드세요.'}</p>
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
        <input className="in" value={name} maxLength={20} placeholder="비우면 자동으로 정합니다" onChange={(e) => setName(e.target.value)} />
      </label>
      <div className="co-new-bar">
        <span className="sub">개미를 골라 팀을 짭니다 · 최종 결정자 한 마리 꼭, 최대 6마리</span>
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
