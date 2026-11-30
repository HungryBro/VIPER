// "เปิดใน Lab" (T13): POST /api/templates/{id}/load ครั้งเดียวต่อการกด (เกิด log template.load)
// แล้วส่ง detail ให้ LabPage ผ่าน labBridge และไปที่ /lab
import { useCallback, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { useAuth } from '../auth/AuthContext';
import { loadPlatformTemplate, type TemplateSummary } from '../lib/templateApi';
import { getAnswerTemplate } from '../lib/learningApi';
import { loginPathFor } from './safeNext';
import { labBridge } from './labBridge';
import { useToast } from './toast';

export function useOpenInLab(): { openInLab: (template: TemplateSummary) => Promise<void>; openingId: number | null } {
  const navigate = useNavigate();
  const notify = useToast();
  const { user } = useAuth();
  const [openingId, setOpeningId] = useState<number | null>(null);
  const busy = useRef(false);

  const openInLab = useCallback(
    async (template: TemplateSummary) => {
      // ผู้เยี่ยมชม: Lab ต้อง login (POST /load ก็ต้อง login) พาไป /login?next=/lab
      if (!user) {
        void template;
        navigate(loginPathFor('/lab'));
        return;
      }
      if (busy.current) return;
      busy.current = true;
      setOpeningId(template.id);
      try {
        // Template เฉลยของบท (T3b-2, plan ข้อ 36): เปิดโหมดเฉลยเสมอ ไม่ใช่ loadPlatformTemplate ปกติ
        // (ปุ่มนี้ถูกปิดไว้แล้วตั้งแต่บทถูกลบ ตรงนี้กันไว้อีกชั้นเฉยๆ)
        if (template.kind === 'lesson_answer' && template.lesson && !template.lesson.deleted) {
          const { lesson_id, course_id, lesson_title } = template.lesson;
          const lessonId = String(lesson_id);
          const detail = await getAnswerTemplate(lessonId);
          labBridge.pushAnswer({
            template: detail ? { name: detail.name, workflow: detail.workflow } : null,
            lessonContext: { mode: 'answer', lessonId, lessonTitle: lesson_title ?? '', courseId: String(course_id) },
          });
        } else {
          labBridge.push(await loadPlatformTemplate(template.id));
        }
        navigate('/lab');
      } catch (err) {
        notify(err instanceof Error ? err.message : 'เปิด Template ใน Lab ไม่สำเร็จ');
      } finally {
        busy.current = false;
        setOpeningId(null);
      }
    },
    [navigate, notify, user],
  );

  return { openInLab, openingId };
}
