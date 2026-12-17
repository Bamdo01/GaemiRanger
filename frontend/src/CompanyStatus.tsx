import { useState } from 'react';
import { botName } from './HarnessPage';
import { signPct } from './lib';
import { useNavigate } from 'react-router-dom';
import { usePoll } from './api';
import { stamp, type AgendaItem, type InboxItem, type JournalRow, type Outcome } from './company';

// 회사 현황 (2026-12-04 사용자: 화면만 봐도 회사처럼 돌아가는 게 보여야 한다). 서버가 이미 하는 일(일정·정지·검증·기록)을 그대로 보여 준다.

const OUT_KIND: Record<string, string> = { buy: '사자', sell: '팔자', block: '매수 반대', stance: '비중' };

/** 판단 하나의 뒷일: 그 뒤 가격이 어떻게 됐고 맞았는지. 아직 채점 전이면 그렇다고 쓴다 */
export function outcomeText(o: Outcome): string {
  const what = `${OUT_KIND[o.kind] ?? o.kind}${o.stance ? ` ${o.stance}` : ''} ${o.cname || o.code}`;
  return o.ret === null ? `${what} · 채점 전` : `${what} · 그 뒤 ${signPct(o.ret, 1)} ${o.hit ? '맞음' : '틀림'}`;
}

export function OutcomeChip({ o, name = false }: { o: Outcome; name?: boolean }) {
  const cls = o.ret === null ? 'wait' : o.hit ? 'ok' : 'no';
  return <span className={`co-out ${cls}`}>{name && o.name ? `${botName(o.name)} ` : ''}{outcomeText(o)}</span>;
}

export function OutcomeList({ list }: { list?: Outcome[] }) {
  if (!list || list.length === 0) return null;
  const done = list.filter((o) => o.ret !== null);
  return (
    <div className="co-outs">
      <b>그 뒤 성적 {done.length > 0 ? `(${done.filter((o) => o.hit).length}/${done.length} 맞음)` : '(채점 전)'}</b>
      <div>
        {list.map((o, i) => (
          <OutcomeChip key={i} o={o} name />
        ))}
      </div>
    </div>
  );
}

/** 지금 하는 일과 다음 일정 */
export function NowBox({ items }: { items?: AgendaItem[] }) {
  if (!items || items.length === 0) return null;
  return (
    <section className="co-now" aria-label="지금과 다음 일정">
      <h2>지금</h2>
      <ul>
        {items.map((x, i) => (
          <li key={i} className={x.tone}>
            {x.tone === 'now' && <i aria-hidden="true" />}
            {x.text}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** 사장 결재함: 사장이 봐야 할 것만 */
export function InboxBox({ items }: { items?: InboxItem[] }) {
  const nav = useNavigate();
  return (
    <section className="co-inbox" aria-label="사장 결재함">
      <h2>
        결재함 <small>{items?.length ?? 0}</small>
      </h2>
      {!items || items.length === 0 ? (
        <p className="sub">사장이 지금 할 일은 없습니다</p>
      ) : (
        <ul>
          {items.map((x, i) => (
            <li key={i}>
              <button type="button" className={`co-inbox-i ${x.kind}`} onClick={() => nav(x.to)}>
                {x.text}
                <span aria-hidden="true">›</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

const KINDS: [string, string][] = [['all', '전체'], ['meeting', '회의'], ['trade', '매매'], ['report', '보고'], ['review', '복기'], ['hq', '본부'], ['hr', '인사']];
const KIND_NAME: Record<string, string> = Object.fromEntries(KINDS);

/** 업무 일지: 회의·매매·마감 보고·복기·본부 결정·인사를 시간순으로 */
export function Journal({ tid, liveTid }: { tid?: string; liveTid?: string }) {
  const j = usePoll<{ items: JournalRow[] }>('/api/company/journal?limit=120', 30_000, true);
  const [kind, setKind] = useState('all');
  const nav = useNavigate();
  const rows = (j.data?.items ?? []).filter((r) => (kind === 'all' || r.kind === kind) && (!tid || !r.tid || r.tid === tid) && (!liveTid || r.tid === liveTid));
  return (
    <section className="co-journal" aria-label="업무 일지">
      <header>
        <h2>업무 일지</h2>
        <div className="seg" role="group" aria-label="종류">
          {KINDS.map(([k, n]) => (
            <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}>
              {n}
            </button>
          ))}
        </div>
      </header>
      {rows.length === 0 ? (
        <p className="sub">{j.data ? '아직 기록이 없습니다' : '불러오는 중…'}</p>
      ) : (
        <ul>
          {rows.slice(0, 40).map((r, i) => (
            <li key={`${r.at}${i}`} className={`jr-${r.kind}`}>
              <time dateTime={r.at}>{stamp(r.at)}</time>
              <span className="co-chip">{KIND_NAME[r.kind] ?? r.kind}</span>
              {r.detail ? (
                <details>
                  <summary>
                    {r.team && <b>{r.team} </b>}
                    {r.text}
                  </summary>
                  <pre>{r.detail}</pre>
                </details>
              ) : r.tid ? (
                <button type="button" className="jr-link" onClick={() => nav(`/ants/team/${r.tid}?tab=${r.kind === 'meeting' ? 'meetings' : 'perf'}`)}>
                  {r.team && <b>{r.team} </b>}
                  {r.text}
                </button>
              ) : (
                <span>
                  {r.team && <b>{r.team} </b>}
                  {r.text}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
