import { useState } from 'react';
import { edgeOf, type Call, type Lesson, type Stats } from './HarnessParts';
import { tone, signPct } from './lib';

// 개미 캐릭터 (2026-11-26): 도감, 만들기·고치기 (직접 또는 AI 로 채우기), 한 마리 보기, 계좌 팀 편집
export type AntSay = { at: string; market: 'kr' | 'us'; account: string; text: string; stance?: string; picks?: { side?: string; code?: string; reason?: string }[]; block?: string[]; orders?: string[]; results?: string[] };
export type Ant = {
  id: string;
  name: string;
  role: string;
  persona: string;
  temper: string;
  motto: string;
  philosophy: string;
  steps?: string;
  /** 읽는 유튜브 채널과 최근 영상 제목 (개발자 스킬만) */
  channel?: { name: string; titles: string[]; error: string } | null;
  color: number;
  tagline: string;
  job: string;
  personality: string;
  voice: string;
  backstory: string;
  likes: string[];
  dislikes: string[];
  risk: number;
  riskSet: boolean;
  face: { acc: string; mood: string };
  last: { at: string; kind: string; text: string } | null;
  chatLeft: number;
  routineN: number;
  nextRoutine: string | null;
  status: 'active' | 'rest';
  by: string;
  createdAt: string;
  reviewedAt?: string;
  title: string;
  lessons: Lesson[];
  log: { at: string; added: string[]; removed: string[]; note: string; hit?: number; n?: number }[];
  stats: Stats;
  teams: { id: string; name: string }[];
  calls: (Call & { account: string })[];
  says: AntSay[];
};
type Item = { name: string; desc: string };
export type AntCatalog = { roles: Record<string, Item>; personas: Record<string, Item>; tempers: Record<string, Item> };

const MK: Record<string, string> = { kr: '국내', us: '미국' };
const KIND: Record<string, string> = { buy: '사자', sell: '팔자', block: '매수 반대', stance: '비중' };
const t16 = (iso: string) => `${iso.slice(5, 10).replace('-', '/')} ${iso.slice(11, 16)}`;
const pct = (n?: number) => signPct(n ?? 0);

/** 개미 한 마리의 성적 (방의 성적 탭): 요약, 교훈, 판단과 결과·발언·복기 */
export function AntStats({ a }: { a: Ant }) {
  const [tab, setTab] = useState<'calls' | 'says' | 'log'>('calls');
  const st = a.stats;
  return (
    <section className="card ag-view" aria-label={`${a.name} 성적`}>
      <div className="summary ag-sum">
        <div className="sum-item">
          <span className="sum-k">채점된 판단</span>
          <b className="sum-v">{st.n ?? 0}번</b>
          <span className="sum-s">하루 뒤부터, 7일 뒤 굳음</span>
        </div>
        <div className="sum-item">
          <span className="sum-k">맞힌 비율</span>
          <b className="sum-v">{st.n ? `${st.hit!.toFixed(0)}%` : '–'}</b>
          <span className="sum-s">판단 방향으로 움직였는지</span>
        </div>
        <div className="sum-item">
          <span className="sum-k">평균 성과</span>
          <b className={`sum-v ${tone(st.avg ?? 0)}`}>{st.n ? pct(st.avg) : '–'}</b>
          <span className="sum-s">{st.best ? `최고 ${st.best.name || st.best.code} ${pct(st.best.edge)}` : '판단 방향 기준'}</span>
        </div>
      </div>
      <h3 className="ag-h">지금 지키는 교훈 {a.lessons.length}개</h3>
      {a.lessons.length === 0 ? (
        <p className="sub">아직 없습니다</p>
      ) : (
        <ol className="ag-lessons">
          {a.lessons.map((l) => (
            <li key={l.text}>
              {l.text} <small className="sub">{t16(l.at)}부터</small>
            </li>
          ))}
        </ol>
      )}
      <div className="seg ag-tabs" role="group" aria-label="볼 기록">
        {(
          [
            ['calls', `판단과 결과 ${a.calls.length}`],
            ['says', `발언 ${a.says.length}`],
            ['log', `복기 ${a.log.length}`],
          ] as const
        ).map(([k, label]) => (
          <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>
            {label}
          </button>
        ))}
      </div>
      {tab === 'calls' &&
        (a.calls.length === 0 ? (
          <p className="sub">아직 채점할 판단이 없습니다.</p>
        ) : (
          <div className="tbl-wrap">
            <table className="tbl">
              <thead>
                <tr>
                  <th>시각</th>
                  <th>계좌</th>
                  <th>판단</th>
                  <th>종목</th>
                  <th className="num">그 뒤</th>
                  <th>결과</th>
                </tr>
              </thead>
              <tbody>
                {a.calls.map((c, i) => {
                  const e = edgeOf(c);
                  return (
                    <tr key={c.at + i}>
                      <td className="num">{t16(c.at)}</td>
                      <td className="sub">{c.account}</td>
                      <td>
                        {MK[c.mkt]} {KIND[c.kind]} {c.stance ?? ''}
                      </td>
                      <td>{c.name || c.code}</td>
                      <td className="num">{c.ret === null ? '–' : <span className={tone(c.ret)}>{pct(c.ret)}</span>}</td>
                      <td>{e === null ? <span className="sub">채점 전</span> : <span className={e > 0 ? 'up' : 'dn'}>{e > 0 ? '맞음' : '틀림'}{c.final ? '' : ' (진행 중)'}</span>}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ))}
      {tab === 'says' &&
        (a.says.length === 0 ? (
          <p className="sub">아직 발언이 없습니다.</p>
        ) : (
          <ul className="hn-log">
            {a.says.map((s, i) => (
              <li key={s.at + i}>
                <div className="hn-log-head">
                  <span className="num">{t16(s.at)}</span>
                  <span className="al-kind">{MK[s.market]}</span>
                  <span className="sub">{s.account}</span>
                  {s.stance && <small className="hn-stance">비중 {s.stance}</small>}
                </div>
                <p>{s.text}</p>
                {s.picks && s.picks.length > 0 && (
                  <p className="hn-picks">
                    {s.picks.map((p, k) => (
                      <span key={k}>
                        <b className={p.side === 'buy' ? 'up' : 'dn'}>{p.side === 'buy' ? '매수' : '매도'} {p.code}</b> {p.reason}
                      </span>
                    ))}
                  </p>
                )}
                {s.block && s.block.length > 0 && <p className="dn">반대: {s.block.join(', ')}</p>}
                {s.orders && s.orders.length > 0 && (
                  <ul className="hn-orders">
                    {s.orders.map((o, k) => (
                      <li key={k}>
                        <b>{o}</b> <span className={s.results?.[k]?.startsWith('체결') ? 'up' : 'sub'}>{s.results?.[k]}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        ))}
      {tab === 'log' &&
        (a.log.length === 0 ? (
          <p className="sub">아직 복기하지 않았습니다.</p>
        ) : (
          <ul className="hn-log">
            {a.log.map((l, i) => (
              <li key={l.at + i}>
                <div className="hn-log-head">
                  <span className="num">{t16(l.at)}</span>
                  {l.n !== undefined && (
                    <span className="sub">
                      채점 {l.n}번 · 맞힘 {l.hit}%
                    </span>
                  )}
                </div>
                {l.note && <p>{l.note}</p>}
                {l.added.map((x) => (
                  <p key={'a' + x} className="up">
                    + {x}
                  </p>
                ))}
                {l.removed.map((x) => (
                  <p key={'r' + x} className="dn">
                    − {x}
                  </p>
                ))}
              </li>
            ))}
          </ul>
        ))}
    </section>
  );
}
