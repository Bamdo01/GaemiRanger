import { useState } from 'react';
import { botName } from './HarnessPage';
import { useNavigate } from 'react-router-dom';
import { usePoll } from './api';
import AntFace from './AntFace';
import { Journal } from './CompanyStatus';
import { useLiveOnly } from './viewPrefs';
import { fmt, signPct } from './lib';
import { ErrorBox, Loading } from './ui';

// 개미 '오늘' (2026-12-07 사용자: 혁신적으로. 내가 뭘 보고 싶어하는지). 세 가지만:
// 내 진짜 돈이 오늘 벌었나 (맨 위 큰 숫자와 하루 그래프) / 어느 팀이 잘하나 (가상 돈 기준 순위) / 개미들이 방금 뭘 했나

type Face = { id: string; name: string; role: string; temper: string; color: number; face?: { acc?: string; mood?: string } | null };
type Bot = { mode: 'off' | 'watch' | 'live'; modeName: string; halt: string; same: boolean };
type Today = {
  live: { tid: string; name: string; equity: number | null; pnlDay: number | null; pnlPct: number | null; at: string; holding: number; intraday: { t: string; v: number }[]; kr: Bot; us: Bot } | null;
  rank: { tid: string; name: string; live: boolean; enabled: boolean; halted: boolean; ret: number | null; faces: Face[] }[];
  feed: { at: string; kind: string; tid: string; team: string; live: boolean; shadow?: boolean; who: Face | null; text: string; result: { text: string; v: number } | null }[];
};

const tone = (v: number | null | undefined) => (v === null || v === undefined || v === 0 ? 'flat' : v > 0 ? 'up' : 'dn');
const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '-' : ''}${fmt(Math.abs(v))}`;
function when(iso: string): string {
  const d = iso.slice(0, 10);
  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
  const y = new Date(now.getTime() - 86_400_000);
  const yday = `${y.getFullYear()}-${String(y.getMonth() + 1).padStart(2, '0')}-${String(y.getDate()).padStart(2, '0')}`;
  return d === today ? iso.slice(11, 16) : d === yday ? `어제 ${iso.slice(11, 16)}` : `${d.slice(5).replace('-', '/')}`;
}

function Spark({ pts, up }: { pts: { v: number }[]; up: boolean }) {
  if (pts.length < 2) return <div className="td-spark td-spark-empty" />;
  const vs = pts.map((p) => p.v);
  const lo = Math.min(...vs);
  const hi = Math.max(...vs);
  const span = hi - lo || 1;
  const line = vs.map((v, i) => `${((i / (vs.length - 1)) * 300).toFixed(1)},${(52 - ((v - lo) / span) * 46).toFixed(1)}`).join(' ');
  return (
    <svg className={`td-spark ${up ? 'up' : 'dn'}`} viewBox="0 0 300 56" preserveAspectRatio="none" aria-hidden="true">
      <polyline points={line} fill="none" strokeWidth="2" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

function BotChip({ label, b }: { label: string; b: Bot }) {
  const t = b.halt ? 'bad' : !b.same ? '' : b.mode === 'live' ? 'bad' : b.mode === 'watch' ? 'warn' : '';
  return <span className={`co-chip ${t}`}>{label} {b.halt ? '정지' : b.same ? b.modeName : '꺼짐'}</span>;
}

export default function TodayView() {
  const t = usePoll<Today>('/api/company/today', 30_000, true);
  const nav = useNavigate();
  const [all, setAll] = useState(false);
  const [liveOnly, setLiveOnly] = useLiveOnly();
  if (!t.data) return t.error ? <ErrorBox msg={t.error} /> : <Loading rows={5} label="오늘을 불러오는 중" />;
  const { live, rank } = t.data;
  // 실전만 보기: 지켜보기 팀 순위는 감추고, 방금 한 일은 실전 것만
  const hasLive = !!live;
  const only = liveOnly && hasLive;
  const feed = only ? t.data.feed.filter((f) => f.live) : t.data.feed;
  return (
    <div className="td">
      {live ? (
        <button type="button" className="td-hero" onClick={() => nav(`/ants/team/${live.tid}?tab=perf`)} aria-label={`${live.name} 실전 성적 보기`}>
          <span className="td-hero-k">
            <span className="badge real">진짜 돈</span> {live.name}
          </span>
          <b className="td-hero-v">{live.equity === null ? '–' : `${fmt(live.equity)}원`}</b>
          <span className={`td-hero-d ${tone(live.pnlDay)}`}>
            {live.pnlDay === null ? '오늘 기록 전' : `${signed(live.pnlDay)}원${live.pnlPct !== null ? ` (${signPct(live.pnlPct)})` : ''} 오늘`}
          </span>
          <Spark pts={live.intraday} up={(live.pnlDay ?? 0) >= 0} />
          <span className="td-chips">
            <BotChip label="국내" b={live.kr} />
            <BotChip label="미국" b={live.us} />
            <span className="co-chip">보유 {live.holding}종목</span>
          </span>
        </button>
      ) : (
        <div className="td-hero td-hero-none">
          <span className="td-hero-k">진짜 돈</span>
          <b className="td-hero-v">실전 팀 없음</b>
        </div>
      )}

      {!only && (
      <section className="td-sec" aria-labelledby="h-td-rank">
        <h2 id="h-td-rank">
          팀 순위 <small>지켜보기</small>
        </h2>
        <ol className="td-rank">
          {rank.map((r, i) => (
            <li key={r.tid}>
              <button type="button" className={r.live ? 'live' : ''} onClick={() => nav(`/ants/team/${r.tid}`)}>
                <b className="td-no">{i + 1}</b>
                <span className="td-faces" aria-hidden="true">
                  {r.faces.slice(0, 3).map((f) => (
                    <AntFace key={f.id} color={f.color} role={f.role} temper={f.temper} face={f.face} size={26} />
                  ))}
                </span>
                <span className="td-name">
                  {r.name}
                  {r.live ? <small className="dn"> 실전</small> : r.halted ? <small className="dn"> 정지</small> : !r.enabled ? <small> 꺼짐</small> : null}
                </span>
                <b className={tone(r.ret)}>{r.ret === null ? '–' : signPct(r.ret)}</b>
              </button>
            </li>
          ))}
        </ol>
      </section>
      )}

      <section className="td-sec" aria-labelledby="h-td-feed">
        <h2 id="h-td-feed">방금 한 일</h2>
        {feed.length === 0 ? (
          <p className="sub">아직 없습니다</p>
        ) : (
          <ul className="td-feed">
            {feed.map((f, i) => (
              <li key={i}>
                <button type="button" onClick={() => nav(`/ants/team/${f.tid}?tab=${f.kind === 'meeting' ? 'meetings' : 'perf'}`)}>
                  <span className="td-who">{f.who ? <AntFace color={f.who.color} role={f.who.role} temper={f.who.temper} face={f.who.face} size={36} /> : <span className="td-rule" aria-hidden="true">규</span>}</span>
                  <span className="td-body">
                    <span className="td-head">
                      <b>{f.who ? botName(f.who.name) : '규칙'}</b>
                      <small>
                        {when(f.at)} · {f.live ? <span className="dn">{f.shadow ? '주문 멈춤' : '실전'}</span> : f.team}
                      </small>
                    </span>
                    <span className="td-text">{f.text}</span>
                    {f.result && <span className={`td-res ${tone(f.result.v)}`}>{f.result.text}</span>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <button type="button" className="btn sm td-all" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? '전체 기록 닫기' : '전체 기록'}
        </button>
        {all && <Journal liveTid={only ? live!.tid : undefined} />}
      </section>
      {hasLive && (
        <button type="button" className="btn sm td-all" aria-pressed={!liveOnly} onClick={() => setLiveOnly(!liveOnly)}>
          {liveOnly ? '지켜보기 팀도 보기' : '실전만 보기'}
        </button>
      )}
    </div>
  );
}
