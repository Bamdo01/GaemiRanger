// 팀 구성 규칙 (2026-12-01): 화면과 시험이 같이 쓰는 순수한 함수. 서버(ants.check_team)와 같은 규칙이다.
// 팀은 1~6마리, 일하는 개미만, 같은 개미 두 번 금지, 최종 결정자(manager) 역할이 꼭 한 마리.
export const TEAM_MAX = 6;
export type TeamAnt = { id: string; name: string; role: string; status: string };
type ById = (id: string) => TeamAnt | undefined;

/** 저장할 수 있는 팀이면 null, 아니면 이유 */
export function teamError(ids: string[], byId: ById): string | null {
  if (ids.length === 0) return '개미를 한 마리 이상 넣어 주세요';
  if (ids.length > TEAM_MAX) return `팀은 ${TEAM_MAX}마리까지입니다 (지금 ${ids.length}마리)`;
  if (new Set(ids).size !== ids.length) return '같은 개미가 두 번 들어갔습니다';
  const ants = ids.map(byId);
  const unknown = ants.findIndex((a) => !a);
  if (unknown >= 0) return `없는 개미가 들어 있습니다 (${ids[unknown]})`;
  const rest = ants.find((a) => a && a.status !== 'active');
  if (rest) return `${rest.name} 은 휴직 중이라 넣을 수 없습니다`;
  const managers = ants.filter((a) => a && a.role === 'manager').length;
  if (managers === 0) return '최종 결정자 역할의 개미가 한 마리 필요합니다';
  if (managers > 1) return `최종 결정자는 한 마리만 둘 수 있습니다 (지금 ${managers}마리)`;
  return null;
}

/** 팀에서 결정자 자리와 팀원 자리를 나눈다 */
export function slotsOf(ids: string[], byId: ById): { manager: string | null; members: string[] } {
  const manager = ids.find((id) => byId(id)?.role === 'manager') ?? null;
  return { manager, members: ids.filter((id) => id !== manager) };
}

/** 저장 전에 보여 줄 바뀐 것: 같은 역할끼리는 "린치 개미 → 추세 개미", 나머지는 "＋ …" "− …" */
export function diffTeam(before: string[], after: string[], byId: ById): string[] {
  const name = (id: string) => byId(id)?.name ?? id;
  const role = (id: string) => byId(id)?.role ?? '';
  const out = before.filter((id) => !after.includes(id));
  const inn = after.filter((id) => !before.includes(id));
  const lines: string[] = [];
  const pairedIn = new Set<string>();
  for (const o of out) {
    const i = inn.find((x) => !pairedIn.has(x) && role(x) === role(o));
    if (i) {
      pairedIn.add(i);
      lines.push(`${name(o)} → ${name(i)}`);
    } else lines.push(`− ${name(o)} 빼기`);
  }
  for (const i of inn) if (!pairedIn.has(i)) lines.push(`＋ ${name(i)} 넣기`);
  return lines;
}

export type SuggestAnt = TeamAnt & { stats?: { n?: number; hit?: number } };

/** 추천 구성: 결정자 1 + 전략가 1 + 리스크 관리자 1 + 분석가 2. 일하는 개미 중 맞힌 비율이 높은 개미부터 (채점이 5번 미만이면 뒤로). 없는 역할은 건너뛴다 */
export function suggestTeam(ants: SuggestAnt[]): string[] {
  const score = (a: SuggestAnt) => ((a.stats?.n ?? 0) >= 5 ? (a.stats?.hit ?? 0) : -1);
  const pool = ants.filter((a) => a.status === 'active').sort((a, b) => score(b) - score(a) || a.name.localeCompare(b.name, 'ko'));
  const pick = (role: string, n: number) => pool.filter((a) => a.role === role).slice(0, n).map((a) => a.id);
  return [...pick('manager', 1), ...pick('strategist', 1), ...pick('risk', 1), ...pick('analyst', 2)];
}
