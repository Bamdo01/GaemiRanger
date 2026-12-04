import { useEffect, useState } from 'react';
import { put, usePoll } from './api';
import AntFace from './AntFace';
import { ROLE_NAME, TRUST_NAME, type GEdge, type TeamGraphData } from './company';
import { ErrorBox, Loading } from './ui';

// 팀 연결 그래프 (2026-12-04 사용자: 폰은 게임 대신 그래프로). 개미 = 동그라미, 선 = "이 개미의 의견을 저 개미가 읽는다", 굵기 = 믿음.
// 위에서 아래로 흐른다 (먼저 말하는 개미가 위, 최종 결정자가 맨 아래). 같은 내용을 목록으로도 고칠 수 있다 (그래프를 못 누르는 사람도 쓸 수 있게).
const W = 320;
const ROW = 96;
const R = 26;

type Pos = { x: number; y: number; layer: number };

function layout(g: TeamGraphData): { pos: Record<string, Pos>; H: number } {
  const mgr = new Set(g.nodes.filter((n) => n.role === 'manager').map((n) => n.id));
  const depth: Record<string, number> = {};
  g.nodes.forEach((n) => (depth[n.id] = 0));
  for (let k = 0; k < g.nodes.length; k++) for (const e of g.edges) if (!mgr.has(e.to) && depth[e.to] < depth[e.from] + 1) depth[e.to] = depth[e.from] + 1;
  const top = Math.max(0, ...g.nodes.filter((n) => !mgr.has(n.id)).map((n) => depth[n.id]));
  g.nodes.forEach((n) => mgr.has(n.id) && (depth[n.id] = top + 1));
  const layers: string[][] = [];
  g.order.forEach((id) => {
    const l = depth[id];
    if (l === undefined) return;
    (layers[l] ||= []).push(id);
  });
  const pos: Record<string, Pos> = {};
  // 한 줄에 한 명뿐이면 좌우로 번갈아 놓아 선이 한 줄로 겹치지 않게 한다
  layers.forEach((ids, l) => ids?.forEach((id, i) => (pos[id] = { x: ids.length === 1 ? (l % 2 === 0 ? W * 0.3 : W * 0.7) : (W * (i + 1)) / (ids.length + 1), y: 40 + l * ROW, layer: l })));
  return { pos, H: 40 + Math.max(0, layers.length - 1) * ROW + 52 };
}

export function GraphView({ g, edges, active, picked, onNode, onEdge }: { g: TeamGraphData; edges: GEdge[]; active?: string; picked?: string; onNode?: (id: string) => void; onEdge?: (e: GEdge) => void }) {
  const { pos, H } = layout({ ...g, edges });
  const name = (id: string) => g.nodes.find((n) => n.id === id)?.name ?? '';
  return (
    <div className="tg" style={{ aspectRatio: `${W} / ${H}` }} role="group" aria-label="의견이 넘어가는 길">
      <svg viewBox={`0 0 ${W} ${H}`} className="tg-svg" aria-hidden="true">
        <defs>
          {[1, 2, 3].map((w) => (
            <marker key={w} id={`tg-a${w}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
              <path d="M0 0L10 5L0 10z" className={`tg-ah w${w}`} />
            </marker>
          ))}
        </defs>
        {edges.map((e) => {
          const a = pos[e.from];
          const b = pos[e.to];
          if (!a || !b) return null;
          const k = Math.abs(b.layer - a.layer);
          // 같은 세로줄에서 여러 층을 건너뛰는 선은 바깥으로 휘어 다른 개미를 가리지 않는다
          const bend = k >= 2 && Math.abs(a.x - b.x) < R * 1.5 ? (a.x < W / 2 ? -1 : 1) * (46 + 14 * (k - 2)) : 0;
          const cx = (a.x + b.x) / 2 + bend;
          const cy = (a.y + b.y) / 2;
          const norm = (x: number, y: number): [number, number] => {
            const d = Math.hypot(x, y) || 1;
            return [x / d, y / d];
          };
          const [ux, uy] = norm(cx - a.x, cy - a.y);
          const [vx, vy] = norm(b.x - cx, b.y - cy);
          const sx = a.x + ux * (R + 2);
          const sy = a.y + uy * (R + 2);
          const ex = b.x - vx * (R + 6);
          const ey = b.y - vy * (R + 6);
          const hot = active && (e.from === active || e.to === active);
          const mx = 0.25 * sx + 0.5 * cx + 0.25 * ex;
          const my = 0.25 * sy + 0.5 * cy + 0.25 * ey;
          return (
            <g key={`${e.from}-${e.to}`}>
              <path d={`M${sx} ${sy} Q${cx} ${cy} ${ex} ${ey}`} fill="none" className={`tg-edge w${e.w}${hot ? ' hot' : ''}`} markerEnd={`url(#tg-a${e.w})`} />
              {onEdge && (
                <g className="tg-hit" onClick={() => onEdge(e)} role="button" aria-label={`${name(e.from)}에서 ${name(e.to)}로, ${TRUST_NAME[e.w]}. 누르면 바뀝니다`}>
                  <circle cx={mx} cy={my} r="14" />
                  <text x={mx} y={my + 4} textAnchor="middle">
                    {e.w === 1 ? '낮' : e.w === 3 ? '높' : '중'}
                  </text>
                </g>
              )}
            </g>
          );
        })}
      </svg>
      {g.nodes.map((n) => {
        const p = pos[n.id];
        if (!p) return null;
        return (
          <button
            key={n.id}
            type="button"
            className={`tg-node${active === n.id ? ' on' : ''}${picked === n.id ? ' picked' : ''}`}
            style={{ left: `${(p.x / W) * 100}%`, top: `${(p.y / H) * 100}%` }}
            onClick={() => onNode?.(n.id)}
            disabled={!onNode}
            aria-label={`${n.name}, ${ROLE_NAME[n.role] ?? n.role}`}
          >
            <AntFace color={n.color} role={n.role} temper={n.temper} face={n.face} size={44} />
            <span>{n.name}</span>
          </button>
        );
      })}
    </div>
  );
}

const err = (e: unknown) => `안 됨: ${e instanceof Error ? e.message : String(e)}`;

/** 팀 방의 '연결' 탭: 그래프 + 목록 + (모의 팀이면) 고치기 */
export function GraphTab({ tid, live }: { tid: string; live: boolean }) {
  const key = live ? 'live' : tid;
  const [v, setV] = useState(0);
  const d = usePoll<TeamGraphData>(`/api/teams/${key}/graph?v=${v}`, 60_000);
  const [draft, setDraft] = useState<GEdge[] | null>(null);
  const [picked, setPicked] = useState('');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const sig = JSON.stringify(d.data?.edges ?? null);
  useEffect(() => setDraft(null), [sig, key]); // 60초마다 새로 받아도 내용이 같으면 고치던 것을 지우지 않는다
  if (!d.data) return d.error ? <ErrorBox msg={d.error} /> : <Loading rows={4} label="연결을 불러오는 중" />;
  const g = d.data;
  const edges = draft ?? g.edges;
  const dirty = draft !== null;
  const can = g.editable;
  const name = (id: string) => g.nodes.find((n) => n.id === id)?.name ?? '?';
  const isMgr = (id: string) => g.nodes.find((n) => n.id === id)?.role === 'manager';
  const set = (e: GEdge[]) => {
    setDraft(e);
    setMsg('');
  };
  const add = (f: string, t: string) => {
    if (!f || !t || f === t) return setMsg('보내는 개미와 받는 개미를 다르게 골라 주세요');
    if (isMgr(f)) return setMsg('최종 결정자는 마지막에 판단하므로 넘길 수 없습니다');
    if (edges.some((e) => e.from === f && e.to === t)) return setMsg('이미 있는 연결입니다');
    set([...edges, { from: f, to: t, w: 2 }]);
  };
  const onNode = (id: string) => {
    if (!can) return;
    if (!picked) return setPicked(id);
    if (picked === id) return setPicked('');
    add(picked, id);
    setPicked('');
  };
  const cycle = (e: GEdge) => {
    const next = e.w === 2 ? 3 : e.w === 3 ? 1 : 0;
    set(next ? edges.map((x) => (x.from === e.from && x.to === e.to ? { ...x, w: next as 1 | 3 } : x)) : edges.filter((x) => !(x.from === e.from && x.to === e.to)));
  };
  const save = async (body: { edges: GEdge[] | null }) => {
    setBusy(true);
    try {
      await put(`/api/teams/${tid}/graph`, body);
      setMsg(body.edges === null ? '기본 연결로 되돌렸습니다' : '저장했습니다. 다음 회의부터 적용됩니다');
      setDraft(null);
      setV((n) => n + 1);
    } catch (e) {
      setMsg(err(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="co-graph" aria-label="팀 연결">
      <p className="sub">화살표 = 의견을 넘김 · 굵을수록 믿음 높음 · 선이 없으면 혼자 판단 (매수 반대와 한도는 그대로)</p>
      {g.note && <p className="sub">{g.note}</p>}
      <GraphView g={g} edges={edges} picked={picked} onNode={can ? onNode : undefined} onEdge={can ? cycle : undefined} />
      {can && <p className="sub">개미 둘을 차례로 누르면 연결 · 선 가운데 단추로 믿음 변경·삭제</p>}
      <ul className="tg-list">
        {edges.length === 0 && <li className="sub">연결이 없습니다. 모두 혼자 판단하고, 결정자는 모두의 의견을 읽습니다.</li>}
        {edges.map((e) => (
          <li key={`${e.from}-${e.to}`}>
            <span>
              {name(e.from)} → {name(e.to)}
            </span>
            {can ? (
              <>
                <select className="dd" value={e.w} aria-label="믿음" onChange={(ev) => set(edges.map((x) => (x.from === e.from && x.to === e.to ? { ...x, w: Number(ev.target.value) as 1 | 2 | 3 } : x)))}>
                  {[1, 2, 3].map((w) => (
                    <option key={w} value={w}>
                      {TRUST_NAME[w]}
                    </option>
                  ))}
                </select>
                <button type="button" className="btn sm" onClick={() => set(edges.filter((x) => !(x.from === e.from && x.to === e.to)))}>
                  지우기
                </button>
              </>
            ) : (
              <small>{TRUST_NAME[e.w]}</small>
            )}
          </li>
        ))}
      </ul>
      {can && (
        <>
          <div className="tg-add">
            <select className="dd" value={from} aria-label="보내는 개미" onChange={(e) => setFrom(e.target.value)}>
              <option value="">보내는 개미</option>
              {g.nodes.filter((n) => n.role !== 'manager').map((n) => (
                <option key={n.id} value={n.id}>
                  {n.name}
                </option>
              ))}
            </select>
            <span>→</span>
            <select className="dd" value={to} aria-label="받는 개미" onChange={(e) => setTo(e.target.value)}>
              <option value="">받는 개미</option>
              {g.nodes.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.name}
                </option>
              ))}
            </select>
            <button type="button" className="btn sm" onClick={() => add(from, to)}>
              추가
            </button>
          </div>
          <div className="tg-bar">
            <button type="button" className="btn pri" disabled={!dirty || busy} onClick={() => save({ edges })}>
              {busy ? '저장 중…' : '저장'}
            </button>
            <button type="button" className="btn" disabled={busy || (!dirty && !g.custom)} onClick={() => (dirty ? setDraft(null) : save({ edges: null }))}>
              {dirty ? '되돌리기' : '기본 연결로'}
            </button>
          </div>
        </>
      )}
      {msg && <p className={msg.startsWith('안 됨') || msg.includes('없') || msg.includes('이미') || msg.includes('넘길') || msg.includes('다르게') ? 'o-warn' : 'o-ok'} role="status">{msg}</p>}
    </section>
  );
}
