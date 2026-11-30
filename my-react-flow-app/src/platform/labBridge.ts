// สะพานส่ง template จากหน้า Templates ไป editor ของ /lab (T13)
// LabPage อาจยังไม่ mount (ผู้ใช้ยังไม่เคยเปิด /lab) หรือ mount ค้างอยู่แต่ซ่อน จึงเก็บเป็น module store
// แล้วให้ LabPage อ่านด้วย useSyncExternalStore: take() ล้างค่าทันทีที่อ่าน จึงเปิดแท็บเดียวแม้ StrictMode เรียก effect ซ้ำ
import type { TemplateDetail } from '../lib/templateApi';
import type { LessonLabContext } from '../types';

let pending: TemplateDetail | null = null;
const listeners = new Set<() => void>();

const emit = () => listeners.forEach((listener) => listener());

// ทางส่งที่สอง (T3b-2): เปิด /lab ผูกกับบท ("เฉลยใน Lab") แยกจาก push/take เดิมข้างบนโดยสิ้นเชิง
// (หน้า Templates/Profile ยังส่ง TemplateDetail ธรรมดาทางเดิมได้เหมือนเดิมทุกอย่าง) ไม่มี template
// (ยังไม่มีเฉลยของบทนี้) ส่งเป็น null ได้ LabPage จะเปิดแท็บเปล่าผูกกับบทแทน
// workflow เป็นชนิดเดียวกับ TemplateDetail.workflow แต่ AnswerTemplateView ของ server ไม่มี field
// อื่นของ Template (owner, visibility, ...) จึงไม่ใช้ TemplateDetail เต็มตรงนี้
export type AnswerBridgeTemplate = { name: string; workflow: TemplateDetail['workflow'] };
export type AnswerBridgePayload = { template: AnswerBridgeTemplate | null; lessonContext: LessonLabContext };

let pendingAnswer: AnswerBridgePayload | null = null;

export const labBridge = {
  push(template: TemplateDetail): void {
    pending = template;
    emit();
  },
  take(): TemplateDetail | null {
    const taken = pending;
    if (taken) {
      pending = null;
      emit();
    }
    return taken;
  },
  // ล้างค่าที่ค้าง (เช่น ตอน logout หรือเปลี่ยนบัญชี) ผู้ใช้คนถัดไปจะไม่ได้ template ของคนก่อน
  clear(): void {
    if (pending) {
      pending = null;
      emit();
    }
    if (pendingAnswer) {
      pendingAnswer = null;
      emit();
    }
  },
  peek: (): TemplateDetail | null => pending,
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  pushAnswer(payload: AnswerBridgePayload): void {
    pendingAnswer = payload;
    emit();
  },
  takeAnswer(): AnswerBridgePayload | null {
    const taken = pendingAnswer;
    if (taken) {
      pendingAnswer = null;
      emit();
    }
    return taken;
  },
  peekAnswer: (): AnswerBridgePayload | null => pendingAnswer,
};
