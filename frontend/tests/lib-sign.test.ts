// 부호·숫자 표기 시험. 실행: node --test tests/
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fmt, signed, signPct } from '../src/lib.ts';

test('부호: 오르면 +, 내리면 -, 0 이거나 반올림해 0 이면 없음', () => {
  assert.equal(signPct(1.234), '+1.23%');
  assert.equal(signPct(-1.234), '-1.23%');
  assert.equal(signPct(0), '0.00%');
  assert.equal(signPct(0.001), '0.00%');
  assert.equal(signPct(-0.001), '0.00%');
  assert.equal(signPct(0.04, 1), '0.0%');
  assert.equal(signPct(0.05, 1), '+0.1%');
  assert.equal(signed(0), '0');
  assert.equal(signed(0.4), '0');
  assert.equal(signed(-0.4), '0');
  assert.equal(signed(1234567), '+1,234,567');
  assert.equal(signed(-1234567), '-1,234,567');
});

test('큰 수는 세 자리마다 쉼표', () => {
  assert.equal(fmt(1234567.6), '1,234,568');
  assert.equal(fmt(999), '999');
  assert.equal(fmt(0), '0');
});
