// ไฟล์ input ของบท: อัปโหลดแบบไม่สร้างไฟล์ซ้ำ (จุดตรวจ 3 ข้อ 5)
// แยกจาก learningApi.ts เพื่อให้เรียก listLessonAssets/uploadLessonAsset ตัวเดียวกับโหนด (ui_checks mock ไฟล์นั้นทั้งไฟล์)
import { listLessonAssets, uploadLessonAsset } from './learningApi';
import type { LessonAsset } from '../platform/types';

// มีไฟล์ของบทชื่อและขนาดเท่ากันอยู่แล้วให้ใช้ตัวเดิม ; ไฟล์ที่ซ่อนจากผู้เรียนใช้ไม่ได้ เพราะโหนด input ต้องแสดงให้ผู้เรียนเห็น
// shortcut: เทียบแค่ชื่อกับขนาด ไม่เทียบเนื้อไฟล์ ; ถ้าต้องแยกไฟล์ต่างเนื้อที่ขนาดเท่ากัน ให้ server เก็บ hash
export async function findOrUploadLessonAsset(lessonId: string, file: File): Promise<LessonAsset> {
  const existing = (await listLessonAssets(lessonId)).find((asset) => (
    asset.fileUrl && !asset.hiddenFromLearners && asset.source === 'upload'
    && asset.name === file.name && asset.size === file.size
  ));
  return existing ?? uploadLessonAsset(lessonId, file);
}
