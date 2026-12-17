import { usePoll } from './api';

// Claude 5시간·주간 한도 (2026-12-03). 서버가 claude -p 의 답마다 읽어 둔 값. 숫자만 보여 준다.
// 이 한도는 이 앱만 쓰는 게 아니라 같은 구독을 쓰는 모든 작업(내 Claude Code 포함)의 합이다.
type Win = {
  key: string;
  name: string;
  pct: number | null;
  status: string;
  level: number;
  resetsAt: string;
  leftSec: number | null;
  pace: number | null;
  calls: { n: number; by: Record<string, number> } | null;
};
type Limits = { at: number; windows: Win[]; pausePct: number; paused: boolean };

const dur = (sec: number) => {
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return d ? `${d}일${h ? ` ${h}시간` : ''}` : h ? `${h}시간${m ? ` ${m}분` : ''}` : `${m}분`;
};

export default function AiLimitCard() {
  const q = usePoll<Limits>('/api/ai/limits', 60_000);
  const d = q.data;
  if (!d) return null;
  const rows = d.windows.filter((w) => w.pct !== null || w.status === 'rejected');
  return (
    <section className="card lim" aria-labelledby="h-lim">
      <div className="card-head">
        <h2 id="h-lim">Claude 한도</h2>
        {d.paused && <span className="co-chip bad">자동매매만 남기고 쉬는 중</span>}
      </div>
      {rows.length === 0 ? (
        <p className="sub">아직 읽은 값이 없습니다</p>
      ) : (
        <ul className="lim-list">
          {rows.map((w) => (
            <li key={w.key}>
              <div className="lim-top">
                <b>{w.name}</b>
                <span className={`lim-pct l${w.level}`}>{w.pct === null ? '막힘' : `${w.pct}%`}</span>
                <span className="grow" />
                {w.leftSec !== null && <small className="sub">{dur(w.leftSec)} 뒤 초기화</small>}
              </div>
              <div className={`lim-bar l${w.level}`} role="progressbar" aria-label={`${w.name} 한도 사용률`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={w.pct ?? 100}>
                <i style={{ width: `${Math.min(100, w.pct ?? 100)}%` }} />
              </div>
              <div className="lim-sub">
                {w.pace !== null && w.pace >= 100 && <span className="warn-text">지금 속도면 약 {w.pace}%</span>}
                {w.calls && w.calls.n > 0 && (
                  <span className="sub">
                    이 앱 {w.calls.n}번 ({Object.entries(w.calls.by)
                      .slice(0, 4)
                      .map(([k, v]) => `${k} ${v}`)
                      .join(' · ')})
                  </span>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
