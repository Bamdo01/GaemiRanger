// 개미 화면 도우미 (2026-12-01): 안 읽은 소식 표시(이 기기에만 저장), 시각 글, 소식 종류 이름

const KEY = 'gr.ants.seen';

function load(): Record<string, string> {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? '{}');
    return v && typeof v === 'object' ? v : {};
  } catch {
    return {};
  }
}

/** 이 기기에서 마지막으로 본 소식 시각 (없으면 빈 글) */
export function seenAt(antId: string): string {
  return load()[antId] ?? '';
}

export function markSeen(antId: string, at: string): void {
  try {
    const m = load();
    if ((m[antId] ?? '') >= at) return;
    m[antId] = at;
    localStorage.setItem(KEY, JSON.stringify(m));
  } catch {
    /* 저장이 막힌 브라우저에서는 안 읽은 점이 계속 보일 뿐 */
  }
}

/** 방금 · N분 전 · N시간 전 · 어제 · 월/일 */
export function ago(iso: string, now: number = Date.now()): string {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return '';
  const min = Math.max(0, Math.round((now - t) / 60_000));
  if (min < 1) return '방금';
  if (min < 60) return `${min}분 전`;
  if (min < 60 * 24) return `${Math.floor(min / 60)}시간 전`;
  if (min < 60 * 48) return '어제';
  return `${iso.slice(5, 10).replace('-', '/')}`;
}

export type FeedKind = 'chat_user' | 'chat_ant' | 'routine' | 'system' | 'say' | 'decision' | 'review';

/** 개미 목록의 마지막 소식 앞에 붙는 말 */
export const KIND_PREFIX: Record<FeedKind, string> = { chat_user: '나: ', chat_ant: '', routine: '루틴 · ', system: '', say: '토론 · ', decision: '판단 · ', review: '복기 · ' };
