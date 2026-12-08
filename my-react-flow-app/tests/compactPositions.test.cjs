const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { transform } = require('sucrase');

const compiled = { exports: {} };
new Function('module', 'exports', transform(
  readFileSync(`${__dirname}/../src/platform/compactPositions.ts`, 'utf8'),
  { transforms: ['typescript', 'imports'] },
).code)(compiled, compiled.exports);
const { compactScale, compactPositions, PREVIEW_NODE } = compiled.exports;

// เฉลย Homography ทางการ (server/official_templates.json)
const homography = [[50, 10.8], [450, 140.83], [50, 560], [450, 713.9], [850, 420], [1250, 421.3]].map(([x, y]) => ({ x, y }));

const apart = (points) => points.every((a, i) => points.slice(i + 1).every((b) => (
  Math.abs(a.x - b.x) >= PREVIEW_NODE.width + 40 - 1e-9 || Math.abs(a.y - b.y) >= PREVIEW_NODE.height + 24 - 1e-9)));

test('a spread out answer shrinks by one factor and no two cards meet', () => {
  const scale = compactScale(homography);
  const placed = compactPositions(homography);
  assert.ok(scale > 0 && scale < 1, String(scale));
  assert.ok(apart(placed));
  placed.forEach((point, i) => assert.deepEqual(point, { x: homography[i].x * scale, y: homography[i].y * scale }));
  assert.ok(!apart(homography.map(({ x, y }) => ({ x: x * scale * 0.99, y: y * scale * 0.99 }))), 'a smaller factor fits too');
});

test('an answer already tight is never enlarged', () => {
  const tight = [{ x: 0, y: 0 }, { x: 100, y: 30 }];
  assert.equal(compactScale(tight), 1);
  assert.deepEqual(compactPositions(tight), tight);
});

test('one node, or none, stays where it is', () => {
  assert.deepEqual(compactPositions([{ x: 300, y: 70 }]), [{ x: 300, y: 70 }]);
  assert.deepEqual(compactPositions([]), []);
});

test('nodes in one column or one row use the other axis', () => {
  assert.equal(compactScale([{ x: 0, y: 0 }, { x: 0, y: 444 }]), 0.25);
  assert.equal(compactScale([{ x: 0, y: 0 }, { x: 960, y: 0 }]), 0.25);
  assert.equal(compactScale([{ x: 5, y: 5 }, { x: 5, y: 5 }, { x: 5, y: 449 }]), 0.25);
});
