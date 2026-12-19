import { useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { api, postStream } from './api';

// 비서 (2026-12-19 사용자: 웹에서 대화, 세션 하나를 계속 이어 감, 길어지면 요약).
// 서버가 세션을 불러와 이어 쓰므로 화면은 보내고 받기만 한다. 어느 메뉴에서든 오른쪽 아래 버튼으로 연다
type Msg = { role: 'user' | 'assistant' | 'note'; text: string; at: string };
type View = { messages: Msg[]; ai: boolean };

const OPEN_KEY = 'gaemi.assistantOpen';

export default function Assistant() {
  const [open, setOpen] = useState(() => localStorage.getItem(OPEN_KEY) === '1');
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [ready, setReady] = useState(false);
  const [aiOn, setAiOn] = useState(true);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const loc = useLocation();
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
    const show = (all: string) => setMsgs((m) => [...m.slice(0, -1), { role: 'assistant', text: all, at: now }]);
    try {
      await postStream('/api/assistant', { text: t, page: loc.pathname + loc.search }, show);
      const v = await api<View>('/api/assistant');
      setMsgs(v.messages);
    } catch (e) {
      setMsgs((m) => m.slice(0, -1));
      setErr(e instanceof Error ? e.message : String(e));
      setText(t);
    } finally {
      setBusy(false);
      input.current?.focus();
    }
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
