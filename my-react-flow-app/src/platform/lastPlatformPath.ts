// หน้าล่าสุดของแพลตฟอร์มก่อนเข้า /lab (pathname + search) ให้ปุ่มย้อนกลับในหัว Lab กลับไปที่เดิมแทนที่จะไป Dashboard
// เก็บใน module (ไม่ใช่ history) เพราะ /lab อยู่นอก Layout และ editor ถูกเก็บ mount ไว้ การสลับแท็บ workflow ใน Lab จึงไม่กระทบ
// ล้างตอน logout/เปลี่ยนบัญชี (App.tsx จุดเดียวกับ labBridge.clear())
let last: string | null = null;

// /lab ทุกชนิดและ /login ไม่เก็บ: กลับไปแล้วจะวนหรือเด้งออก
const IGNORED = /^\/(lab|login)(\/|$)/;

export function rememberPlatformPath(pathname: string, search: string): void {
  if (IGNORED.test(pathname)) return;
  last = pathname + search;
}

export const lastPlatformPath = (): string | null => last;

export function clearLastPlatformPath(): void {
  last = null;
}
