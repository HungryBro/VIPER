// src/types.ts
import type { Node, Edge, Viewport } from 'reactflow'; 
import type { LearnerCriterion } from './platform/types';

export type NodeStatus = 'idle' | 'start' | 'running' | 'success' | 'fault';

export interface PortDef { 
  id: string; 
  label?: string 
}

export interface CustomNodeData {
  label: string;
  description?: string;
  status?: NodeStatus;
  
  onRunNode?: (id: string) => void;
  onCancelNode?: (id: string) => void;

  inputs?: PortDef[];
  outputs?: PortDef[];
  
  payload?: Record<string, any>; 

  [key: string]: any; 
}

export interface LogEntry {
  id: string;          
  timestamp: string;  
  type: 'info' | 'success' | 'error' | 'warning'; 
  message: string;     
  nodeId?: string;    
}

// Which lesson (if any) a Lab tab is bound to (T3b-2): 'answer' is the instructor's answer-key
// mode (the only one T3b-2 builds); 'lesson' is reserved for the learner's own Lab (T6).
// 'lesson' = Lab ของผู้เรียน (T6, บันทึก draft ที่ server) 'preview' = ผู้สอนลองดูแบบผู้เรียน (T6, ไม่บันทึกอะไร)
export interface LessonPanelData {
  version: number;
  instructionsMd: string;
  instructionsHtml: string;
  hintCount: number;
  openedHints: string[];
  /** เฉพาะ preview: คำใบ้ทั้งหมดจาก manager view (ผู้เรียนไม่เคยได้ field นี้) */
  allHints?: string[];
  allowedNodeTypes: string[];
  epochLimit: number | null;
  /** ชื่อเกณฑ์และน้ำหนัก (T6c) ; ไม่มีค่าเป้าหมาย แท็บเก่าใน localStorage อาจไม่มี field นี้ */
  criteria?: LearnerCriterion[];
  /** draft ถูกสร้างจาก Lab เวอร์ชันเก่า (T6): แสดงแถบให้เลือกเริ่มใหม่หรือทำต่อ */
  staleDraft?: { from: number; to: number };
  /** server ปรับ draft ตามสถานะโหนดล่าสุดของผู้สอน (ล็อก/แก้ได้/ซ่อน เปลี่ยน): แสดงข้อความแจ้งในแผง */
  adjusted?: boolean;
}

export interface LessonLabContext {
  mode: 'answer' | 'lesson' | 'preview';
  lessonId: string;
  lessonTitle: string;
  courseId: string;
  /** แผงโจทย์ของแท็บ lesson และ preview ; ไม่มีในโหมด answer */
  panel?: LessonPanelData;
}

export interface WorkflowTab {
  id: string;
  name: string;
  nodes: Node<CustomNodeData>[];
  edges: Edge[];
  viewport: Viewport;
  isDirty?: boolean;
  /** Set only for a tab opened from "เฉลยใน Lab" (T3b-2); absent for every ordinary Lab tab. */
  lessonContext?: LessonLabContext | null;
}
