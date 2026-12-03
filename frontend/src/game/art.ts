// 도트 그리기 도구: 다각형·선·원·상자와 캐릭터 도트 (색은 모두 코드로 직접 찍는다)
export type Ctx = CanvasRenderingContext2D;
export type Pt = [number, number];
export type Col = { t: string; l: string; r: string; o: string; hi: string };

export const NX = 24;
export const NY = 16;
export const WALL = 56;
export const OX = NY * 16 + 8;
export const OY = WALL + 8;

/** 칸 좌표(x,y,높이z) → 화면 도트 좌표 */
export const P = (x: number, y: number, z = 0): Pt => [Math.round(OX + (x - y) * 16), Math.round(OY + (x + y) * 8 - z)];
/** 화면 도트 좌표 → 바닥 칸 좌표 */
export const unP = (sx: number, sy: number): Pt => {
  const a = (sx - OX) / 16;
  const b = (sy - OY) / 8;
  return [(a + b) / 2, (b - a) / 2];
};

const hx = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
export const mix = (a: string, b: string, t: number) => {
  const A = hx(a);
  const B = hx(b);
  return '#' + A.map((v, i) => Math.round(v + (B[i] - v) * t).toString(16).padStart(2, '0')).join('');
};
export const shade = (h: string, f: number) => (f < 0 ? mix(h, '#000000', -f) : mix(h, '#ffffff', f));
export const hash = (a: number, b: number, c: number) => (((a * 73856093) ^ (b * 19349663) ^ (c * 83492791)) >>> 0) / 4294967296;
export const lerp = (a: Pt, b: Pt, t: number): Pt => [Math.round(a[0] + (b[0] - a[0]) * t), Math.round(a[1] + (b[1] - a[1]) * t)];

/** 가장자리가 번지지 않는 다각형 채우기 */
export function poly(g: Ctx, pts: Pt[], col: string) {
  g.fillStyle = col;
  const ys = pts.map((p) => p[1]);
  const y0 = Math.floor(Math.min(...ys));
  const y1 = Math.ceil(Math.max(...ys));
  for (let y = y0; y < y1; y++) {
    const yy = y + 0.5;
    const xs: number[] = [];
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i];
      const b = pts[(i + 1) % pts.length];
      if ((a[1] <= yy && b[1] > yy) || (b[1] <= yy && a[1] > yy)) xs.push(a[0] + ((yy - a[1]) / (b[1] - a[1])) * (b[0] - a[0]));
    }
    xs.sort((p, q) => p - q);
    for (let i = 0; i + 1 < xs.length; i += 2) {
      const x0 = Math.round(xs[i]);
      const x1 = Math.round(xs[i + 1]);
      if (x1 > x0) g.fillRect(x0, y, x1 - x0, 1);
    }
  }
}
export function line(g: Ctx, a: Pt, b: Pt, col: string) {
  g.fillStyle = col;
  let [x0, y0] = a;
  const [x1, y1] = b;
  const dx = Math.abs(x1 - x0);
  const dy = -Math.abs(y1 - y0);
  const sx = x0 < x1 ? 1 : -1;
  const sy = y0 < y1 ? 1 : -1;
  let e = dx + dy;
  for (;;) {
    g.fillRect(x0, y0, 1, 1);
    if (x0 === x1 && y0 === y1) break;
    const e2 = 2 * e;
    if (e2 >= dy) {
      e += dy;
      x0 += sx;
    }
    if (e2 <= dx) {
      e += dx;
      y0 += sy;
    }
  }
}
export function disc(g: Ctx, cx: number, cy: number, r: number, col: string) {
  g.fillStyle = col;
  for (let y = -r; y <= r; y++) {
    const w = Math.round(Math.sqrt(r * r - y * y + 0.5));
    g.fillRect(cx - w, cy + y, w * 2 + 1, 1);
  }
}
export function box3(g: Ctx, x: number, y: number, w: number, d: number, h: number, c: Col, z0 = 0) {
  const z = z0 + h;
  const A = P(x, y, z), B = P(x + w, y, z), C = P(x + w, y + d, z), D = P(x, y + d, z);
  const b0 = P(x + w, y, z0), c0 = P(x + w, y + d, z0), d0 = P(x, y + d, z0);
  poly(g, [D, C, c0, d0], c.l);
  poly(g, [B, C, c0, b0], c.r);
  poly(g, [A, B, C, D], c.t);
  line(g, D, C, c.hi);
  line(g, C, B, c.hi);
  line(g, D, d0, c.o);
  line(g, C, c0, c.o);
  line(g, B, b0, c.o);
  line(g, d0, c0, c.o);
  line(g, c0, b0, c.o);
  line(g, A, B, c.o);
  line(g, A, D, c.o);
}

// ---------- 캐릭터 (왼쪽 절반만 적고 거울로 붙인다) ----------
const mir = (h: string) => h + [...h].reverse().join('');
function paint(g: Ctx, rows: string[], pal: Record<string, string>, ox: number, oy: number) {
  rows.forEach((r, y) => [...r].forEach((ch, x) => {
    if (ch !== '.' && pal[ch]) {
      g.fillStyle = pal[ch];
      g.fillRect(ox + x, oy + y, 1, 1);
    }
  }));
}
export const COL = ['#c0392b', '#d35400', '#b7950b', '#27ae60', '#16a085', '#2980b9', '#8e44ad', '#5d4037'];
export const SEAT: Record<string, string> = { find: '찾기', dig: '따지기', no: '반대', go: '결정' };
const ABASE = ['..oo....', '...o....', '....oooo', '...obbbb', '..obllbb', '..obkwbb', '..obkwbb', '..obbbbb', '..obpbbb', '...obbmm', '....oooo', '....oddd', '..obdbbb', '..obdbll', '...obbbb', '....oddd'];
const FEET = [['....oo....oo....', '...ooo....ooo...'], ['....oo....oo....', '..........ooo...'], ['....oo....oo....', '...ooo..........']];
const HATS: Record<string, { y: number; r: string[]; p: Record<string, string> }> = {
  find: { y: 1, r: ['....oooo', '...ossss', '.oosssrr', '.ossssss'], p: { o: '#6b4a2a', s: '#f1d58a', r: '#c0392b' } },
  dig: { y: 4, r: ['....gggg', '....g..g', '....g..g', '....gggg'], p: { g: '#2b1d2e' } },
  no: { y: 1, r: ['....oooo', '...oyyyy', '..oyyyyy', '..oooooo'], p: { o: '#8a6d12', y: '#f7c52b' } },
  go: { y: 0, r: ['....o..o', '....occo', '....ocjc', '....oooo'], p: { o: '#8a6d12', c: '#f7c52b', j: '#e74c3c' } },
};
export type Member = { s: string; c: number };
export function antSprite(m: Member, fr: number): HTMLCanvasElement {
  const c = document.createElement('canvas');
  c.width = 16;
  c.height = 18;
  const g = c.getContext('2d')!;
  const col = COL[m.c];
  const pal = { o: shade(col, -0.62), b: col, l: shade(col, 0.38), d: shade(col, -0.28), w: '#ffffff', k: '#2b1d2e', p: '#ff9fb0', m: '#3a2438' };
  paint(g, ABASE.map(mir), pal, 0, 0);
  paint(g, FEET[fr], pal, 0, 16);
  const h = HATS[m.s];
  paint(g, h.r.map(mir), h.p, 0, h.y);
  return c;
}
const BOSS = ['....oooo', '...ohhhh', '..ohhhhh', '..ohhhss', '..ohskss', '..ohpsss', '...osssm', '....oooo', '....owww', '..oojwwr', '..ojjjjr', '..ossjjr', '..ojjjjr', '...onnnn', '...onnno'];
export function bossSprite(col: string, fr: number): HTMLCanvasElement {
  const c = document.createElement('canvas');
  c.width = 16;
  c.height = 17;
  const g = c.getContext('2d')!;
  const pal = { o: '#2b1d2e', h: '#4a2f1f', s: '#f2c9a0', k: '#2b1d2e', p: '#ee9b8f', m: '#8a3a3a', w: '#ffffff', r: '#e74c3c', j: col, n: '#34455f' };
  paint(g, BOSS.map(mir), pal, 0, 0);
  paint(g, FEET[fr], pal, 0, 15);
  return c;
}
export const portraitUrl = (m: Member) => antSprite(m, 0).toDataURL();
