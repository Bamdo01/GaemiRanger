import { useEffect, useState } from 'react';
import { put } from './api';
import AntFace from './AntFace';
import type { Ant } from './AntsDex';
import { diffTeam, slotsOf, TEAM_MAX, teamError } from './teamRules';

// 팀 구성 (2026-12-01): 위에 결정자 자리 하나, 아래에 팀원 자리. 빈 자리나 카드의 ＋ 를 누르면 개미 고르기 판이 올라온다.
// 새 계좌 만들기와 계좌 화면의 팀 바꾸기가 같은 부품을 쓴다.
const err = (e: unknown) => `안 됨: ${e instanceof Error ? e.message : String(e)}`;
const hitText = (a: Ant) => (a.stats.n ? `맞힘 ${a.stats.hit!.toFixed(0)}%` : '채점 전');

function Card({ a, roleName, onOpen, onRemove }: { a: Ant; roleName: string; onOpen?: () => void; onRemove?: () => void }) {
  const body = (
    <>
      <AntFace color={a.color} role={a.role} temper={a.temper} face={a.face} size={44} />
      <span className="tb-main">
        <b>{a.name}</b>
        <small>{roleName}</small>
        <small>{hitText(a)}</small>
      </span>
    </>
  );
  return (
    <div className="tb-card">
      {onOpen ? (
        <button type="button" className="tb-open" onClick={onOpen} aria-label={`${a.name} 방으로`}>
          {body}
        </button>
      ) : (
        <div className="tb-open">{body}</div>
      )}
      {onRemove && (
        <button type="button" className="tb-x" onClick={onRemove} aria-label={`${a.name} 빼기`}>
          ×
        </button>
      )}
    </div>
  );
}

function Picker({ title, list, roleName, onPick, onClose }: { title: string; list: Ant[]; roleName: (a: Ant) => string; onPick: (id: string) => void; onClose: () => void }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [onClose]);
  return (
    <div className="tp-back" onClick={onClose}>
      <div className="tp" role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <div className="tp-head">
          <b>{title}</b>
          <button type="button" className="btn sm" autoFocus onClick={onClose}>
            닫기
          </button>
        </div>
        {list.length === 0 ? (
          <p className="sub tp-empty">고를 수 있는 개미가 없어요. 개미 목록에서 새 개미를 만들어 보세요.</p>
        ) : (
          <ul className="tp-list">
            {list.map((a) => (
              <li key={a.id}>
                <button type="button" className="tp-row" onClick={() => onPick(a.id)}>
                  <AntFace color={a.color} role={a.role} temper={a.temper} face={a.face} size={40} />
                  <span className="tp-main">
                    <b>{a.name}</b>
                    <small>
                      {roleName(a)} · {a.tagline || a.job || (a.motto ? `“${a.motto}”` : a.title)}
                    </small>
                  </span>
                  <span className="tp-score">{hitText(a)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

/** 팀 고르기. value 는 개미 id 목록. edit 가 아니면 카드를 눌러 개미 방으로 간다 */
export function TeamBuilder({ ants, roles, value, onChange, edit, onOpen }: { ants: Ant[]; roles: Record<string, { name: string }>; value: string[]; onChange?: (v: string[]) => void; edit: boolean; onOpen?: (id: string) => void }) {
  const [pick, setPick] = useState<'manager' | 'member' | null>(null);
  const byId = (id: string) => ants.find((a) => a.id === id);
  const roleName = (a: Ant) => roles[a.role]?.name ?? a.role;
  const { manager, members } = slotsOf(value, byId);
  const free = ants.filter((a) => a.status === 'active' && !value.includes(a.id));
  const empties = Math.max(0, TEAM_MAX - 1 - members.length);
  const remove = (id: string) => onChange?.(value.filter((x) => x !== id));
  const mgrAnt = manager ? byId(manager) : undefined;
  return (
    <div className="tb">
      <div className="tb-label">
        <span className="tb-crown" aria-hidden="true">
          👑
        </span>
        최종 결정자
      </div>
      {mgrAnt ? (
        <Card a={mgrAnt} roleName={roleName(mgrAnt)} onOpen={!edit && onOpen ? () => onOpen(mgrAnt.id) : undefined} onRemove={edit ? () => remove(mgrAnt.id) : undefined} />
      ) : edit ? (
        <button type="button" className="tb-empty tb-empty-mgr" onClick={() => setPick('manager')}>
          ＋ 최종 결정자 넣기
        </button>
      ) : (
        <p className="sub">결정자가 없습니다</p>
      )}
      <div className="tb-label">팀원 {members.length}/{TEAM_MAX - 1}</div>
      <ul className="tb-grid">
        {members.map((id) => {
          const a = byId(id);
          return (
            <li key={id}>
              {a ? <Card a={a} roleName={roleName(a)} onOpen={!edit && onOpen ? () => onOpen(a.id) : undefined} onRemove={edit ? () => remove(id) : undefined} /> : <span className="sub">없는 개미 {id}</span>}
            </li>
          );
        })}
        {edit &&
          Array.from({ length: empties }).map((_, i) => (
            <li key={`e${i}`}>
              <button type="button" className="tb-empty" onClick={() => setPick('member')} aria-label="팀원 넣기">
                ＋
                <small>팀원 넣기</small>
              </button>
            </li>
          ))}
      </ul>
      {pick && (
        <Picker
          title={pick === 'manager' ? '최종 결정자 고르기' : '팀원 고르기'}
          list={free.filter((a) => (pick === 'manager' ? a.role === 'manager' : a.role !== 'manager'))}
          roleName={roleName}
          onClose={() => setPick(null)}
          onPick={(id) => {
            onChange?.([...value, id]);
            setPick(null);
          }}
        />
      )}
    </div>
  );
}

/** 계좌 화면의 팀: 보기, 팀 바꾸기(바뀐 것 미리 보기), 지금 복기 */
export function TeamPanel({ aid, team, ants, roles, onOpen, reload, reviewing, onReview }: { aid: string; team: string[]; ants: Ant[]; roles: Record<string, { name: string }>; onOpen: (id: string) => void; reload: () => void; reviewing: boolean; onReview: () => void }) {
  const [edit, setEdit] = useState(false);
  const [ids, setIds] = useState<string[]>(team);
  const [msg, setMsg] = useState('');
  useEffect(() => {
    if (!edit) setIds(team);
  }, [aid, team.join(), edit]); // eslint-disable-line react-hooks/exhaustive-deps
  const byId = (id: string) => ants.find((a) => a.id === id);
  const bad = teamError(ids, byId);
  const changes = diffTeam(team, ids, byId);
  return (
    <section className="card" aria-labelledby={`h-team-${aid}`}>
      <div className="card-head">
        <h2 id={`h-team-${aid}`}>팀 개미 {team.length}마리</h2>
        <span className="sub">장마다 하루 한 번 모두 토론 · 그 뒤는 결정자만 · 한 마리만 두면 혼자 판단</span>
        <span className="grow" />
        <button type="button" className="btn sm" disabled={reviewing} onClick={onReview}>
          {reviewing ? '복기하는 중…' : '지금 복기'}
        </button>
        <button
          type="button"
          className="btn sm"
          aria-expanded={edit}
          onClick={() => {
            setEdit(!edit);
            setMsg('');
            setIds(team);
          }}
        >
          {edit ? '닫기' : '팀 바꾸기'}
        </button>
      </div>
      <TeamBuilder ants={ants} roles={roles} value={edit ? ids : team} onChange={setIds} edit={edit} onOpen={onOpen} />
      {edit && (
        <>
          {changes.length > 0 && (
            <ul className="tb-diff" aria-label="바뀐 것">
              {changes.map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
          )}
          {bad && <p className="o-warn">{bad}</p>}
          <div className="em-form">
            <button
              type="button"
              className="btn pri"
              disabled={!!bad || changes.length === 0}
              onClick={async () => {
                setMsg('');
                try {
                  await put(`/api/harness/${aid}/team`, { team: ids });
                  setMsg('저장했습니다. 다음 판단 때 새 팀이 토론합니다.');
                  setEdit(false);
                  reload();
                } catch (e) {
                  setMsg(err(e));
                }
              }}
            >
              팀 저장
            </button>
            <button type="button" className="btn" onClick={() => { setEdit(false); setIds(team); }}>
              취소
            </button>
          </div>
        </>
      )}
      {msg && <p className={msg.startsWith('안 됨') ? 'o-warn' : 'o-ok'}>{msg}</p>}
    </section>
  );
}
