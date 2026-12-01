// Starter ของผู้เรียนที่สร้างฝั่ง client จาก manager view (ใช้กับ "พรีวิวแบบผู้เรียน", T6a)
// กติกาเดียวกับ _starter_workflow ใน server/routers/lesson_activities.py: เก็บเฉพาะโหนด locked/editable
// ใส่ data.lesson_state, เส้นเชื่อมที่ปลายทั้งสองข้างยังอยู่ และ id ใหม่ `lesson-edge-N` (id เดิมอาจบอกใบ้โหนดที่ซ่อน)
// ถ้าแก้กติกาฝั่ง server ต้องแก้ที่นี่ด้วย: ui_checks_phase3.py เทียบสองฝั่งด้วย activity ตัวอย่าง
import type { WorkflowDocument } from '../lib/templateApi';
import type { NodeState } from './types';

const EDGE_KEYS = ['source', 'target', 'sourceHandle', 'targetHandle'] as const;

export function starterWorkflowOf(answer: WorkflowDocument, nodeStates: Record<string, NodeState>): WorkflowDocument {
  const shownIds = new Set<string>();
  const nodes = [];
  for (const node of answer.nodes) {
    const state = nodeStates[node.id] ?? 'hidden';
    if (state === 'locked' || state === 'editable') {
      const copy = JSON.parse(JSON.stringify(node));
      copy.data.lesson_state = state;
      shownIds.add(node.id);
      nodes.push(copy);
    }
  }
  const edges: WorkflowDocument['edges'] = [];
  for (const edge of answer.edges) {
    if (!shownIds.has(edge.source) || !shownIds.has(edge.target)) continue;
    const clean: Record<string, unknown> = {};
    for (const key of EDGE_KEYS) if (key in edge) clean[key] = (edge as Record<string, unknown>)[key];
    clean.id = `lesson-edge-${edges.length + 1}`;
    edges.push(clean as WorkflowDocument['edges'][number]);
  }
  return { version: 1, nodes, edges };
}
