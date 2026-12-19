// หน้าแรกของผู้เยี่ยมชม (ย้ายจาก GuestHome ใน mockup) ส่วนคอร์สยังว่างจนกว่าจะมีข้อมูลคอร์ส (T18/T19)
// redesign R13: ส่วน "คอร์สที่เปิดสอน" โหลดคอร์สจริงจาก /api/courses (เดิมเขียน Empty ตายตัว)
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BookOpen,
  GraduationCap,
  Library,
  LogIn,
  ShieldCheck,
  Workflow,
} from 'lucide-react';

import { useAuth } from '../../auth/AuthContext';
import { listCourses } from '../../lib/learningApi';
import { useLoaded } from '../useLoaded';
import { CourseCard } from './CoursesPage';
import { Badge, Empty } from '../ui';
import homeDetection from '../assets/home-detection.jpg';

const GUEST_COURSES = 3;

export default function GuestHome() {
  const { error } = useAuth();
  const courses = useLoaded(listCourses, 'โหลดรายการคอร์สไม่สำเร็จ');
  const shown = (courses.data?.items ?? []).slice(0, GUEST_COURSES);
  return (
    <div className="page guest-home">
      {error && (
        <p className="auth-error" role="alert">
          {error}
        </p>
      )}
      <div className="page-heading">
        <div>
          {/* redesign R13: จอแคบย่อส่วนหลังของชื่อเป็นบรรทัดรอง ชื่อเต็มเหมือนเดิม */}
          <h1>
            VIPER <span className="guest-title-rest"><span className="guest-title-dash">- </span>Image Processing Learning Platform</span>
          </h1>
        </div>
        <Badge tone="blue">
          <GraduationCap size={14} />
          เรียนรู้ด้วย Workflow
        </Badge>
      </div>
      <section className="continue-card guest-welcome-card">
        <div className="continue-copy">
          <Badge tone="blue">ฝึกปฏิบัติ</Badge>
          <h2>
            ฝึกประมวลผลภาพ
            <br />
            ด้วย Workflow
          </h2>
          <p>
            เลือกคอร์สที่เปิดสอน ดูรายชื่อบทเรียน
            <br />
            เข้าสู่ระบบและลงทะเบียนเมื่อต้องการอ่านเนื้อหาเต็ม ใช้ Lab หรือส่งงาน
          </p>
          <div className="guest-hero-actions">
            <Link className="btn primary" to="/courses">
              <BookOpen size={16} />
              ดูคอร์ส
              <ArrowRight size={16} />
            </Link>
            <Link className="btn secondary" to="/templates">
              <Library size={16} />
              สำรวจ Template
            </Link>
          </div>
        </div>
        <div className="guest-lab-preview" aria-hidden="true">
          <div className="guest-lab-toolbar">
            <Workflow size={15} />
            <strong>VIPER Lab</strong>
            <span>Object Detection</span>
          </div>
          <div className="guest-lab-canvas">
            <img src={homeDetection} alt="" />
          </div>
          <div className="guest-lab-caption">
            <span className="tiny-dot" />
            ตัวอย่างผลตรวจจับวัตถุ
          </div>
        </div>
      </section>
      <section className="guest-lessons">
        <div className="section-title">
          <div>
            <h2>คอร์สที่เปิดสอน</h2>
            <p>ดูรายละเอียดและรายชื่อบทเรียนได้ ลงทะเบียนเพื่อเปิดเนื้อหาเต็ม</p>
          </div>
          <Link className="text-btn" to="/courses">
            ดูทั้งหมด
            <ArrowRight size={15} />
          </Link>
        </div>
        {courses.loading && <p className="muted small" role="status">กำลังโหลด...</p>}
        {courses.error && <p className="muted small" role="alert">{courses.error}</p>}
        {shown.length > 0 && (
          <div className="course-catalog-grid">
            {shown.map((course) => (
              <CourseCard key={course.id} course={course} />
            ))}
          </div>
        )}
        {courses.data && !shown.length && (
          <Empty icon={BookOpen} title="ยังไม่มีคอร์สที่เปิดสอน">
            คอร์สที่เปิดสอนจะแสดงที่นี่
          </Empty>
        )}
      </section>
      <section className="panel guest-account-callout">
        <span className="course-icon blue">
          <ShieldCheck size={22} />
        </span>
        <div>
          <h2>เก็บความคืบหน้าและผลงานของคุณ</h2>
          <p>เข้าสู่ระบบเพื่อใช้ Lab บันทึก Template ส่งงาน และรับฟีดแบคจากผู้สอน</p>
        </div>
        <Link className="btn secondary" to="/login">
          <LogIn size={15} />
          เข้าสู่ระบบ
        </Link>
      </section>
    </div>
  );
}
