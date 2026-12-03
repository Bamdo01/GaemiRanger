import { useCallback, useEffect, useRef, useState } from 'react';
import { MemoryRouter } from 'react-router-dom';
import App from './App';
import Login from './Login';
import { useMode, useServer, useStream } from './api';
import { COL, portraitUrl, SEAT } from './game/art';
import { createGame, EV, HELLO, TEAMS, type LogLine, type Target } from './game/engine';
import { NO_GAME_KEY } from './game/prefs';
import './game.css';

type Game = ReturnType<typeof createGame>;
const OUT = ['#2980b9', '#c0392b', '#27ae60', '#8e44ad'];

/** 게임 화면 (넓은 화면 전용). 로그인 전에는 로그인 화면만 보여 준다 */
export default function GameRoot() {
  const { status, checked } = useServer();
  if (!checked) return null;
  if (status.server && !status.loggedIn) return <Login />;
  return <GamePage />;
}

function GamePage() {
  const { status } = useServer();
  const mode = useMode();
  const { rulesPending } = useStream();
  const cvRef = useRef<HTMLCanvasElement>(null);
  const uiRef = useRef<HTMLCanvasElement>(null);
  const game = useRef<Game | null>(null);
  const [panel, setPanel] = useState<Target | null>(null);
  const [pc, setPc] = useState<string | null>(null); // 컴퓨터 창이 열려 있으면 그 안의 첫 주소
  const [logs, setLogs] = useState<Record<number, { log: LogLine[]; phase: string }>>({});
  const [note, setNote] = useState('');
  const [outfit, setOutfit] = useState(OUT[0]);

  const onInteract = useCallback((t: Target) => {
    setNote('');
    if (t.t === 'pc') setPc('/market');
    else setPanel(t);
  }, []);

  useEffect(() => {
    const cv = cvRef.current!;
    const ui = uiRef.current!;
    const g = createGame(cv, ui, {
      onPrompt: () => undefined,
      onInteract,
      onLog: (team, log, phase) => setLogs((l) => ({ ...l, [team]: { log, phase } })),
    });
    game.current = g;
    const fit = () => g.resize(window.innerWidth, window.innerHeight, window.devicePixelRatio || 1);
    fit();
    window.addEventListener('resize', fit);
    return () => {
      window.removeEventListener('resize', fit);
      g.destroy();
      game.current = null;
    };
  }, [onInteract]);

  useEffect(() => {
    game.current?.setPaused(pc !== null);
  }, [pc]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (pc !== null) setPc(null);
      else setPanel(null);
    };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [pc]);

  const bot = status.kis?.bot;
  const usBot = status.kis?.usBot;
  const emergency = !!status.kis?.limits?.emergency;
  const toWeb = () => {
    localStorage.setItem(NO_GAME_KEY, '1');
    window.location.hash = '#/market';
  };
  const logOf = (team: number) => logs[team] ?? { log: [], phase: 'idle' };

  return (
    <div className="game">
      <canvas ref={cvRef} className="g-base" aria-label="개미 회사 사무실" />
      <canvas ref={uiRef} className="g-ui" />
      <div className="g-hud">
        <b className="g-logo">개미레인저</b>
        <span className="g-chip">{status.server ? (status.kis?.configured ? `${mode.name} · 한투 연결` : '예시 데이터') : '예시 데이터 (서버 없음)'}</span>
        {bot && bot.mode !== 'off' && (
          <button type="button" className={`g-chip btn ${bot.halted ? 'halt' : ''}`} onClick={() => setPc('/ants?bot=1')}>
            봇 {bot.mode === 'live' ? '자동' : '지켜보기'}
            {bot.halted ? ' · 정지' : ''}
          </button>
        )}
        {usBot && usBot.mode !== 'off' && (
          <button type="button" className={`g-chip btn ${usBot.halted ? 'halt' : ''}`} onClick={() => setPc('/ants?bot=us')}>
            미국 봇 {usBot.mode === 'live' ? '자동' : '지켜보기'}
            {usBot.halted ? ' · 정지' : ''}
          </button>
        )}
        {emergency && (
          <button type="button" className="g-chip btn halt" onClick={() => setPc('/settings')}>
            비상 정지 중
          </button>
        )}
        {rulesPending > 0 && (
          <button type="button" className="g-chip btn halt" onClick={() => setPc('/rules?tab=mine')}>
            확인 기다리는 주문 {rulesPending}건
          </button>
        )}
        <span className="g-grow" />
        <button type="button" className="g-chip btn" onClick={toWeb}>
          웹앱으로 보기
        </button>
      </div>
      <div className="g-help">방향키·WASD 걷기 · E 상호작용 · 바닥·물건 클릭 이동 · Esc 닫기</div>
      <div className="g-outfit" aria-label="내 옷 색">
        {OUT.map((c) => (
          <button
            key={c}
            type="button"
            aria-label="옷 색"
            aria-pressed={c === outfit}
            style={{ background: c }}
            onClick={() => {
              setOutfit(c);
              game.current?.setOutfit(c);
            }}
          />
        ))}
      </div>

      {panel && (
        <aside className="g-panel" role="dialog" aria-label="안내 창">
          <button type="button" className="g-x" onClick={() => setPanel(null)} aria-label="닫기">
            ×
          </button>
          {panel.t === 'ant' && <AntPanel team={panel.team} idx={panel.idx} onHello={(text) => game.current?.say(panel.team, panel.idx, text)} />}
          {panel.t === 'shelf' && <ShelfPanel team={panel.team} />}
          {panel.t === 'table' && (
            <TablePanel
              team={panel.team}
              log={logOf(panel.team).log}
              phase={logOf(panel.team).phase}
              note={note}
              onFire={(k) => setNote(game.current?.fire(panel.team, k) ?? '')}
            />
          )}
        </aside>
      )}

      {pc !== null && (
        <div className="g-win-back" onClick={() => setPc(null)}>
          <div className="g-win" role="dialog" aria-label="사장실 컴퓨터" onClick={(e) => e.stopPropagation()}>
            <div className="g-win-bar">
              <span className="g-led" />
              <b>사장실 컴퓨터</b>
              <span className="g-grow" />
              <button type="button" className="g-chip btn" onClick={() => setPc(null)}>
                닫기 (Esc)
              </button>
            </div>
            <div className="g-win-body">
              {/* 지금 웹앱 그대로: 같은 로그인, 같은 안전장치. 게임이 새 주문 길을 만들지 않는다 */}
              <MemoryRouter initialEntries={[pc]}>
                <App embedded />
              </MemoryRouter>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

const Badge = () => <span className="g-badge">예시</span>;

function AntPanel({ team, idx, onHello }: { team: number; idx: number; onHello: (t: string) => void }) {
  const t = TEAMS[team];
  const [n, s, c] = t.m[idx];
  return (
    <div>
      <div className="g-who">
        <img alt="" src={portraitUrl({ s, c })} style={{ background: COL[c] + '33' }} />
        <div>
          <h2>{n}</h2>
          <div className="g-sec">
            {SEAT[s]} · {t.n}
          </div>
        </div>
      </div>
      <div className="g-row">
        <span>맞힘</span>
        <div className="g-bar">
          <i style={{ width: `${40 + c * 5}%` }} />
        </div>
        <b>{40 + c * 5}%</b>
      </div>
      <p className="g-sec">
        <Badge /> 예시 성적입니다. 실제 사원 기능이 붙으면 진짜 기록으로 바뀝니다.
      </p>
      <button type="button" className="g-btn p" onClick={() => onHello(HELLO[Math.floor(Math.random() * HELLO.length)])}>
        말 걸기
      </button>
    </div>
  );
}

function ShelfPanel({ team }: { team: number }) {
  const t = TEAMS[team];
  return (
    <div>
      <h2>누가 누구에게 넘기나</h2>
      <p className="g-sec">
        <Badge /> {t.n}
      </p>
      {t.e.map(([a, b]) => (
        <div className="g-row" key={`${a}-${b}`}>
          <span>
            {t.m[a][0]} → {t.m[b][0]}
          </span>
          <div className="g-bar">
            <i style={{ width: `${50 + ((a + b) % 3) * 20}%` }} />
          </div>
          <span className="g-sec">믿음</span>
        </div>
      ))}
    </div>
  );
}

function TablePanel({ team, log, phase, note, onFire }: { team: number; log: LogLine[]; phase: string; note: string; onFire: (k: string) => void }) {
  const t = TEAMS[team];
  return (
    <div>
      <h2>{t.n} 회의</h2>
      <p className="g-sec">
        <Badge /> 이벤트를 누르면 개미들이 탁자로 와서 예시 대사로 회의합니다.
      </p>
      <div className="g-evs">
        {Object.entries(EV).map(([k, v]) => (
          <button key={k} type="button" className="g-btn" disabled={phase !== 'idle'} onClick={() => onFire(k)}>
            {v}
          </button>
        ))}
      </div>
      {note && <p className="g-note">{note}</p>}
      <div className="g-log" aria-live="polite">
        {log.length ? log.map((l, i) => (
          <p key={i}>
            <b>{l[0]}</b> {l[1]}
          </p>
        )) : <span className="g-sec">아직 회의가 없습니다</span>}
      </div>
    </div>
  );
}
