// แบนชั่วคราวที่เลยเวลาแล้วไม่นับว่าแบน แม้ข้อมูลที่โหลดมาจะยังบอกว่า banned
import { useEffect, useState } from 'react';
import type { AdminUser } from '../lib/adminApi';

export const isBanned = (user: AdminUser): boolean =>
  user.status === 'banned' && (!user.banned_until || Date.parse(user.banned_until) > Date.now());

/** วาดใหม่เมื่อแบนอันที่ใกล้ที่สุดครบเวลา หน้าที่เปิดค้างไว้จึงไม่บอกว่า "ถูกแบน" ต่อ */
export function useBanExpiry(users: AdminUser[]): void {
  const [, setTick] = useState(0);
  useEffect(() => {
    const ends = users.filter(isBanned).map((user) => (user.banned_until ? Date.parse(user.banned_until) : Infinity));
    const next = Math.min(...ends);
    if (next === Infinity) return;
    // setTimeout รับได้ไม่เกินราว 24 วัน เกินนั้นจะยิงทันที
    const timer = window.setTimeout(() => setTick((tick) => tick + 1), Math.min(next - Date.now() + 500, 2 ** 31 - 1));
    return () => window.clearTimeout(timer);
  });
}
