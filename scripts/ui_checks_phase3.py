"""Playwright checks for the post-checkpoint-3 fixes (R1-R3 + Minor), against a mocked API and a stand-in learningApi module.

Run with the frontend dev server on http://localhost:5173: .venv/bin/python scripts/ui_checks_phase3.py (kept for T23)."""
import json
from playwright.sync_api import sync_playwright
BASE="http://localhost:5173"
def user(role="user", teach=False):
    return {"id":4,"email":"u@example.com","display_name":"U","avatar_url":None,"role":role,"status":"active","banned_until":None,"can_teach":teach}
FAKE = """
const page = (items) => ({ items, next: null });
const course = (id, status, canManage = true) => ({ id, ownerId: '1', ownerName: 'T', code: 'IP101', title: 'Course ' + id, description: 'd', status, createdAt: '2026-11-01T00:00:00Z', updatedAt: '2026-11-01T00:00:00Z', lessonCount: 0, enrolledCount: 0, enrolled: false, canManage });
export async function listCourses() { return page([course('c1', 'published'), course('c2', 'retired')]); }
export async function listManagedCourses() { return page([course('c2', 'retired')]); }
export async function getCourse(id) {
  if (id === 'c2') return course('c2', 'retired');
  if (id === 'c3') return course('c3', 'published');
  if (id === 'c4') return course('c4', 'published', false);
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
  id, courseId, title, subtitle: '', position: 1, contentMd: '', minutes: 10, level: 'beginner', color: 'blue', activity: null,
  activitySummary: activityStore[id] ? { exists: true, version: activityStore[id].version, referenceStatus: activityStore[id].referenceStatus } : null,
});
export async function listLessons(courseId) {
  if (courseId === 'c3') return [lesson('l1', 'บทที่ 1'), lesson('l2', 'บทที่ 2')];
  if (courseId === 'c4') return [lesson('l5', 'บทที่ 5', 'c4')];
  return [];
}
export async function createLesson() { return null; }
export async function updateLesson() { return null; }
export async function deleteLesson() {}
export async function moveLesson() { return []; }
export async function listLessonAssets() { return []; }
export async function uploadLessonAsset() { return null; }
export async function addLessonLink() { return null; }
export async function deleteLessonAsset() {}
export class InvalidAnswerRefsError extends Error { constructor(m, refs) { super(m); this.invalidRefs = refs; } }
export class AnswerAccessError extends Error {}
export async function getAnswerTemplate() { return null; }
export async function saveAnswerTemplate() { return { template: { id: '1', name: 'เฉลย', workflow: { version: 1, nodes: [], edges: [] }, updatedAt: '2026-11-01T00:00:00Z', inUseVersion: null }, inUseVersion: null, submissionCount: 0 }; }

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
    nodeStates: {}, allowedNodeTypes: [], instructionsMd: '', hints: [],
    weights: { structure: 40, result: 60 }, tolerances: {},
    effectiveTolerances: Object.fromEntries(answerNodes.map((n) => [n.id, n.type === 'flannmatcher' ? 25 : 10])),
    scoreBands: null, maxScore: null, effectiveScoreBands: [[85, 10], [70, 8], [50, 5]], effectiveMaxScore: 10,
    timeoutMinutes: null, epochLimit: null, referenceStatus: 'pending', warnings: [],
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
export async function deleteLessonActivity(lessonId) {
  delete activityStore[lessonId];
  return { submissionCount: 0 };
}
export async function useAsLessonAnswer(lessonId, templateId) {
  const current = activityStore[lessonId] || { ...activityStore.l1, lessonId, version: 0 };
  const next = { ...current, version: current.version + 1, sourceTemplateId: templateId, answerCopiedAt: new Date().toISOString() };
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
export async function listSubmissions(scope) { return page([{ ...sub, learnerName: scope }]); }
export async function listReviews() { return page([{ submissionId: 's1', score: 70, rubric: [{ label: 'Server rubric', max: 70, score: 70 }], feedback: 'ok', at: '2026-11-01T00:00:00Z', reviewerId: '1', reviewerName: 'T' }]); }
export async function listGrades() { return page([]); }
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
    ok("R3 nav active only Submissions", active(pg)==["Submissions"], str(active(pg)))
    ok("Minor metric label used + fallback", "Accuracy" in pg.inner_text('main') and "ตัวชี้วัด 2" in pg.inner_text('main'))
    ok("Minor rubric from review", "Server rubric (เต็ม 70)" in pg.inner_text('main'))
    pg.goto(BASE+"/submissions?side=mine"); pg.wait_for_timeout(800)
    ok("R3 teacher ?side=mine = learner side", pg.locator('h1').first.inner_text()=="My Submissions" and pg.locator('.submission-card').count()==1, pg.locator('h1').first.inner_text())
    pg.get_by_role("button", name="Grades").click(); pg.wait_for_timeout(300)
    ok("R3 tab switch keeps side=mine", "side=mine" in pg.url and "tab=grades" in pg.url, pg.url)
    pg.goto(BASE+"/teach"); pg.wait_for_timeout(700)
    ok("Minor unknown course status no crash (teach)", "retired" in pg.inner_text('main'))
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
    ok("learner no errors", not errs, str(errs[:2]))

    # T3b-2: "เฉลยใน Lab" บน /teach/:id, แท็บโหมดเฉลยใน /lab, และป้ายเฉลยในหน้า Templates "ของฉัน"
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c3"); pg.wait_for_timeout(700)
    rows = pg.locator('.lesson-manage-row')
    answer_buttons = pg.locator('[aria-label^="เฉลยใน Lab ของ"]')
    ok("T3b-2 เฉลยใน Lab ครบทุกแถว", rows.count() == 2 and answer_buttons.count() == rows.count(), f"{rows.count()} rows, {answer_buttons.count()} buttons")
    answer_buttons.first.click(); pg.wait_for_timeout(500)
    ok("T3b-2 เฉลยใน Lab navigates to /lab", pg.url.rstrip('/').endswith('/lab'), pg.url)
    pg.wait_for_timeout(300)
    ok("T3b-2 เปิดแท็บเฉลย: บทที่ 1", pg.get_by_text("เฉลย: บทที่ 1").count() > 0)
    ok("T3b-2 แท็บเฉลยมีปุ่มเก็บเฉลย ไม่มีเก็บ Template", pg.locator('[aria-label="เก็บเฉลย"]').count() == 1 and pg.locator('[aria-label="เก็บ Template"]').count() == 0)
    pg.get_by_text("Workflow 1").click(); pg.wait_for_timeout(300)
    ok("T3b-2 แท็บปกติยังมีปุ่มเก็บ Template", pg.locator('[aria-label="เก็บ Template"]').count() == 1 and pg.locator('[aria-label="เก็บเฉลย"]').count() == 0)
    ok("T3b-2 Lab no errors", not errs, str(errs[:2]))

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
    pg.get_by_role("button", name="ของฉัน").click(); pg.wait_for_timeout(500)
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

    pg.get_by_text("Feature Extraction").click(); pg.wait_for_timeout(150)
    ok("T4 คำเตือนคลังขึ้นเมื่อไม่ติ๊ก Matching", "เพิ่มโหนด FLANN Matcher ไม่ได้" in pg.inner_text('main'))
    pg.get_by_text("Matching", exact=True).click(); pg.wait_for_timeout(150)
    ok("T4 คำเตือนคลังหายเมื่อติ๊กครบ", "เพิ่มโหนด FLANN Matcher ไม่ได้" not in pg.inner_text('main'))

    structure_input = pg.locator('label:has-text("โครงสร้าง") input')
    structure_input.fill("50"); pg.wait_for_timeout(150)
    ok("T4 น้ำหนักไม่ครบ 100 ปิดปุ่มบันทึก", pg.get_by_role("button", name="บันทึก").is_disabled())
    structure_input.fill("40"); pg.wait_for_timeout(150)
    ok("T4 น้ำหนักครบ 100 เปิดปุ่มบันทึกอีกครั้ง", not pg.get_by_role("button", name="บันทึก").is_disabled())
    ok("T4 designer no errors", not errs, str(errs[:2]))

    # PUT ส่งเฉพาะ field ที่เปลี่ยน: เริ่มหน้าใหม่ (activityStore สดใหม่) แล้วแก้แค่น้ำหนัก
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    pg.locator('label:has-text("โครงสร้าง") input').fill("30"); pg.wait_for_timeout(50)
    pg.locator('label:has-text("ผลลัพธ์") input').fill("70"); pg.wait_for_timeout(150)
    pg.get_by_role("button", name="บันทึก").click(); pg.wait_for_timeout(300)
    sent = pg.evaluate("window.__lastPutChanges")
    ok("T4 PUT ส่งเฉพาะ field ที่เปลี่ยน (weights เท่านั้น)", sent is not None and list(sent.keys()) == ["weights"], str(sent))
    ok("T4 PUT send no errors", not errs, str(errs[:2]))

    # ถามก่อนออกจากหน้าเมื่อยังไม่บันทึก
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c3/lessons/l1/lab"); pg.wait_for_timeout(700)
    dialogs = []
    pg.on("dialog", lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
    pg.locator(".answer-preview-node").first.click(); pg.wait_for_timeout(150)
    pg.get_by_text("กลับหน้าคอร์ส").click(); pg.wait_for_timeout(300)
    ok("T4 ถามก่อนออกจากหน้าที่ยังไม่บันทึก", len(dialogs) == 1 and "ทิ้งการแก้ไข" in dialogs[0], str(dialogs))
    ok("T4 unsaved-changes guard no errors", not errs, str(errs[:2]))

    # ผู้ที่ไม่ใช่ผู้จัดการคอร์สเห็น Empty "ไม่มีสิทธิ์"
    pg, errs = page_for(user("user", True))
    pg.goto(BASE+"/teach/c4/lessons/l5/lab"); pg.wait_for_timeout(700)
    ok("T4 ผู้ที่ไม่ใช่ผู้จัดการเห็น Empty ไม่มีสิทธิ์", "ไม่มีสิทธิ์" in pg.inner_text('main'))
    ok("T4 non-manager no errors", not errs, str(errs[:2]))

    b.close()
print(f"{sum(res)}/{len(res)}")
