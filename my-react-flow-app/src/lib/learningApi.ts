// learningApi.ts (T18): แหล่งข้อมูลเดียวของคอร์ส บทเรียน งานที่ส่ง คะแนน ประกาศ และการแจ้งเตือน
// ทุกหน้าและ Header ต้องอ่านข้อมูลกลุ่มนี้ผ่านไฟล์นี้เท่านั้น ห้ามใส่ข้อมูลตัวอย่างจาก mockup ที่อื่น
// คอร์สและบทเรียนเรียก server จริงแล้ว ส่วนที่เหลือ (งานที่ส่ง คะแนน ฯลฯ) ยังคืนรายการว่าง (list) หรือ null (ค้นทีละรายการ)
// ระบบคอร์สรอบหน้าให้เปลี่ยนเฉพาะ "ตัวฟังก์ชัน" เป็นการเรียก apiFetch ไป /api/... โดยคง signature และ type เดิม
// (เพิ่มได้แต่ field แบบ optional ห้ามเปลี่ยนหรือลบ field ที่มีอยู่) หน้าจอจึงไม่ต้องแก้
// ความล้มเหลวของ server ให้ throw Error ที่มีข้อความภาษาไทย เหมือน meApi.ts / templateApi.ts
// รายการทุกชนิด (ยกเว้นบทเรียนของคอร์สเดียว) คืน ListPage { items, next } และรับ PageQuery เพื่อแบ่งหน้า
// ค้นทีละรายการ: null = ไม่พบหรือมองไม่เห็น (เหมือนนโยบาย 404 ของ template) ; ไม่มีสิทธิ์อ่านเนื้อหาแต่เห็นว่ามีอยู่ = locked
import type {
  Announcement,
  Course,
  CourseEnrollment,
  CourseStatus,
  GradeRow,
  LearningScope,
  Lesson,
  LessonActivityDetail,
  ReferenceOutputName,
  LessonDraft,
  LessonLearnerActivity,
  LessonSubmission,
  LessonSubmissionList,
  ManagedSubmission,
  MySubmissions,
  SubmissionCriterionResult,
  Criterion,
  LearnerCriterion,
  NextHint,
  LessonActivityChanges,
  LessonActivitySummary,
  AnswerHistory,
  LessonAsset,
  LessonLookup,
  LessonPreview,
  ListPage,
  NodeState,
  PageQuery,
  PlatformNotification,
  Review,
  ScoreBand,
  Submission,
  SubmissionSummary,
} from '../platform/types';
import type { WorkflowDocument } from './templateApi';
import { apiFetch } from './http';

// รูปแบบคอร์สที่ server ส่งมา (CoursePublic ใน server/schemas.py)
type RawCourse = {
  id: number;
  owner_id: number;
  owner_name: string;
  code: string;
  title: string;
  description: string;
  status: Course['status'];
  created_at: string;
  updated_at: string;
  lesson_count: number;
  enrolled_count: number;
  enrolled: boolean;
  can_manage: boolean;
  publish_blockers: string[] | null;
};

type CourseFields = { code?: string; title: string; description: string };

function toCourse(raw: RawCourse): Course {
  return {
    id: String(raw.id),
    ownerId: String(raw.owner_id),
    ownerName: raw.owner_name,
    code: raw.code,
    title: raw.title,
    description: raw.description,
    status: raw.status,
    createdAt: raw.created_at,
    updatedAt: raw.updated_at,
    lessonCount: raw.lesson_count,
    enrolledCount: raw.enrolled_count,
    enrolled: raw.enrolled,
    canManage: raw.can_manage,
    ...(raw.publish_blockers ? { publishBlockers: raw.publish_blockers } : {}),
  };
}

const COURSE_ERRORS: Record<number, string> = {
  403: 'ไม่มีสิทธิ์จัดการคอร์สนี้',
  404: 'ไม่พบคอร์สหรือบทเรียน',
  409: 'รหัสคอร์สนี้ถูกใช้แล้ว',
  422: 'ข้อมูลคอร์สไม่ถูกต้อง',
};
const COURSE_ERROR_OTHER = 'บันทึกไม่สำเร็จ ลองใหม่อีกครั้ง';
const LESSON_ERRORS: Record<number, string> = { ...COURSE_ERRORS, 422: 'ข้อมูลบทเรียนไม่ถูกต้อง' };

// เครือข่ายล้ม (fetch reject) ต้องได้ข้อความไทยเหมือนกัน
async function courseFetch(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await apiFetch(path, init);
  } catch {
    throw new Error(COURSE_ERROR_OTHER);
  }
}

function checkResponse(response: Response, errors: Record<number, string>): void {
  if (!response.ok) throw new Error(errors[response.status] ?? COURSE_ERROR_OTHER);
}

async function readCourseJson<T>(response: Response, errors = COURSE_ERRORS): Promise<T> {
  checkResponse(response, errors);
  return (await response.json()) as T;
}

async function coursePage(path: string, query?: PageQuery): Promise<ListPage<Course>> {
  const search = query?.limit ? `?limit=${query.limit}` : '';
  const page = await readCourseJson<ListPage<RawCourse>>(await courseFetch(`${path}${search}`));
  return { items: page.items.map(toCourse), next: page.next };
}

async function sendCourse(path: string, method: 'POST' | 'PATCH', fields: Partial<CourseFields>): Promise<Course> {
  const response = await courseFetch(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(fields),
  });
  return toCourse(await readCourseJson<RawCourse>(response));
}

// รูปแบบบทเรียนที่ server ส่งมา (LessonPublic / LessonLookupPublic ใน server/schemas.py)
type RawLessonPreview = { id: number; course_id: number; title: string; subtitle: string };
type RawLesson = RawLessonPreview & {
  position: number;
  content_md: string;
  content_html: string;
  minutes: number;
  level: Lesson['level'];
  color: Lesson['color'];
  activity: { exists: true; version: number; reference_status: LessonActivitySummary['referenceStatus'] } | null;
};
type RawLessonLookup = { locked: false; lesson: RawLesson } | { locked: true; lesson: RawLessonPreview };

type LessonFields = Partial<Pick<Lesson, 'title' | 'subtitle' | 'contentMd' | 'contentHtml' | 'minutes' | 'level'>>;

function toLessonPreview(raw: RawLessonPreview): LessonPreview {
  return { id: String(raw.id), courseId: String(raw.course_id), title: raw.title, subtitle: raw.subtitle };
}

function toLesson(raw: RawLesson): Lesson {
  return {
    ...toLessonPreview(raw),
    position: raw.position,
    contentMd: raw.content_md,
    contentHtml: raw.content_html ?? '',
    minutes: raw.minutes,
    level: raw.level,
    color: raw.color,
    // activity (โจทย์เต็ม) จะมาจาก GET /api/lessons/{id}/activity ในหน้า Lab ของบท (T6) ; ที่นี่มีแค่สรุป
    activity: null,
    activitySummary: raw.activity && {
      exists: true,
      version: raw.activity.version,
      referenceStatus: raw.activity.reference_status,
    },
  };
}

function toLessonLookup(raw: RawLessonLookup): LessonLookup {
  return raw.locked
    ? { locked: true, lesson: toLessonPreview(raw.lesson) }
    : { locked: false, lesson: toLesson(raw.lesson) };
}

const lessonPath = (lessonId: string) => `/api/lessons/${encodeURIComponent(lessonId)}`;

// รายการที่แบ่งหน้า: ตอนนี้คืนหน้าเดียวที่ว่าง (next = null)
function emptyPage<T>(query?: PageQuery): ListPage<T> {
  void query;
  return { items: [], next: null };
}

// คอร์สที่เผยแพร่แล้ว (และ archived ที่ผู้เปิดลงทะเบียนไว้) สำหรับ /courses
export async function listCourses(query?: PageQuery): Promise<ListPage<Course>> {
  return coursePage('/api/courses', query);
}

// คอร์สที่ผู้เปิดจัดการได้ สำหรับ /teach (ผู้ดูแลได้ทุกคอร์ส) ไม่พบคืน []
export async function listManagedCourses(query?: PageQuery): Promise<ListPage<Course>> {
  return coursePage('/api/courses/managed', query);
}

// null = ไม่พบ หรือมองไม่เห็น (เช่น draft ของคนอื่น) เหมือน 404 ของ template
export async function getCourse(courseId: string): Promise<Course | null> {
  const response = await courseFetch(`/api/courses/${encodeURIComponent(courseId)}`);
  if (response.status === 404) return null;
  return toCourse(await readCourseJson<RawCourse>(response));
}

// สร้างเป็น Draft เสมอ ; code ว่าง = ให้ server ตั้งให้
export async function createCourse(fields: CourseFields): Promise<Course> {
  return sendCourse('/api/courses', 'POST', fields);
}

export async function updateCourse(courseId: string, fields: Partial<CourseFields>): Promise<Course> {
  return sendCourse(`/api/courses/${encodeURIComponent(courseId)}`, 'PATCH', fields);
}

export async function setCourseStatus(courseId: string, status: CourseStatus): Promise<Course> {
  const response = await courseFetch(`/api/courses/${encodeURIComponent(courseId)}/status`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status }),
  });
  // 409 ของ endpoint นี้ไม่ใช่รหัสซ้ำ: อ่านเหตุจาก body ก่อนใช้ตารางข้อความ
  if (response.status === 409) {
    const body = await response.clone().json().catch(() => null);
    if (body?.detail?.code === 'publish_blocked') {
      throw new Error(`เผยแพร่ไม่ได้: ${body.detail.blockers.join(' · ')}`);
    }
    throw new Error(COURSE_ERROR_OTHER);
  }
  return toCourse(await readCourseJson<RawCourse>(response));
}

// 409 ของการลงทะเบียนบอกเหตุเป็น code ใน body ไม่ใช่รหัสคอร์สซ้ำ
const ENROLL_CONFLICTS: Record<string, string> = {
  manager_cannot_enroll: 'ผู้สอนของคอร์สลงทะเบียนเรียนไม่ได้',
  course_closed: 'คอร์สนี้ปิดรับลงทะเบียนแล้ว',
};

async function postEnrollment(courseId: string, action: 'enroll' | 'unenroll'): Promise<Response> {
  const response = await courseFetch(`/api/courses/${encodeURIComponent(courseId)}/${action}`, { method: 'POST' });
  if (response.status === 409) {
    const body = await response.clone().json().catch(() => null);
    throw new Error(ENROLL_CONFLICTS[body?.detail?.code] ?? COURSE_ERROR_OTHER);
  }
  return response;
}

export async function enrollCourse(courseId: string): Promise<Course> {
  return toCourse(await readCourseJson<RawCourse>(await postEnrollment(courseId, 'enroll')));
}

// null = ยกเลิกแล้วมองไม่เห็นคอร์สอีก (draft หรือ archived: server ตอบ 204)
export async function unenrollCourse(courseId: string): Promise<Course | null> {
  const response = await postEnrollment(courseId, 'unenroll');
  if (response.status === 204) return null;
  return toCourse(await readCourseJson<RawCourse>(response));
}

type RawEnrollment = { user_id: number; name: string; email: string; enrolled_at: string };

export async function listEnrollments(courseId: string): Promise<CourseEnrollment[]> {
  const response = await courseFetch(`/api/courses/${encodeURIComponent(courseId)}/enrollments`);
  return (await readCourseJson<RawEnrollment[]>(response)).map((raw) => ({
    userId: String(raw.user_id),
    name: raw.name,
    email: raw.email,
    enrolledAt: raw.enrolled_at,
  }));
}

// เหตุที่ลบไม่ได้ (409) หรือยังขาดเหตุผล (422) มาเป็น code ใน body
const DELETE_REFUSALS: Record<string, string> = {
  delete_not_draft: 'ลบได้เฉพาะคอร์สที่เป็น Draft',
  delete_has_learners: 'คอร์สนี้มีผู้ลงทะเบียนแล้ว ลบไม่ได้',
  reason_required: 'กรุณาระบุเหตุผลการลบ',
};

export async function deleteCourse(courseId: string, reason?: string): Promise<void> {
  const response = await courseFetch(`/api/courses/${encodeURIComponent(courseId)}`, {
    method: 'DELETE',
    ...(reason ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ reason }) } : {}),
  });
  if (response.status === 409 || response.status === 422) {
    const body = await response.clone().json().catch(() => null);
    const message = DELETE_REFUSALS[body?.detail?.code];
    if (message) throw new Error(message);
    // 409 ที่ไม่รู้จักต้องไม่กลายเป็นข้อความ "รหัสซ้ำ"
    if (response.status === 409) throw new Error(COURSE_ERROR_OTHER);
  }
  checkResponse(response, COURSE_ERRORS);
}

// บทเรียนของคอร์ส เรียงตาม position
export async function listLessons(courseId: string): Promise<Lesson[]> {
  const response = await courseFetch(`/api/courses/${encodeURIComponent(courseId)}/lessons`);
  if (response.status === 404) return [];
  return (await readCourseJson<RawLesson[]>(response, LESSON_ERRORS)).map(toLesson);
}

// null = ไม่พบ ; { locked: true } = มีอยู่แต่ผู้เปิดยังไม่ได้ลงทะเบียน (เห็นแค่ชื่อและคำโปรย)
export async function getLesson(lessonId: string): Promise<LessonLookup | null> {
  const response = await courseFetch(lessonPath(lessonId));
  if (response.status === 404) return null;
  return toLessonLookup(await readCourseJson<RawLessonLookup>(response, LESSON_ERRORS));
}

// ต่อท้ายคอร์ส server ตั้งชื่อ "บทเรียนที่ N" ให้
export async function createLesson(courseId: string): Promise<Lesson> {
  const response = await courseFetch(`/api/courses/${encodeURIComponent(courseId)}/lessons`, { method: 'POST' });
  return toLesson(await readCourseJson<RawLesson>(response, LESSON_ERRORS));
}

export async function updateLesson(lessonId: string, fields: LessonFields): Promise<Lesson> {
  const { contentMd, contentHtml, ...rest } = fields;
  const response = await courseFetch(lessonPath(lessonId), {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...rest, content_md: contentMd, content_html: contentHtml }),
  });
  return toLesson(await readCourseJson<RawLesson>(response, LESSON_ERRORS));
}

export async function deleteLesson(lessonId: string): Promise<void> {
  checkResponse(await courseFetch(lessonPath(lessonId), { method: 'DELETE' }), LESSON_ERRORS);
}

// คืนบทเรียนทั้งคอร์สตามลำดับใหม่ (ย้ายที่ขอบ = ลำดับเดิม)
export async function moveLesson(lessonId: string, direction: -1 | 1): Promise<Lesson[]> {
  const response = await courseFetch(`${lessonPath(lessonId)}/move`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ direction }),
  });
  return (await readCourseJson<RawLesson[]>(response, LESSON_ERRORS)).map(toLesson);
}

// ---- ไฟล์ของบท (LessonAssetPublic ใน server/schemas.py) ----
type RawLessonAsset = {
  id: number;
  kind: LessonAsset['kind'];
  name: string;
  size: number | null;
  content_type: string | null;
  url: string | null;
  file_url: string | null;
  source: LessonAsset['source'];
  answer_version?: number | null;
  used_in_answer?: boolean;
  hidden_from_learners: boolean;
  created_at: string;
};

function toLessonAsset(raw: RawLessonAsset): LessonAsset {
  return {
    id: String(raw.id),
    kind: raw.kind,
    name: raw.name,
    size: raw.size,
    contentType: raw.content_type,
    url: raw.url,
    fileUrl: raw.file_url,
    source: raw.source,
    answerVersion: raw.answer_version,
    usedInAnswer: raw.used_in_answer,
    hiddenFromLearners: raw.hidden_from_learners,
    createdAt: raw.created_at,
  };
}

const ASSET_ERRORS: Record<number, string> = {
  ...COURSE_ERRORS,
  413: 'ไฟล์ใหญ่เกินกำหนด ดูขนาดสูงสุดที่ใต้ปุ่มอัปโหลดหรือถาม admin',
  422: 'ไฟล์นี้ใช้ไม่ได้ รองรับภาพ jpg/png/webp, PDF, docx, pptx และ dataset zip',
};
const LINK_ERRORS: Record<number, string> = {
  ...COURSE_ERRORS,
  422: 'ลิงก์ไม่ถูกต้อง ต้องมีชื่อ และ URL ที่ขึ้นต้นด้วย http:// หรือ https://',
};

const assetsPath = (lessonId: string) => `${lessonPath(lessonId)}/assets`;

export async function listLessonAssets(lessonId: string): Promise<LessonAsset[]> {
  const response = await courseFetch(assetsPath(lessonId));
  if (response.status === 404) return [];
  return (await readCourseJson<RawLessonAsset[]>(response, ASSET_ERRORS)).map(toLessonAsset);
}

export async function uploadLessonAsset(lessonId: string, file: File, options?: { hidden?: boolean }): Promise<LessonAsset> {
  const body = new FormData();
  body.append('file', file);
  if (options?.hidden) body.append('hidden_from_learners', 'true');
  // ไม่ตั้ง Content-Type เอง: เบราว์เซอร์ต้องใส่ boundary ของ multipart
  const response = await courseFetch(assetsPath(lessonId), { method: 'POST', body });
  if (response.status === 422) {
    // server บอกเหตุเป็นภาษาไทย (เช่น ไฟล์ model) ; detail แบบอื่นใช้ข้อความกลาง
    const detail = (await response.clone().json().catch(() => null))?.detail;
    if (typeof detail === 'string' && /[ก-๛]/.test(detail)) throw new Error(detail);
  }
  return toLessonAsset(await readCourseJson<RawLessonAsset>(response, ASSET_ERRORS));
}

export async function addLessonLink(lessonId: string, link: { name: string; url: string }): Promise<LessonAsset> {
  const response = await courseFetch(`${assetsPath(lessonId)}/link`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(link),
  });
  return toLessonAsset(await readCourseJson<RawLessonAsset>(response, LINK_ERRORS));
}

// 409 = ไฟล์เป็นไฟล์เป้าหมายของเกณฑ์ จึงเปิดให้ผู้เรียนไม่ได้ (แสดงข้อความของ server)
export async function updateLessonAsset(assetId: string, hiddenFromLearners: boolean): Promise<LessonAsset> {
  const response = await courseFetch(`/api/lesson-assets/${encodeURIComponent(assetId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ hidden_from_learners: hiddenFromLearners }),
  });
  if (response.status === 409) {
    const detail = (await response.clone().json().catch(() => null))?.detail;
    if (typeof detail === 'string') throw new Error(detail);
  }
  return toLessonAsset(await readCourseJson<RawLessonAsset>(response, ASSET_ERRORS));
}

export async function deleteLessonAsset(assetId: string): Promise<void> {
  checkResponse(
    await courseFetch(`/api/lesson-assets/${encodeURIComponent(assetId)}`, { method: 'DELETE' }),
    ASSET_ERRORS,
  );
}

// ---- ประวัติเฉลย (AnswerHistoryView ใน server/schemas.py) ----
export async function getAnswerHistory(lessonId: string): Promise<AnswerHistory | null> {
  const response = await courseFetch(`${lessonPath(lessonId)}/activity/answer-versions`);
  if (response.status === 404) return null;
  const raw = await readCourseJson<{
    current_asset_ids: number[];
    versions: { version: number; created_at: string; asset_ids: number[]; same_as_current: boolean }[];
  }>(response, COURSE_ERRORS);
  return {
    currentAssetIds: raw.current_asset_ids.map(String),
    versions: raw.versions.map((item) => ({
      version: item.version,
      createdAt: item.created_at,
      assetIds: item.asset_ids.map(String),
      sameAsCurrent: item.same_as_current,
    })),
  };
}

// ย้อนไปใช้เฉลยรุ่นเก่า (นับเป็นรุ่นใหม่) ; 409/422 แสดงข้อความของ server เช่น ชื่อไฟล์ที่ถูกลบ
export async function restoreAnswerVersion(lessonId: string, version: number): Promise<void> {
  const response = await courseFetch(`${lessonPath(lessonId)}/activity/answer-versions/${version}/restore`, { method: 'POST' });
  if (response.status === 409 || response.status === 422) {
    const detail = (await response.clone().json().catch(() => null))?.detail;
    const message = detail?.message ?? detail;
    if (typeof message === 'string') throw new Error(message);
  }
  checkResponse(response, COURSE_ERRORS);
}

// ---- เฉลยของบท (AnswerTemplateView / AnswerTemplateSaveResult ใน server/schemas.py, T3b-2) ----
export type AnswerTemplateDetail = {
  id: string;
  name: string;
  workflow: WorkflowDocument;
  updatedAt: string;
  inUseVersion: number | null;
};

type RawAnswerTemplate = {
  id: number;
  name: string;
  workflow: WorkflowDocument;
  updated_at: string;
  in_use_version: number | null;
};

function toAnswerTemplate(raw: RawAnswerTemplate): AnswerTemplateDetail {
  return {
    id: String(raw.id),
    name: raw.name,
    workflow: raw.workflow,
    updatedAt: raw.updated_at,
    inUseVersion: raw.in_use_version,
  };
}

// ไฟล์ input ของโหนดใดชี้ไฟล์ของบทอื่น (server ตอบ 422 พร้อม invalid_refs เมื่อบันทึกเฉลย)
export class InvalidAnswerRefsError extends Error {
  invalidRefs: Array<{ node_id: string; key: string }>;
  constructor(message: string, invalidRefs: Array<{ node_id: string; key: string }>) {
    super(message);
    this.invalidRefs = invalidRefs;
  }
}

// สิทธิ์แก้เฉลยของบทนี้หายไปแล้ว (ไม่ได้เป็นผู้จัดการคอร์สนี้อีก หรือบท/คอร์สถูกลบ)
export class AnswerAccessError extends Error {}

const answerTemplatePath = (lessonId: string) => `${lessonPath(lessonId)}/answer-template`;

// null = บทนี้ยังไม่มีเฉลย (404)
export async function getAnswerTemplate(lessonId: string): Promise<AnswerTemplateDetail | null> {
  const response = await courseFetch(answerTemplatePath(lessonId));
  if (response.status === 404) return null;
  if (response.status === 403) throw new AnswerAccessError('คุณไม่มีสิทธิ์แก้เฉลยของบทนี้แล้ว');
  checkResponse(response, COURSE_ERRORS);
  return toAnswerTemplate(await response.json());
}

export async function saveAnswerTemplate(
  lessonId: string,
  fields: { name?: string; workflow: WorkflowDocument },
): Promise<{ template: AnswerTemplateDetail; inUseVersion: number | null; submissionCount: number }> {
  const response = await courseFetch(answerTemplatePath(lessonId), {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...(fields.name ? { name: fields.name } : {}), workflow: fields.workflow }),
  });
  if (response.status === 422) {
    const detail = (await response.clone().json().catch(() => null))?.detail;
    if (detail && Array.isArray(detail.invalid_refs)) {
      throw new InvalidAnswerRefsError(
        typeof detail.message === 'string' ? detail.message : 'ใช้ได้เฉพาะไฟล์ของบทนี้เท่านั้น',
        detail.invalid_refs,
      );
    }
    throw new Error(typeof detail?.message === 'string' ? detail.message : 'บันทึกเฉลยไม่สำเร็จ');
  }
  if (response.status === 403 || response.status === 404) {
    throw new AnswerAccessError('คุณไม่มีสิทธิ์แก้เฉลยของบทนี้แล้ว');
  }
  checkResponse(response, COURSE_ERRORS);
  const raw = await response.json();
  return {
    template: toAnswerTemplate(raw.template),
    inUseVersion: raw.in_use_version,
    submissionCount: raw.submission_count,
  };
}

// ---- หน้าออกแบบ Lab ของบท (ActivityManagerView ใน server/schemas.py, T4) ----
type RawActivityManagerView = {
  role: 'manager' | 'learner';
  lesson_id: number;
  version: number;
  source_template_id: number | null;
  answer_copied_at: string | null;
  answer_workflow: WorkflowDocument;
  input_refs: Array<{ node_id: string; key: string; url: string | null }>;
  node_states: Record<string, NodeState>;
  allowed_node_types: string[];
  instructions_md: string;
  instructions_html: string;
  hints: string[];
  weights: { structure: number; result: number };
  tolerances: Record<string, number>;
  effective_tolerances: Record<string, number>;
  score_bands: ScoreBand[] | null;
  max_score: number | null;
  effective_score_bands: ScoreBand[];
  effective_max_score: number;
  timeout_minutes: number | null;
  epoch_limit: number | null;
  reference_status: LessonActivityDetail['referenceStatus'];
  reference_needed: boolean;
  reference_idle: boolean;
  reference_error: string | null;
  reference_outputs: { node_id: string; node_type: string; label: string; outputs: ReferenceOutputName[] }[];
  warnings: string[];
  criteria: RawCriterion[];
  node_order?: string[];
  percent_criteria?: boolean;
  percent_bands?: LessonActivityDetail['percentBands'];
  percent_groups?: LessonActivityDetail['percentGroups'];
  has_answer: boolean;
  created_at: string;
  updated_at: string;
};

type RawCriterion = {
  id: string;
  kind: Criterion['kind'];
  metric: Criterion['metric'];
  node_type: string | null;
  node_id?: string;
  source: Criterion['source'];
  target_asset_id: number | null;
  target_value: number | null;
  strictness: Criterion['strictness'];
  zero_at: number | null;
  full_at: number | null;
  full_pct?: number | null;
  zero_pct?: number | null;
  weight: number;
};

function toCriterion(raw: RawCriterion): Criterion {
  return {
    id: raw.id,
    kind: raw.kind,
    metric: raw.metric,
    nodeType: raw.node_type,
    ...(raw.node_id ? { nodeId: raw.node_id } : {}),
    source: raw.source,
    targetAssetId: raw.target_asset_id === null ? null : String(raw.target_asset_id),
    targetValue: raw.target_value,
    strictness: raw.strictness,
    zeroAt: raw.zero_at,
    fullAt: raw.full_at,
    ...(raw.full_pct != null ? { fullPct: raw.full_pct } : {}),
    ...(raw.zero_pct != null ? { zeroPct: raw.zero_pct } : {}),
    weight: raw.weight,
  };
}

function fromCriterion(item: Criterion): RawCriterion {
  return {
    id: item.id,
    kind: item.kind,
    metric: item.metric,
    node_type: item.nodeType,
    ...(item.nodeId ? { node_id: item.nodeId } : {}),
    source: item.source,
    target_asset_id: item.targetAssetId === null ? null : Number(item.targetAssetId),
    target_value: item.targetValue,
    strictness: item.strictness,
    zero_at: item.zeroAt,
    full_at: item.fullAt,
    ...(item.fullPct != null ? { full_pct: item.fullPct } : {}),
    ...(item.zeroPct != null ? { zero_pct: item.zeroPct } : {}),
    weight: item.weight,
  };
}

function toActivityDetail(raw: RawActivityManagerView): LessonActivityDetail {
  return {
    lessonId: String(raw.lesson_id),
    version: raw.version,
    sourceTemplateId: raw.source_template_id === null ? null : String(raw.source_template_id),
    answerCopiedAt: raw.answer_copied_at,
    answerWorkflow: raw.answer_workflow,
    inputRefs: raw.input_refs.map((ref) => ({ nodeId: ref.node_id, key: ref.key, url: ref.url })),
    nodeStates: raw.node_states,
    allowedNodeTypes: raw.allowed_node_types,
    instructionsMd: raw.instructions_md,
    instructionsHtml: raw.instructions_html ?? '',
    hints: raw.hints,
    weights: raw.weights,
    tolerances: raw.tolerances,
    effectiveTolerances: raw.effective_tolerances,
    scoreBands: raw.score_bands,
    maxScore: raw.max_score,
    effectiveScoreBands: raw.effective_score_bands,
    effectiveMaxScore: raw.effective_max_score,
    timeoutMinutes: raw.timeout_minutes,
    epochLimit: raw.epoch_limit,
    referenceStatus: raw.reference_status,
    referenceNeeded: raw.reference_needed,
    referenceIdle: raw.reference_idle,
    referenceError: raw.reference_error,
    referenceOutputs: (raw.reference_outputs ?? []).map((item) => ({
      nodeId: item.node_id, nodeType: item.node_type, label: item.label, outputs: item.outputs,
    })),
    warnings: raw.warnings,
    criteria: raw.criteria.map(toCriterion),
    nodeOrder: raw.node_order,
    percentCriteria: raw.percent_criteria,
    percentBands: raw.percent_bands,
    percentGroups: raw.percent_groups,
    hasAnswer: raw.has_answer,
    createdAt: raw.created_at,
    updatedAt: raw.updated_at,
  };
}

const NO_DESIGN_ACCESS = 'คุณไม่มีสิทธิ์ดูหน้าออกแบบ Lab ของบทนี้แล้ว';

// null = บทนี้ยังไม่มี Lab (404) ; ไม่ใช่ผู้จัดการ (เช่น เป็นผู้เรียน) ก็ throw เหมือนไม่มีสิทธิ์
export async function getLessonActivity(lessonId: string): Promise<LessonActivityDetail | null> {
  const response = await courseFetch(`${lessonPath(lessonId)}/activity`);
  if (response.status === 404) return null;
  if (response.status === 403) throw new AnswerAccessError(NO_DESIGN_ACCESS);
  checkResponse(response, COURSE_ERRORS);
  const raw = (await response.json()) as RawActivityManagerView;
  if (raw.role !== 'manager') throw new AnswerAccessError(NO_DESIGN_ACCESS);
  return toActivityDetail(raw);
}

export async function updateLessonActivity(
  lessonId: string,
  changes: LessonActivityChanges,
): Promise<LessonActivityDetail> {
  const body: Record<string, unknown> = {};
  if (changes.nodeStates !== undefined) body.node_states = changes.nodeStates;
  if (changes.allowedNodeTypes !== undefined) body.allowed_node_types = changes.allowedNodeTypes;
  if (changes.instructionsMd !== undefined) body.instructions_md = changes.instructionsMd;
  if (changes.instructionsHtml !== undefined) body.instructions_html = changes.instructionsHtml;
  if (changes.hints !== undefined) body.hints = changes.hints;
  if (changes.weights !== undefined) body.weights = changes.weights;
  if (changes.tolerances !== undefined) body.tolerances = changes.tolerances;
  if (changes.scoreBands !== undefined) body.score_bands = changes.scoreBands;
  if (changes.maxScore !== undefined) body.max_score = changes.maxScore;
  if (changes.timeoutMinutes !== undefined) body.timeout_minutes = changes.timeoutMinutes;
  if (changes.criteria !== undefined) body.criteria = changes.criteria.map(fromCriterion);
  const response = await courseFetch(`${lessonPath(lessonId)}/activity`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (response.status === 422) {
    const detail = (await response.clone().json().catch(() => null))?.detail;
    const message = Array.isArray(detail)
      ? detail.map((item: { loc?: unknown[]; msg?: string }) => `${item.loc?.at(-1) ?? 'input'}: ${item.msg}`).join('; ')
      : (detail?.message ?? detail);
    throw new Error(typeof message === 'string' && message ? message : 'บันทึกไม่สำเร็จ');
  }
  if (response.status === 403 || response.status === 404) throw new AnswerAccessError(NO_DESIGN_ACCESS);
  checkResponse(response, COURSE_ERRORS);
  return toActivityDetail(await response.json());
}

// Lab ที่ไม่มีเฉลย: ผู้เรียนเริ่มจากโหนด input ว่าง เกณฑ์เพิ่มภายหลังผ่าน PUT
export async function createLessonActivity(lessonId: string): Promise<LessonActivityDetail> {
  const response = await courseFetch(`${lessonPath(lessonId)}/activity`, { method: 'POST' });
  if (response.status === 403 || response.status === 404) throw new AnswerAccessError(NO_DESIGN_ACCESS);
  if (response.status === 409) throw new Error('บทนี้มี Lab อยู่แล้ว โหลดหน้าใหม่');
  checkResponse(response, COURSE_ERRORS);
  return toActivityDetail(await response.json());
}

export async function deleteLessonActivity(lessonId: string): Promise<{ submissionCount: number }> {
  const response = await courseFetch(`${lessonPath(lessonId)}/activity`, { method: 'DELETE' });
  if (response.status === 403 || response.status === 404) throw new AnswerAccessError(NO_DESIGN_ACCESS);
  checkResponse(response, COURSE_ERRORS);
  const raw = await response.json();
  return { submissionCount: raw.submission_count };
}

// ตั้ง Template เฉลยของบทนี้เป็นเฉลยที่ใช้งานอยู่ (PUT ข้างบนบันทึก Template ไว้เฉยๆ ยังไม่ใช้)
export async function useAsLessonAnswer(lessonId: string, templateId: string): Promise<LessonActivityDetail> {
  const response = await courseFetch(`${lessonPath(lessonId)}/activity/answer`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ template_id: Number(templateId) }),
  });
  if (response.status === 403 || response.status === 404) {
    throw new AnswerAccessError('คุณไม่มีสิทธิ์แก้เฉลยของบทนี้แล้ว');
  }
  if (response.status === 422) {
    const detail = (await response.clone().json().catch(() => null))?.detail;
    throw new Error(typeof detail?.message === 'string' ? detail.message : 'ใช้เป็นเฉลยไม่สำเร็จ');
  }
  checkResponse(response, COURSE_ERRORS);
  return toActivityDetail(await response.json());
}

// สั่งรันเฉลย (server ไม่รันซ้ำถ้าอยู่ในคิวหรือมีผลของเฉลยนี้แล้ว)
export async function runReference(lessonId: string, { force = false } = {}): Promise<LessonActivityDetail> {
  const query = force ? '?force=true' : '';
  const response = await courseFetch(`${lessonPath(lessonId)}/activity/reference/run${query}`, { method: 'POST' });
  if (response.status === 403 || response.status === 404) throw new AnswerAccessError(NO_DESIGN_ACCESS);
  checkResponse(response, COURSE_ERRORS);
  return toActivityDetail(await response.json());
}

// คัดลอกภาพหรือ model จากผลรันเฉลยเป็นไฟล์ของบท (ผู้เรียนเปิดได้)
export async function keepReferenceFile(lessonId: string, nodeId: string, output: ReferenceOutputName): Promise<void> {
  const response = await courseFetch(`${lessonPath(lessonId)}/activity/reference/files`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ node_id: nodeId, output }),
  });
  if (response.status === 403) throw new AnswerAccessError(NO_DESIGN_ACCESS);
  if (response.status === 404 || response.status === 409 || response.status === 422) {
    const detail = (await response.clone().json().catch(() => null))?.detail;
    throw new Error(typeof detail === 'string' ? detail : 'เก็บเป็นไฟล์ของบทไม่สำเร็จ');
  }
  checkResponse(response, COURSE_ERRORS);
}

// ---- Lab ของบท ฝั่งผู้เรียน (T6): learner view, draft และคำใบ้ ----
// ผู้จัดการได้ manager view จาก GET activity: ฟังก์ชันของผู้เรียนต้องไม่ใช้มัน (หน้าออกแบบพรีวิวแทน)
export class ManagerViewError extends Error {}

export async function getLessonLearnerActivity(lessonId: string): Promise<LessonLearnerActivity> {
  const response = await courseFetch(`${lessonPath(lessonId)}/activity`);
  if (response.status === 403 || response.status === 404) throw new AnswerAccessError('บทนี้ยังไม่มี Lab หรือคุณไม่ได้ลงทะเบียนคอร์สนี้');
  checkResponse(response, COURSE_ERRORS);
  const raw = await response.json();
  if (raw.role !== 'learner') throw new ManagerViewError('ผู้จัดการคอร์สไม่ใช่ผู้เรียน');
  return {
    lessonId: String(raw.lesson_id),
    version: raw.version,
    instructionsMd: raw.instructions_md,
    instructionsHtml: raw.instructions_html ?? '',
    hintCount: raw.hint_count,
    allowedNodeTypes: raw.allowed_node_types,
    starterWorkflow: raw.starter_workflow,
    epochLimit: raw.epoch_limit,
    maxScore: raw.max_score,
    scoreBands: raw.score_bands,
    // เลือกทีละช่อง: ต่อให้ server ส่งเกินมา หน้าของผู้เรียนก็ไม่เก็บ
    criteria: ((raw.criteria ?? []) as Array<LearnerCriterion & { node_type: string | null }>)
      .map(({ id, kind, metric, weight, node_type }) => ({ id, kind, metric, weight, nodeType: node_type })),
  };
}

// 422 (ไม่ผ่านการตรวจ) และ 413 (ใหญ่เกิน 1 MB) ของ PUT draft ส่งต่อพร้อมรายละเอียดให้ผู้เรียกตั้งโหนดเป็น fault
export class DraftRejectedError extends Error {
  status: number;
  nodeIds: string[];
  invalidRefs: Array<{ node_id: string; key: string }>;
  constructor(message: string, status: number, nodeIds: string[], invalidRefs: Array<{ node_id: string; key: string }>) {
    super(message);
    this.status = status;
    this.nodeIds = nodeIds;
    this.invalidRefs = invalidRefs;
  }
}

function toLessonDraft(raw: Record<string, any>): LessonDraft {
  return {
    workflow: raw.workflow,
    hintsOpened: raw.hints_opened,
    openedHints: raw.opened_hints,
    activityVersion: raw.activity_version,
    saved: raw.saved,
    updatedAt: raw.updated_at,
    adjusted: Boolean(raw.adjusted),
  };
}

export async function getLessonDraft(lessonId: string): Promise<LessonDraft> {
  const response = await courseFetch(`${lessonPath(lessonId)}/draft`);
  if (response.status === 404) throw new AnswerAccessError('บทนี้ยังไม่มี Lab หรือคุณไม่ได้ลงทะเบียนคอร์สนี้');
  checkResponse(response, COURSE_ERRORS);
  return toLessonDraft(await response.json());
}

export async function saveLessonDraft(lessonId: string, workflow: WorkflowDocument): Promise<LessonDraft> {
  const response = await courseFetch(`${lessonPath(lessonId)}/draft`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ workflow }),
  });
  if (response.status === 413) throw new DraftRejectedError('งานใหญ่เกิน 1 MB บันทึกไม่ได้', 413, [], []);
  if (response.status === 422) {
    const detail = (await response.clone().json().catch(() => null))?.detail;
    throw new DraftRejectedError(
      typeof detail?.message === 'string' ? detail.message : 'บันทึกไม่ผ่านการตรวจ',
      422,
      Array.isArray(detail?.node_ids) ? detail.node_ids : [],
      Array.isArray(detail?.invalid_refs) ? detail.invalid_refs : [],
    );
  }
  if (response.status === 404) throw new AnswerAccessError('คุณไม่มีสิทธิ์ใช้ Lab ของบทนี้แล้ว');
  checkResponse(response, COURSE_ERRORS);
  return toLessonDraft(await response.json());
}

// server นับคำใบ้ที่เปิดแล้วเอง (T5) จึงไม่ส่งจำนวนที่ client จำไว้
export async function openNextHint(lessonId: string): Promise<NextHint> {
  const response = await courseFetch(`${lessonPath(lessonId)}/activity/hints/next`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  });
  if (response.status === 404) throw new AnswerAccessError('เปิดคำใบ้ไม่ได้: บทนี้ไม่มีคำใบ้หรือคุณไม่ได้ลงทะเบียน');
  checkResponse(response, COURSE_ERRORS);
  return (await response.json()) as NextHint;
}

// ---- ส่งงานและผลตรวจ ฝั่งผู้เรียน (T10a) ----
function toLessonSubmission(raw: Record<string, any>): LessonSubmission {
  // เลือกทีละช่อง: ผู้จัดการที่ลงทะเบียนด้วยจะได้ข้อมูลเกินจาก server แต่แผงของผู้เรียนไม่เก็บ
  return {
    id: String(raw.id),
    activityVersion: raw.activity_version,
    status: raw.status,
    queueAheadRounds: raw.queue_ahead_rounds,
    structurePct: raw.structure_pct,
    totalPct: raw.total_pct,
    score: raw.score,
    maxScore: raw.max_score,
    overridden: raw.overridden,
    criteria: (raw.criteria as SubmissionCriterionResult[]).map(({ id, kind, weight, pct, raw: value, reason, warning }) => (
      { id, kind, weight, pct, raw: value, reason, warning }
    )),
    failureReason: raw.failure_reason,
    createdAt: raw.created_at,
  };
}

export async function listMySubmissions(lessonId: string): Promise<MySubmissions> {
  const response = await courseFetch(`${lessonPath(lessonId)}/submissions/mine`);
  if (response.status === 404) throw new AnswerAccessError('บทนี้ยังไม่มี Lab หรือคุณไม่ได้ลงทะเบียนคอร์สนี้');
  checkResponse(response, COURSE_ERRORS);
  const raw = await response.json();
  return {
    bestId: raw.best_submission_id === null ? null : String(raw.best_submission_id),
    items: (raw.submissions as Record<string, any>[]).map(toLessonSubmission),
  };
}

// server ตรวจจาก draft ที่บันทึกไว้เอง: ผู้เรียกต้องบันทึก draft ให้เสร็จก่อน
export async function submitLesson(lessonId: string): Promise<void> {
  const response = await courseFetch(`${lessonPath(lessonId)}/submissions`, { method: 'POST' });
  if (response.status === 403 || response.status === 404 || response.status === 409) {
    const detail = (await response.clone().json().catch(() => null))?.detail;
    throw new Error(response.status !== 404 && typeof detail === 'string' ? detail : 'ส่งงานไม่ได้: บทนี้ไม่มี Lab หรือคุณไม่ได้ลงทะเบียน');
  }
  checkResponse(response, COURSE_ERRORS);
}

// ---- งานที่ส่งของผู้สอน (T10b) ----
async function managerCheck(response: Response, fallback: string): Promise<void> {
  if (response.status === 403 || response.status === 404 || response.status === 409 || response.status === 422) {
    const detail = (await response.clone().json().catch(() => null))?.detail;
    throw new Error((response.status === 409 || response.status === 422) && typeof detail === 'string' ? detail : fallback);
  }
  checkResponse(response, COURSE_ERRORS);
}

const NO_SUBMISSIONS_ACCESS = 'คุณไม่มีสิทธิ์ดูงานที่ส่งของบทนี้ หรือบทนี้ไม่มี Lab แล้ว';
const submissionPath = (id: string) => `/api/submissions/${encodeURIComponent(id)}`;

export async function listLessonSubmissions(lessonId: string): Promise<LessonSubmissionList> {
  const response = await courseFetch(`${lessonPath(lessonId)}/submissions`);
  await managerCheck(response, NO_SUBMISSIONS_ACCESS);
  const raw = await response.json();
  return {
    maxScore: raw.max_score,
    learners: (raw.learners as Record<string, any>[]).map((learner) => ({
      userId: String(learner.user_id),
      userName: learner.user_name,
      bestScore: learner.best_score,
      attempts: learner.attempts,
      lastSubmittedAt: learner.last_submitted_at,
      submissions: (learner.submissions as Record<string, any>[]).map((item) => ({
        id: String(item.id), status: item.status, score: item.score, activityVersion: item.activity_version, createdAt: item.created_at,
      })),
    })),
  };
}

function toManagedSubmission(raw: Record<string, any>): ManagedSubmission {
  if (raw.role !== 'manager') throw new Error(NO_SUBMISSIONS_ACCESS);
  return {
    id: String(raw.id),
    userName: raw.user_name,
    activityVersion: raw.activity_version,
    status: raw.status,
    workflow: raw.workflow,
    structurePct: raw.structure_pct,
    totalPct: raw.total_pct,
    score: raw.score,
    maxScore: raw.max_score,
    autoScore: raw.auto_score,
    overrideScore: raw.override_score,
    overrideReason: raw.override_reason,
    failureReason: raw.failure_reason,
    criteria: raw.feedback?.criteria ?? [],
    createdAt: raw.created_at,
  };
}

export async function getManagedSubmission(id: string): Promise<ManagedSubmission> {
  const response = await courseFetch(submissionPath(id));
  await managerCheck(response, NO_SUBMISSIONS_ACCESS);
  return toManagedSubmission(await response.json());
}

export async function overrideSubmissionScore(id: string, score: number, reason: string): Promise<ManagedSubmission> {
  const response = await courseFetch(`${submissionPath(id)}/score`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ score, reason }),
  });
  await managerCheck(response, 'แก้คะแนนไม่สำเร็จ');
  return toManagedSubmission(await response.json());
}

export async function regradeSubmissions(lessonId: string): Promise<number> {
  const response = await courseFetch(`${lessonPath(lessonId)}/submissions/regrade`, { method: 'POST' });
  await managerCheck(response, 'สั่งตรวจใหม่ไม่สำเร็จ');
  return (await response.json()).queued;
}

// รวมทุกคอร์ส เรียงส่งล่าสุดก่อน (GET /api/submissions, T10b)
export async function listSubmissionSummaries(scope: LearningScope): Promise<SubmissionSummary[]> {
  const response = await courseFetch(`/api/submissions?side=${scope}`);
  checkResponse(response, COURSE_ERRORS);
  const raw = await response.json();
  return (raw.rows as Record<string, any>[]).map((row) => ({
    courseId: String(row.course_id), courseTitle: row.course_title,
    lessonId: String(row.lesson_id), lessonTitle: row.lesson_title,
    userId: String(row.user_id), userName: row.user_name,
    bestScore: row.best_score, maxScore: row.max_score, attempts: row.attempts,
    lastSubmittedAt: row.last_submitted_at, status: row.status,
    group: row.group ? { id: String(row.group.id), name: row.group.name } : null,
  }));
}

// งานที่ส่ง เรียงล่าสุดก่อน: mine = ของตัวเอง, teaching = ของผู้เรียนในคอร์สที่ตัวเองสอน
export async function listSubmissions(scope: LearningScope, query?: PageQuery): Promise<ListPage<Submission>> {
  void scope;
  return emptyPage(query);
}

// ผลตรวจของงานที่ส่ง (ใช้คู่กับ listSubmissions)
export async function listReviews(scope: LearningScope, query?: PageQuery): Promise<ListPage<Review>> {
  void scope;
  return emptyPage(query);
}

// สมุดคะแนน: mine = แถวของตัวเอง, teaching = ผู้เรียนทุกคนในคอร์สที่สอน
export async function listGrades(scope: LearningScope, query?: PageQuery): Promise<ListPage<GradeRow>> {
  void scope;
  return emptyPage(query);
}

// ประกาศที่ผู้เปิดเห็นได้ (คอร์สที่ลงทะเบียนหรือสอน) เรียงล่าสุดก่อน
export async function listAnnouncements(query?: PageQuery): Promise<ListPage<Announcement>> {
  return emptyPage(query);
}

// การแจ้งเตือนของผู้เปิดเอง เรียงล่าสุดก่อน (Header ใช้กับกระดิ่ง)
export async function listNotifications(query?: PageQuery): Promise<ListPage<PlatformNotification>> {
  return emptyPage(query);
}
