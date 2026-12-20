import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { api, post, postStream, refreshAll } from './api';
import { hideActions } from './lib';

// 비서 (2026-12-19 사용자: 웹에서 대화, 세션 하나를 계속 이어 감, 길어지면 요약).
// 서버가 세션을 불러와 이어 쓰므로 화면은 보내고 받기만 한다. 어느 메뉴에서든 오른쪽 아래 버튼으로 연다
// 실행 (2026-12-20): 서버가 답 안의 할 일을 바로 실행하고 'action' 줄로 남긴다. 비밀번호가 필요한 일은 그 줄에 비밀번호 칸
type Msg = { id?: number; role: 'user' | 'assistant' | 'note' | 'action'; text: string; at: string; ok?: boolean; pending?: string; nav?: string };
type View = { messages: Msg[]; ai: boolean };
type RunResult = { ok: boolean; text: string; nav?: string };

const OPEN_KEY = 'gaemi.assistantOpen';
const lastId = (ms: Msg[]) => ms.reduce((n, m) => Math.max(n, m.id ?? 0), 0);

function Pending({ m, onDone }: { m: Msg; onDone: (r: RunResult | null) => void }) {
  const [pw, setPw] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const run = async (cancel: boolean) => {
    setBusy(true);
    setErr('');
    try {
      if (cancel) {
        await post('/api/assistant/cancel', { id: m.pending });
        onDone(null);
      } else onDone(await post<RunResult>('/api/assistant/run', { id: m.pending, password: pw }));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setPw('');
    } finally {
      setBusy(false);
    }
  };
  return (
    <form
      className="as-act wait"
      onSubmit={(e) => {
        e.preventDefault();
        void run(false);
      }}
    >
      <span>{m.text}</span>
      <div className="as-pw">
        <input className="in" type="password" autoComplete="current-password" aria-label="비밀번호" placeholder="비밀번호" value={pw} onChange={(e) => setPw(e.target.value)} />
        <button type="submit" className="btn sm pri" disabled={busy || !pw}>
          실행
        </button>
        <button type="button" className="btn sm" disabled={busy} onClick={() => void run(true)}>
          취소
        </button>
      </div>
      {err && <span className="o-warn">{err}</span>}
    </form>
  );
}

export default function Assistant() {
  const [open, setOpen] = useState(() => localStorage.getItem(OPEN_KEY) === '1');
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [ready, setReady] = useState(false);
  const [aiOn, setAiOn] = useState(true);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const loc = useLocation();
  const go = useNavigate();
  const list = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    localStorage.setItem(OPEN_KEY, open ? '1' : '');
    if (!open) return;
    input.current?.focus();
    if (ready) return;
    api<View>('/api/assistant')
      .then((v) => {
        setMsgs(v.messages);
        setAiOn(v.ai);
        setReady(true);
      })
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, [open, ready]);

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [msgs, open]);

  const send = async () => {
    const t = text.trim();
    if (!t || busy) return;
    setText('');
    setErr('');
    setBusy(true);
    const now = new Date().toISOString();
    setMsgs((m) => [...m, { role: 'user', text: t, at: now }, { role: 'assistant', text: '', at: now }]);
    const show = (all: string) => setMsgs((m) => [...m.slice(0, -1), { role: 'assistant', text: hideActions(all), at: now }]);
    const before = lastId(msgs);
    try {
      await postStream('/api/assistant', { text: t, page: loc.pathname + loc.search }, show);
      const v = await api<View>('/api/assistant');
      setMsgs(v.messages);
      const acts = v.messages.filter((m) => m.role === 'action' && (m.id ?? 0) > before);
      if (acts.some((m) => !m.nav && !m.pending)) refreshAll();
      const nav = acts.filter((m) => m.nav).pop()?.nav;
      if (nav) go(nav);
    } catch (e) {
      setMsgs((m) => m.slice(0, -1));
      setErr(e instanceof Error ? e.message : String(e));
      setText(t);
    } finally {
      setBusy(false);
      input.current?.focus();
    }
  };

  const done = async (r: RunResult | null) => {
    const v = await api<View>('/api/assistant').catch(() => null);
    if (v) setMsgs(v.messages);
    if (r) refreshAll();
    if (r?.nav) go(r.nav);
  };

  if (!open)
    return (
      <button type="button" className="as-fab" onClick={() => setOpen(true)}>
        비서
      </button>
    );
  return (
    <aside className="as-panel" aria-label="비서">
      <header className="as-head">
        <b>비서</b>
        <span className="grow" />
        <button type="button" className="btn sm" aria-label="비서 닫기" onClick={() => setOpen(false)}>
          닫기
        </button>
      </header>
      <div className="as-list" ref={list} aria-live="polite">
        {msgs.map((m, i) =>
          m.role === 'note' ? (
            <p key={i} className="as-note">
              {m.text}
            </p>
          ) : m.role === 'action' ? (
            m.pending ? (
              <Pending key={m.pending} m={m} onDone={(r) => void done(r)} />
            ) : (
              <p key={i} className={`as-act ${m.ok ? 'ok' : 'bad'}`}>
                {m.text}
              </p>
            )
          ) : (
            <p key={i} className={`as-msg ${m.role}`}>
              {m.text || (busy && i === msgs.length - 1 ? '…' : '')}
            </p>
          ),
        )}
      </div>
      {err && <p className="o-warn as-err">{err}</p>}
      <form
        className="as-form"
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
      >
        <textarea
          ref={input}
          className="in"
          rows={2}
          maxLength={4000}
          aria-label="비서에게 할 말"
          placeholder={aiOn ? '' : 'AI 가 연결되어 있지 않습니다'}
          disabled={!aiOn}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void send();
            }
          }}
        />
        <button type="submit" className="btn pri" disabled={busy || !text.trim() || !aiOn}>
          보내기
        </button>
      </form>
    </aside>
  );
}
