"""Playwright checks for the post-checkpoint-3 fixes (R1-R3 + Minor), against a mocked API and a stand-in learningApi module.

Run with the frontend dev server on http://localhost:5173: .venv/bin/python scripts/ui_checks_phase3.py (kept for T23)."""
import json
from playwright.sync_api import sync_playwright
BASE=__import__("os").environ.get("UI_BASE", "http://localhost:5173")
_os_re = __import__("re")
_os_root = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
def user(role="user", teach=False):
    return {"id":4,"email":"u@example.com","display_name":"U","avatar_url":None,"role":role,"status":"active","banned_until":None,"can_teach":teach}
FAKE = """
const page = (items) => ({ items, next: null });
const course = (id, status, canManage = true) => ({ id, ownerId: '1', ownerName: 'T', code: 'IP101', title: 'Course ' + id, description: 'd', status, createdAt: '2026-11-01T00:00:00Z', updatedAt: '2026-11-01T00:00:00Z', lessonCount: 0, enrolledCount: 0, enrolled: false, canManage });
export async function listCourses() { return page([course('c1', 'published'), course('c2', 'retired')]); }
export async function listManagedCourses() {
  if (!window.__teachBlockers) return page([course('c2', 'retired')]);
  const long = 'บท "' + 'x'.repeat(80) + '": ยังไม่มีเฉลย';
  return page([
    { ...course('c6', 'draft'), publishBlockers: [long, 'ต้องมีอย่างน้อย 1 บทที่มีงาน Lab ครบ'] },
    { ...course('c5', 'published'), publishBlockers: ['บท Y: ยังไม่มีเฉลย'] },
    { ...course('c3', 'published'), publishBlockers: [] },
    course('c7', 'draft'),
  ]);
}
export async function getCourse(id) {
  if (id === 'c2') return course('c2', 'retired');
  if (id === 'c3') return course('c3', 'published');
  if (id === 'c4') return course('c4', 'published', false);
  if (id === 'c8') return { ...course('c8', 'published', false), enrolled: true };
  if (id === 'c5') return { ...course('c5', 'published'), publishBlockers: ['ต้องมีอย่างน้อย 1 บทที่มีงาน Lab ครบ', 'บท X: ยังไม่มีเฉลย'] };
  return null;
}
export async function createCourse() { return course('c9', 'draft'); }
export async function updateCourse() { return course('c9', 'draft'); }
export async function setCourseStatus() { return course('c9', 'published'); }
export async function enrollCourse() { return course('c1', 'published'); }
export async function unenrollCourse() { return null; }
export async function listEnrollments() { return []; }
export async function deleteCourse() {}
const lesson = (id, title, courseId = 'c3') => ({
  id, courseId, title, subtitle: '', position: 1, contentMd: id === 'l2' ? '## หัวข้อ\\n- ข้อหนึ่ง' : '', contentHtml: JSON.parse(sessionStorage.getItem('lessonHtml') || '{}')[id] || '', minutes: 10, level: 'beginner', color: 'blue', activity: null,
  activitySummary: activityStore[id] ? { exists: true, version: activityStore[id].version, referenceStatus: activityStore[id].referenceStatus } : null,
});
export async function listLessons(courseId) {
  if (courseId === 'c3') return [lesson('l1', 'บทที่ 1'), lesson('l2', 'บทที่ 2')];
  if (courseId === 'c4') return [lesson('l5', 'บทที่ 5', 'c4')];
  if (courseId === 'c8') return [lesson('l1', 'บทที่ 1', 'c8'), lesson('l2', 'บทที่ 2', 'c8')];
  return [];
}
export async function createLesson() { return null; }
export async function updateLesson(id, fields) { const m = JSON.parse(sessionStorage.getItem('lessonHtml') || '{}'); m[id] = fields.contentHtml; sessionStorage.setItem('lessonHtml', JSON.stringify(m)); return null; }
export async function deleteLesson() {}
export async function moveLesson() { return []; }
const asset = (id, name, hidden = false) => ({ id, kind: 'image', name, size: 100, contentType: 'image/png', url: null, fileUrl: '/api/lesson-assets/' + id + '/file', source: 'upload', hiddenFromLearners: hidden, createdAt: '2026-11-01T00:00:00Z' });
export async function listLessonAssets() { return JSON.parse(JSON.stringify(window.__assets || [])); }
export async function uploadLessonAsset(lessonId, file, options) {
  if (!window.__assets) return null;
  const made = asset(window.__nextAssetId ? String(window.__nextAssetId++) : '77', file.name, !!(options && options.hidden));
  made.size = file.size;
  window.__lastUpload = { name: file.name, options };
  window.__assets.push(made);
  return made;
}
export async function updateLessonAsset(id, hidden) {
  if (!hidden && id === window.__targetId) throw new Error('ไฟล์นี้เป็นไฟล์เป้าหมายของเกณฑ์ ต้องซ่อนจากผู้เรียนเสมอ');
  const found = window.__assets.find((a) => a.id === id);
  found.hiddenFromLearners = hidden;
  return found;
}
export async function addLessonLink() { return null; }
export async function deleteLessonAsset() {}
export class InvalidAnswerRefsError extends Error { constructor(m, refs) { super(m); this.invalidRefs = refs; } }
export class AnswerAccessError extends Error {}
// ตัดเหมือน _answer_node ฝั่ง server: เหลือ label, params ใน payload และไฟล์ input (data.params ไม่ถูกเก็บ)
const ANSWER_KEYS = { 'multi-image-input': ['dataset_images'], 'yolo-dataset': ['annotations_by_image', 'class_names'] };
const serverAnswer = (wf) => ({ ...wf, nodes: wf.nodes.map((n) => {
  const payload = n.data.payload || {};
  const kept = Object.fromEntries((ANSWER_KEYS[n.type] || []).filter((k) => k in payload).map((k) => [k, payload[k]]));
  if (payload.params || n.data.params) kept.params = payload.params || n.data.params;
  return { id: n.id, type: n.type, position: n.position, data: { label: n.data.label, payload: kept } };
}) });
export async function getAnswerTemplate() { const s = sessionStorage.getItem('answerWf'); const sorted = (_k, v) => v && typeof v === 'object' && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort()) : v; return s ? { id: '1', name: 'เฉลย', workflow: JSON.parse(s, sorted), updatedAt: '2026-11-01T00:00:00Z', inUseVersion: null } : null; }
export async function saveAnswerTemplate(lessonId, body) { window.__savedAnswer = body.workflow; if (sessionStorage.getItem('answerWf')) sessionStorage.setItem('answerWf', JSON.stringify(serverAnswer(body.workflow))); return { template: { id: '1', name: 'เฉลย', workflow: { version: 1, nodes: [], edges: [] }, updatedAt: '2026-11-01T00:00:00Z', inUseVersion: null }, inUseVersion: null, submissionCount: 0 }; }

// ---- หน้าออกแบบ Lab ของบท (T4) ----
const answerNodes = [
  { id: 'n1', type: 'image-input', data: { label: 'IMAGE-INPUT' } },
  { id: 'n2', type: 'image-input', data: { label: 'IMAGE-INPUT' } },
  { id: 'n3', type: 'sift', data: { label: 'SIFT' } },
  { id: 'n4', type: 'sift', data: { label: 'SIFT' } },
  { id: 'n5', type: 'flannmatcher', data: { label: 'FLANN Matcher' } },
  { id: 'n6', type: 'homography-align', data: { label: 'Homography Align' } },
];
const answerEdges = [
  { id: 'e1', source: 'n1', target: 'n3' }, { id: 'e2', source: 'n2', target: 'n4' },
  { id: 'e3', source: 'n3', target: 'n5' }, { id: 'e4', source: 'n4', target: 'n5' },
  { id: 'e5', source: 'n5', target: 'n6' },
];
const activityStore = {
  l1: {
    lessonId: 'l1', version: 1, sourceTemplateId: '1', answerCopiedAt: '2026-11-01T00:00:00Z',
    answerWorkflow: { version: 1, nodes: answerNodes, edges: answerEdges },
    inputRefs: [{ nodeId: 'n1', key: 'url', url: '/api/lesson-assets/1/file' }, { nodeId: 'n2', key: 'url', url: '/api/lesson-assets/2/file' }],
    nodeStates: {}, allowedNodeTypes: [], instructionsMd: '', instructionsHtml: '', hints: [],
    weights: { structure: 40, result: 60 }, tolerances: {},
    effectiveTolerances: Object.fromEntries(answerNodes.map((n) => [n.id, n.type === 'flannmatcher' ? 25 : 10])),
    scoreBands: null, maxScore: null, effectiveScoreBands: [[85, 10], [70, 8], [50, 5]], effectiveMaxScore: 10,
    timeoutMinutes: null, epochLimit: null, referenceStatus: 'pending', warnings: [], hasAnswer: true,
    percentCriteria: false,
    percentBands: {
      base: { strict: [5, 10], normal: [10, 20], lenient: [20, 40] },
      random: { strict: [15, 30], normal: [25, 50], lenient: [40, 80] },
      training: { strict: [10, 20], normal: [15, 30], lenient: [25, 50] },
      mask: { strict: [10, 30], normal: [15, 40], lenient: [25, 50] },
      align: { strict: [0.5, 1.5], normal: [1, 3], lenient: [2, 6] },
    },
    percentGroups: { sift: 'base', orb: 'base', surf: 'base', bfmatcher: 'base', psnr: 'base', ssim: 'base', brisque: 'base',
      flannmatcher: 'random', 'yolo-train': 'training', 'classification-evaluation': 'training', 'detection-evaluation': 'training',
      otsu: 'mask', snake: 'mask', 'homography-align': 'align', 'affine-align': 'align' },
    criteria: [
      { id: 'c-align', kind: 'align', metric: 'corner_px', nodeType: 'homography-align', source: 'answer', targetAssetId: null, targetValue: null, strictness: 'normal', zeroAt: null, fullAt: null, weight: 100 },
      { id: 'c-structure', kind: 'structure', metric: 'structure', nodeType: null, source: 'answer', targetAssetId: null, targetValue: null, strictness: 'normal', zeroAt: null, fullAt: null, weight: 0 },
    ],
    createdAt: '2026-11-01T00:00:00Z', updatedAt: '2026-11-01T00:00:00Z',
  },
};
window.__activityStore = activityStore;
export async function getLessonActivity(lessonId) {
  const found = activityStore[lessonId];
  return found ? JSON.parse(JSON.stringify(found)) : null;
}
export async function updateLessonActivity(lessonId, changes) {
  window.__lastPutChanges = changes;
  const current = activityStore[lessonId];
  const merged = { ...current, ...changes };
  activityStore[lessonId] = merged;
  return JSON.parse(JSON.stringify(merged));
}
export async function createLessonActivity(lessonId) {
  const start = { id: 'input-1', type: 'image-input', position: { x: 0, y: 0 }, data: { label: 'Image Input', payload: {} } };
  activityStore[lessonId] = { ...JSON.parse(JSON.stringify(activityStore.l1)), lessonId, version: 1, sourceTemplateId: null, answerCopiedAt: null,
    answerWorkflow: { version: 1, nodes: [start], edges: [] }, inputRefs: [], nodeStates: { 'input-1': 'editable' }, criteria: [], hasAnswer: false };
  return JSON.parse(JSON.stringify(activityStore[lessonId]));
}
export async function runReference(lessonId, options) {
  window.__runForce = options?.force;
  window.__runs = (window.__runs || 0) + 1;
  Object.assign(activityStore[lessonId], { referenceIdle: false, referenceStatus: 'pending' });
  return JSON.parse(JSON.stringify(activityStore[lessonId]));
}
export async function keepReferenceFile(lessonId, nodeId, output) { window.__kept = [lessonId, nodeId, output]; }
export async function getAnswerHistory() { return JSON.parse(JSON.stringify(window.__history || null)); }
export async function restoreAnswerVersion(lessonId, version) {
  if (window.__restoreError) throw new Error(window.__restoreError);
  window.__restored = [lessonId, version];
}
export async function deleteLessonActivity(lessonId) {
  delete activityStore[lessonId];
  return { submissionCount: 0 };
}
export async function useAsLessonAnswer(lessonId, templateId) {
  const current = activityStore[lessonId] || { ...activityStore.l1, lessonId, version: 0 };
  if (window.__useError) throw new Error(window.__useError);
  window.__used = (window.__used || 0) + 1;
  const next = { ...current, version: current.version + 1, sourceTemplateId: templateId, answerCopiedAt: new Date().toISOString(), ...(window.__nextAnswer || {}) };
  activityStore[lessonId] = next;
  return JSON.parse(JSON.stringify(next));
}
const LESSON_TITLES = { l1: 'บทที่ 1', l2: 'บทที่ 2', l5: 'บทที่ 5' };
export async function getLesson(id) {
  if (id === 'locked') return { locked: true, lesson: { id, courseId: 'c1', title: 'Locked lesson', subtitle: '' } };
  if (LESSON_TITLES[id]) return { locked: false, lesson: lesson(id, LESSON_TITLES[id], id === 'l5' ? 'c4' : 'c3') };
  return null;
}
const sub = { id: 's1', lessonId: 'l1', lessonTitle: 'L1', courseId: 'c1', courseTitle: 'C', learnerId: '9', learnerName: 'Learner', activityVersion: 1, at: '2026-11-01T00:00:00Z', result: { settings: 'k=3', metrics: [91.5, 40], metricLabels: ['Accuracy'] }, autoCheck: null, nodes: [], reflection: '', hints: 0 };

// ---- Lab ของบทฝั่งผู้เรียน (T6) ----
Object.assign(activityStore.l1, window.__activityPatch || {});
export class ManagerViewError extends Error {}
export class DraftRejectedError extends Error {
  constructor(m, status, nodeIds, invalidRefs) { super(m); this.status = status; this.nodeIds = nodeIds; this.invalidRefs = invalidRefs; }
}
const LESSON_STATES = { n1: 'locked', n2: 'locked', n3: 'locked', n4: 'editable' };
function starterNodes() {
  return answerNodes.filter((n) => LESSON_STATES[n.id]).map((n, i) => ({
    ...JSON.parse(JSON.stringify(n)), position: { x: i * 320, y: 0 },
    data: { ...n.data, payload: {}, lesson_state: LESSON_STATES[n.id] },
  }));
}
function starterEdges() {
  return answerEdges.filter((e) => LESSON_STATES[e.source] && LESSON_STATES[e.target]).map((e, i) => ({ ...e, id: 'lesson-edge-' + (i + 1) }));
}
window.__draftPuts = [];
window.__draftGets = 0;
window.__lessonStates = LESSON_STATES;
window.__hintCalls = 0;
export async function getLessonLearnerActivity(lessonId) {
  if (window.__asManager) throw new ManagerViewError('manager');
  const newer = (window.__activityVersion || 1) > 1;
  const newLocked = { id: 'n9', type: 'otsu', position: { x: 900, y: 0 }, data: { label: 'OTSU', payload: {}, lesson_state: 'locked' } };
  return {
    lessonId, version: window.__activityVersion || 1, instructionsMd: 'โจทย์ทดสอบ **สำคัญ**', hintCount: 2,
    allowedNodeTypes: ['flannmatcher', 'homography-align'],
    starterWorkflow: { version: 1, nodes: newer ? [...starterNodes(), newLocked] : starterNodes(), edges: starterEdges() },
    epochLimit: 12, maxScore: 10, scoreBands: [],
    criteria: [
      { id: 'c-align', kind: 'align', metric: 'psnr', weight: 70 },
      { id: 'n', kind: 'count', metric: 'count_pct', weight: 30 },
      { id: 'c-structure', kind: 'structure', metric: 'structure', weight: 0 },
    ],
  };
}
export async function getLessonDraft() {
  window.__draftGets += 1;
  const extra = { id: 'n7', type: 'yolo-train', position: { x: 0, y: 300 }, data: { label: 'YOLO Train', payload: {}, lesson_state: 'editable' } };
  if (window.__bigDraft) extra.data.payload = { params: { blob: 'x'.repeat(70000) } };
  return {
    workflow: { version: 1, nodes: [...starterNodes(), extra], edges: starterEdges() },
    hintsOpened: (window.__openedHintsSrv || []).length, openedHints: window.__openedHintsSrv || [],
    activityVersion: window.__draftVersion || 1, saved: !!window.__draftVersion, updatedAt: null, adjusted: !!window.__adjusted,
  };
}
export async function saveLessonDraft(lessonId, workflow) {
  window.__draftPuts.push(JSON.parse(JSON.stringify(workflow)));
  const nodes = workflow.nodes.map((n) => (LESSON_STATES[n.id] ? { ...n, data: { ...n.data, lesson_state: LESSON_STATES[n.id] } } : n));
  if (window.__addLockedOnSave && !nodes.some((n) => n.id === 'n9')) {
    nodes.push({ id: 'n9', type: 'otsu', position: { x: 900, y: 0 }, data: { label: 'OTSU', payload: {}, lesson_state: 'locked' } });
  }
  return {
    workflow: { ...workflow, nodes },
    hintsOpened: (window.__openedHintsSrv || []).length, openedHints: window.__openedHintsSrv || [],
    activityVersion: window.__activityVersion || 1, saved: true, updatedAt: new Date().toISOString(),
  };
}
export async function openNextHint() {
  window.__hintCalls += 1;
  return { index: Math.min(window.__hintCalls, 2) - 1, hint: 'ใบ้ข้อ ' + window.__hintCalls, opened: Math.min(window.__hintCalls, 2), total: 2 };
}
// ---- ส่งงานและผลตรวจ (T10a): เทสต์เปลี่ยน window.__subs เองเพื่อจำลองคิว ----
window.__subs = [];
window.__best = null;
window.__mineCalls = 0;
window.__submits = [];
export async function listMySubmissions() {
  window.__mineCalls += 1;
  return JSON.parse(JSON.stringify({ bestId: window.__best, items: window.__subs }));
}
export async function submitLesson(lessonId) {
  window.__submits.push({ lessonId, puts: window.__draftPuts.length });
  window.__subs.unshift({
    id: String(window.__submits.length), activityVersion: 1, status: 'queued', queueAheadRounds: 2, structurePct: 62.5,
    totalPct: null, score: null, maxScore: 10, overridden: false, criteria: [], failureReason: null, createdAt: '2026-12-04T08:00:00Z',
  });
}
// ---- งานที่ส่งของผู้สอน (T10b) ----
const managed = (id, score) => ({
  id, userName: 'ผู้เรียน ก', activityVersion: 1, status: 'done',
  workflow: { version: 1, nodes: answerNodes.slice(0, 3).map((n, i) => ({ ...n, position: { x: i * 240, y: 0 } })), edges: [answerEdges[0]] },
  structurePct: null, totalPct: score * 10, score, maxScore: 10, autoScore: score, overrideScore: null, overrideReason: null, failureReason: null,
  criteria: [{ id: 'c-align', kind: 'align', metric: 'corner_px', weight: 100, pct: score * 10, raw: 12.5, reason: 'เหตุผลเต็มของผู้สอน', warning: null }],
  createdAt: '2026-12-04T08:0' + id + ':00Z',
});
window.__managed = { 1: managed('1', 5), 2: managed('2', 8) };
window.__overrides = [];
window.__regrades = 0;
window.__listCalls = 0;
export async function listLessonSubmissions() {
  window.__listCalls += 1;
  const all = Object.values(window.__managed);
  return { maxScore: 10, learners: [{ userId: '9', userName: 'ผู้เรียน ก', bestScore: Math.max(...all.map((s) => s.score)), attempts: all.length, lastSubmittedAt: all[1].createdAt,
    submissions: all.map((s) => ({ id: s.id, status: s.status, score: s.score, activityVersion: 1, createdAt: s.createdAt })) }] };
}
export async function getManagedSubmission(id) { return JSON.parse(JSON.stringify(window.__managed[id])); }
export async function overrideSubmissionScore(id, score, reason) {
  window.__overrides.push({ id, score, reason });
  Object.assign(window.__managed[id], { score, overrideScore: score, overrideReason: reason });
  return JSON.parse(JSON.stringify(window.__managed[id]));
}
export async function regradeSubmissions() { window.__regrades += 1; return 2; }
export async function listSubmissions(scope) { return page([{ ...sub, learnerName: scope }]); }
export async function listReviews() { return page([{ submissionId: 's1', score: 70, rubric: [{ label: 'Server rubric', max: 70, score: 70 }], feedback: 'ok', at: '2026-11-01T00:00:00Z', reviewerId: '1', reviewerName: 'T' }]); }
export async function listGrades() { return page([]); }
const summary = (scope, userId, userName, status, bestScore) => ({ courseId: 'c3', courseTitle: 'คอร์ส ' + scope, lessonId: 'l1', lessonTitle: 'บทที่ 1', userId, userName, bestScore, maxScore: 10, attempts: 2, lastSubmittedAt: '2026-12-04T08:00:00Z', status });
export async function listSubmissionSummaries(scope) {
  if (scope === 'mine') window.__summaryMineCalls = (window.__summaryMineCalls || 0) + 1;
  return scope === 'teaching' ? [summary(scope, '9', 'ผู้เรียน ก', 'done', 8), summary(scope, '10', 'ผู้เรียน ข', 'failed', null)] : [summary(scope, '4', 'U', 'queued', null)];
}
export async function listAnnouncements() { return page([]); }
export async function listNotifications() { return page([
  { id: 'n1', title: 'Internal', description: 'd', to: '/templates', at: '2026-11-01T00:00:00Z', read: false },
  { id: 'n2', title: 'External', description: 'd', to: '//evil.example/x', at: '2026-11-01T00:00:00Z', read: false },
  { id: 'n3', title: 'Old', description: 'd', to: '/', at: '2026-11-01T00:00:00Z', read: true },
]); }
"""
res=[]
def ok(name, cond, info=""):
    res.append(cond); print(("PASS " if cond else "FAIL ")+name+(f" [{info}]" if info else ""))
with sync_playwright() as p:
    b=p.chromium.launch()
    def page_for(u):
        pg=b.new_page(); errs=[]
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: m.type=="error" and errs.append(m.text))
        pg.route("**/api/**", lambda r, q: r.fulfill(json=u) if q.url.split('?')[0].endswith('/api/auth/me') else r.fulfill(json=[]))
        pg.route("**/src/lib/learningApi.ts*", lambda r, q: r.fulfill(body=FAKE, content_type="application/javascript"))
        return pg, errs
    nav = lambda pg: pg.locator('.global-nav').inner_text().replace('\n',' | ')
    active = lambda pg: pg.locator('.global-nav a.active').all_inner_texts()

    pg, errs = page_for(user("admin"))
    pg.goto(BASE+"/submissions"); pg.wait_for_timeout(800)
    ok("R2 admin nav has Submissions, no My Submissions", "Submissions" in nav(pg) and "My Submissions" not in nav(pg), nav(pg))
    pg.goto(BASE+"/"); pg.wait_for_timeout(600)
    bell = pg.locator('.notification-bell .notification-count')
    ok("R1 bell count badge = 2", bell.count()==1 and bell.inner_text()=="2", bell.inner_text() if bell.count() else "none")
    pg.locator('.notification-bell').click(); pg.wait_for_timeout(200)
    ok("R1 tiny-dot on unread items only", pg.locator('.notification-item .tiny-dot').count()==2)
    ok("R1 unread filter shows count", pg.locator('.notification-toolbar .unread-dot').inner_text()=="2")
    pg.get_by_text("External").click(); pg.wait_for_timeout(300)
    ok("Header external notification not followed", pg.url.rstrip('/')==BASE, pg.url)
    pg.locator('.notification-bell').click(); pg.get_by_text("Internal").click(); pg.wait_for_timeout(400)
    ok("Header internal notification navigates", pg.url.endswith('/templates'), pg.url)
    ok("admin no errors", not errs, str(errs[:2]))

    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/submissions"); pg.wait_for_timeout(800)
    ok("R3 teacher /submissions = teacher side", pg.locator('h1').first.inner_text()=="Submissions" and 'teaching' in pg.inner_text('main'))
    table = pg.locator('main table')
    heads = table.locator('thead th').all_inner_texts()
    ok("T10b ตารางผู้สอนครบคอลัมน์", [h.strip().lower() for h in heads] == ['คอร์ส','บทเรียน','ผู้เรียน','กลุ่ม','คะแนนดีที่สุด','จำนวนครั้งที่ส่ง','ส่งล่าสุด','สถานะ'], str(heads))
    first, second = table.locator('tbody tr').all_inner_texts()
    ok("T10b แถวผู้สอนมีคะแนน สถานะ และ – เมื่อยังไม่มีคะแนน", "ผู้เรียน ก" in first and "8/10" in first and "ตรวจแล้ว" in first and "–" in second and "ตรวจไม่สำเร็จ" in second, first + " / " + second)
    ok("R3 nav active only Submissions", active(pg)==["Submissions"], str(active(pg)))
    ok("Minor metric label used + fallback", "Accuracy" not in pg.inner_text('main') and "ตัวชี้วัด 2" not in pg.inner_text('main'))  # หน้า mockup ปิดไว้ (SHOW_MOCKUP_VIEWS)
    ok("Minor rubric from review", "Server rubric (เต็ม 70)" not in pg.inner_text('main'))  # ฟอร์มให้คะแนนปิดไว้
    pg.goto(BASE+"/submissions?side=mine"); pg.wait_for_timeout(800)
    ok("R3 teacher ?side=mine = learner side", pg.locator('h1').first.inner_text()=="My Submissions" and pg.locator('.submission-card').count()==0 and pg.locator('main tbody tr').count()==1 and 'mine' in pg.inner_text('main'), pg.locator('h1').first.inner_text())
    ok("T10b ตารางผู้เรียนไม่มีคอลัมน์ผู้เรียน", pg.locator('main thead th').count()==6 and "รอคิวตรวจ" in pg.inner_text('main'))
    ok("R3 tab switch keeps side=mine", "side=mine" in pg.url and pg.get_by_role("button", name="Grades").count()==0, pg.url)  # แท็บ Grades ปิดไว้
    pg.locator('main tbody tr td').first.click(); pg.wait_for_timeout(600)
    ok("T10b ผู้เรียนคลิกแถวไปหน้าบทเรียน", pg.url.endswith('/lessons/l1'), pg.url)
    pg.goto(BASE+"/submissions"); pg.wait_for_timeout(600)
    pg.locator('main tbody tr td').first.click(); pg.wait_for_timeout(900)
    title = "งานที่ส่ง · บทที่ 1"
    ok("T10b ผู้สอนคลิกแถวเปิดงานที่ส่งของบท", "/teach/c3?submissions=l1" in pg.url and pg.get_by_role("dialog", name=title).count()==1, pg.url)
    pg.get_by_role("dialog", name=title).get_by_role("button", name="ปิด").first.click(); pg.wait_for_timeout(300)
    ok("T10b ปิดแล้ว query หายและไม่เปิดซ้ำ", pg.url.endswith('/teach/c3') and pg.get_by_role("dialog").count()==0, pg.url)
    pg.goto(BASE+"/teach"); pg.wait_for_timeout(700)
    ok("Minor unknown course status no crash (teach)", "retired" in pg.inner_text('main'))
    pg.goto(BASE+"/teach/c5"); pg.wait_for_timeout(900)
    warned = pg.locator('.course-status-panel').inner_text()
    ok("T13 คอร์ส Published ที่ Lab ไม่ครบยังเผยแพร่อยู่และเตือนผู้สอน", "ไม่ผ่านเงื่อนไขแล้ว" in warned and "บท X: ยังไม่มีเฉลย" in warned and "ยกเลิกเผยแพร่" in warned, warned)
    pg.goto(BASE+"/courses"); pg.wait_for_timeout(700)
    ok("Minor unknown status no crash (courses)", "Course c2" in pg.inner_text('main'))
    pg.goto(BASE+"/courses/c2"); pg.wait_for_timeout(700)
    ok("Minor unknown status no crash (course page)", "retired" in pg.inner_text('main'))
    pg.goto(BASE+"/lessons/missing"); pg.wait_for_timeout(700)
    ok("Minor getLesson null = ไม่พบบทเรียน", "ไม่พบบทเรียน" in pg.inner_text('main'))
    pg.goto(BASE+"/lessons/locked"); pg.wait_for_timeout(700)
    ok("Minor getLesson locked = ต้องลงทะเบียนก่อน", "ต้องลงทะเบียนก่อนเปิดบทเรียน" in pg.inner_text('main') and "Locked lesson" in pg.inner_text('main'))
    ok("teacher no errors", not errs, str(errs[:2]))

    pg, errs = page_for(user())
    pg.goto(BASE+"/"); pg.wait_for_timeout(600)
    ok("learner nav My Submissions only", "My Submissions" in nav(pg) and nav(pg).count("Submissions")==1, nav(pg))
    pg.get_by_role("link", name="My Submissions").click(); pg.wait_for_timeout(600)
    ok("learner My Submissions link -> side=mine, learner view, active", "side=mine" in pg.url and pg.locator('h1').first.inner_text()=="My Submissions" and active(pg)==["My Submissions"], pg.url+" "+str(active(pg)))
    pg.goto(BASE+"/submissions"); pg.wait_for_timeout(600)
    ok("learner plain /submissions still learner side + active", pg.locator('h1').first.inner_text()=="My Submissions" and active(pg)==["My Submissions"], str(active(pg)))
    # redesign R7: ความคืบหน้าของบทโหลดเฉพาะคอร์สที่ลงทะเบียนแล้ว คอร์สที่ยังไม่ลงทะเบียนไม่เรียกงานที่ส่ง
    pg.goto(BASE+"/courses/c4"); pg.wait_for_timeout(700)
    ok("R7 คอร์สที่ยังไม่ลงทะเบียนไม่มีสถานะบทและไม่เรียกงานที่ส่ง", pg.locator('.lesson-progress').count() == 0 and pg.evaluate("window.__summaryMineCalls || 0") == 0, str(pg.evaluate("window.__summaryMineCalls || 0")))
    pg.goto(BASE+"/courses/c8"); pg.wait_for_timeout(700)
    badges = pg.locator('.lesson-progress')
    ok("R7 คอร์สที่ลงทะเบียนแล้วมีสถานะทุกบท พร้อมไอคอนและข้อความ", badges.count() == 2 and pg.evaluate("window.__summaryMineCalls || 0") == 1 and all(t.strip() for t in badges.all_inner_texts()) and pg.locator('.lesson-progress svg').count() == 2, str(badges.all_inner_texts()))
    # redesign R17: หน้าบทบอกตำแหน่งในคอร์สและมีลิงก์บทก่อน/ถัดไป (คอร์ส c3: l1, l2)
    pg.goto(BASE+"/lessons/l2"); pg.wait_for_timeout(700)
    lnav = pg.locator('.lesson-nav')
    ok("R17 หน้าบทบอกบทที่ 2 จาก 2 มีบทก่อน ไม่มีบทถัดไป", lnav.count() == 1 and "บทที่ 2 จาก 2" in lnav.inner_text() and (lnav.get_by_role("link", name="บทก่อน").get_attribute('href') or '').endswith('/lessons/l1') and lnav.get_by_role("link", name="บทถัดไป").count() == 0, lnav.inner_text() if lnav.count() else 'none')
    # redesign R17: หน้า Courses เรียกงานที่ส่งเฉพาะเมื่อลงทะเบียนอย่างน้อยหนึ่งคอร์ส (c1, c2 ไม่ได้ลงทะเบียน)
    pg.goto(BASE+"/courses"); pg.wait_for_timeout(700)
    ok("R17 หน้า Courses ไม่เรียกงานที่ส่งเมื่อยังไม่ลงทะเบียนคอร์สใด", pg.evaluate("window.__summaryMineCalls || 0") == 0 and "ส่งแล้ว" not in pg.inner_text('main'), str(pg.evaluate("window.__summaryMineCalls || 0")))
    # redesign R14: จอ 375 เมนูหลักพับเป็นปุ่ม ไม่เลื่อนแนวนอน กดเปิดแล้วเห็นทุกเมนูรวม Lab ; จอกว้างไม่มีปุ่ม
    toggle = pg.locator('.nav-toggle')
    ok("R14 จอกว้างไม่แสดงปุ่มเมนู และเมนูครบ", not toggle.is_visible() and "Lab" in nav(pg), nav(pg))
    pg.set_viewport_size({"width": 375, "height": 800}); pg.goto(BASE+"/"); pg.wait_for_timeout(600)
    closed = (pg.locator('.global-nav').is_visible(), toggle.get_attribute("aria-expanded"), toggle.get_attribute("aria-label"))
    toggle.focus(); pg.keyboard.press("Enter"); pg.wait_for_timeout(200)
    lab_link = pg.locator('.global-nav').get_by_role("link", name="Lab")
    overflow = pg.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    ok("R14 375: เมนูพับ เปิดด้วยคีย์บอร์ดได้ เห็น Lab ไม่ล้นแนวนอน", closed == (False, "false", "เปิดเมนูหลัก") and toggle.get_attribute("aria-expanded") == "true" and lab_link.is_visible() and not overflow, f"{closed} {overflow}")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
    ok("R14 375: Escape ปิดเมนู", not pg.locator('.global-nav').is_visible() and toggle.get_attribute("aria-expanded") == "false")
    pg.set_viewport_size({"width": 1280, "height": 720})
    ok("learner no errors", not errs, str(errs[:2]))

    # T3b-2: "เฉลยใน Lab" บน /teach/:id, แท็บโหมดเฉลยใน /lab, และป้ายเฉลยในหน้า Templates "ของฉัน"
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    rows = pg.locator('.lesson-manage-row')
    answer_buttons = pg.locator('[aria-label^="เฉลยใน Lab ของ"]')
    ok("ซ่อนเวลา/ระดับ: หน้ารายการบท TeachPage ไม่มี 'นาที' และระดับ", "นาที" not in pg.inner_text('main') and not any(l in pg.inner_text('main') for l in ("พื้นฐาน", "ปานกลาง", "ขั้นสูง", "beginner")))
    pg.goto(BASE+"/courses/c3"); pg.wait_for_timeout(700)
    ok("ซ่อนเวลา/ระดับ: หน้ารายการบท CoursesPage ไม่มี 'นาที' และระดับ", "นาที" not in pg.inner_text('main') and not any(l in pg.inner_text('main') for l in ("พื้นฐาน", "ปานกลาง", "ขั้นสูง", "beginner")))
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    ok("T3b-2 เฉลยใน Lab ครบทุกแถว", rows.count() == 2 and answer_buttons.count() == rows.count(), f"{rows.count()} rows, {answer_buttons.count()} buttons")
    answer_buttons.first.click(); pg.wait_for_timeout(500)
    ok("T3b-2 เฉลยใน Lab navigates to /lab", pg.url.rstrip('/').endswith('/lab'), pg.url)
    pg.wait_for_timeout(300)
    ok("T3b-2 เปิดแท็บเฉลย: บทที่ 1", pg.get_by_text("เฉลย: บทที่ 1").count() > 0)
    ok("T3b-2 แท็บเฉลยมีปุ่มเก็บเฉลย ไม่มีเก็บ Template", pg.locator('[aria-label="เก็บเฉลย"]').count() == 1 and pg.locator('[aria-label="เก็บ Template"]').count() == 0)
    pg.get_by_text("Workflow 1").click(); pg.wait_for_timeout(300)
    ok("T3b-2 แท็บปกติยังมีปุ่มเก็บ Template", pg.locator('[aria-label="เก็บ Template"]').count() == 1 and pg.locator('[aria-label="เก็บเฉลย"]').count() == 0)
    ok("T3b-2 Lab no errors", not errs, str(errs[:2]))

    # ---- Q201: แท็บ Lab ใน localStorage ไม่ค้างไปให้บัญชีอื่น (เข้าระบบใหม่โดยไม่ผ่าน logout) ----
    pg.goto(BASE+"/lab"); pg.wait_for_timeout(900)
    stored = pg.evaluate("localStorage.getItem('n2n_app_tabs') || ''")
    ok("Q201 บัญชีเดิม reload แล้วแท็บยังอยู่ครบ", pg.get_by_text("เฉลย: บทที่ 1").count() > 0 and "เฉลย: บทที่ 1" in stored and '"mode":"answer"' in stored, stored[:300])
    learner = {**user("user"), "id": 7, "email": "learner@example.com"}
    pg.unroute("**/api/**")
    pg.route("**/api/**", lambda r, q: r.fulfill(json=learner) if q.url.split('?')[0].endswith('/api/auth/me') else r.fulfill(json=[]))
    pg.goto(BASE+"/lab"); pg.wait_for_timeout(900)
    stored = pg.evaluate("localStorage.getItem('n2n_app_tabs') || ''")
    ok("Q201 บัญชีอื่นไม่เห็นแท็บเฉลยของผู้สอน", pg.get_by_text("เฉลย:").count() == 0 and pg.get_by_text("บท: ").count() == 0)
    ok("Q201 localStorage ไม่มี workflow ของเฉลยแล้ว", "เฉลย" not in stored and '"mode":"answer"' not in stored and "l1" not in stored and pg.evaluate("localStorage.getItem('n2n_tabs_owner')") == "7", stored[:300])

    pg, errs = page_for(user("user", True))
    mine = [
        {"id": 101, "owner_id": 4, "owner": {"id": 4, "display_name": "U", "avatar_url": None}, "name": "เฉลย A",
         "description": "", "visibility": "private", "cover_url": None, "comments_enabled": False,
         "is_official": False, "official_key": None, "kind": "lesson_answer",
         "lesson": {"lesson_id": 1, "lesson_title": "บทที่ 1", "course_id": 3, "course_title": "Course c3", "deleted": False},
         "created_at": "2026-11-01T00:00:00Z", "updated_at": "2026-11-01T00:00:00Z"},
        {"id": 102, "owner_id": 4, "owner": {"id": 4, "display_name": "U", "avatar_url": None}, "name": "เฉลย B",
         "description": "", "visibility": "private", "cover_url": None, "comments_enabled": False,
         "is_official": False, "official_key": None, "kind": "lesson_answer",
         "lesson": {"lesson_id": None, "lesson_title": None, "course_id": None, "course_title": None, "deleted": True},
         "created_at": "2026-11-01T00:00:00Z", "updated_at": "2026-11-01T00:00:00Z"},
    ]
    pg.route("**/api/templates/mine", lambda r, q: r.fulfill(json=mine))
    pg.goto(BASE+"/templates"); pg.wait_for_timeout(700)
    pg.get_by_role("button", name="Private").click(); pg.wait_for_timeout(500)
    ok("T3b-2 ป้ายเฉลยมีคอร์ส/บท", "เฉลย · Course c3 / บทที่ 1" in pg.inner_text('main'))
    ok("T3b-2 ป้ายเฉลยบทถูกลบแล้ว", "เฉลย · บทถูกลบแล้ว" in pg.inner_text('main'))
    pg.locator('[aria-label="แก้ไข เฉลย A"]').click(); pg.wait_for_timeout(300)
    ok("T3b-2 แก้เฉลยไม่มี fieldset visibility", pg.locator('.visibility-options').count() == 0)
    ok("T3b-2 แก้เฉลยยังแก้ชื่อ/คำอธิบาย/ลบได้", pg.locator('.modal input[required]').count() == 1 and pg.get_by_text("ลบ Template").count() == 1)
    ok("T3b-2 Templates mine no errors", not errs, str(errs[:2]))

    # T4: หน้าออกแบบ Lab ของบท
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    rows = pg.locator('.lesson-manage-row')
    design_buttons = pg.locator('[aria-label^="ออกแบบ Lab ของ"]')
    ok("T4 ปุ่มออกแบบ Lab มีครบทุกแถว", rows.count() == 2 and design_buttons.count() == rows.count(), f"{rows.count()} rows, {design_buttons.count()} buttons")
    ok("T4 badge Lab v1 ของบทที่มีเฉลยแล้ว", "Lab v1" in rows.nth(0).inner_text())
    design_buttons.first.click(); pg.wait_for_timeout(500)
    ok("T4 ออกแบบ Lab navigates to lesson lab route", pg.url.rstrip('/').endswith('/teach/c3/lessons/l1/lab'), pg.url)

    heads = pg.locator('.answer-preview-node-head').all_inner_texts()
    ok("Q152 พรีวิวเฉลยใช้ชื่อโหนดเดียวกับเกณฑ์", sorted(heads) == ["FLANN Matcher", "Homography Align", "Image Input #1", "Image Input #2", "SIFT #1", "SIFT #2"], str(heads))
    heights = pg.locator('.answer-preview-node').evaluate_all("els => els.map((e) => e.offsetHeight)")
    constant = int(_os_re.search(r"width: 200, height: (\d+)", open(_os_root + "/my-react-flow-app/src/platform/compactPositions.ts").read()).group(1))
    ok("Q162 ความสูงการ์ดพรีวิวไม่เกินค่าที่ใช้คิดอัตราย่อ", max(heights) <= constant <= max(heights) + 8, f"{heights} {constant}")
    placed = pg.locator('.answer-preview .react-flow__node').evaluate_all("els => els.map((e) => { const m = new DOMMatrix(getComputedStyle(e).transform); return [m.m41, m.m42]; })")
    ok("Q158 พรีวิวจัดคอลัมน์ตามการไหล คอลัมน์สั้นอยู่กลาง", placed == [[0, 0], [0, 116], [240, 0], [240, 116], [480, 58], [720, 58]], str(placed))
    node = pg.locator('.answer-preview-node').first
    ok("T4 โหนดเริ่มที่สถานะซ่อน", "ซ่อน" in node.inner_text())
    node.click(); pg.wait_for_timeout(150)
    ok("T4 คลิกครั้งที่ 1 เป็นแสดงแบบล็อก", "แสดงแบบล็อก" in node.inner_text())
    node.click(); pg.wait_for_timeout(150)
    ok("T4 คลิกครั้งที่ 2 เป็นแสดงแบบแก้ได้", "แสดงแบบแก้ได้" in node.inner_text())
    node.press("Enter"); pg.wait_for_timeout(150)
    ok("T4 กด Enter วนกลับเป็นซ่อน (คีย์บอร์ดใช้ได้)", "ซ่อน" in node.inner_text())

    pg.get_by_role("button", name="แสดงทั้งหมด (ล็อก)").click(); pg.wait_for_timeout(150)
    all_nodes_text = pg.locator('.answer-preview-node').all_inner_texts()
    ok("T4 แสดงทั้งหมด (ล็อก) ใช้ได้", all("แสดงแบบล็อก" in t for t in all_nodes_text), str(all_nodes_text))
    pg.get_by_role("button", name="ซ่อนทั้งหมด").click(); pg.wait_for_timeout(150)
    all_nodes_text = pg.locator('.answer-preview-node').all_inner_texts()
    ok("T4 ซ่อนทั้งหมดใช้ได้", all("ซ่อน" == t.split('\n')[-1] or "ซ่อน" in t for t in all_nodes_text), str(all_nodes_text))

    # ส่วนเลือกคลังโหนดซ่อนอยู่เมื่อ SHOW_LESSON_LIBRARY_PICKER = false (ผู้ใช้ตัดสิน 1 ธ.ค. 2569) เช็กเดิมของคลัง/คำเตือนจึงรันเฉพาะตอนเปิดกลับ
    import re as _re
    picker_on = _re.search(r"const SHOW_LESSON_LIBRARY_PICKER: boolean = (true|false)", open(_os_root + "/my-react-flow-app/src/platform/pages/LessonLabDesigner.tsx").read()).group(1) == "true"
    if picker_on:
        pg.get_by_text("Feature Extraction").click(); pg.wait_for_timeout(150)
        ok("T4 คำเตือนคลังขึ้นเมื่อไม่ติ๊ก Matching", "เพิ่มโหนด FLANN Matcher ไม่ได้" in pg.inner_text('main'))
        pg.get_by_text("Matching", exact=True).click(); pg.wait_for_timeout(150)
        ok("T4 คำเตือนคลังหายเมื่อติ๊กครบ", "เพิ่มโหนด FLANN Matcher ไม่ได้" not in pg.inner_text('main'))
    else:
        ok("T4 ไม่มีส่วนเลือกคลังโหนดในหน้าออกแบบ และมีข้อความแทน", "คลังโหนดที่ผู้เรียนเพิ่มเองได้" not in pg.inner_text('main') and "ผู้เรียนเพิ่มโหนดได้ทุกชนิดใน Lab" in pg.inner_text('main') and pg.get_by_text("Feature Extraction", exact=True).count() == 0)

    legacy_on = _re.search(r"const SHOW_LEGACY_WEIGHTS: boolean = (true|false)", open(_os_root + "/my-react-flow-app/src/platform/pages/LessonLabDesigner.tsx").read()).group(1) == "true"
    if legacy_on:
        slider = pg.get_by_role("slider", name="สัดส่วนน้ำหนักโครงสร้าง")
        slider.fill("50"); pg.wait_for_timeout(150)
        ok("T4 slider น้ำหนัก: โครงสร้าง 50 → ผลลัพธ์ 50 แสดงทั้งสองค่า", "โครงสร้าง 50% · ผลลัพธ์ 50%" in pg.inner_text('main'))
        ok("T4 slider น้ำหนักรวม 100 เสมอ ไม่มีข้อความเตือน", "ต้องรวมกันได้ 100" not in pg.inner_text('main'))
        slider.fill("40"); pg.wait_for_timeout(150)
        ok("T4 slider กลับ 40 แสดง 40/60", "โครงสร้าง 40% · ผลลัพธ์ 60%" in pg.inner_text('main'))
        ok("T4 น้ำหนักครบ 100 เปิดปุ่มบันทึกอีกครั้ง", not pg.get_by_role("button", name="บันทึก").is_disabled())
    else:
        ok("T6c ซ่อน slider โครงสร้าง/ผลลัพธ์ และช่องคลาดเคลื่อนรายโหนด", pg.get_by_role("slider", name="สัดส่วนน้ำหนักโครงสร้าง").count() == 0 and "ช่วงคลาดเคลื่อนรายโหนด" not in pg.inner_text('main'))
    ok("T4 designer no errors", not errs, str(errs[:2]))

    if legacy_on:
        # PUT ส่งเฉพาะ field ที่เปลี่ยน: เริ่มหน้าใหม่ (activityStore สดใหม่) แล้วแก้แค่น้ำหนัก
        pg, errs = page_for(user("user", True))
        pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
        pg.get_by_role("slider", name="สัดส่วนน้ำหนักโครงสร้าง").fill("30"); pg.wait_for_timeout(150)
        pg.get_by_role("button", name="บันทึก").click(); pg.wait_for_timeout(300)
        sent = pg.evaluate("window.__lastPutChanges")
        ok("T4 PUT ส่งเฉพาะ field ที่เปลี่ยน (weights เท่านั้น)", sent is not None and list(sent.keys()) == ["weights"], str(sent))
        ok("T4 PUT weights จาก slider = {structure:30, result:70}", sent is not None and sent.get("weights") == {"structure": 30, "result": 70}, str(sent))
        ok("T4 PUT send no errors", not errs, str(errs[:2]))

    # T6c: รายการเกณฑ์ในหน้าออกแบบ
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    editor = pg.get_by_role("region", name="เกณฑ์การตรวจ")
    first = editor.get_by_role("listitem", name="เกณฑ์ข้อที่ 1")
    ok("T6c ประโยคและตัววัดของเกณฑ์", "ภาพจัดตำแหน่งได้ตรงกับเฉลย" in first.inner_text() and "ตัววัด: ระยะคลาดมุมภาพ (px)" in first.inner_text())
    # Q155: ปุ่มความเข้มงวดชุดเดียวของทั้งรายการ
    levels = editor.get_by_role("group", name="ความเข้มงวด", exact=True)
    ok("T6c ความเข้มงวดเริ่มที่ปกติ", levels.get_by_role("button", name="ปกติ").get_attribute("aria-pressed") == "true")
    levels.get_by_role("button", name="เข้มงวด", exact=True).click()
    pg.get_by_role("button", name="บันทึก").click(); pg.wait_for_timeout(300)
    sent = pg.evaluate("window.__lastPutChanges")
    ok("T6c เปลี่ยนความเข้มงวดแล้ว PUT ส่ง criteria เท่านั้น", list(sent.keys()) == ["criteria"] and sent["criteria"][0]["strictness"] == "strict" and sent["criteria"][0]["zeroAt"] is None, str(sent)[:300])

    save = pg.get_by_role("button", name="บันทึก")
    top = editor.get_by_role("slider", name="แบ่งคะแนนระหว่างโครงสร้างกับผลลัพธ์")
    ok("T6c ไม่มี slider น้ำหนักรายเกณฑ์", editor.get_by_role("slider", name="น้ำหนักของเกณฑ์ข้อที่").count() == 0 and "น้ำหนักรวม" not in editor.inner_text())
    top.fill("30"); pg.wait_for_timeout(150)
    ok("T6c น้ำหนักรวม 100 เสมอ บันทึกได้", not save.is_disabled() and "โครงสร้าง 30%" in editor.inner_text() and "ผลลัพธ์ 70%" in editor.inner_text())

    ok("T6c ขั้นสูงปิดไว้เป็นค่าเริ่มต้น", first.locator("details").get_attribute("open") is None)
    first.locator("summary").click()
    full = first.get_by_label("ค่าที่ได้ 100%")
    ok("T6c ขั้นสูงเติมค่าของระดับที่ใช้อยู่ (strict corner_px 10 → 2)", first.get_by_label("ค่าที่ได้ 0%").input_value() == "10" and full.input_value() == "2")
    full.fill("3"); pg.wait_for_timeout(150)
    ok("T6c แก้ตัวเลขแล้วเป็นกำหนดเอง", "กำหนดเอง" in first.inner_text() and levels.get_by_role("button", name="เข้มงวด", exact=True).get_attribute("aria-pressed") == "false")
    save.click(); pg.wait_for_timeout(300)
    got = pg.evaluate("window.__lastPutChanges.criteria[0]")
    ok("T6c PUT กำหนดเองส่ง zero_at/full_at", (got["strictness"], got["zeroAt"], got["fullAt"]) == ("custom", 10, 3), str(got))

    editor.get_by_role("button", name="เพิ่มเกณฑ์").click()
    add = editor.get_by_role("group", name="เพิ่มเกณฑ์", exact=True)
    add.get_by_label("ชนิดผล").select_option("count")
    ok("Q157 รายการเพิ่มเกณฑ์: โหนดของเฉลยที่ยังไม่มีเกณฑ์", add.get_by_label("โหนด").locator("option").all_inner_texts() == ["SIFT #1", "SIFT #2", "FLANN Matcher"])
    add.get_by_label("โหนด").select_option(label="FLANN Matcher")
    add.get_by_role("button", name="เพิ่ม", exact=True).click()
    ok("T6c เพิ่มเกณฑ์จำนวน น้ำหนัก 0", "จำนวนคู่ที่จับได้ใกล้เคียงเฉลย" in editor.inner_text() and editor.locator('.weight-legend input').last.input_value() == "0" and "% · 0 คะแนน" in editor.inner_text() and "ไม่นับ" in editor.inner_text())
    editor.get_by_role("button", name="ลบเกณฑ์ข้อที่ 3").click()
    editor.get_by_role("button", name="ลบเกณฑ์ข้อที่ 2").click()
    ok("T6c เหลือเกณฑ์เดียว: ไม่มี slider และน้ำหนักเป็น 100", editor.get_by_role("slider").count() == 0)
    save.click(); pg.wait_for_timeout(300)
    ok("T6c เกณฑ์เดียวส่ง weight 100", [c["weight"] for c in pg.evaluate("window.__lastPutChanges.criteria")] == [100])
    ok("T6c criteria no errors", not errs, str(errs[:2]))

    # Q138–Q142: slider สองชั้น ลากเส้นคั่น กดลูกศร พิมพ์ตัวเลข แล้วโหลดใหม่ได้ค่าเดิม
    pg, errs = page_for(user("user", True))
    # เกณฑ์ผลลัพธ์ 3 ข้อ ; เก็บค่าที่บันทึกไว้ใน sessionStorage ให้อยู่ข้าม reload
    pg.add_init_script("""(() => {
      const make = (id, kind, nodeType, weight) => ({ id, kind, metric: kind === 'structure' ? 'structure' : 'count_pct', nodeType, source: 'answer', targetAssetId: null, targetValue: null, strictness: 'normal', zeroAt: null, fullAt: null, weight });
      window.__activityPatch = { criteria: JSON.parse(sessionStorage.getItem('criteria') || 'null')
        || [make('c-structure', 'structure', null, 20), make('a', 'count', 'sift', 40), make('b', 'count', 'orb', 24), make('d', 'count', 'bfmatcher', 16)] };
    })()""")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    editor = pg.get_by_role("region", name="เกณฑ์การตรวจ")
    save = pg.get_by_role("button", name="บันทึก")
    rows = lambda: [" ".join(t.split()) for t in editor.locator('.weight-legend li').all_inner_texts()]
    shares = lambda: [int(i.input_value()) for i in editor.locator('.weight-legend input').all()]
    points = lambda: [int(r.split("· ")[1].split()[0]) for r in rows()]
    ok("Q139 โหลดแล้วแสดงตรงกับค่าที่เก็บ และยังไม่ถือว่าแก้", (shares(), points()) == ([50, 30, 20], [40, 24, 16]) and save.is_disabled(), f"{shares()} {rows()}")
    first = editor.get_by_role("slider", name="เส้นคั่นระหว่าง").first
    first.focus(); pg.keyboard.press("ArrowRight"); pg.keyboard.press("Shift+ArrowRight"); pg.wait_for_timeout(150)
    ok("Q140 ลูกศรเลื่อนทีละ 1 และ Shift ทีละ 10", shares() == [61, 19, 20] and first.get_attribute("aria-valuenow") == "61" and "61%" in first.get_attribute("aria-valuetext"), str(shares()))
    second = editor.get_by_role("slider", name="เส้นคั่นระหว่าง").nth(1)
    box = second.bounding_box()
    pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2); pg.mouse.down()
    pg.mouse.move(box["x"] + box["width"] / 2 + 3000, box["y"] + 10, steps=4); pg.mouse.up(); pg.wait_for_timeout(150)
    ok("Q141 ลากเส้นคั่นจนช่องเหลือ 0: ยังเห็นช่อง และป้ายไม่นับ", shares() == [61, 39, 0] and "ไม่นับ" in rows()[2] and editor.locator('.weight-segment').nth(2).bounding_box()["width"] >= 20, f"{shares()} {rows()}")
    box = second.bounding_box(); before = editor.locator('.weight-bar').bounding_box()
    # ลากกลับมาให้ช่องซ้ายสองช่องรวม 80%
    free = before["width"] - 3 * 24 - 2 * 16
    pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + 10); pg.mouse.down()
    pg.mouse.move(before["x"] + 2 * 24 + 1.5 * 16 + free * 0.8, box["y"] + 10, steps=4); pg.mouse.up(); pg.wait_for_timeout(150)
    ok("Q138 ลากเส้นคั่นไปตำแหน่ง 80%", shares() == [61, 19, 20], str(shares()))
    save.click(); pg.wait_for_timeout(300)
    sent = pg.evaluate("window.__lastPutChanges.criteria")
    ok("Q138 PUT ส่ง weight รายเกณฑ์ รวม 100", [c["weight"] for c in sent] == [20, 49, 15, 16], str([c["weight"] for c in sent]))
    pg.evaluate("sessionStorage.setItem('criteria', JSON.stringify(window.__lastPutChanges.criteria))")
    pg.reload(); pg.wait_for_timeout(900)
    ok("Q139 โหลดใหม่ได้ค่าที่บันทึก", points() == [49, 15, 16] and shares() == [61, 19, 20] and save.is_disabled(), f"{shares()} {rows()}")
    editor.get_by_label("สัดส่วนของ SIFT (%)").fill("50"); pg.wait_for_timeout(150)
    ok("Q140 พิมพ์ตัวเลขแล้วช่องอื่นแบ่งตามสัดส่วน รวม 100", shares()[0] == 50 and sum(shares()) == 100 and sum(points()) == 80, f"{shares()} {points()}")
    editor.get_by_role("button", name="ลบเกณฑ์ข้อที่ 2").click(); pg.wait_for_timeout(150)
    ok("Q142 ลบเกณฑ์ผลลัพธ์: ที่เหลือรับส่วนของมันตามสัดส่วน", sum(points()) == 80 and len(points()) == 2, str(points()))
    editor.get_by_role("button", name="ลบเกณฑ์ข้อที่ 1").click(); pg.wait_for_timeout(150)
    ok("Q142 ไม่มีเกณฑ์โครงสร้าง: ไม่มี slider ชั้นบน ผลลัพธ์ 100", editor.get_by_role("slider", name="แบ่งคะแนน").count() == 0 and sum(points()) == 100, str(points()))
    editor.get_by_role("button", name="ลบเกณฑ์ข้อที่ 2").click(); pg.wait_for_timeout(150)
    ok("Q142 เกณฑ์ผลลัพธ์เดียว: ไม่มีแถบชั้นล่าง", editor.locator('.weight-bar').count() == 0)
    editor.get_by_role("button", name="เพิ่มเกณฑ์").click()
    add = editor.get_by_role("group", name="เพิ่มเกณฑ์", exact=True)
    add.get_by_label("ชนิดผล").select_option("structure")
    add.get_by_role("button", name="เพิ่ม", exact=True).click()
    editor.get_by_role("button", name="ลบเกณฑ์ข้อที่ 1").click(); pg.wait_for_timeout(150)
    top = editor.get_by_role("slider", name="แบ่งคะแนน")
    ok("Q142 ไม่มีเกณฑ์ผลลัพธ์: slider ล็อกที่โครงสร้าง 100%", top.is_disabled() and top.input_value() == "100")
    ok("Q138–Q142 no errors", not errs, str(errs[:2]))

    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__activityPatch = {warnings: ['เกณฑ์ c-align: เฉลยไม่มีโหนด homography-align แล้ว']};")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    ok("T6c คำเตือนของเกณฑ์แสดงที่เกณฑ์", "เฉลยไม่มีโหนด homography-align แล้ว" in pg.get_by_role("listitem", name="เกณฑ์ข้อที่ 1").get_by_role("alert").inner_text())

    # T8: ผลของเฉลยในหน้าออกแบบ
    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__activityPatch = {referenceNeeded: true, referenceStatus: 'running', referenceError: null, referenceOutputs: []};")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    ok("T8 กำลังรันเฉลย พร้อมไอคอนหมุน", "กำลังรันเฉลย" in pg.inner_text('main') and pg.locator('main .animate-spin').count() == 1)
    pg.locator(".answer-preview-node").first.click(); pg.wait_for_timeout(150)
    pg.evaluate("Object.assign(window.__activityStore.l1, {referenceStatus: 'failed', referenceError: 'โหนด SURF: ใช้ไม่ได้'})")
    pg.wait_for_timeout(3600)
    ok("T8 poll แล้วแสดง failed พร้อมเหตุผล", "รันเฉลยไม่สำเร็จ: โหนด SURF: ใช้ไม่ได้" in pg.inner_text('main') and "กำลังรันเฉลย" not in pg.inner_text('main'))
    ok("T8 poll ไม่ล้างฟอร์มที่กำลังแก้", not pg.get_by_role("button", name="บันทึก").is_disabled())
    pg.evaluate("Object.assign(window.__activityStore.l1, {referenceStatus: 'done', referenceError: null})")
    pg.wait_for_timeout(3600)
    ok("T8 จบแล้วหยุด poll", "รันเฉลยไม่สำเร็จ" in pg.inner_text('main'))
    ok("T8 running no errors", not errs, str(errs[:2]))

    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__activityPatch = {referenceNeeded: true, referenceStatus: 'running', referenceError: null, referenceOutputs: []};")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    pg.evaluate("Object.assign(window.__activityStore.l1, {referenceStatus: 'done', warnings: ['เกณฑ์ c-align: ค่าอ้างอิงของเกณฑ์นี้เป็น 0']})")
    pg.wait_for_timeout(3600)
    ok("รันเฉลยจบแล้วคำเตือนค่าอ้างอิงขึ้นที่เกณฑ์", "ค่าอ้างอิงของเกณฑ์นี้เป็น 0" in pg.get_by_role("listitem", name="เกณฑ์ข้อที่ 1").inner_text())
    ok("คำเตือนค่าอ้างอิง no errors", not errs, str(errs[:2]))

    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__activityPatch = {referenceNeeded: true, referenceStatus: 'done', referenceError: null, referenceOutputs: [{nodeId: 'n7', nodeType: 'yolo-train', label: 'YOLO Train', outputs: ['model']}, {nodeId: 'n8', nodeType: 'snake', label: 'Snake', outputs: ['image', 'mask']}]};")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    # Q127: ปุ่มเก็บผลปิดด้วย SHOW_KEEP_REFERENCE_FILES
    ok("T8 ปุ่มเก็บตามชนิดผล", pg.get_by_role("button", name="เก็บ model", exact=False).count() == 0 and pg.get_by_role("button", name="เก็บภาพของ Snake เป็นไฟล์ของบท").count() == 0 and pg.get_by_role("button", name="เก็บ mask", exact=False).count() == 0)
    ok("T8 บอกว่าผู้เรียนเปิดไฟล์ที่เก็บได้", "ผู้เรียนของบทนี้เปิดได้" not in pg.inner_text('main') and "รันเฉลยแล้ว" in pg.inner_text('main'))
    ok("T8 เก็บเป็นไฟล์ของบท", pg.evaluate("window.__kept") is None)
    pg.get_by_role("button", name="รันเฉลยใหม่", exact=True).click(); pg.wait_for_timeout(200)
    dialog = pg.get_by_role("dialog")
    ok("Q106 กดรันเฉลยใหม่แล้วถามยืนยันก่อน", "งานที่ตรวจแล้วไม่เปลี่ยนจนกว่าจะสั่งตรวจใหม่" in dialog.inner_text() and pg.evaluate("window.__runs || 0") == 0)
    dialog.get_by_role("button", name="ยกเลิก").click(); pg.wait_for_timeout(200)
    ok("Q106 ยกเลิกแล้วไม่รัน", pg.get_by_role("dialog").count() == 0 and pg.evaluate("window.__runs || 0") == 0)
    pg.get_by_role("button", name="รันเฉลยใหม่", exact=True).click()
    pg.get_by_role("dialog").get_by_role("button", name="รันใหม่", exact=True).click(); pg.wait_for_timeout(300)
    ok("Q106 ยืนยันแล้วรันแบบ force และปุ่มหายระหว่างรัน", pg.evaluate("[window.__runs, window.__runForce]") == [1, True] and "กำลังรันเฉลย" in pg.inner_text('main') and pg.get_by_role("button", name="รันเฉลยใหม่").count() == 0)
    ok("T8 done no errors", not errs, str(errs[:2]))

    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__activityPatch = {referenceNeeded: true, referenceIdle: true, referenceStatus: 'pending', referenceError: null, referenceOutputs: []};")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    run_button = pg.get_by_role("button", name="รันเฉลย", exact=True)
    ok("T8 เฉลยเก่า: ยังไม่ได้รัน มีปุ่ม ไม่มีไอคอนหมุน", "ยังไม่ได้รันเฉลย" in pg.inner_text('main') and run_button.count() == 1 and pg.locator('main .animate-spin').count() == 0)
    pg.evaluate("window.__activityStore.l1.referenceStatus = 'failed'; window.__activityStore.l1.referenceIdle = false")
    pg.wait_for_timeout(3600)
    ok("T8 เฉลยเก่า: ไม่ poll", "ยังไม่ได้รันเฉลย" in pg.inner_text('main'))
    run_button.click(); pg.wait_for_timeout(300)
    ok("T8 กดรันเฉลยแล้วแสดงกำลังรัน", pg.evaluate("window.__runs") == 1 and "กำลังรันเฉลย" in pg.inner_text('main') and run_button.count() == 0)
    ok("T8 idle no errors", not errs, str(errs[:2]))

    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    ok("T8 ไม่มีเกณฑ์เทียบเฉลย: ไม่มีส่วนผลของเฉลย", "ผลของเฉลย" not in pg.inner_text('main'))

    # T6c: Lab ไม่มีเฉลย
    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__assets = [];")
    pg.goto(BASE+"/teach/c3/lessons/l2/lab"); pg.wait_for_timeout(700)
    pg.get_by_role("button", name="สร้าง Lab แบบไม่มีเฉลย").click(); pg.wait_for_timeout(500)
    editor = pg.get_by_role("region", name="เกณฑ์การตรวจ")
    # Q154: โหมดเป้าหมาย/ตัวเลขซ่อนด้วยค่าคงที่ ตรวจของเดิมเมื่อเปิดกลับ
    non_answer = "const SHOW_NON_ANSWER_MODES: boolean = true" in open(_os_root + "/my-react-flow-app/src/platform/CriteriaEditor.tsx").read()
    if not non_answer:
        ok("Q154 Lab ไม่มีเฉลย: ไม่มีปุ่มเพิ่ม และบอกให้ตั้งเฉลยก่อน", "ตั้งเฉลยก่อนจึงเพิ่มเกณฑ์ได้" in editor.inner_text() and editor.get_by_role("button", name="เพิ่มเกณฑ์").count() == 0 and editor.get_by_role("button", name="กำหนดค่าขั้นต่ำ").count() == 0 and editor.get_by_role("button", name="อัปโหลดผลลัพธ์ที่ต้องการ").count() == 0)
    else:
        ok("T6c Lab ไม่มีเฉลยแสดง 2 ปุ่ม", editor.get_by_role("button", name="อัปโหลดผลลัพธ์ที่ต้องการ").count() == 1 and editor.get_by_role("button", name="กำหนดค่าขั้นต่ำ").count() == 1 and editor.get_by_role("button", name="เพิ่มเกณฑ์").count() == 0)
        editor.get_by_role("button", name="กำหนดค่าขั้นต่ำ").click()
        add = editor.get_by_role("group", name="กำหนดค่าขั้นต่ำ")
        add.get_by_label("โหนด").select_option("flannmatcher")
        add.get_by_label("ค่าขั้นต่ำ").fill("30")
        add.get_by_role("button", name="เพิ่ม", exact=True).click()
        ok("T6c เกณฑ์ตัวเลข: ประโยคอย่างน้อย 30", "จำนวนคู่ที่จับได้อย่างน้อย 30" in editor.inner_text())
        editor.get_by_role("button", name="อัปโหลดผลลัพธ์ที่ต้องการ").click()
        editor.get_by_label("เลือกภาพเป้าหมาย").set_input_files(files=[{"name": "goal.png", "mimeType": "image/png", "buffer": b"x"}])
        pg.wait_for_timeout(500)
        ok("T6c อัปโหลดเป้าหมายแบบซ่อน", pg.evaluate("window.__lastUpload.options.hidden") is True)
        ok("T6c ได้เกณฑ์ target_file น้ำหนัก 0", "พื้นที่ที่แบ่งได้ตรงกับภาพเป้าหมาย" in editor.inner_text())
        pg.get_by_role("button", name="บันทึก").click(); pg.wait_for_timeout(300)
        got = pg.evaluate("window.__lastPutChanges.criteria")
        ok("T6c PUT ของ Lab ไม่มีเฉลย", [(c["source"], c["targetValue"], c["targetAssetId"], c["weight"]) for c in got] == [("number", 30, None, 100), ("target_file", None, "77", 0)], str(got)[:300])
    ok("T6c no-answer no errors", not errs, str(errs[:2]))

    # Q152, Q154–Q157: เกณฑ์รายโหนดและหน้าตั้งเกณฑ์แบบง่าย ; nodeOrder จาก server ให้ n4 เป็น SIFT #1
    pg, errs = page_for(user("user", True))
    pg.add_init_script("""(() => {
      const make = (id, kind, nodeType, weight, extra) => ({ id, kind, metric: kind === 'structure' ? 'structure' : kind === 'align' ? 'corner_px' : 'count_pct', nodeType, source: 'answer', targetAssetId: null, targetValue: null, strictness: 'normal', zeroAt: null, fullAt: null, weight, ...extra });
      window.__activityPatch = { nodeOrder: ['n1', 'n2', 'n4', 'n3', 'n5', 'n6'], criteria: [
        make('a', 'count', 'sift', 0, { nodeId: 'n4' }), make('b', 'count', 'sift', 0, { nodeId: 'n3' }),
        make('m', 'count', 'flannmatcher', 0, { nodeId: 'n5', source: 'number', targetValue: 30 }),
        make('h', 'align', 'homography-align', 0, { nodeId: 'n6' }), make('c-structure', 'structure', null, 100)] };
    })()""")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    editor = pg.get_by_role("region", name="เกณฑ์การตรวจ")
    names = editor.locator('.weight-name').all_inner_texts()
    ok("Q152 ชื่อโหนดซ้ำมีเลขตามลำดับของ server", names[:3] == ["SIFT #1", "SIFT #2", "FLANN Matcher"], str(names))
    ok("Q152 การ์ดเกณฑ์บอกโหนดเดียวกัน", "โหนด SIFT #2" in editor.get_by_role("listitem", name="เกณฑ์ข้อที่ 2").inner_text())
    hint = "เลื่อน slider ด้านบนเพื่อให้ส่วนผลลัพธ์มีคะแนน"
    opacity = lambda: float(editor.locator('.weight-bar').evaluate("e => getComputedStyle(e).opacity"))
    ok("Q156 ผลลัพธ์ 0%: แถบจาง มีข้อความ และไม่ขึ้นป้ายไม่นับ", hint in editor.inner_text() and opacity() < 1 and "ไม่นับ" not in editor.inner_text())
    editor.get_by_role("slider", name="แบ่งคะแนน").fill("0"); pg.wait_for_timeout(150)
    editor.get_by_label("สัดส่วนของ SIFT #1 (%)").fill("0"); pg.wait_for_timeout(150)
    ok("Q156 มีคะแนนแล้ว: ไม่จาง และป้ายไม่นับเฉพาะช่องที่ตั้ง 0%", hint not in editor.inner_text() and opacity() == 1 and editor.locator('.weight-off').count() == 1)
    levels = editor.get_by_role("group", name="ความเข้มงวด", exact=True)
    pressed = lambda: [b.get_attribute("aria-pressed") for b in levels.get_by_role("button").all()]
    ok("Q155 ปุ่มชุดเดียว ไม่มีปุ่มรายการ์ด พร้อมคำอธิบาย", editor.get_by_role("button", name="ผ่อนปรน").count() == 1 and pressed() == ["false", "true", "false"] and "ต้องใกล้เฉลยระดับปานกลาง" in editor.inner_text())
    levels.get_by_role("button", name="ผ่อนปรน").click()
    ok("Q155 กดแล้วเปลี่ยนคำอธิบาย", pressed() == ["true", "false", "false"] and "ใกล้เฉลยพอประมาณก็ได้คะแนน" in editor.inner_text())
    card = editor.get_by_role("listitem", name="เกณฑ์ข้อที่ 1")
    card.locator("summary").click()
    card.get_by_label("ช่วงต่างที่ยังได้ 100% (±%)").fill("7")
    levels.get_by_role("button", name="เข้มงวด").click()
    pg.get_by_role("button", name="บันทึก").click(); pg.wait_for_timeout(300)
    sent = pg.evaluate("window.__lastPutChanges.criteria")
    ok("Q155 เกณฑ์กำหนดเองและเกณฑ์อ่านอย่างเดียวไม่ตามปุ่มกลาง", [c["strictness"] for c in sent] == ["custom", "strict", "normal", "strict", "normal"], str([c["strictness"] for c in sent]))
    third = editor.get_by_role("listitem", name="เกณฑ์ข้อที่ 3")
    third.locator("summary").click()
    ok("Q154 เกณฑ์ตัวเลขเดิมอ่านได้อย่างเดียว ไม่มีแหล่งอ้างอิง", "จำนวนคู่ที่จับได้อย่างน้อย 30" in third.inner_text() and third.get_by_label("ค่าอ้างอิง", exact=True).is_disabled() and "แหล่งอ้างอิง" not in editor.inner_text())
    ok("Q157 ทุกโหนดมีเกณฑ์และโครงสร้างแล้ว ปุ่มเพิ่มปิด", editor.get_by_role("button", name="เพิ่มเกณฑ์").is_disabled())
    editor.get_by_role("button", name="ลบเกณฑ์ข้อที่ 2").click()
    editor.get_by_role("button", name="เพิ่มเกณฑ์").click()
    add = editor.get_by_role("group", name="เพิ่มเกณฑ์", exact=True)
    ok("Q157 เหลือเฉพาะโหนดที่ยังไม่มีเกณฑ์", add.get_by_label("โหนด").locator("option").all_inner_texts() == ["SIFT #2"])
    add.get_by_role("button", name="เพิ่ม", exact=True).click()
    ok("Q155 ระดับไม่เท่ากัน: ไม่เลือกสักปุ่ม", pressed() == ["false"] * 3 and "แต่ละเกณฑ์ตั้งไม่เท่ากัน" in editor.inner_text())
    pg.get_by_role("button", name="บันทึก").click(); pg.wait_for_timeout(300)
    last = pg.evaluate("window.__lastPutChanges.criteria.at(-1)")
    ok("Q157 เกณฑ์ใหม่มี nodeId", (last["nodeId"], last["nodeType"], last["weight"]) == ("n3", "sift", 0), str(last))
    ok("Q152–Q157 no errors", not errs, str(errs[:2]))

    # Q163: ช่องขั้นสูงของเกณฑ์ ratio บอกค่าของระดับที่ใช้อยู่ทั้งสองช่อง
    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__activityPatch = { criteria: [{ id: 'v', kind: 'higher', metric: 'ratio', nodeType: 'yolo-train', source: 'answer', targetAssetId: null, targetValue: null, strictness: 'normal', zeroAt: null, fullAt: null, weight: 100 }] };")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    editor = pg.get_by_role("region", name="เกณฑ์การตรวจ")
    editor.locator("summary").click()
    hints = lambda: [editor.get_by_label(f"ได้ {pct}% ที่ (เท่าของค่าอ้างอิง)").get_attribute("placeholder") for pct in (0, 100)]
    normal = hints()
    editor.get_by_role("button", name="เข้มงวด", exact=True).click()
    ok("Q163 placeholder ช่อง 0% และ 100% ตามระดับ", (normal, hints()) == (["0.8", "0.9"], ["0.9", "0.95"]), f"{normal} {hints()}")
    ok("Q163 no errors", not errs, str(errs[:2]))

    # Q165: ค่าจางของแต่ละกลุ่ม และปุ่ม (i) เปิดคำอธิบายของกลุ่มนั้นโดยไม่เปิดปิดส่วนขั้นสูง
    pg, errs = page_for(user("user", True))
    pg.add_init_script("""const make = (id, kind, metric, nodeType) => ({ id, kind, metric, nodeType, source: 'answer', targetAssetId: null, targetValue: null, strictness: 'normal', zeroAt: null, fullAt: null, weight: id === 's' ? 100 : 0 });
      window.__activityPatch = { percentCriteria: true, criteria: [make('s', 'count', 'count_pct', 'sift'), make('f', 'count', 'count_pct', 'flannmatcher'), make('y', 'higher', 'ratio', 'yolo-train'), make('m', 'mask', 'iou', 'otsu'), make('a', 'align', 'corner_px', 'homography-align')] };""")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    editor = pg.get_by_role("region", name="เกณฑ์การตรวจ")
    cards = [editor.get_by_role("listitem", name=f"เกณฑ์ข้อที่ {n}") for n in range(1, 6)]
    faded = []
    for card in cards:
        card.locator("summary").click(position={"x": 5, "y": 5})
        faded.append([card.locator(".criterion-advanced input").nth(i).get_attribute("placeholder") for i in range(2)])
    ok("Q165 ค่าจางตามกลุ่มของโหนด", faded == [["10", "20"], ["25", "50"], ["15", "30"], ["15", "40"], ["1", "3"]], str(faded))
    reasons = ["รันซ้ำด้วยภาพและค่าเดิม", "ต้นไม้สุ่ม", "การเทรนสุ่มน้ำหนัก", "ขอบของ mask", "ด้านยาวของภาพ ค่าจึงเล็ก"]
    shown = []
    for card, reason in zip(cards, reasons):
        details = card.locator("details")
        button = card.get_by_role("button", name="เหตุผลของค่าความคลาดเคลื่อน")
        before = details.get_attribute("open")
        button.click()
        dialog = pg.get_by_role("dialog")
        shown.append(reason in dialog.inner_text() and "(ใช้อยู่)" in dialog.locator("tr[aria-current]").inner_text() and details.get_attribute("open") == before)
        dialog.get_by_role("button", name="ปิดหน้าต่าง").click()
    ok("Q165 ปุ่ม i เปิดคำอธิบายตรงกลุ่ม ส่วนขั้นสูงไม่เปลี่ยน", shown == [True] * 5, str(shown))
    cards[1].locator("summary").click(position={"x": 5, "y": 5})  # ปิด
    button = cards[1].get_by_role("button", name="เหตุผลของค่าความคลาดเคลื่อน FLANN Matcher")
    keys = []
    for key in ("Enter", "Space"):
        button.focus(); pg.keyboard.press(key); pg.wait_for_timeout(150)
        dialog = pg.get_by_role("dialog")
        keys.append(dialog.count() == 1 and cards[1].locator("details").get_attribute("open") is None)
        rows = dialog.locator("tbody tr").all_inner_texts()
        pg.keyboard.press("Escape"); pg.wait_for_timeout(150)
    ok("Q165 กดปุ่ม i ด้วยคีย์บอร์ดได้", keys == [True, True], str(keys))
    ok("Q165 ตารางเรียง เข้มงวด ปกติ ผ่อนปรน", [r.split() for r in rows] == [["เข้มงวด", "15%", "30%"], ["ปกติ", "(ใช้อยู่)", "25%", "50%"], ["ผ่อนปรน", "40%", "80%"]], str(rows))
    ok("Q165 no errors", not errs, str(errs[:2]))

    # โหมด % (PERCENT_CRITERIA เปิด): ช่อง % การตรวจลำดับ ปุ่มกลาง และค่าที่ส่ง
    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__activityPatch = { percentCriteria: true };")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    editor = pg.get_by_role("region", name="เกณฑ์การตรวจ")
    first = editor.get_by_role("listitem", name="เกณฑ์ข้อที่ 1")
    levels = editor.get_by_role("group", name="ความเข้มงวด", exact=True)
    levels.get_by_role("button", name="เข้มงวด", exact=True).click()
    save = pg.get_by_role("button", name="บันทึก")
    first.locator("summary").click()
    full = first.get_by_label("ได้เต็มถ้าห่างไม่เกิน (%)")
    zero = first.get_by_label("ได้ 0 ถ้าห่างตั้งแต่ (%)")
    ok("T6c ขั้นสูงบอกค่าของระดับที่ใช้อยู่เป็นตัวจาง (strict align 0.5 / 1.5)", (full.get_attribute("placeholder"), zero.get_attribute("placeholder"), full.input_value(), zero.input_value()) == ("0.5", "1.5", "", ""))
    full.fill("3"); pg.wait_for_timeout(150)
    ok("Q166 ได้เต็มต้องน้อยกว่าได้ 0 ไม่งั้นบันทึกไม่ได้", save.is_disabled() and "ต้องเป็น 0 ≤ ได้เต็ม (3%) < ได้ 0 (1.5%) ≤ 100" in editor.inner_text())
    full.fill("1"); pg.wait_for_timeout(150)
    ok("T6c แก้ตัวเลขแล้วเป็นกำหนดเอง", "กำหนดเอง" in first.inner_text() and levels.get_by_role("button", name="เข้มงวด", exact=True).get_attribute("aria-pressed") == "false")
    save.click(); pg.wait_for_timeout(300)
    got = pg.evaluate("window.__lastPutChanges.criteria[0]")
    ok("T6c PUT กำหนดเองส่งเฉพาะช่อง % ที่ใส่", (got["strictness"], got["zeroAt"], got["fullAt"], got["fullPct"], got.get("zeroPct")) == ("strict", None, None, 1, None), str(got))
    ok("โหมด % no errors", not errs, str(errs[:2]))

    # โหมดเดิม (Q170–Q173): ปุ่ม (i) บอกหน่วยของตัววัด, FLANN ผ่อนปรน ±40, ค่า % ที่เคยพิมพ์ส่งกลับตามเดิม
    pg, errs = page_for(user("user", True))
    pg.add_init_script("""const make = (id, kind, metric, nodeType, extra) => ({ id, kind, metric, nodeType, source: 'answer', targetAssetId: null, targetValue: null, strictness: 'normal', zeroAt: null, fullAt: null, weight: id === 's' ? 100 : 0, ...extra });
      window.__activityPatch = { criteria: [make('s', 'count', 'count_pct', 'sift', { fullPct: 7, zeroPct: 13 }), make('f', 'count', 'count_pct', 'flannmatcher'), make('y', 'higher', 'ratio', 'yolo-train'), make('m', 'mask', 'iou', 'otsu'), make('a', 'align', 'corner_px', 'homography-align')] };""")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    editor = pg.get_by_role("region", name="เกณฑ์การตรวจ")
    cards = [editor.get_by_role("listitem", name=f"เกณฑ์ข้อที่ {n}") for n in range(1, 6)]
    ok("Q173 ค่า % ที่ซ่อนอยู่ไม่นับเป็นกำหนดเอง", "กำหนดเอง" not in editor.inner_text() and "(%)" not in editor.inner_text())
    editor.get_by_role("button", name="ผ่อนปรน").click()
    cards[1].locator("summary").click(position={"x": 5, "y": 5})
    flann = [cards[1].get_by_label(label).input_value() for label in ("ช่วงต่างที่ได้ 0% (±%, ว่าง = 2 เท่าของช่วง 100%)", "ช่วงต่างที่ยังได้ 100% (±%)")]
    ok("Q171 FLANN ผ่อนปรน ±40 ได้ 0 ที่ 80", flann == ["80", "40"], str(flann))
    expected = [("±20%", "±40%"), ("±40%", "±80%"), ("≥ 0.8 เท่าของเฉลย", "≤ 0.6 เท่า"), ("IoU ≥ 0.7", "IoU ≤ 0.3"), ("คลาดไม่เกิน 10 px", "คลาดตั้งแต่ 40 px")]
    shown = []
    for card, texts in zip(cards, expected):
        details = card.locator("details")
        before = details.get_attribute("open")
        card.get_by_role("button", name="เหตุผลของค่าความคลาดเคลื่อน").click()
        dialog = pg.get_by_role("dialog")
        used = dialog.locator("tr[aria-current]").inner_text()
        shown.append(all(text in used for text in texts) and details.get_attribute("open") == before)
        if card is cards[4]:
            ok("Q172 เหตุผลของ align เป็นพิกเซล", "ภาพใหญ่คลาดเป็นพิกเซลได้มากกว่าภาพเล็ก" in dialog.inner_text() and "ด้านยาว" not in dialog.inner_text())
        dialog.get_by_role("button", name="ปิดหน้าต่าง").click()
    ok("Q172 ปุ่ม i แสดงหน่วยเดิมของระดับที่ใช้อยู่ ส่วนขั้นสูงไม่เปลี่ยน", shown == [True] * 5, str(shown))
    pg.get_by_role("button", name="บันทึก").click(); pg.wait_for_timeout(300)
    sent = pg.evaluate("window.__lastPutChanges.criteria[0]")
    ok("Q173 บันทึกแล้วค่า % เดิมไม่หาย", (sent["fullPct"], sent["zeroPct"], sent["strictness"]) == (7, 13, "lenient"), str(sent))
    cards[3].locator("summary").click(position={"x": 5, "y": 5})
    cards[3].get_by_label("ค่าที่ได้ 100%").fill("0.9")
    cards[3].get_by_role("button", name="เหตุผลของค่าความคลาดเคลื่อน").click()
    dialog = pg.get_by_role("dialog")
    ok("Q172 กำหนดเองบอกค่าที่ใช้จริง", "ข้อนี้กำหนดเอง: ได้เต็ม: IoU ≥ 0.9 · ได้ 0: IoU ≤ 0.3" in dialog.inner_text() and dialog.locator("tr[aria-current]").count() == 0)
    dialog.get_by_role("button", name="ปิดหน้าต่าง").click()
    ok("Q172 no errors", not errs, str(errs[:2]))
    # T6c: ป้ายและปุ่มซ่อนไฟล์ในรายการไฟล์ของบท
    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__targetId = '2'; window.__assets = ['1','2'].map((id) => ({ id, kind: 'image', name: 'f' + id + '.png', size: 100, contentType: 'image/png', url: null, fileUrl: '/api/lesson-assets/' + id + '/file', source: 'upload', hiddenFromLearners: id === '2', createdAt: '2026-11-01T00:00:00Z' }));")
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.get_by_role("button", name="แก้ บทที่ 1").click(); pg.wait_for_timeout(500)
    files = pg.get_by_role("region", name="ไฟล์ของบท")
    ok("T6c ป้ายซ่อนจากผู้เรียนเฉพาะไฟล์ที่ซ่อน", files.get_by_text("ซ่อนจากผู้เรียน", exact=True).count() == 1)
    files.get_by_role("button", name="ซ่อน f1.png จากผู้เรียน").click(); pg.wait_for_timeout(300)
    ok("T6c สลับเป็นซ่อน", files.get_by_text("ซ่อนจากผู้เรียน", exact=True).count() == 2)
    files.get_by_role("button", name="แสดง f2.png ให้ผู้เรียน").click(); pg.wait_for_timeout(300)
    ok("T6c 409 แสดงข้อความจาก server", "ต้องซ่อนจากผู้เรียนเสมอ" in pg.inner_text('body') and files.get_by_text("ซ่อนจากผู้เรียน", exact=True).count() == 2)
    ok("T6c asset no errors", not errs, str(errs[:2]))

    # ป้ายรุ่นเฉลยในรายการไฟล์ของบท (Q120-Q122)
    pg, errs = page_for(user("user", True))
    pg.add_init_script("const f = (id, extra) => ({ id, kind: 'image', name: 'f' + id + '.png', size: 100, contentType: 'image/png', url: null, fileUrl: '/api/lesson-assets/' + id + '/file', source: 'answer_run', hiddenFromLearners: false, createdAt: '2026-11-01T00:00:00Z', ...extra }); window.__assets = [f('1', { source: 'upload', usedInAnswer: true }), f('2', { answerVersion: 3 }), f('3', { answerVersion: null })];")
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.get_by_role("button", name="แก้ บทที่ 1").click(); pg.wait_for_timeout(500)
    files = pg.get_by_role("region", name="ไฟล์ของบท")
    version = pg.evaluate("window.__activityStore.l1.version")
    ok("รุ่นเฉลย หัวส่วนไฟล์ของบท", files.get_by_text(f"เฉลยตอนนี้ v{version}", exact=True).count() == (1 if pg.evaluate("window.__activityStore.l1.hasAnswer !== false") else 0) == 1, files.inner_text())
    ok("รุ่นเฉลย ป้ายจากเฉลยมีรุ่น ไฟล์เก่าไม่มี", files.get_by_text("จากเฉลย v3", exact=True).count() == 1 and files.get_by_text("จากเฉลย", exact=True).count() == 1)
    ok("รุ่นเฉลย ป้ายใช้ในเฉลย", files.get_by_text("ใช้ในเฉลย", exact=True).count() == 1)
    ok("รุ่นเฉลย no errors", not errs, str(errs[:2]))

    # Q128/Q130: ไฟล์แยกตามรุ่นเฉลย และย้อนไปใช้รุ่นเก่า
    pg, errs = page_for(user("user", True))
    pg.add_init_script("""window.__assets = ['1','2','3','4'].map((id) => ({ id, kind: 'image', name: 'f' + id + '.png', size: 100, contentType: 'image/png', url: null, fileUrl: '/api/lesson-assets/' + id + '/file', source: 'upload', usedInAnswer: id === '1', hiddenFromLearners: id === '2', createdAt: '2026-11-01T00:00:00Z' }));
      window.__history = { currentAssetIds: ['1', '2'], versions: [{ version: 1, createdAt: '2026-11-01T00:00:00Z', assetIds: ['3'], sameAsCurrent: false }] };""")
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.get_by_role("button", name="แก้ บทที่ 1").click(); pg.wait_for_timeout(500)
    files = pg.get_by_role("region", name="ไฟล์ของบท")
    version = pg.evaluate("window.__activityStore.l1.version")
    top = files.get_by_role("group", name="ไฟล์สำหรับ Lab")
    ok("Q128 ส่วนบนมีเฉพาะไฟล์ของเฉลยตอนนี้ รวมไฟล์เป้าหมาย", top.locator(".asset-name").all_inner_texts() == ["f1.png", "f2.png"] and top.get_by_text(f"ใช้ในเฉลย v{version}", exact=True).count() == 2, top.inner_text())
    ok("Q128 รุ่นก่อนพับไว้", not files.get_by_role("group", name="เฉลย v1").is_visible())
    files.get_by_text("เฉลยรุ่นก่อน", exact=True).click()
    ok("Q128 กลุ่มรุ่นเก่าและก่อนมีประวัติ", files.get_by_role("group", name="เฉลย v1").locator(".asset-name").all_inner_texts() == ["f3.png"] and files.get_by_role("group", name="ก่อนมีประวัติ").locator(".asset-name").all_inner_texts() == ["f4.png"] and files.get_by_role("button", name="ลบ f3.png").count() == 1)
    files.get_by_role("button", name="ใช้เฉลยรุ่นนี้ v1").click(); pg.wait_for_timeout(200)
    confirm = pg.get_by_role("dialog", name="ใช้เฉลยรุ่น v1")
    ok("Q130 ถามยืนยันก่อนย้อน", confirm.count() == 1 and pg.evaluate("window.__restored") is None)
    pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
    ok("Q130 Escape ปิดเฉพาะหน้าต่างยืนยัน", confirm.count() == 0 and files.count() == 1 and pg.evaluate("window.__restored") is None)
    files.get_by_role("button", name="ใช้เฉลยรุ่นนี้ v1").click()
    confirm.get_by_role("button", name="ใช้รุ่นนี้", exact=True).click(); pg.wait_for_timeout(400)
    ok("Q130 ยืนยันแล้วย้อน และหน้าต่างแก้บทยังอยู่", pg.evaluate("window.__restored") == ["l1", 1] and files.count() == 1 and "ใช้เฉลยรุ่น v1 แล้ว" in pg.inner_text('body'))
    pg.evaluate("window.__restoreError = 'ใช้เฉลยรุ่นนี้ไม่ได้ เพราะไฟล์ถูกลบไปแล้ว: a.png'")
    files.get_by_role("button", name="ใช้เฉลยรุ่นนี้ v1").click()
    confirm.get_by_role("button", name="ใช้รุ่นนี้", exact=True).click(); pg.wait_for_timeout(400)
    ok("Q130 ไฟล์ถูกลบแสดงข้อความจาก server", "ไฟล์ถูกลบไปแล้ว: a.png" in pg.inner_text('body'))
    ok("Q128 no errors", not errs, str(errs[:2]))

    # ---- B5: กรองงานที่ส่งตามกลุ่ม (learningApi ตัวจริง, API จำลอง) ----
    def submissions_page(rows, teach=True, width=1440):
        pg = b.new_page(viewport={"width": width, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        def api(route, request):
            path = request.url.split('?')[0]
            if path.endswith('/api/auth/me'):
                return route.fulfill(json=user("user", teach))
            if path.endswith('/api/submissions'):
                return route.fulfill(json={"rows": rows})
            return route.fulfill(json=[])
        pg.route("**/api/**", api)
        pg.goto(BASE+"/submissions"); pg.locator('main tbody tr').first.wait_for()
        return pg, errs
    handed = lambda uid, name, **group: {"course_id": 1, "course_title": "C", "lesson_id": 2, "lesson_title": "L", "user_id": uid,
        "user_name": name, "best_score": 8, "max_score": 10, "attempts": 1, "last_submitted_at": "2026-12-04T08:00:00Z", "status": "done", **group}
    long_name = "นักศึกษาชั้นปีที่หนึ่งสาขาวิศวกรรมคอมพิวเตอร์และปัญญาประดิษฐ์รหัสหกแปด"
    g68, g69 = {"id": 1, "name": long_name}, {"id": 2, "name": "รุ่น 69"}
    mixed = [handed(5, "ก", group=g68), handed(6, "ข", group=g69), handed(7, "ค", group=None)]
    pg, errs = submissions_page(mixed)
    pick = pg.get_by_label("กรองตามกลุ่ม")
    people = lambda: [t.strip() for t in pg.locator('main tbody tr td:nth-child(3)').all_inner_texts()]
    heads = lambda: [t.strip() for t in pg.locator('main thead th').all_inner_texts()]
    badge = lambda: pg.locator('main .page-heading .badge').inner_text().strip()
    clear = pg.get_by_role("button", name="ล้างตัวกรอง")
    options = [t.strip() for t in pick.locator('option').all_inner_texts()]
    ok("B5 ตัวกรองมีกลุ่มที่อยู่ในแถว และไม่มีกลุ่ม ; คอลัมน์กลุ่มอยู่ข้างผู้เรียน",
       options == ["ทุกกลุ่ม", long_name, "รุ่น 69", "ไม่มีกลุ่ม"] and heads()[2:4] == ["ผู้เรียน", "กลุ่ม"]
       and [t.strip() for t in pg.locator('main tbody td.users-group').all_inner_texts()] == [long_name, "รุ่น 69", "ไม่มีกลุ่ม"],
       f"{options} {heads()}")
    ok("B5 ยังไม่กรอง: จำนวนทั้งหมด ไม่มีปุ่มล้าง", badge() == "3 รายการ" and clear.count() == 0, badge())
    pick.select_option("2")
    one = (people(), badge())
    pick.select_option("none")
    none = people()
    ok("B5 กรองตามกลุ่มและไม่มีกลุ่ม บอกจำนวนที่แสดง", one == (["ข"], "แสดง 1 จาก 3 รายการ") and none == ["ค"], f"{one} {none}")
    clear.click()
    ok("B5 ล้างตัวกรองกลับมาครบ", people() == ["ก", "ข", "ค"] and pick.input_value() == "" and clear.count() == 0)
    pg.set_viewport_size({"width": 375, "height": 812}); pg.wait_for_timeout(300)
    pick.select_option("1")
    box, button = pick.bounding_box(), clear.bounding_box()
    ok("B5 375px: ตัวกรองกับปุ่มล้างอยู่บรรทัดเดียว ชื่อยาวไม่ล้นจอ",
       abs(box["y"] - button["y"]) < 10 and button["x"] + button["width"] <= 375
       and pg.evaluate("() => [...document.querySelectorAll('main *')].every(e => e.closest('thead') || e.tagName === 'OPTION' || e.getBoundingClientRect().right <= innerWidth + 1)"),
       f"{box} {button}")
    ok("B5 ไม่มี error", not errs, str(errs[:2])); pg.close()
    pg, errs = submissions_page([handed(5, "ก", group=g68), handed(6, "ข", group=g68)])
    options = [t.strip() for t in pg.get_by_label("กรองตามกลุ่ม").locator('option').all_inner_texts()]
    ok("B5 ทุกคนมีกลุ่ม: ไม่มีตัวเลือกไม่มีกลุ่ม", options == ["ทุกกลุ่ม", long_name], str(options)); pg.close()
    pg, errs = submissions_page([handed(5, "ก", group=None)])
    options = [t.strip() for t in pg.get_by_label("กรองตามกลุ่ม").locator('option').all_inner_texts()]
    cells = [t.strip() for t in pg.locator('main tbody td.users-group').all_inner_texts()]
    ok("B5 Q308 ยังไม่มีใครมีกลุ่ม: ตัวกรองและคอลัมน์ยังแสดง",
       options == ["ทุกกลุ่ม", "ไม่มีกลุ่ม"] and pg.get_by_role("columnheader", name="กลุ่ม").count() == 1
       and cells == ["ไม่มีกลุ่ม"], f"{options} {cells}"); pg.close()
    pg, errs = submissions_page([handed(4, "U")], False)
    ok("B5 ฝั่งผู้เรียน: ไม่มีตัวกรอง คอลัมน์ หรือจำนวน",
       pg.get_by_label("กรองตามกลุ่ม").count() == 0 and pg.get_by_role("columnheader", name="กลุ่ม").count() == 0
       and pg.locator('main .page-heading .badge').count() == 0, pg.inner_text('main')[:120]); pg.close()
    pg = b.new_page()
    pg.route("**/api/**", lambda r, q: r.fulfill(json=user("user", True) if q.url.split('?')[0].endswith('/api/auth/me')
                                                  else {"rows": []} if q.url.split('?')[0].endswith('/api/submissions') else []))
    pg.goto(BASE+"/submissions"); pg.get_by_text("ยังไม่มีงานให้ตรวจ").wait_for()
    ok("B5 ไม่มีงานส่งเลย: หน้าว่างเดิม ไม่มีตัวกรอง", pg.get_by_label("กรองตามกลุ่ม").count() == 0); pg.close()

    # ---- T10b: หน้างานที่ส่งของผู้สอน ----
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    buttons = pg.locator('[aria-label^="งานที่ส่งของ"]')
    ok("T10b ปุ่มงานที่ส่งมีเฉพาะบทที่มี Lab", buttons.count() == 1 and buttons.get_attribute("aria-label") == "งานที่ส่งของ บทที่ 1")
    buttons.click(); pg.wait_for_timeout(700)
    modal = pg.locator('.modal')
    row = modal.locator('tbody tr')
    ok("T10b ตารางผู้เรียน คะแนนดีที่สุด จำนวนครั้ง", row.count() == 1 and all(w in row.inner_text() for w in ("ผู้เรียน ก", "8/10", "2")), row.inner_text())
    modal.get_by_role("button", name="ผู้เรียน ก").click(); pg.wait_for_timeout(900)
    work = modal.get_by_role("region", name="งานที่เลือก")
    text = work.inner_text()
    ok("T10b เปิดครั้งล่าสุด: เกณฑ์เป็นประโยคของผู้สอน เหตุผลเต็ม คะแนนอัตโนมัติ", all(w in text for w in ("ภาพจัดตำแหน่งได้ตรงกับเฉลย", "น้ำหนัก 100%", "เหตุผลเต็มของผู้สอน", "คะแนนอัตโนมัติ: 8", "คะแนน 8/10")), text)
    ok("T10b workflow อ่านอย่างเดียว: 3 โหนด ไม่ใช่ปุ่ม ไม่มีป้ายสถานะ", work.locator('.answer-preview-node').count() == 3 and work.locator('.answer-preview-node[role="button"]').count() == 0 and work.locator('.answer-preview .badge').count() == 0)
    work.get_by_role("button", name="แก้คะแนน").click(); pg.wait_for_timeout(200)
    save = work.get_by_role("button", name="บันทึกคะแนน")
    work.get_by_label("คะแนนใหม่ (เต็ม 10)").fill("9")
    ok("T10b แก้คะแนนต้องมีเหตุผล", save.is_disabled())
    work.get_by_label("เหตุผล").fill("   ")
    ok("T10b เหตุผลที่มีแต่ช่องว่างไม่นับ", save.is_disabled())
    work.get_by_label("เหตุผล").fill("ดูงานแล้ว")
    work.get_by_label("คะแนนใหม่ (เต็ม 10)").fill("11")
    ok("T10b คะแนนเกินเต็มบันทึกไม่ได้", save.is_disabled())
    work.get_by_label("คะแนนใหม่ (เต็ม 10)").fill("9")
    save.click(); pg.wait_for_timeout(700)
    text = work.inner_text()
    ok("T10b บันทึกแล้วแสดงคะแนนที่แก้และเหตุผล", pg.evaluate("window.__overrides") == [{"id": "2", "score": 9, "reason": "ดูงานแล้ว"}] and all(w in text for w in ("คะแนน 9/10", "ผู้สอนแก้คะแนน", "คะแนนที่แก้: 9", "เหตุผล: ดูงานแล้ว", "คะแนนอัตโนมัติ: 8")), text)
    modal.get_by_role("button", name="ครั้งที่ 1").click(); pg.wait_for_timeout(700)
    ok("T10b เลือกครั้งก่อนได้", "คะแนน 5/10" in work.inner_text(), work.inner_text())
    dialogs = []
    answer = {"ok": False}
    pg.on("dialog", lambda d: (dialogs.append(d.message), d.accept() if answer["ok"] else d.dismiss()))
    modal.get_by_role("button", name="ตรวจใหม่ทั้งหมด").click(); pg.wait_for_timeout(400)
    ok("T10b ตรวจใหม่ทั้งหมดมี confirm กดยกเลิกไม่สั่ง", len(dialogs) == 1 and pg.evaluate("window.__regrades") == 0)
    answer["ok"] = True
    modal.get_by_role("button", name="ตรวจใหม่ทั้งหมด").click(); pg.wait_for_timeout(500)
    ok("T10b ยืนยันแล้วแสดงจำนวนงานที่เข้าคิว", pg.evaluate("window.__regrades") == 1 and "เข้าคิวตรวจใหม่ 2 งาน" in modal.inner_text())
    pg.set_viewport_size({"width": 375, "height": 812}); pg.wait_for_timeout(500)
    m = pg.evaluate("() => ({ scroll: document.querySelector('.modal').scrollWidth, width: document.querySelector('.modal').clientWidth, min: Math.min(...[...document.querySelectorAll('.modal .btn, .modal summary')].map((e) => e.getBoundingClientRect().height)) })")
    ok("T10b จอแคบไม่ล้นแนวนอนและปุ่มสูง >= 32px", m["scroll"] <= m["width"] and m["min"] >= 32, json.dumps(m))
    pg.set_viewport_size({"width": 1280, "height": 720})
    # จุดตรวจ 3 ข้อ 6-7: ป้ายค่าดิบของเกณฑ์จำนวน และหน้างานถามซ้ำเองระหว่างมีงานรอคิว
    SET_STATUS = "(status) => Object.values(window.__managed).forEach((s) => { s.status = status; })"
    pg.evaluate(SET_STATUS, "queued")
    modal.get_by_role("button", name="ตรวจใหม่ทั้งหมด").click(); pg.wait_for_timeout(700)
    ok("จุดตรวจ3-7 หลังสั่งตรวจใหม่แสดงรอคิว", "รอคิว" in work.inner_text(), work.inner_text())
    pg.evaluate(SET_STATUS, "done")
    pg.evaluate("Object.values(window.__managed).forEach((s) => { s.criteria = [{ id: 'n', kind: 'count', metric: 'count_pct', weight: 100, pct: 80, raw: 39, reason: null, warning: null }]; })")
    pg.wait_for_timeout(3500)
    ok("จุดตรวจ3-7 เปลี่ยนเป็นตรวจแล้วเองโดยไม่กดโหลดใหม่", "ตรวจแล้ว" in work.inner_text() and "รอคิว" not in work.inner_text(), work.inner_text())
    work.locator('summary').click(); pg.wait_for_timeout(200)
    raw = work.locator('details').inner_text()
    ok("จุดตรวจ3-6 ผู้สอน: ค่าดิบของเกณฑ์จำนวนติดป้าย จำนวนที่ได้", "จำนวนที่ได้" in raw and "39" in raw and "ช่วงต่าง" not in raw, raw)
    calls = pg.evaluate("window.__listCalls"); pg.wait_for_timeout(3500)
    ok("จุดตรวจ3-7 ไม่มีงานค้างแล้วหยุดถาม", pg.evaluate("window.__listCalls") == calls)
    pg.evaluate(SET_STATUS, "running")
    modal.get_by_role("button", name="โหลดใหม่").click(); pg.wait_for_timeout(500)
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    calls = pg.evaluate("window.__listCalls"); pg.wait_for_timeout(3500)
    ok("จุดตรวจ3-7 ปิดหน้าต่างแล้วหยุดถาม", modal.count() == 0 and pg.evaluate("window.__listCalls") == calls)
    pg.evaluate(SET_STATUS, "done")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(900)
    pg.get_by_role("button", name="เอา Lab ออกจากบท").click(); pg.wait_for_timeout(500)
    ok("T10b กล่องเอา Lab ออกบอกจำนวนงานที่ส่งจริง", "มีงานที่ส่งแล้ว 2 งาน" in pg.locator('.modal').inner_text(), pg.locator('.modal').inner_text())
    ok("T10b no errors", not errs, str(errs[:3]))

    # T6c: ผู้เรียนเห็นชื่อเกณฑ์และน้ำหนัก ไม่มีตัวเลขเป้าหมาย
    pg, errs = page_for(user())
    pg.goto(BASE+"/lessons/l1"); pg.wait_for_timeout(700)
    pg.get_by_role("button", name="เปิด Lab ของบทนี้").click(); pg.wait_for_timeout(1500)
    box = pg.locator('.lesson-lab-panel-criteria')
    lines = box.locator('li').all_inner_texts()
    ok("T6c ผู้เรียนเห็นเกณฑ์และน้ำหนัก (น้ำหนัก 0 ไม่แสดง)", [l.split() for l in lines] == [["ภาพจัดตำแหน่งได้ตรงกับที่กำหนด", "70%"], ["จำนวนที่ได้ตามที่กำหนด", "30%"]], str(lines))
    ok("T6c ผู้เรียนไม่เห็นตัวเลขหรือไฟล์เป้าหมาย", not any(w in box.inner_text() for w in ("เป้าหมาย", "อย่างน้อย", ".png", "PSNR")))
    said = pg.evaluate("""async () => { const { learnerSentence: say } = await import('/src/platform/criteria.ts');
      return [say({ kind: 'higher', nodeType: 'yolo-train' }, 0), say({ kind: 'higher', nodeType: null }, 1), say({ kind: 'count', nodeType: 'sift' }, 2)]; }""")
    ok("จุดตรวจ3 เกณฑ์ higher บอกชื่อโหนดหรือเลขข้อ", said == ["mAP ของโมเดลไม่ต่ำกว่าที่กำหนด", "ค่าที่วัดได้ไม่ต่ำกว่าที่กำหนด (ข้อ 2)", "จำนวนที่ได้ตามที่กำหนด"], str(said))
    labels = pg.evaluate("""async () => { const { learnerLabels } = await import('/src/platform/criteria.ts');
      return learnerLabels([{ kind: 'count', nodeType: 'sift' }, { kind: 'count', nodeType: null }, { kind: 'align', nodeType: 'homography-align' }]); }""")
    ok("Q151 ข้อที่ประโยคซ้ำแยกด้วยข้อ N ไม่มีเลขลำดับโหนด", labels == ["จำนวนที่ได้ตามที่กำหนด (SIFT, ข้อ 1)", "จำนวนที่ได้ตามที่กำหนด (ข้อ 2)", "ภาพจัดตำแหน่งได้ตรงกับที่กำหนด"], str(labels))
    ok("T6c learner no errors", not errs, str(errs[:3]))

    # T6c: learningApi ตัวจริง (ไม่ใช้ FAKE) แปลง criteria เป็น snake_case และตารางของเว็บตรงกับ server
    raw = {"id": "k", "kind": "mask", "metric": "iou", "node_type": "otsu", "node_id": "n-otsu", "source": "target_file", "target_asset_id": 7,
           "target_value": None, "strictness": "custom", "zero_at": 0.2, "full_at": 0.9, "weight": 100}
    manager = {"role": "manager", "lesson_id": 1, "version": 1, "source_template_id": None, "answer_copied_at": None,
               "answer_workflow": {"version": 1, "nodes": [], "edges": []}, "input_refs": [], "node_states": {}, "allowed_node_types": [],
               "instructions_md": "", "instructions_html": "", "hints": [], "weights": {"structure": 40, "result": 60}, "tolerances": {},
               "effective_tolerances": {}, "score_bands": None, "max_score": None, "effective_score_bands": [], "effective_max_score": 10,
               "timeout_minutes": None, "epoch_limit": None, "reference_status": "pending", "warnings": [], "criteria": [raw],
               "percent_criteria": False, "percent_bands": {"mask": {"normal": [15, 40]}}, "percent_groups": {"otsu": "mask"},
               "has_answer": False, "created_at": "", "updated_at": ""}
    puts = []
    def activity_api(route, request):
        if request.method == "PUT":
            puts.append(request.post_data_json)
        route.fulfill(json=manager)
    pg = b.new_page()
    pg.route("**/api/**", lambda r, q: r.fulfill(json=[]))
    pg.route("**/api/lessons/1/activity", activity_api)
    pg.goto(BASE+"/"); pg.wait_for_timeout(500)
    back = pg.evaluate("""async () => {
      const api = await import('/src/lib/learningApi.ts');
      const got = await api.getLessonActivity('1');
      await api.updateLessonActivity('1', { criteria: got.criteria });
      return got.criteria[0];
    }""")
    # T10a: learningApi ตัวจริงเก็บเฉพาะช่องของผู้เรียน แม้ server จะส่งมาเกิน
    extra = {"id": 3, "lesson_id": 1, "activity_version": 1, "status": "done", "queue_ahead_rounds": None, "structure_pct": None,
             "result_pct": 50, "total_pct": 50, "score": 5, "max_score": 10, "overridden": False, "best_score": 5, "failure_reason": None,
             "created_at": "", "graded_at": "", "workflow": {"secret": 1}, "criteria": [
                 {"id": "k", "kind": "mask", "weight": 100, "pct": 50, "raw": 0.6, "reason": None, "warning": None, "target": "secret"}]}
    pg.route("**/api/lessons/1/submissions/mine", lambda r, q: r.fulfill(json={"best_submission_id": 3, "submissions": [extra]}))
    mapped = pg.evaluate("import('/src/lib/learningApi.ts').then((api) => api.listMySubmissions('1'))")
    ok("T10a learningApi ของผู้เรียนไม่เก็บช่องที่เกิน", mapped["bestId"] == "3" and mapped["items"][0]["maxScore"] == 10 and "secret" not in json.dumps(mapped), json.dumps(mapped)[:300])
    row = {"course_id": 2, "course_title": "C", "lesson_id": 3, "lesson_title": "L", "user_id": 9, "user_name": "ก", "best_score": None,
           "max_score": 10, "attempts": 1, "last_submitted_at": "", "status": "queued"}
    asked = []
    def overview_api(route, request):
        asked.append(request.url.split("/api/")[1])
        route.fulfill(json={"rows": [row]})
    pg.route("**/api/submissions?*", overview_api)
    got = pg.evaluate("import('/src/lib/learningApi.ts').then((api) => api.listSubmissionSummaries('teaching'))")
    ok("T10b learningApi อ่านรายการรวมข้ามคอร์ส", asked == ["submissions?side=teaching"] and got[0]["courseId"] == "2" and got[0]["userId"] == "9" and got[0]["maxScore"] == 10, str(asked))
    ok("T6c learningApi อ่านและส่ง criteria ครบทุกช่อง", back["targetAssetId"] == "7" and puts == [{"criteria": [raw]}], str(puts)[:300])

    # T10b: learningApi ตัวจริงของผู้สอน
    patches = []
    detail = {**extra, "role": "manager", "user_id": 9, "user_name": "ก", "feedback": None, "auto_score": 5, "override_score": 7, "override_reason": "r"}
    def score_api(route, request):
        patches.append((request.method, request.post_data_json))
        route.fulfill(json=detail)
    pg.route("**/api/submissions/3/score", score_api)
    got = pg.evaluate("import('/src/lib/learningApi.ts').then((api) => api.overrideSubmissionScore('3', 7, 'r'))")
    ok("T10b learningApi ส่งคะแนนกับเหตุผลและอ่านผลของผู้สอน", patches == [("PATCH", {"score": 7, "reason": "r"})] and got["overrideScore"] == 7 and got["criteria"] == [], str(patches))

    kept = []
    def keep_api(route, request):
        kept.append((request.method, request.post_data_json))
        route.fulfill(status=201, json={})
    pg.route("**/api/lessons/1/activity/reference/files", keep_api)
    pg.evaluate("import('/src/lib/learningApi.ts').then((api) => api.keepReferenceFile('1', 'n8', 'mask'))")
    ok("T8 learningApi ส่งคำขอเก็บไฟล์", kept == [("POST", {"node_id": "n8", "output": "mask"})], str(kept))
    ran = []
    def run_api(route, request):
        ran.append(request.method)
        run_urls.append(request.url)
        route.fulfill(json={**manager, "reference_needed": True, "reference_idle": False})
    run_urls = []
    pg.route("**/api/lessons/1/activity/reference/run*", run_api)
    got = pg.evaluate("import('/src/lib/learningApi.ts').then((api) => api.runReference('1'))")
    ok("T8 learningApi ส่งคำขอรันเฉลย", ran == ["POST"] and got["referenceNeeded"] is True and got["referenceIdle"] is False, str(ran))
    pg.evaluate("import('/src/lib/learningApi.ts').then((api) => api.runReference('1', { force: true }))")
    ok("Q106 learningApi ส่ง force=true เฉพาะเมื่อสั่ง", [url.rsplit('/', 1)[1] for url in run_urls] == ["run", "run?force=true"], str(run_urls))

    import os as _o, sys as _s
    _o.environ["DATABASE_URL"] = "sqlite://"; _o.environ["AUTO_CREATE_TABLES"] = "false"
    _s.path.insert(0, _os_root)
    from server.schemas import NODE_RESULT_KIND
    from server.routers import lesson_activities as act
    web = pg.evaluate("""async () => {
      const m = await import('/src/platform/criteria.ts');
      return { kinds: m.NODE_RESULT_KIND, points: m.STRICTNESS_POINTS, ratio: m.STRICTNESS_RATIO };
    }""")
    from server.schemas import PCT_BANDS, PCT_GROUP
    fixture = pg.evaluate("""async () => { const api = await import('/src/lib/learningApi.ts'); return api.getLessonActivity('1'); }""")
    ok("Q165 learningApi อ่านตาราง % ของ server", fixture["percentCriteria"] is False and fixture["percentGroups"] == {"otsu": "mask"} and fixture["percentBands"] == {"mask": {"normal": [15, 40]}}, str(fixture.get("percentBands")))
    ok("T6c NODE_RESULT_KIND ตรงกับ server", web["kinds"] == NODE_RESULT_KIND)
    ok("T6c ค่าความเข้มงวดตรงกับ server", web["points"] == json.loads(json.dumps(act.STRICTNESS_POINTS)) and web["ratio"] == act.STRICTNESS_RATIO)
    pg.close()

    # เนื้อหา HTML: พิมพ์ตัวหนาและตัวยกผ่านแถบเครื่องมือ บันทึก แล้วหน้าผู้เรียนต้องมี <strong> และ <sup>
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.get_by_role("button", name="แก้ บทที่ 1").click(); pg.wait_for_timeout(300)
    editor = pg.get_by_role("textbox", name="เนื้อหาบทเรียน")
    editor.click()
    for label in ("ตัวหนา",): pg.get_by_role("button", name=label, exact=True).click()
    pg.keyboard.type("หนา")
    pg.get_by_role("button", name="ตัวหนา", exact=True).click(); pg.keyboard.type(" x")
    pg.get_by_role("button", name="ตัวยก", exact=True).click(); pg.keyboard.type("2"); pg.wait_for_timeout(150)
    ok("HTML แถบเครื่องมือมีปุ่มภาษาไทยครบ", all(pg.get_by_role("button", name=n, exact=True).count() == 1 for n in ("ตัวหนา","ตัวเอียง","ขีดเส้นใต้","ขีดฆ่า","ตัวห้อย","ตัวยก","หัวข้อใหญ่ (H2)","หัวข้อย่อย (H3)","รายการจุด","รายการเลข","ลิงก์","ล้างรูปแบบ","ย้อนกลับ","ทำซ้ำ")))
    ok("HTML ปุ่มตัวยกแสดงสถานะ active", pg.get_by_role("button", name="ตัวยก", exact=True).get_attribute("aria-pressed") == "true")
    pg.get_by_role("button", name="บันทึกบทเรียน").click(); pg.wait_for_timeout(400)
    pg.goto(BASE+"/lessons/l1"); pg.wait_for_timeout(700)
    ok("HTML หน้าผู้เรียนแสดง <strong> และ <sup>", pg.locator(".lesson-reading strong").first.inner_text() == "หนา" and pg.locator(".lesson-reading sup").first.inner_text() == "2")
    ok("HTML no errors", not errs, str(errs[:2]))
    # บทเก่าที่มีแค่ contentMd: ผู้เรียนเห็นเหมือนเดิม และตัว editor ได้ค่าเริ่มต้นจาก Markdown
    pg.goto(BASE+"/lessons/l2"); pg.wait_for_timeout(700)
    ok("HTML บทเก่า (contentMd อย่างเดียว) ยังแสดงด้วย Markdown", pg.locator(".lesson-reading h3").first.inner_text() == "หัวข้อ" and pg.locator(".lesson-reading li").count() == 1)
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.get_by_role("button", name="แก้ บทที่ 2").click(); pg.wait_for_timeout(300)
    pg.get_by_role("textbox", name="เนื้อหาบทเรียน").wait_for()
    ok("HTML บทเก่า: editor ได้ค่าเริ่มต้นจาก Markdown", "หัวข้อ" in pg.get_by_role("textbox", name="เนื้อหาบทเรียน").inner_text() and pg.locator(".rich-editor-body li").count() == 1)

    # ถามก่อนออกจากหน้าเมื่อยังไม่บันทึก
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    dialogs = []
    pg.on("dialog", lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
    pg.locator(".answer-preview-node").first.click(); pg.wait_for_timeout(150)
    pg.get_by_text("กลับไปที่คอร์ส").click(); pg.wait_for_timeout(300)
    ok("T4 ถามก่อนออกจากหน้าที่ยังไม่บันทึก", len(dialogs) == 1 and "ทิ้งการแก้ไข" in dialogs[0], str(dialogs))
    ok("T4 unsaved-changes guard no errors", not errs, str(errs[:2]))

    # ผู้ที่ไม่ใช่ผู้จัดการคอร์สเห็น Empty "ไม่มีสิทธิ์"
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c4/lessons/l5/lab"); pg.wait_for_timeout(700)
    ok("T4 ผู้ที่ไม่ใช่ผู้จัดการเห็น Empty ไม่มีสิทธิ์", "ไม่มีสิทธิ์" in pg.inner_text('main'))
    ok("T4 non-manager no errors", not errs, str(errs[:2]))

    # ---- T6: Lab ของบทฝั่งผู้เรียน ----
    # ปุ่มเปิด Lab ในหน้าบท: ปิดเมื่อไม่มี activity เปิดได้เมื่อมี
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/lessons/l2"); pg.wait_for_timeout(700)
    lab_button = pg.get_by_role("button", name="เปิด Lab ของบทนี้")
    ok("T6 ปุ่มเปิด Lab ปิดเมื่อบทไม่มี activity", lab_button.is_disabled() and lab_button.get_attribute("title") == "บทนี้ยังไม่มี Lab")
    pg.goto(BASE+"/lessons/l1"); pg.wait_for_timeout(700)
    lab_button = pg.get_by_role("button", name="เปิด Lab ของบทนี้")
    ok("T6 ปุ่มเปิด Lab เปิดได้เมื่อบทมี activity", not lab_button.is_disabled())
    lab_button.click(); pg.wait_for_timeout(1500)
    ok("T6 กดแล้วไป /lab", pg.url.rstrip('/').endswith('/lab'), pg.url)
    ok("T6 แท็บชื่อ 'บท: บทที่ 1'", pg.get_by_text("บท: บทที่ 1").count() >= 1)
    panel = pg.locator('.lesson-lab-panel')
    ok("T6 แท็บบทมีแผงโจทย์", panel.count() == 1 and "โจทย์ทดสอบ" in panel.inner_text(), panel.inner_text() if panel.count() else "")
    ok("T6 แผงโจทย์ ปุ่มส่งงานเปิดใช้ได้ (T10a)", panel.get_by_role("button", name="ส่งงาน").is_enabled() and panel.get_by_role("button", name="ส่งงาน").get_attribute("title") is None)
    ok("T6 มี 5 โหนด (4 starter + YOLO Train) ตาม draft", pg.locator('.react-flow__node').count() == 5, str(pg.locator('.react-flow__node').count()))

    # คลังถูกกรองตาม allowed_node_types
    pg.get_by_role("button", name="Open all").click(); pg.wait_for_timeout(200)
    ok("T6 คลังมีเฉพาะชนิดที่อนุญาต", pg.locator('[aria-label="เพิ่ม FLANN Matcher ลง canvas"]').count() == 1 and pg.locator('[aria-label^="เพิ่ม SIFT"]').count() == 0 and pg.locator('[aria-label^="เพิ่ม Image"]').count() == 0)

    # โหนด locked: ลบไม่ได้ ตั้งค่าถูกปิด มีกุญแจ ไม่มีปุ่มอัปโหลด
    before = pg.locator('.react-flow__node').count()
    pg.locator('.react-flow__node[data-id="n1"]').click(position={"x": 3, "y": 3}); pg.wait_for_timeout(150)
    pg.keyboard.press("Backspace"); pg.wait_for_timeout(300)
    ok("T6 Backspace ลบโหนด locked ไม่ได้", pg.locator('.react-flow__node').count() == before and pg.locator('.react-flow__node[data-id="n1"]').count() == 1)
    ok("T6 โหนด locked มีไอคอนกุญแจ", pg.locator('.react-flow__node[data-id="n3"] .lesson-locked-badge').count() == 1)
    locked_settings = pg.locator('.react-flow__node[data-id="n3"] svg[data-settings-icon]').locator('xpath=ancestor::button')
    open_settings = pg.locator('.react-flow__node[data-id="n4"] svg[data-settings-icon]').locator('xpath=ancestor::button')
    ok("T6 ปุ่มตั้งค่าของโหนด locked ถูกปิด", locked_settings.is_disabled())
    ok("T6 ปุ่มตั้งค่าของโหนด editable ยังใช้ได้", not open_settings.is_disabled())
    ok("T6 ไม่มีปุ่มอัปโหลด Choose Image ในแท็บบท", pg.get_by_text("Choose Image").count() == 0)

    # เพดาน epoch
    pg.locator('.react-flow__node[data-id="n7"] svg[data-settings-icon]').locator('xpath=ancestor::button').click(); pg.wait_for_timeout(400)
    ok("T6 แสดงเพดาน epoch ใต้ช่อง Epochs", "บทนี้ตั้งได้สูงสุด 12 epoch" in pg.inner_text('body'))
    pg.keyboard.press("Escape"); pg.wait_for_timeout(200)

    # คำใบ้ k/n (server นับเอง)
    hint_button = panel.get_by_role("button", name="ดูคำใบ้ถัดไป")
    ok("T6 คำใบ้ 0/2 ก่อนเปิด", "(0/2)" in hint_button.inner_text())
    hint_button.click(); pg.wait_for_timeout(300)
    ok("T6 คำใบ้ 1/2 และเห็นข้อความ", "(1/2)" in hint_button.inner_text() and "ใบ้ข้อ 1" in panel.inner_text())
    hint_button.click(); pg.wait_for_timeout(300)
    ok("T6 คำใบ้ 2/2 แล้วปุ่มปิด", "(2/2)" in hint_button.inner_text() and hint_button.is_disabled())

    # บันทึก draft อัตโนมัติ: แก้โครงสร้าง (ลบโหนด editable) แล้วรอ debounce ได้ PUT ครั้งเดียว
    ok("T6 ยังไม่มี PUT draft ก่อนแก้", pg.evaluate("window.__draftPuts.length") == 0)
    pg.locator('.react-flow__node[data-id="n4"]').click(position={"x": 3, "y": 3}); pg.wait_for_timeout(150)
    pg.keyboard.press("Backspace"); pg.wait_for_timeout(1400)
    ok("T6 PUT draft ยังไม่ถูกเรียกก่อน debounce", pg.evaluate("window.__draftPuts.length") == 0)
    pg.wait_for_timeout(3000)
    puts = pg.evaluate("window.__draftPuts")
    ok("T6 PUT draft ถูกเรียกหลัง debounce ครั้งเดียว", len(puts) == 1, str(len(puts)))
    sent_text = json.dumps(puts[0]) if puts else ""
    ok("T6 PUT ไม่มีผลรันหรือ status ในเอกสาร", "status" not in sent_text and "result_image_url" not in sent_text)
    ok("T6 แผงโจทย์ขึ้นสถานะ 'บันทึกแล้ว'", "บันทึกแล้ว" in panel.inner_text(), panel.inner_text())
    ok("T6 แท็บบทไม่มีปุ่มเก็บ Template และเก็บเฉลย", pg.get_by_role("button", name="เก็บ Template").count() == 0 and pg.get_by_role("button", name="เก็บเฉลย").count() == 0)
    ok("T6 lesson tab no errors", not errs, str(errs[:3]))

    # ---- T10a: ส่งงาน คิว ผลตรวจ และประวัติ ----
    send = panel.get_by_role("button", name="ส่งงาน")
    result = panel.get_by_role("region", name="ผลการส่งงาน")
    dialogs = []
    answer = {"ok": False}
    pg.on("dialog", lambda d: (dialogs.append(d.message), d.accept() if answer["ok"] else d.dismiss()))
    puts_before = pg.evaluate("window.__draftPuts.length")
    send.click(); pg.wait_for_timeout(500)
    ok("T10a ส่งงานมีกล่องยืนยัน กดยกเลิกแล้วไม่ส่งและไม่บันทึก", len(dialogs) == 1 and pg.evaluate("window.__submits.length") == 0 and pg.evaluate("window.__draftPuts.length") == puts_before)
    answer["ok"] = True
    send.click(); pg.wait_for_timeout(700)
    submits = pg.evaluate("window.__submits")
    ok("T10a บันทึก draft เสร็จก่อนส่ง", len(submits) == 1 and submits[0] == {"lessonId": "l1", "puts": puts_before + 1}, str(submits))
    ok("T10a queued แสดงคิวที่เหลือและโครงสร้างทันที", "รอคิวตรวจเหลืออีก 2 คิว" in result.inner_text() and "โครงสร้าง 62.5%" in result.inner_text(), result.inner_text())
    ok("T10a ระหว่างรอ ปุ่มส่งงานปิด", send.is_disabled())
    pg.evaluate("Object.assign(window.__subs[0], { status: 'running', queueAheadRounds: null })"); pg.wait_for_timeout(3500)
    ok("T10a running แสดงกำลังตรวจพร้อมไอคอนหมุน", "กำลังตรวจ" in result.inner_text() and result.locator('.animate-spin').count() == 1, result.inner_text())
    DONE = """Object.assign(window.__subs[0], { status: 'done', totalPct: 79, score: 8, criteria: [
      { id: 'c-align', kind: 'align', weight: 70, pct: 84.96, raw: 'inf', reason: null, warning: 'ปรับขนาดภาพให้เท่าภาพอ้างอิง' },
      { id: 'n', kind: 'count', weight: 30, pct: 0, raw: null, reason: 'ไม่พบโหนดผลลัพธ์ที่เกณฑ์นี้ตรวจ', warning: null },
      { id: 'c-structure', kind: 'structure', weight: 0, pct: 62.5, raw: 62.5, reason: null, warning: null },
    ] }); window.__best = window.__subs[0].id;"""
    pg.evaluate(DONE); pg.wait_for_timeout(3500)
    text = result.inner_text()
    ok("T10a done แสดงรายเกณฑ์ % เหตุผล คำเตือน และคะแนนรวม", all(w in text for w in ("ภาพจัดตำแหน่งได้ตรงกับที่กำหนด", "84.9%", "คำเตือน: ปรับขนาดภาพ", "ไม่พบโหนดผลลัพธ์", "รวม 79% → คะแนน 8/10")), text)
    ok("T10a เกณฑ์น้ำหนัก 0 ไม่แสดง และแถบสีตามช่วง", result.locator('li').count() == 2 and [li.get_attribute("data-level") for li in result.locator('li').all()] == ["mid", "low"])
    # redesign R10: ผลที่ตรวจสำเร็จบอกเกณฑ์ที่ได้น้อยสุดก่อน และมีปุ่มไปบทถัดไป (คอร์ส c3: l1 → l2)
    focus = result.locator('.submission-scores-focus')
    ok("R10 ตรวจสำเร็จบอกเกณฑ์ที่ควรแก้ก่อน (ได้ 0%)", focus.count() == 1 and "ควรแก้ก่อน" in focus.inner_text() and "0%" in focus.inner_text(), focus.inner_text() if focus.count() else text)
    nxt = result.locator('.lesson-submit-next')
    ok("R10 ตรวจสำเร็จมีปุ่มไปบทถัดไป", nxt.count() == 1 and (nxt.get_attribute('href') or '').endswith('/lessons/l2') and "บทที่ 2" in nxt.inner_text(), (nxt.get_attribute('href') or '') if nxt.count() else 'none')
    result.locator('summary').click(); pg.wait_for_timeout(200)
    ok("T10a ค่าดิบอยู่ใน ดูรายละเอียด", "∞" in result.locator('details').inner_text() and "PSNR (dB)" in result.locator('details').inner_text(), result.locator('details').inner_text())
    calls = pg.evaluate("window.__mineCalls"); pg.wait_for_timeout(3500)
    ok("T10a ตรวจเสร็จแล้วหยุด poll", pg.evaluate("window.__mineCalls") == calls)
    history = panel.locator('.lesson-submit-history li')
    ok("T10a ประวัติครั้งที่ 1 มีป้ายคะแนนดีที่สุด", history.count() == 1 and "คะแนนดีที่สุด" in history.nth(0).inner_text())
    send.click(); pg.wait_for_timeout(700)
    pg.evaluate(DONE.replace("totalPct: 79, score: 8", "totalPct: 90, score: 10").replace("pct: 0, raw: null", "pct: 80, raw: 39")); pg.wait_for_timeout(3500)
    if result.locator('details').get_attribute("open") is None:
        result.locator('summary').click(); pg.wait_for_timeout(200)
    raw = result.locator('details').inner_text()
    ok("จุดตรวจ3-6 ผู้เรียน: ค่าดิบของเกณฑ์จำนวนติดป้าย จำนวนที่ได้", "จำนวนที่ได้" in raw and "39" in raw and "ช่วงต่าง" not in raw, raw)
    ok("T10a ส่งใหม่ดีขึ้น ป้ายคะแนนดีที่สุดย้าย", history.count() == 2 and "คะแนนดีที่สุด" in history.nth(0).inner_text() and "คะแนนดีที่สุด" not in history.nth(1).inner_text(), str(history.all_inner_texts()))
    history.nth(1).get_by_role("button").click(); pg.wait_for_timeout(300)
    ok("T10a เลือกดูครั้งก่อนจากประวัติได้", "คะแนน 8/10" in result.inner_text())
    send.click(); pg.wait_for_timeout(700)
    pg.evaluate("Object.assign(window.__subs[0], { status: 'failed', structurePct: null, failureReason: 'ใช้เวลาตรวจเกิน 5 นาที' })"); pg.wait_for_timeout(3500)
    ok("T10a failed แสดงข้อความและเหตุผล", "ตรวจไม่สำเร็จ" in result.inner_text() and "ใช้เวลาตรวจเกิน 5 นาที" in result.inner_text(), result.inner_text())
    pg.evaluate("Object.assign(window.__subs[1], { overridden: true, score: 6 })")
    send.click(); pg.wait_for_timeout(700)
    history.nth(2).get_by_role("button").click(); pg.wait_for_timeout(300)
    ok("T10a คะแนนที่ถูกแก้มีป้าย ผู้สอนแก้คะแนน", "ผู้สอนแก้คะแนน" in result.inner_text() and "คะแนน 6/10" in result.inner_text(), result.inner_text())
    # ---- Q183/Q186: โหนดที่ต่อ input ไม่ครบ เตือนก่อนส่ง ----
    FINISH = "window.__subs.forEach((s) => Object.assign(s, { status: 'done', queueAheadRounds: null, score: s.score ?? 5 }))"
    pg.evaluate(FINISH); pg.wait_for_timeout(3500)
    # เมาส์ลากจากคลังเท่านั้น (คลิกเพิ่มได้เฉพาะจอสัมผัส)
    pg.locator('[aria-label="เพิ่ม FLANN Matcher ลง canvas"]').drag_to(pg.locator('.react-flow__pane'), target_position={"x": 400, "y": 200}); pg.wait_for_timeout(600)
    pg.locator('[aria-label="เพิ่ม FLANN Matcher ลง canvas"]').drag_to(pg.locator('.react-flow__pane'), target_position={"x": 400, "y": 60}); pg.wait_for_timeout(600)
    loose = pg.locator('.react-flow__node-flannmatcher')
    ok("Q183 เพิ่ม FLANN ที่ไม่ได้ต่อสาย 2 ตัว", loose.count() == 2)
    confirms, sent = len(dialogs), pg.evaluate("window.__submits.length")
    send.click(); pg.wait_for_timeout(400)
    box = pg.get_by_role("dialog", name="มีโหนดที่ต่อ input ไม่ครบ")
    ok("Q183 กล่องเตือนแสดงรายชื่อโหนด แทน confirm เดิม", box.count() == 1 and "FLANN Matcher" in box.inner_text() and len(dialogs) == confirms, box.inner_text() if box.count() else "")
    ok("Q193 ชนิดเดียวกันรวมบรรทัดเดียว ไม่มี #", box.locator("li").all_inner_texts() == ["FLANN Matcher (2 โหนด)"] and "#" not in box.inner_text(), str(box.locator("li").all_inner_texts()))
    ok("Q193 โหนดถูกไฮไลต์ระหว่างที่กล่องเปิด", pg.locator('.react-flow__node-flannmatcher.selected').count() == 2 and pg.locator('.react-flow__node.selected').count() == 2)
    ok("Q183 มี 3 ปุ่ม", all(box.get_by_role("button", name=n, exact=True).count() == 1 for n in ("ลบโหนดเหล่านี้แล้วส่ง", "ส่งโดยปล่อยไว้", "ยกเลิก")))
    box.get_by_role("button", name="ยกเลิก", exact=True).click(); pg.wait_for_timeout(400)
    ok("Q183 ยกเลิกแล้วไม่ส่ง", box.count() == 0 and pg.evaluate("window.__submits.length") == sent and loose.count() == 2)
    ok("Q193 ปิดกล่องแล้วไฮไลต์หาย", pg.locator('.react-flow__node.selected').count() == 0)
    send.click(); pg.wait_for_timeout(400)
    box.get_by_role("button", name="ส่งโดยปล่อยไว้", exact=True).click(); pg.wait_for_timeout(700)
    kept = pg.evaluate("window.__draftPuts.at(-1)")
    ok("Q183 ส่งโดยปล่อยไว้: ส่งแล้ว และ draft ยังมีโหนดนั้น", pg.evaluate("window.__submits.length") == sent + 1 and any(n["type"] == "flannmatcher" for n in kept["nodes"]))
    pg.evaluate(FINISH); pg.wait_for_timeout(3500)
    send.click(); pg.wait_for_timeout(400)
    box.get_by_role("button", name="ลบโหนดเหล่านี้แล้วส่ง", exact=True).click(); pg.wait_for_timeout(900)
    submits = pg.evaluate("window.__submits")
    last_put = pg.evaluate("window.__draftPuts.at(-1)")
    ok("Q186 ลบแล้วส่ง: draft ที่บันทึกก่อนส่งไม่มีโหนดนั้น", len(submits) == sent + 2 and submits[-1]["puts"] == pg.evaluate("window.__draftPuts.length") and not any(n["type"] == "flannmatcher" for n in last_put["nodes"]) and loose.count() == 0, str(submits[-1:]))
    ok("Q186 โหนด locked ยังอยู่", pg.locator('.react-flow__node[data-id="n1"]').count() == 1)
    pg.locator('.react-flow__pane').click(position={"x": 5, "y": 5}); pg.keyboard.press("ControlOrMeta+z"); pg.wait_for_timeout(500)
    ok("Q186 ลบแล้ว undo ได้", loose.count() == 2)
    pg.keyboard.press("ControlOrMeta+Shift+z"); pg.wait_for_timeout(500)
    pg.evaluate(FINISH); pg.wait_for_timeout(3500)
    confirms = len(dialogs)
    send.click(); pg.wait_for_timeout(700)
    ok("Q183 ไม่มีโหนดต่อไม่ครบ ใช้ confirm เดิม", loose.count() == 0 and len(dialogs) == confirms + 1 and box.count() == 0)
    # ออกจาก /lab ขณะยังมีงานรอคิว: หยุด poll ; กลับมาแล้วโหลดใหม่
    pg.locator('a[href="/"]').first.click(); pg.wait_for_timeout(500)
    calls = pg.evaluate("window.__mineCalls"); pg.wait_for_timeout(4000)
    ok("T10a ออกจาก /lab แล้วหยุด poll", "/lab" not in pg.url and pg.evaluate("window.__mineCalls") == calls, pg.url)
    pg.go_back(); pg.wait_for_timeout(1500)
    ok("T10a กลับเข้า /lab โหลดผลใหม่", pg.evaluate("window.__mineCalls") > calls)
    ok("T10a lesson tab no errors", not errs, str(errs[:3]))

    # โหมดเฉลยยังอัปโหลดได้ และไม่มีแผงโจทย์
    pg.evaluate("""import('/src/platform/labBridge.ts').then(m => m.labBridge.pushAnswer({
      template: { name: 'x', workflow: { version: 1, nodes: [{ id: 'a1', type: 'image-input', position: { x: 0, y: 0 }, data: { label: 'IMG' } }], edges: [] } },
      lessonContext: { mode: 'answer', lessonId: 'l1', lessonTitle: 'บทที่ 1', courseId: 'c3' } }))""")
    pg.wait_for_timeout(1500)
    ok("T6 แท็บเฉลยยังมีปุ่มอัปโหลด Choose Image", pg.get_by_text("Choose Image").count() == 1)
    ok("T6 แท็บเฉลยไม่มีแผงโจทย์ และมีปุ่มเก็บเฉลย", pg.locator('.lesson-lab-panel').count() == 0 and pg.get_by_role("button", name="เก็บเฉลย").count() == 1)

    # Lab อิสระ: ไม่มีแผง คลังครบ
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/lab"); pg.wait_for_timeout(900)
    pg.get_by_role("button", name="Open all").click(); pg.wait_for_timeout(200)
    ok("T6 Lab อิสระไม่มีแผงโจทย์", pg.locator('.lesson-lab-panel').count() == 0)
    ok("T6 Lab อิสระคลังครบ (มี SIFT และ FLANN)", pg.locator('[aria-label^="เพิ่ม SIFT"]').count() == 1 and pg.locator('[aria-label="เพิ่ม FLANN Matcher ลง canvas"]').count() == 1)
    ok("T6 Lab อิสระมีปุ่ม Template", pg.get_by_role("button", name="เก็บ Template").count() == 1)

    # Q137: "เก็บเฉลย" ใน Lab ตั้งเป็นเฉลยทันที หน้าออกแบบเปลี่ยนตาม และไม่มีปุ่มอัปเดตจาก Template
    pg, errs = page_for(user("user", True))
    pg.add_init_script("""sessionStorage.setItem('answerWf', JSON.stringify({ version: 1, nodes: [{ id: 'n1', type: 'image-input', position: { x: 0, y: 0 }, data: { label: 'IMAGE-INPUT', payload: {} } }], edges: [] }));
      window.__nextAnswer = { criteria: [{ id: 'c-structure', kind: 'structure', metric: 'structure', nodeType: null, source: 'answer', targetAssetId: null, targetValue: null, strictness: 'normal', zeroAt: null, fullAt: null, weight: 100 }] };""")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(900)
    rows = lambda: pg.get_by_role("listitem", name=__import__("re").compile("เกณฑ์ข้อที่")).count()
    before = rows()
    ok("Q137 ไม่มีปุ่มอัปเดตเฉลยจาก Template แม้ Template ใหม่กว่า", pg.get_by_role("button", name="อัปเดตเฉลยจาก Template").count() == 0)
    pg.get_by_role("button", name="แก้เฉลยใน Lab").click(); pg.wait_for_timeout(1200)
    pg.get_by_role("button", name="เก็บเฉลย").click(); pg.wait_for_timeout(500)
    dialog = pg.get_by_role("dialog")
    ok("Q137 ถามก่อน ยังไม่เก็บและยังไม่ใช้", "จะเป็น version 2" in dialog.inner_text() and pg.evaluate("window.__savedAnswer") is None and pg.evaluate("window.__used || 0") == 0, dialog.inner_text())
    dialog.get_by_role("button", name="ยกเลิก").click(); pg.wait_for_timeout(300)
    ok("Q137 ยกเลิกแล้วไม่เก็บอะไร", pg.evaluate("window.__savedAnswer") is None and pg.get_by_role("dialog").count() == 0)
    pg.evaluate("window.__useError = 'server ขัดข้อง'")
    pg.get_by_role("button", name="เก็บเฉลย").click()
    dialog.get_by_role("button", name="เก็บและใช้เลย").click(); pg.wait_for_timeout(400)
    ok("Q137 ตั้งเฉลยล้ม บอกว่า Template บันทึกแล้วแต่ยังไม่ได้ตั้ง", "บันทึก Template แล้ว แต่ยังไม่ได้ตั้งเป็นเฉลย: server ขัดข้อง" in dialog.inner_text() and pg.evaluate("window.__savedAnswer") is not None, dialog.inner_text())
    pg.evaluate("window.__useError = ''")
    dialog.get_by_role("button", name="เก็บและใช้เลย").click(); pg.wait_for_timeout(500)
    ok("Q137 กดครั้งเดียวได้ทั้งเก็บและใช้", pg.evaluate("window.__used") == 1 and pg.get_by_role("dialog").count() == 0 and "ใช้เป็นเฉลยของบทนี้แล้ว" in pg.inner_text('body'))
    pg.go_back(); pg.wait_for_timeout(900)
    ok("Q137 หน้าออกแบบแสดงเกณฑ์ของเฉลยใหม่ทันที", (before, rows()) == (2, 1) and pg.get_by_role("button", name="อัปเดตเฉลยจาก Template").count() == 0, f"{before} {rows()} {pg.url}")
    ok("Q137 no errors", not errs, str(errs[:2]))

    # พรีวิวแบบผู้เรียนจากหน้าออกแบบ: ไม่ PUT draft ไม่เรียก hints/next
    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__activityPatch = {nodeStates:{n1:'locked',n2:'locked',n3:'locked',n4:'editable'}, hints:['ใบ้ A','ใบ้ B'], instructionsMd:'โจทย์จากผู้สอน', allowedNodeTypes:['flannmatcher'], epochLimit: null};")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(900)
    pg.get_by_role("button", name="พรีวิวแบบผู้เรียน").click(); pg.wait_for_timeout(1500)
    ok("T6 พรีวิวไป /lab แท็บชื่อ 'พรีวิว: บทที่ 1'", pg.url.rstrip('/').endswith('/lab') and pg.get_by_text("พรีวิว: บทที่ 1").count() >= 1, pg.url)
    panel = pg.locator('.lesson-lab-panel')
    ok("T6 พรีวิวมี 4 โหนดของผู้เรียน", pg.locator('.react-flow__node').count() == 4, str(pg.locator('.react-flow__node').count()))
    ok("T6 พรีวิวแผงมีป้ายพรีวิวและคำใบ้ทั้งหมด", "พรีวิว" in panel.inner_text() and "ใบ้ A" in panel.inner_text() and "ใบ้ B" in panel.inner_text() and "โจทย์จากผู้สอน" in panel.inner_text())
    ok("T6 พรีวิวไม่มีปุ่มดูคำใบ้ถัดไป", panel.get_by_role("button", name="ดูคำใบ้ถัดไป").count() == 0)
    ok("T10a พรีวิวส่งงานไม่ได้และไม่ถามผลการส่ง", panel.get_by_role("button", name="ส่งงาน").is_disabled() and pg.evaluate("window.__mineCalls") == 0)
    pg.locator('.react-flow__node[data-id="n4"]').click(position={"x": 3, "y": 3}); pg.wait_for_timeout(150)
    pg.keyboard.press("Backspace"); pg.wait_for_timeout(4500)
    ok("T6 พรีวิวแก้แล้วไม่เรียก PUT draft และไม่เรียก hints/next", pg.evaluate("window.__draftPuts.length") == 0 and pg.evaluate("window.__hintCalls") == 0)
    ok("T6 preview no errors", not errs, str(errs[:3]))

    # ผู้จัดการกดปุ่มในหน้าบทได้พรีวิว (ไม่ใช่ draft)
    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__asManager = true;")
    pg.goto(BASE+"/lessons/l1"); pg.wait_for_timeout(700)
    pg.get_by_role("button", name="เปิด Lab ของบทนี้").click(); pg.wait_for_timeout(1500)
    ok("T6 ผู้จัดการกดปุ่มในหน้าบทได้แท็บพรีวิว", pg.get_by_text("พรีวิว: บทที่ 1").count() >= 1 and pg.locator('.lesson-lab-panel').count() == 1)

    # starter ฝั่ง client ต้องตรงกับ _starter_workflow ของ server
    import os, sys
    os.environ["DATABASE_URL"] = "sqlite://"; os.environ["AUTO_CREATE_TABLES"] = "false"
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from types import SimpleNamespace
    from server.routers.lesson_activities import _starter_workflow
    sample_answer = {"version": 1,
        "nodes": [
            {"id": "a", "type": "image-input", "position": {"x": 1, "y": 2}, "data": {"label": "IMG", "payload": {"url": "/api/lesson-assets/1/file", "name": "1.png"}}},
            {"id": "b", "type": "sift", "data": {"label": "SIFT", "payload": {"params": {"nfeatures": 5}}}},
            {"id": "c", "type": "flannmatcher", "position": {"x": 9, "y": 9}, "data": {"payload": {"params": {"lowe_ratio": 0.4}}}},
            {"id": "d", "type": "homography-align", "position": {"x": 3, "y": 3}, "data": {"payload": {}}}],
        "edges": [
            {"id": "secret-a-b", "source": "a", "target": "b", "animated": True, "style": {"stroke": "red"}},
            {"id": "secret-b-c", "source": "b", "target": "c", "sourceHandle": "out", "targetHandle": "file1"},
            {"id": "secret-c-d", "source": "c", "target": "d"}]}
    sample_states = {"a": "locked", "b": "editable", "c": "hidden", "d": "locked", "zzz": "locked"}
    server_starter = _starter_workflow(SimpleNamespace(answer_workflow=sample_answer, node_states=sample_states))
    client_starter = pg.evaluate("([wf, st]) => import('/src/platform/starterWorkflow.ts').then(m => m.starterWorkflowOf(wf, st))", [sample_answer, sample_states])
    ok("T6 starter ฝั่ง client ตรงกับ _starter_workflow ของ server", json.loads(json.dumps(server_starter)) == client_starter, json.dumps(client_starter)[:200])
    ok("T6 starter ไม่มี id เส้นเชื่อมเดิม และไม่มีโหนด hidden", "secret" not in json.dumps(client_starter) and '"c"' not in json.dumps([n["id"] for n in client_starter["nodes"]]))


    # ---- T6: บันทึก draft ตอนออกจากหน้า และแจ้งเมื่อ Lab เปลี่ยนเวอร์ชัน ----
    FETCH_LOG = """window.__fetchLog = []; const __of = window.fetch;
      window.fetch = function (u, i) { try { if (String(u).includes('/draft')) window.__fetchLog.push({ url: String(u), method: (i && i.method) || 'GET', keepalive: !!(i && i.keepalive), credentials: i && i.credentials, body: i && i.body }); } catch (e) {} return __of.apply(this, arguments); };"""
    def hide_page(pg):
        pg.evaluate("Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true }); document.dispatchEvent(new Event('visibilitychange'))")
    def lesson_page(init=""):
        pg, errs = page_for(user("user", True))
        pg.add_init_script(FETCH_LOG + init)
        keep_reqs = []
        pg.route("**/api/lessons/*/draft", lambda r, q: (keep_reqs.append(q.method), r.fulfill(json={"ok": True})))
        pg.goto(BASE+"/lessons/l1"); pg.wait_for_timeout(700)
        pg.get_by_role("button", name="เปิด Lab ของบทนี้").click(); pg.wait_for_timeout(1500)
        return pg, errs, keep_reqs
    def edit_one_edge(pg):
        pg.locator('.react-flow__node[data-id="n4"]').click(position={"x": 3, "y": 3}); pg.wait_for_timeout(100)
        pg.keyboard.press("Backspace"); pg.wait_for_timeout(200)

    pg, errs, keep_reqs = lesson_page()
    edit_one_edge(pg)
    ok("T6 ก่อน flush ยังไม่มี PUT (แก้ค้างอยู่ใน debounce)", pg.evaluate("window.__draftPuts.length") == 0 and keep_reqs == [])
    hide_page(pg); pg.wait_for_timeout(400)
    log = [e for e in pg.evaluate("window.__fetchLog") if e["method"] == "PUT"]
    ok("T6 visibilitychange hidden ส่ง PUT แบบ keepalive + credentials include", len(log) == 1 and log[0]["keepalive"] is True and log[0]["credentials"] == "include", str(log)[:200])
    ok("T6 PUT keepalive ถึง route จริง ครั้งเดียว และ body ไม่มีโหนดที่ลบ", keep_reqs == ["PUT"] and '"n4"' not in (log[0]["body"] if log else ""), str(keep_reqs))
    pg.wait_for_timeout(4000)
    ok("T6 หลัง flush แล้ว debounce ไม่ส่งซ้ำ", pg.evaluate("window.__draftPuts.length") == 0 and keep_reqs == ["PUT"])
    ok("T6 flush hidden no errors", not errs, str(errs[:2]))

    pg, errs, keep_reqs = lesson_page()
    edit_one_edge(pg)
    pg.evaluate("window.dispatchEvent(new Event('pagehide'))"); pg.wait_for_timeout(300)
    ok("T6 pagehide ส่ง PUT keepalive", keep_reqs == ["PUT"] and [e for e in pg.evaluate("window.__fetchLog") if e["method"] == "PUT" and e["keepalive"]] != [])

    pg, errs, keep_reqs = lesson_page()
    edit_one_edge(pg)
    pg.get_by_text("Workflow 1").first.click(); pg.wait_for_timeout(300)
    ok("T6 สลับไปแท็บ workflow อื่น flush ทันที (PUT ปกติ 1 ครั้งภายใน 1 วินาที)", pg.evaluate("window.__draftPuts.length") == 1, str(pg.evaluate("window.__draftPuts.length")))

    pg, errs, keep_reqs = lesson_page()
    edit_one_edge(pg)
    pg.get_by_role("link", name="Dashboard").first.click(); pg.wait_for_timeout(500)
    ok("T6 ออกจาก /lab ภายในแอป flush ทันที", pg.evaluate("window.__draftPuts.length") == 1, pg.url)

    # draft ใหญ่เกิน 60 KB: ไม่ส่ง keepalive แต่ beforeunload ถามผู้ใช้
    pg, errs, keep_reqs = lesson_page("window.__bigDraft = true;")
    edit_one_edge(pg)
    hide_page(pg); pg.wait_for_timeout(300)
    ok("T6 draft > 60 KB ไม่ส่ง keepalive", keep_reqs == [] and [e for e in pg.evaluate("window.__fetchLog") if e["method"] == "PUT"] == [])
    prevented = pg.evaluate("(() => { const e = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented; })()")
    ok("T6 draft > 60 KB beforeunload ถามก่อนออก", prevented is True)
    pg, errs, keep_reqs = lesson_page()
    ok("T6 draft ปัจจุบัน (ไม่เก่า) ไม่มีแถบแจ้ง", "ผู้สอนแก้ Lab นี้แล้ว" not in pg.locator('.lesson-lab-panel').inner_text())
    ok("T6 ไม่มีการแก้ค้าง beforeunload ไม่ถาม", pg.evaluate("(() => { const e = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented; })()") is False)

    # preview และ answer ไม่ flush อะไร
    pg, errs = page_for(user("user", True))
    pg.add_init_script(FETCH_LOG + "window.__activityPatch = {nodeStates:{n1:'locked',n2:'locked',n3:'locked',n4:'editable'}};")
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(900)
    pg.get_by_role("button", name="พรีวิวแบบผู้เรียน").click(); pg.wait_for_timeout(1500)
    pg.locator('.react-flow__node[data-id="n4"]').click(position={"x": 3, "y": 3}); pg.keyboard.press("Backspace"); pg.wait_for_timeout(200)
    hide_page(pg); pg.evaluate("window.dispatchEvent(new Event('pagehide'))"); pg.wait_for_timeout(300)
    ok("T6 แท็บ preview ไม่ส่งอะไรตอนออกจากหน้า", [e for e in pg.evaluate("window.__fetchLog") if e["method"] == "PUT"] == [] and pg.evaluate("window.__draftPuts.length") == 0)

    # draft จาก Lab เวอร์ชันเก่า
    STALE = "window.__draftVersion = 1; window.__activityVersion = 2; window.__openedHintsSrv = ['ใบ้ที่เปิดแล้ว']; window.__addLockedOnSave = true;"
    pg, errs, keep_reqs = lesson_page(STALE)
    panel = pg.locator('.lesson-lab-panel')
    ok("T6 draft เก่าแสดงแถบแจ้ง (v1 → v2) พร้อมสองปุ่ม", "ผู้สอนแก้ Lab นี้แล้ว (v1 → v2)" in panel.inner_text() and panel.get_by_role("button", name="เริ่มใหม่จากโจทย์ล่าสุด").count() == 1 and panel.get_by_role("button", name="ทำต่อจากงานเดิม").count() == 1, panel.inner_text()[:120])
    ok("T10a draft เก่าที่ยังไม่เลือก ส่งงานไม่ได้", panel.get_by_role("button", name="ส่งงาน").is_disabled())
    ok("T6 คำใบ้ที่เปิดไว้แสดงอยู่ก่อนเลือก", "ใบ้ที่เปิดแล้ว" in panel.inner_text())
    panel.get_by_role("button", name="ทำต่อจากงานเดิม").click(); pg.wait_for_timeout(800)
    puts = pg.evaluate("window.__draftPuts")
    ids = [n["id"] for n in puts[0]["nodes"]] if puts else []
    ok("T6 ทำต่อจากงานเดิม: PUT draft เดิม 1 ครั้ง (มี n7 ของผู้เรียน)", len(puts) == 1 and "n7" in ids and "n9" not in ids, str(ids))
    ok("T6 ทำต่อ: โหนดใหม่ที่ server เติม (n9) ปรากฏ และแถบหาย", pg.locator('.react-flow__node[data-id="n9"]').count() == 1 and "ผู้สอนแก้ Lab นี้แล้ว" not in panel.inner_text())
    ok("T6 ทำต่อ: คำใบ้ที่เปิดไว้ยังอยู่", "ใบ้ที่เปิดแล้ว" in panel.inner_text())

    pg, errs, keep_reqs = lesson_page(STALE)
    dialogs = []
    pg.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
    pg.locator('.lesson-lab-panel').get_by_role("button", name="เริ่มใหม่จากโจทย์ล่าสุด").click(); pg.wait_for_timeout(500)
    ok("T6 เริ่มใหม่ มีกล่องยืนยัน และกดยกเลิกแล้วไม่ PUT", len(dialogs) == 1 and "เริ่มใหม่จากโจทย์ล่าสุด" in dialogs[0] and pg.evaluate("window.__draftPuts.length") == 0)
    pg, errs, keep_reqs = lesson_page(STALE)
    pg.on("dialog", lambda d: d.accept())
    pg.locator('.lesson-lab-panel').get_by_role("button", name="เริ่มใหม่จากโจทย์ล่าสุด").click(); pg.wait_for_timeout(1000)
    puts = pg.evaluate("window.__draftPuts"); ids = [n["id"] for n in puts[0]["nodes"]] if puts else []
    ok("T6 เริ่มใหม่: PUT starter ล่าสุด (n1-n4 + n9 ไม่มี n7)", len(puts) == 1 and sorted(ids) == ["n1", "n2", "n3", "n4", "n9"], str(ids))
    ok("T6 เริ่มใหม่: canvas แทนที่ด้วย starter ใหม่ แถบหาย คำใบ้ยังอยู่", pg.locator('.react-flow__node').count() == 5 and pg.locator('.react-flow__node[data-id="n7"]').count() == 0 and "ผู้สอนแก้ Lab นี้แล้ว" not in pg.locator('.lesson-lab-panel').inner_text() and "ใบ้ที่เปิดแล้ว" in pg.locator('.lesson-lab-panel').inner_text(), str(pg.locator('.react-flow__node').count()))


    # ---- ปุ่มย้อนกลับในหัว Lab กลับไปหน้าก่อนเข้า /lab ----
    BACK = 'button[aria-label="กลับหน้าก่อนหน้า"]'
    def path_of(pg): return pg.url.replace(BASE, "")
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(900)
    pg.get_by_role("button", name="พรีวิวแบบผู้เรียน").click(); pg.wait_for_timeout(1500)
    ok("Back: อยู่ที่ /lab และปุ่มชื่อ 'กลับหน้าก่อนหน้า'", path_of(pg) == "/lab" and pg.locator(BACK).get_attribute("title") == "กลับหน้าก่อนหน้า")
    pg.locator(BACK).click(); pg.wait_for_timeout(700)
    ok("Back: จากหน้าออกแบบ Lab กลับ /teach/c3/lessons/l1/lab", path_of(pg) == "/teach/c3/lessons/l1/lab", path_of(pg))

    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/lessons/l1"); pg.wait_for_timeout(900)
    pg.get_by_role("button", name="เปิด Lab ของบทนี้").click(); pg.wait_for_timeout(1500)
    pg.get_by_text("Workflow 1").first.click(); pg.wait_for_timeout(300)
    pg.get_by_text("บท: บทที่ 1").first.click(); pg.wait_for_timeout(300)
    pg.locator(BACK).click(); pg.wait_for_timeout(700)
    ok("Back: จากหน้าบท (สลับแท็บ workflow ไปมาแล้ว) กลับ /lessons/l1", path_of(pg) == "/lessons/l1", path_of(pg))

    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/templates?tab=mine"); pg.wait_for_timeout(900)
    pg.locator('.global-nav').get_by_role("link", name="Lab").click(); pg.wait_for_timeout(1200)
    ok("Back: เข้า /lab จาก Templates", path_of(pg) == "/lab", path_of(pg))
    pg.locator(BACK).click(); pg.wait_for_timeout(700)
    ok("Back: กลับ Templates พร้อม query เดิม", path_of(pg) == "/templates?tab=mine", path_of(pg))

    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/lab"); pg.wait_for_timeout(1200)
    pg.locator(BACK).click(); pg.wait_for_timeout(700)
    ok("Back: เปิด /lab ตรงๆ แล้วย้อนกลับไป '/'", path_of(pg) in ("", "/"), path_of(pg))
    ok("Back no errors", not errs, str(errs[:2]))


    # ---- T6 แก้: ผู้สอนเปลี่ยนสถานะโหนดแล้ว draft ของผู้เรียนต้องเปลี่ยนตาม ----
    pg, errs, keep_reqs = lesson_page()
    ok("Adjust: เปิดแท็บบทมีกุญแจ 3 อัน (n1, n2, n3)", pg.locator('.lesson-locked-badge').count() == 3, str(pg.locator('.lesson-locked-badge').count()))
    gets_before = pg.evaluate("window.__draftGets")
    pg.get_by_role("link", name="Dashboard").first.click(); pg.wait_for_timeout(500)
    # ผู้สอน: n1 locked -> ซ่อน, n3 locked -> แก้ได้ ; server ปรับ draft แล้วบอก adjusted
    pg.evaluate("delete window.__lessonStates.n1; window.__lessonStates.n3 = 'editable'; window.__adjusted = true;")
    pg.locator('.global-nav').get_by_role("link", name="Lab").click(); pg.wait_for_timeout(1500)
    ok("Adjust: กลับเข้า /lab ผ่านเมนูแล้วมีการเรียก GET draft", pg.evaluate("window.__draftGets") > gets_before, f"{gets_before} -> {pg.evaluate('window.__draftGets')}")
    ok("Adjust: โหนดที่ซ่อนแล้วหายไป", pg.locator('.react-flow__node[data-id="n1"]').count() == 0)
    ok("Adjust: โหนดที่เปลี่ยนเป็นแก้ได้ กุญแจหายและตั้งค่าได้", pg.locator('.react-flow__node[data-id="n3"] .lesson-locked-badge').count() == 0 and not pg.locator('.react-flow__node[data-id="n3"] svg[data-settings-icon]').locator('xpath=ancestor::button').is_disabled())
    ok("Adjust: โหนดที่ยังล็อก (n2) ยังมีกุญแจ", pg.locator('.react-flow__node[data-id="n2"] .lesson-locked-badge').count() == 1)
    ok("Adjust: แสดง notice 'ผู้สอนปรับการแสดงโหนดของ Lab นี้แล้ว'", "ผู้สอนปรับการแสดงโหนดของ Lab นี้แล้ว" in pg.locator('.lesson-lab-panel').inner_text())
    ok("Adjust: ผลที่ server ปรับถูกบันทึกกลับ (PUT draft)", pg.evaluate("window.__draftPuts.length") >= 1)
    ok("Adjust no errors", not errs, str(errs[:2]))

    pg, errs, keep_reqs = lesson_page()
    pg.get_by_text("Workflow 1").first.click(); pg.wait_for_timeout(300)
    gets_before = pg.evaluate("window.__draftGets")
    pg.get_by_text("บท: บทที่ 1").first.click(); pg.wait_for_timeout(800)
    ok("Adjust: สลับกลับมาแท็บบทแล้วขอ draft ใหม่", pg.evaluate("window.__draftGets") > gets_before)
    pg, errs, keep_reqs = lesson_page()
    ok("Adjust: draft ที่ไม่ถูกปรับไม่มี notice", "ผู้สอนปรับการแสดงโหนด" not in pg.locator('.lesson-lab-panel').inner_text())


    # T6: ภาพหน้าจอและการวัดของแท็บบท (1440/375 ธีมสว่าง/มืด) ภาพเก็บที่ $T6_SHOTS ถ้าตั้งไว้ ไม่เช่นนั้นไม่บันทึกภาพ
    import os as _os
    shots_dir = _os.environ.get("T6_SHOTS")
    for width, height in ((1440, 900), (375, 812)):
        for theme_name in ("light", "dark"):
            ctx = b.new_context(viewport={"width": width, "height": height})
            ctx.add_init_script(f"localStorage.setItem('viper.platform.theme', '{theme_name}')")
            pg = ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.route("**/api/**", lambda r, q: r.fulfill(json=user("user", True)) if q.url.split('?')[0].endswith('/api/auth/me') else r.fulfill(json=[]))
            pg.route("**/src/lib/learningApi.ts*", lambda r, q: r.fulfill(body=FAKE, content_type="application/javascript"))
            pg.goto(BASE+"/lessons/l1"); pg.wait_for_timeout(700)
            pg.get_by_role("button", name="เปิด Lab ของบทนี้").click(); pg.wait_for_timeout(1500)
            tag = f"{width}-{theme_name}"
            if width < 768:
                toggle = pg.locator('.lesson-lab-panel-toggle')
                ok(f"T6 {tag} แผงเริ่มแบบพับบนจอแคบ", toggle.get_attribute("aria-expanded") == "false")
                toggle.click(); pg.wait_for_timeout(300)
            m = pg.evaluate("""() => {
              const rect = (sel) => { const e = document.querySelector(sel); if (!e) return null; const r = e.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; };
              const small = [...document.querySelectorAll('.lesson-lab-panel button')].map((b) => { const r = b.getBoundingClientRect(); return Math.min(r.width, r.height); });
              const panel = document.querySelector('.lesson-lab-panel');
              const cs = getComputedStyle(panel);
              return { panel: rect('.lesson-lab-panel'), canvas: rect('.react-flow'), vh: innerHeight, vw: innerWidth,
                       scrollW: document.documentElement.scrollWidth, minBtn: Math.min(...small), bg: cs.backgroundColor, fg: cs.color, theme: document.querySelector('[data-lab-theme]').dataset.labTheme };
            }""")
            ok(f"T6 {tag} ไม่มี scroll แนวนอน", m["scrollW"] <= m["vw"], f"scrollW={m['scrollW']} vw={m['vw']}")
            ok(f"T6 {tag} ปุ่มในแผงสูง/กว้าง >= 32px", m["minBtn"] >= 32, f"min={m['minBtn']}")
            if width < 768:
                visible = m["canvas"]["h"] - m["panel"]["h"]
                ok(f"T6 {tag} canvas เหลือพื้นที่ >= 50% ของความสูงจอ", visible >= 0.5 * m["vh"], f"canvas {m['canvas']['h']:.0f} - panel {m['panel']['h']:.0f} = {visible:.0f} / vh {m['vh']}")
            else:
                ok(f"T6 {tag} แผงเป็นคอลัมน์ข้าง canvas ไม่ทับ", m["panel"]["x"] >= m["canvas"]["x"] + m["canvas"]["w"] - 1, f"panel.x={m['panel']['x']:.0f} canvas.right={m['canvas']['x'] + m['canvas']['w']:.0f}")
            print("    measure", tag, json.dumps({k: m[k] for k in ("panel", "canvas", "bg", "fg", "theme")}))
            if shots_dir:
                pg.screenshot(path=f"{shots_dir}/lesson-{tag}.png")
            if width >= 1440:
                # โหนด locked พร้อมกุญแจ และคลังที่จำกัด (ภาพประกอบ)
                pg.get_by_role("button", name="Open all").click(); pg.wait_for_timeout(200)
                if shots_dir:
                    pg.screenshot(path=f"{shots_dir}/lesson-locked-library-{tag}.png")
            ok(f"T6 {tag} no errors", not errs, str(errs[:2]))
            ctx.close()

    # จุดตรวจ 3 ข้อ 1: ค่าในเฉลยต้องรอด reload และเฉลยบน server ชนะแท็บเก่าใน localStorage
    pg, errs = page_for(user("user", True))
    node = lambda i, t, x, payload: {"id": i, "type": t, "position": {"x": x, "y": 0}, "data": {"label": t, "payload": payload}}
    boxes = {"/api/lesson-assets/77/file": [{"class_id": 0, "x": 0.5, "y": 0.5, "width": 0.2, "height": 0.2}]}
    seed = {"version": 1, "edges": [{"id": "my", "source": "m", "sourceHandle": "images", "target": "y", "targetHandle": "images"}], "nodes": [
        node("f", "flannmatcher", 0, {}),
        node("s", "sift", 320, {"params": {"nfeatures": 123}}),
        node("m", "multi-image-input", 640, {}),
        node("y", "yolo-dataset", 960, {"annotations_by_image": boxes, "class_names": ["circle"]}),
    ]}
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.evaluate("(wf) => { sessionStorage.setItem('answerWf', JSON.stringify(wf)); }", seed)
    pg.add_init_script("window.__assets = [{ id: '77', kind: 'image', name: 'shape.png', size: 1, contentType: 'image/png', url: null, fileUrl: '/api/lesson-assets/77/file', source: 'upload', hiddenFromLearners: false, createdAt: '2026-11-01T00:00:00Z' }];")
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    def edit_answer():
        pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
        pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first.click(); pg.wait_for_timeout(1200)
    def save_answer():
        pg.get_by_role("button", name="เก็บเฉลย").click(); pg.wait_for_timeout(500)
        pg.get_by_role("button", name="เก็บและใช้เลย").click(); pg.wait_for_timeout(400)
        wf = json.loads(pg.evaluate("sessionStorage.getItem('answerWf')"))
        return {n["id"]: n["data"].get("payload") or {} for n in wf["nodes"]}
    def kept(got, lowe):
        return (got["f"].get("params", {}).get("lowe_ratio") == lowe and got["s"].get("params", {}).get("nfeatures") == 123
                and [i["name"] for i in got["m"].get("dataset_images", [])] == ["shape.png"]
                and got["y"].get("annotations_by_image") == boxes and got["y"].get("class_names") == ["circle"])
    def open_flann():
        pg.locator('.react-flow__node[data-id="f"] svg[data-settings-icon]').locator('xpath=ancestor::button').click(); pg.wait_for_timeout(300)
        return pg.locator('input[step="0.01"]').first
    def lowe_on_canvas():
        value = open_flann().input_value(); pg.get_by_role("button", name="Cancel", exact=True).click(); pg.wait_for_timeout(200)
        return value
    pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first.click(); pg.wait_for_timeout(1200)
    ok("จุดตรวจ3-8 ปุ่ม Settings ของ FLANN หาได้ด้วย role+name", pg.locator('.react-flow__node[data-id="f"]').get_by_role("button", name="Open FLANN settings").count() == 1)
    field = open_flann(); field.fill("0.4"); field.blur()
    pg.get_by_role("button", name="Save", exact=True).click(); pg.wait_for_timeout(300)
    multi = pg.locator('.react-flow__node[data-id="m"]')
    multi.get_by_role("button", name="เลือกไฟล์ของบท").click(); pg.wait_for_timeout(300)
    multi.get_by_role("button", name="shape.png").click(); pg.wait_for_timeout(500)
    got = save_answer()
    ok("จุดตรวจ3-1 เก็บเฉลยครั้งแรกมี params/รูป/กรอบ", kept(got, 0.4), str(got)[:400])
    pg.reload(); pg.wait_for_timeout(1500)
    ok("จุดตรวจ3-1 หลัง reload canvas ยังมี lowe 0.4 และรูป", lowe_on_canvas() == "0.4" and "1 image(s) ready" in multi.inner_text(), multi.inner_text())
    got = save_answer()
    ok("จุดตรวจ3-1 หลัง reload เก็บทันที params/รูป/กรอบไม่หาย", kept(got, 0.4), str(got)[:400])
    pg.reload(); pg.wait_for_timeout(1500)
    edit_answer()
    ok("จุดตรวจ3-1 แก้เฉลยใน Lab หลัง reload canvas ยังมี lowe 0.4 และรูป", lowe_on_canvas() == "0.4" and "1 image(s) ready" in multi.inner_text(), multi.inner_text())
    got = save_answer()
    ok("จุดตรวจ3-1 แก้เฉลยใน Lab แล้วเก็บ params/รูป/กรอบไม่หาย", kept(got, 0.4), str(got)[:400])
    # แท็บที่โหลดจาก server มีแค่ payload (ไม่มี data.params) reload อีกรอบต้องยังอยู่
    pg.reload(); pg.wait_for_timeout(1500)
    ok("จุดตรวจ3-1 โหลดจาก server แล้ว reload ยังมี lowe 0.4", lowe_on_canvas() == "0.4")
    got = save_answer()
    ok("จุดตรวจ3-1 โหลดจาก server แล้ว reload เก็บ params/รูป/กรอบไม่หาย", kept(got, 0.4), str(got)[:400])
    # แท็บเฉลยในเครื่องเก่ากว่า server: ต้องถูกแทนด้วยของ server
    pg.evaluate("""() => { const wf = JSON.parse(sessionStorage.getItem('answerWf'));
      wf.nodes.find((n) => n.id === 'f').data.payload.params.lowe_ratio = 0.55; sessionStorage.setItem('answerWf', JSON.stringify(wf)); }""")
    pg.reload(); pg.wait_for_timeout(1500)
    ok("จุดตรวจ3-1 ก่อนกดแก้เฉลย แท็บในเครื่องยังเป็นค่าเก่า", lowe_on_canvas() == "0.4")
    edit_answer()
    shown = lowe_on_canvas()
    answer_tabs = pg.evaluate("JSON.parse(localStorage.getItem('n2n_app_tabs')).filter((t) => t.lessonContext && t.lessonContext.mode === 'answer').length")
    ok("จุดตรวจ3-1 แท็บเฉลยเก่าถูกแทนด้วยของ server ไม่เปิดแท็บซ้ำ", shown == "0.55" and answer_tabs == 1, f"lowe={shown} tabs={answer_tabs}")
    got = save_answer()
    ok("จุดตรวจ3-1 เก็บแล้ว server ยังเป็นค่าของ server", kept(got, 0.55), str(got)[:400])
    ok("จุดตรวจ3-1 no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs[:3]))
    # ลบเส้นเข้า YOLO Dataset Builder: กรอบ/class ต้องอยู่
    pg.locator('.react-flow__edge[data-testid="rf__edge-my"] .react-flow__edge-interaction').dispatch_event("click"); pg.wait_for_timeout(200)
    pg.keyboard.press("Backspace"); pg.wait_for_timeout(500)
    removed = pg.locator('.react-flow__edge').count() == 0
    got = save_answer()
    ok("จุดตรวจ3-1 ลบเส้นเข้า yolo-dataset แล้วกรอบ/class ยังอยู่", removed and got["y"].get("annotations_by_image") == boxes and got["y"].get("class_names") == ["circle"], f"removed={removed} {got['y']}")
    # เปิดเฉลยซ้ำโดยไม่แก้: ผลรันยังอยู่ ; เฉลยบน server ต่าง: แทนที่พร้อมแจ้ง
    pg, errs = page_for(user("user", True))
    pg.route("**/api/feature/sift", lambda r, q: r.fulfill(json={"num_keypoints": 5, "vis_url": "/static/siftvis.png"}))
    pg.route("**/static/**", lambda r, q: r.fulfill(status=404, body=""))
    run_seed = {"version": 1, "edges": [{"id": "is", "source": "i", "sourceHandle": "img", "target": "s"}], "nodes": [
        node("i", "image-input", 0, {"name": "shape.png", "url": "/api/lesson-assets/77/file", "path": "/api/lesson-assets/77/file", "width": 10, "height": 10}),
        node("s", "sift", 400, {}),
    ]}
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.evaluate("(wf) => { sessionStorage.setItem('answerWf', JSON.stringify(wf)); }", run_seed)
    button = pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first
    button.click(); pg.wait_for_timeout(1200)
    result_image = pg.locator('.react-flow__node[data-id="s"] img[src*="siftvis"]')
    pg.locator('.react-flow__node[data-id="s"]').get_by_role("button", name="Run").click(); pg.wait_for_timeout(1500)
    ran = result_image.count() == 1
    notice = pg.get_by_text("แทนงานในแท็บที่ยังไม่ได้เก็บด้วยเฉลยล่าสุดจาก server แล้ว")
    pg.go_back(); pg.wait_for_timeout(700)
    button.click(); pg.wait_for_timeout(1200)
    ok("จุดตรวจ3-1 เปิดเฉลยซ้ำโดยไม่แก้ ผลรันยังอยู่ ไม่มีแจ้งเตือน", ran and result_image.count() == 1 and notice.count() == 0, f"ran={ran} after={result_image.count()} notice={notice.count()}")
    pg.evaluate("""() => { const wf = JSON.parse(sessionStorage.getItem('answerWf'));
      wf.nodes.find((n) => n.id === 's').data.payload.params = { nfeatures: 50 }; sessionStorage.setItem('answerWf', JSON.stringify(wf)); }""")
    pg.go_back(); pg.wait_for_timeout(700)
    button.click(); pg.wait_for_timeout(1200)
    ok("จุดตรวจ3-1 เฉลยบน server ต่าง แทนที่และแจ้ง", result_image.count() == 0 and notice.count() == 1, f"image={result_image.count()} notice={notice.count()}")

    # จุดตรวจ 3 ข้อ 5: โหมดเฉลยอัปโหลดแทนที่ เอารูปออกได้ และไฟล์เดิมไม่สร้างไฟล์ของบทซ้ำ
    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__assets = []; window.__nextAssetId = 101;")
    old = {"name": "old.png", "path": "/api/lesson-assets/5/file", "url": "/api/lesson-assets/5/file", "width": 1, "height": 1}
    seed5 = {"version": 1, "edges": [], "nodes": [node("m", "multi-image-input", 0, {"dataset_images": [old]}), node("i", "image-input", 400, {})]}
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.evaluate("(wf) => { sessionStorage.setItem('answerWf', JSON.stringify(wf)); }", seed5)
    pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first.click(); pg.wait_for_timeout(1200)
    multi = pg.locator('.react-flow__node[data-id="m"]'); single = pg.locator('.react-flow__node[data-id="i"]')
    png = lambda name, body=b"x": {"name": name, "mimeType": "image/png", "buffer": body}
    def upload(where, *files):
        where.locator('input[type="file"]').set_input_files(files=list(files)); pg.wait_for_timeout(600)
    listed = lambda: [t.split(". ", 1)[1] for t in multi.locator('span.truncate').all_inner_texts()]
    assets = lambda: pg.evaluate("window.__assets.length")
    upload(multi, png("a.png"), png("b.png", b"xx"))
    ok("จุดตรวจ3-5 อัปโหลดในโหมดเฉลยแทนที่รูปเดิม", listed() == ["a.png", "b.png"], str(listed()))
    upload(multi, png("a.png"))
    ok("จุดตรวจ3-5 อัปโหลดไฟล์เดิมใช้ไฟล์ของบทเดิม", listed() == ["a.png"] and assets() == 2, f"{listed()} assets={assets()}")
    upload(single, png("a.png"))
    ok("จุดตรวจ3-5 Image Input ใช้กติกาเดียวกัน", assets() == 2, f"assets={assets()}")
    pg.evaluate("window.__assets.forEach((a) => { a.hiddenFromLearners = true; })")
    upload(multi, png("a.png"))
    ok("จุดตรวจ3-5 ไม่ใช้ไฟล์ที่ซ่อนจากผู้เรียนซ้ำ", assets() == 3, f"assets={assets()}")
    upload(multi, png("a.png", b"xyz"))
    ok("จุดตรวจ3-5 ชื่อเดิมแต่ขนาดต่าง สร้างไฟล์ใหม่", assets() == 4, f"assets={assets()}")
    multi.get_by_role("button", name="เลือกไฟล์ของบท").click(); pg.wait_for_timeout(300)
    multi.get_by_role("button", name="b.png", exact=True).click(); pg.wait_for_timeout(500)
    multi.get_by_role("button", name="เลือกไฟล์ของบท").click(); pg.wait_for_timeout(300)
    ok("จุดตรวจ3-5 เลือกไฟล์ของบทยังต่อท้าย", listed() == ["a.png", "b.png"], str(listed()))
    multi.get_by_role("button", name="เอารูป a.png ออก").click(); pg.wait_for_timeout(300)
    ok("จุดตรวจ3-5 เอารูปออกทีละรูป ไฟล์ของบทยังอยู่", listed() == ["b.png"] and assets() == 4, f"{listed()} assets={assets()}")
    got = save_answer()
    ok("จุดตรวจ3-5 เฉลยที่เก็บตรงกับรายการบนโหนด", [i["name"] for i in got["m"].get("dataset_images", [])] == ["b.png"], str(got["m"]))
    ok("จุดตรวจ3-5 no errors", not [e for e in errs if "Failed to load resource" not in e and "Image load failed" not in e], str(errs[:3]))  # ไฟล์ของบท mock ไม่มีภาพจริง

    # จุดตรวจ 3 ข้อ 4: โหลด Template ทางการ (YOLO) ลงแท็บเฉลย ภาพตัวอย่างเป็นไฟล์ของบท กรอบครบ และเก็บเฉลยผ่านตัวตรวจจริงของ server
    import os, sys
    sys.path.insert(0, _os_root)
    from server.routers.lesson_activities import _check_asset_refs, answer_from_workflow
    official = next(t for t in json.load(open(os.path.join(_os_root, "server", "official_templates.json")))
                    if t["official_key"] == "Shapes — End-to-End Training & Evaluation")
    other = {"version": 1, "edges": [], "nodes": [node("o", "image-input", 0, {"name": "mine.png", "url": "/static/uploads/mine.png"})]}
    summary = lambda i, name: {"id": i, "name": name}
    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__assets = []; window.__nextAssetId = 201;")
    pg.route("**/api/templates/official", lambda r, q: r.fulfill(json=[summary(7, "Shapes YOLO")]))
    pg.route("**/api/templates/mine", lambda r, q: r.fulfill(json=[summary(8, "ของฉันเอง")]))
    pg.route("**/api/templates/7/load", lambda r, q: r.fulfill(json={**summary(7, "Shapes YOLO"), "workflow": official["workflow"]}))
    pg.route("**/api/templates/8/load", lambda r, q: r.fulfill(json={**summary(8, "ของฉันเอง"), "workflow": other}))
    broken = {"on": True}
    def sample(route, request):
        if broken["on"] and request.url.endswith("multi_005.jpg"): return route.fulfill(status=404, body="")
        route.fulfill(body=request.url.split("/")[-1].encode(), content_type="image/jpeg")
    pg.route("**/static/**", sample)
    answer = {"ok": False}; dialogs = []
    pg.on("dialog", lambda d: (dialogs.append(d.message), d.accept() if answer["ok"] else d.dismiss()))
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.evaluate("(wf) => { sessionStorage.setItem('answerWf', JSON.stringify(wf)); }", {"version": 1, "edges": [], "nodes": [node("s", "sift", 0, {})]})
    pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first.click(); pg.wait_for_timeout(1200)
    tab_count = lambda: pg.evaluate("JSON.parse(localStorage.getItem('n2n_app_tabs')).length")
    on_canvas = lambda: pg.locator('.react-flow__node').count()
    tabs_before = tab_count()
    def load(name):
        if not pg.get_by_role("dialog").count():
            pg.get_by_role("button", name="โหลด Template").click(); pg.wait_for_timeout(300)
        pg.get_by_role("dialog").get_by_role("button", name=name).click(); pg.wait_for_timeout(2000)
    load("Shapes YOLO")
    ok("จุดตรวจ3-4 มี Template อยู่แล้วถามก่อน ปฏิเสธแล้วไม่เปลี่ยน", len(dialogs) == 1 and on_canvas() == 1 and pg.evaluate("window.__assets.length") == 0, f"{dialogs} nodes={on_canvas()}")
    answer["ok"] = True
    load("Shapes YOLO")
    alert = pg.get_by_role("dialog").get_by_role("alert")
    ok("จุดตรวจ3-4 อัปโหลดล้มกลางทาง แจ้งและไม่แทน canvas", alert.count() == 1 and "multi_005.jpg" in alert.inner_text() and on_canvas() == 1, f"nodes={on_canvas()}")
    broken["on"] = False
    load("Shapes YOLO")
    count = len(official["workflow"]["nodes"])
    made = pg.evaluate("window.__assets.map((a) => [a.name, a.hiddenFromLearners])")
    ok("จุดตรวจ3-4 โหลดลงแท็บเฉลยเดิม ไม่เปิดแท็บใหม่", on_canvas() == count and tab_count() == tabs_before and not pg.get_by_role("dialog").count(), f"nodes={on_canvas()} tabs={tab_count()}")
    ok("จุดตรวจ3-4 ภาพตัวอย่างเป็นไฟล์ของบท 30 ไฟล์ ไม่ซ้ำ ผู้เรียนเห็น", len(made) == 30 and len({n for n, _ in made}) == 30 and not any(h for _, h in made), str(made))
    class Db:
        def scalars(self, _query): return pg.evaluate("window.__assets.map((a) => Number(a.id))")
    def saved():
        pg.get_by_role("button", name="เก็บเฉลย").click(); pg.wait_for_timeout(500)
        pg.get_by_role("button", name="เก็บและใช้เลย").click(); pg.wait_for_timeout(400)
        wf = answer_from_workflow(pg.evaluate("window.__savedAnswer"))
        payload = {n["type"]: n["data"]["payload"] for n in wf["nodes"]}
        boxes = payload["yolo-dataset"]["annotations_by_image"]
        paths = [i["path"] for i in payload["multi-image-input"]["dataset_images"]]
        return _check_asset_refs(Db(), 1, wf), sum(len(v) for v in boxes.values()), set(boxes) == set(paths), payload["yolo-dataset"].get("class_names")
    want = next(n for n in official["workflow"]["nodes"] if n["type"] == "yolo-dataset")["data"]["payload"].get("class_names")
    got = saved()
    ok("จุดตรวจ3-4 เก็บเฉลยผ่านตัวตรวจ กรอบครบ 59 ตรง path ใหม่ class ครบ", got == ([], 59, True, want), str(got))
    pg.reload(); pg.wait_for_timeout(1500)
    pg.evaluate("window.__assets = " + json.dumps([{"id": str(i)} for i in range(201, 231)]))
    got = saved()
    ok("จุดตรวจ3-4 หลัง reload ยังเก็บผ่าน กรอบครบ", got == ([], 59, True, want), str(got))
    load("ของฉันเอง")
    notice = pg.locator('[role="status"]').filter(has_text="ไม่ใช่ไฟล์ของบท")
    ok("จุดตรวจ3-4 path อื่นคงไว้และแจ้งผู้สอน", notice.count() == 1 and "mine.png" in notice.inner_text() and on_canvas() == 1, f"notice={notice.count()}")
    ok("จุดตรวจ3-4 no errors", not [e for e in errs if "Failed to load resource" not in e and "Image load failed" not in e], str(errs[:3]))

    # Q202–Q215: Model Input ในโหมดเฉลยอัปโหลด .pt เป็นไฟล์ของบท แล้ว Detect ใช้ model จากสาย
    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__assets = []; window.__nextAssetId = 301;")
    seed_m = {"version": 1, "edges": [{"id": "md", "source": "mi", "sourceHandle": "model", "target": "d"}],
              "nodes": [node("mi", "model-input", 0, {}), node("d", "yolo-detect", 400, {})]}
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.evaluate("(wf) => { sessionStorage.setItem('answerWf', JSON.stringify(wf)); }", seed_m)
    pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first.click(); pg.wait_for_timeout(1200)
    model_node = pg.locator('.react-flow__node[data-id="mi"]')
    model_node.locator('input[type="file"]').set_input_files(files=[{"name": "best.pt", "mimeType": "application/octet-stream", "buffer": b"PK"}]); pg.wait_for_timeout(600)
    detect_text = pg.locator('.react-flow__node[data-id="d"]').inner_text()
    ok("Q214 Model Input โหมดเฉลยอัปโหลด .pt เป็นไฟล์ของบท", pg.evaluate("window.__assets.map((a) => a.name)") == ["best.pt"])
    ok("Q204 Detect ใช้ model จาก Model Input (อ่านอย่างเดียว)", "From: model-input" in detect_text, detect_text[:200])
    pg.get_by_role("button", name="เก็บเฉลย").click(); pg.wait_for_timeout(500)
    pg.get_by_role("button", name="เก็บและใช้เลย").click(); pg.wait_for_timeout(400)
    got = {n["id"]: n["data"]["payload"] for n in answer_from_workflow(pg.evaluate("window.__savedAnswer"))["nodes"]}
    ok("Q203 เฉลยเก็บ model_path ของ Model Input", got["mi"].get("model_path") == "/api/lesson-assets/301/file", str(got["mi"]))
    ok("Q203 no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs[:3]))

    # Q226: Detect/Grad-CAM รันล้มหลังสำเร็จ ภาพเก่าและ "Running" ต้องหาย เห็น error จาก server
    pg, errs = page_for(user("user", True))
    fail = {"on": False}
    def yolo(route, request):
        if fail["on"]: return route.fulfill(status=400, json={"detail": "ไฟล์ .pt ไม่ปลอดภัย"})
        route.fulfill(json={"tool": "YOLO", "detection_count": 1, "output_image_url": "/static/yolovis.png", "overlay_url": "/static/yolovis.png"})
    pg.route("**/api/detection/*", yolo)
    pg.route("**/static/**", lambda r, q: r.fulfill(status=404, body=""))
    shape = {"name": "shape.png", "url": "/api/lesson-assets/77/file", "path": "/api/lesson-assets/77/file", "width": 10, "height": 10}
    seed_y = {"version": 1, "edges": [{"id": "d-in", "source": "i", "sourceHandle": "img", "target": "d"}, {"id": "g-in", "source": "i", "sourceHandle": "img", "target": "g"}],
              "nodes": [node("i", "image-input", 0, shape), node("d", "yolo-detect", 400, {"params": {"model_path": "models/a.pt"}}), node("g", "yolo-gradcam", 800, {"params": {"model_path": "models/a.pt"}})]}
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.evaluate("(wf) => { sessionStorage.setItem('answerWf', JSON.stringify(wf)); }", seed_y)
    pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first.click(); pg.wait_for_timeout(1200)
    for nid, label in (("d", "Detect"), ("g", "Grad-CAM")):
        box = pg.locator(f'.react-flow__node[data-id="{nid}"]')
        fail["on"] = False
        box.get_by_role("button", name="Run").click(); pg.wait_for_timeout(1000)
        ran = box.locator('img[src*="yolovis"]').count() == 1
        fail["on"] = True
        box.get_by_role("button", name="Run").click(); pg.wait_for_timeout(1000)
        text = box.inner_text()
        ok(f"Q226 {label} ล้มแล้วภาพเก่าหาย", ran and box.locator("img").count() == 0, f"ran={ran} img={box.locator('img').count()}")
        ok(f"Q226 {label} ล้มแล้วไม่มี Running เห็น error", "Running YOLO" not in text and "ไฟล์ .pt ไม่ปลอดภัย" in text, text[:200])
    left = [e for e in errs if "Failed to load resource" not in e and "Image load failed" not in e and e != "ไฟล์ .pt ไม่ปลอดภัย"]  # app log error จาก 400 ที่จำลอง
    ok("Q226 no errors", not left, str(left[:3]))

    # จุดตรวจ 3 ข้อ 8: ปุ่มไอคอน Settings ของทุกโหนดมีชื่อ
    nodes_dir = __import__("pathlib").Path(_os_root, "my-react-flow-app/src/components/nodes")
    unnamed = [f.name for f in nodes_dir.glob("*.tsx") for head in f.read_text().split("<SettingsSlidersIcon")[:-1]
               if "aria-label" not in head[head.rindex("<button"):]]
    ok("จุดตรวจ3-8 ปุ่ม Settings ทุกโหนดมี aria-label", not unnamed, str(unnamed))

    # T11: ส่วน "ตั้งค่าระบบ" ใน AdminDashboard
    pg, errs = page_for(user("admin"))
    stored_settings = {"trash_retention_days": 30, "grading_timeout_minutes": 5, "grading_concurrency": 4,
                       "yolo_train_concurrency": 1, "reference_concurrency": 1, "train_epochs_max": 300,
                       "train_image_size_max": 1280, "train_batch_max": 128, "upload_file_mb": 200,
                       "lesson_file_mb": 20, "lesson_dataset_mb": 200, "template_cover_mb": 5}
    patches = []
    def settings_route(r, q):
        if q.method == "PATCH":
            patches.append(json.loads(q.post_data))
            stored_settings.update(patches[-1])
        r.fulfill(json=stored_settings)
    pg.route("**/api/admin/settings", settings_route)
    pg.goto(BASE+"/"); pg.wait_for_timeout(900)
    form = pg.locator('form.admin-settings')
    inputs = form.locator('input[type=number]')
    values = lambda: [inputs.nth(i).input_value() for i in range(inputs.count())]
    ranges = [(inputs.nth(i).get_attribute("min"), inputs.nth(i).get_attribute("max")) for i in range(inputs.count())]
    ok("T11 3 ช่องแรก (ทั่วไป และการตรวจงาน) พร้อมค่าจาก server และช่วงค่า", values()[:3] == ["30","5","4"] and ranges[:3] == [("7","30"),("1","30"),("1","8")], f"{values()} {ranges}")
    ok("D2 ช่องที่เพิ่ม 9 ช่องพร้อมค่าเริ่มต้นและช่วงค่า", values()[3:] == ["1","1","300","1280","128","200","20","200","5"]
       and ranges[3:] == [("1","4"),("1","4"),("1","1000"),("32","2560"),("1","512"),("1","1024"),("1","1024"),("1","1024"),("1","1024")], f"{values()} {ranges}")
    groups = form.locator('fieldset')
    ok("A1 แบ่ง 4 หมวด ค่าการตรวจงานไม่ปนกับทั่วไปและการเทรน", [form.locator('legend').nth(i).inner_text() for i in range(form.locator('legend').count())] == ["ทั่วไป","การตรวจงาน","การเทรนและรันโมเดล","การอัปโหลดไฟล์"]
       and [[i.get_attribute("name") for i in groups.nth(g).locator("input").all()] for g in range(3)] == [["trash_retention_days"], ["grading_timeout_minutes","grading_concurrency","reference_concurrency"], ["yolo_train_concurrency","train_epochs_max","train_image_size_max","train_batch_max"]])
    ok("D2 ทุกช่องบอกช่วงใต้ช่อง", form.locator('small').count() == 12 and "1–1024" in form.inner_text())
    ok("T11 บอกว่าถังขยะใช้เมื่อ T12", "ใช้เมื่อเปิดการลบอัตโนมัติ" in form.inner_text())
    inputs.nth(2).fill("9"); form.get_by_role("button", name="บันทึก").click(); pg.wait_for_timeout(400)
    ok("T11 ค่านอกช่วงไม่ถูกส่ง", patches == [], str(patches))
    inputs.nth(2).fill("2"); inputs.nth(1).fill("12"); form.get_by_role("button", name="บันทึก").click(); pg.wait_for_timeout(500)
    ok("T11 บันทึกส่งค่าใหม่", patches == [{**stored_settings, "grading_timeout_minutes": 12, "grading_concurrency": 2}] and patches[0]["trash_retention_days"] == 30, str(patches))
    ok("T11 แจ้ง toast และแสดงค่าใหม่", pg.get_by_text("บันทึกการตั้งค่าระบบแล้ว").count() == 1 and values()[:3] == ["30","12","2"], str(values()))
    inputs.nth(11).fill("10"); inputs.nth(3).fill("3"); form.get_by_role("button", name="บันทึก").click(); pg.wait_for_timeout(500)
    ok("D2 แก้ช่องใหม่แล้วบันทึกปุ่มเดียวส่งครบทุกค่า", len(patches) == 2 and patches[1]["template_cover_mb"] == 10 and patches[1]["reference_concurrency"] == 3 and len(patches[1]) == 12, str(patches[-1]))
    inputs.nth(11).fill("1025"); form.get_by_role("button", name="บันทึก").click(); pg.wait_for_timeout(400)
    ok("D2 ค่านอกช่วงของช่องอัปโหลดไม่ถูกส่ง", len(patches) == 2, str(len(patches)))
    pg.set_viewport_size({"width": 375, "height": 800}); pg.wait_for_timeout(300)
    wide = pg.evaluate("document.documentElement.scrollWidth")
    ok("T11 375px ไม่ล้นแนวนอน", wide <= 375, str(wide))
    ok("T11 no errors", not errs, str(errs[:2]))

    # T12: หน้าถังขยะของ admin
    pg, errs = page_for(user("admin"))
    row = lambda kind, n, name, left, by, reason: {"kind": kind, "id": n, "name": name, "context": "IP101", "deleted_by": by, "reason": reason, "deleted_at": "2026-11-01T00:00:00Z", "days_left": left}
    trash = [row("course", 1, "คอร์สเก่า", 2, "Admin", "ซ้ำ"), row("lesson", 2, "บทเก่า", 30, None, None), row("lab", 3, "บทมี Lab", 12, "ครู", None)]
    restores = []
    def trash_route(r, q):
        if q.method != "POST": return r.fulfill(json=trash)
        path = q.url.split("?")[0].split("/api/admin/trash/")[1]
        restores.append(path)
        if path.startswith("lab/"): return r.fulfill(status=409, json={"detail": "กู้บทก่อน"})
        trash[:] = [t for t in trash if f'{t["kind"]}/{t["id"]}/restore' != path]
        r.fulfill(status=204, body="")
    pg.route("**/api/admin/trash**", trash_route)
    pg.goto(BASE+"/admin/trash"); pg.wait_for_timeout(900)
    link = pg.locator('.global-nav a[href="/admin/trash"]')
    ok("T12 เมนูถังขยะพร้อมป้ายจำนวน", link.inner_text().split() == ["Bin", "3"], link.inner_text())
    rows = pg.locator('tr[data-trash]')
    first, second = rows.nth(0).inner_text(), rows.nth(1).inner_text()
    ok("T12 แสดงชนิด ชื่อ ผู้ลบ เหตุผล วันที่เหลือ", rows.count() == 3 and all(t in first for t in ("คอร์ส", "คอร์สเก่า", "Admin", "ซ้ำ", "เหลืออีก 2 วัน")), first)
    ok("T12 ไม่มีผู้ลบแสดง ไม่ทราบ", second.count("ไม่ทราบ") == 2, second)
    rows.nth(0).get_by_role("button", name="กู้คืน").click()
    pg.get_by_role("button", name="ยกเลิก").click(); pg.wait_for_timeout(200)
    ok("T12 ยกเลิกแล้วไม่กู้คืน", restores == [], str(restores))
    rows.nth(0).get_by_role("button", name="กู้คืน").click()
    pg.get_by_role("button", name="ยืนยัน").click(); pg.wait_for_timeout(600)
    ok("T12 ยืนยันแล้วกู้คืน แถวและป้ายลดลง", restores == ["course/1/restore"] and rows.count() == 2 and link.inner_text().split() == ["Bin", "2"], f"{restores} {rows.count()} {link.inner_text()}")
    pg.locator('tr[data-trash="lab-3"]').get_by_role("button", name="กู้คืน").click()
    pg.get_by_role("button", name="ยืนยัน").click(); pg.wait_for_timeout(600)
    ok("T12 409 แสดงข้อความจาก server แถวยังอยู่", pg.locator('[role="status"]').filter(has_text="กู้บทก่อน").count() == 1 and rows.count() == 2)
    pg.set_viewport_size({"width": 375, "height": 800}); pg.wait_for_timeout(300)
    wide = pg.evaluate("document.documentElement.scrollWidth")
    ok("T12 375px ไม่ล้นแนวนอน", wide <= 375, str(wide))
    ok("T12 no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs[:2]))

    # Q244–Q246: ลบถาวรทีละแถวและหลายรายการ
    pg, errs = page_for(user("admin"))
    trash = [row("course", 1, "คอร์สเก่า", 2, "Admin", "ซ้ำ"), row("lesson", 2, "บทเก่า", 30, None, None), row("lab", 3, "บทมี Lab", 12, "ครู", None)]
    posts, fail_purge = [], {"on": False}
    zero = {"courses": 0, "lessons": 0, "labs": 0, "files": 0, "submissions": 0, "enrollments": 0}
    def purge_route(r, q):
        if q.method != "POST": return r.fulfill(json=trash)
        action = q.url.split("?")[0].split("/api/admin/trash/")[1]
        sent = [(i["kind"], i["id"]) for i in q.post_data_json["items"]]
        posts.append((action, sent))
        if action == "preview":
            picked = [t for t in trash if (t["kind"], t["id"]) in sent]
            return r.fulfill(json={"items": [{"kind": t["kind"], "id": t["id"], "name": t["name"], "context": t["context"],
                                              "included_in": 'คอร์ส "คอร์สเก่า"' if t["kind"] == "lesson" and len(picked) > 1 else None,
                                              "counts": {**zero, "lessons": 2, "labs": 1, "files": 3, "submissions": 4, "enrollments": 5} if t["kind"] == "course" else zero} for t in picked],
                                   "total": {**zero, "courses": 1, "lessons": 3, "labs": 2, "files": 3, "submissions": 4, "enrollments": 5}})
        if fail_purge["on"]: return r.fulfill(status=404, json={"detail": "ไม่พบรายการนี้ในถังขยะ"})
        trash[:] = [t for t in trash if (t["kind"], t["id"]) not in sent]
        r.fulfill(status=204, body="")
    pg.route("**/api/admin/trash**", purge_route)
    pg.goto(BASE+"/admin/trash"); pg.wait_for_timeout(900)
    rows = pg.locator('tr[data-trash]')
    bulk = pg.get_by_role("button", name="ลบถาวรที่เลือก")
    dialog = pg.get_by_role("dialog")
    confirm_purge = dialog.get_by_role("button", name="ลบถาวร", exact=True)
    ok("Q244 ทุกแถวมีปุ่มลบถาวรแบบอันตราย", all(rows.nth(i).locator('button.danger', has_text="ลบถาวร").count() == 1 for i in range(3)))
    ok("Q246 ยังไม่เลือก ปุ่มลบที่เลือกกดไม่ได้", bulk.is_disabled() and pg.get_by_role("button", name="ล้างถัง").count() == 0)
    rows.nth(0).get_by_role("button", name="ลบถาวร").click(); pg.wait_for_timeout(300)
    text = dialog.inner_text()
    ok("Q244 กล่องยืนยันบอกว่ากู้คืนไม่ได้และของที่หายไปด้วย", all(t in text for t in ('ลบคอร์ส "คอร์สเก่า" ถาวร?', "กู้คืนไม่ได้", "บท 2", "Lab 1", "ไฟล์ 3", "งานที่ส่ง 4", "ผู้ลงทะเบียน 5")), text)
    dialog.get_by_role("button", name="ยกเลิก").click(); pg.wait_for_timeout(200)
    ok("Q244 ยกเลิกแล้วไม่ลบ", {a for a, _ in posts} == {"preview"} and rows.count() == 3, str(posts))
    pg.get_by_role("checkbox", name="เลือกทั้งหน้า").check()
    ok("Q246 เลือกทั้งหน้าได้ 3 รายการ", "(3)" in bulk.inner_text() and rows.locator('input:checked').count() == 3, bulk.inner_text())
    pg.get_by_role("checkbox", name='เลือกLab "บทมี Lab"').uncheck()
    ok("Q246 เอาออกได้ทีละรายการ", "(2)" in bulk.inner_text(), bulk.inner_text())
    posts.clear(); bulk.click(); pg.wait_for_timeout(300)
    text = dialog.inner_text()
    ok("Q246 กล่องแสดงทุกรายการ ชนิด ชื่อ คอร์ส จำนวน และยอดรวม", all(t in text for t in ("ลบ 2 รายการถาวร?", 'คอร์ส "คอร์สเก่า"', 'บท "บทเก่า"', "IP101", "นับครั้งเดียว", "รวมที่จะลบ: คอร์ส 1 · บท 3")) and 'Lab "บทมี Lab"' not in text, text)
    fail_purge["on"] = True; confirm_purge.click(); pg.wait_for_timeout(600)
    ok("Q246 ลบไม่สำเร็จ แสดงข้อความ แถวยังอยู่", pg.locator('[role="status"]').filter(has_text="ไม่พบรายการนี้ในถังขยะ").count() == 1 and rows.count() == 3)
    fail_purge["on"] = False; pg.get_by_role("checkbox", name="เลือกทั้งหน้า").check()
    pg.set_viewport_size({"width": 375, "height": 800}); pg.wait_for_timeout(300)
    wide = pg.evaluate("document.documentElement.scrollWidth")
    ok("Q244 375px ตารางไม่ล้นแนวนอน", wide <= 375, str(wide))
    posts.clear(); bulk.click(); pg.wait_for_timeout(300)
    box = dialog.bounding_box()
    ok("Q246 375px กล่องรายละเอียดไม่ล้น", box["x"] >= 0 and box["x"] + box["width"] <= 375 and dialog.evaluate("e => e.scrollWidth <= e.clientWidth"), str(box))
    confirm_purge.click(); pg.wait_for_timeout(600)
    everything = [("course", 1), ("lesson", 2), ("lab", 3)]
    ok("Q246 ยืนยันแล้วลบตามที่เลือก ถังว่าง", ("preview", everything) in posts and [p for p in posts if p[0] == "purge"] == [("purge", everything)] and rows.count() == 0 and pg.get_by_text("ถังขยะว่าง").count() == 1, str(posts))
    ok("Q244 no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs[:2]))

    pg, errs = page_for(user("user", True))
    calls = []
    pg.route("**/api/admin/trash**", lambda r, q: (calls.append(q.url), r.fulfill(json=[])))
    pg.goto(BASE+"/admin/trash"); pg.wait_for_timeout(700)
    ok("T12 ผู้สอนไม่เห็นเมนูและหน้าไม่เรียก API", pg.get_by_text("สำหรับผู้ดูแลเท่านั้น").count() == 1 and pg.locator('.global-nav a[href="/admin/trash"]').count() == 0 and not calls, str(calls))

    # Q92: หน้ารายการ /teach บอก publish blockers ตั้งแต่ก่อนเข้าคอร์ส
    pg, errs = page_for(user("user", True))
    pg.add_init_script("window.__teachBlockers = true")
    pg.goto(BASE+"/teach"); pg.wait_for_timeout(900)
    rows = pg.locator('.teach-course-row')
    boxes = [rows.nth(i).locator('.validation-message') for i in range(4)]
    draft, published = boxes[0].inner_text(), boxes[1].inner_text()
    ok("Q92 Draft มี blocker บอกว่ายัง Publish ไม่ได้ พร้อมจำนวนและข้อแรก", "ยังเผยแพร่ไม่ได้ · 2 ข้อ" in draft and "ยังไม่มีเฉลย" in draft and "และอีก 1 ข้อ" in draft, draft)
    ok("Q92 Published ไม่ผ่านเงื่อนไขมีคำเตือน", "ไม่ผ่านเงื่อนไข · 1 ข้อ" in published and "บท Y" in published and "และอีก" not in published, published)
    ok("Q92 คอร์สไม่มี blocker (ว่างหรือ undefined) ไม่มีกล่องเตือน", rows.count() == 4 and boxes[2].count() == 0 and boxes[3].count() == 0)
    pg.set_viewport_size({"width": 375, "height": 800}); pg.wait_for_timeout(300)
    wide = pg.evaluate("document.documentElement.scrollWidth")
    ok("Q92 375px ไม่ล้นแนวนอน", wide <= 375, str(wide))
    rows.nth(0).get_by_role("link", name="จัดการ").click(); pg.wait_for_timeout(500)
    ok("Q92 ปุ่มจัดการยังไปหน้าคอร์ส", pg.url.endswith('/teach/c6'), pg.url)
    ok("Q92 no errors", not errs, str(errs[:2]))

    # หน้าต่างตั้งค่าของโหนด Frequency Domain อยู่ในตัวโหนด ตำแหน่งจึงตามการจัดมุมมองครั้งแรก ซึ่งได้ต่างกันระหว่างรอบ
    # (ภาพใน Image Input โหลดเสร็จก่อนหรือหลังแอปวัดโหนด) จึงลาก canvas แบบที่ผู้ใช้ทำ ให้หน้าต่างมาอยู่ที่ว่างก่อนกดในนั้น
    EMPTY_SPOT = """([dx, dy]) => { const r = document.querySelector('.react-flow__pane').getBoundingClientRect();
      for (let y = r.top + 40; y < r.bottom - 10; y += 20) for (let x = r.right - 40; x > r.left + 80; x -= 20)
        if (x + dx > 0 && x + dx < innerWidth && y + dy > 0 && y + dy < innerHeight
          && document.elementFromPoint(x, y)?.classList.contains('react-flow__pane')) return [x, y];
      return null; }"""
    UNCOVERED = """(b) => [[10, 10], [b.width - 10, 10], [10, b.height - 10], [b.width - 10, b.height - 10]]
      .every(([x, y]) => document.elementFromPoint(b.x + x, b.y + y)?.closest('.max-w-md'))"""

    panned = {}

    def drag_canvas(pg, dx, dy):
        x, y = pg.evaluate(EMPTY_SPOT, [dx, dy])
        pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + dx, y + dy, steps=8); pg.mouse.up(); pg.wait_for_timeout(200)

    def open_settings(pg, node, label):
        node.get_by_role("button", name=f"Open {label} settings").click(); pg.wait_for_timeout(300)
        dialog = node.locator(".max-w-md")
        box, free = dialog.bounding_box(), pg.locator(".react-flow__pane").bounding_box()
        dx = free["x"] + free["width"] * 0.4 - box["x"] - box["width"] / 2
        dy = free["y"] + free["height"] / 2 - box["y"] - box["height"] / 2
        panned[pg] = (dx, dy); drag_canvas(pg, dx, dy)
        box = dialog.bounding_box()
        ok(f"C หน้าต่างตั้งค่า {label} ไม่มีอะไรบัง", pg.evaluate(UNCOVERED, box), str(box))

    def save_settings(pg, node):
        node.get_by_role("button", name="Save").click(); pg.wait_for_timeout(700)
        dx, dy = panned.pop(pg); drag_canvas(pg, -dx, -dy)  # กลับที่เดิม: ปุ่ม Run บนหัวโหนดที่สูงต้องยังอยู่บนจอ

    # C1: โหนด Fourier Spectrum อยู่ในคลัง ค่า view ถูกเก็บ และรันแล้วเห็นแกน u, v
    import cv2, numpy as np
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/lab"); pg.wait_for_timeout(900)
    pg.get_by_role("button", name="Open all").click(); pg.wait_for_timeout(200)
    ok("C1 คลังมีหมวด Frequency Domain และโหนด Fourier Spectrum", pg.get_by_role("button", name="Frequency Domain").count() == 1 and pg.locator('[aria-label="เพิ่ม Fourier Spectrum ลง canvas"]').count() == 1)
    spectrum_png = cv2.imencode(".png", np.full((100, 200), 60, np.uint8))[1].tobytes()
    posted = []
    pg.route("**/static/**", lambda r, q: r.fulfill(body=spectrum_png, content_type="image/png"))
    pg.route("**/api/frequency/spectrum", lambda r, q: (posted.append(q.post_data_json), r.fulfill(json={"tool": "FourierSpectrum", "image_url": "/static/spec.png", "width": 200, "height": 100, "json_url": "/static/spec.json", "json_path": "spec.json"})))
    seed = {"version": 1, "edges": [{"id": "if", "source": "i", "sourceHandle": "img", "target": "f"}], "nodes": [
        {"id": "i", "type": "image-input", "position": {"x": 0, "y": 0}, "data": {"label": "Image Input", "payload": {"name": "in.png", "url": "/static/uploads/in.png", "path": "/static/uploads/in.png", "width": 200, "height": 100}}},
        {"id": "f", "type": "fourier-spectrum", "position": {"x": 400, "y": 0}, "data": {"label": "Fourier Spectrum", "payload": {}}},
    ]}
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.evaluate("(wf) => { sessionStorage.setItem('answerWf', JSON.stringify(wf)); }", seed)
    pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first.click(); pg.wait_for_timeout(1500)
    spec = pg.locator('.react-flow__node[data-id="f"]')
    run_button = spec.get_by_role("button", name="Run")
    run_button.click(); pg.wait_for_timeout(1500)
    ok("C1 รันครั้งแรกส่งค่าเริ่มต้น magnitude", [b.get("view") for b in posted] == ["magnitude"], str(posted))
    open_settings(pg, spec, "Fourier Spectrum")
    spec.locator('select').select_option("phase"); save_settings(pg, spec)
    ok("C1 เปลี่ยน view แล้วเตือนว่าภาพยังเป็นของค่าเดิม", "run again" in spec.inner_text() and "View: Phase" in spec.inner_text(), spec.inner_text())
    run_button.click(); pg.wait_for_timeout(1500)
    ok("C1 รันใหม่ส่ง phase และคำเตือนหาย", [b.get("view") for b in posted] == ["magnitude", "phase"] and "run again" not in spec.inner_text(), str(posted))
    text = spec.inner_text()
    ok("C1 มีแกนบอกพิกัด มี 0 ตรงกลางทั้งสองแกน", "u→ v↓" in text and text.split().count("0") >= 2 and "-40" in text and "40" in text and "Dimensions: 200 x 100" in text, text)
    def read_at(where, fx, fy):
        box = where.get_by_role("img", name="Fourier spectrum").bounding_box()
        pg.mouse.move(box["x"] + box["width"] * fx, box["y"] + box["height"] * fy); pg.wait_for_timeout(150)
        return where.inner_text()
    centre, corner = read_at(spec, 0.5025, 0.505), read_at(spec, 0.7525, 0.255)
    ok("C1 ชี้บนภาพได้ u, v (กลาง = 0,0 ; v ลงเป็นบวก)", "u = 0, v = 0" in centre and "u = 50, v = -25" in corner, corner)
    spec.get_by_role("button", name="Larger").click(); pg.wait_for_timeout(300)
    large = pg.get_by_role("dialog", name="Fourier Spectrum")
    bigger = large.get_by_role("img", name="Fourier spectrum").bounding_box()["width"] > spec.get_by_role("img", name="Fourier spectrum").bounding_box()["width"]
    text = read_at(large, 0.2525, 0.755)
    ok("C1 ภาพขยายใหญ่ขึ้นและยังอ่าน u, v ได้", bigger and "u = -50, v = 25" in text, f"bigger={bigger} {text}")
    # zoom 1x/2x/4x รอบจุดกลาง: กดด้วยคีย์บอร์ดได้ ค่า u, v และขีดบนแกนตามระดับ zoom (ภาพ 200 x 100)
    picture = large.get_by_role("img", name="Fourier spectrum")
    def read_box(fx, fy):
        box = picture.locator("..").bounding_box()  # รูปที่ zoom ใหญ่กว่ากรอบที่มองเห็น จึงวัดจากกรอบ
        pg.mouse.move(box["x"] + box["width"] * fx, box["y"] + box["height"] * fy); pg.wait_for_timeout(150)
        return large.inner_text()
    zoomed = {}
    for level, fx, fy in ((2, 0.7525, 0.265), (4, 0.765, 0.265), (1, 0.7525, 0.255)):
        pg.mouse.move(1, 1)
        button = large.get_by_role("button", name=f"{level}x", exact=True)
        button.focus(); pg.keyboard.press("Enter"); pg.wait_for_timeout(200)
        width = picture.bounding_box()["width"] / picture.locator("..").bounding_box()["width"]
        zoomed[level] = (button.get_attribute("aria-pressed"), round(width), read_box(fx, fy), read_box(0.5025, 0.505), large.locator('[aria-hidden="true"] > span').all_inner_texts())
    ok("C1 ปุ่ม zoom กดด้วยคีย์บอร์ด ภาพใหญ่ขึ้นตามระดับ", [(zoomed[n][0], zoomed[n][1]) for n in (1, 2, 4)] == [("true", 1), ("true", 2), ("true", 4)], str([(n, z[0], z[1]) for n, z in zoomed.items()]))
    ok("C1 ค่า u, v ถูกต้องทุกระดับ zoom และจุดกลางคงที่", "u = 25, v = -12" in zoomed[2][2] and "u = 13, v = -6" in zoomed[4][2] and "u = 50, v = -25" in zoomed[1][2] and all("u = 0, v = 0" in z[3] for z in zoomed.values()), str([z[2] for z in zoomed.values()]))
    labels = {n: sorted({int(w) for w in z[4]}) for n, z in zoomed.items()}
    ok("C1 ขีดบนแกนละเอียดขึ้นเมื่อ zoom", max(labels[1]) > max(labels[2]) > max(labels[4]) > 0, str(labels))
    large.get_by_role("button", name="4x", exact=True).focus(); pg.keyboard.press("Enter"); pg.keyboard.press("Delete"); pg.wait_for_timeout(300)
    ok("C1 กด Delete ในภาพขยายไม่ลบโหนดข้างหลัง", pg.locator('.react-flow__node').count() == 2, str(pg.locator('.react-flow__node').count()))
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    ok("C1 Escape ปิดภาพขยาย", large.count() == 0)
    pg.get_by_role("button", name="เก็บเฉลย").click(); pg.wait_for_timeout(500)
    pg.get_by_role("button", name="เก็บและใช้เลย").click(); pg.wait_for_timeout(500)
    kept = pg.evaluate("window.__savedAnswer.nodes.find((n) => n.id === 'f').data.payload.params")
    ok("C1 ค่า view ถูกเก็บในเฉลย", kept == {"view": "phase"}, str(kept))
    ok("C1 no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs[:3]))

    # C2-C5: โหนดของ Frequency Domain อื่น ค่าที่ตั้งถูกส่งและถูกเก็บ
    def frequency_lab(kind, label, endpoint, reply=None, sources=(("i", None),)):
        """เฉลยที่มี Image Input ต่อเข้าโหนด f ใน Lab พร้อมรายการ body ที่โหนดส่ง"""
        pg, errs = page_for(user("user", True))
        pg.set_viewport_size({"width": 1440, "height": 900})  # สูง 720 เมื่อแผง log เปิด ช่องตั้งค่าทั้งห้าของตัวกรองไม่พอ
        posted = []
        pg.route("**/static/**", lambda r, q: r.fulfill(body=spectrum_png, content_type="image/png"))
        pg.route(f"**/api/frequency/{endpoint}", lambda r, q: (posted.append(q.post_data_json), r.fulfill(json={"tool": kind, "image_url": "/static/out.png", "width": 200, "height": 100, "json_url": "/static/out.json", "json_path": "out.json", **(reply or {})})))
        nodes = [{"id": nid, "type": "image-input", "position": {"x": 0, "y": 260 * n}, "data": {"label": "Image Input", "payload": {"name": f"{nid}.png", "url": f"/static/uploads/{nid}.png", "path": f"/static/uploads/{nid}.png", "width": 200, "height": 100}}} for n, (nid, _) in enumerate(sources)]
        nodes.append({"id": "f", "type": kind, "position": {"x": 400, "y": 0}, "data": {"label": label, "payload": {}}})
        edges = [{"id": f"{nid}f", "source": nid, "sourceHandle": "img", "target": "f", **({"targetHandle": handle} if handle else {})} for nid, handle in sources if handle != "none"]
        pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
        pg.evaluate("(wf) => { sessionStorage.setItem('answerWf', JSON.stringify(wf)); }", {"version": 1, "nodes": nodes, "edges": edges})
        pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first.click(); pg.wait_for_timeout(1500)
        return pg, errs, pg.locator('.react-flow__node[data-id="f"]'), posted

    def press_run(pg, node):
        node.get_by_role("button", name="Run").click(); pg.wait_for_timeout(1500)

    def control(node, label):
        return node.locator("label", has_text=label).locator("input, select")

    def saved_params(pg):
        pg.get_by_role("button", name="เก็บเฉลย").click(); pg.wait_for_timeout(500)
        pg.get_by_role("button", name="เก็บและใช้เลย").click(); pg.wait_for_timeout(500)
        return pg.evaluate("window.__savedAnswer.nodes.find((n) => n.id === 'f').data.payload.params")

    def without_image(posted):
        return [{k: v for k, v in body.items() if k != "image_path"} for body in posted]

    # C2: Frequency Filter
    pg, errs, filt, posted = frequency_lab("frequency-filter", "Frequency Filter", "filter")
    pg.get_by_role("button", name="Open all").click(); pg.wait_for_timeout(200)
    ok("C2 คลังมีโหนด Frequency Filter", pg.locator('[aria-label="เพิ่ม Frequency Filter ลง canvas"]').count() == 1)
    press_run(pg, filt)
    start = {"mode": "low", "shape": "gaussian", "d0": 30, "d1": 60, "order": 2}
    ok("C2 รันครั้งแรกส่งค่าเริ่มต้น", without_image(posted) == [start], str(posted))
    open_settings(pg, filt, "Frequency Filter")
    hidden_at_first = (control(filt, "D1 (pixels)").count(), control(filt, "Order").count())
    control(filt, "Mode").select_option("band"); control(filt, "Shape").select_option("butterworth")
    control(filt, "D0 (pixels)").fill("10"); control(filt, "D1 (pixels)").fill("45"); control(filt, "Order").fill("3")
    ok("C2 ช่อง D1 กับ Order แสดงเฉพาะเมื่อใช้", hidden_at_first == (0, 0) and control(filt, "D1 (pixels)").count() == 1 and control(filt, "Order").count() == 1, str(hidden_at_first))
    control(filt, "Mode").select_option("low"); control(filt, "Mode").select_option("band")
    ok("C2 ค่าที่พิมพ์ไว้ไม่หายเมื่อช่องถูกซ่อน", control(filt, "D1 (pixels)").input_value() == "45")
    save_settings(pg, filt)
    text = filt.inner_text()
    ok("C2 โหนดบอกค่าที่ใช้และเตือนให้รันใหม่", "Mode: Band pass" in text and "D1 (pixels): 45" in text and "Order: 3" in text and "run again" in text, text)
    press_run(pg, filt)
    band = {"mode": "band", "shape": "butterworth", "d0": 10, "d1": 45, "order": 3}
    ok("C2 รันใหม่ส่งค่าที่ตั้งเป็นตัวเลข", without_image(posted)[-1:] == [band] and "run again" not in filt.inner_text(), str(posted[-1:]))
    kept = saved_params(pg)
    ok("C2 ค่าถูกเก็บในเฉลย", kept == band, str(kept))
    ok("C2 no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs[:3]))

    # C3: Notch Filter รายการจุด
    pg, errs, notch, posted = frequency_lab("notch-filter", "Notch Filter", "notch")
    open_settings(pg, notch, "Notch Filter")
    add = notch.get_by_role("button", name="+ Add point")
    add.click(); add.click(); add.click()
    for row, (u, v) in enumerate((("40", "-25"), ("1", "1"), ("-10", "5")), start=1):
        for axis, value in (("u", u), ("v", v)):
            field = notch.get_by_label(f"{axis} of point {row}")
            field.click(); pg.keyboard.type(value)  # พิมพ์ทีละตัว: เครื่องหมายลบต้องไม่หาย
    ok("C3 พิมพ์เลขติดลบได้", [notch.get_by_label(f"v of point 1").input_value(), notch.get_by_label("u of point 3").input_value()] == ["-25", "-10"])
    notch.get_by_role("button", name="Remove point 2").click()
    ok("C3 ลบจุดกลางรายการได้ จุดอื่นคงค่า", notch.get_by_label("u of point 2").input_value() == "-10" and notch.get_by_label("u of point 3").count() == 0)
    save_settings(pg, notch)
    press_run(pg, notch)
    ok("C3 โหนดแสดงรายการจุด", "(40, -25) (-10, 5)" in notch.inner_text(), notch.inner_text())
    wanted = {"points": [[40, -25], [-10, 5]], "r": 3}
    ok("C3 ส่งจุดเป็นตัวเลข", without_image(posted) == [wanted], str(posted))
    notch.get_by_text("Notch Filter", exact=True).click(); pg.keyboard.press("Backspace"); pg.wait_for_timeout(600)
    gone = notch.count()
    pg.keyboard.press("Control+z"); pg.wait_for_timeout(800)
    back = notch.count()
    press_run(pg, notch)
    ok("C3 ลบโหนดแล้ว undo ได้รายการจุดคืน", (gone, back) == (0, 1) and without_image(posted)[-1:] == [wanted], f"{gone} {back} {posted[-1:]}")
    kept = saved_params(pg)
    ok("C3 รายการจุดถูกเก็บในเฉลย", kept == wanted, str(kept))
    # เปิดเฉลยที่เก็บไว้อีกครั้ง: รายการจุดกลับมาครบ
    saved = pg.evaluate("window.__savedAnswer")
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.evaluate("(wf) => { sessionStorage.setItem('answerWf', JSON.stringify(wf)); }", saved)
    pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first.click(); pg.wait_for_timeout(1500)
    notch = pg.locator('.react-flow__node[data-id="f"]')
    open_settings(pg, notch, "Notch Filter")
    again = [notch.get_by_label(f"{axis} of point {row}").input_value() for row in (1, 2) for axis in "uv"]
    ok("C3 เปิดเฉลยใหม่แล้วจุดยังอยู่", again == ["40", "-25", "-10", "5"], str(again))
    ok("C3 no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs[:3]))

    # C4: Fourier Combine สองช่อง: ลากเส้นเข้าแต่ละช่อง ส่งตามช่อง และบอกเมื่อภาพถูกปรับขนาด
    pg, errs, combine, posted = frequency_lab("fourier-combine", "Fourier Combine", "combine", {"resized_from": [100, 50]}, sources=(("a", "none"), ("b", "none")))
    pg.get_by_role("button", name="Open all").click(); pg.wait_for_timeout(200)
    ok("C4 คลังมีโหนด Fourier Combine", pg.locator('[aria-label="เพิ่ม Fourier Combine ลง canvas"]').count() == 1)
    text = combine.inner_text()
    ok("C4 สองช่องมีป้าย และไม่มีปุ่มตั้งค่า", "Input 1: Magnitude" in text and "Input 2: Phase" in text and combine.locator('.react-flow__handle.target').count() == 2 and combine.get_by_role("button", name="Open Fourier Combine settings").count() == 0, text)
    def wire(source, handle):
        start = pg.locator(f'.react-flow__node[data-id="{source}"] .react-flow__handle.source').bounding_box()
        end = combine.locator(f'.react-flow__handle[data-handleid="{handle}"]').bounding_box()
        pg.mouse.move(start["x"] + start["width"] / 2, start["y"] + start["height"] / 2); pg.mouse.down()
        pg.mouse.move(end["x"] + end["width"] / 2, end["y"] + end["height"] / 2, steps=12); pg.mouse.up(); pg.wait_for_timeout(300)
    wire("b", "input2")
    press_run(pg, combine)
    ok("C4 ต่อช่องเดียวแล้วรันได้ข้อความบอก ไม่ส่ง request", posted == [] and "Requires 2 inputs (Magnitude & Phase)" in pg.locator("body").inner_text(), str(posted))
    wire("a", "input1")
    press_run(pg, combine)
    ok("C4 ส่งภาพตามช่อง ไม่ใช่ลำดับเส้น", posted == [{"magnitude_path": "/static/uploads/a.png", "phase_path": "/static/uploads/b.png"}], str(posted))
    ok("C4 โหนดบอกว่าภาพที่สองถูกปรับขนาด", "Input 2 was resized from 100 x 50 to 200 x 100" in combine.inner_text(), combine.inner_text())
    ok("C4 no errors", not [e for e in errs if "Failed to load resource" not in e and "Requires 2 inputs" not in e], str(errs[:3]))

    # C5: Gaussian Convolution
    pg, errs, conv, posted = frequency_lab("gaussian-convolution", "Gaussian Convolution", "convolve")
    pg.get_by_role("button", name="Open all").click(); pg.wait_for_timeout(200)
    ok("C5 คลังมีโหนด Gaussian Convolution", pg.locator('[aria-label="เพิ่ม Gaussian Convolution ลง canvas"]').count() == 1)
    press_run(pg, conv)
    open_settings(pg, conv, "Gaussian Convolution")
    control(conv, "Sigma (pixels)").fill("4.5")
    save_settings(pg, conv)
    press_run(pg, conv)
    ok("C5 ส่งค่าเริ่มต้นแล้วค่าที่ตั้ง", without_image(posted) == [{"sigma": 2}, {"sigma": 4.5}], str(posted))
    kept = saved_params(pg)
    ok("C5 ค่า sigma ถูกเก็บในเฉลย", kept == {"sigma": 4.5}, str(kept))
    ok("C5 no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs[:3]))

    # run all ของลูกโซ่ Combine -> Filter -> Notch (โหนดในเฉลยเรียงสลับกับลำดับที่ต้องรัน)
    pg, errs = page_for(user("user", True))
    ran = []
    def answer_for(route, request):
        endpoint = request.url.rsplit("/", 1)[-1]
        ran.append((endpoint, {k: v.rsplit("/", 1)[-1] for k, v in request.post_data_json.items() if k.endswith("_path")}))
        route.fulfill(json={"tool": endpoint, "image_url": f"/static/{endpoint}.png", "width": 200, "height": 100, "json_url": "/static/out.json", "json_path": "out.json"})
    pg.route("**/static/**", lambda r, q: r.fulfill(body=spectrum_png, content_type="image/png"))
    pg.route("**/api/frequency/*", answer_for)
    def chain_node(nid, kind, x, payload):
        return {"id": nid, "type": kind, "position": {"x": x, "y": 0}, "data": {"label": kind, "payload": payload}}
    chain = {"version": 1, "nodes": [
        chain_node("n", "notch-filter", 900, {"params": {"points": [[5, 0]], "r": 2}}),
        chain_node("f", "frequency-filter", 600, {}),
        chain_node("c", "fourier-combine", 300, {}),
        chain_node("i", "image-input", 0, {"name": "in.png", "url": "/static/uploads/in.png", "path": "/static/uploads/in.png", "width": 200, "height": 100}),
    ], "edges": [
        {"id": "fn", "source": "f", "target": "n"}, {"id": "cf", "source": "c", "target": "f"},
        {"id": "i1", "source": "i", "sourceHandle": "img", "target": "c", "targetHandle": "input1"},
        {"id": "i2", "source": "i", "sourceHandle": "img", "target": "c", "targetHandle": "input2"},
    ]}
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.evaluate("(wf) => { sessionStorage.setItem('answerWf', JSON.stringify(wf)); }", chain)
    pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first.click(); pg.wait_for_timeout(1500)
    pg.get_by_role("button", name="Start", exact=True).click(); pg.wait_for_timeout(3500)
    ok("C run all รัน Combine -> Filter -> Notch ตามลำดับ แต่ละโหนดรับภาพของโหนดก่อนหน้า", ran == [("combine", {"magnitude_path": "in.png", "phase_path": "in.png"}), ("filter", {"image_path": "combine.png"}), ("notch", {"image_path": "filter.png"})], str(ran))
    ok("C run all no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs[:3]))

    # C6: ปุ่ม Start ตามเส้น ไม่ใช่เลขของชนิดโหนด: Image Input -> Notch -> Filter -> Spectrum
    pg, errs = page_for(user("user", True))
    ran.clear()
    pg.route("**/static/**", lambda r, q: r.fulfill(body=spectrum_png, content_type="image/png"))
    pg.route("**/api/frequency/*", answer_for)
    chain = {"version": 1, "nodes": [
        chain_node("s", "fourier-spectrum", 900, {}),
        chain_node("f", "frequency-filter", 600, {}),
        chain_node("n", "notch-filter", 300, {"params": {"points": [[5, 0]], "r": 2}}),
        chain_node("i", "image-input", 0, {"name": "in.png", "url": "/static/uploads/in.png", "path": "/static/uploads/in.png", "width": 200, "height": 100}),
    ], "edges": [
        {"id": "in", "source": "i", "sourceHandle": "img", "target": "n"},
        {"id": "nf", "source": "n", "target": "f"}, {"id": "fs", "source": "f", "target": "s"},
    ]}
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    pg.evaluate("(wf) => { sessionStorage.setItem('answerWf', JSON.stringify(wf)); }", chain)
    pg.locator('[aria-label^="เฉลยใน Lab ของ"]').first.click(); pg.wait_for_timeout(1500)
    pg.get_by_role("button", name="Start", exact=True).click(); pg.wait_for_timeout(3500)
    ok("C6 Start รัน Notch -> Filter -> Spectrum ตามเส้น", ran == [("notch", {"image_path": "in.png"}), ("filter", {"image_path": "notch.png"}), ("spectrum", {"image_path": "filter.png"})], str(ran))
    lit = {nid: pg.locator(f'.react-flow__node[data-id="{nid}"] .bg-green-500').count() for nid in "infs"}
    text = pg.locator("body").inner_text()
    ok("C6 ทุกโหนดจบด้วย success และ pipeline จบ", lit == {"i": 1, "n": 1, "f": 1, "s": 1} and "Pipeline Finished" in text and text.count("✅ Completed") == 4, f"{lit} {text.count('✅ Completed')}")
    ok("C6 no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs[:3]))
    b.close()
print(f"{sum(res)}/{len(res)}")
