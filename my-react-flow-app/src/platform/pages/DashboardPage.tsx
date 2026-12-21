// Dashboard ผู้เรียน (T17) ย้ายจาก Dashboard ของ mockup v2 ตัวเลขมาจาก /api/me/summary และ
// "การประมวลผลล่าสุด" มาจาก audit processing.run ของตัวเองผ่าน /api/me/activity?action=processing.run&runs=true
// (เฉพาะที่สั่งรัน ไม่นับการ poll งานเทรน B2)
// ส่วนคอร์สแสดงคอร์สที่ลงทะเบียนอยู่จาก learningApi ส่วนไทม์ไลน์ ความคืบหน้า งานกำหนดส่ง และฟีดแบค ยังไม่มีระบบรองรับ
import { useCallback } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, BarChart3, BookOpen, ChevronRight, CircleHelp, GraduationCap, History, Workflow } from 'lucide-react';

import { listCourses, listLessons, listSubmissionSummaries } from '../../lib/learningApi';
import { listMyActivityPage, getMySummary, type MeActivity } from '../../lib/meApi';
import { courseStatusBadge, type Course } from '../types';
import { num, useLoaded } from '../useLoaded';
import { Badge, Button, Empty, cx, time } from '../ui';

const RECENT_RUNS = 3;

const runTitle = (log: MeActivity): string => {
  const operation = log.details.operation;
  return typeof operation === 'string' && operation ? operation : (log.target_id ?? 'processing');
};
const runSucceeded = (log: MeActivity): boolean => log.details.success === true;

// redesign R13: บทถัดไปของคอร์สแรกที่ลงทะเบียน = บทแรกที่มี Lab และยังไม่มีคะแนน ปุ่ม "เรียนต่อ" เป็นปุ่มหลักปุ่มเดียวของหน้า
// ใช้รายการบทกับงานที่ส่งของตัวเอง (API เดียวกับหน้าคอร์ส R7) ไม่เพิ่ม endpoint
function ContinueLesson({ course }: { course: Course }) {
  const loaded = useLoaded(
    () => Promise.all([listLessons(course.id), listSubmissionSummaries('mine')]),
    'โหลดบทถัดไปไม่สำเร็จ',
  );
  if (!loaded.data) return null;
  const [lessons, rows] = loaded.data;
  const scored = new Set(rows.filter((row) => row.courseId === course.id && row.bestScore !== null).map((row) => row.lessonId));
  const labs = lessons.filter((lesson) => lesson.activitySummary);
  const done = labs.filter((lesson) => scored.has(lesson.id)).length;
  const next = labs.find((lesson) => !scored.has(lesson.id));
  const pct = labs.length ? Math.round((done / labs.length) * 100) : 0;
  return (
    <div className="continue-lesson">
      <div>
        <span className="eyebrow">{next ? 'บทถัดไป' : 'ส่งครบทุก Lab แล้ว'} · {course.title}</span>
        {next ? (
          <>
            <h3>
              {next.position}. {next.title}
            </h3>
            {next.subtitle && <p>{next.subtitle}</p>}
          </>
        ) : (
          <h3>ทบทวนบทเรียนหรือทดลองต่อใน Lab ได้</h3>
        )}
        <div className="continue-progress" aria-hidden="true">
          <span style={{ width: `${pct}%` }} />
        </div>
        <small className="muted">
          ส่งแล้ว {done} จาก {labs.length} Lab
        </small>
      </div>
      {next ? (
        <Link className="btn primary" to={`/lessons/${next.id}`}>
          เรียนต่อ
          <ArrowRight size={16} />
        </Link>
      ) : (
        <Link className="btn secondary" to={`/courses/${course.id}`}>
          ดูคอร์ส
        </Link>
      )}
    </div>
  );
}

export default function DashboardPage() {
  const navigate = useNavigate();
  const summary = useLoaded(getMySummary, 'โหลดสรุปไม่สำเร็จ');
  const recentLoader = useCallback(
    () => listMyActivityPage({ limit: RECENT_RUNS, action: ['processing.run'], runs: true }),
    [],
  );
  const recent = useLoaded(recentLoader, 'โหลดการประมวลผลล่าสุดไม่สำเร็จ');
  const stats = summary.data;
  const courses = useLoaded(listCourses, 'โหลดคอร์สของคุณไม่สำเร็จ');
  const enrolled = (courses.data?.items ?? []).filter((course) => course.enrolled);

  return (
    <div className="page dashboard">
      <div className="page-heading">
        <div>
          <h1>Learning Dashboard</h1>
          <p>เรียนต่อจากงานเดิม หรือเลือกบทเรียนที่ต้องการทดลอง</p>
        </div>
        <div className="date-label">
          ความคืบหน้าการเรียน <GraduationCap size={20} />
        </div>
      </div>
      <div className="dashboard-grid">
        <div className="dashboard-primary">
          <section className="panel">
            <div className="section-title">
              <div>
                <h2>เส้นทางการเรียน</h2>
                <p>ลำดับบทเรียนและความคืบหน้าของคุณ</p>
              </div>
            </div>
            {courses.loading && <p className="muted small" role="status">กำลังโหลด…</p>}
            {courses.error && (
              <p className="muted small" role="alert">
                {courses.error}
              </p>
            )}
            {enrolled[0] && <ContinueLesson key={enrolled[0].id} course={enrolled[0]} />}
            {enrolled.map((course) => {
              const [label, tone] = courseStatusBadge(course.status);
              return (
                <div className="management-row" key={course.id}>
                  <div className="course-icon blue">
                    <BookOpen size={20} />
                  </div>
                  <div>
                    <h3>
                      {course.title} <small className="muted">{course.code}</small>
                    </h3>
                    <p>{course.lessonCount} บทเรียน</p>
                  </div>
                  {course.status !== 'published' && <Badge tone={tone}>{label}</Badge>}
                  <Link className="btn secondary" to={`/courses/${course.id}`}>
                    เข้าเรียน
                  </Link>
                </div>
              );
            })}
            {courses.data && !enrolled.length && (
              <Empty
                icon={BookOpen}
                title="ยังไม่มีคอร์ส"
                action={
                  <Button onClick={() => navigate('/courses')}>
                    ดูคอร์สทั้งหมด
                  </Button>
                }
              >
                ยังไม่ได้ลงทะเบียนคอร์ส เลือกคอร์สที่สนใจในหน้า Courses ระหว่างนี้ทดลอง Workflow ได้ใน Lab
              </Empty>
            )}
            <Button kind="secondary" onClick={() => navigate('/lab')}>
              <Workflow size={16} />
              เปิด VIPER Lab
              <ArrowRight size={16} />
            </Button>
          </section>
        </div>
        <aside className="dashboard-aside">
          <section className="panel progress-panel">
            <div className="section-title">
              <h2>สรุปความคืบหน้า</h2>
              <BarChart3 size={18} />
            </div>
            <div className="stat-pair">
              <span>
                การประมวลผลที่สั่งรัน
                <strong>
                  {num(stats?.run_count)} <small>ครั้ง</small>
                </strong>
              </span>
              <span>
                Template ของฉัน
                <strong>
                  {num(stats?.template_count)} <small>รายการ</small>
                </strong>
              </span>
            </div>
            {summary.error && (
              <p className="muted small" role="alert">
                {summary.error}
              </p>
            )}
          </section>
          <section className="panel next-panel">
            <span className="tip-icon">
              <CircleHelp size={20} />
            </span>
            <h3>ลองเปลี่ยนทีละค่า</h3>
            <p>รันค่าเริ่มต้นก่อน แล้วปรับเพียงหนึ่งพารามิเตอร์ คุณจะเห็นชัดขึ้นว่าอะไรทำให้ผลลัพธ์เปลี่ยนไป</p>
            <button type="button" className="text-btn" onClick={() => navigate('/lab')}>
              ไปทดลอง
              <ArrowRight size={15} />
            </button>
          </section>
          <section className="panel recent-panel">
            <div className="section-title">
              <h2>การประมวลผลที่สั่งรันล่าสุด</h2>
              <History size={17} />
            </div>
            {recent.loading ? (
              <p className="muted small">กำลังโหลด…</p>
            ) : recent.error ? (
              <p className="muted small" role="alert">
                {recent.error}
              </p>
            ) : recent.data && recent.data.items.length > 0 ? (
              recent.data.items.map((log) => (
                <button key={log.id} type="button" className="recent-item" onClick={() => navigate('/lab')}>
                  <span className={cx('activity-dot', runSucceeded(log) && 'good')} />
                  <span>
                    <strong>{runTitle(log)}</strong>
                    <small>{runSucceeded(log) ? 'สำเร็จ' : 'ไม่สำเร็จ'}</small>
                    <small>{time(log.created_at)}</small>
                  </span>
                  <ChevronRight size={14} />
                </button>
              ))
            ) : (
              <p className="muted small">เมื่อคุณรันทดลอง ผลแต่ละรอบจะปรากฏที่นี่</p>
            )}
          </section>
        </aside>
      </div>
    </div>
  );
}
