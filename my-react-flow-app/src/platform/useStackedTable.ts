// redesign R15: จอแคบ (≤ 699px) ตารางเป็นการ์ด แต่ละช่องมีป้ายจากหัวตาราง (data-label) ; CSS อยู่ใน styles/Brand.css
// ตั้งป้ายหลัง render ทุกครั้ง (แถวเปลี่ยนตามตัวกรองและการโหลด) ตารางเดิมไม่ต้องแก้ทีละช่อง
import { useLayoutEffect, useRef } from 'react';

export function useStackedTable() {
  const ref = useRef<HTMLTableElement>(null);
  useLayoutEffect(() => {
    const table = ref.current;
    if (!table) return;
    const heads = [...table.querySelectorAll('thead th')].map((th) => th.textContent?.trim() ?? '');
    table.querySelectorAll('tbody tr').forEach((row) => {
      [...row.children].forEach((cell, index) => cell.setAttribute('data-label', heads[index] ?? ''));
    });
  });
  return ref;
}
