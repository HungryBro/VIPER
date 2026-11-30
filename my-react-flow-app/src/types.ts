// src/types.ts
import type { Node, Edge, Viewport } from 'reactflow'; 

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
export interface LessonLabContext {
  mode: 'answer' | 'lesson';
  lessonId: string;
  lessonTitle: string;
  courseId: string;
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
