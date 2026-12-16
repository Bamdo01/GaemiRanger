import { useEffect, useRef, type ReactNode } from 'react';

// 화면 공용 부품 (2026-12-03): 확인 창, 불러오는 중, 오류, 빈 화면, 진행 막대. 새 화면은 이것을 쓴다.

/** 확인 창. Esc·바깥을 누르면 닫히고, 열리면 안으로 초점이 가며, Tab 이 창 밖으로 나가지 않는다. 휴대폰에서는 아래에서 올라온다 */
export function Modal({ title, children, onClose, busy = false }: { title: string; children: ReactNode; onClose: () => void; busy?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const first = box.current?.querySelector<HTMLElement>('input, button:not([data-close]), [href]') ?? box.current;
    first?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose();
      if (e.key !== 'Tab' || !box.current) return;
      const items = [...box.current.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), a[href], select:not(:disabled), textarea:not(:disabled)')];
      if (!items.length) return;
      const a = items[0];
      const z = items[items.length - 1];
      if (e.shiftKey && document.activeElement === a) {
        e.preventDefault();
        z.focus();
      } else if (!e.shiftKey && document.activeElement === z) {
        e.preventDefault();
        a.focus();
      }
    };
    window.addEventListener('keydown', key);
    return () => {
      window.removeEventListener('keydown', key);
      before?.focus?.();
    };
  }, [onClose, busy]);
  return (
    <div className="ui-back" onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <div className="ui-modal" role="dialog" aria-modal="true" aria-label={title} ref={box} tabIndex={-1}>
        <div className="ui-modal-head">
          <h2>{title}</h2>
          <button type="button" className="btn sm" data-close onClick={onClose} disabled={busy} aria-label="닫기">
            닫기
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

/** 가장 가까운 스크롤 칸([data-scroll])만 맨 아래로. scrollIntoView 는 바깥 화면까지 움직여서 고정된 머리·탭이 밀려날 수 있다 */
export function scrollToEnd(el: HTMLElement | null, smooth = false) {
  const box = el?.closest<HTMLElement>('[data-scroll]');
  if (box) box.scrollTo({ top: box.scrollHeight, behavior: smooth ? 'smooth' : 'auto' });
}

/** 불러오는 중: 글 한 줄 대신 자리를 잡아 주는 회색 줄 (화면이 갑자기 늘어나지 않게) */
export function Loading({ rows = 3, label = '불러오는 중…' }: { rows?: number; label?: string }) {
  return (
    <div className="ui-loading" role="status" aria-live="polite">
      <span className="sr">{label}</span>
      {Array.from({ length: rows }).map((_, i) => (
        <i key={i} style={{ width: `${92 - i * 14}%` }} />
      ))}
    </div>
  );
}

export function ErrorBox({ msg, onRetry }: { msg: string; onRetry?: () => void }) {
  return (
    <div className="ui-error" role="alert">
      <p>불러오지 못했습니다: {msg}</p>
      {onRetry && (
        <button type="button" className="btn sm" onClick={onRetry}>
          다시 불러오기
        </button>
      )}
    </div>
  );
}

/** 화면 전체가 아직 없을 때: 오류가 있으면 오류 상자, 아니면 회색 줄. 화면마다 같은 모양 */
export function Pending({ error, onRetry, rows = 4, label }: { error?: string | null; onRetry?: () => void; rows?: number; label?: string }) {
  return error ? <ErrorBox msg={error} onRetry={onRetry} /> : <Loading rows={rows} label={label} />;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="ui-empty">
      <b>{title}</b>
      {children && <p>{children}</p>}
    </div>
  );
}

/** 진행 막대. 색은 상태로 (채움 = 초록, 모자람 = 노랑) */
export function Progress({ value, max, label, tone }: { value: number; max: number; label: string; tone?: 'ok' | 'warn' }) {
  const pct = max ? Math.min(100, Math.round((value / max) * 100)) : 0;
  return (
    <div className={`ui-prog ${tone ?? (value >= max ? 'ok' : 'warn')}`} role="progressbar" aria-valuemin={0} aria-valuemax={max} aria-valuenow={value} aria-label={label}>
      <i style={{ width: `${pct}%` }} />
    </div>
  );
}

/** 탭 제목을 화면에 맞게 (뒤로 가기 목록·탭 이름에서 어디인지 알 수 있게) */
export function usePageTitle(title: string) {
  useEffect(() => {
    const before = document.title;
    document.title = title ? `${title} · 개미레인저` : '개미레인저';
    return () => {
      document.title = before;
    };
  }, [title]);
}

/** 스위치 (켜짐/꺼짐). 글자는 호출하는 쪽이 옆에 쓴다 */
export function Switch({ on, onChange, label, disabled = false }: { on: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} className="sw" disabled={disabled} onClick={() => onChange(!on)}>
      <i />
    </button>
  );
}
