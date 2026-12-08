const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { transform } = require('sucrase');

const compiled = { exports: {} };
new Function('module', 'exports', transform(
  readFileSync(`${__dirname}/../src/platform/weights.ts`, 'utf8'),
  { transforms: ['typescript', 'imports'] },
).code)(compiled, compiled.exports);
const { split, ratiosOf, remember, applyWeights, removeCriterion, moveDivider, setPercent } = compiled.exports;

const c = (id, weight, kind = 'count') => ({ id, kind, weight });
const s = (weight) => c('s', weight, 'structure');
const weights = (items) => items.map((item) => item.weight);

test('split sums to the total, and splits equally when every ratio is 0', () => {
  assert.deepEqual(split(80, [50, 30, 20]), [40, 24, 16]);
  assert.deepEqual(split(100, [1, 1, 1]), [34, 33, 33]);
  assert.deepEqual(split(10, [0, 0, 0]), [4, 3, 3]);
  for (let total = 0; total <= 100; total += 1) assert.equal(split(total, [7, 5, 3, 0]).reduce((a, b) => a + b), total);
});

test('moving the top slider and back restores the stored weights', () => {
  const stored = [s(20), c('a', 41), c('b', 23), c('d', 16)];
  const ratios = ratiosOf(stored, null);
  const moved = applyWeights(stored, 73, ratios);
  assert.deepEqual(weights(moved), [73, 14, 8, 5]);
  assert.deepEqual(weights(applyWeights(moved, 20, ratiosOf(moved, remember(moved, ratios)))), weights(stored));
});

test('proportions survive structure 100, and a stale memo is ignored', () => {
  const none = applyWeights([s(0), c('a', 75), c('b', 25)], 100, [75, 25]);
  const memo = remember(none, [75, 25]);
  assert.deepEqual(weights(applyWeights(none, 0, ratiosOf(none, memo))), [0, 75, 25]);
  assert.deepEqual(ratiosOf([s(0), c('a', 10), c('b', 90)], memo), [10, 90]);
});

test('a new criterion is the last segment at 0, even while the result part is 0', () => {
  const before = [s(100), c('a', 0), c('b', 0)];
  const memo = remember(before, ratiosOf(before, null));
  const after = [...before, c('d', 0)];
  assert.deepEqual(ratiosOf(after, memo), [50, 50, 0]);
});

test('structure is 100 with no result criterion and absent structure gives results 100', () => {
  assert.deepEqual(weights(applyWeights([s(0)], 30, [])), [100]);
  assert.deepEqual(weights(applyWeights([c('a', 5), c('b', 5)], 30, [1, 1])), [50, 50]);
});

test('removing shares its part by proportion, equally when the rest are 0', () => {
  const items = [s(20), c('a', 40), c('b', 24), c('d', 16)];
  assert.deepEqual(weights(removeCriterion(items, 'a', [40, 24, 16])[0]), [20, 48, 32]);
  assert.deepEqual(weights(removeCriterion([s(20), c('a', 80), c('b', 0), c('d', 0)], 'a', [80, 0, 0])[0]), [20, 40, 40]);
  assert.deepEqual(weights(removeCriterion(items, 's', [40, 24, 16])[0]), [50, 30, 20]);
  assert.deepEqual(weights(removeCriterion([s(20), c('a', 80)], 'a', [80])[0]), [100]);
});

test('divider and typed percent keep the total at 100', () => {
  assert.deepEqual(moveDivider([50, 30, 20], 0, 60), [60, 20, 20]);
  assert.deepEqual(moveDivider([50, 30, 20], 1, 99), [50, 50, 0]);
  assert.deepEqual(moveDivider([50, 30, 20], 0, -5), [0, 80, 20]);
  assert.deepEqual(setPercent([50, 30, 20], 0, 0), [0, 60, 40]);
  assert.deepEqual(setPercent([100, 0, 0], 0, 40), [40, 30, 30]);
  assert.deepEqual(setPercent([50, 30, 20], 2, 250), [0, 0, 100]);
});
