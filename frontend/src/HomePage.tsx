import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { post } from './api';
import AntFace from './AntFace';
import type { Ant } from './AntsDex';
import { useHarness } from './HarnessPage';
import { useMarket } from './hooks';
import { ago, startersOf } from './antsUtil';
import { fmt2, signPct, tone } from './lib';
import { usePageTitle } from './ui';

// 홈 (2026-12-16 뮤즈 리디자인): 봇에게 묻는 큰 입력창, 봇 고르기 알약, 지수 한 줄, 봇들의 최근 소식.
// 보내면 그 봇 방으로 간다 (대화는 방의 소식에 남는다).
// 도우미 봇(개발자가 더한 것)이 맨 앞, 그다음 최근 소식 순
const byRecent = (a: Ant, b: Ant) => (a.by === '개발자') !== (b.by === '개발자') ? (a.by === '개발자' ? -1 : 1) : (a.last?.at ?? '') < (b.last?.at ?? '') ? 1 : -1;

// 마지막에 고른 봇은 기억(기기에), 쓰던 글은 새로고침해도 유지(탭에). 저장소를 못 쓰는 환경이면 조용히 건너뜀
const store = (kind: 'local' | 'session') => {
  try {
    return kind === 'local' ? window.localStorage : window.sessionStorage;
  } catch {
    return null;
  }
};
const PICK_KEY = 'home.bot';
const DRAFT_KEY = 'home.draft';

export default function HomePage() {
  usePageTitle('홈');
  const h = useHarness();
  const mk = useMarket();
  const nav = useNavigate();
  const [pick, setPick] = useState(() => store('local')?.getItem(PICK_KEY) ?? '');
  const [sp] = useSearchParams();
  const [text, setText] = useState(() => (sp.get('ask') ?? store('session')?.getItem(DRAFT_KEY) ?? '').slice(0, 500));
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    const ss = store('session');
    if (text) ss?.setItem(DRAFT_KEY, text);
    else ss?.removeItem(DRAFT_KEY);
  }, [text]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const bots = (h.data?.ants ?? []).filter((a) => a.status === 'active').sort(byRecent);
  const bot = bots.find((a) => a.id === pick) ?? bots[0];
  const send = async (q?: string) => {
    const t = (q ?? text).trim();
    if (!t || !bot || busy) return;
    setBusy(true);
    setMsg('');
    try {
      await post(`/api/ants/${bot.id}/chat`, { text: t });
      store('session')?.removeItem(DRAFT_KEY);
      nav(`/ants/people/${bot.id}`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };
  const recent = bots.filter((a) => a.last).slice(0, 6);
  return (
    <div className="home">
      <div className="home-hero">
        <div className={`home-orb${busy ? ' busy' : ''}`} aria-hidden />
        <form
          className="home-ask"
          onSubmit={(e) => {
            e.preventDefault();
            void send();
          }}
        >
          <textarea
            value={text}
            rows={2}
            autoFocus
            maxLength={500}
            disabled={busy || !bot}
            placeholder={bot ? `${bot.name}에게 묻기` : '봇 불러오는 중'}
            aria-label="봇에게 묻기"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void send();
              }
            }}
          />
          <div className="home-ask-row">
            <div className="home-pills" role="group" aria-label="물어볼 봇">
              {bots.slice(0, 8).map((a) => (
                <button key={a.id} type="button" className="home-pill" aria-pressed={a.id === bot?.id} onClick={() => {
                    setPick(a.id);
                    store('local')?.setItem(PICK_KEY, a.id);
                  }}>
                  <AntFace color={a.color} role={a.role} size={18} />
                  {a.name}
                </button>
              ))}
            </div>
            <button type="submit" className="home-send" disabled={busy || !text.trim() || !bot} aria-label="보내기">
              {busy ? '…' : '↑'}
            </button>
          </div>
        </form>
        {bot && !text && (
          <div className="home-chips" role="group" aria-label="질문 고르기">
            {startersOf(bot.role).map((q) => (
              <button key={q} type="button" disabled={busy} onClick={() => void send(q)}>
                {q}
              </button>
            ))}
          </div>
        )}
        {msg && <p className="o-warn">{msg}</p>}
      </div>

      {mk.indices.length > 0 && (
        <div className="home-idx" role="group" aria-label="지수">
          {mk.indices.slice(0, 6).map((i) => {
            const p = i.prev ? ((i.value - i.prev) / i.prev) * 100 : 0;
            return (
              <Link key={i.id} to="/market" className="home-idx-i">
                <span>{i.name}</span>
                <b className="num">{fmt2(i.value)}</b>
                <em className={`num ${tone(p)}`}>{signPct(p)}</em>
              </Link>
            );
          })}
        </div>
      )}

      {recent.length > 0 && (
        <section className="home-feed" aria-label="봇 소식">
          {recent.map((a) => (
            <Link key={a.id} to={`/ants/people/${a.id}`} className="home-card">
              <div className="home-card-h">
                <AntFace color={a.color} role={a.role} size={28} />
                <b>{a.name}</b>
                <span>{ago(a.last!.at)}</span>
              </div>
              <p>{a.last!.text}</p>
            </Link>
          ))}
        </section>
      )}
    </div>
  );
}
