// 비서 답에서 할 일 블록 가리기 시험. 실행: node --test tests/
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { hideActions } from '../src/lib.ts';

test('닫힌 블록과 아직 오는 중인 블록 모두 가린다', () => {
  assert.equal(hideActions('합니다\n```action\n{"type":"open"}\n```\n끝'), '합니다\n\n끝');
  assert.equal(hideActions('합니다\n```action\n{"type":"ope'), '합니다');
  assert.equal(hideActions('그냥 말\n```py\nx\n```'), '그냥 말\n```py\nx\n```');
});
