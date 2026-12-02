import { useState } from 'react';
import { Link } from 'react-router-dom';
import { post, usePoll, useServer } from './api';
import { arrow, changeText, fmt, fmt2, signed, tone } from './lib';
import { LimitsCard, type Hq, type LimitsT } from './HarnessParts';
import type { Ant } from './AntsDex';

// 투자 하네스 (2026-11-25): 계좌 하나를 맡아 굴리는 자동매매 틀. 모의 팀 = 가상 계좌(1천만 원). 진짜 계좌 주문은 하지 않는다.
// 2026-12-03: 화면은 팀 방(TeamRoom.tsx)이 맡는다. 여기에는 서버에서 받는 모양(타입)과 계좌 탭의 부품만 남았다.
type Pos = { key: string; asset: 'kr' | 'us'; code: string; name: string; qty: number; avg: number; price: number; amt: number; pnl: number; pnlPct: number; weight: number };
type Trade = { at: string; side: 'buy' | 'sell'; market: 'kr' | 'us'; code: string; name: string; qty: number; price: number; amount: number; fee: number; tax: number; by: string; reason: string; realized?: number };
type Say = { id: string; color?: number; role: string; persona: string; temper: string; name: string; text: string; stance?: string; picks: { side?: string; code?: string; reason?: string }[]; block: string[] };
type Decision = { at: string; market: 'kr' | 'us'; why: string; view: string; orders: { side?: string; code?: string; amountKrw?: number; qty?: number | string; reason?: string }[]; results: string[]; error: string; debate?: Say[]; block?: string[]; debateAt?: string; manager?: string; limits?: string[]; limitsWhy?: string };
type Member = { id: string; ant?: string; role: string; persona: string; temper: string; name: string; color: number; face?: { acc: string; mood: string } };
type Item = { name: string; desc: string };
type Catalog = { roles: Record<string, Item>; personas: Record<string, Item>; tempers: Record<string, Item>; colors: string[]; fields: { limits: Record<string, number>; tagMax: number; tagLen: number; faceAcc: string[]; faceMood: string[] } };
export type Acct = {
  id: string;
  name: string;
  strategy: 'ai' | 'team';
  team: Member[];
  debate: Record<string, { day: string; at: string; talk: Say[]; block: string[] }>;
  enabled: boolean;
  start: number;
  createdAt: string;
  value: { total: number; cash: number; invest: number; pnl: number; pnlPct: number; rows: Pos[]; fx: number };
  today: { day: string; n: number };
  trades: Trade[];
  decisions: Decision[];
  equity: { day: string; value: number }[];
  lastDecide: Record<string, number>;
  limits: LimitsT;
  limitLog: { at: string; by: string; changes: string[]; why: string }[];
  halted: string;
  agents: string[];
};
type Limits = { maxPosPct: number; maxTradePct: number; maxTradesDay: number; minCashPct: number; stopPct: number; maxOrdersPerDecision: number; decideEveryMin: number };
export type View = { accounts: Acct[]; ants: Ant[]; catalog: Catalog; limits: Limits; hard: Record<string, [number, number]>; haltPct: number; hq: Hq; sessions: { kr: { code: string; label: string }; us: { code: string; label: string } }; ai: boolean; running: string; lastError: string; fees: { kr: number; krTax: number; us: number } };

const MK: Record<string, string> = { kr: '국내', us: '미국' };
const t16 = (iso: string) => `${iso.slice(5, 10).replace('-', '/')} ${iso.slice(11, 16)}`;

/** 개미 화면과 팀 화면이 같이 쓰는 데이터 */
export function useHarness() {
  const { live } = useServer();
  const [v, setV] = useState(0);
  const d = usePoll<View>(live ? `/api/harness?v=${v}` : null, 15_000, true);
  return { live, data: d.data, error: d.error, reload: () => setV((n) => n + 1) };
}

/** 팀 방의 계좌 탭: 요약, 켜기·끄기, 한도, 보유, 매매 내역 (회의는 회의 탭, 팀 구성은 구성 탭) */
export function AccountPanels({ a, x, reload }: { a: Acct; x: View; reload: () => void }) {
  const val = a.value;
  const [busy, setBusy] = useState(false);
  const toggle = async () => {
    setBusy(true);
    try {
      await post(`/api/harness/${a.id}/enabled`, { on: !a.enabled });
    } finally {
      setBusy(false);
      reload();
    }
  };
  const next = (m: 'kr' | 'us') => {
    const s = x.sessions[m];
    if (s.code !== 'regular') return `${MK[m]} ${s.label} · 정규장에만 회의`;
    const last = a.lastDecide[m];
    if (!last) return `${MK[m]} 정규장 · 장 시작 30분 뒤부터 ${a.limits.decideEveryMin}분마다`;
    const mins = Math.max(0, Math.round((last + a.limits.decideEveryMin * 60 - Date.now() / 1000) / 60));
    return `${MK[m]} 정규장 · 다음 판단 약 ${mins}분 뒤`;
  };
  return (
    <div className="co-account">
      <section className="summary" aria-label={`${a.name} 요약`}>
        <div className="sum-item">
          <span className="sum-k">총평가 · 가상</span>
          <b className="sum-v">{fmt(val.total)}원</b>
          <span className="sum-s">
            {a.createdAt.slice(0, 10)} 시작 · {fmt(a.start)}원
          </span>
        </div>
        <div className="sum-item">
          <span className="sum-k">수익 (맡은 돈 대비)</span>
          <b className={`sum-v ${tone(val.pnl)}`}>{signed(val.pnl)}원</b>
          <span className={tone(val.pnlPct)}>{changeText(val.pnlPct)}</span>
        </div>
        <div className="sum-item">
          <span className="sum-k">현금</span>
          <b className="sum-v">{fmt(val.cash)}원</b>
          <span className="sum-s">{((val.cash / (val.total || 1)) * 100).toFixed(1)}%</span>
        </div>
        <div className="sum-item">
          <span className="sum-k">오늘 매매</span>
          <b className="sum-v">
            {a.today.n}/{a.limits.maxTradesDay}번
          </b>
          <span className="sum-s">손절 포함</span>
        </div>
      </section>

      <section className="card" aria-labelledby={`h-ctl-${a.id}`}>
        <div className="card-head">
          <h2 id={`h-ctl-${a.id}`}>자동 회의</h2>
          <span className={`hn-state ${a.enabled ? 'on' : ''}`}>{a.enabled ? '켜짐 · 정해진 시각에 회의' : '꺼짐'}</span>
          <span className="grow" />
          <button type="button" className={`btn sm ${a.enabled ? '' : 'pri'}`} disabled={busy} onClick={toggle}>
            {a.enabled ? '끄기' : '켜기'}
          </button>
        </div>
        <ul className="hn-next">
          <li>{next('kr')}</li>
          <li>{next('us')}</li>
        </ul>
        <p className="sub">지금 회의를 여는 단추는 [회의] 탭 아래에 있습니다. 손절은 꺼 놔도 계속 지킵니다.</p>
        {a.halted && <p className="o-warn">정지됨: {a.halted}. 다시 켜면 지금 값을 새 기준으로 삼습니다.</p>}
        {!x.ai && <p className="o-warn">AI 가 연결돼 있지 않아 회의를 못 합니다 (손절만 동작).</p>}
        {x.lastError && <p className="sub">마지막 오류: {x.lastError}</p>}
      </section>

      <LimitsCard aid={a.id} limits={a.limits} hard={x.hard} haltPct={x.haltPct} log={a.limitLog} reload={reload} />

      <section className="card" aria-labelledby={`h-pos-${a.id}`}>
        <div className="card-head">
          <h2 id={`h-pos-${a.id}`}>보유 {val.rows.length}</h2>
          <span className="sub">환율 {fmt2(val.fx)}원 · 미국 종목은 원화로 환산</span>
        </div>
        {val.rows.length === 0 ? (
          <p className="sub">아직 산 종목이 없습니다. 전부 현금입니다.</p>
        ) : (
          <div className="tbl-wrap">
            <table className="tbl">
              <thead>
                <tr>
                  <th>종목</th>
                  <th className="num">수량</th>
                  <th className="num">평균단가</th>
                  <th className="num">현재가</th>
                  <th className="num">평가금액</th>
                  <th className="num">손익</th>
                  <th className="num">비중</th>
                </tr>
              </thead>
              <tbody>
                {val.rows.map((r) => {
                  const p = (n: number) => (r.asset === 'us' ? `$${fmt2(n)}` : fmt(n));
                  return (
                    <tr key={r.key}>
                      <td>
                        <Link to={`/stock/${r.code}`} className="tname">
                          {r.name} <small>{MK[r.asset]} · {r.code}</small>
                        </Link>
                      </td>
                      <td className="num">{fmt(r.qty)}</td>
                      <td className="num">{p(r.avg)}</td>
                      <td className="num">{p(r.price)}</td>
                      <td className="num">{fmt(r.amt)}</td>
                      <td className="num">
                        <span className={tone(r.pnl)}>
                          {arrow(r.pnl)} {signed(r.pnl)} ({changeText(r.pnlPct).replace(/^[▲▼] /, '')})
                        </span>
                      </td>
                      <td className="num">{r.weight.toFixed(1)}%</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card" aria-labelledby={`h-tr-${a.id}`}>
        <div className="card-head">
          <h2 id={`h-tr-${a.id}`}>매매 내역</h2>
          <span className="sub">가상 체결 · 수수료·세금 반영</span>
        </div>
        {a.trades.length === 0 ? (
          <p className="sub">아직 매매가 없습니다.</p>
        ) : (
          <div className="tbl-wrap">
            <table className="tbl">
              <thead>
                <tr>
                  <th>시각</th>
                  <th>구분</th>
                  <th>종목</th>
                  <th className="num">수량</th>
                  <th className="num">가격</th>
                  <th className="num">금액</th>
                  <th>이유</th>
                </tr>
              </thead>
              <tbody>
                {a.trades.map((t, i) => (
                  <tr key={t.at + i}>
                    <td className="num">{t16(t.at)}</td>
                    <td className={t.side === 'buy' ? 'up' : 'dn'}>
                      {t.side === 'buy' ? '매수' : '매도'}
                      {t.by === 'stop' ? ' (손절)' : ''}
                    </td>
                    <td>
                      {t.name} <small className="sub">{t.code}</small>
                    </td>
                    <td className="num">{fmt(t.qty)}</td>
                    <td className="num">{t.market === 'us' ? `$${fmt2(t.price)}` : fmt(t.price)}</td>
                    <td className="num">
                      {fmt(t.amount)}
                      {t.realized !== undefined && <small className={tone(t.realized)}> ({signed(t.realized)})</small>}
                    </td>
                    <td className="hn-why">{t.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
