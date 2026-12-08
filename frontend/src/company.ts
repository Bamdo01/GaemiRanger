import { useState } from 'react';
import { usePoll, useServer } from './api';
import type { Hq } from './HarnessParts';

// 회사 (2026-12-03): 사원(개미) → 팀(개미 모임 + 가상 계좌) → 부서(모의 부서 / 실전 부서). 서버 company.py 와 같은 모양.
export type Member = { id: string; name: string; role: string; temper: string; color: number; face?: { acc?: string; mood?: string } | null; job?: string; n?: number; hit?: number | null };
export type CheckSum = { passed: number; total: number; ready: boolean; unmet: string[] };
export type TeamMetrics = { days: number; ret: number | null; mdd: number | null; worst: number | null; winRate: number | null; sells: number; trades: number; vs: number | null; total: number; start: number; pnl: number; pnlPct: number };
export type TeamCard = {
  id: string;
  name: string;
  strategy: 'ai' | 'team';
  stage: 'paper' | 'live';
  members: Member[];
  enabled: boolean;
  /** 아직 지켜보기 금액을 안 넣은 팀 */
  pending?: boolean;
  halted: string;
  createdAt: string;
  m: TeamMetrics;
  check: CheckSum;
  last: { at: string; market: 'kr' | 'us'; view: string; error: boolean } | null;
  readyAt: string;
  /** 다음 회의 한 줄 (장이 닫혔거나 꺼진 팀이면 빈 글자) */
  next?: string;
};
export type LiveDept = {
  mode: 'off' | 'watch' | 'live';
  modeName: string;
  halt: { kind: 'day' | 'bot'; at: string; why: string; flat: boolean } | null;
  teamFrom: string;
  teamName: string;
  since: string;
  members: Member[];
  drift: boolean;
  equity: number | null;
  pnlDay: number | null;
  stats: { n: number; win: number; pnl: number };
  liveDays: number;
  /** 미국 봇 (같은 팀이 맡는다) */
  us?: { mode: 'off' | 'watch' | 'live'; modeName: string; halt: { why: string } | null; same: boolean };
};
export type AgendaItem = { tone: '' | 'now' | 'warn'; text: string };
export type InboxItem = { kind: 'order' | 'halt' | 'ready' | 'advice'; text: string; to: string };
export type JournalRow = { at: string; kind: 'meeting' | 'trade' | 'report' | 'review' | 'hq' | 'hr'; team: string; tid: string; text: string; detail: string };
export type Company = { agenda?: AgendaItem[]; inbox?: InboxItem[]; live: LiveDept | null; botMode: 'off' | 'watch' | 'live'; botModeName: string; teams: TeamCard[]; ants: number; hq: Hq; ai: boolean };

export type Criterion = { key: string; label: string; need: string; have: string; state: 'ok' | 'no' | 'wait'; note: string };
export type CurvePt = { day: string; idx: number; value: number; kospi: number | null; sp500: number | null };
export type Verify = {
  id: string;
  name: string;
  m: TeamMetrics & { points: number; worst: number | null; best: number | null; wins: number; fees: number; decisions: number; errors: number; errRate: number | null; halted: boolean; bench: number | null; benchTeam: number | null; benchDays: number; hit: number | null };
  checklist: Criterion[];
  check: CheckSum;
  curve: CurvePt[];
  promote: { live: boolean; mode: 'off' | 'watch' | 'live'; modeName: string; needPassword: boolean; liveTeam: string | null; since: string; hasHalt: boolean; style: string };
};

export type Talk = { who: string; name: string; role: string; persona: string; temper: string; color: number; face?: { acc?: string; mood?: string } | null; text: string; stance?: string | null; picks: { side?: string; code?: string; reason?: string }[]; block: string[] };
export type MOrder = { side?: string; code?: string; market?: string; amountKrw?: number; qty?: number | string; reason: string; result: string };
export type Outcome = { who: string; name: string; kind: 'buy' | 'sell' | 'block' | 'stance'; code: string; cname: string; stance: string; ret: number | null; hit: boolean | null };
export type Meeting = {
  id: string;
  at: string;
  market: 'kr' | 'us';
  why: string;
  kind: 'full' | 'follow' | 'solo';
  debateAt?: string | null;
  talk: Talk[];
  block: string[];
  outcomes?: Outcome[];
  decision: { boss?: string; noteReply?: string; who: string; name: string; color: number; face?: { acc?: string; mood?: string } | null; temper: string; view: string; error: string; orders: MOrder[]; limits: string[]; limitsWhy: string; limitsIgnored: boolean };
};
export type MeetingPage = { items: Meeting[]; next: string };

export type RuleRow = { k: string; v: string; who: 'user' | 'ant' | 'code'; note?: string; to?: string; tone?: string };
export type RuleSection = { id: string; title: string; sub: string; rows?: RuleRow[]; groups?: { name: string; rows: RuleRow[] }[]; to?: string };
export type Rulebook = { at: string; chips: { k: string; v: string; tone: 'ok' | 'warn' | 'bad'; to: string }[]; sections: RuleSection[]; who: Record<string, string> };

export type NotifyCat = { key: string; label: string; desc: string; sample: string; locked: boolean; on: boolean; default: boolean; threshold: 'moveTgPct' | 'dayTgPct' | null; today: { sent: number; held: number } };
export type NotifyView = {
  on: boolean;
  quietNight: boolean;
  moveTgPct: number;
  dayTgPct: number;
  configured: boolean;
  groups: { name: string; cats: NotifyCat[] }[];
  log: { at: string; cat: string; label: string; text: string; sent: boolean; why: string }[];
  todaySent: number;
  todayHeld: number;
};

export const ROLE_NAME: Record<string, string> = { strategist: '시장 전략가', analyst: '종목 분석가', risk: '리스크 관리자', manager: '최종 결정자' };
export const MARKET_NAME: Record<string, string> = { kr: '국내', us: '미국' };

// 팀 연결 (그래프, 2026-12-04): 보내는 개미의 의견을 받는 개미가 읽는다. w = 믿음 (1 낮음 · 2 보통 · 3 높음)
export type GEdge = { from: string; to: string; w: 1 | 2 | 3 };
export type TeamGraphData = { id: string; name: string; editable: boolean; custom: boolean; edges: GEdge[]; order: string[]; nodes: Member[]; note: string };
export type BossNote = { at: string; text: string; reply?: { who: string; name: string; text: string; at: string } };
export const TRUST_NAME: Record<number, string> = { 1: '믿음 낮음', 2: '믿음 보통', 3: '믿음 높음' };

/** 회사 한 번에 받기 (조직도). 20초마다, 실시간 알림이 오면 바로 */
export function useCompany() {
  const { live } = useServer();
  const [v, setV] = useState(0);
  const d = usePoll<Company>(live ? `/api/company?v=${v}` : null, 20_000, true);
  return { data: d.data, error: d.error, reload: () => setV((n) => n + 1) };
}

/** +1.20% / -0.40% / – (모르면). 부호와 화살표를 항상 붙인다 */
export const pctText = (v: number | null | undefined, d = 2) => (v === null || v === undefined ? '–' : `${v > 0 ? '▲ +' : v < 0 ? '▼ -' : ''}${Math.abs(v).toFixed(d)}%`);
export const toneOf = (v: number | null | undefined) => (v === null || v === undefined || v === 0 ? 'flat' : v > 0 ? 'up' : 'dn');

/** 12/02 10:30 */
export const stamp = (iso: string | null | undefined) => (iso ? `${iso.slice(5, 10).replace('-', '/')} ${iso.slice(11, 16)}` : '');
const WD = '일월화수목금토';
/** 12/02 (화) */
export function dayLabel(iso: string): string {
  const d = new Date(`${iso.slice(0, 10)}T12:00:00+09:00`); // 한국 정오 = UTC 03시라서 UTC 요일이 한국 요일과 같다
  return `${iso.slice(5, 7)}/${iso.slice(8, 10)} (${WD[d.getUTCDay()]})`;
}
