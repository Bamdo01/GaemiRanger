import { useState } from 'react';
import { Link } from 'react-router-dom';
import { usePoll, useServer } from './api';
import { ErrorBox, Loading } from './ui';
import type { RuleRow, RuleSection, Rulebook as RB } from './company';

// 전체 규칙 (2026-12-03 사용자: 정한 규칙들을 한눈에). 서버가 지금 실제로 쓰는 값을 그대로 모아 준다 (company.rulebook).
// 값마다 누가 정하는지를 붙인다: 내가 정함(비밀번호로 바꿈) / 개미가 정함(범위 안) / 코드가 지킴(바꿀 수 없음)
const WHO: Record<string, string> = { user: '내가 정함', ant: '스킬이 정함', code: '코드가 지킴' };

export default function Rulebook() {
  const { live } = useServer();
  const d = usePoll<RB>(live ? '/api/rulebook' : null, 30_000, true);
  const [open, setOpen] = useState('');
  if (!live)
    return (
      <div className="soon">
        <h1>전체 규칙</h1>
        <p>서버에 연결해 로그인하면 지금 적용 중인 규칙을 볼 수 있습니다.</p>
      </div>
    );
  if (!d.data) return d.error ? <ErrorBox msg={d.error} /> : <Loading rows={6} label="규칙을 불러오는 중" />;
  const rb = d.data;
  const sec = rb.sections.find((x) => x.id === open) ?? rb.sections[0];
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

      <div className="seg rb-tabs" role="group" aria-label="규칙 묶음">
        {rb.sections.map((x) => (
          <button key={x.id} type="button" aria-pressed={sec?.id === x.id} onClick={() => setOpen(x.id)}>
            {x.title}
          </button>
        ))}
      </div>

      {sec && <Section key={sec.id} s={sec} />}
    </div>
  );
}

function Section({ s }: { s: RuleSection }) {
  return (
    <section className="rb-sec" aria-label={s.title}>
      {s.to && (
        <Link to={s.to} className="rb-edit">
          바꾸기 ›
        </Link>
      )}
      {s.rows && <Tiles rows={s.rows} />}
      {s.groups?.map((g) => (
        <div key={g.name} className="rb-group">
          <h3>{g.name}</h3>
          <Tiles rows={g.rows} />
        </div>
      ))}
    </section>
  );
}

/** 값 하나가 타일 하나: 이름은 작게, 값은 크게. 누가 정하는지는 점 색(내가=노랑, 봇=보라, 코드=초록), 자세한 말은 마우스를 올리면 */
function Tiles({ rows }: { rows: RuleRow[] }) {
  return (
    <ul className="rb-tiles">
      {rows.map((r) => (
        <li key={r.k} className={`rb-tile${r.v.length > 18 ? ' wide' : ''}`} title={[WHO[r.who], r.note].filter(Boolean).join(' · ')}>
          <span className="rb-k">
            <i className={`rb-who-dot ${r.who}`} aria-hidden="true" />
            {r.k}
          </span>
          <b className="rb-v">{r.v}</b>
          {r.to && (
            <Link to={r.to} className="rb-edit sm">
              바꾸기 ›
            </Link>
          )}
        </li>
      ))}
    </ul>
  );
}
