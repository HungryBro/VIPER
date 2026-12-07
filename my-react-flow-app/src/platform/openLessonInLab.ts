// เปิด Lab ของบทใน /lab (T6): ผู้เรียนเปิดโหมด 'lesson' (draft จาก server) ผู้สอนเปิดโหมด 'preview' (ไม่บันทึกอะไร)
// ใช้ labBridge.pushAnswer ทางเดียวกับ openAnswerInLab (T3b-2) ไม่มีกลไกเปิดแยกใหม่
import type { NavigateFunction } from 'react-router-dom';

import {
  getLessonActivity,
  getLessonDraft,
  getLessonLearnerActivity,
  ManagerViewError,
} from '../lib/learningApi';
import { labBridge } from './labBridge';
import { starterWorkflowOf } from './starterWorkflow';
import type { LessonActivityDetail } from './types';

type Params = { lessonId: string; lessonTitle: string; courseId: string };

// "พรีวิวแบบผู้เรียน": starter สร้างฝั่ง client จาก manager view แสดงคำใบ้ทั้งหมด ไม่เรียก draft หรือ hints/next เลย
export function openPreviewInLab(navigate: NavigateFunction, params: Params, activity: LessonActivityDetail): void {
  const starter = starterWorkflowOf(activity.answerWorkflow, activity.nodeStates);
  // กติกาเดียวกับ learner view ของ server: บอกชนิดโหนดเฉพาะที่ผู้เรียนเห็นหรือเพิ่มเองได้
  const knownTypes = new Set<string>([...activity.allowedNodeTypes, ...starter.nodes.map((node) => String(node.type))]);
  labBridge.pushAnswer({
    template: { name: params.lessonTitle, workflow: starter },
    lessonContext: {
      mode: 'preview',
      ...params,
      panel: {
        version: activity.version,
        instructionsMd: activity.instructionsMd,
        instructionsHtml: activity.instructionsHtml,
        hintCount: activity.hints.length,
        openedHints: [],
        allHints: activity.hints,
        // พรีวิวแบบผู้เรียน: ตัดให้เหลือเท่าที่ผู้เรียนได้รับ
        criteria: activity.criteria.filter((item) => item.weight > 0).map(({ id, kind, metric, weight, nodeType }) => ({
          id, kind, metric, weight, nodeType: nodeType && knownTypes.has(nodeType) ? nodeType : null,
        })),
        allowedNodeTypes: activity.allowedNodeTypes,
        epochLimit: activity.epochLimit,
      },
    },
  });
  navigate('/lab');
}

export async function openLessonInLab(navigate: NavigateFunction, params: Params): Promise<void> {
  try {
    const [activity, draft] = await Promise.all([getLessonLearnerActivity(params.lessonId), getLessonDraft(params.lessonId)]);
    labBridge.pushAnswer({
      // draft ใน server ชนะแท็บเก่าใน localStorage (LabPage เทียบแล้วแทนถ้าต่างกัน)
      template: { name: params.lessonTitle, workflow: draft.workflow },
      lessonContext: {
        mode: 'lesson',
        ...params,
        panel: {
          version: activity.version,
          instructionsMd: activity.instructionsMd,
        instructionsHtml: activity.instructionsHtml,
          hintCount: activity.hintCount,
          openedHints: draft.openedHints,
          adjusted: draft.adjusted,
          criteria: activity.criteria,
          allowedNodeTypes: activity.allowedNodeTypes,
          epochLimit: activity.epochLimit,
          // draft เก่ากว่าเวอร์ชันของ Lab ตอนนี้ (ผู้สอนแก้เฉลยหลังผู้เรียนเริ่มทำ)
          ...(draft.activityVersion < activity.version ? { staleDraft: { from: draft.activityVersion, to: activity.version } } : {}),
        },
      },
    });
    navigate('/lab');
  } catch (err) {
    if (!(err instanceof ManagerViewError)) throw err;
    // ผู้จัดการคอร์สไม่ใช่ผู้เรียน: ไม่มี draft ให้ใช้ ดูแบบพรีวิวแทน
    const detail = await getLessonActivity(params.lessonId);
    if (!detail) throw new Error('บทนี้ยังไม่มี Lab');
    openPreviewInLab(navigate, params, detail);
  }
}
