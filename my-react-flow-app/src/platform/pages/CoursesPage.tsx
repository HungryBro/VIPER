// หน้า Courses / Course / Lesson (T19) ย้ายจาก CourseCatalog, CoursePage, LessonPage ของ mockup v2
// route: /courses, /courses/:courseId, /lessons/:lessonId ข้อมูลทั้งหมดมาจาก src/lib/learningApi.ts เท่านั้น
// คอร์ส บทเรียน และการลงทะเบียน/ยกเลิกมาจาก server แล้ว ส่วน Lab ของบทเรียนยังไม่มี
// ปุ่ม "เปิด Lab ของบทนี้" จึงยังไม่เปิดใช้ แต่คงโครงไว้ให้รอบหน้าต่อได้
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { AlertTriangle, ArrowLeft, ArrowRight, BookOpen, CheckCircle2, Circle, Clock3, LockKeyhole, Pencil, Play } from 'lucide-react';

import { useAuth } from '../../auth/AuthContext';
import {
  enrollCourse,
  getCourse,
  getLesson,
  listCourses,
  listLessons,
  listSubmissionSummaries,
  unenrollCourse,
} from '../../lib/learningApi';
import { courseStatusBadge, type Course, type Lesson, type SubmissionSummary } from '../types';
import { canTeach, isAdmin } from '../permissions';
import { loginPathFor } from '../safeNext';
import { errorText, useLoaded } from '../useLoaded';
import { LessonDocuments } from '../LessonAssets';
import { openLessonInLab } from '../openLessonInLab';
import { useToast } from '../toast';
import { Badge, Button, Empty, cx } from '../ui';
import { RichContent } from '../RichText';

// ตอนนี้ไม่มีที่ใช้ในหน้านี้ เก็บไว้ใช้กับปุ่มของระบบที่ยังไม่มี
// ซ่อนเวลา/ระดับของบทตามข้อเสนออาจารย์ (ข้อมูลและ API ยังอยู่ครบ)
const SHOW_LESSON_MINUTES_LEVEL = false;
const COMING_LATER = 'ระบบคอร์สจะเพิ่มภายหลัง';
void COMING_LATER;
// T6 เปิดปุ่ม "เปิด Lab ของบทนี้" แล้ว (บทที่มี Lab) ค่าคงที่นี้เก็บไว้ ไม่ได้ใช้แล้ว
const LESSON_LAB_LATER = 'Lab ของบทเรียนจะเพิ่มรอบหน้า';
void LESSON_LAB_LATER;
const NO_LESSON_LAB = 'บทนี้ยังไม่มี Lab';
const ENROLLED_TOAST = 'ลงทะเบียนแล้ว เริ่มเรียนได้เลย';
const ENROLL_FAILED = 'บันทึกไม่สำเร็จ ลองใหม่อีกครั้ง';

// คำถามยืนยันยกเลิก: นอก Published ยกเลิกแล้วลงทะเบียนกลับเองไม่ได้ ต้องบอกก่อน
const unenrollQuestion = (status: Course['status']): string => {
  if (status === 'archived') return 'คอร์สนี้ปิดรับแล้ว ยกเลิกแล้วจะกลับมาอ่านไม่ได้';
  if (status === 'draft') return 'คอร์สนี้ยังไม่เปิดรับ ยกเลิกแล้วจะกลับมาอ่านไม่ได้จนกว่าผู้สอนจะเผยแพร่';
  return 'ยกเลิกการลงทะเบียนคอร์สนี้? เนื้อหาบทเรียนจะถูกล็อกจนกว่าจะลงทะเบียนใหม่';
};

// แท็บ "คอร์สทั้งหมด / คอร์สที่ฉันสอน" เห็นเฉพาะผู้สอน (ผู้ดูแลก็เห็น เพราะเข้า /teach ได้)
export function CourseTabs({ active }: { active: 'courses' | 'teach' }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  if (!canTeach(user) && !isAdmin(user)) return null;
  const tabs: Array<['courses' | 'teach', string, string]> = [
    ['courses', 'คอร์สทั้งหมด', '/courses'],
    ['teach', 'คอร์สที่ฉันสอน', '/teach'],
  ];
  return (
    <div className="tabs course-tabs" role="group" aria-label="มุมมองคอร์ส">
      {tabs.map(([id, label, to]) => (
        <button key={id} type="button" className={active === id ? 'active' : ''} aria-pressed={active === id} onClick={() => navigate(to)}>
          {label}
        </button>
      ))}
    </div>
  );
}

// redesign R12: แถบฟิล์มบนการ์ดคอร์ส เฟรมตามจำนวนบท (สูงสุด 8) รหัสคอร์สอยู่ใน Badge ใต้แถบแล้ว จากข้อมูลรายการคอร์สที่มีอยู่ ไม่เพิ่ม field ฝั่ง server
const STRIP_FRAMES = 8;
// R19: ผู้ใช้สั่งเอาแถบฟิล์มบนการ์ดคอร์สออก ตั้งเป็น true เพื่อแสดงอีกครั้ง
const SHOW_COURSE_STRIP: boolean = false;
function CourseStrip({ course }: { course: Course }) {
  const frames = Math.min(Math.max(course.lessonCount, 1), STRIP_FRAMES);
  return (
    <div className="course-strip" aria-hidden="true">
      <span className="course-strip-frames">
        {Array.from({ length: frames }, (_, index) => (
          <span key={index}>{String(index + 1).padStart(2, '0')}</span>
        ))}
      </span>
    </div>
  );
}

// หน้า Courses และหน้าแรกของผู้เยี่ยมชม (R13) ใช้การ์ดเดียวกัน
export function CourseCard({ course, submitted }: { course: Course; submitted?: number }) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const notify = useToast();
  const [busy, setBusy] = useState(false);
  const enroll = async () => {
    setBusy(true);
    try {
      await enrollCourse(course.id);
      notify(ENROLLED_TOAST);
      navigate(`/courses/${course.id}`);
    } catch (failure) {
      notify(errorText(failure, ENROLL_FAILED));
      setBusy(false);
    }
  };
  // ผู้เยี่ยมชม (23 พ.ย.): ดูรายการคอร์สได้ ปุ่มดูคอร์ส/ลงทะเบียน/เข้าเรียนพาไป /login?next=/courses/<id>
  const coursePath = `/courses/${course.id}`;
  if (!user) {
    return (
      <article className="panel catalog-course">
        {SHOW_COURSE_STRIP && <CourseStrip course={course} />}
        <div className="section-title">
          <Badge tone="blue">{course.code}</Badge>
        </div>
        <h2>{course.title}</h2>
        <p>{course.description}</p>
        <small className="muted">
          ผู้สอน: {course.ownerName || 'VIPER'} · {course.lessonCount} บทเรียน
        </small>
        <div className="catalog-course-actions">
          <Button kind="secondary" onClick={() => navigate(loginPathFor(coursePath))}>
            <BookOpen size={15} />
            ดูคอร์ส
          </Button>
          <Button onClick={() => navigate(loginPathFor(coursePath))}>ลงทะเบียน</Button>
        </div>
      </article>
    );
  }
  const [statusLabel, tone] = courseStatusBadge(course.status);
  return (
    <article className="panel catalog-course">
      {SHOW_COURSE_STRIP && <CourseStrip course={course} />}
      <div className="section-title">
        <Badge tone="blue">{course.code}</Badge>
        {course.enrolled ? (
          <span>
            {course.status !== 'published' && <Badge tone={tone}>{statusLabel}</Badge>}{' '}
            <Badge tone="teal">ลงทะเบียนแล้ว</Badge>
          </span>
        ) : course.canManage ? (
          <Badge>คอร์สของคุณ</Badge>
        ) : course.status === 'archived' ? (
          <Badge tone={tone}>{statusLabel}</Badge>
        ) : null}
      </div>
      <h2>{course.title}</h2>
      <p>{course.description}</p>
      <small className="muted">
        ผู้สอน: {course.ownerName || 'VIPER'} · {course.lessonCount} บทเรียน
        {course.enrolled && submitted !== undefined && ` · ส่งแล้ว ${submitted} Lab`}
      </small>
      {/* R17: ปุ่มเดียวต่อปลายทาง (เดิม ดูคอร์ส กับ เข้าเรียน ไปหน้าเดียวกัน) */}
      <div className="catalog-course-actions">
        {!course.enrolled && !course.canManage && course.status === 'published' ? (
          <>
            <Button kind="secondary" onClick={() => navigate(`/courses/${course.id}`)}>
              <BookOpen size={15} />
              ดูคอร์ส
            </Button>
            <Button disabled={busy} onClick={() => void enroll()}>
              ลงทะเบียน
            </Button>
          </>
        ) : course.enrolled ? (
          <Button onClick={() => navigate(`/courses/${course.id}`)}>
            <Play size={15} />
            เข้าเรียน
          </Button>
        ) : (
          <Button kind="secondary" onClick={() => navigate(`/courses/${course.id}`)}>
            <BookOpen size={15} />
            ดูคอร์ส
          </Button>
        )}
      </div>
    </article>
  );
}

// /courses: คอร์ส published ทั้งหมด รวมกับ draft/archived ที่ผู้เปิดลงทะเบียนอยู่ (server เป็นผู้ตัดสิน)
export default function CoursesPage() {
  const { data, error, loading } = useLoaded(listCourses, 'โหลดรายการคอร์สไม่สำเร็จ');
  const [query, setQuery] = useState('');
  const needle = query.trim().toLowerCase();
  // แสดงหน้าแรกของรายการ (data.next ใช้ต่อเมื่อมีการแบ่งหน้าด้วย cursor และปุ่มโหลดเพิ่ม)
  const courses = (data?.items ?? []).filter((course) => `${course.title} ${course.description} ${course.code}`.toLowerCase().includes(needle));
  // R17: จำนวน Lab ที่ส่งแล้วต่อคอร์ส นับแบบเดียวกับหน้าคอร์ส (บทที่มีคะแนน) เรียกครั้งเดียว เฉพาะเมื่อลงทะเบียนอย่างน้อยหนึ่งคอร์ส
  const anyEnrolled = (data?.items ?? []).some((course) => course.enrolled);
  const [submitted, setSubmitted] = useState<Map<string, number> | null>(null);
  useEffect(() => {
    if (!anyEnrolled) return;
    let live = true;
    listSubmissionSummaries('mine')
      .then((rows) => {
        if (!live) return;
        const counts = new Map<string, number>();
        for (const row of rows) if (row.bestScore !== null) counts.set(row.courseId, (counts.get(row.courseId) ?? 0) + 1);
        setSubmitted(counts);
      })
      .catch(() => live && setSubmitted(null));
    return () => {
      live = false;
    };
  }, [anyEnrolled]);
  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <h1>Courses</h1>
          <p>เลือกคอร์สที่สนใจ ลงทะเบียน แล้วเรียนบทเรียนและทดลองใน Lab</p>
        </div>
        <div className="course-heading-actions">
          <label className="search-field">
            <input aria-label="ค้นหาคอร์ส" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="ค้นหาคอร์ส..." />
          </label>
        </div>
      </div>
      <CourseTabs active="courses" />
      {error && <div className="validation-message" role="alert">{error}</div>}
      {loading && <p className="muted small" role="status">กำลังโหลด...</p>}
      <div className="course-catalog-grid">
        {courses.map((course) => (
          <CourseCard key={course.id} course={course} submitted={submitted ? submitted.get(course.id) ?? 0 : undefined} />
        ))}
      </div>
      {!loading && !error && !courses.length && (
        <Empty icon={BookOpen} title="ไม่พบคอร์ส">
          ยังไม่มีคอร์สที่เผยแพร่ในตอนนี้ ลองเปลี่ยนคำค้น หรือรอผู้สอนเผยแพร่คอร์สใหม่
        </Empty>
      )}
    </div>
  );
}

// ความคืบหน้าของบทใน /courses/:id (redesign R7) คิดจากงานที่ส่งของตัวเอง (GET /api/submissions?side=mine) ไม่เพิ่ม endpoint
type LessonProgressState = 'read' | 'passed' | 'pending' | 'failed' | 'todo';
function lessonProgress(lesson: Lesson, row: SubmissionSummary | undefined): { state: LessonProgressState; label: string } {
  if (!lesson.activitySummary) return { state: 'read', label: 'บทอ่าน' };
  if (!row) return { state: 'todo', label: 'ยังไม่เริ่ม' };
  const best = row.bestScore === null ? null : `${row.bestScore}/${row.maxScore}`;
  if (row.status === 'queued' || row.status === 'running') return { state: 'pending', label: best ? `รอตรวจ · ดีที่สุด ${best}` : 'รอตรวจ' };
  if (best) return { state: 'passed', label: `ส่งแล้ว ${best}` };
  return { state: 'failed', label: 'ตรวจไม่สำเร็จ · ส่งใหม่ได้' };
}
const PROGRESS_ICON = { read: BookOpen, passed: CheckCircle2, pending: Clock3, failed: AlertTriangle, todo: Circle } as const;

function LessonProgressBadge({ lesson, row }: { lesson: Lesson; row: SubmissionSummary | undefined }) {
  const { state, label } = lessonProgress(lesson, row);
  const Icon = PROGRESS_ICON[state];
  return (
    <span className={cx('lesson-progress', state)}>
      <Icon size={14} aria-hidden="true" />
      {label}
    </span>
  );
}

function CourseView({ courseId }: { courseId: string }) {
  const { user } = useAuth();
  const course = useLoaded(() => getCourse(courseId), 'โหลดคอร์สไม่สำเร็จ');
  const lessons = useLoaded(() => listLessons(courseId), 'โหลดบทเรียนไม่สำเร็จ');
  const navigate = useNavigate();
  const notify = useToast();
  const [busy, setBusy] = useState(false);
  // ค่าหลังลงทะเบียน/ยกเลิก ใช้แทนค่าที่โหลดตอนแรก
  const [updated, setUpdated] = useState<Course | null>(null);
  const [reloadedLessons, setReloadedLessons] = useState<Lesson[] | null>(null);
  // งานที่ส่งของผู้ลงทะเบียน: โหลดเฉพาะเมื่อลงทะเบียนแล้ว ผู้เยี่ยมชมและผู้ที่ยังไม่ลงทะเบียนไม่เรียก API นี้
  const [progress, setProgress] = useState<Map<string, SubmissionSummary> | null>(null);
  const enrolledNow = (updated ?? course.data)?.enrolled ?? false;
  useEffect(() => {
    if (!enrolledNow) {
      setProgress(null);
      return;
    }
    let live = true;
    listSubmissionSummaries('mine')
      .then((rows) => live && setProgress(new Map(rows.filter((row) => row.courseId === courseId).map((row) => [row.lessonId, row]))))
      .catch(() => live && setProgress(null));
    return () => {
      live = false;
    };
  }, [enrolledNow, courseId]);
  // โหลดบท (เนื้อหาล็อก/ปลดล็อกตามสิทธิ์) แล้วเปลี่ยนคอร์สกับรายการบทพร้อมกัน
  const show = async (next: Course) => {
    const nextLessons = await listLessons(courseId).catch(() => null);
    setUpdated(next);
    if (nextLessons) setReloadedLessons(nextLessons);
  };
  // ค่าบนหน้าอาจเก่า (เช่น ผู้สอนเพิ่งปิดรับ) โหลดใหม่ ; โหลดไม่ได้ก็คงค่าเดิม
  const refresh = async () => {
    const latest = await getCourse(courseId).catch(() => null);
    if (latest) await show(latest);
  };
  const enroll = async () => {
    setBusy(true);
    try {
      await show(await enrollCourse(courseId));
      notify(ENROLLED_TOAST);
    } catch (failure) {
      notify(errorText(failure, ENROLL_FAILED));
      await refresh();
    }
    setBusy(false);
  };
  const unenroll = async (status: Course['status']) => {
    if (!window.confirm(unenrollQuestion(status))) return;
    setBusy(true);
    try {
      const next = await unenrollCourse(courseId);
      notify('ยกเลิกการลงทะเบียนแล้ว');
      if (!next) {
        navigate('/courses');
        return;
      }
      await show(next);
    } catch (failure) {
      notify(errorText(failure, ENROLL_FAILED));
      await refresh();
    }
    setBusy(false);
  };
  if (course.loading) return <div className="page"><p className="muted small" role="status">กำลังโหลด...</p></div>;
  const found = updated ?? course.data;
  const lessonList = reloadedLessons ?? lessons.data ?? [];
  if (!found) {
    return (
      <div className="page">
        <Empty
          icon={BookOpen}
          title="ไม่พบคอร์ส"
          action={
            <Link className="btn primary" to="/courses">
              กลับไปรายการคอร์ส
            </Link>
          }
        >
          {course.error ?? 'คอร์สนี้ยังไม่เผยแพร่หรือไม่มีอยู่'}
        </Empty>
      </div>
    );
  }
  const canRead = found.enrolled || found.canManage;
  const labCount = lessonList.filter((lesson) => lesson.activitySummary).length;
  const submittedCount = progress ? lessonList.filter((lesson) => lesson.activitySummary && progress.get(lesson.id)?.bestScore != null).length : 0;
  const [statusLabel, tone] = courseStatusBadge(found.status);
  return (
    <div className="page">
      <Link className="back-link" to="/courses">
        <ArrowLeft size={15} />
        Courses
      </Link>
      <div className="page-heading">
        <div>
          <h1>{found.title}</h1>
          <p>{found.description}</p>
        </div>
        <div className="course-heading-actions">
          <Badge tone={tone}>{statusLabel}</Badge>
          {found.canManage && (
            <Link className="btn secondary" to={`/teach/${found.id}`}>
              <Pencil size={14} />
              จัดการคอร์ส
            </Link>
          )}
          {!canRead && found.status === 'published' && (
            <Button
              disabled={busy}
              onClick={() => (user ? void enroll() : navigate(loginPathFor(`/courses/${found.id}`)))}
            >
              ลงทะเบียนเรียน
            </Button>
          )}
          {found.enrolled && !found.canManage && (
            <Button kind="secondary" disabled={busy} onClick={() => void unenroll(found.status)}>
              ยกเลิกการลงทะเบียน
            </Button>
          )}
        </div>
      </div>
      {found.status === 'archived' && <div className="notice">คอร์สนี้ถูกเก็บถาวร อ่านย้อนหลังได้แต่ส่งงานไม่ได้</div>}
      {!canRead && (
        <div className="notice">
          <LockKeyhole size={14} /> ลงทะเบียนเพื่อเปิดเนื้อหาเต็มและ Lab ของแต่ละบทเรียน{!user && ' (ต้องเข้าสู่ระบบก่อน)'}
        </div>
      )}
      <section className="panel course-lesson-list">
        <div className="section-title">
          <div>
            <h2>บทเรียนในคอร์ส</h2>
            <p>
              {lessonList.length} บทเรียน · ผู้สอน {found.ownerName || 'VIPER'}
              {progress && labCount > 0 && ` · ส่งแล้ว ${submittedCount} จาก ${labCount} Lab`}
            </p>
          </div>
        </div>
        {lessonList.map((lesson) => (
          <div className="management-row" key={lesson.id}>
            <div className={cx('course-icon', lesson.color)}>{canRead ? <BookOpen size={20} /> : <LockKeyhole size={19} />}</div>
            <div>
              <h3>
                {lesson.position}. {lesson.title}
              </h3>
              <p>
                {lesson.subtitle || 'ยังไม่มีคำโปรย'}
                {SHOW_LESSON_MINUTES_LEVEL && ` · ${lesson.minutes} นาที · ${lesson.level}`}
              </p>
            </div>
            {progress && <LessonProgressBadge lesson={lesson} row={progress.get(lesson.id)} />}
            {canRead ? (
              <Link className="btn secondary" to={`/lessons/${lesson.id}`}>
                เปิดบทเรียน
                <ArrowRight size={14} />
              </Link>
            ) : (
              <Badge>ล็อก</Badge>
            )}
          </div>
        ))}
        {!lessons.loading && !lessonList.length && <p className="muted small">ผู้สอนยังไม่ได้เพิ่มบทเรียน</p>}
      </section>
    </div>
  );
}

// /courses/:courseId
export function CourseRoute() {
  const { courseId = '' } = useParams();
  return <CourseView key={courseId} courseId={courseId} />;
}

// ปุ่มเปิด Lab ของบท (T6): เปิดได้เมื่อบทมี activity (server ส่งสรุปให้เฉพาะผู้ที่อ่านบทได้ คือผู้ลงทะเบียน active หรือผู้จัดการ)
// redesign R17: หน้าบทบอกตำแหน่งในคอร์ส สถานะของตัวเอง และลิงก์บทก่อน/ถัดไป (หน้าบทเปิดได้เฉพาะผู้ลงทะเบียนและผู้จัดการ)
function LessonNav({ lesson }: { lesson: Lesson }) {
  const loaded = useLoaded(
    () => Promise.all([listLessons(lesson.courseId), listSubmissionSummaries('mine').catch(() => [] as SubmissionSummary[])]),
    'โหลดตำแหน่งบทไม่สำเร็จ',
  );
  if (!loaded.data) return null;
  const [lessons, rows] = loaded.data;
  const index = lessons.findIndex((one) => one.id === lesson.id);
  if (index < 0) return null;
  const prev = lessons[index - 1];
  const next = lessons[index + 1];
  return (
    <nav className="lesson-nav" aria-label="ตำแหน่งบทในคอร์ส">
      <span className="lesson-nav-position">
        บทที่ {index + 1} จาก {lessons.length}
      </span>
      <LessonProgressBadge lesson={lesson} row={rows.find((row) => row.courseId === lesson.courseId && row.lessonId === lesson.id)} />
      <span className="lesson-nav-links">
        {prev && (
          <Link to={`/lessons/${prev.id}`}>
            <ArrowLeft size={14} aria-hidden="true" />
            บทก่อน
          </Link>
        )}
        {next && (
          <Link to={`/lessons/${next.id}`}>
            บทถัดไป
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
        )}
      </span>
    </nav>
  );
}

// redesign R8: โจทย์กับปุ่มเปิด Lab อยู่ในการ์ดเดียว ปุ่มเป็นจุดเด่นของหน้า
function LessonLabEntry({ lessonId, lessonTitle, courseId, hasLab, activity }: { lessonId: string; lessonTitle: string; courseId: string; hasLab: boolean; activity: Lesson['activity'] }) {
  const navigate = useNavigate();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const open = async () => {
    setBusy(true);
    try {
      await openLessonInLab(navigate, { lessonId, lessonTitle, courseId });
    } catch (error) {
      toast(error instanceof Error ? error.message : 'เปิด Lab ของบทนี้ไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="panel lesson-reading lesson-lab-card">
      <Badge tone="blue">{activity ? 'Lab ของบทนี้ · ทดลองและส่งงาน' : 'Lab ของบทนี้'}</Badge>
      {activity && (
        <>
          <h2>{activity.title || 'โจทย์ของบทนี้'}</h2>
          <RichContent md={activity.instructions} />
        </>
      )}
      <div className="course-heading-actions lesson-lab-action">
        <Button disabled={!hasLab || busy} title={hasLab ? undefined : NO_LESSON_LAB} onClick={() => void open()}>
          <Play size={16} />
          {busy ? 'กำลังเปิด…' : 'เปิด Lab ของบทนี้'}
          <ArrowRight size={15} />
        </Button>
      </div>
    </section>
  );
}

function LessonView({ lessonId }: { lessonId: string }) {
  const lesson = useLoaded(() => getLesson(lessonId), 'โหลดบทเรียนไม่สำเร็จ');
  if (lesson.loading) return <div className="page"><p className="muted small" role="status">กำลังโหลด...</p></div>;
  const lookup = lesson.data;
  // null = ไม่พบบทเรียน (หรือโหลดไม่สำเร็จ) ; locked = มีอยู่แต่ต้องลงทะเบียนก่อน (สัญญาของ getLesson)
  if (!lookup) {
    return (
      <div className="page">
        <Empty
          icon={BookOpen}
          title="ไม่พบบทเรียน"
          action={
            <Link className="btn primary" to="/courses">
              ไปที่รายการคอร์ส
            </Link>
          }
        >
          {lesson.error ?? 'บทเรียนนี้ไม่มีอยู่หรือยังไม่เผยแพร่'}
        </Empty>
      </div>
    );
  }
  if (lookup.locked) {
    return (
      <div className="page">
        <Empty
          icon={LockKeyhole}
          title="ต้องลงทะเบียนก่อนเปิดบทเรียน"
          action={
            <Link className="btn primary" to={`/courses/${lookup.lesson.courseId}`}>
              ไปที่คอร์สของบทเรียนนี้
            </Link>
          }
        >
          {lookup.lesson.title}: เนื้อหาเต็มและ Lab เปิดให้ผู้ที่ลงทะเบียนในคอร์สนี้เท่านั้น
        </Empty>
      </div>
    );
  }
  const found = lookup.lesson;
  return (
    <div className="page">
      <Link className="back-link" to={`/courses/${found.courseId}`}>
        <ArrowLeft size={15} />
        กลับไปที่คอร์ส
      </Link>
      <div className="lesson-page-layout">
        <div className="lesson-content">
          <div className="page-heading">
            <div>
              <h1>{found.title}</h1>
              <p>{found.subtitle}</p>
            </div>
          </div>
          <LessonNav lesson={found} />
          <section className="panel lesson-reading">
            <Badge tone="blue">
              เนื้อหาบทเรียน{SHOW_LESSON_MINUTES_LEVEL && ` · ${found.minutes} นาที · ${found.level}`}
            </Badge>
            <RichContent html={found.contentHtml} md={found.contentMd} empty={<p className="muted">ผู้สอนยังไม่ได้เขียนเนื้อหา</p>} />
          </section>
          {/* R17: การ์ด Lab อยู่ต่อจากเนื้อหาทันที (เดิมอยู่หลังรายการไฟล์ 2 ชุด) */}
          <LessonLabEntry lessonId={found.id} lessonTitle={found.title} courseId={found.courseId} hasLab={Boolean(found.activitySummary)} activity={found.activity} />
          <LessonDocuments lessonId={found.id} />
        </div>
      </div>
    </div>
  );
}

// /lessons/:lessonId (view assignment ของ mockup คือหน้าเดียวกัน)
export function LessonRoute() {
  const { lessonId = '' } = useParams();
  return <LessonView key={lessonId} lessonId={lessonId} />;
}
