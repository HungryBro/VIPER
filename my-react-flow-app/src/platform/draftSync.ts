// แปลงแท็บ Lab ของบท (T6a) เป็นเอกสาร draft ที่ส่ง PUT และเทียบว่า "โครงสร้าง" เปลี่ยนไหม
// ส่งเฉพาะสิ่งที่ผู้เรียนตั้งเอง (params, ไฟล์ input, ตำแหน่ง, เส้นเชื่อม) ไม่ส่งผลรัน/สถานะ: server ตัดผลรันอยู่แล้ว
// แต่การรันถี่ๆ ต้องไม่ทำให้เกิด PUT และเอกสารต้องไม่ใหญ่เกิน 1 MB เพราะรูปผลลัพธ์
// INPUT_KEYS ตรงกับ INPUT_KEYS ใน server/routers/lesson_activities.py
import type { Edge, Node } from 'reactflow';

import type { WorkflowDocument } from '../lib/templateApi';
import type { CustomNodeData } from '../types';

type RFNode = Node<CustomNodeData>;

const INPUT_KEYS: Record<string, string[]> = {
  'image-input': ['name', 'url', 'path', 'width', 'height'],
  'multi-image-input': ['dataset_images'],
  'yolo-dataset': ['annotations_by_image', 'class_names'],
  'classification-evaluation': ['evaluation_input_mode', 'evaluation_input', 'evaluation_input_name'],
};

function draftNode(node: RFNode) {
  const payload = (node.data?.payload ?? {}) as Record<string, unknown>;
  const kept: Record<string, unknown> = {};
  for (const key of INPUT_KEYS[node.type ?? ''] ?? []) if (key in payload) kept[key] = payload[key];
  const params = payload.params ?? node.data?.params;
  if (params && typeof params === 'object') kept.params = params;
  return {
    id: node.id,
    type: node.type,
    position: node.position,
    // lesson_state อยู่ใน signature (ผู้สอนเปลี่ยนล็อก/แก้ได้ต้องทำให้ต่าง) server ไม่เชื่อค่านี้ แค่ใช้บอกว่าปรับอะไรให้
    data: {
      ...(typeof node.data?.label === 'string' ? { label: node.data.label } : {}),
      ...(typeof node.data?.lesson_state === 'string' ? { lesson_state: node.data.lesson_state } : {}),
      payload: kept,
    },
  };
}

export function draftWorkflowOf(nodes: RFNode[], edges: Edge[]): WorkflowDocument {
  return {
    version: 1,
    nodes: nodes.map(draftNode) as unknown as WorkflowDocument['nodes'],
    edges: edges.map((edge) => {
      const clean: Record<string, unknown> = { id: edge.id, source: edge.source, target: edge.target };
      if (edge.sourceHandle != null) clean.sourceHandle = edge.sourceHandle;
      if (edge.targetHandle != null) clean.targetHandle = edge.targetHandle;
      return clean;
    }) as unknown as WorkflowDocument['edges'],
  };
}

/** ลายเซ็นของโหนดเดียวโดยไม่รวมตำแหน่ง: ใช้ตัดสินว่าโหนดที่ server ส่งมาเหมือนที่อยู่บน canvas ไหม (เหมือนก็คงตัวเดิมไว้ ผลรันไม่หาย) */
export const nodeSignature = (node: RFNode): string => JSON.stringify({ ...draftNode(node), position: null });

export const draftSignature = (nodes: RFNode[], edges: Edge[]): string => JSON.stringify(draftWorkflowOf(nodes, edges));

/**
 * ผลของ PUT draft: server แทนโหนด locked ด้วยค่าเฉลยและเติมโหนด locked ที่หายกลับมา
 * คืนโหนดชุดใหม่เมื่อมีโหนด locked ที่ต้องเปลี่ยน (โหนดอื่นคงตัวเดิมทั้งก้อน ผลรันจึงไม่หาย) ไม่ต้องเปลี่ยนคืน null
 */
export function mergeServerLocked(current: RFNode[], server: WorkflowDocument): RFNode[] | null {
  let changed = false;
  const byId = new Map(current.map((node) => [node.id, node]));
  const next = [...current];
  for (const node of server.nodes as RFNode[]) {
    if (node.data?.lesson_state !== 'locked') continue;
    const mine = byId.get(node.id);
    if (mine && mine.type === node.type && JSON.stringify(draftNode(mine).data) === JSON.stringify(draftNode(node).data)) continue;
    changed = true;
    const replacement = { ...node, position: mine?.position ?? node.position ?? { x: 0, y: 0 } } as RFNode;
    const index = next.findIndex((candidate) => candidate.id === node.id);
    if (index >= 0) next[index] = replacement;
    else next.push(replacement);
  }
  return changed ? next : null;
}
