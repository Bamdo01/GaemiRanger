// 개미 회사 게임 엔진: 아이소메트릭 도트 사무실, 사장 걷기, 개미 회의 (사장방 컴퓨터는 화면에서 연다)
import { HOMES, MEET, ROOM_X, SLOTS } from './rooms';
import { COL, NX, NY, P, SEAT, WALL, antSprite, bossSprite, box3, disc, hash, lerp, line, poly, shade, type Col, type Ctx, type Pt } from './art';

// 실제 팀 한 곳: 서버 /api/company 에서 온 값을 그대로 담는다
export type GMember = { id: string; n: string; s: string; c: number; job?: string };
export type GTeam = { id: string; name: string; plate: string; members: GMember[]; halted: boolean; on: boolean };
const FLOORS: [string, string][] = [['#e9c98f', '#dcb97c'], ['#cfd8a8', '#bfca97']];
export { SLOTS };
/** 사무실 TV 에 걸리는 지수 등락률(%). 비어 있으면 빈 화면 */
let TV_BARS: number[] = [];
let TV_TEXT = '';
export const setTvText = (t: string) => {
  TV_TEXT = t;
};
export const setTvBars = (v: number[]) => {
  TV_BARS = v.slice(0, 8);
};
export type Line = { id: string; text: string };
export type Edge = { from: string; to: string };

export type Target = { t: 'pc' } | { t: 'table'; team: number } | { t: 'shelf'; team: number } | { t: 'ant'; team: number; idx: number };
export type LogLine = [string, string];
export type Hooks = {
  onInteract: (t: Target) => void;
  onLog: (team: number, log: LogLine[], phase: string) => void;
};

// ---------- 지도 ----------
const DESK_REL = [0, 2, 4, 6];
const DOORS = new Set([3, 4, 11, 12, 19, 20]);
const POSTS = new Set([2, 5, 10, 13, 18, 21]);

const WOOD: Col = { t: '#d9a066', l: '#a9703c', r: '#8c5a2e', o: '#4a2f1a', hi: '#f0c38a' };
const DARKW: Col = { t: '#c58a4c', l: '#8f5a2c', r: '#734821', o: '#3a2412', hi: '#e6b27a' };
const SHELF: Col = { t: '#c98f55', l: '#9a6334', r: '#8a5629', o: '#3a2412', hi: '#e6b27a' };
const BOSSW: Col = { t: '#8a5a38', l: '#5e3b22', r: '#4d2f1b', o: '#25140a', hi: '#b27a4f' };
const GLASS: Col = { t: '#cfeeff', l: '#a9d8ee', r: '#8fc3dc', o: '#5a8aa5', hi: '#ffffff' };
const POST: Col = { t: '#d9a066', l: '#a9703c', r: '#8c5a2e', o: '#4a2f1a', hi: '#f0c38a' };
const RED: Col = { t: '#d4504a', l: '#a93a35', r: '#8e2f2b', o: '#3d1412', hi: '#f08078' };
const POTC: Col = { t: '#c8734a', l: '#a65a37', r: '#8d4a2b', o: '#4a2a18', hi: '#e08e62' };

type Furn = { x: number; y: number; w: number; d: number; h: number; tag: string; team?: number; cells: [number, number][] };
type Wall = { x: number; y: number; w: number; d: number; h: number; post: boolean };

function cellsOf(x: number, y: number, w: number, d: number): [number, number][] {
  const out: [number, number][] = [];
  for (let cx = Math.floor(x + 0.2); cx <= Math.floor(x + w - 0.2); cx++) for (let cy = Math.floor(y + 0.2); cy <= Math.floor(y + d - 0.2); cy++) out.push([cx, cy]);
  return out;
}
function buildWorld() {
  const F: Furn[] = [];
  const walls: Wall[] = [];
  const blk = new Set<string>();
  const seats = new Set<string>();
  const add = (tag: string, x: number, y: number, w: number, d: number, h: number, team?: number, cells?: [number, number][]) => {
    const f: Furn = { x, y, w, d, h, tag, team, cells: cells ?? cellsOf(x, y, w, d) };
    f.cells.forEach(([cx, cy]) => blk.add(cx + ',' + cy));
    F.push(f);
  };
  // 칸막이: 가로 y=7 (문 6개), 세로 x=8, x=16
  for (let x = 0; x < NX; x++) {
    if (DOORS.has(x)) continue;
    blk.add(x + ',7');
    walls.push(POSTS.has(x) ? { x: x + 0.25, y: 7.25, w: 0.5, d: 0.5, h: 30, post: true } : { x, y: 7.25, w: 1, d: 0.5, h: 12, post: false });
  }
  for (const vx of [8, 16]) {
    for (let y = 0; y < 7; y++) {
      blk.add(vx + ',' + y);
      walls.push({ x: vx + 0.25, y, w: 0.5, d: 1, h: 12, post: false });
    }
    walls.push({ x: vx + 0.25, y: 7.25, w: 0.5, d: 0.5, h: 30, post: true });
  }
  // 사장실
  add('bdesk', 2.8, 1.2, 2.4, 1.1, 10);
  add('shelf', 0.05, 3, 0.8, 2, 34);
  add('sofa', 0.9, 5.5, 2.2, 1.2, 8);
  add('pot', 6.2, 0.2, 0.6, 0.6, 6);
  add('pot', 6.2, 5.2, 0.6, 0.6, 6);
  // 팀 방
  ROOM_X.forEach((x0, team) => {
    DESK_REL.forEach((r) => {
      add('desk', x0 + r - 0.15, 1.1, 1.3, 0.8, 9, team, [[x0 + r, 1]]);
      seats.add(x0 + r + ',0');
    });
    add('table', x0 + 1.9, 2.9, 2.2, 2.2, 9, team);
    add('shelf', x0 + 0.05, 3, 0.8, 2, 34, team);
    add('pot', x0 + 5.2, 5.2, 0.6, 0.6, 6);
    add('pot', x0 + 5.2, 0.2, 0.6, 0.6, 6);
  });
  // 로비
  add('tv', 7.2, 8.1, 2.6, 0.5, 30, undefined, [[7, 8], [8, 8], [9, 8]]);
  add('sofa', 1, 12.6, 2.2, 1.2, 8, undefined, [[1, 12], [2, 12], [1, 13], [2, 13]]);
  add('sofa', 19.4, 12.6, 2.2, 1.2, 8, undefined, [[19, 12], [20, 12], [19, 13], [20, 13]]);
  add('cooler', 22.25, 9.25, 0.5, 0.5, 16);
  [[0.2, 8.2], [22.2, 14.2], [0.2, 14.2], [5.2, 8.2], [16.2, 8.2]].forEach(([x, y]) => add('pot', x, y, 0.6, 0.6, 6));
  return { F, walls, blk, seats };
}

// ---------- 바닥·벽 (처음 한 번만 그려 둔다) ----------
const WW = (NX + NY) * 16 + 16;
const WH = (NX + NY) * 8 + WALL + 24;
function zoneFloor(x: number, y: number): [string, string] {
  if (y === 7 && !DOORS.has(x)) return ['#9a6a3a', '#8a5a2c'];
  if (x === 8 || x === 16) return y <= 7 ? ['#9a6a3a', '#8a5a2c'] : ['#e8e2d4', '#d9d2c1'];
  if (y >= 7) return ['#e8e2d4', '#d9d2c1'];
  if (x < 8) return ['#c79a63', '#b98a55'];
  return x < 16 ? FLOORS[0] : FLOORS[1];
}
function bakeWorld(): HTMLCanvasElement {
  const c = document.createElement('canvas');
  c.width = WW;
  c.height = WH;
  const g = c.getContext('2d')!;
  g.fillStyle = '#2b2540';
  g.fillRect(0, 0, WW, WH);
  for (let i = 0; i < 160; i++) {
    g.fillStyle = hash(i, 3, 9) > 0.5 ? '#3a3355' : '#352e4d';
    g.fillRect(Math.floor(hash(i, 1, 5) * WW), Math.floor(hash(i, 2, 7) * WH), 1, 1);
  }
  // 바닥
  for (let x = 0; x < NX; x++) {
    for (let y = 0; y < NY; y++) {
      const a = P(x, y), b = P(x + 1, y), c2 = P(x + 1, y + 1), d = P(x, y + 1);
      const fl = zoneFloor(x, y);
      const base = fl[(x + y) % 2];
      poly(g, [a, b, c2, d], base);
      const lobby = y >= 8 || (y === 7 && DOORS.has(x));
      if (!lobby) {
        const dk = shade(base, -0.1);
        line(g, lerp(a, d, 0.33), lerp(b, c2, 0.33), dk);
        line(g, lerp(a, d, 0.66), lerp(b, c2, 0.66), dk);
      }
      line(g, a, b, shade(base, -0.16));
      line(g, a, d, shade(base, -0.16));
      for (let k = 0; k < 5; k++) {
        const p = P(x + 0.12 + hash(x, y, k) * 0.76, y + 0.12 + hash(x, y, k + 9) * 0.76);
        g.fillStyle = hash(x, y, k + 3) > 0.5 ? shade(base, 0.12) : shade(base, -0.12);
        g.fillRect(p[0], p[1], 1, 1);
      }
    }
  }
  // 양탄자
  const rug = (x0: number, y0: number, x1: number, y1: number, out: string, mid: string, inn: string) => {
    poly(g, [P(x0, y0), P(x1, y0), P(x1, y1), P(x0, y1)], out);
    poly(g, [P(x0 + 0.2, y0 + 0.2), P(x1 - 0.2, y0 + 0.2), P(x1 - 0.2, y1 - 0.2), P(x0 + 0.2, y1 - 0.2)], mid);
    poly(g, [P(x0 + 0.5, y0 + 0.5), P(x1 - 0.5, y0 + 0.5), P(x1 - 0.5, y1 - 0.5), P(x0 + 0.5, y1 - 0.5)], inn);
    for (let i = 0; i < 18; i++) {
      const p = P(x0 + 0.7 + hash(i, x0, 1) * (x1 - x0 - 1.4), y0 + 0.7 + hash(i, y0, 2) * (y1 - y0 - 1.4));
      g.fillStyle = shade(inn, 0.14);
      g.fillRect(p[0], p[1], 2, 1);
    }
  };
  rug(1.6, 2.2, 6.4, 6.4, '#e9b44c', '#7a2a3a', '#913649');
  ROOM_X.forEach((x0) => rug(x0 + 1.2, 2.3, x0 + 5.8, 5.9, '#e9b44c', '#a93a3a', '#c0504a'));
  rug(5.5, 9, 18.5, 14.4, '#e9b44c', '#3d4f7a', '#4a6196');
  // 벽: 오른쪽(y=0 면) 과 왼쪽(x=0 면)
  const R: Pt[] = [P(0, 0), P(NX, 0), P(NX, 0, WALL), P(0, 0, WALL)];
  const Lw: Pt[] = [P(0, 0), P(0, NY), P(0, NY, WALL), P(0, 0, WALL)];
  poly(g, R, '#f4e6c8');
  poly(g, Lw, '#e2cfa6');
  for (let i = 1; i < NX; i++) line(g, P(i, 0), P(i, 0, WALL), '#e8d8b6');
  for (let i = 1; i < NY; i++) line(g, P(0, i), P(0, i, WALL), '#cfba90');
  poly(g, [P(0, 0), P(NX, 0), P(NX, 0, 16), P(0, 0, 16)], '#c79a63');
  poly(g, [P(0, 0), P(0, NY), P(0, NY, 16), P(0, 0, 16)], '#a97a47');
  line(g, P(0, 0, 16), P(NX, 0, 16), '#8a5a2c');
  line(g, P(0, 0, 17), P(NX, 0, 17), '#e0b985');
  line(g, P(0, 0, 16), P(0, NY, 16), '#7a4f26');
  line(g, P(0, 0, 17), P(0, NY, 17), '#c99a66');
  for (let i = 1; i < NX; i++) line(g, P(i, 0), P(i, 0, 16), '#b1854f');
  for (let i = 1; i < NY; i++) line(g, P(0, i), P(0, i, 16), '#946636');
  poly(g, [P(0, 0), P(NX, 0), P(NX, 0, 3), P(0, 0, 3)], '#7a4f26');
  poly(g, [P(0, 0), P(0, NY), P(0, NY, 3), P(0, 0, 3)], '#6a4220');
  line(g, P(0, 0, WALL), P(NX, 0, WALL), '#fff7e2');
  line(g, P(0, 0, WALL), P(0, NY, WALL), '#f1e4c4');
  line(g, P(0, 0), P(0, 0, WALL), '#b59f72');
  // 창문
  const win = (u0: number, u1: number, ax: boolean) => {
    const q = (u: number, z: number): Pt => (ax ? P(u, 0, z) : P(0, u, z));
    const fr = ax ? '#fff7e2' : '#f1e4c4';
    poly(g, [q(u0 - 0.12, 20), q(u1 + 0.12, 20), q(u1 + 0.12, 49), q(u0 - 0.12, 49)], fr);
    poly(g, [q(u0, 23), q(u1, 23), q(u1, 46), q(u0, 46)], '#8fd3f4');
    poly(g, [q(u0, 32), q(u1, 32), q(u1, 46), q(u0, 46)], '#a8e0f8');
    poly(g, [q(u0, 40), q(u1, 40), q(u1, 46), q(u0, 46)], '#c6eefb');
    line(g, q((u0 + u1) / 2, 23), q((u0 + u1) / 2, 46), fr);
    line(g, q(u0, 34), q(u1, 34), fr);
    const cl = q(u0 + (u1 - u0) * 0.3, 40);
    g.fillStyle = '#ffffff';
    g.fillRect(cl[0], cl[1], 4, 1);
    g.fillRect(cl[0] + 1, cl[1] - 1, 2, 1);
    poly(g, [q(u0 - 0.18, 20), q(u1 + 0.18, 20), q(u1 + 0.18, 18), q(u0 - 0.18, 18)], ax ? '#d9b57c' : '#bd9660');
  };
  const WINR: [number, number][] = [[1.2, 2.6], [5, 6.4], [9.8, 11.2], [13.2, 14.6], [17.8, 19.2], [21.2, 22.6]];
  const WINL: [number, number][] = [[9, 10.4], [12.4, 13.8]];
  WINR.forEach(([a, b]) => win(a, b, true));
  WINL.forEach(([a, b]) => win(a, b, false));
  // 시계(사장실)와 화이트보드(오르면 초록·내리면 빨강)
  const ck = P(3.6, 0, 52);
  disc(g, ck[0], ck[1], 4, '#3a2a1a');
  disc(g, ck[0], ck[1], 3, '#fff7e2');
  line(g, [ck[0], ck[1]], [ck[0], ck[1] - 2], '#3a2a1a');
  line(g, [ck[0], ck[1]], [ck[0] + 2, ck[1]], '#3a2a1a');
  poly(g, [P(0, 5.1, 17), P(0, 6.9, 17), P(0, 6.9, 47), P(0, 5.1, 47)], '#9aa0aa');
  poly(g, [P(0, 5.2, 19), P(0, 6.8, 19), P(0, 6.8, 45), P(0, 5.2, 45)], '#f8f8f4');
  let v = 6;
  for (let k = 0; k < 7; k++) {
    const u = 5.35 + k * 0.2;
    const nv = Math.max(2, Math.min(17, v + (hash(k, 4, 8) > 0.45 ? 2 : -2) + (k > 4 ? 1 : 0)));
    const zb = 22 + Math.min(v, nv);
    const zt = 22 + Math.max(v, nv) + 1;
    const col = nv >= v ? '#2ecc71' : '#e74c3c';
    const a = P(0, u, zt);
    const b = P(0, u, zb);
    line(g, [a[0], a[1] - 2], [b[0], b[1] + 2], shade(col, -0.2));
    g.fillStyle = col;
    g.fillRect(a[0] - 1, a[1], 2, Math.max(2, b[1] - a[1]));
    v = nv;
  }
  // 햇빛
  g.globalAlpha = 0.13;
  WINR.forEach(([u0, u1]) => poly(g, [P(u0, 0), P(u1, 0), P(Math.min(NX, u1 + 2.6), 3.6), P(Math.min(NX, u0 + 2.6), 3.6)], '#fff3b8'));
  WINL.forEach(([u0, u1]) => poly(g, [P(0, u0), P(0, u1), P(3.4, u1 + 1.4), P(3.4, u0 + 1.4)], '#fff3b8'));
  g.globalAlpha = 1;
  // 바닥 두께
  const A = P(0, NY), B = P(NX, NY), C = P(NX, 0);
  poly(g, [A, B, [B[0], B[1] + 8], [A[0], A[1] + 8]], '#6a4a33');
  poly(g, [B, C, [C[0], C[1] + 8], [B[0], B[1] + 8]], '#4e3523');
  line(g, A, B, '#2b1d1a');
  line(g, B, C, '#2b1d1a');
  line(g, [A[0], A[1] + 8], [B[0], B[1] + 8], '#2b1d1a');
  line(g, [B[0], B[1] + 8], [C[0], C[1] + 8], '#2b1d1a');
  line(g, A, [A[0], A[1] + 8], '#2b1d1a');
  line(g, C, [C[0], C[1] + 8], '#2b1d1a');
  return c;
}

// ---------- 가구 그리기 ----------
function monitor(g: Ctx, cx: number, by: number, i: number, tt: number, big = false) {
  const w = big ? 8 : 6;
  g.fillStyle = '#2b2f3a';
  g.fillRect(cx - w, by - 11, w * 2, 9);
  g.fillStyle = '#0f2236';
  g.fillRect(cx - w + 1, by - 10, w * 2 - 2, 7);
  let pv: number | null = null;
  for (let k = 0; k < w * 2 - 2; k++) {
    const v = Math.max(0, Math.min(6, Math.round(2.5 + Math.sin(tt * 0.9 + i * 1.7 + k * 0.8) * 1.8 + k * 0.18)));
    g.fillStyle = pv === null || v >= pv ? '#4be08a' : '#ff6b6b'; // 오르면 초록, 내리면 빨강
    g.fillRect(cx - w + 1 + k, by - 4 - v, 1, 1);
    pv = v;
  }
  g.fillStyle = '#6b7280';
  g.fillRect(cx - 1, by - 2, 2, 2);
  g.fillRect(cx - 3, by, 6, 1);
  g.fillStyle = '#ece5d4';
  g.fillRect(cx - 5, by + 2, 9, 2);
  g.fillStyle = '#b9b2a2';
  g.fillRect(cx - 4, by + 3, 7, 1);
}
function drawFurn(g: Ctx, b: Furn, i: number, tt: number) {
  const { x, y, w, d, h } = b;
  if (b.tag === 'desk') {
    box3(g, x, y, w, d, h, WOOD);
    const c = P(x + w / 2, y + d / 2, h);
    monitor(g, c[0], c[1] - 1, i, tt);
    const m = P(x + 1.0, y + 0.35, h);
    g.fillStyle = '#f4efe4';
    g.fillRect(m[0], m[1] - 3, 3, 3);
    g.fillStyle = '#c0392b';
    g.fillRect(m[0], m[1] - 3, 3, 1);
  } else if (b.tag === 'bdesk') {
    box3(g, x, y, w, d, h, BOSSW);
    const c = P(x + w / 2, y + d / 2, h);
    monitor(g, c[0], c[1] - 1, 7, tt, true);
    const l = P(x + 0.4, y + 0.3, h);
    g.fillStyle = '#f5b731';
    g.fillRect(l[0], l[1] - 6, 3, 2);
    g.fillStyle = '#6b7280';
    g.fillRect(l[0] + 1, l[1] - 4, 1, 4);
    const nm = P(x + 1.9, y + 0.5, h);
    g.fillStyle = '#f5b731';
    g.fillRect(nm[0], nm[1] - 2, 5, 2);
  } else if (b.tag === 'table') {
    box3(g, x, y, w, d, h, DARKW);
    const q = P(x + 1.1, y + 1.1, h);
    disc(g, q[0], q[1] - 3, 2, '#e6739f');
    g.fillStyle = '#4f9d4f';
    g.fillRect(q[0] - 1, q[1] - 1, 2, 3);
    for (const [u, v] of [[0.4, 0.5], [1.5, 0.4], [0.5, 1.6], [1.5, 1.6]]) {
      const p = P(x + u, y + v, h);
      g.fillStyle = '#fffaf0';
      g.fillRect(p[0] - 2, p[1] - 1, 5, 2);
      g.fillStyle = '#d8cdb5';
      g.fillRect(p[0] - 2, p[1] + 1, 5, 1);
    }
  } else if (b.tag === 'shelf') {
    box3(g, x, y, w, d, h, SHELF);
    const xr = x + w;
    for (let r = 0; r < 4; r++) {
      const z0 = 4 + r * 8;
      const z1 = z0 + 7;
      poly(g, [P(xr, y + 0.08, z0), P(xr, y + d - 0.08, z0), P(xr, y + d - 0.08, z1), P(xr, y + 0.08, z1)], '#5a3a1e');
      for (let yy = y + 0.12, k = 0; yy < y + d - 0.2; k++) {
        const bw = 0.07 + hash(r, k, 3) * 0.07;
        const bh = 3 + Math.floor(hash(r, k, 5) * 4);
        const col = ['#c0392b', '#2980b9', '#27ae60', '#f1c40f', '#8e44ad', '#e67e22'][Math.floor(hash(r, k, 7) * 6)];
        poly(g, [P(xr, yy, z0), P(xr, yy + bw, z0), P(xr, yy + bw, z0 + bh), P(xr, yy, z0 + bh)], col);
        line(g, P(xr, yy, z0 + bh), P(xr, yy + bw, z0 + bh), shade(col, 0.35));
        yy += bw + 0.012;
      }
    }
  } else if (b.tag === 'pot') {
    box3(g, x + 0.1, y + 0.1, 0.4, 0.4, 5, POTC);
    const c = P(x + 0.3, y + 0.3, 5);
    ([[-4, -5, 5, '#2f7d46'], [4, -6, 5, '#2f7d46'], [0, -10, 5, '#3f9d56'], [-3, -9, 3, '#57bd70'], [3, -4, 3, '#3f9d56']] as [number, number, number, string][]).forEach(([a, e, r, col]) => disc(g, c[0] + a, c[1] + e, r, col));
    g.fillStyle = '#8fe0a0';
    g.fillRect(c[0] - 3, c[1] - 12, 2, 1);
    g.fillRect(c[0] + 3, c[1] - 9, 2, 1);
  } else if (b.tag === 'sofa') {
    box3(g, x, y, w, 0.35, 18, RED);
    box3(g, x, y + 0.35, w, 0.85, 8, RED);
    box3(g, x, y + 0.35, 0.3, 0.85, 13, RED);
    box3(g, x + w - 0.3, y + 0.35, 0.3, 0.85, 13, RED);
    const p = P(x + 1.1, y + 0.8, 8);
    g.fillStyle = '#f5b731';
    g.fillRect(p[0] - 1, p[1] - 3, 5, 4);
    g.fillStyle = '#fbd56f';
    g.fillRect(p[0] - 1, p[1] - 3, 5, 1);
  } else if (b.tag === 'cooler') {
    box3(g, x, y, w, d, h, { t: '#e6ecf2', l: '#b9c3cf', r: '#9eaab8', o: '#2f3a47', hi: '#ffffff' });
    const c = P(x + w / 2, y + d / 2, h);
    disc(g, c[0], c[1] - 5, 4, '#7ec8f0');
    g.fillStyle = '#cfeeff';
    g.fillRect(c[0] - 2, c[1] - 8, 2, 2);
    g.fillStyle = '#2f3a47';
    g.fillRect(c[0] - 4, c[1] - 1, 9, 1);
  } else if (b.tag === 'tv') {
    box3(g, x, y, w, d, h, { t: '#3a3f4d', l: '#262a35', r: '#1d2029', o: '#0f1117', hi: '#59607a' });
    const yy = y + d;
    poly(g, [P(x + 0.15, yy, 6), P(x + w - 0.15, yy, 6), P(x + w - 0.15, yy, h - 3), P(x + 0.15, yy, h - 3)], '#0f2236');
    // 전광판: 오늘 지수 등락 (오르면 초록, 내리면 빨강). 시세가 없으면 빈 화면
    TV_BARS.forEach((p, k) => {
      const u = x + 0.35 + k * 0.3;
      const hgt = Math.min(14, 2 + Math.round(Math.abs(p) * 5));
      const a = P(u, yy, 8);
      const e = P(u, yy, 8 + hgt);
      g.fillStyle = p > 0 ? '#4be08a' : p < 0 ? '#ff6b6b' : '#9aa3b8';
      g.fillRect(a[0], e[1], 3, Math.max(1, a[1] - e[1]));
    });
    const lg = P(x + w / 2, yy, h - 1);
    g.fillStyle = '#f5b731';
    g.fillRect(lg[0] - 6, lg[1], 12, 1);
  }
}
const bboxOf = (b: { x: number; y: number; w: number; d: number; h: number }): [number, number, number, number] => {
  const pts: Pt[] = [];
  for (const [xx, yy] of [[b.x, b.y], [b.x + b.w, b.y], [b.x + b.w, b.y + b.d], [b.x, b.y + b.d]]) for (const z of [0, b.h]) pts.push(P(xx, yy, z));
  return [Math.min(...pts.map((p) => p[0])), Math.min(...pts.map((p) => p[1])), Math.max(...pts.map((p) => p[0])), Math.max(...pts.map((p) => p[1]))];
};
function drawWall(g: Ctx, w: Wall) {
  if (w.post) {
    box3(g, w.x, w.y, w.w, w.d, w.h, POST);
    return;
  }
  box3(g, w.x, w.y, w.w, w.d, w.h, DARKW);
  g.globalAlpha = 0.55;
  box3(g, w.x, w.y, w.w, w.d, 10, GLASS, w.h);
  g.globalAlpha = 1;
}

// ---------- 게임 ----------
type Ant = { id: string; team: number; idx: number; n: string; s: string; c: number; sp: HTMLCanvasElement[]; x: number; y: number; path: Pt[]; home: Pt; say: string; work: boolean; halted: boolean; job: string };
type Hot = { target: Target; stand: Pt; at: Pt; label: string; box: [number, number, number, number] | null };
type Meet = { phase: 'idle' | 'go' | 'talk' | 'back'; log: LogLine[]; line: [Ant, Ant] | null; timer: number };

export function createGame(cv: HTMLCanvasElement, ui: HTMLCanvasElement, hooks: Hooks) {
  const X = cv.getContext('2d')!;
  const U = ui.getContext('2d')!;
  const { F, walls, blk, seats } = buildWorld();
  const world = bakeWorld();
  let outfit = '#2980b9';
  let meSp = [0, 1, 2].map((f) => bossSprite(outfit, f));
  const me = { x: 2.5, y: 4.5, path: [] as Pt[], moving: false };
  let ants: Ant[] = [];
  let teams: GTeam[] = [];
  const meet: Meet[] = Array.from({ length: SLOTS }, () => ({ phase: 'idle', log: [], line: null, timer: 0 }));
  function setTeams(list: GTeam[]) {
    teams = list.slice(0, SLOTS);
    const old = new Map(ants.map((a) => [a.id, a]));
    ants = [];
    teams.forEach((t, team) =>
      t.members.slice(0, HOMES.length).forEach((m, idx) => {
        const hx = ROOM_X[team] + HOMES[idx][0];
        const hy = HOMES[idx][1];
        const prev = old.get(m.id);
        if (prev && prev.team === team && prev.idx === idx) {
          prev.n = m.n;
          prev.work = t.on;
          prev.halted = t.halted;
          prev.job = m.job ?? '';
          ants.push(prev);
          return;
        }
        ants.push({ id: m.id, team, idx, n: m.n, s: m.s, c: m.c, sp: [0, 1, 2].map((f) => antSprite({ s: m.s, c: m.c }, f)), x: hx + 0.5, y: hy + 0.5, path: [], home: [hx, hy], say: '', work: t.on, halted: t.halted, job: m.job ?? '' });
      }),
    );
  }
  const hots: Hot[] = [];
  F.forEach((f) => {
    if (f.tag === 'bdesk') hots.push({ target: { t: 'pc' }, stand: [4, 3], at: [4, 2], label: '컴퓨터 열기', box: bboxOf(f) });
    if (f.team !== undefined && f.tag === 'table') hots.push({ target: { t: 'table', team: f.team }, stand: [ROOM_X[f.team] + 1, 3], at: [ROOM_X[f.team] + 3, 4], label: '회의 탁자', box: bboxOf(f) });
    if (f.team !== undefined && f.tag === 'shelf') hots.push({ target: { t: 'shelf', team: f.team }, stand: [ROOM_X[f.team] + 1, 4], at: [ROOM_X[f.team] + 1, 4], label: '연결 책장', box: bboxOf(f) });
  });
  const free = (x: number, y: number, ant: boolean) => x >= 0 && y >= 0 && x < NX && y < NY && !blk.has(x + ',' + y) && (ant || !seats.has(x + ',' + y));
  const cellOf = (e: { x: number; y: number }): Pt => [Math.min(NX - 1, Math.max(0, Math.floor(e.x))), Math.min(NY - 1, Math.max(0, Math.floor(e.y)))];
  function bfs(a: Pt, b: Pt, ant: boolean): Pt[] | null {
    const k = (x: number, y: number) => x + ',' + y;
    const q: Pt[] = [a];
    const pr: Record<string, Pt | null> = { [k(a[0], a[1])]: null };
    while (q.length) {
      const c = q.shift()!;
      if (c[0] === b[0] && c[1] === b[1]) break;
      for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const n: Pt = [c[0] + dx, c[1] + dy];
        if (k(n[0], n[1]) in pr) continue;
        if (!free(n[0], n[1], ant) && !(ant && n[0] === b[0] && n[1] === b[1])) continue;
        pr[k(n[0], n[1])] = c;
        q.push(n);
      }
    }
    if (!(k(b[0], b[1]) in pr)) return null;
    const out: Pt[] = [];
    let c: Pt | null = b;
    while (c) {
      out.unshift(c);
      c = pr[k(c[0], c[1])];
    }
    return out.slice(1).map(([x, y]) => [x + 0.5, y + 0.5] as Pt);
  }
  const stepTo = (e: { x: number; y: number; path: Pt[] }, dt: number, v: number) => {
    if (!e.path.length) return false;
    const [tx, ty] = e.path[0];
    const dx = tx - e.x, dy = ty - e.y;
    const d = Math.hypot(dx, dy);
    const st = v * dt;
    if (d <= st) {
      e.x = tx;
      e.y = ty;
      e.path.shift();
    } else {
      e.x += (dx / d) * st;
      e.y += (dy / d) * st;
    }
    return true;
  };

  // 회의 재생: 서버에 남은 진짜 회의 말을 개미들이 탁자에서 차례로 말한다
  const timers = new Set<number>();
  const later = (fn: () => void, ms: number) => {
    const id = window.setTimeout(() => {
      timers.delete(id);
      fn();
    }, ms);
    timers.add(id);
  };
  const teamAnts = (team: number) => ants.filter((a) => a.team === team);
  const brief = (t: string) => (t.length > 70 ? t.slice(0, 68) + '…' : t);
  function replay(team: number, lines: Line[], edges: Edge[], report = ''): boolean {
    const m = meet[team];
    const mine = teamAnts(team);
    if (m.phase !== 'idle' || !mine.length || !lines.length) return false;
    m.log = [];
    m.phase = 'go';
    mine.forEach((a, i) => {
      a.say = '';
      a.path = bfs(cellOf(a), [ROOM_X[team] + MEET[i % MEET.length][0], MEET[i % MEET.length][1]], true) ?? [];
    });
    hooks.onLog(team, m.log, m.phase);
    const wait = () => {
      if (m.phase !== 'go') return;
      if (mine.some((a) => a.path.length)) return later(wait, 200);
      m.phase = 'talk';
      let j = 0;
      const next = (): void => {
        mine.forEach((a) => (a.say = ''));
        if (j >= lines.length) {
          m.line = null;
          m.phase = 'back';
          const mgr = report ? mine.find((x) => x.s === 'go') : undefined;
          mine.forEach((a) => (a.path = a === mgr ? [] : bfs(cellOf(a), a.home, true) ?? []));
          hooks.onLog(team, m.log, m.phase);
          const back = () => {
            if (mine.some((a) => a.path.length)) return later(back, 200);
            m.phase = 'idle';
            mine.forEach((a) => {
              a.x = a.home[0] + 0.5;
              a.y = a.home[1] + 0.5;
            });
            hooks.onLog(team, m.log, m.phase);
          };
          if (!mgr) return back();
          // 결정자는 결과를 들고 사장실로 보고하러 간다
          mgr.path = bfs(cellOf(mgr), BOSS_FRONT, true) ?? [];
          const arrive = (): void => {
            if (mgr.path.length) return later(arrive, 200);
            mgr.say = brief(report);
            later(() => {
              mgr.say = '';
              mgr.path = bfs(cellOf(mgr), mgr.home, true) ?? [];
              back();
            }, 4200);
          };
          return arrive();
        }
        const L = lines[j++];
        const a = mine.find((x) => x.id === L.id);
        if (!a) return next();
        a.say = brief(L.text);
        const ed = edges.find((e) => e.from === L.id);
        const to = ed ? mine.find((x) => x.id === ed.to) : undefined;
        m.line = to ? [a, to] : null;
        m.log = [...m.log, [a.n, L.text]];
        hooks.onLog(team, m.log, m.phase);
        later(next, Math.min(5000, 1800 + L.text.length * 40));
      };
      next();
    };
    wait();
    return true;
  }

  // 화면
  let inset = 0, VW = 480, VH = 270, Z = 3, DPR = 1, camx = 0, camy = 0, tt = 0, last = 0, raf = 0;
  function resize(cssW: number, cssH: number, dpr: number) {
    DPR = dpr;
    Z = Math.max(2, Math.floor(Math.min(cssW / WW, cssH / WH))); // 사무실 전체가 들어가는 가장 큰 배율 (작은 화면은 2배 + 따라가기)
    VW = Math.ceil(cssW / Z);
    VH = Math.ceil(cssH / Z);
    cv.width = VW;
    cv.height = VH;
    cv.style.width = VW * Z + 'px';
    cv.style.height = VH * Z + 'px';
    ui.width = Math.round(cssW * dpr);
    ui.height = Math.round(cssH * dpr);
    ui.style.width = cssW + 'px';
    ui.style.height = cssH + 'px';
    const [sx, sy] = P(me.x, me.y);
    camx = sx - VW / 2;
    camy = sy - VH / 2;
  }
  const shadow = (sx: number, sy: number) => {
    X.globalAlpha = 0.3;
    X.fillStyle = '#000';
    X.fillRect(sx - 6, sy - 1, 12, 2);
    X.fillRect(sx - 4, sy - 2, 8, 1);
    X.fillRect(sx - 4, sy + 1, 8, 1);
    X.globalAlpha = 1;
  };
  // 사장은 사용자가 움직이지 않는다. 컴퓨터를 쓸 일이 생기면 스스로 걸어가고, 한가하면 사무실을 돌아다닌다.
  let onArrive: (() => void) | null = null;
  let busy = false;
  let roamT = 3;
  let speed = 5;
  const PC_STAND: Pt = [4, 3];
  const BOSS_FRONT: Pt = [3, 4];
  const ROAM: Pt[] = [[2, 6], [4, 5], [3, 10], [11, 10], [19, 10], [12, 6], [20, 6], [5, 9]];
  function goPc(cb: () => void): boolean {
    const p = bfs(cellOf(me), PC_STAND, false);
    if (!p || !p.length) return false;
    me.path = p;
    speed = Math.max(5, p.length / 1.8); // 어디서 출발해도 2초 안에 도착
    onArrive = cb;
    return true;
  }
  const atPc = () => Math.hypot(PC_STAND[0] + 0.5 - me.x, PC_STAND[1] + 0.5 - me.y) < 0.6;
  function cancelWalk() {
    me.path = [];
    onArrive = null;
  }
  function click(e: PointerEvent) {
    const r = cv.getBoundingClientRect();
    const wx = ((e.clientX - r.left) / r.width) * VW + camx;
    const wy = ((e.clientY - r.top) / r.height) * VH + camy;
    for (const a of ants) {
      const [sx, sy] = P(a.x, a.y);
      if (Math.abs(wx - sx) < 11 && wy > sy - 23 && wy < sy + 4) return hooks.onInteract({ t: 'ant', team: a.team, idx: a.idx });
    }
    for (const h of hots) {
      const bb = h.box!;
      if (wx >= bb[0] && wx <= bb[2] && wy >= bb[1] - 6 && wy <= bb[3]) return hooks.onInteract(h.target);
    }
  }

  const tag = (text: string, sx: number, sy: number, accent = '#f5b731') => {
    const s = Z * DPR;
    const fs = 11.5 * DPR;
    U.font = `400 ${fs}px Jua, 'Noto Sans KR', sans-serif`;
    U.textAlign = 'center';
    U.textBaseline = 'middle';
    const w = U.measureText(text).width + 10 * DPR;
    const h = fs + 6 * DPR;
    const x = (sx - camx) * s - w / 2;
    const y = (sy - camy) * s - h / 2;
    U.fillStyle = '#2b1d2e';
    U.fillRect(x - 2 * DPR, y - 2 * DPR, w + 4 * DPR, h + 4 * DPR);
    U.fillStyle = accent;
    U.fillRect(x, y, w, h);
    U.fillStyle = '#2b1d2e';
    U.fillText(text, x + w / 2, y + h / 2 + DPR * 0.5);
  };
  const bubble = (a: Ant) => {
    const s = Z * DPR;
    const [sx, sy] = P(a.x, a.y);
    const fs = 12.5 * DPR;
    U.font = `700 ${fs}px "Noto Sans KR", sans-serif`;
    const maxw = 150 * DPR;
    const ls = [''];
    a.say.split(' ').forEach((w) => {
      const t = ls[ls.length - 1] ? ls[ls.length - 1] + ' ' + w : w;
      if (U.measureText(t).width > maxw) ls.push(w);
      else ls[ls.length - 1] = t;
    });
    const pad = 7 * DPR, lh = fs * 1.35, bd = 2 * DPR;
    const bw = Math.max(...ls.map((l) => U.measureText(l).width)) + pad * 2;
    const bh = ls.length * lh + pad * 2 - fs * 0.1;
    const ax0 = (sx - camx) * s;
    const bx = Math.max(bd + 2, Math.min(ui.width - bw - bd - 2, ax0 - bw / 2));
    let by = (sy - 24 - camy) * s - bh - 7 * DPR;
    if (by < bd + 2) by = bd + 2;
    U.fillStyle = '#2b1d2e';
    U.fillRect(bx - bd, by - bd, bw + bd * 2, bh + bd * 2);
    const ax = Math.max(bx + 6 * DPR, Math.min(bx + bw - 12 * DPR, ax0 - 3 * DPR));
    U.fillRect(ax - bd, by + bh, 6 * DPR + bd * 2, 6 * DPR);
    U.fillStyle = '#fffaf0';
    U.fillRect(bx, by, bw, bh);
    U.fillRect(ax, by + bh, 6 * DPR, 5 * DPR);
    U.fillStyle = '#2b1d2e';
    U.textAlign = 'left';
    U.textBaseline = 'top';
    ls.forEach((l, i) => U.fillText(l, bx + pad, by + pad + i * lh));
  };

  function drawChar(sps: HTMLCanvasElement[], e: { x: number; y: number }, moving: boolean, nod = 0) {
    const [sx, sy] = P(e.x, e.y);
    const f = moving ? [0, 1, 0, 2][Math.floor(tt * 8) % 4] : 0;
    const bob = (moving && f === 0 ? 1 : 0) + nod;
    const sp = sps[f];
    X.drawImage(sp, sx - 8, sy - sp.height + 1 - bob);
  }
  function render() {
    // 카메라: 회의가 있으면 그 방, 아니면 사장을 따라간다. 사무실 전체가 들어오면 가운데에 둔다
    const ins = inset / Z;
    const vw = VW - ins;
    let fx: Pt = [me.x, me.y];
    meet.forEach((m, t) => {
      if (m.phase !== 'idle') fx = [ROOM_X[t] + 3, 4];
    });
    const [mx, my] = P(fx[0], fx[1], 8);
    const tx = WW <= vw ? -(ins + (vw - WW) / 2) : Math.max(-ins, Math.min(WW - VW, mx - ins - vw / 2));
    const ty = WH <= VH ? (WH - VH) / 2 : Math.max(0, Math.min(WH - VH, my - VH / 2));
    camx += (tx - camx) * 0.15;
    camy += (ty - camy) * 0.15;
    camx = Math.round(camx * 2) / 2;
    camy = Math.round(camy * 2) / 2;
    camx = Math.round(camx);
    camy = Math.round(camy);
    X.setTransform(1, 0, 0, 1, 0, 0);
    X.fillStyle = '#2b2540';
    X.fillRect(0, 0, VW, VH);
    X.setTransform(1, 0, 0, 1, -camx, -camy);
    X.drawImage(world, 0, 0);
    F.forEach((b) => {
      X.globalAlpha = 0.2;
      const x1 = Math.min(NX, b.x + b.w + 0.4), y1 = Math.min(NY, b.y + b.d + 0.4);
      poly(X, [P(b.x + 0.1, b.y + 0.1), P(x1, b.y + 0.1), P(x1, y1), P(b.x + 0.1, y1)], '#000');
      X.globalAlpha = 1;
    });
    ants.forEach((a) => {
      const [sx, sy] = P(a.x, a.y);
      shadow(sx, sy);
    });
    {
      const [sx, sy] = P(me.x, me.y);
      shadow(sx, sy);
    }
    const ents: { d: number; f: () => void }[] = [
      ...F.map((b, i) => ({ d: b.x + b.w / 2 + b.y + b.d / 2, f: () => drawFurn(X, b, i, tt) })),
      ...walls.map((w) => ({ d: w.x + w.w / 2 + w.y + w.d / 2, f: () => drawWall(X, w) })),
      ...ants.map((a) => ({ d: a.x + a.y + 0.01, f: () => drawChar(a.sp, a, a.path.length > 0, a.work && !a.say && !a.path.length && meet[a.team].phase === 'idle' ? (Math.floor(tt * 1.4 + a.idx * 0.7) % 2 ? 1 : 0) : 0) })),
      { d: me.x + me.y + 0.02, f: () => drawChar(meSp, me, me.moving) },
    ];
    ents.sort((a, b) => a.d - b.d).forEach((e) => e.f());
    meet.forEach((m) => {
      if (!m.line) return;
      const [a, b] = m.line;
      const pa = P(a.x, a.y, 18), pb = P(b.x, b.y, 18);
      const n = Math.max(Math.abs(pb[0] - pa[0]), Math.abs(pb[1] - pa[1]), 1);
      for (let i = 0; i <= n; i++) {
        if ((i + Math.floor(tt * 14)) % 5 < 3) {
          const x = Math.round(pa[0] + ((pb[0] - pa[0]) * i) / n);
          const y = Math.round(pa[1] + ((pb[1] - pa[1]) * i) / n);
          X.fillStyle = '#2b1d2e';
          X.fillRect(x, y + 1, 2, 2);
          X.fillStyle = '#ffd34d';
          X.fillRect(x, y, 2, 2);
        }
      }
    });
    X.setTransform(1, 0, 0, 1, 0, 0);
    // 글자 층
    U.setTransform(1, 0, 0, 1, 0, 0);
    U.clearRect(0, 0, ui.width, ui.height);
    const s = Z * DPR;
    for (const [text, x, wz] of [['사장실', 4, 0], ...teams.map((t, i) => [t.name, ROOM_X[i] + 3, 0] as [string, number, number])] as [string, number, number][]) {
      const p = P(x, wz, 40);
      tag(text, p[0], p[1]);
    }
    teams.forEach((t, i) => {
      if (!t.plate) return;
      const p = P(ROOM_X[i] + 3, 0, 40);
      tag(t.plate, p[0], p[1] + 8, '#fff7e2');
    });
    if (TV_TEXT) {
      const p = P(8.5, 8.6, 38);
      tag(TV_TEXT, p[0], p[1], '#cfeeff');
    }
    // 가만히 있는 팀은 한 번에 한 마리씩 지금 하는 일을 말풍선 없이 작게 보여 준다
    teams.forEach((t, ti) => {
      const mine = ants.filter((a) => a.team === ti && a.job && a.work && !a.say && !a.path.length);
      if (!mine.length || meet[ti].phase !== 'idle') return;
      const a = mine[Math.floor(tt / 3) % mine.length];
      const [sx, sy] = P(a.x, a.y);
      tag(a.job, sx, sy - 24, '#fff7e2');
    });
    ants.forEach((a) => {
      if (a.say) bubble(a);
      else if (a.halted && !a.path.length) {
        const [sx, sy] = P(a.x, a.y);
        U.font = `700 ${10 * DPR}px "Noto Sans KR", sans-serif`;
        U.textAlign = 'left';
        U.textBaseline = 'bottom';
        U.fillStyle = '#fff7e2';
        U.fillText(Math.floor(tt * 0.8) % 2 ? 'Zz' : 'zZ', (sx + 4 - camx) * s, (sy - 20 - camy) * s);
      }
    });
    {
      const [sx, sy] = P(me.x, me.y);
      U.font = `700 ${11 * DPR}px "Noto Sans KR", sans-serif`;
      U.textAlign = 'center';
      U.textBaseline = 'bottom';
      U.lineWidth = 3 * DPR;
      U.strokeStyle = '#2b1d2e';
      U.strokeText('나', (sx - camx) * s, (sy - 19 - camy) * s);
      U.fillStyle = '#fff7e2';
      U.fillText('나', (sx - camx) * s, (sy - 19 - camy) * s);
    }
  }
  function loop(ts: number) {
    const dt = Math.min(0.1, (ts - last) / 1000 || 0);
    last = ts;
    tt += dt;
    // 사장은 컴퓨터로 걸어갈 때만 움직인다
    me.moving = false;
    if (me.path.length) {
      me.moving = stepTo(me, dt, speed);
      if (!me.path.length && onArrive) {
        const cb = onArrive;
        onArrive = null;
        cb();
      }
    }
    if (!me.path.length && !onArrive && !busy) {
      roamT -= dt;
      if (roamT <= 0) {
        roamT = 5 + Math.random() * 7;
        const c = ROAM[Math.floor(Math.random() * ROAM.length)];
        const p = bfs(cellOf(me), c, false);
        if (p && p.length) {
          me.path = p;
          speed = 2.4;
        }
      }
    }
    ants.forEach((a) => stepTo(a, dt, 2.8));
    render();
    raf = requestAnimationFrame(loop);
  }
  cv.addEventListener('pointerdown', click);
  raf = requestAnimationFrame(loop);

  return {
    resize,
    setTeams,
    setBusy(b: boolean) {
      busy = b;
    },
    setInset(px: number) {
      inset = px;
    },
    replay,
    goPc,
    atPc,
    cancelWalk,
    say(team: number, idx: number, text: string) {
      const a = ants.find((x) => x.team === team && x.idx === idx);
      if (!a) return;
      a.say = text;
      later(() => {
        if (a.say === text && meet[team].phase === 'idle') a.say = '';
      }, 2600);
    },
    phase: (team: number) => meet[team].phase,
    log: (team: number) => meet[team].log,
    destroy() {
      cancelAnimationFrame(raf);
      timers.forEach((t) => clearTimeout(t));
      cv.removeEventListener('pointerdown', click);
    },
  };
}
export { COL, SEAT };
