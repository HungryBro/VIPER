// Context ที่ LabPage ครอบ FlowCanvas ด้วย (T3b-2): ไม่ใช่ null เฉพาะแท็บโหมดเฉลยที่ active อยู่
// โหนด input อ่านค่านี้เพื่อสลับไปใช้ไฟล์ของบท (listLessonAssets/uploadLessonAsset) แทน /api/upload
// นอกโหมดเฉลยค่าเป็น null เสมอ และโหนดต้องทำงานเหมือนเดิมทุกบรรทัด
import { createContext, useContext } from 'react';
import type { LessonLabContext as LessonLabContextValue } from '../types';

export const LessonLabReactContext = createContext<LessonLabContextValue | null>(null);

export const useLessonLabContext = (): LessonLabContextValue | null => useContext(LessonLabReactContext);
