import { usePoll } from './api';
import AntFace from './AntFace';
import { Journal, OutcomeChip } from './CompanyStatus';
import { MARKET_NAME, ROLE_NAME, stamp, type Meeting, type MeetingPage } from './company';
import { fmt } from './lib';
import { GraphTab } from './TeamGraph';
import { ErrorBox, Loading } from './ui';

// 업무 흐름 (2026-12-04 사용자: 그래프만 봐서는 아무것도 모른다). 한 번의 팀 회의를 단계대로: 누가 무슨 말을 했고, 무엇이 결정돼, 어떻게 됐나.

export function FlowView({ m }: { m: Meeting }) {
  const d = m.decision;
  const outs = (who: string) => (m.outcomes ?? []).filter((o) => o.who === who);
  const orders = d.orders.map((o) => `${o.side === 'buy' ? '매수' : '매도'} ${o.code}`).join(', ');
  return (
    <ol className="fl" aria-label={`${stamp(m.at)} ${MARKET_NAME[m.market]} 회의 흐름`}>
      {m.talk.map((t, i) => (
        <li key={i} className={`fl-step role-${t.role}`}>
          <span className="fl-no">{i + 1}</span>
          <AntFace color={t.color} role={t.role} temper={t.temper} face={t.face} size={40} />
          <div className="fl-body">
            <div className="fl-head">
              <b>{t.name}</b>
              <small>{ROLE_NAME[t.role] ?? t.role}</small>
              {t.stance && <span className="co-pill">비중 {t.stance}</span>}
            </div>
            <p>{t.text || '(말이 없었습니다)'}</p>
            <div className="fl-chips">
              {t.picks.map((p, k) => (
                <span key={k} className={`co-pill ${p.side === 'buy' ? 'up' : 'dn'}`}>
                  {p.side === 'buy' ? '매수 제안' : '매도 제안'} {p.code}
                </span>
              ))}
              {t.block.length > 0 && <span className="co-pill dn">매수 반대 {t.block.join(', ')}</span>}
              {outs(t.who).map((o, k) => (
                <OutcomeChip key={k} o={o} />
              ))}
            </div>
          </div>
        </li>
      ))}
      <li className="fl-step role-manager fl-final">
        <span className="fl-no">{m.talk.length + 1}</span>
        <AntFace color={d.color} role="manager" temper={d.temper} face={d.face} size={40} />
        <div className="fl-body">
          <div className="fl-head">
            <b>{d.name || '결정자'}</b>
            <small>최종 결정</small>
          </div>
          <p>{d.error ? `판단에 실패했습니다: ${d.error}` : d.view || '(판단 글이 없습니다)'}</p>
          {d.boss && (
            <p className="fl-boss">
              사장 한마디: {d.boss.split('\n').slice(-1)[0].replace(/^- \S+ \S+ /, '')}
              <br />→ {d.noteReply || '결정자가 답하지 않았습니다'}
            </p>
          )}
          <div className="fl-chips">
            {d.orders.length === 0 ? (
              <span className="co-pill">주문 없음</span>
            ) : (
              d.orders.map((o, k) => (
                <span key={k} className={`co-pill ${o.result.startsWith('체결') || o.result.startsWith('접수') ? 'ok' : 'dn'}`}>
                  {o.side === 'buy' ? '매수' : '매도'} {o.code} {o.amountKrw ? `${fmt(o.amountKrw)}원` : ''} → {o.result || '기록 없음'}
                </span>
              ))
            )}
            {outs(d.who).map((o, k) => (
              <OutcomeChip key={k} o={o} />
            ))}
          </div>
          {orders && <small className="sub">한도와 위험 반대는 코드가 지킵니다.</small>}
        </div>
      </li>
    </ol>
  );
}

/** 팀 방 '업무' 탭: 가장 최근 팀 회의의 흐름 + (접어 둔) 보고 체계 */
export function FlowTab({ tid, live }: { tid: string; live: boolean }) {
  const key = live ? 'live' : tid;
  const ms = usePoll<MeetingPage>(`/api/teams/${key}/meetings?limit=10`, 30_000, true);
  if (!ms.data) return ms.error ? <ErrorBox msg={ms.error} /> : <Loading rows={4} label="업무 흐름을 불러오는 중" />;
  const m = ms.data.items.find((x) => x.kind === 'full') ?? ms.data.items[0];
  return (
    <section className="co-flowtab" aria-label="업무 흐름">
      {m ? (
        <>
          <p className="sub">
            가장 최근 {m.kind === 'full' ? '팀 회의' : '판단'} · {stamp(m.at)} {MARKET_NAME[m.market]}
            {m.kind !== 'full' ? ' (팀 전체 회의가 아직 없어 이 기록을 보여 드립니다)' : ''}
          </p>
          <FlowView m={m} />
        </>
      ) : (
        <p className="sub">아직 회의가 없습니다. 장이 열리면 판단 주기마다 팀이 모입니다.</p>
      )}
      <details className="co-flow">
        <summary>보고 체계: 누가 누구 의견을 읽나</summary>
        <GraphTab tid={tid} live={live} />
      </details>
      {!live && <Journal tid={tid} />}
    </section>
  );
}
