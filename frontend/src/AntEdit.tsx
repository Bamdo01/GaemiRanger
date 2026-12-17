import { useEffect, useId, useState } from 'react';
import { post, put } from './api';
import AntFace, { ANT_COLORS } from './AntFace';
import type { View } from './HarnessPage';
import type { Ant } from './AntsDex';

// 개미 프로필 만들기·고치기 (2026-12-01). 새 개미는 한 화면에 모든 칸, 있는 개미는 칸을 눌러 그 자리에서 고친다.
// 글 칸마다 "AI 로 다시" 로 그 칸만 새로 만들 수 있다 (저장은 사람이 눌러야 함)
const err = (e: unknown) => (e instanceof Error ? e.message : String(e));

type Face = { acc: string; mood: string };
export type Draft = {
  name: string;
  role: string;
  persona: string;
  tagline: string;
  job: string;
  personality: string;
  voice: string;
  motto: string;
  backstory: string;
  likes: string[];
  dislikes: string[];
  risk: number;
  philosophy: string;
  steps: string;
  color: number;
  face: Face;
};
type TextKey = 'name' | 'tagline' | 'job' | 'personality' | 'voice' | 'motto' | 'backstory' | 'philosophy' | 'steps';
type TagKey = 'likes' | 'dislikes';
type TextField = { k: TextKey; label: string; rows: number; ph: string };

const TEXT: TextField[] = [
  { k: 'name', label: '이름', rows: 1, ph: '예: 시황 브리퍼' },
  { k: 'tagline', label: '한 줄 소개', rows: 1, ph: '예: 배당을 먼저 보는 분석가' },
  { k: 'job', label: '맡은 일', rows: 3, ph: '예: 배당을 10년 넘게 늘린 회사를 찾아 오래 들고 간다' },
  { k: 'personality', label: '성격', rows: 4, ph: '예: 느긋하고 말수가 적다. 급등주 이야기가 나오면 한숨부터 쉰다' },
  { k: 'voice', label: '말투', rows: 2, ph: '예: 존댓말, 짧게, 숫자부터' },
  { k: 'motto', label: '말버릇', rows: 1, ph: '예: 싸게 사서 오래 간다' },
  { k: 'backstory', label: '배경 이야기', rows: 4, ph: '예: 작은 배당주 하나로 시작해 20년째 같은 벤치에서 주식 책을 읽는다' },
  { k: 'philosophy', label: '투자 철학', rows: 4, ph: '예: 배당을 10년 넘게 늘린 회사만 산다. 한 번 사면 1년은 팔지 않는다' },
  { k: 'steps', label: '작업 순서', rows: 6, ph: '예: 1. 오늘 많이 움직인 보유 종목을 고른다 2. 뉴스 제목으로 이유를 찾는다 3. 살 후보·팔 후보를 근거와 함께' },
];
const byKey = (k: TextKey) => TEXT.find((f) => f.k === k) as TextField;
const temperOf = (risk: number) => (risk <= 33 ? 'cons' : risk <= 66 ? 'mid' : 'aggr');
const temperName = (risk: number) => (risk <= 33 ? '보수' : risk <= 66 ? '중립' : '공격');

/* ---------- 칸 하나를 고치는 부품 ---------- */
function Top({ label, note, ai }: { label: string; note?: string; ai?: { busy: boolean; run: () => void } | null }) {
  return (
    <div className="ed-top">
      <b>{label}</b>
      {note && <span className="ed-count">{note}</span>}
      <span className="grow" />
      {ai && (
        <button type="button" className="btn sm" disabled={ai.busy} onClick={ai.run}>
          {ai.busy ? '만드는 중…' : 'AI 로 다시'}
        </button>
      )}
    </div>
  );
}

function TextEditor({ f, value, max, onChange, ai }: { f: TextField; value: string; max: number; onChange: (v: string) => void; ai?: { busy: boolean; run: () => void } | null }) {
  const id = useId();
  return (
    <div className="ed">
      <Top label={f.label} note={`${value.length}/${max}`} ai={ai} />
      {f.rows <= 1 ? (
        <input id={id} className="in" value={value} maxLength={max} placeholder={f.ph} aria-label={f.label} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <textarea id={id} className="in" rows={f.rows} value={value} maxLength={max} placeholder={f.ph} aria-label={f.label} onChange={(e) => onChange(e.target.value)} />
      )}
    </div>
  );
}

function TagsEditor({ label, value, onChange, max, len, ai }: { label: string; value: string[]; onChange: (v: string[]) => void; max: number; len: number; ai?: { busy: boolean; run: () => void } | null }) {
  const [text, setText] = useState('');
  const add = () => {
    const next = [...value];
    for (const p of text.split(/[,\n]/).map((s) => s.trim().slice(0, len))) if (p && !next.includes(p) && next.length < max) next.push(p);
    onChange(next);
    setText('');
  };
  return (
    <div className="ed">
      <Top label={label} note={`${value.length}/${max}`} ai={ai} />
      {value.length > 0 && (
        <div className="pf-tags">
          {value.map((t) => (
            <button key={t} type="button" className="pf-tag rm" onClick={() => onChange(value.filter((x) => x !== t))} aria-label={`${t} 빼기`}>
              {t} ×
            </button>
          ))}
        </div>
      )}
      <div className="em-form">
        <input
          className="in"
          value={text}
          maxLength={len * 4}
          placeholder="낱말을 쓰고 추가 (쉼표로 여러 개)"
          aria-label={`${label} 추가`}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ',') {
              e.preventDefault();
              add();
            }
          }}
        />
        <button type="button" className="btn sm" disabled={!text.trim() || value.length >= max} onClick={add}>
          추가
        </button>
      </div>
    </div>
  );
}

function RiskEditor({ value, onChange, ai }: { value: number; onChange: (v: number) => void; ai?: { busy: boolean; run: () => void } | null }) {
  return (
    <div className="ed">
      <Top label="위험 성향" note={`${temperName(value)} · ${value}/100`} ai={ai} />
      <input type="range" className="ed-range" min={0} max={100} step={1} value={value} aria-label="위험 성향" onChange={(e) => onChange(Number(e.target.value))} />
      <div className="pf-risk-ends">
        <span>아주 보수</span>
        <span>아주 공격</span>
      </div>
    </div>
  );
}

function FaceEditor({ color, face, role, risk, onColor, onFace }: { color: number; face: Face; role: string; risk: number; onColor: (c: number) => void; onFace: (f: Face) => void }) {
  return (
    <div className="ed ed-face">
      <div className="ed-face-top">
        <AntFace color={color} role={role} temper={temperOf(risk)} face={face} size={88} />
        <div className="ant-colors" role="radiogroup" aria-label="색">
          {ANT_COLORS.map((c, i) => (
            <button key={c} type="button" role="radio" aria-checked={color === i} aria-label={`색 ${i + 1}`} style={{ background: c }} onClick={() => onColor(i)} />
          ))}
        </div>
      </div>
    </div>
  );
}

/** "AI 로 다시": 칸 하나만 새로 만든다 (초안에만 반영, 저장은 따로) */
function useRegen(hintOf: () => string, draftOf: () => Record<string, unknown>, apply: (patch: Record<string, unknown>) => void, setMsg: (m: string) => void) {
  const [busy, setBusy] = useState('');
  const run = async (field: string) => {
    setBusy(field);
    setMsg('');
    try {
      apply(await post<Record<string, unknown>>('/api/ants/generate', { hint: hintOf(), field, draft: draftOf() }));
    } catch (e) {
      setMsg(`안 됨: ${err(e)}`);
    } finally {
      setBusy('');
    }
  };
  return { busy, run };
}

/* ---------- 새 개미 만들기 (모든 칸을 한 화면에) ---------- */
const EMPTY: Draft = { name: '', role: 'analyst', persona: 'buffett', tagline: '', job: '', personality: '', voice: '', motto: '', backstory: '', likes: [], dislikes: [], risk: 50, philosophy: '', steps: '', color: 0, face: { acc: 'auto', mood: 'auto' } };

export function AntCreate({ x, done }: { x: View; done: (id?: string) => void }) {
  const lim = x.catalog.fields.limits;
  const [d, setD] = useState<Draft>(EMPTY);
  const [hint, setHint] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const set = (patch: Partial<Draft>) => setD((p) => ({ ...p, ...patch }));
  const apply = (r: Record<string, unknown>) => {
    const patch: Record<string, unknown> = {};
    for (const k of Object.keys(EMPTY)) if (k !== 'face' && k in r) patch[k] = r[k]; // 얼굴 꾸미기는 사람이 고른다
    set(patch as Partial<Draft>);
  };
  const regen = useRegen(() => hint || d.tagline || d.name, () => ({ ...d }), apply, setMsg);
  const ai = (field: string) => (x.ai ? { busy: regen.busy === field, run: () => regen.run(field) } : null);
  return (
    <div className="ant-create">
      <FaceEditor color={d.color} face={d.face} role={d.role} risk={d.risk} onColor={(color) => set({ color })} onFace={(face) => set({ face })} />
      {x.ai && (
        <div className="em-form ant-gen">
          <input className="in" value={hint} maxLength={300} placeholder="어떤 스킬? 예: 배당주만 보는 느긋한 분석가" aria-label="AI 에게 줄 스킬 설명" onChange={(e) => setHint(e.target.value)} />
          <button
            type="button"
            className="btn sm"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              setMsg('');
              try {
                apply(await post<Record<string, unknown>>('/api/ants/generate', { hint }));
                setMsg('AI 가 모든 칸을 채웠습니다. 고친 뒤 만들기를 누르세요.');
              } catch (e) {
                setMsg(`안 됨: ${err(e)}`);
              } finally {
                setBusy(false);
              }
            }}
          >
            {busy ? '만드는 중…' : 'AI 로 채우기'}
          </button>
        </div>
      )}
      <TextEditor f={byKey('name')} value={d.name} max={lim.name} onChange={(name) => set({ name })} ai={ai('name')} />
      <div className="ed ed-sel">
        <div className="dr-form">
          <label className="dr-field">
            <span>역할</span>
            <select className="dd" value={d.role} onChange={(e) => set({ role: e.target.value })}>
              {Object.entries(x.catalog.roles).map(([v, it]) => (
                <option key={v} value={v}>
                  {it.name}
                </option>
              ))}
            </select>
          </label>
          <label className="dr-field">
            <span>투자관</span>
            <select className="dd" value={d.persona} onChange={(e) => set({ persona: e.target.value })}>
              {Object.entries(x.catalog.personas).map(([v, it]) => (
                <option key={v} value={v}>
                  {it.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <p className="sub">
          {x.catalog.roles[d.role]?.desc} {x.catalog.personas[d.persona]?.desc}
        </p>
      </div>
      {(['tagline', 'job', 'personality', 'voice', 'motto', 'backstory'] as TextKey[]).map((k) => (
        <TextEditor key={k} f={byKey(k)} value={d[k]} max={lim[k]} onChange={(v) => set({ [k]: v } as Partial<Draft>)} ai={ai(k)} />
      ))}
      <TagsEditor label="좋아하는 것" value={d.likes} onChange={(likes) => set({ likes })} max={x.catalog.fields.tagMax} len={x.catalog.fields.tagLen} ai={ai('likes')} />
      <TagsEditor label="싫어하는 것" value={d.dislikes} onChange={(dislikes) => set({ dislikes })} max={x.catalog.fields.tagMax} len={x.catalog.fields.tagLen} ai={ai('dislikes')} />
      <RiskEditor value={d.risk} onChange={(risk) => set({ risk })} ai={ai('risk')} />
      <TextEditor f={byKey('philosophy')} value={d.philosophy} max={lim.philosophy} onChange={(philosophy) => set({ philosophy })} ai={ai('philosophy')} />
      <TextEditor f={byKey('steps')} value={d.steps} max={lim.steps} onChange={(steps) => set({ steps })} ai={ai('steps')} />
      {msg && <p className={msg.startsWith('안 됨') ? 'o-warn' : 'o-ok'}>{msg}</p>}
      <div className="em-form">
        <button
          type="button"
          className="btn pri"
          onClick={async () => {
            setMsg('');
            try {
              const r = await post<Ant>('/api/ants', d);
              done(r.id);
            } catch (e) {
              setMsg(`안 됨: ${err(e)}`);
            }
          }}
        >
          만들기
        </button>
        <button type="button" className="btn" onClick={() => done()}>
          취소
        </button>
      </div>
    </div>
  );
}

/* ---------- 있는 개미 프로필: 칸을 눌러 그 자리에서 고친다 ---------- */
type Ctx = { a: Ant; x: View; reload: () => void };
const val = (a: Ant, k: string) => (a as unknown as Record<string, unknown>)[k];

function Card({ label, children, onEdit }: { label: string; children: React.ReactNode; onEdit: () => void }) {
  return (
    <button type="button" className="pf-card pf-edit" onClick={onEdit} aria-label={`${label} 고치기`}>
      <div className="pf-k">
        {label}
        <span className="pf-pencil">고치기</span>
      </div>
      {children}
    </button>
  );
}

function SaveRow({ onSave, onCancel, disabled, msg }: { onSave: () => void; onCancel: () => void; disabled?: boolean; msg: string }) {
  return (
    <>
      {msg && <p className={msg.startsWith('안 됨') ? 'o-warn' : 'o-ok'}>{msg}</p>}
      <div className="em-form">
        <button type="button" className="btn pri" disabled={disabled} onClick={onSave}>
          저장
        </button>
        <button type="button" className="btn" onClick={onCancel}>
          취소
        </button>
      </div>
    </>
  );
}

function useSave({ a, reload }: Ctx) {
  const [msg, setMsg] = useState('');
  const save = async (patch: Record<string, unknown>, after: () => void) => {
    setMsg('');
    try {
      await put(`/api/ants/${a.id}`, patch);
      after();
      reload();
    } catch (e) {
      setMsg(`안 됨: ${err(e)}`);
    }
  };
  return { msg, setMsg, save };
}

function TextCard({ f, c }: { f: TextField; c: Ctx }) {
  const cur = String(val(c.a, f.k) ?? '');
  const [edit, setEdit] = useState(false);
  const [v, setV] = useState(cur);
  const { msg, setMsg, save } = useSave(c);
  const regen = useRegen(() => `${c.a.name} ${c.a.tagline}`, () => ({ ...(c.a as unknown as Record<string, unknown>), [f.k]: v }), (r) => typeof r[f.k] === 'string' && setV(r[f.k] as string), setMsg);
  useEffect(() => {
    if (!edit) setV(cur);
  }, [cur, edit]);
  if (!edit)
    return (
      <Card label={f.label} onEdit={() => setEdit(true)}>
        {cur ? <p className="pf-v">{f.k === 'motto' ? `“${cur}”` : cur}</p> : <p className="pf-v pf-empty">비어 있음 · 눌러서 쓰기</p>}
      </Card>
    );
  return (
    <div className="pf-card editing">
      <TextEditor f={f} value={v} max={c.x.catalog.fields.limits[f.k]} onChange={setV} ai={c.x.ai ? { busy: regen.busy === f.k, run: () => regen.run(f.k) } : null} />
      <SaveRow msg={msg} disabled={f.k === 'name' && !v.trim()} onCancel={() => setEdit(false)} onSave={() => save({ [f.k]: v }, () => setEdit(false))} />
    </div>
  );
}

function TagsCard({ k, label, c }: { k: TagKey; label: string; c: Ctx }) {
  const cur = c.a[k];
  const [edit, setEdit] = useState(false);
  const [v, setV] = useState<string[]>(cur);
  const { msg, setMsg, save } = useSave(c);
  const regen = useRegen(() => `${c.a.name} ${c.a.tagline}`, () => ({ ...(c.a as unknown as Record<string, unknown>), [k]: v }), (r) => Array.isArray(r[k]) && setV(r[k] as string[]), setMsg);
  useEffect(() => {
    if (!edit) setV(cur);
  }, [cur.join('|'), edit]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!edit)
    return (
      <Card label={label} onEdit={() => setEdit(true)}>
        {cur.length ? (
          <div className="pf-tags">
            {cur.map((t) => (
              <span key={t} className="pf-tag">
                {t}
              </span>
            ))}
          </div>
        ) : (
          <p className="pf-v pf-empty">비어 있음 · 눌러서 쓰기</p>
        )}
      </Card>
    );
  return (
    <div className="pf-card editing">
      <TagsEditor label={label} value={v} onChange={setV} max={c.x.catalog.fields.tagMax} len={c.x.catalog.fields.tagLen} ai={c.x.ai ? { busy: regen.busy === k, run: () => regen.run(k) } : null} />
      <SaveRow msg={msg} onCancel={() => setEdit(false)} onSave={() => save({ [k]: v }, () => setEdit(false))} />
    </div>
  );
}

function RiskCard({ c }: { c: Ctx }) {
  const cur = c.a.risk;
  const [edit, setEdit] = useState(false);
  const [v, setV] = useState(cur);
  const { msg, setMsg, save } = useSave(c);
  const regen = useRegen(() => `${c.a.name} ${c.a.tagline}`, () => ({ ...(c.a as unknown as Record<string, unknown>), risk: v }), (r) => typeof r.risk === 'number' && setV(r.risk), setMsg);
  useEffect(() => {
    if (!edit) setV(cur);
  }, [cur, edit]);
  if (!edit)
    return (
      <Card label={`위험 성향 · ${temperName(cur)} (${cur}/100)${c.a.riskSet ? '' : ' · 성향에서 따옴'}`} onEdit={() => setEdit(true)}>
        <div className="pf-risk" role="img" aria-label={`위험 성향 ${cur}`}>
          <i style={{ left: `${cur}%` }} />
        </div>
        <div className="pf-risk-ends">
          <span>아주 보수</span>
          <span>아주 공격</span>
        </div>
      </Card>
    );
  return (
    <div className="pf-card editing">
      <RiskEditor value={v} onChange={setV} ai={c.x.ai ? { busy: regen.busy === 'risk', run: () => regen.run('risk') } : null} />
      <SaveRow msg={msg} onCancel={() => setEdit(false)} onSave={() => save({ risk: v }, () => setEdit(false))} />
    </div>
  );
}

function RoleCard({ c }: { c: Ctx }) {
  const { a, x } = c;
  const [edit, setEdit] = useState(false);
  const [role, setRole] = useState(a.role);
  const [persona, setPersona] = useState(a.persona);
  const { msg, save } = useSave(c);
  useEffect(() => {
    if (!edit) {
      setRole(a.role);
      setPersona(a.persona);
    }
  }, [a.role, a.persona, edit]);
  if (!edit)
    return (
      <Card label="역할 · 투자관" onEdit={() => setEdit(true)}>
        <p className="pf-v">{a.title}</p>
        <p className="sub">{x.catalog.roles[a.role]?.desc}</p>
      </Card>
    );
  return (
    <div className="pf-card editing">
      <div className="dr-form">
        <label className="dr-field">
          <span>역할</span>
          <select className="dd" value={role} onChange={(e) => setRole(e.target.value)}>
            {Object.entries(x.catalog.roles).map(([v, it]) => (
              <option key={v} value={v}>
                {it.name}
              </option>
            ))}
          </select>
        </label>
        <label className="dr-field">
          <span>투자관</span>
          <select className="dd" value={persona} onChange={(e) => setPersona(e.target.value)}>
            {Object.entries(x.catalog.personas).map(([v, it]) => (
              <option key={v} value={v}>
                {it.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="sub">{x.catalog.roles[role]?.desc} {x.catalog.personas[persona]?.desc}</p>
      <SaveRow msg={msg} onCancel={() => setEdit(false)} onSave={() => save({ role, persona }, () => setEdit(false))} />
    </div>
  );
}

function FaceCard({ c }: { c: Ctx }) {
  const { a } = c;
  const [color, setColor] = useState(a.color);
  const [face, setFace] = useState<Face>(a.face);
  const { msg, save } = useSave(c);
  useEffect(() => {
    setColor(a.color);
    setFace(a.face);
  }, [a.color, a.face.acc, a.face.mood]); // eslint-disable-line react-hooks/exhaustive-deps
  const changed = color !== a.color || face.acc !== a.face.acc || face.mood !== a.face.mood;
  return (
    <div className="pf-card">
      <div className="pf-k">색</div>
      <FaceEditor color={color} face={face} role={a.role} risk={a.risk} onColor={setColor} onFace={setFace} />
      {changed && <SaveRow msg={msg} onCancel={() => { setColor(a.color); setFace(a.face); }} onSave={() => save({ color, face }, () => undefined)} />}
    </div>
  );
}

export function AntProfile({ a, x, reload }: Ctx) {
  const c: Ctx = { a, x, reload };
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const texts: TextKey[] = ['tagline', 'job', 'personality', 'voice', 'motto', 'backstory', 'philosophy', 'steps'];
  const empty = texts.filter((k) => !val(a, k)).length + (a.likes.length ? 0 : 1) + (a.dislikes.length ? 0 : 1);
  // 빈 칸만 AI 로 채운다. 역할·투자관·위험 성향·이름·색은 건드리지 않는다 (성향이 바뀌면 판단이 달라지므로)
  const fill = async () => {
    setBusy(true);
    setMsg('');
    try {
      const hint = `이미 있는 스킬의 빈 칸만 채운다. 이름 ${a.name}, ${a.title}, 성향 ${x.catalog.tempers[a.temper]?.name}, 말버릇 ${a.motto || '없음'}, 투자 철학 ${a.philosophy || '없음'}. 역할·투자관·성향은 그대로 두고 어울리게.`;
      const d = await post<Record<string, unknown>>('/api/ants/generate', { hint });
      const patch: Record<string, unknown> = {};
      for (const k of texts) if (!val(a, k) && typeof d[k] === 'string' && d[k]) patch[k] = d[k];
      for (const k of ['likes', 'dislikes'] as TagKey[]) if (!a[k].length && Array.isArray(d[k]) && (d[k] as unknown[]).length) patch[k] = d[k];
      if (Object.keys(patch).length === 0) setMsg('AI 가 채울 만한 내용을 주지 않았습니다. 다시 눌러 보세요.');
      else {
        await put(`/api/ants/${a.id}`, patch);
        setMsg(`빈 칸 ${Object.keys(patch).length}개를 채웠습니다. 칸을 눌러 고칠 수 있습니다.`);
        reload();
      }
    } catch (e) {
      setMsg(`안 됨: ${err(e)}`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="pf" aria-label={`${a.name} 프로필`}>
      <div className="pf-top">
        <span className="sub">
          {a.by === '개발자' ? '개발자가 더함' : a.by === '본부' ? '운용 본부가 뽑음' : a.by === '기본' ? '처음부터 있던 스킬' : '내가 만듦'} · {a.createdAt.slice(0, 10)}
        </span>
        <span className="grow" />
        {x.ai && empty > 0 && (
          <button type="button" className="btn sm" disabled={busy} onClick={fill}>
            {busy ? '채우는 중…' : `AI 로 빈 칸 채우기 (${empty})`}
          </button>
        )}
      </div>
      {msg && <p className={msg.startsWith('안 됨') ? 'o-warn' : 'o-ok'}>{msg}</p>}
      <FaceCard c={c} />
      <TextCard f={byKey('name')} c={c} />
      <TextCard f={byKey('tagline')} c={c} />
      <RoleCard c={c} />
      <TextCard f={byKey('job')} c={c} />
      <TextCard f={byKey('personality')} c={c} />
      <TextCard f={byKey('voice')} c={c} />
      <TextCard f={byKey('motto')} c={c} />
      <TextCard f={byKey('backstory')} c={c} />
      <TagsCard k="likes" label="좋아하는 것" c={c} />
      <TagsCard k="dislikes" label="싫어하는 것" c={c} />
      <RiskCard c={c} />
      <TextCard f={byKey('philosophy')} c={c} />
      <TextCard f={byKey('steps')} c={c} />
      {a.channel && (
        <div className="pf-card">
          <div className="pf-k">읽는 채널 · {a.channel.name}</div>
          {a.channel.titles.length ? (
            <ul className="pf-v pf-titles">
              {a.channel.titles.map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>
          ) : (
            <p className="pf-v sub">{a.channel.error ? '영상 제목을 못 가져왔습니다' : '첫 회의 때 가져옵니다'}</p>
          )}
        </div>
      )}
      <div className="pf-card">
        <div className="pf-k">소속 팀</div>
        <p className="pf-v">{a.teams.length ? a.teams.map((t) => t.name).join(', ') : '없음'}</p>
      </div>
    </section>
  );
}
