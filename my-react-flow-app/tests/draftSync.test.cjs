const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { transform } = require('sucrase');

const compiled = { exports: {} };
new Function('module', 'exports', transform(
  readFileSync(`${__dirname}/../src/platform/draftSync.ts`, 'utf8'),
  { transforms: ['typescript', 'imports'] },
).code)(compiled, compiled.exports);
const { draftWorkflowOf, mergeServerLocked } = compiled.exports;

const train = (payload, data = {}) => ({ id: 't', type: 'yolo-train', position: { x: 0, y: 0 }, data: { payload, ...data } });
const sent = (node) => draftWorkflowOf([node], []).nodes[0].data.payload;

test('a draft keeps only the training job id', () => {
  assert.deepEqual(sent(train({ training_progress: { job_id: 'abc', progress: 50 }, best_model_path: 'x.pt' })),
    { training_progress: { job_id: 'abc' } });
  assert.deepEqual(sent(train({ training_progress: { job_id: 'a'.repeat(65) } })), {});
  assert.deepEqual(sent({ ...train({ training_progress: { job_id: 'abc' } }), type: 'yolo-detect' }), {});
});

test('a job started while a save was in flight does not replace the locked node', () => {
  const server = { nodes: [train({ params: { epochs: 1 } }, { lesson_state: 'locked' })], edges: [] };
  const mine = train({ params: { epochs: 1 }, training_progress: { job_id: 'abc' } }, { lesson_state: 'locked' });
  assert.equal(mergeServerLocked([mine], server), null);
  const changed = train({ params: { epochs: 9 }, training_progress: { job_id: 'abc' } }, { lesson_state: 'locked' });
  const merged = mergeServerLocked([changed], server);
  assert.equal(merged[0].data.payload.params.epochs, 1);
  assert.equal(merged[0].data.payload.training_progress.job_id, 'abc');
});
