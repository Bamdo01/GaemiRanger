// 사무실 자리와 팀 방 배정 (게임 그림과 상관없는 순수 계산이라 시험할 수 있다)

/** 팀 방 왼쪽 칸 (방은 둘) */
export const ROOM_X = [9, 17];
/** 방 안 사원 자리 (방 왼쪽 칸 기준 [dx, dy]). 앞 4개는 책상, 나머지는 서 있는 자리. 결정자(맨 끝)도 자리가 있다 */
export const HOMES: [number, number][] = [[0, 0], [2, 0], [4, 0], [6, 0], [6, 3], [6, 5], [1, 6], [4, 6]];
/** 회의 탁자 둘레 자리 */
export const MEET: [number, number][] = [[1, 3], [4, 3], [2, 2], [3, 5], [1, 4], [4, 4], [3, 2], [2, 5]];
export const SLOTS = ROOM_X.length;

/** 저장된 배정을 살리고(없어진 팀은 빼고), 빈 방은 앞에서부터 채운다 */
export function assignRooms(keys: string[], saved: string[], n = SLOTS): string[] {
  const out = saved.filter((k, i) => keys.includes(k) && saved.indexOf(k) === i).slice(0, n);
  for (const k of keys) if (out.length < n && !out.includes(k)) out.push(k);
  return out;
}

/** 방 밖 팀을 방에 들인다: 가장 오래 방에 있던 팀이 나간다 */
export function swapIn(rooms: string[], key: string, n = SLOTS): string[] {
  if (rooms.includes(key)) return rooms;
  return [...rooms, key].slice(-n);
}
