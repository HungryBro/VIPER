// พรีวิวเฉลยแบบอ่านอย่างเดียวสำหรับหน้าออกแบบ Lab ของบท (T4)
// ใช้ React Flow ตรงๆ (nodesDraggable/nodesConnectable ปิด, ไม่ต้องรัน) กับโหนดพรีวิวตัวเดียวที่
// แสดง label จาก nodeCatalog และป้ายสถานะ — ห้ามใช้ component ของโหนดจริง (ImageInputNode ฯลฯ)
// เพราะต้องมี RunProvider/context ของ Lab ที่หน้านี้ไม่มี
import { memo, useMemo } from 'react';
import ReactFlow, { Background, type Edge, type Node, type NodeProps } from 'reactflow';
import 'reactflow/dist/style.css';

import { nodeSpec } from '../lib/nodeCatalog';
import type { NodeState } from './types';
import { Badge, type BadgeTone } from './ui';
import './styles/AnswerPreview.css';

const STATUS_LABEL: Record<NodeState, string> = { hidden: 'ซ่อน', locked: 'แสดงแบบล็อก', editable: 'แสดงแบบแก้ได้' };
const STATUS_TONE: Record<NodeState, BadgeTone> = { hidden: 'neutral', locked: 'blue', editable: 'teal' };

type PreviewNodeData = { label: string; state: NodeState; onCycle: (id: string) => void };

const PreviewNode = memo(({ id, data }: NodeProps<PreviewNodeData>) => {
  const cycle = () => data.onCycle(id);
  return (
    <div
      role="button"
      tabIndex={0}
      aria-label={`${data.label}: ${STATUS_LABEL[data.state]} กดเพื่อเปลี่ยนสถานะ`}
      onClick={cycle}
      onKeyDown={(event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          cycle();
        }
      }}
      className={`answer-preview-node answer-preview-node--${data.state}`}
    >
      <div className="answer-preview-node-label">{data.label}</div>
      <Badge tone={STATUS_TONE[data.state]}>{STATUS_LABEL[data.state]}</Badge>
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
}: {
  nodes: PreviewWorkflowNode[];
  edges: PreviewWorkflowEdge[];
  nodeStates: Record<string, NodeState>;
  onCycle: (id: string) => void;
}) {
  const nodes = useMemo<Node<PreviewNodeData>[]>(
    () =>
      rawNodes.map((node, index) => ({
        id: node.id,
        type: 'answerPreview',
        // เฉลยเก่าบางชุดไม่มี position ต่อโหนด (ข้อมูลก่อนมี canvas จริง) จัดเรียงเป็นตารางกันพรีวิวล่ม
        position: node.position ?? { x: (index % 3) * 220, y: Math.floor(index / 3) * 140 },
        data: {
          label: node.data?.label || nodeSpec(node.type)?.label || node.type || node.id,
          state: nodeStates[node.id] ?? 'hidden',
          onCycle,
        },
      })),
    [rawNodes, nodeStates, onCycle],
  );

  const edges = useMemo<Edge[]>(
    () => rawEdges.map((edge, index) => ({ id: edge.id ?? `answer-preview-edge-${index}`, source: edge.source, target: edge.target })),
    [rawEdges],
  );

  return (
    <div className="answer-preview">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={NODE_TYPES}
        nodesDraggable={false}
        nodesConnectable={false}
        fitView
        minZoom={0.3}
        proOptions={{ hideAttribution: true }}
      >
        <Background />
      </ReactFlow>
    </div>
  );
}
