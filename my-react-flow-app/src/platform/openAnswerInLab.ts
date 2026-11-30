// เปิดโหมดเฉลยของบทใน /lab (T3b-2): ใช้ร่วมกันระหว่าง TeachPage (ปุ่ม "เฉลยใน Lab" ของแต่ละแถวบท)
// และ LessonLabDesigner (ปุ่ม "สร้าง/แก้เฉลยใน Lab", T4) กลไกเดียวกันทั้งสองที่ ห้ามมีจุดเปิดแยกใหม่
import type { NavigateFunction } from 'react-router-dom';

import { getAnswerTemplate } from '../lib/learningApi';
import { labBridge } from './labBridge';

export async function openAnswerInLab(
  navigate: NavigateFunction,
  params: { lessonId: string; lessonTitle: string; courseId: string },
): Promise<void> {
  const detail = await getAnswerTemplate(params.lessonId);
  labBridge.pushAnswer({
    template: detail ? { name: detail.name, workflow: detail.workflow } : null,
    lessonContext: { mode: 'answer', lessonId: params.lessonId, lessonTitle: params.lessonTitle, courseId: params.courseId },
  });
  navigate('/lab');
}
