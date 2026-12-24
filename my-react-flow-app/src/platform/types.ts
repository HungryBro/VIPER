// type ข้อมูลระบบเรียนรู้ (คอร์ส บทเรียน งานที่ส่ง คะแนน ประกาศ การแจ้งเตือน) T18
// โครงตรงกับข้อมูลใน mockup v2 (outputs/viper-learning-v2/src/platform.mjs) แต่ id เป็น string ทั้งหมด
// และเวลาเป็น ISO string; ใช้ผ่าน src/lib/learningApi.ts เท่านั้น (ดูหมายเหตุในไฟล์นั้น)
import type { WorkflowDocument } from '../lib/templateApi';

export type CourseStatus = 'draft' | 'published' | 'archived';

// ป้ายสถานะคอร์ส [ข้อความ, tone ของ Badge] ใช้ร่วมกันที่ Courses และ Teach
// สถานะที่ไม่รู้จัก (server เพิ่มสถานะใหม่ภายหลัง) แสดงชื่อสถานะตรงๆ แทนการทำให้หน้าพัง
const COURSE_STATUS: Record<CourseStatus, readonly [string, string]> = {
  draft: ['ฉบับร่าง', 'amber'],
  published: ['เผยแพร่แล้ว', 'teal'],
  archived: ['เก็บถาวรแล้ว', 'neutral'],
};
export const courseStatusBadge = (status: string): readonly [string, string] =>
  COURSE_STATUS[status as CourseStatus] ?? [status, 'neutral'];

// หน้าของรายการจาก learningApi: next = cursor ของหน้าถัดไป (null = หน้าสุดท้าย)
// ส่ง cursor กลับมาใน PageQuery เพื่อขอหน้าถัดไป ตอนนี้ทุกฟังก์ชันคืนหน้าเดียวที่ว่าง
export type ListPage<T> = { items: T[]; next: string | null };
export type PageQuery = { cursor?: string | null; limit?: number };

export type Course = {
  id: string;
  ownerId: string;
  ownerName: string;
  code: string;
  title: string;
  description: string;
  status: CourseStatus;
  createdAt: string;
  updatedAt: string;
  lessonCount: number;
  enrolledCount: number;
  // ผู้เรียนที่เปิดอยู่ลงทะเบียนในคอร์สนี้แล้วหรือยัง
  enrolled: boolean;
  // ผู้เปิดอยู่จัดการคอร์สนี้ได้ (เจ้าของหรือผู้ดูแล)
  canManage: boolean;
  // เหตุที่ยัง Publish ไม่ได้ server ส่งมาเฉพาะผู้จัดการคอร์ส
  publishBlockers?: string[];
};

// ผู้ลงทะเบียน (active) ของคอร์ส server ส่งให้เฉพาะเจ้าของคอร์สและผู้ดูแล
export type CourseEnrollment = {
  userId: string;
  name: string;
  email: string;
  enrolledAt: string;
};

export type LessonColor = 'blue' | 'teal' | 'violet' | (string & {});
export type LessonLevel = 'พื้นฐาน' | 'ปานกลาง' | 'ขั้นสูง';

// เกณฑ์ผ่านของโจทย์ Lab: metricIndex ชี้ตัวชี้วัดของ pipeline, op เปรียบเทียบกับ value
export type ActivityCriterion = { metricIndex: number; op: '>=' | '<='; value: number; label: string };

export type LessonActivity = {
  pipeline: string;
  title: string;
  instructions: string;
  steps: string[];
  hints: string[];
  criteria: ActivityCriterion[];
  dueAt: string | null;
  version: number;
};

// ---- Lab ของบท: หน้าออกแบบของผู้สอน (ActivityManagerView ใน server/schemas.py, T4) ----
export type NodeState = 'hidden' | 'locked' | 'editable';

export type LessonActivityInputRef = { nodeId: string; key: string; url: string | null };

export type LessonActivityWeights = { structure: number; result: number };

// [เปอร์เซ็นต์ขั้นต่ำ, คะแนน] เรียงเปอร์เซ็นต์จากมากไปน้อย
export type ScoreBand = [number, number];

export type ReferenceOutputName = 'image' | 'mask' | 'model';
// โหนดของผลรันเฉลยที่เก็บเป็นไฟล์ของบทได้ (ไม่มีค่าผลหรือ path ของไฟล์)
export type ReferenceOutput = { nodeId: string; nodeType: string; label: string; outputs: ReferenceOutputName[] };

// สิ่งที่ผู้จัดการบทเห็นที่หน้าออกแบบ Lab (GET /api/lessons/{id}/activity, role "manager")
export type LessonActivityDetail = {
  lessonId: string;
  version: number;
  sourceTemplateId: string | null;
  answerCopiedAt: string | null;
  answerWorkflow: WorkflowDocument;
  inputRefs: LessonActivityInputRef[];
  nodeStates: Record<string, NodeState>;
  allowedNodeTypes: string[];
  instructionsMd: string;
  instructionsHtml: string;
  hints: string[];
  weights: LessonActivityWeights;
  tolerances: Record<string, number>;
  effectiveTolerances: Record<string, number>;
  scoreBands: ScoreBand[] | null;
  maxScore: number | null;
  effectiveScoreBands: ScoreBand[];
  effectiveMaxScore: number;
  timeoutMinutes: number | null;
  epochLimit: number | null;
  referenceStatus: 'pending' | 'running' | 'done' | 'failed';
  // false: ไม่มีเกณฑ์ที่เทียบเฉลย server จึงไม่รันเฉลย (สถานะ pending ค้างไว้เฉยๆ)
  referenceNeeded: boolean;
  // true: เฉลยที่บันทึกไว้ก่อน server รันเฉลยได้ ยังไม่มีใครสั่งรัน
  referenceIdle: boolean;
  referenceError: string | null;
  referenceOutputs: ReferenceOutput[];
  warnings: string[];
  criteria: Criterion[];
  nodeOrder?: string[]; // ลำดับโหนดของเฉลยจาก server ใช้ตั้งเลข #1, #2 (Q152)
  percentCriteria?: boolean; // server เปิดระบบ % อยู่หรือไม่ (Q170) มีเฉพาะผู้สอน
  percentBands?: PercentTable['bands']; // ตาราง % ห่างจากเฉลยของ server (Q165) มีเฉพาะผู้สอน
  percentGroups?: PercentTable['groups'];
  hasAnswer: boolean;
  createdAt: string;
  updatedAt: string;
};

// ---- เกณฑ์การตรวจ (Criterion ใน server/schemas.py, T6c) ----
export type CriterionKind = 'image' | 'mask' | 'count' | 'higher' | 'lower' | 'bbox' | 'align' | 'structure';
export type CriterionMetric = 'psnr' | 'iou' | 'count_pct' | 'ratio' | 'f1' | 'corner_px' | 'structure';
export type CriterionSource = 'answer' | 'target_file' | 'number';
export type CriterionStrictness = 'lenient' | 'normal' | 'strict' | 'custom';
export type Criterion = {
  nodeId?: string | null; // โหนดของเฉลยที่ข้อนี้ตรวจ (Q149) ; ไม่มี = เกณฑ์ตามชนิดแบบเดิม
  id: string;
  kind: CriterionKind;
  metric: CriterionMetric;
  nodeType: string | null;
  source: CriterionSource;
  targetAssetId: string | null;
  targetValue: number | null;
  strictness: CriterionStrictness;
  zeroAt: number | null;
  fullAt: number | null;
  fullPct?: number | null; // % ห่างจากเฉลยที่กำหนดเอง (Q166) ; ไม่มี = ตามระดับ
  zeroPct?: number | null;
  weight: number;
};
export type PercentTable = {
  on: boolean; // false = หน่วยเดิมของตัววัด (Q170) ; กลุ่มยังใช้กับปุ่ม (i)
  bands: Record<string, Record<string, [number, number]>>; // กลุ่ม → ระดับ → [ได้เต็มไม่เกิน, ได้ 0 ตั้งแต่]
  groups: Record<string, string>; // ชนิดโหนด → กลุ่ม
};
// ที่ผู้เรียนได้รับ (LearnerCriterion): ห้ามเพิ่มค่าเป้าหมายหรือตัวเลขเกณฑ์
// nodeType มีเฉพาะชนิดโหนดที่ผู้เรียนเห็นหรือเพิ่มเองได้ ไม่งั้นเป็น null
export type LearnerCriterion = Pick<Criterion, 'id' | 'kind' | 'metric' | 'weight' | 'nodeType'>;

// ส่งเฉพาะ field ที่เปลี่ยนไป PUT /api/lessons/{id}/activity (null ได้เฉพาะ scoreBands/maxScore/timeoutMinutes)
export type LessonActivityChanges = Partial<{
  nodeStates: Record<string, NodeState>;
  allowedNodeTypes: string[];
  instructionsMd: string;
  instructionsHtml: string;
  hints: string[];
  weights: LessonActivityWeights;
  tolerances: Record<string, number>;
  scoreBands: ScoreBand[] | null;
  maxScore: number | null;
  timeoutMinutes: number | null;
  criteria: Criterion[];
}>;

// ส่วนของบทเรียนที่ผู้ยังไม่ลงทะเบียนเห็นได้ (หน้าล็อก)
export type LessonAssetKind = 'image' | 'dataset' | 'model' | 'document' | 'link';

// ไฟล์หรือลิงก์ของบท: ไฟล์มี fileUrl (เปิดผ่าน endpoint ที่ตรวจสิทธิ์) ส่วนลิงก์มี url
export type LessonAsset = {
  id: string;
  kind: LessonAssetKind;
  name: string;
  size: number | null;
  contentType: string | null;
  url: string | null;
  fileUrl: string | null;
  source: 'upload' | 'answer_run';
  // server ส่งสองช่องนี้เฉพาะผู้จัดการคอร์ส
  answerVersion?: number | null;
  usedInAnswer?: boolean;
  // true: เฉพาะผู้จัดการคอร์สเห็นและเปิดได้ (เช่น ไฟล์เป้าหมายของเกณฑ์)
  hiddenFromLearners: boolean;
  createdAt: string;
};

// เฉลยรุ่นก่อนของ Lab และไฟล์ที่แต่ละรุ่นใช้ (เฉพาะผู้จัดการคอร์ส)
export type AnswerHistory = {
  currentAssetIds: string[];
  versions: { version: number; createdAt: string; assetIds: string[]; sameAsCurrent: boolean }[];
};

// สรุป Lab ของบทที่ server ส่งมากับบทเรียน (ไม่มีข้อมูลจากเฉลย)
export type LessonActivitySummary = {
  exists: true;
  version: number;
  referenceStatus: 'pending' | 'running' | 'done' | 'failed';
};

export type LessonPreview = Pick<Lesson, 'id' | 'courseId' | 'title' | 'subtitle'>;

// ผลของ getLesson: null = ไม่พบหรือมองไม่เห็น (server ตอบ 404) ; locked = มีอยู่แต่ต้องลงทะเบียนก่อน (403)
export type LessonLookup = { locked: false; lesson: Lesson } | { locked: true; lesson: LessonPreview };

export type Lesson = {
  id: string;
  courseId: string;
  position: number;
  title: string;
  subtitle: string;
  // Markdown อย่างง่าย: ## หัวข้อ, - รายการ, **ตัวหนา**
  contentMd: string;
  contentHtml: string;
  minutes: number;
  level: LessonLevel;
  color: LessonColor;
  activity: LessonActivity | null;
  // null = บทนี้ยังไม่มี Lab หรือผู้เปิดไม่มีสิทธิ์อ่านเนื้อหา
  activitySummary?: LessonActivitySummary | null;
};

// ผลตรวจอัตโนมัติตอนส่งงาน: structure = ตรวจโครง workflow, metrics = ตรวจตัวชี้วัดตามเกณฑ์
export type AutoCheckItem = { label: string; passed: boolean; value?: number; target?: number; op?: string };
export type AutoCheck = { structure: AutoCheckItem[]; metrics: AutoCheckItem[]; passed: boolean };

export type Submission = {
  id: string;
  lessonId: string;
  lessonTitle: string;
  courseId: string;
  courseTitle: string;
  learnerId: string;
  learnerName: string;
  activityVersion: number;
  at: string;
  // สรุปค่าที่ผู้เรียนตั้ง และตัวชี้วัดเป็นเปอร์เซ็นต์ ; metricLabels[i] คือชื่อของ metrics[i] (ไม่มีจะแสดง "ตัวชี้วัด i")
  result: { settings: string; metrics: number[]; metricLabels?: string[] };
  autoCheck: AutoCheck | null;
  // Workflow ณ เวลาที่ส่ง
  nodes: Array<{ id: string; label: string }>;
  reflection: string;
  hints: number;
};

// คะแนนย่อยแต่ละเกณฑ์ มาพร้อมชื่อและคะแนนเต็มจาก server จึงไม่ผูกกับลำดับของ RUBRIC ฝั่งหน้า
export type RubricItem = { label: string; max: number; score: number };

export type Review = {
  submissionId: string;
  // คะแนนรวม 0-100 = ผลรวม rubric
  score: number;
  rubric: RubricItem[];
  feedback: string;
  at: string;
  reviewerId: string;
  reviewerName: string;
};

// เกณฑ์ให้คะแนนย่อยตั้งต้น [ชื่อเกณฑ์, คะแนนเต็ม] ตาม RUBRIC ของ mockup (รวม 100) ใช้เมื่อยังไม่มีผลตรวจที่มี rubric ของตัวเอง
export const RUBRIC: ReadonlyArray<readonly [string, number]> = [
  ['โครงสร้าง Workflow', 40],
  ['การทดลองและประเมินผล', 40],
  ['การอธิบายสิ่งที่สังเกต', 20],
];

// แถวสมุดคะแนน: ผู้เรียน x บทเรียน (submission/review เป็น null เมื่อยังไม่ส่ง/ยังไม่ตรวจ)
export type GradeRow = {
  learnerId: string;
  learnerName: string;
  lessonId: string;
  lessonTitle: string;
  courseTitle: string;
  submission: Submission | null;
  review: Review | null;
};

export type Announcement = {
  id: string;
  courseId: string;
  courseTitle: string;
  title: string;
  body: string;
  author: string;
  at: string;
};

export type PlatformNotification = {
  id: string;
  title: string;
  description: string;
  // route ปลายทางเมื่อกดการแจ้งเตือน (เช่น /submissions, /templates)
  to: string;
  at: string;
  read: boolean;
};

// ขอบเขตรายการงานที่ส่ง/คะแนน: mine = ของตัวเอง, teaching = ของผู้เรียนในคอร์สที่ตัวเองสอน (ผู้ดูแลเห็นทั้งหมด)
export type LearningScope = 'mine' | 'teaching';

// ---- Lab ของบท ฝั่งผู้เรียน (T6) ----
// ActivityLearnerView ของ server: ไม่มีข้อมูลอะไรของโหนดที่ซ่อนอยู่ในเฉลย
export type LessonLearnerActivity = {
  lessonId: string;
  version: number;
  instructionsMd: string;
  instructionsHtml: string;
  hintCount: number;
  allowedNodeTypes: string[];
  starterWorkflow: WorkflowDocument;
  epochLimit: number | null;
  maxScore: number;
  scoreBands: ScoreBand[];
  criteria: LearnerCriterion[];
};

// DraftView ของ server. saved = "มีแถว draft อยู่" (เปิดคำใบ้ก่อนบันทึกก็ได้ saved=true) ห้ามใช้เป็นสถานะว่าผู้เรียนบันทึกแล้ว
export type LessonDraft = {
  workflow: WorkflowDocument;
  hintsOpened: number;
  openedHints: string[];
  activityVersion: number;
  saved: boolean;
  updatedAt: string | null;
  /** server ปรับ workflow ตามสถานะโหนดล่าสุดของผู้สอน */
  adjusted: boolean;
};

export type NextHint = { index: number; hint: string; opened: number; total: number };

// ---- งานที่ส่ง (SubmissionView ใน server/schemas.py, T10) ----
export type SubmissionStatus = 'queued' | 'running' | 'done' | 'failed';

/** ผลรายเกณฑ์ฝั่งผู้เรียน: raw คือค่าที่วัดจากงานของตัวเอง ไม่มีค่าอ้างอิงหรือเป้าหมาย */
export type SubmissionCriterionResult = {
  id: string;
  kind: CriterionKind;
  weight: number;
  pct: number;
  raw: number | string | null;
  reason: string | null;
  warning: string | null;
};

export type LessonSubmission = {
  id: string;
  activityVersion: number;
  status: SubmissionStatus;
  queueAheadRounds: number | null;
  structurePct: number | null;
  totalPct: number | null;
  score: number | null;
  maxScore: number;
  overridden: boolean;
  criteria: SubmissionCriterionResult[];
  failureReason: string | null;
  createdAt: string;
};

export type MySubmissions = { bestId: string | null; items: LessonSubmission[] };

// ---- งานที่ส่งของผู้สอน (SubmissionList / SubmissionDetail, T10b) ----
export type SubmissionBrief = {
  id: string;
  status: SubmissionStatus;
  score: number | null;
  activityVersion: number;
  createdAt: string;
};

export type SubmissionLearner = {
  userId: string;
  userName: string;
  bestScore: number | null;
  attempts: number;
  lastSubmittedAt: string;
  /** เรียงจากเก่าไปใหม่ */
  submissions: SubmissionBrief[];
};

export type LessonSubmissionList = { maxScore: number; learners: SubmissionLearner[] };

/** หนึ่งแถวของหน้า /submissions: การส่งของผู้เรียนหนึ่งคนในบทหนึ่ง (SubmissionSummary, Q225) */
export type SubmissionSummary = {
  courseId: string;
  courseTitle: string;
  lessonId: string;
  lessonTitle: string;
  userId: string;
  userName: string;
  bestScore: number | null;
  maxScore: number;
  attempts: number;
  lastSubmittedAt: string;
  /** สถานะของครั้งล่าสุด */
  status: SubmissionStatus;
  /** กลุ่มของผู้เรียน (B5) ฝั่งตรวจงานเท่านั้น null = ไม่มีกลุ่ม ; ฝั่งผู้เรียน server ไม่ส่งมาเลย */
  group?: { id: string; name: string } | null;
};

export type ManagedSubmission = {
  id: string;
  userName: string;
  activityVersion: number;
  status: SubmissionStatus;
  workflow: WorkflowDocument;
  structurePct: number | null;
  totalPct: number | null;
  score: number | null;
  maxScore: number;
  autoScore: number | null;
  overrideScore: number | null;
  overrideReason: string | null;
  failureReason: string | null;
  /** ผลรายเกณฑ์เต็มจาก feedback (เหตุผลและคำเตือนไม่ถูกตัด) ; ว่างเมื่อยังไม่เคยตรวจ */
  criteria: Array<SubmissionCriterionResult & { metric: CriterionMetric }>;
  createdAt: string;
};
