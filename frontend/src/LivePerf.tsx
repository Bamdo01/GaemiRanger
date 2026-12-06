import { usePoll } from './api';
import type { Auto, DayRow } from './AutoTradeCard';
import { fmt } from './lib';
import { ErrorBox, Loading } from './ui';

// 실전 성적 (2026-12-07 사용자: 실전으로 도는 팀인데 성적에 가상 성적만 나온다. 확실히 나눠야 한다).
// 진짜 돈으로 움직인 봇 기록만 읽는다 (국내 /api/autotrade, 미국 /api/autotrade-us). 가상 계좌 숫자는 여기 섞지 않는다.

const sign = (v: number) => (v > 0 ? '+' : v < 0 ? '-' : '');
const tone = (v: number | null | undefined) => (v === null || v === undefined || v === 0 ? 'flat' : v > 0 ? 'up' : 'dn');

function Market({ a, us }: { a: Auto; us: boolean }) {
  const money = (v: number) => (us ? `${sign(v)}$${Math.abs(v).toFixed(2)}` : `${sign(v)}${fmt(Math.abs(Math.round(v)))}원`);
  const plain = (v: number) => (us ? `$${v.toFixed(2)}` : `${fmt(Math.round(v))}원`);
  const hist: DayRow[] = [...(a.history ?? [])].reverse();
  const sumPnl = (a.history ?? []).reduce((s, h) => s + h.pnl, 0);
  const winRate = a.stats.n ? Math.round((a.stats.win / a.stats.n) * 100) : null;
  return (
    <section className="card co-card lp" aria-label={`${us ? '미국' : '국내'} 실전 성적`}>
      <div className="card-head">
        <h2>
          {us ? '미국' : '국내'} <span className="badge real">진짜 돈</span>
        </h2>
        <span className={`co-chip ${a.mode === 'live' ? 'bad' : a.mode === 'watch' ? 'warn' : ''}`}>{a.modeName}</span>
      </div>
      {a.mode === 'watch' && <p className="sub">지켜보기 중에는 주문을 내지 않습니다. 아래 숫자는 실제 계좌 그대로입니다.</p>}
      <div className="co-tiles">
        <div className="co-tile">
          <span>평가금</span>
          <b>{a.last.equity === undefined ? '–' : plain(a.last.equity)}</b>
        </div>
        <div className="co-tile">
          <span>오늘 손익</span>
          <b className={tone(a.last.pnlDay)}>{a.last.pnlDay === undefined ? '–' : money(a.last.pnlDay)}</b>
        </div>
        <div className="co-tile">
          <span>청산</span>
          <b>{a.stats.n}건</b>
          <small>{winRate === null ? '아직 없음' : `이익 ${a.stats.win}건 · 승률 ${winRate}%`}</small>
        </div>
        <div className="co-tile">
          <span>실현 손익 (근사)</span>
          <b className={tone(a.stats.pnl)}>{money(a.stats.pnl)}</b>
          <small>수수료·세금 근사</small>
        </div>
      </div>
      <h3 className="at-h">
        날마다 <small className="sub">{hist.length ? `${hist.length}일 · 합계 ${money(sumPnl)}` : ''}</small>
      </h3>
      {hist.length === 0 ? (
        <p className="sub">하루가 끝나면 여기에 쌓입니다 (2026-12-07부터 기록).</p>
      ) : (
        <ul className="lp-days">
          {hist.slice(0, 30).map((h) => (
            <li key={h.day}>
              <span>{h.day.slice(5).replace('-', '/')}</span>
              <b className={tone(h.pnl)}>{money(h.pnl)}</b>
              <small>
                청산 {h.closed} · 주문 {h.orders}
                {h.mode !== 'live' ? ` · ${h.mode === 'watch' ? '지켜보기' : '꺼짐'}` : ''}
              </small>
            </li>
          ))}
        </ul>
      )}
      <h3 className="at-h">
        오늘 주문 <small className="sub">{a.orders.length}건</small>
      </h3>
      {a.orders.length === 0 ? (
        <p className="sub">오늘은 주문이 없습니다.</p>
      ) : (
        <ul className="lp-days">
          {[...a.orders].reverse().slice(0, 10).map((o, i) => (
            <li key={i}>
              <span>{o.at.slice(11, 16)}</span>
              <b className={o.side === 'buy' ? 'up' : 'dn'}>
                {o.side === 'buy' ? '매수' : '매도'} {o.name || o.code}
              </b>
              <small>
                {o.qty}주{o.shadow ? ' · 지켜보기 기록' : o.ok ? '' : ' · 거절'}
              </small>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** 팀 방 성적 탭의 '실전' 쪽: 이 팀이 맡은 시장만 */
export default function LivePerf({ tid }: { tid: string }) {
  const kr = usePoll<Auto>('/api/autotrade', 60_000, true);
  const us = usePoll<Auto>('/api/autotrade-us', 60_000, true);
  if (!kr.data && !us.data) return kr.error ? <ErrorBox msg={kr.error} /> : <Loading rows={4} label="실전 성적을 불러오는 중" />;
  const list: [Auto, boolean][] = [];
  if (kr.data && kr.data.teamFrom === tid) list.push([kr.data, false]);
  if (us.data && us.data.teamFrom === tid && (us.data.mode !== 'off' || us.data.stats.n > 0 || (us.data.history ?? []).length > 0)) list.push([us.data, true]);
  if (list.length === 0) return <p className="sub">이 팀이 진짜 돈으로 움직인 기록이 없습니다.</p>;
  return (
    <div className="lp-wrap">
      {list.map(([a, isUs]) => (
        <Market key={isUs ? 'us' : 'kr'} a={a} us={isUs} />
      ))}
    </div>
  );
}
