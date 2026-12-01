// สถานะการบันทึก draft อัตโนมัติของแท็บ lesson (T6a) แยกไฟล์จาก LessonLabPanel เพราะ fast refresh
export type DraftStatus =
  | { state: 'idle' }
  | { state: 'saving' }
  | { state: 'saved'; at: Date }
  | { state: 'error'; message: string };

export function draftStatusText(status: DraftStatus): string {
  if (status.state === 'saving') return 'กำลังบันทึก…';
  if (status.state === 'saved') return `บันทึกแล้ว ${status.at.toLocaleTimeString('th-TH', { hour: '2-digit', minute: '2-digit', second: '2-digit' })}`;
  if (status.state === 'error') return `บันทึกไม่สำเร็จ: ${status.message}`;
  return '';
}
