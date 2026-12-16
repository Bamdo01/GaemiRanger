// 봇 아바타 (구슬). 이름은 옛 호환으로 AntFace 그대로.
export const ANT_COLORS = ['#ff6a88', '#ff8a3d', '#f7c948', '#2bd88f', '#18c8c8', '#4d8bff', '#9b6bff', '#c08b5c'];
export const FACE_ACCS: [string, string][] = [
  ['auto', '역할대로'],
  ['none', '없음'],
  ['crown', '왕관'],
  ['beret', '베레모'],
  ['glasses', '안경'],
  ['hardhat', '안전모'],
  ['cap', '모자'],
  ['headband', '머리띠'],
];
export const FACE_MOODS: [string, string][] = [
  ['auto', '성향대로'],
  ['calm', '차분'],
  ['smile', '미소'],
  ['grin', '활짝'],
  ['sleepy', '졸림'],
];

// 2026-12-16: 개미 얼굴 대신 빛나는 구슬(봇 아바타). 색 번호마다 두 빛깔 그라데이션, 결정자는 바깥 고리.
// face.acc / face.mood 는 옛 데이터 호환으로 받기만 하고 그리지 않는다.
const ORBS: [string, string][] = [
  ['#ff6a88', '#ff99ac'],
  ['#ff8a3d', '#ffd36e'],
  ['#f7c948', '#9be15d'],
  ['#2bd88f', '#5ee7df'],
  ['#18c8c8', '#4d8bff'],
  ['#4d8bff', '#9b6bff'],
  ['#9b6bff', '#e66bff'],
  ['#c08b5c', '#ff9f80'],
];

type Props = { color?: number; role?: string; temper?: string; face?: { acc?: string; mood?: string } | null; size?: number; title?: string; rest?: boolean };

let seq = 0;

export default function AntFace({ color = 0, role = 'analyst', size = 36, title, rest = false }: Props) {
  const [a, b] = ORBS[color % ORBS.length] ?? ORBS[0];
  const id = `orb${(seq = (seq + 1) % 1e6)}`;
  const lead = role === 'manager';
  return (
    <svg className="ant-face orb" width={size} height={size} viewBox="0 0 48 48" role={title ? 'img' : undefined} aria-hidden={title ? undefined : true} aria-label={title} style={rest ? { filter: 'grayscale(1)', opacity: 0.5 } : undefined}>
      <defs>
        <linearGradient id={`${id}g`} x1="0.1" y1="0" x2="0.9" y2="1">
          <stop offset="0" stopColor={a} />
          <stop offset="1" stopColor={b} />
        </linearGradient>
        <radialGradient id={`${id}s`} cx="0.32" cy="0.26" r="0.7">
          <stop offset="0" stopColor="#fff" stopOpacity="0.75" />
          <stop offset="0.45" stopColor="#fff" stopOpacity="0" />
        </radialGradient>
      </defs>
      {lead && <circle cx="24" cy="24" r="22.5" fill="none" stroke={`url(#${id}g)`} strokeWidth="1.6" opacity="0.9" />}
      <circle cx="24" cy="24" r={lead ? 18 : 21} fill={`url(#${id}g)`} />
      <circle cx="24" cy="24" r={lead ? 18 : 21} fill={`url(#${id}s)`} />
    </svg>
  );
}
