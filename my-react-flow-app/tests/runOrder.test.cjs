const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { transform } = require('sucrase');

const load = (path, imports = {}) => {
  const compiled = { exports: {} };
  new Function('module', 'exports', 'require', transform(
    readFileSync(`${__dirname}/../${path}`, 'utf8'),
    { transforms: ['typescript', 'imports'] },
  ).code)(compiled, compiled.exports, (name) => imports[name]);
  return compiled.exports;
};
const catalog = load('src/lib/nodeCatalog.ts');
const { runOrder } = load('src/lib/runOrder.ts', { './nodeCatalog': catalog });

const nodes = (...specs) => specs.map((spec) => {
  const [id, type] = spec.split(':');
  return { id, type };
});
const wires = (...specs) => specs.map((spec) => {
  const [source, target] = spec.split('>');
  return { source, target };
});
const ran = (list, edges) => runOrder(list, edges).map((node) => node.id);

test('a filter fed by a notch runs after it, although its type has the lower number', () => {
  const list = nodes('filter:frequency-filter', 'notch:notch-filter', 'image:image-input');
  assert.deepEqual(ran(list, wires('image>notch', 'notch>filter')), ['image', 'notch', 'filter']);
});

test('two filters in a chain run along the wires, whichever was drawn first', () => {
  const edges = wires('image>first', 'first>second');
  for (const list of [
    nodes('image:image-input', 'first:frequency-filter', 'second:frequency-filter'),
    nodes('second:frequency-filter', 'first:frequency-filter', 'image:image-input'),
  ]) assert.deepEqual(ran(list, edges), ['image', 'first', 'second']);
});

test('a combine waits for both of the chains that feed it', () => {
  const list = nodes(
    'combine:fourier-combine', 'filter:frequency-filter', 'notch:notch-filter',
    'blur:gaussian-convolution', 'a:image-input', 'b:image-input',
  );
  const edges = wires('a>blur', 'blur>combine', 'b>notch', 'notch>filter', 'filter>combine');
  assert.deepEqual(ran(list, edges), ['a', 'b', 'blur', 'notch', 'filter', 'combine']);
});

test('the same node on both inputs of a combine is waited for once per wire', () => {
  const list = nodes('combine:fourier-combine', 'image:image-input');
  assert.deepEqual(ran(list, wires('image>combine', 'image>combine')), ['image', 'combine']);
});

test('nodes with no wires take their place by number, then by the order they are in', () => {
  const list = nodes('sift:sift', 'second:otsu', 'first:snake', 'image:image-input', 'unknown:no-such-node');
  assert.deepEqual(ran(list, []), ['image', 'second', 'first', 'sift', 'unknown']);
});

test('a loop drops no node: what is left runs by number', () => {
  const list = nodes('after:fourier-spectrum', 'x:notch-filter', 'y:frequency-filter', 'image:image-input');
  const edges = wires('image>x', 'x>y', 'y>x', 'y>after');
  assert.deepEqual(ran(list, edges), ['image', 'y', 'x', 'after']);
  assert.deepEqual(ran(nodes('a:sift'), wires('a>a')), ['a']);
});

test('a wire to or from a node that is not there is ignored', () => {
  const list = nodes('filter:frequency-filter', 'image:image-input');
  assert.deepEqual(ran(list, wires('gone>image', 'filter>gone', 'image>filter')), ['image', 'filter']);
});

test('the nodes and wires handed in are left as they were', () => {
  const list = nodes('filter:frequency-filter', 'notch:notch-filter', 'image:image-input');
  const edges = wires('image>notch', 'notch>filter');
  const before = JSON.stringify([list, edges]);
  const sequence = runOrder(list, edges);
  assert.equal(JSON.stringify([list, edges]), before);
  assert.ok(sequence !== list && sequence.every((node) => list.includes(node)));
});

test('every official template runs in the same sequence as by number alone', () => {
  const templates = JSON.parse(readFileSync(`${__dirname}/../../server/official_templates.json`, 'utf8'));
  assert.ok(templates.filter((template) => template.enabled).length >= 9);
  for (const { official_key: name, workflow } of templates) {
    const rank = (node) => catalog.nodeSpec(node.type)?.order ?? 100;
    const byNumber = [...workflow.nodes].sort((a, b) => rank(a) - rank(b)).map((node) => node.id);
    assert.deepEqual(ran(workflow.nodes, workflow.edges), byNumber, name);
  }
});
