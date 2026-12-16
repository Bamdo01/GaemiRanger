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

export type When = { type: string; time?: string; days?: number[]; hours?: number };
export const SOURCE_NAMES: Record<string, string> = { asset: '내 자산', market: '시장', news: '뉴스·공시', lessons: '성적과 교훈', accounts: '팀 계좌' };
export const WHEN_TYPES: [string, string][] = [
  ['daily', '매일'],
  ['weekdays', '평일'],
  ['mktdays_kr', '한국 장 여는 날'],
  ['mktdays_us', '미국 장 여는 날'],
  ['days', '요일 골라서'],
  ['every', 'N시간마다'],
];
export const WD = '월화수목금토일';

/** 사람이 읽는 말: 평일 07:30 · 매주 월·수 20:00 · 6시간마다 (서버 routines.describe 와 같게) */
export function describeWhen(w: When): string {
  if (w.type === 'every') return `${w.hours}시간마다`;
  if (w.type === 'days') return `매주 ${(w.days ?? []).map((d) => WD[d]).join('·')} ${w.time}`;
  const base = WHEN_TYPES.find(([k]) => k === w.type)?.[1] ?? w.type;
  return `${base} ${w.time}`;
}

/** 12/02 07:30 */
export const fmtAt = (iso: string | null | undefined) => (iso ? `${iso.slice(5, 10).replace('-', '/')} ${iso.slice(11, 16)}` : '');

/** 앞으로 14시간 뒤 · 25분 뒤 · 곧 */
export function until(iso: string | null | undefined, now: number = Date.now()): string {
  const t = iso ? Date.parse(iso) : NaN;
  if (Number.isNaN(t)) return '';
  const min = Math.round((t - now) / 60_000);
  if (min <= 1) return '곧';
  if (min < 60) return `${min}분 뒤`;
  if (min < 60 * 48) return `${Math.floor(min / 60)}시간 뒤`;
  return `${Math.floor(min / 1440)}일 뒤`;
}

/** 처음 누를 질문 (역할마다 3개). 누르면 바로 보낸다 */
export const STARTERS: Record<string, string[]> = {
  strategist: ['오늘 시장 어때?', '내 자산 한 줄 요약', '지금 현금 비중 괜찮아?'],
  analyst: ['내 보유 종목 점검해 줘', '삼성전자 어때?', '가장 크게 오른 보유 종목은?'],
  risk: ['내 자산에서 가장 위험한 곳', '손절 규칙 점검해 줘', '한 종목에 쏠려 있어?'],
  manager: ['오늘 뭘 하면 좋을까?', '내 규칙 중 고칠 것', '이번 주 정리해 줘'],
};
export const startersOf = (role: string): string[] => STARTERS[role] ?? STARTERS.strategist;
