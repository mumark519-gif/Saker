import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { computeAll, colName, colIndex } from '../src/work/sheetFormula.ts';

const fixture = JSON.parse(readFileSync(new URL('../../tests/fixtures/sheet_formulas.json', import.meta.url)));

test('the browser computes every formula exactly like the server', () => {
  assert.deepEqual(computeAll(fixture.sheets), fixture.expected);
});

test('column letters round-trip', () => {
  for (const n of [0, 25, 26, 51, 701, 702]) assert.equal(colIndex(colName(n)), n);
  assert.equal(colName(27), 'AB');
});
