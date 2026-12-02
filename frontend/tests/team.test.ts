// 팀 구성 규칙 시험. 실행: node --test tests/   (python check.py 가 같이 돌린다)
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { diffTeam, slotsOf, suggestTeam, teamError, type TeamAnt } from '../src/teamRules.ts';

const ANTS: TeamAnt[] = [
  { id: 'a1', name: '결정 개미', role: 'manager', status: 'active' },
  { id: 'a2', name: '다른 결정 개미', role: 'manager', status: 'active' },
  { id: 'a3', name: '달리오 개미', role: 'strategist', status: 'active' },
  { id: 'a4', name: '버핏 개미', role: 'analyst', status: 'active' },
  { id: 'a5', name: '린치 개미', role: 'analyst', status: 'active' },
  { id: 'a6', name: '추세 개미', role: 'analyst', status: 'active' },
  { id: 'a7', name: '그레이엄 개미', role: 'risk', status: 'active' },
  { id: 'a8', name: '쉬는 개미', role: 'analyst', status: 'rest' },
  { id: 'a9', name: '또 개미', role: 'analyst', status: 'active' },
];
const by = (id: string) => ANTS.find((a) => a.id === id);

test('결정자가 0마리나 2마리면 저장할 수 없다', () => {
  assert.match(teamError(['a3', 'a4'], by) ?? '', /결정자/);
  assert.match(teamError(['a1', 'a2', 'a3'], by) ?? '', /한 마리만/);
});

test('7마리 이상, 빈 팀, 같은 개미 두 번, 쉬는 개미, 없는 개미는 막는다', () => {
  assert.match(teamError(['a1', 'a3', 'a4', 'a5', 'a6', 'a7', 'a9'], by) ?? '', /6마리까지/);
  assert.match(teamError([], by) ?? '', /한 마리 이상/);
  assert.match(teamError(['a1', 'a3', 'a3'], by) ?? '', /두 번/);
  assert.match(teamError(['a1', 'a8'], by) ?? '', /휴직/);
  assert.match(teamError(['a1', 'zz'], by) ?? '', /없는 개미/);
});

test('결정자 한 마리만 있는 팀과 6마리 팀은 된다', () => {
  assert.equal(teamError(['a1'], by), null);
  assert.equal(teamError(['a1', 'a3', 'a4', 'a5', 'a6', 'a7'], by), null);
});

test('결정자 자리와 팀원 자리를 나눈다', () => {
  assert.deepEqual(slotsOf(['a3', 'a1', 'a4'], by), { manager: 'a1', members: ['a3', 'a4'] });
  assert.deepEqual(slotsOf(['a3'], by), { manager: null, members: ['a3'] });
});

test('바뀐 것: 같은 역할은 화살표로, 나머지는 넣기·빼기로', () => {
  assert.deepEqual(diffTeam(['a1', 'a4', 'a5'], ['a1', 'a4', 'a6'], by), ['린치 개미 → 추세 개미']);
  assert.deepEqual(diffTeam(['a1', 'a3'], ['a1', 'a3', 'a6'], by), ['＋ 추세 개미 넣기']);
  assert.deepEqual(diffTeam(['a1', 'a3', 'a7'], ['a1', 'a3'], by), ['− 그레이엄 개미 빼기']);
  assert.deepEqual(diffTeam(['a1', 'a3'], ['a1', 'a3'], by), []);
  assert.deepEqual(diffTeam(['a1', 'a3'], ['a2', 'a6'], by), ['결정 개미 → 다른 결정 개미', '달리오 개미 → 추세 개미'.replace('달리오 개미 → 추세 개미', '− 달리오 개미 빼기'), '＋ 추세 개미 넣기']);
});

test('추천 구성: 결정자 1 · 전략가 1 · 리스크 1 · 분석가 2, 맞힌 비율이 높은 개미부터, 쉬는 개미는 뺀다', () => {
  const ants = [
    ...ANTS,
    { id: 'b1', name: '가 분석', role: 'analyst', status: 'active', stats: { n: 20, hit: 70 } },
    { id: 'b2', name: '나 분석', role: 'analyst', status: 'active', stats: { n: 20, hit: 40 } },
    { id: 'b3', name: '다 결정', role: 'manager', status: 'active', stats: { n: 9, hit: 60 } },
    { id: 'b4', name: '채점 전 분석', role: 'analyst', status: 'active', stats: { n: 2, hit: 100 } },
  ];
  const byId = (id: string) => ants.find((a) => a.id === id);
  const s = suggestTeam(ants);
  assert.deepEqual(s, ['b3', 'a3', 'a7', 'b1', 'b2'], '결정자는 채점된 쪽, 분석가는 맞힌 비율 순 (채점 5번 미만은 뒤)');
  assert.equal(teamError(s, byId), null, '추천은 저장할 수 있는 팀이다');
  assert.ok(!s.includes('a8'), '쉬는 개미는 뺀다');
  assert.deepEqual(suggestTeam([]), []);
  assert.match(teamError(suggestTeam(ants.filter((a) => a.role !== 'manager')), byId) ?? '', /결정자/, '결정자가 없으면 추천이 못 채우고 화면이 이유를 보여 준다');
});
