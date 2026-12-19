const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { transform } = require('sucrase');

const compiled = { exports: {} };
new Function('module', 'exports', transform(
  readFileSync(`${__dirname}/../src/platform/compactPositions.ts`, 'utf8'),
  { transforms: ['typescript', 'imports'] },
).code)(compiled, compiled.exports);
const { compactScale, compactPositions, layeredPositions, PREVIEW_LAYOUT, PREVIEW_NODE } = compiled.exports;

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
  assert.equal(compactScale([{ x: 0, y: 0 }, { x: 0, y: 464 }]), 0.25); // 464 = 4 แถว × (ความสูงการ์ด 92 + ช่องไฟ 24)
  assert.equal(compactScale([{ x: 0, y: 0 }, { x: 960, y: 0 }]), 0.25);
  assert.equal(compactScale([{ x: 5, y: 5 }, { x: 5, y: 5 }, { x: 5, y: 469 }]), 0.25);
});

// ---- จัดคอลัมน์ตามการไหล (Q158, Q159) ----
const official = JSON.parse(readFileSync(`${__dirname}/../../server/official_templates.json`, 'utf8'));
const answer = (Array.isArray(official) ? official : official.templates).map((item) => item.workflow ?? item)
  .find((flow) => flow.nodes.filter((n) => n.type === 'sift').length === 2 && flow.nodes.some((n) => n.type === 'homography-align'));
const COLUMN = PREVIEW_NODE.width + 40;
const ROW = PREVIEW_NODE.height + 24;
const node = (id, x, y) => (x === undefined ? { id } : { id, position: { x, y } });
const link = (source, target) => ({ source, target });
const noOverlap = (points) => points.every((a, i) => points.slice(i + 1).every((b) => (
  Math.abs(a.x - b.x) >= COLUMN || Math.abs(a.y - b.y) >= ROW)));

test('the Homography answer reads left to right in four columns', () => {
  assert.equal(PREVIEW_LAYOUT, 'layered');
  const placed = layeredPositions(answer.nodes, answer.edges);
  const at = Object.fromEntries(answer.nodes.map((n, i) => [n.id, [placed[i].x / COLUMN, placed[i].y / ROW]]));
  assert.deepEqual(at, {
    'n1-ref': [0, 0], 'n2-target': [0, 1],
    'n3-sift-ref': [1, 0], 'n4-sift-target': [1, 1],
    'n5-flann': [2, 0.5], 'n6-homo': [3, 0.5],
  });
  assert.ok(noOverlap(placed));
});

test('a short column sits in the middle, rows follow the saved y, then x, then the list', () => {
  const nodes = [node('late'), node('low', 0, 90), node('right', 9, 10), node('left', 1, 10), node('out', 0, 0)];
  const placed = layeredPositions(nodes, nodes.slice(0, 4).map((n) => link(n.id, 'out')));
  assert.deepEqual(placed.map((p) => p.y / ROW), [3, 2, 1, 0, 1.5]);
  assert.deepEqual(placed.map((p) => p.x / COLUMN), [0, 0, 0, 0, 1]);
  assert.ok(noOverlap(placed));
});

test('a loop ends, and what it holds goes after the last column', () => {
  const nodes = ['a', 'b', 'c', 'd', 'e'].map((id) => node(id));
  const placed = layeredPositions(nodes, [link('a', 'b'), link('c', 'd'), link('d', 'c'), link('d', 'e'), link('a', 'gone')]);
  assert.deepEqual(placed.map((p) => p.x / COLUMN), [0, 1, 2, 2, 2]);
  assert.ok(noOverlap(placed));
  assert.deepEqual(layeredPositions([node('a'), node('b')], [link('a', 'b'), link('b', 'a')]).map((p) => p.x), [0, 0]);
});

test('a node with no line stands in the first column', () => {
  assert.deepEqual(layeredPositions([node('only', 500, 700)], []), [{ x: 0, y: 0 }]);
  assert.deepEqual(layeredPositions([], []), []);
  const placed = layeredPositions([node('a', 0, 0), node('b', 0, 0), node('alone', 0, 50)], [link('a', 'b')]);
  assert.deepEqual(placed.map((p) => [p.x / COLUMN, p.y / ROW]), [[0, 0], [1, 0.5], [0, 1]]);
});
