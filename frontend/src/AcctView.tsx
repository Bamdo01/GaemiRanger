import { useState } from 'react';
import { usePoll } from './api';
import AutoTradeCard, { type Auto } from './AutoTradeCard';
import LivePerf from './LivePerf';
import { fmt, fmt2 } from './lib';
import { ErrorBox, Loading } from './ui';

// 계좌 (2026-12-17 사용자: 팀장·봇 개념 대신 계좌. 계좌에 팀 하나를 연결하면 실전으로 돈다).
// 주문할 수 있는 계좌만 보인다 (내 자산의 장부 계좌는 주문을 못 하니 여기 없다). 지금은 한투 계좌 하나이고
// 국내·미국 자동매매가 같은 계좌를 쓴다. 계좌가 늘면 ACCOUNTS 에 한 줄씩 더한다 (서버 .env 에 키가 있어야 한다)
const ACCOUNTS = [{ id: 'kis', name: '한투 계좌', kr: '/api/autotrade', us: '/api/autotrade-us' }];
type Acct = (typeof ACCOUNTS)[number];

const sign = (v: number) => (v > 0 ? '+' : v < 0 ? '-' : '');
const tone = (v?: number) => (!v ? 'flat' : v > 0 ? 'up' : 'dn');
const state = (a: Auto) => (a.halt ? (a.halt.kind === 'day' ? '오늘 쉼' : '정지') : a.mode === 'live' ? '자동' : '꺼짐');
const chip = (a: Auto) => `co-chip ${a.halt ? 'warn' : a.mode === 'live' ? 'bad' : ''}`;

function Row({ acct, open, onOpen }: { acct: Acct; open: boolean; onOpen: () => void }) {
  const kr = usePoll<Auto>(acct.kr, 30_000, true);
  const us = usePoll<Auto>(acct.us, 30_000, true);
  if (!kr.data) return kr.error ? <ErrorBox msg={kr.error} /> : <Loading rows={1} label="계좌를 불러오는 중" />;
  const k = kr.data;
  const team = k.teams.find((t) => t.id === k.teamFrom)?.name;
  const pnl = k.last.pnlDay;
  const usPnl = us.data?.last.pnlDay;
  return (
    <>
      <button type="button" className={`acc-row${open ? ' on' : ''}`} aria-expanded={open} onClick={onOpen}>
        <b className="acc-name">{acct.name}</b>
        <span className="acc-team">{team ?? '연결된 팀 없음'}</span>
        <span className={chip(k)}>국내 {state(k)}</span>
        {us.data && <span className={chip(us.data)}>미국 {state(us.data)}</span>}
        <span className="grow" />
        <span className="acc-pnl">
          <small>오늘</small> <b className={tone(pnl)}>{pnl === undefined ? '–' : `${sign(pnl)}${fmt(Math.abs(pnl))}원`}</b>
          {usPnl !== undefined && usPnl !== 0 && <b className={tone(usPnl)}> {`${sign(usPnl)}$${fmt2(Math.abs(usPnl))}`}</b>}
        </span>
        <b className="acc-chev" aria-hidden="true">
          {open ? '−' : '+'}
        </b>
      </button>
      {open && (
        <div className="acc-detail">
          <div className="co-livetab">
            <AutoTradeCard />
            <AutoTradeCard market="us" />
          </div>
          {k.teamFrom && <LivePerf tid={k.teamFrom} />}
        </div>
      )}
    </>
  );
}

export default function AcctView() {
  const [open, setOpen] = useState('');
  return (
    <ul className="acc-list">
      {ACCOUNTS.map((a) => (
        <li key={a.id}>
          <Row acct={a} open={open === a.id} onOpen={() => setOpen(open === a.id ? '' : a.id)} />
        </li>
      ))}
    </ul>
  );
}
