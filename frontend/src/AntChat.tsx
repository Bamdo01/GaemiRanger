import { startersOf } from './antsUtil';
import { useEffect, useRef, useState } from 'react';
import { del, post, refreshAll, usePoll } from './api';
import type { Ant } from './AntsDex';
import { describeWhen, SOURCE_NAMES, type When } from './antsUtil';

// 개미와 대화 (2026-12-01): 입력창과 루틴 초안 카드. 개미는 글만 쓴다 (주문·한도 변경 불가)
export type RoutineDraft = { name: string; when: When; task: string; sources: string[]; deliver: { app: boolean; telegram: boolean } };
type Usage = { used: number; limit: number; left: number; reserve: number };

export function ChatBar({ a, left, busy, onSend }: { a: Ant; left: number; busy: boolean; onSend: (text: string) => Promise<string | null> }) {
  const [text, setText] = useState('');
  const [err, setErr] = useState('');
  const u = usePoll<Usage>('/api/ai/usage', 60_000);
  const box = useRef<HTMLTextAreaElement>(null);
  const rest = a.status !== 'active';
  const submit = async () => {
    const t = text.trim();
    if (!t || busy || rest) return;
    setErr('');
    const e = await onSend(t);
    if (e) setErr(e);
    else {
      setText('');
      if (box.current) box.current.style.height = 'auto';
    }
  };
  return (
    <form
      className="cb"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      {err && (
        <p className="o-warn" role="alert">
          {err}
        </p>
      )}
      {!text && !busy && !rest && (
        <div className="cb-chips" role="group" aria-label="질문 고르기">
          {startersOf(a.role).map((q) => (
            <button
              key={q}
              type="button"
              onClick={async () => {
                setErr('');
                const e = await onSend(q);
                if (e) setErr(e);
              }}
            >
              {q}
            </button>
          ))}
        </div>
      )}
      <div className="cb-row">
        <textarea
          ref={box}
          className="cb-in"
          rows={1}
          value={text}
          maxLength={500}
          disabled={rest}
          placeholder={rest ? '휴직 중이라 대화할 수 없어요' : `${a.name}에게 말하기`}
          aria-label={`${a.name}에게 말하기`}
          onChange={(e) => setText(e.target.value)}
          onInput={(e) => {
            const el = e.currentTarget;
            el.style.height = 'auto';
            el.style.height = `${Math.min(el.scrollHeight, 120)}px`;
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void submit();
            }
          }}
        />
        <button type="submit" className="cb-send" disabled={busy || rest || !text.trim()} aria-label="보내기">
          {busy ? '…' : '↑'}
        </button>
      </div>
      <p className="sub cb-note">
        {rest ? '복귀시키면 다시 말할 수 있어요' : `오늘 ${left}번 더 말할 수 있어요`}
        {u.data ? ` · AI 호출 ${u.data.used}/${u.data.limit}` : ''}
        {u.data && u.data.left <= u.data.reserve ? ' · 하네스 몫만 남아 대화는 쉬어요' : ''}
      </p>
    </form>
  );
}

/** 대화에서 나온 루틴 초안: 사람이 만들기를 눌러야 등록된다 */
export function DraftCard({ a, itemId, draft, done }: { a: Ant; itemId: string; draft: RoutineDraft; done?: string }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  useEffect(() => setMsg(''), [itemId]);
  if (done) return <div className="fd-draft done">루틴으로 등록됨 · {describeWhen(draft.when)} (루틴 탭에서 고칠 수 있어요)</div>;
  const run = async (f: () => Promise<unknown>) => {
    setBusy(true);
    setMsg('');
    try {
      await f();
      refreshAll();
    } catch (e) {
      setMsg(`안 됨: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="fd-draft" role="group" aria-label="루틴 초안">
      <div className="fd-draft-head">
        <span className="fd-tag">루틴 초안</span>
        <b>{draft.name}</b>
      </div>
      <p className="sub">
        {describeWhen(draft.when)} · 볼 자료 {draft.sources.map((s) => SOURCE_NAMES[s] ?? s).join(', ')}
      </p>
      <p>{draft.task}</p>
      {msg && <p className="o-warn">{msg}</p>}
      <div className="em-form">
        <button type="button" className="btn pri sm" disabled={busy} onClick={() => run(() => post(`/api/ants/${a.id}/routines`, { ...draft, fromFeed: itemId }))}>
          만들기
        </button>
        <button type="button" className="btn sm" disabled={busy} onClick={() => run(() => del(`/api/ants/${a.id}/feed/${itemId}/routine`))}>
          그만두기
        </button>
      </div>
    </div>
  );
}
