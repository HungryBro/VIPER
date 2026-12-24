// พรีวิวเฉลยแบบอ่านอย่างเดียวสำหรับหน้าออกแบบ Lab ของบท (T4)
// ใช้ React Flow ตรงๆ (nodesDraggable/nodesConnectable ปิด, ไม่ต้องรัน) กับโหนดพรีวิวตัวเดียวที่
// แสดง label จาก nodeCatalog และป้ายสถานะ — ห้ามใช้ component ของโหนดจริง (ImageInputNode ฯลฯ)
// เพราะต้องมี RunProvider/context ของ Lab ที่หน้านี้ไม่มี
import { memo, useMemo } from 'react';
import ReactFlow, { Background, Handle, Position, type Edge, type Node, type NodeProps } from 'reactflow';
import 'reactflow/dist/style.css';

import { defaultEdgeOptions } from '../lib/flowConfig';
import { nodeSpec } from '../lib/nodeCatalog';
import { compactPositions, layeredPositions, PREVIEW_LAYOUT } from './compactPositions';
import type { AnswerNode } from './criteria';
import type { NodeState } from './types';
import { Badge, type BadgeTone } from './ui';
import './styles/AnswerPreview.css';

const STATUS_LABEL: Record<NodeState, string> = { hidden: 'ซ่อน', locked: 'แสดงแบบล็อก', editable: 'แสดงแบบแก้ได้' };
const STATUS_TONE: Record<NodeState, BadgeTone> = { hidden: 'neutral', locked: 'blue', editable: 'teal' };

// สีของกลุ่มโหนด (ตรงกับ GROUP_PALETTE ของคลังใน Lab: fill = สีเส้นขอบ/หัว dark = สีชื่อบนหัวมืด) ไม่ใช้ component ของโหนดจริง
const GROUP_COLORS: Record<string, { border: string; title: string }> = {
  'Input': { border: '#0d9488', title: '#2dd4bf' },
  'Frequency Domain': { border: '#4d7c0f', title: '#a3e635' },
  'Feature Extraction': { border: '#16a34a', title: '#4ade80' },
  'Matching': { border: '#ea580c', title: '#fb923c' },
  'Object Alignment': { border: '#9333ea', title: '#c084fc' },
  'Classification': { border: '#db2777', title: '#f472b6' },
  'Evaluation': { border: '#d97706', title: '#fbbf24' },
  'Object Detection & XAI': { border: '#0891b2', title: '#22d3ee' },
  'Quality Assessment': { border: '#2563eb', title: '#60a5fa' },
  'Saver': { border: '#4b5563', title: '#9ca3af' },
};
const FALLBACK_COLORS = { border: '#4b5563', title: '#9ca3af' };

type PreviewNodeData = { label: string; group: string; state: NodeState; onCycle?: (id: string) => void };

const PreviewNode = memo(({ id, data }: NodeProps<PreviewNodeData>) => {
  // ไม่มี onCycle = อ่านอย่างเดียว (workflow ที่ผู้เรียนส่ง, T10b): ไม่ใช่ปุ่มและไม่มีป้ายสถานะ
  const readOnly = !data.onCycle;
  const cycle = () => data.onCycle?.(id);
  const colors = GROUP_COLORS[data.group] ?? FALLBACK_COLORS;
  return (
    <div
      role={readOnly ? undefined : 'button'}
      tabIndex={readOnly ? undefined : 0}
      aria-label={readOnly ? undefined : `${data.label}: ${STATUS_LABEL[data.state]} กดเพื่อเปลี่ยนสถานะ`}
      onClick={cycle}
      onKeyDown={(event) => {
        if (!readOnly && (event.key === 'Enter' || event.key === ' ')) {
          event.preventDefault();
          cycle();
        }
      }}
      className={`answer-preview-node answer-preview-node--${data.state}`}
      style={{ borderColor: colors.border, cursor: readOnly ? 'default' : undefined }}
    >
      {/* handle เริ่มต้นซ้าย/ขวา อ่านอย่างเดียว: ให้ React Flow วาดเส้นเชื่อมได้ ผู้ใช้ต่อเส้นเองไม่ได้ */}
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <Handle type="source" position={Position.Right} isConnectable={false} />
      <div className="answer-preview-node-head" style={{ color: colors.title }}>{data.label}</div>
      {!readOnly && (
        <div className="answer-preview-node-body">
          <Badge tone={STATUS_TONE[data.state]}>{STATUS_LABEL[data.state]}</Badge>
        </div>
      )}
    </div>
  );
});
PreviewNode.displayName = 'AnswerPreviewNode';

const NODE_TYPES = { answerPreview: PreviewNode };

export type PreviewWorkflowNode = { id: string; type?: string; position?: { x: number; y: number }; data?: { label?: string } };
export type PreviewWorkflowEdge = { id?: string; source: string; target: string };

export default function AnswerPreview({
  nodes: rawNodes,
  edges: rawEdges,
  nodeStates,
  onCycle,
  names,
}: {
  nodes: PreviewWorkflowNode[];
  edges: PreviewWorkflowEdge[];
  /** ไม่ส่งทั้งสองตัว = อ่านอย่างเดียว */
  nodeStates?: Record<string, NodeState>;
  onCycle?: (id: string) => void;
  /** ชื่อโหนดแบบเดียวกับเกณฑ์ (Q152) ; ไม่ส่ง = ใช้ label ของโหนด */
  names?: AnswerNode[];
}) {
  // จัดเฉพาะที่แสดง ตำแหน่งที่บันทึกในเฉลยไม่เปลี่ยน (Q160)
  const positions = useMemo(
    () => (PREVIEW_LAYOUT === 'layered'
      ? layeredPositions(rawNodes, rawEdges)
      // เฉลยเก่าบางชุดไม่มี position ต่อโหนด (ข้อมูลก่อนมี canvas จริง) จัดเรียงเป็นตารางกันพรีวิวล่ม
      : compactPositions(rawNodes.map((node, index) => node.position ?? { x: (index % 3) * 220, y: Math.floor(index / 3) * 140 }))),
    [rawNodes, rawEdges],
  );
  const nodes = useMemo<Node<PreviewNodeData>[]>(
    () =>
      rawNodes.map((node, index) => ({
        id: node.id,
        type: 'answerPreview',
        position: positions[index],
        data: {
          label: names?.find((item) => item.id === node.id)?.name || node.data?.label || nodeSpec(node.type)?.label || node.type || node.id,
          group: nodeSpec(node.type)?.group ?? '',
          state: nodeStates ? (nodeStates[node.id] ?? 'hidden') : 'editable',
          onCycle,
        },
      })),
    [rawNodes, positions, nodeStates, onCycle, names],
  );

  // ทิ้ง sourceHandle/targetHandle ของเฉลย (โหนดพรีวิวมี handle เดียวต่อด้าน) ใช้ลักษณะเส้นเดียวกับ Lab ;
  // เส้นที่ต่อกับโหนดซ่อนเป็นเส้นประ
  const edges = useMemo<Edge[]>(
    () => rawEdges.map((edge, index) => {
      const hiddenEnd = !!nodeStates && ((nodeStates[edge.source] ?? 'hidden') === 'hidden' || (nodeStates[edge.target] ?? 'hidden') === 'hidden');
      return {
        ...defaultEdgeOptions,
        id: edge.id ?? `answer-preview-edge-${index}`,
        source: edge.source,
        target: edge.target,
        style: { ...defaultEdgeOptions.style, ...(hiddenEnd ? { strokeDasharray: '6 4', opacity: 0.6 } : {}) },
      };
    }),
    [rawEdges, nodeStates],
  );

  return (
    <div className="answer-preview">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={NODE_TYPES}
        nodesDraggable={false}
        nodesConnectable={false}
        // ค่าเริ่มต้นของ React Flow ดักปุ่ม Space ทั้งหน้า ทำให้ปุ่มอื่นกดด้วย Space ไม่ได้ ; พรีวิวลากเลื่อนได้อยู่แล้ว
        panActivationKeyCode={null}
        fitView
        fitViewOptions={{ padding: 0.25 }}
        minZoom={0.3}
        proOptions={{ hideAttribution: true }}
      >
        <Background />
      </ReactFlow>
    </div>
  );
}
