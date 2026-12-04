// ข้อความตัวเลขของผลตรวจ แยกไฟล์จากคอมโพเนนต์เพราะ fast refresh

// ปัดลง: 84.96 ต้องไม่แสดงเป็น 85% ในแถบสีเหลือง
export const percentText = (pct: number): string => `${Math.floor(pct * 10 + 1e-6) / 10}%`;

export function rawText(raw: number | string | null): string {
  if (raw === 'inf') return '∞';
  if (typeof raw !== 'number') return String(raw ?? '–');
  return String(Math.round(raw * 10000) / 10000);
}
