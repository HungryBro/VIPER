// ส่ง draft ตอนออกจากหน้า (T6): fetch แบบ keepalive ให้เบราว์เซอร์ส่งต่อแม้หน้าถูกปิด
// ใช้ fetch ไม่ใช่ sendBeacon เพราะ beacon ส่งได้แค่ POST แต่ endpoint draft เป็น PUT
// keepalive มีเพดานรวม 64 KB ต่อเบราว์เซอร์ จึงจำกัดที่ 60 KB: ใหญ่กว่านี้ผู้เรียกต้องถามผู้ใช้แทน
import type { WorkflowDocument } from './templateApi';
import { apiUrl } from './http';

export const KEEPALIVE_LIMIT_BYTES = 60 * 1024;

export function draftBody(workflow: WorkflowDocument): { body: string; bytes: number } {
  const body = JSON.stringify({ workflow });
  return { body, bytes: new TextEncoder().encode(body).length };
}

export function sendDraftKeepalive(lessonId: string, body: string): void {
  void fetch(apiUrl(`/api/lessons/${encodeURIComponent(lessonId)}/draft`), {
    method: 'PUT',
    keepalive: true,
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body,
  }).catch(() => {
    // หน้ากำลังปิด: ไม่มีที่แสดงข้อผิดพลาด ครั้งหน้าที่เปิดจะได้ draft ล่าสุดที่ server มี
  });
}
