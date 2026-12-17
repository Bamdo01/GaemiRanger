import { useState } from 'react';
import { post, refreshAll, usePoll } from './api';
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
const err = (e: unknown) => `안 됨: ${e instanceof Error ? e.message : String(e)}`;

/** 계좌에 팀을 연결한다 (2026-12-17 사용자: 계좌에서 팀을 고른다). 국내·미국이 같은 팀을 쓴다.
 * 자동매매가 도는 중에 바꾸면 진짜 돈을 판단하는 팀이 바뀌므로 비밀번호. 연결을 끊는 것은 국내·미국이 모두 꺼져 있어야 한다 */
function TeamPick({ kr, us }: { kr: Auto; us: Auto | null }) {
  const [to, setTo] = useState<string | null>(null);
  const [pw, setPw] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const running = kr.mode === 'live' || us?.mode === 'live';
  const go = async (target: string, password = '') => {
    setBusy(true);
    setMsg('');
    try {
      if (target) await post(`/api/teams/${target}/promote`, { password });
      else await post(`/api/teams/${kr.teamFrom}/demote`, {});
      setTo(null);
      setPw('');
      refreshAll();
    } catch (e) {
      setMsg(err(e));
    } finally {
      setBusy(false);
    }
  };
  const pick = (v: string) => {
    setMsg('');
    if (v === kr.teamFrom) return setTo(null);
    if (v && running) return setTo(v);
    void go(v);
  };
  return (
    <span className="acc-pick">
      <select className="dd" aria-label="연결 팀" value={to ?? kr.teamFrom} disabled={busy} onChange={(e) => pick(e.target.value)}>
        <option value="">연결 안 함</option>
        {kr.teams.map((t) => (
          <option key={t.id} value={t.id}>
            {t.name}
          </option>
        ))}
      </select>
      {to && (
        <form
          className="acc-pw"
          onSubmit={(e) => {
            e.preventDefault();
            void go(to, pw);
          }}
        >
          <input className="in" type="password" autoComplete="current-password" aria-label="비밀번호 (자동매매 중)" placeholder="비밀번호" value={pw} onChange={(e) => setPw(e.target.value)} />
          <button type="submit" className="btn pri sm" disabled={busy || !pw}>
            바꾸기
          </button>
          <button type="button" className="btn sm" disabled={busy} onClick={() => setTo(null)}>
            취소
          </button>
        </form>
      )}
      {msg && <span className="o-warn">{msg}</span>}
    </span>
  );
}

const chip = (a: Auto) => `co-chip ${a.halt ? 'warn' : a.mode === 'live' ? 'bad' : ''}`;

function Row({ acct, open, onOpen }: { acct: Acct; open: boolean; onOpen: () => void }) {
  const kr = usePoll<Auto>(acct.kr, 30_000, true);
  const us = usePoll<Auto>(acct.us, 30_000, true);
  if (!kr.data) return kr.error ? <ErrorBox msg={kr.error} /> : <Loading rows={1} label="계좌를 불러오는 중" />;
  const k = kr.data;
  const pnl = k.last.pnlDay;
  const usPnl = us.data?.last.pnlDay;
  return (
    <>
      <div className={`acc-row${open ? ' on' : ''}`}>
        <b className="acc-name">{acct.name}</b>
        <TeamPick kr={k} us={us.data} />
        <span className={chip(k)}>국내 {state(k)}</span>
        {us.data && <span className={chip(us.data)}>미국 {state(us.data)}</span>}
        <span className="grow" />
        <span className="acc-pnl">
          <small>오늘</small> <b className={tone(pnl)}>{pnl === undefined ? '–' : `${sign(pnl)}${fmt(Math.abs(pnl))}원`}</b>
          {usPnl !== undefined && usPnl !== 0 && <b className={tone(usPnl)}> {`${sign(usPnl)}$${fmt2(Math.abs(usPnl))}`}</b>}
        </span>
        <button type="button" className="btn sm" aria-expanded={open} onClick={onOpen}>
          {open ? '접기' : '자세히'}
        </button>
      </div>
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
