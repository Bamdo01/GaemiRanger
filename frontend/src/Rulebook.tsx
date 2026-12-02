import { Link } from 'react-router-dom';
import { usePoll, useServer } from './api';
import { ErrorBox, Loading } from './ui';
import type { RuleRow, RuleSection, Rulebook as RB } from './company';

// 전체 규칙 (2026-12-03 사용자: 정한 규칙들을 한눈에). 서버가 지금 실제로 쓰는 값을 그대로 모아 준다 (company.rulebook).
// 값마다 누가 정하는지를 붙인다: 내가 정함(비밀번호로 바꿈) / 개미가 정함(범위 안) / 코드가 지킴(바꿀 수 없음)
const WHO: Record<string, string> = { user: '내가 정함', ant: '개미가 정함', code: '코드가 지킴' };
const WHO_HINT: Record<string, string> = { user: '설정에서 내가 바꿉니다 (돈이 걸린 것은 비밀번호)', ant: '정해진 범위 안에서 팀이 스스로 바꿉니다', code: '서버 코드가 강제합니다. 설정으로 못 바꿉니다' };

export default function Rulebook() {
  const { live } = useServer();
  const d = usePoll<RB>(live ? '/api/rulebook' : null, 30_000, true);
  if (!live)
    return (
      <div className="soon">
        <h1>전체 규칙</h1>
        <p>서버에 연결해 로그인하면 지금 적용 중인 규칙을 볼 수 있습니다.</p>
      </div>
    );
  if (!d.data) return d.error ? <ErrorBox msg={d.error} /> : <Loading rows={6} label="규칙을 불러오는 중" />;
  const rb = d.data;
  const jump = (id: string) => document.getElementById(`rb-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  return (
    <div className="rb">
      <section className="rb-chips" aria-label="지금 상태">
        {rb.chips.map((c) => {
          const inner = (
            <>
              <span className="rb-chip-k">
                <i className={`rb-dot ${c.tone}`} aria-hidden="true" />
                {c.k}
              </span>
              <b>{c.v}</b>
            </>
          );
          return c.to ? (
            <Link key={c.k} to={c.to} className="rb-chip">
              {inner}
            </Link>
          ) : (
            <span key={c.k} className="rb-chip">
              {inner}
            </span>
          );
        })}
      </section>

      <nav className="rb-nav" aria-label="규칙 묶음으로 바로 가기">
        {rb.sections.map((s) => (
          <button key={s.id} type="button" onClick={() => jump(s.id)}>
            {s.title}
          </button>
        ))}
      </nav>

      <ul className="rb-legend" aria-label="누가 정하는지">
        {Object.entries(WHO).map(([k, label]) => (
          <li key={k}>
            <span className={`rb-who ${k}`}>{label}</span>
            <small>{WHO_HINT[k]}</small>
          </li>
        ))}
      </ul>

      <div className="rb-grid">
        {rb.sections.map((s) => (
          <Section key={s.id} s={s} />
        ))}
      </div>
      <p className="sub rb-at">서버 기준 {rb.at.slice(5, 16).replace('T', ' ').replace('-', '/')} · 값을 바꾸면 이 화면도 바로 따라옵니다</p>
    </div>
  );
}

function Section({ s }: { s: RuleSection }) {
  return (
    <section className="card rb-sec" id={`rb-${s.id}`} aria-labelledby={`h-rb-${s.id}`}>
      <div className="card-head">
        <h2 id={`h-rb-${s.id}`}>{s.title}</h2>
        {s.to && (
          <Link to={s.to} className="link">
            바꾸러 가기
          </Link>
        )}
      </div>
      <p className="sub rb-sub">{s.sub}</p>
      {s.rows && <Rows rows={s.rows} />}
      {s.groups?.map((g) => (
        <div key={g.name} className="rb-group">
          <h3>{g.name}</h3>
          <Rows rows={g.rows} />
        </div>
      ))}
    </section>
  );
}

function Rows({ rows }: { rows: RuleRow[] }) {
  return (
    <ul className="rb-rows">
      {rows.map((r) => (
        <li key={r.k} className={`rb-row${r.v.length > 26 ? ' long' : ''}`}>
          <span className="rb-k">
            <span>{r.k}</span>
            <span className={`rb-who ${r.who}`}>{WHO[r.who]}</span>
          </span>
          <span className="rb-v">{r.v}</span>
          {(r.note || r.to) && (
            <span className="rb-note">
              {r.note}
              {r.to && (
                <>
                  {' '}
                  <Link to={r.to} className="link">
                    바꾸러 가기
                  </Link>
                </>
              )}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}
