// 게임 사무실 배정 시험. 실행: node --test tests/
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { assignRooms, HOMES, MEET, swapIn } from '../src/game/rooms.ts';

test('결정자까지 5명, 최대 8명이 자리를 갖는다', () => {
  assert.ok(HOMES.length >= 8 && MEET.length >= 8);
  assert.equal(new Set(HOMES.map((h) => h.join())).size, HOMES.length);
  assert.equal(new Set(MEET.map((h) => h.join())).size, MEET.length);
});

test('저장된 배정을 살리고 없어진 팀은 뺀다', () => {
  assert.deepEqual(assignRooms(['a', 'b', 'c'], ['c', 'x']), ['c', 'a']);
  assert.deepEqual(assignRooms(['a', 'b', 'c'], []), ['a', 'b']);
  assert.deepEqual(assignRooms(['a'], ['a', 'a']), ['a']);
  assert.deepEqual(assignRooms([], ['a']), []);
});

test('방 밖 팀을 들이면 가장 오래된 팀이 나간다', () => {
  assert.deepEqual(swapIn(['a', 'b'], 'c'), ['b', 'c']);
  assert.deepEqual(swapIn(['a', 'b'], 'b'), ['a', 'b']);
});
