import { useState } from 'react';
import { del, post, put, refreshAll, usePoll } from './api';
import type { Ant } from './AntsDex';
import { fmtAt, SOURCE_NAMES, until, WD, WHEN_TYPES, type When } from './antsUtil';

// 개미 루틴 탭 (2026-12-01): 정해진 시간에 이 개미가 글을 쓴다. 글만 쓰고 주문·설정은 못 바꾼다
type Run = { at: string; why: string; ok: boolean; text: string; error: string; ms: number; telegram: string };
type Routine = { id: string; name: string; when: When; task: string; sources: string[]; deliver: { app: boolean; telegram: boolean }; enabled: boolean; lastRun: string | null; nextRun: string | null; text: string; runs: Run[] };
type Resp = { routines: Routine[]; max: number };
type Form = { name: string; when: When; task: string; sources: string[]; telegram: boolean };

const err = (e: unknown) => `안 됨: ${e instanceof Error ? e.message : String(e)}`;
const EMPTY: Form = { name: '', when: { type: 'weekdays', time: '07:30' }, task: '', sources: ['asset', 'market'], telegram: false };

export function AntRoutines({ a }: { a: Ant }) {
  const [v, setV] = useState(0);
  const d = usePoll<Resp>(`/api/ants/${a.id}/routines?v=${v}`, 30_000);
  const [editing, setEditing] = useState<string | null>(null); // 'new' 또는 루틴 id
  const reload = () => {
    setV((n) => n + 1);
    refreshAll();
  };
  if (!d.data) return <p className="sub">{d.error ? `불러오지 못했습니다: ${d.error}` : '루틴을 불러오는 중…'}</p>;
  const { routines, max } = d.data;
  return (
    <section className="rt" aria-label={`${a.name} 루틴`}>
      <div className="rt-top">
        <b>
          루틴 {routines.length}/{max}
        </b>
        <span className="sub">정해진 시간에 이 개미가 글을 써서 소식에 남깁니다</span>
        <span className="grow" />
        <button type="button" className="btn sm pri" disabled={routines.length >= max || editing === 'new'} onClick={() => setEditing('new')}>
          ＋ 루틴 만들기
        </button>
      </div>
      {a.status !== 'active' && <p className="o-warn">휴직 중이라 루틴이 돌지 않습니다. 복귀시키면 다시 돕니다.</p>}
      {editing === 'new' && (
        <section className="card">
          <RoutineForm
            init={EMPTY}
            onCancel={() => setEditing(null)}
            onSave={async (f) => {
              await post(`/api/ants/${a.id}/routines`, { name: f.name, when: f.when, task: f.task, sources: f.sources, deliver: { app: true, telegram: f.telegram } });
              setEditing(null);
              reload();
            }}
          />
        </section>
      )}
      {routines.length === 0 && editing !== 'new' && <p className="sub rt-empty">아직 루틴이 없어요. “매일 아침 8시에 미국장 브리핑해 줘”라고 소식 탭에서 말하거나, 위의 만들기를 눌러 보세요.</p>}
      <ul className="rt-list">
        {routines.map((r) => (
          <li key={r.id}>
            <RoutineCard
              a={a}
              r={r}
              editing={editing === r.id}
              onEdit={() => setEditing(r.id)}
              onCancel={() => setEditing(null)}
              onSave={async (f) => {
                await put(`/api/ants/${a.id}/routines/${r.id}`, { name: f.name, when: f.when, task: f.task, sources: f.sources, deliver: { app: true, telegram: f.telegram } });
                setEditing(null);
                reload();
              }}
              reload={reload}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

function RoutineCard({ a, r, editing, onEdit, onCancel, onSave, reload }: { a: Ant; r: Routine; editing: boolean; onEdit: () => void; onCancel: () => void; onSave: (f: Form) => Promise<void>; reload: () => void }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [open, setOpen] = useState(false);
  const last = r.runs[0];
  const act = async (f: () => Promise<void>) => {
    setBusy(true);
    setMsg('');
    try {
      await f();
    } catch (e) {
      setMsg(err(e));
    } finally {
      setBusy(false);
    }
  };
  if (editing)
    return (
      <div className="card">
        <RoutineForm init={{ name: r.name, when: r.when, task: r.task, sources: r.sources, telegram: r.deliver.telegram }} onCancel={onCancel} onSave={onSave} />
      </div>
    );
  return (
    <div className={`rt-card ${r.enabled ? '' : 'off'}`}>
      <div className="rt-head">
        <div className="rt-title">
          <b>{r.name}</b>
          <span className="sub">
            {r.text}
            {r.deliver.telegram ? ' · 텔레그램도' : ''}
          </span>
        </div>
        <button type="button" role="switch" aria-checked={r.enabled} aria-label={`${r.name} ${r.enabled ? '끄기' : '켜기'}`} className="sw" disabled={busy} onClick={() => act(async () => { await put(`/api/ants/${a.id}/routines/${r.id}`, { enabled: !r.enabled }); reload(); })}>
          <i />
        </button>
      </div>
      <p className="rt-task">{r.task}</p>
      <p className="sub">볼 자료: {r.sources.map((s) => SOURCE_NAMES[s] ?? s).join(', ')}</p>
      <p className="sub">{r.enabled ? (r.nextRun ? `다음 ${fmtAt(r.nextRun)} (${until(r.nextRun)})` : '다음 시각 계산 중') : '꺼져 있어요'}</p>
      {last && (
        <p className={`rt-last ${last.ok ? '' : 'bad'}`}>
          마지막 {fmtAt(last.at)} · {last.ok ? last.text.slice(0, 70) + (last.text.length > 70 ? '…' : '') : last.error}
        </p>
      )}
      {msg && <p className={msg.startsWith('안 됨') ? 'o-warn' : 'o-ok'}>{msg}</p>}
      <div className="em-form">
        <button
          type="button"
          className="btn sm"
          disabled={busy || a.status !== 'active'}
          onClick={() =>
            act(async () => {
              setMsg('쓰는 중입니다… (AI 호출 1번)');
              const o = await post<{ run: Run }>(`/api/ants/${a.id}/routines/${r.id}/run`, {});
              setMsg(o.run.ok ? '소식에 남겼어요. 소식 탭에서 볼 수 있어요.' : `안 됨: ${o.run.error}`);
              reload();
            })
          }
        >
          지금 시험
        </button>
        <button type="button" className="btn sm" disabled={busy} onClick={onEdit}>
          고치기
        </button>
        <button type="button" className="btn sm danger" disabled={busy} onClick={() => act(async () => { if (window.confirm(`루틴 '${r.name}'을 지울까요?`)) { await del(`/api/ants/${a.id}/routines/${r.id}`); reload(); } })}>
          지우기
        </button>
        <span className="grow" />
        {r.runs.length > 0 && (
          <button type="button" className="btn sm" aria-expanded={open} onClick={() => setOpen(!open)}>
            기록 {r.runs.length}
          </button>
        )}
      </div>
      {open && (
        <ul className="rt-runs">
          {r.runs.map((x, i) => (
            <li key={x.at + i} className={x.ok ? '' : 'bad'}>
              <div className="rt-run-head">
                <span className="num">{fmtAt(x.at)}</span>
                <span className="sub">{x.why}</span>
                <span className={x.ok ? 'up' : 'dn'}>{x.ok ? '성공' : '쉼'}</span>
                {x.telegram && <span className="sub">{x.telegram}</span>}
              </div>
              <p>{x.ok ? x.text : x.error}</p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RoutineForm({ init, onSave, onCancel }: { init: Form; onSave: (f: Form) => Promise<void>; onCancel: () => void }) {
  const [f, setF] = useState<Form>(init);
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const w = f.when;
  const setWhen = (p: Partial<When>) => setF({ ...f, when: { ...w, ...p } });
  const toggle = (list: string[], k: string) => (list.includes(k) ? list.filter((x) => x !== k) : [...list, k]);
  const changeType = (type: string) => {
    const base: When = { type };
    if (type === 'every') base.hours = w.hours ?? 6;
    else base.time = w.time ?? '07:30';
    if (type === 'days') base.days = w.days?.length ? w.days : [0];
    setF({ ...f, when: base });
  };
  return (
    <div className="rt-form">
      <label className="dr-field">
        <span>이름 (비우면 자동)</span>
        <input className="in" value={f.name} maxLength={30} placeholder="예: 아침 브리핑" onChange={(e) => setF({ ...f, name: e.target.value })} />
      </label>
      <label className="dr-field">
        <span>언제</span>
        <select className="dd" value={w.type} onChange={(e) => changeType(e.target.value)}>
          {WHEN_TYPES.map(([k, label]) => (
            <option key={k} value={k}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {w.type === 'every' ? (
        <label className="dr-field">
          <span>몇 시간마다 (1~24)</span>
          <input className="in" type="number" min={1} max={24} value={w.hours ?? 6} onChange={(e) => setWhen({ hours: Number(e.target.value) })} />
        </label>
      ) : (
        <label className="dr-field">
          <span>몇 시에 (한국 시간)</span>
          <input className="in" type="time" value={w.time ?? '07:30'} onChange={(e) => setWhen({ time: e.target.value })} />
        </label>
      )}
      {w.type === 'days' && (
        <div className="ed-chips" role="group" aria-label="요일">
          {[...WD].map((c, i) => (
            <button key={c} type="button" aria-pressed={(w.days ?? []).includes(i)} onClick={() => setWhen({ days: toggle((w.days ?? []).map(String), String(i)).map(Number).sort() })}>
              {c}
            </button>
          ))}
        </div>
      )}
      <label className="dr-field">
        <span>시킬 일 ({f.task.length}/300)</span>
        <textarea className="in" rows={3} maxLength={300} value={f.task} placeholder="예: 간밤 미국장과 내 보유 종목을 세 줄로 알려 줘" onChange={(e) => setF({ ...f, task: e.target.value })} />
      </label>
      <div className="ed-chips" role="group" aria-label="볼 자료">
        <span className="ed-chip-k">볼 자료</span>
        {Object.entries(SOURCE_NAMES).map(([k, label]) => (
          <button key={k} type="button" aria-pressed={f.sources.includes(k)} onClick={() => setF({ ...f, sources: toggle(f.sources, k) })}>
            {label}
          </button>
        ))}
      </div>
      <label className="rt-check">
        <input type="checkbox" checked={f.telegram} onChange={(e) => setF({ ...f, telegram: e.target.checked })} /> 텔레그램으로도 보내기 <span className="sub">(밤 23~07시는 소리 없이, 하루 20개까지)</span>
      </label>
      {msg && <p className="o-warn">{msg}</p>}
      <div className="em-form">
        <button
          type="button"
          className="btn pri"
          disabled={busy || !f.task.trim()}
          onClick={async () => {
            setBusy(true);
            setMsg('');
            try {
              await onSave(f);
            } catch (e) {
              setMsg(err(e));
            } finally {
              setBusy(false);
            }
          }}
        >
          저장
        </button>
        <button type="button" className="btn" onClick={onCancel}>
          취소
        </button>
      </div>
    </div>
  );
}
