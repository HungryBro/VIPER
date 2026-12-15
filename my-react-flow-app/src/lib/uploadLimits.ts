// ขนาดไฟล์สูงสุดที่ admin ตั้งไว้ (D2) จาก GET /api/upload-limits หน้าเว็บใช้เตือนก่อนส่งและแสดงในข้อความ server ตัดสินจริงอีกครั้ง
import { useEffect, useState } from 'react';

import { apiFetch } from './http';

export type UploadLimits = { lesson_file_mb: number; lesson_dataset_mb: number; template_cover_mb: number };

// ค่าเริ่มต้นของ server (server/platform_settings.py) ใช้ระหว่างโหลดหรือเมื่อโหลดไม่ได้
export const DEFAULT_UPLOAD_LIMITS: UploadLimits = { lesson_file_mb: 20, lesson_dataset_mb: 200, template_cover_mb: 5 };

export const MB = 1024 * 1024;

export async function getUploadLimits(): Promise<UploadLimits> {
  const response = await apiFetch('/api/upload-limits');
  if (!response.ok) throw new Error('โหลดขนาดไฟล์สูงสุดไม่สำเร็จ');
  return response.json();
}

export function useUploadLimits(): UploadLimits {
  const [limits, setLimits] = useState(DEFAULT_UPLOAD_LIMITS);
  useEffect(() => {
    let active = true;
    getUploadLimits().then((value) => active && setLimits(value), () => undefined);
    return () => {
      active = false;
    };
  }, []);
  return limits;
}
