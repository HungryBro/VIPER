// สถานะโหนดในเฉลย (T4): แยกจาก AnswerPreview.tsx เพราะไฟล์ component ส่งออกได้แค่ component (react-refresh)
import type { NodeState } from './types';

const STATUS_ORDER: NodeState[] = ['hidden', 'locked', 'editable'];

/** ซ่อน → แสดงแบบล็อก → แสดงแบบแก้ได้ → วนกลับซ่อน */
export function nextNodeState(state: NodeState): NodeState {
  return STATUS_ORDER[(STATUS_ORDER.indexOf(state) + 1) % STATUS_ORDER.length];
}
