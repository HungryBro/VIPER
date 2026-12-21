// Dashboard ผู้สอน (can_teach) T17 ย้ายจาก InstructorDashboard ของ mockup v2
// จำนวนและรายการคอร์สมาจาก learningApi (listManagedCourses) ส่วนการส่งงานยังไม่มีระบบ "งานที่รอตรวจ" จึงเป็น 0
// R17: ระบบส่งงานมีแล้ว "งานที่รอตรวจ" นับจาก listSubmissionSummaries('teaching') สถานะ queued/running และมีแผงงานส่งล่าสุด
// Template ของฉันมาจาก /api/me/summary
import { Link, useNavigate } from 'react-router-dom';
import { AlertTriangle, ArrowRight, BookOpen, CheckCheck, FileText, Library } from 'lucide-react';

import { listManagedCourses, listSubmissionSummaries } from '../../lib/learningApi';
import { getMySummary } from '../../lib/meApi';
import { Stat } from '../DashboardParts';
import { courseStatusBadge, type SubmissionStatus } from '../types';
import { num, useLoaded } from '../useLoaded';
import { Badge, Button, Empty, time } from '../ui';

const SHOWN_COURSES = 5;
const SHOWN_SUBMISSIONS = 5;
const SUBMISSION_STATUS: Record<SubmissionStatus, [string, string]> = {
  queued: ['รอคิวตรวจ', 'blue'],
  running: ['กำลังตรวจ', 'blue'],
  done: ['ตรวจแล้ว', 'teal'],
  failed: ['ตรวจไม่สำเร็จ', 'neutral'],
};

export default function InstructorDashboard() {
  const navigate = useNavigate();
  const summary = useLoaded(getMySummary, 'โหลดสรุปไม่สำเร็จ');
  const courses = useLoaded(listManagedCourses, 'โหลดคอร์สที่สอนไม่สำเร็จ');
  const submissions = useLoaded(() => listSubmissionSummaries('teaching'), 'โหลดงานที่ส่งไม่สำเร็จ');
  const pending = submissions.data ? submissions.data.filter((row) => row.status === 'queued' || row.status === 'running').length : null;
  const recent = [...(submissions.data ?? [])]
    .sort((a, b) => Date.parse(b.lastSubmittedAt) - Date.parse(a.lastSubmittedAt))
    .slice(0, SHOWN_SUBMISSIONS);
  const latest = [...(courses.data?.items ?? [])]
    .sort((a, b) => Date.parse(b.updatedAt) - Date.parse(a.updatedAt))
    .slice(0, SHOWN_COURSES);

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <h1>Instructor Dashboard</h1>
          <p>จัดการคอร์ส ตรวจงานที่ส่ง และให้ฟีดแบคแก่ผู้เรียนของคุณ</p>
        </div>
        {/* R17: งานหลักของผู้สอนคือคอร์สและงานที่ส่ง Template จึงเป็นปุ่มรอง */}
        <Button kind="secondary" onClick={() => navigate('/templates')}>
          <Library size={17} />
          จัดการ Template
          <ArrowRight size={16} />
        </Button>
      </div>
      <div className="overview-stats">
        <Stat label="คอร์สของคุณ" value={num(courses.data?.items.length)} icon={BookOpen} to="/teach" />
        {/* รอระบบส่งงาน: ช่องนี้เป็น 0 คงที่ ไม่ได้มาจาก API (R17: นับจากงานที่ส่งแล้ว) */}
        <Stat label="งานที่รอตรวจ" value={num(pending)} icon={FileText} to="/submissions" />
        <Stat label="Template ของฉัน" value={num(summary.data?.template_count)} icon={CheckCheck} to="/templates" />
      </div>
      {summary.error && (
        <p className="muted small" role="alert">
          {summary.error}
        </p>
      )}
      <div className="dashboard-grid teach-dashboard-grid">
      {/* R17: รายการคอร์สเป็นแถบฟิล์มแบบเดียวกับรายการบทในหน้าคอร์ส */}
      <section className="panel course-lesson-list">
        <div className="section-title">
          <div>
            <h2>คอร์สของคุณ</h2>
            <p>คลิกจัดการเพื่อแก้ข้อมูลคอร์สและบทเรียน</p>
          </div>
          {latest.length > 0 && (
            <Link className="text-btn" to="/teach">
              ดูทั้งหมด
              <ArrowRight size={15} />
            </Link>
          )}
        </div>
        {courses.loading && <p className="muted small" role="status">กำลังโหลด…</p>}
        {courses.error && (
          <p className="muted small" role="alert">
            {courses.error}
          </p>
        )}
        {latest.map((course) => {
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
                <p>
                  {course.lessonCount} บทเรียน · {course.enrolledCount} ผู้ลงทะเบียน
                </p>
              </div>
              <Badge tone={tone}>{label}</Badge>
              <Link className="btn secondary" to={`/teach/${course.id}`}>
                จัดการ
              </Link>
            </div>
          );
        })}
        {courses.data && !latest.length && (
          <Empty
            icon={BookOpen}
            title="ยังไม่มีคอร์ส"
            action={
              <Link className="btn primary" to="/teach">
                ไปหน้าสอน
              </Link>
            }
          >
            ยังไม่มีคอร์ส สร้างคอร์สแรกได้ที่หน้าสอน
          </Empty>
        )}
      </section>
      <section className="panel recent-submissions" aria-labelledby="recent-submissions-title">
        <div className="section-title">
          <div>
            <h2 id="recent-submissions-title">งานส่งล่าสุด</h2>
            <p>งานที่ผู้เรียนส่งเข้ามาในคอร์สของคุณ</p>
          </div>
          {recent.length > 0 && (
            <Link className="text-btn" to="/submissions">
              ดูทั้งหมด
              <ArrowRight size={15} />
            </Link>
          )}
        </div>
        {submissions.error && (
          <p className="muted small" role="alert">
            {submissions.error}
          </p>
        )}
        {recent.length > 0 && (
          <ul className="recent-submission-list">
            {recent.map((row) => {
              const [label, tone] = SUBMISSION_STATUS[row.status];
              return (
                <li key={`${row.lessonId}-${row.userId}`}>
                  <div>
                    <strong>{row.userName}</strong>
                    <small className="muted">
                      {row.lessonTitle} · <span className="nowrap">{time(row.lastSubmittedAt)}</span>
                    </small>
                  </div>
                  <span className="recent-submission-score">{row.bestScore === null ? '–' : `${row.bestScore}/${row.maxScore}`}</span>
                  <Badge tone={tone}>
                    {row.status === 'failed' && <AlertTriangle size={13} aria-hidden="true" className="badge-warn-icon" />}
                    {label}
                  </Badge>
                </li>
              );
            })}
          </ul>
        )}
        {submissions.data && !recent.length && <p className="muted small">ยังไม่มีงานที่ส่งเข้ามา</p>}
      </section>
      </div>
    </div>
  );
}
