import { useEffect, useState } from 'react';
import { post, put, usePoll, useServer } from './api';
import { stamp, type NotifyView } from './company';
import { ErrorBox, Loading, Switch } from './ui';

// 텔레그램 알림 (2026-12-03 사용자: 뉴스는 이제 그만, 정말 중요한 일만). 종류마다 켜고 끈다. 끈 것은 앱 알림함에만 남는다.
// 돈이 걸린 일(봇 정지·손실 경고, 규칙 발동)과 보안은 개별로 못 끈다. 전체 끄기는 비밀번호.
const err = (e: unknown) => `안 됨: ${e instanceof Error ? e.message : String(e)}`;

export default function NotifyCard() {
  const { live } = useServer();
  const poll = usePoll<NotifyView>(live ? '/api/notify' : null, 30_000);
  const [local, setLocal] = useState<NotifyView | null>(null); // 방금 저장한 결과 (다음 갱신이 오면 버린다)
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [offAsk, setOffAsk] = useState(false);
  const [pw, setPw] = useState('');
  useEffect(() => setLocal(null), [poll.at]);
  const v = local ?? poll.data;
  if (!live) return null;
  if (!v) return <section className="card" id="telegram">{poll.error ? <ErrorBox msg={poll.error} /> : <Loading rows={4} label="텔레그램 알림 설정을 불러오는 중" />}</section>;

  const save = async (body: Record<string, unknown>, ok = '저장했습니다') => {
    setBusy(true);
    setMsg('');
    try {
      setLocal(await put<NotifyView>('/api/notify', body));
      setMsg(ok);
      return true;
    } catch (e) {
      setMsg(err(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  const pct = (key: 'moveTgPct' | 'dayTgPct', label: string) => (
    <label className="nt-pct">
      <span className="sr">{label}</span>
      <input
        className="in num"
        type="number"
        inputMode="decimal"
        min={1}
        max={50}
        step={0.5}
        defaultValue={v[key]}
        key={`${key}-${v[key]}`}
        aria-label={label}
        disabled={busy}
        onBlur={(e) => {
          const n = Number(e.target.value);
          if (n && n !== v[key]) void save({ [key]: n });
        }}
      />
      %
    </label>
  );
  return (
    <section className="card nt" id="telegram" aria-labelledby="h-nt">
      <div className="card-head">
        <h2 id="h-nt">텔레그램 알림</h2>
        <span className={`co-chip ${v.configured && v.on ? 'ok' : 'warn'}`}>{!v.configured ? '봇 미연결' : v.on ? '켜짐' : '전체 꺼짐'}</span>
      </div>
      <p className="nt-sum">
        오늘 <b>{v.todaySent}건</b> 보냈고 <b>{v.todayHeld}건</b>은 앱 알림함에만 남겼습니다. 정말 중요한 일만 오게 정해 두었습니다.
      </p>

      <div className="nt-master">
        <div>
          <b>텔레그램 알림 전체</b>
          <small>끄면 돈·보안 알림도 오지 않습니다 (봇 정지 소식도 안 옵니다)</small>
        </div>
        <Switch
          on={v.on}
          label="텔레그램 알림 전체"
          disabled={busy}
          onChange={(on) => {
            if (on) void save({ on: true }, '켰습니다');
            else setOffAsk(true);
          }}
        />
      </div>
      {offAsk && (
        <form
          className="nt-off"
          onSubmit={async (e) => {
            e.preventDefault();
            if (await save({ on: false, password: pw }, '전체를 껐습니다')) {
              setOffAsk(false);
              setPw('');
            }
          }}
        >
          <b>돈·보안 알림까지 모두 끕니다. 비밀번호를 넣어 주세요.</b>
          <input className="in" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} aria-label="비밀번호" autoFocus />
          <div className="em-form">
            <button type="submit" className="btn danger" disabled={busy || !pw}>
              전체 끄기
            </button>
            <button type="button" className="btn" onClick={() => { setOffAsk(false); setPw(''); setMsg(''); }}>
              취소
            </button>
          </div>
        </form>
      )}

      {v.groups.map((g) => (
        <div key={g.name} className="nt-group">
          <h3>{g.name}</h3>
          <ul>
            {g.cats.map((c) => (
              <li key={c.key} className={c.on && v.on ? '' : 'off'}>
                <div className="nt-main">
                  <b>{c.label}</b>
                  <small>{c.desc}</small>
                  {c.threshold && (
                    <span className="nt-th">
                      기준 {pct(c.threshold, `${c.label} 기준 퍼센트`)} 이상일 때만
                    </span>
                  )}
                  <small className="nt-sample">예: {c.sample}</small>
                  {(c.today.sent > 0 || c.today.held > 0) && (
                    <small className="nt-today">
                      오늘 {c.today.sent}건 보냄{c.today.held ? ` · ${c.today.held}건 앱에만` : ''}
                    </small>
                  )}
                </div>
                {c.locked ? <span className="co-chip ok nt-lock">항상</span> : <Switch on={c.on} label={c.label} disabled={busy} onChange={(on) => void save({ cats: { [c.key]: on } })} />}
              </li>
            ))}
          </ul>
        </div>
      ))}

      <label className="set-check nt-quiet">
        <input type="checkbox" checked={v.quietNight} disabled={busy} onChange={(e) => void save({ quietNight: e.target.checked })} />
        밤 11시~아침 7시는 소리 없이 <span className="sub">(돈·보안 알림은 소리 그대로)</span>
      </label>

      {msg && (
        <p className={msg.startsWith('안 됨') ? 'o-warn' : 'o-ok'} role="status">
          {msg}
        </p>
      )}
      <div className="em-form">
        <button
          type="button"
          className="btn"
          disabled={busy}
          onClick={async () => {
            setMsg('');
            try {
              const r = await post<{ telegram: boolean }>('/api/alerts/test', {});
              setMsg(r.telegram ? '시험 알림을 보냈습니다. 텔레그램을 확인하세요.' : '시험 알림을 알림함에 넣었습니다 (텔레그램은 꺼져 있거나 연결 전).');
            } catch (e) {
              setMsg(err(e));
            }
          }}
        >
          시험 알림 보내기
        </button>
      </div>

      <details className="nt-log">
        <summary>최근 기록 {v.log.length}건 (보낸 것과 앱에만 남긴 것)</summary>
        {v.log.length === 0 ? (
          <p className="sub">아직 기록이 없습니다.</p>
        ) : (
          <ul>
            {v.log.map((r, i) => (
              <li key={r.at + i} className={r.sent ? 'sent' : 'held'}>
                <time>{stamp(r.at)}</time>
                <span className="co-chip">{r.label}</span>
                <span className="nt-text">{r.text}</span>
                <small>{r.sent ? '보냄' : r.why || '앱에만'}</small>
              </li>
            ))}
          </ul>
        )}
      </details>
    </section>
  );
}
