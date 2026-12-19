// File: src/FlowCanvas.tsx
import { ChevronDown, ChevronUp, Map as MapIcon, Maximize2, Trash2 } from 'lucide-react';
import React, { useCallback, useEffect, useRef, useState, forwardRef, useImperativeHandle } from 'react';
import ReactFlow, {
  MiniMap, Controls, Background, useNodesState, useEdgesState,
  addEdge, ConnectionLineType, getNodesBounds, getViewportForBounds, useReactFlow,
  type Node as RFNode, type Edge, type Connection, BackgroundVariant, type Viewport
} from 'reactflow';
import 'reactflow/dist/style.css';

import { defaultEdgeOptions } from './lib/flowConfig';
import type { CustomNodeData, LogEntry, NodeStatus } from './types';

// ---------- Nodes ----------
import { nodeRunner, nodeTypes as baseNodeTypes } from './lib/nodeRegistry';
import { useLessonLabContext } from './platform/lessonLabContext';
import { withLessonLock } from './platform/lessonLockedNode';
import { nodeSpec } from './lib/nodeCatalog';
import { defaultParams } from './lib/nodeDefaults';
import { draftNode } from './platform/draftSync';
import { markStartThenRunning } from './lib/runners/utils';
import { cancelYOLOTrainJob } from './lib/api';

// ---------- Hooks / Utils ----------
import { useFlowHotkeys } from './hooks/useFlowHotkeys';
import { useFlowHistory } from './hooks/useFlowHistory';
import { useWorkflowFile } from './hooks/useWorkflowFile';
import { validateNodeInput, validateConnection } from './lib/validation';
import LogPanel from './components/LogPanel';
import { withResult } from './lib/nodeResult';

export interface FlowCanvasHandle {
  getSnapshot: () => { nodes: RFNode[]; edges: Edge[]; viewport: Viewport };
  /** Show these nodes and edges. `'fit'` fits them to the canvas once they have been measured. */
  restoreSnapshot: (nodes: RFNode[], edges: Edge[], viewport: Viewport | 'fit') => void;
  fitView: () => void;
  addNode: (nodeType: string) => void;
  /** Download the workflow as a .json file (the old Save button; now offered in the Save Template dialog). */
  saveFile: () => void;
  /** Replace this tab's nodes and edges with a workflow read from a file, then fit. */
  importWorkflow: (nodes: RFNode[], edges: Edge[]) => void;
  /** Add a line to the log panel. */
  log: (message: string) => void;
  /** Add a node of this type under a screen point (a drop from the library) and fit the view. */
  addNodeAt: (nodeType: string, clientX: number, clientY: number) => void;
  /** Mark these nodes 'fault' with a description, in place: no viewport or selection change. */
  setNodeFaults: (faults: Array<{ nodeId: string; description: string }>) => void;
  /** Delete these nodes and their edges as the Delete key does (undo brings them back; a locked node stays). Returns what is left. */
  deleteNodes: (nodeIds: string[]) => { nodes: RFNode[]; edges: Edge[] };
  /** Select exactly these nodes (an empty list clears the selection). */
  selectNodes: (nodeIds: string[]) => void;
}

interface FlowCanvasProps {
  isRunning: boolean;
  onPipelineDone: () => void;
  onFlowChange?: (changes: { nodes: RFNode[]; edges: Edge[]; viewport: Viewport }) => void;
  currentTabName: string;
  /** false while LabPage is kept mounted but hidden behind another route: hotkeys are off, everything else keeps running. */
  active?: boolean;
}

// โหนด locked ของ Lab ของบท (T6b) ห่อที่นี่ที่เดียว: โหนดอื่นและ Lab อิสระได้ component เดิมโดยไม่ห่อ
const nodeTypes = withLessonLock(baseNodeTypes);

const getId = () => `node_${Date.now()}_${Math.floor(Math.random() * 10000)}`;

function cleanErrorMessage(rawMsg: string): string {
  if (!rawMsg) return 'Unknown Error';
  try {
    const parsed = JSON.parse(rawMsg.substring(rawMsg.indexOf('{')));
    if (parsed.detail) return parsed.detail;
  } catch {
    // Keep the original message when the response is not JSON.
  }
  return rawMsg.replace(/^HTTP \d+ [a-zA-Z ]+ - /, '').replace(/^Error: /, '').trim();
}

// รันล้ม: ข้อความ error แทน "Running …" ; YOLO Detect/Grad-CAM ทิ้งผลรอบก่อนด้วย (Q226)
function faultData(node: { type?: string; data: any }, message: string) {
  const stale = node.type === 'yolo-detect' || node.type === 'yolo-gradcam';
  return {
    ...node.data,
    status: 'fault' as NodeStatus,
    description: message,
    ...(stale ? { payload: { params: node.data.payload?.params } } : {}),
  };
}

function getDownstreamNodes(sourceId: string, edges: Edge[]): Set<string> {
  const downstreamIds = new Set<string>();
  const queue = [sourceId];

  while (queue.length > 0) {
    const currentId = queue.shift()!;
    const outgoers = edges
      .filter((e) => e.source === currentId)
      .map((e) => e.target);

    outgoers.forEach((targetId) => {
      if (!downstreamIds.has(targetId)) {
        downstreamIds.add(targetId);
        queue.push(targetId);
      }
    });
  }
  return downstreamIds;
}

const FlowCanvas = forwardRef<FlowCanvasHandle, FlowCanvasProps>(
  ({ isRunning, onPipelineDone, onFlowChange, currentTabName, active = true }, ref) => {

    const { screenToFlowPosition, fitView, getViewport, setViewport, getNodes, getEdges } = useReactFlow();

    // แท็บ Lab ของบท (T6b): ชนิดโหนดที่เพิ่มได้ถูกจำกัด และการรันส่ง lesson_id ให้ server คุมเพดาน epoch
    const lessonCtx = useLessonLabContext();
    const lessonCtxRef = useRef(lessonCtx);
    lessonCtxRef.current = lessonCtx;
    const isNodeTypeAllowed = useCallback((nodeType: string) => {
      const ctx = lessonCtxRef.current;
      if (!ctx || ctx.mode === 'answer') return true;
      return (ctx.panel?.allowedNodeTypes ?? []).includes(nodeSpec(nodeType)?.type ?? nodeType);
    }, []);

    const lastMousePosRef = useRef<{ x: number; y: number } | null>(null);
    const onMouseMove = useCallback((event: React.MouseEvent) => {
      const pos = screenToFlowPosition({ x: event.clientX, y: event.clientY });
      lastMousePosRef.current = pos;
    }, [screenToFlowPosition]);

    const [nodes, setNodes, onNodesChange] = useNodesState<CustomNodeData>([]);
    const [edges, setEdges, onEdgesChange] = useEdgesState([]);
    const [logs, setLogs] = useState<LogEntry[]>([]);

    const [mapOpen, setMapOpen] = useState(true);
    const isDraggingRef = useRef(false);
    const isCanceledRef = useRef(false);

    const isProcessingRef = useRef(false);

    useEffect(() => {
      if (!onFlowChange) return;
      const timer = setTimeout(() => {
        onFlowChange({ nodes, edges, viewport: getViewport() });
      }, 1000);
      return () => clearTimeout(timer);
    }, [nodes, edges, onFlowChange, getViewport]);

    const addLog = useCallback((message: string, type: LogEntry['type'] = 'info', nodeId?: string) => {
      setLogs((prev) => [...prev, {
        id: Date.now().toString() + Math.random(),
        timestamp: new Date().toLocaleTimeString(),
        type, message, nodeId,
      }]);
    }, []);

    const nodesRef = useRef(nodes);
    useEffect(() => { nodesRef.current = nodes; }, [nodes]);

    const { undo, redo, isApplyingHistoryRef } = useFlowHistory({ nodes, edges, setNodes, setEdges, isDraggingRef });
    const { saveWorkflow, fileInputRef, handleFileChange, applyWorkflow } = useWorkflowFile({
      nodes, edges, setNodes, setEdges, isApplyingHistoryRef, flowName: currentTabName
    });

    const handleClearWorkflow = useCallback(() => {
      if (nodes.length === 0) return;
      // โหนด locked (deletable: false) ลบไม่ได้แม้ด้วย Clear
      const kept = nodes.filter((n) => n.deletable === false);
      const keptIds = new Set(kept.map((n) => n.id));
      setNodes(kept); setEdges(edges.filter((e) => keptIds.has(e.source) && keptIds.has(e.target)));
      addLog('Workflow cleared.', 'warning');
    }, [nodes, edges, setNodes, setEdges, addLog]);

    const setIncomingEdgesStatus = useCallback((nodeId: string, status: 'default' | 'error') => {
      setEdges((eds) => eds.map((e) => e.target === nodeId ? {
        ...e, animated: status === 'error',
        style: { ...e.style, stroke: status === 'error' ? '#ef4444' : '#64748b', strokeWidth: status === 'error' ? 3 : 2 }
      } : e));
    }, [setEdges]);

    const onEdgesDelete = useCallback((deletedEdges: Edge[]) => {
      if (deletedEdges.length === 0) return;
      const targetNodeIds = new Set(deletedEdges.map((e) => e.target));

      setNodes((nds) => nds.map((node) => {
        if (targetNodeIds.has(node.id)) {
          // ค่าที่ผู้ใช้ตั้ง (params, กรอบ/class, ไฟล์ประเมิน) ไม่หายไปกับเส้น ส่วน job_id ของการเทรนเดิมไม่คง
          const settings = { ...draftNode(node).data.payload };
          delete settings.training_progress;
          return {
            ...node,
            data: {
              ...node.data,
              status: 'idle',
              description: 'Connection removed',
              payload: settings
            }
          };
        }
        return node;
      }));
      addLog('Connection removed. Target node reset.', 'info');
    }, [setNodes, addLog]);

    const runNodeById = useCallback(async (nodeId: string) => {
      const currentNodes = getNodes();
      const currentEdges = getEdges();

      const node = currentNodes.find((n) => n.id === nodeId);

      if (!node) {
        throw new Error(`Node ${nodeId} missing from store`);
      }
      if (!node.type) return;

      const nodeName = node.data.label || node.type.toUpperCase();

      setIncomingEdgesStatus(nodeId, 'default');
      const check = validateNodeInput(nodeId, currentNodes, currentEdges);
      if (!check.isValid) {
        const cleanMsg = cleanErrorMessage(check.message || '');
        addLog(`[${nodeName}] ❌ fault: ${cleanMsg}`, 'error', nodeId);
        setNodes((nds) => nds.map((n) => (n.id === nodeId ? { ...n, data: faultData(n, cleanMsg) } : n)));
        setIncomingEdgesStatus(nodeId, 'error');
        throw new Error(check.message);
      }

      addLog(`[${nodeName}] ⏳ Processing...`, 'info', nodeId);
      await markStartThenRunning(nodeId, node.type.toUpperCase(), setNodes);

      try {
        const freshNodes = getNodes();
        const freshEdges = getEdges();

        // A node never opened in its settings dialog has no saved params; it
        // runs with the defaults the dialog shows.
        const savedParams = node.data.payload?.params ?? node.data.params ?? {};
        // lessonId: เฉพาะแท็บ lesson ให้ runner ของ YOLO Train ส่ง lesson_id (preview และ Lab อิสระไม่ส่ง)
        const runLessonId = lessonCtxRef.current?.mode === 'lesson' ? lessonCtxRef.current.lessonId : undefined;
        const nodeToRun = {
          ...node,
          data: { ...node.data, ...(runLessonId ? { lessonId: runLessonId } : {}), payload: { ...node.data.payload, params: { ...defaultParams(node.type), ...savedParams } } },
        };

        const run = nodeRunner(node.type);
        if (run) await run(nodeToRun, setNodes, freshNodes, freshEdges);
        else console.warn(`Unknown type: ${node.type}`);

        const downstreamIds = getDownstreamNodes(nodeId, freshEdges);
        if (downstreamIds.size > 0) {
          setNodes((nds) => nds.map((n) => {
            if (downstreamIds.has(n.id)) {
              const params = n.data.payload?.params;
              const note = nodeSpec(n.type)?.upstreamChangeNote;
              if (note) {
                return {
                  ...n,
                  data: {
                    ...n.data,
                    status: 'idle',
                    description: note,
                    payload: { ...(n.data.payload || {}) },
                  },
                };
              }
              return {
                ...n,
                data: {
                  ...n.data,
                  status: 'idle',
                  description: 'Waiting for upstream...',
                  payload: {
                    params: params,
                  }
                }
              };
            }
            return n;
          }));
        }

        addLog(`[${nodeName}] ✅ Completed`, 'success', nodeId);
      } catch (err: any) {
        if (err?.canceled) {
          addLog(`[${nodeName}] ⏹ Training canceled`, 'warning', nodeId);
          setNodes((nds) => nds.map((n) => (n.id === nodeId ? {
            ...n,
            data: { ...n.data, status: 'idle' as NodeStatus, description: 'Training canceled' },
          } : n)));
          return;
        }
        addLog(`[${nodeName}] 💥 Error: ${cleanErrorMessage(err.message)}`, 'error', nodeId);
        setNodes((nds) => nds.map((n) => (n.id === nodeId ? { ...n, data: faultData(n, cleanErrorMessage(err.message)) } : n)));
        setIncomingEdgesStatus(nodeId, 'error');
        throw err;
      }
    }, [setNodes, addLog, setIncomingEdgesStatus, getNodes, getEdges]);

    const cancelNodeById = useCallback(async (nodeId: string) => {
      const node = getNodes().find((candidate) => candidate.id === nodeId);
      const jobId = node?.data?.payload?.training_progress?.job_id;
      if (!jobId) {
        addLog('No active YOLO training job found.', 'warning', nodeId);
        return;
      }
      try {
        const job = await cancelYOLOTrainJob(jobId);
        isCanceledRef.current = true;
        setNodes((nds) => nds.map((candidate) => candidate.id === nodeId ? {
          ...candidate,
          data: {
            ...candidate.data,
            description: job.message || 'Canceling training…',
            payload: {
              ...(candidate.data.payload || {}),
              training_progress: {
                ...(candidate.data.payload?.training_progress || {}),
                ...job,
                cancel_requested: true,
              },
            },
          },
        } : candidate));
        addLog(`[${node.data.label || 'YOLO Train'}] ⏹ Cancel requested`, 'warning', nodeId);
      } catch (error: any) {
        addLog(`Could not cancel training: ${cleanErrorMessage(error?.message || '')}`, 'error', nodeId);
      }
    }, [addLog, getNodes, setNodes]);

    const fitPendingRef = useRef<false | 'restore' | 'add'>(false);

    const addNodeFromLibrary = useCallback((nodeType: string) => {
      if (!isNodeTypeAllowed(nodeType)) { addLog(`บทนี้ไม่อนุญาตให้เพิ่มโหนด ${nodeType}`, 'warning'); return; }
      const id = getId();
      const existing = getNodes();
      let position = screenToFlowPosition({
        x: window.innerWidth * 0.6,
        y: window.innerHeight * 0.52,
      });
      if (existing.length > 0) {
        const b = getNodesBounds(existing);
        const sizeOf = (n: typeof existing[number]) => ({ w: n.width ?? 0, h: n.height ?? 0 });
        // Rows of 3, left to right; the 4th node starts a new row below.
        const lastTop = Math.max(...existing.map((n) => n.position.y));
        const lastRow = existing.filter((n) => n.position.y >= lastTop - 1);
        position = lastRow.length >= 3
          ? { x: b.x, y: b.y + b.height + 80 }
          : { x: Math.max(...lastRow.map((n) => n.position.x + sizeOf(n).w)) + 80, y: lastTop };
      }
      setNodes((nds) => nds.concat({
        id,
        type: nodeType,
        position,
        data: { label: nodeType.toUpperCase(), status: 'idle', onRunNode: (nodeId: string) => runNodeById(nodeId), onCancelNode: (nodeId: string) => cancelNodeById(nodeId) },
      }));
      fitPendingRef.current = 'add';
      addLog(`Added ${nodeType}`, 'info', id);
    }, [addLog, cancelNodeById, getNodes, isNodeTypeAllowed, runNodeById, screenToFlowPosition, setNodes]);

    const addNodeAtScreenPoint = useCallback((type: string, clientX: number, clientY: number) => {
      if (!isNodeTypeAllowed(type)) { addLog(`บทนี้ไม่อนุญาตให้เพิ่มโหนด ${type}`, 'warning'); return; }
      const id = getId();
      setNodes((nds) => nds.concat({
        id, type, position: screenToFlowPosition({ x: clientX, y: clientY }),
        data: { label: type.toUpperCase(), status: 'idle', onRunNode: (id: string) => runNodeById(id), onCancelNode: (id: string) => cancelNodeById(id) },
      }));
      fitPendingRef.current = 'add';
      addLog(`Added ${type}`, 'info', id);
    }, [addLog, cancelNodeById, isNodeTypeAllowed, runNodeById, screenToFlowPosition, setNodes]);

    const fitWorkflowToCanvas = useCallback((maxZoomCap?: number) => {
      const isCompactMobile = document.querySelector('.viper-app')?.classList.contains('compact-mobile');
      const flowPane = document.querySelector('.react-flow');

      // Fit inside the visible canvas on every breakpoint. The sidebar overlay and the
      // MiniMap/Controls are excluded from the fit area; the log panel sits below the canvas, outside .react-flow.
      if (flowPane instanceof HTMLElement && nodes.length > 0) {
        const paneRect = flowPane.getBoundingClientRect();
        const sidebarRect = document.querySelector('.viper-sidebar')?.getBoundingClientRect();

        let contentLeft = paneRect.left;
        const contentTop = paneRect.top;
        const contentRight = paneRect.right;
        const contentBottom = paneRect.bottom;

        const sidebarOverlapsPane = sidebarRect
          && sidebarRect.right > paneRect.left
          && sidebarRect.left < paneRect.right
          && sidebarRect.top < paneRect.bottom
          && sidebarRect.bottom > paneRect.top;

        if (sidebarOverlapsPane && sidebarRect.left <= paneRect.left + 1) {
          contentLeft = Math.min(paneRect.right, sidebarRect.right + 12);
        }

        const fitAreas = [{
          left: contentLeft,
          top: contentTop,
          right: contentRight,
          bottom: contentBottom,
        }];

        // Overlays inside the pane are obstacles: the Fit/Save/Load/Clear row (top-right), Controls (bottom-left)
        // and the MiniMap (bottom-right; hidden on compact mobile). Pick the safe rectangle with the larger zoom:
        // the band between the top and bottom obstacles, or the full-height gap between the bottom-left and bottom-right ones.
        const obstacleRects = ['.viper-canvas-actions button', '.react-flow__minimap', '.viper-minimap-toggle', '.react-flow__controls']
          .flatMap((selector) => Array.from(document.querySelectorAll(selector)).map((el) => el.getBoundingClientRect()))
          .filter((rect) => rect.width > 0 && rect.height > 0);
        const base = fitAreas[0];
        const blocking = obstacleRects.filter((o) => o.right > base.left && o.left < base.right && o.bottom > base.top && o.top < base.bottom);
        if (blocking.length > 0) {
          const midY = (base.top + base.bottom) / 2;
          const midX = (base.left + base.right) / 2;
          const topObs = blocking.filter((o) => (o.top + o.bottom) / 2 < midY);
          const bottomObs = blocking.filter((o) => (o.top + o.bottom) / 2 >= midY);
          const top = topObs.length ? Math.max(base.top, ...topObs.map((o) => o.bottom + 12)) : base.top;
          const leftSide = bottomObs.filter((o) => (o.left + o.right) / 2 < midX);
          const rightSide = bottomObs.filter((o) => (o.left + o.right) / 2 >= midX);
          const around = [
            { ...base, top, bottom: bottomObs.length ? Math.min(...bottomObs.map((o) => o.top - 12)) : base.bottom },
            {
              ...base,
              top,
              left: leftSide.length ? Math.max(base.left, ...leftSide.map((o) => o.right + 12)) : base.left,
              right: rightSide.length ? Math.min(base.right, ...rightSide.map((o) => o.left - 12)) : base.right,
            },
          ].filter((area) => area.bottom - area.top > 1 && area.right - area.left > 1);
          if (around.length > 0) fitAreas.splice(0, fitAreas.length, ...around);
        }

        const nodeBounds = getNodesBounds(nodes);
        const minZoom = isCompactMobile ? 0.12 : 0.08;
        const maxZoom = Math.min(isCompactMobile ? 2.5 : 5, maxZoomCap ?? Infinity);
        const padding = isCompactMobile ? 0.06 : 0.1;
        const bestFit = fitAreas
          .map((area) => {
            const width = Math.max(1, area.right - area.left);
            const height = Math.max(1, area.bottom - area.top);
            return {
              area,
              viewport: getViewportForBounds(nodeBounds, width, height, minZoom, maxZoom, padding),
            };
          })
          .reduce((best, candidate) => (
            candidate.viewport.zoom > best.viewport.zoom ? candidate : best
          ));

        setViewport({
          ...bestFit.viewport,
          x: bestFit.viewport.x + (bestFit.area.left - paneRect.left),
          y: bestFit.viewport.y + (bestFit.area.top - paneRect.top),
        }, { duration: 300 });
        return;
      }

      fitView({
        padding: isCompactMobile ? 0.06 : 0.1,
        minZoom: isCompactMobile ? 0.12 : 0.08,
        maxZoom: Math.min(isCompactMobile ? 2.5 : 5, maxZoomCap ?? Infinity),
        duration: 300,
      });
    }, [fitView, nodes, setViewport]);

    useImperativeHandle(ref, () => ({
      getSnapshot: () => ({ nodes, edges, viewport: getViewport() }),
      restoreSnapshot: (newNodes, newEdges, newViewport) => {
        const nodesWithFunc = newNodes.map(withResult).map(n => ({
          ...n,
          // โหนด locked ของบท ลบไม่ได้ (Backspace, Delete, Clear)
          ...(n.data?.lesson_state === 'locked' ? { deletable: false } : {}),
          data: { ...n.data, onRunNode: (id: string) => runNodeById(id), onCancelNode: (id: string) => cancelNodeById(id) }
        }));
        setNodes(nodesWithFunc);
        setEdges(newEdges);
        if (newViewport === 'fit') fitPendingRef.current = 'restore';
        else {
          setViewport(newViewport);
          verifyViewportRef.current = true;
        }
      },
      fitView: () => fitWorkflowToCanvas(),
      addNode: addNodeFromLibrary,
      saveFile: saveWorkflow,
      importWorkflow: applyWorkflow,
      log: (message: string) => addLog(message, 'info'),
      addNodeAt: addNodeAtScreenPoint,
      setNodeFaults: (faults) => {
        const byId = new Map(faults.map((fault) => [fault.nodeId, fault.description]));
        setNodes((nds) => nds.map((n) => (
          byId.has(n.id) ? { ...n, data: { ...n.data, status: 'fault', description: byId.get(n.id) } } : n
        )));
      },
      deleteNodes: (nodeIds) => {
        const remove = new Set(nodes.filter((n) => nodeIds.includes(n.id) && n.deletable !== false).map((n) => n.id));
        const kept = {
          nodes: nodes.filter((n) => !remove.has(n.id)),
          edges: edges.filter((e) => !remove.has(e.source) && !remove.has(e.target)),
        };
        setNodes(kept.nodes);
        setEdges(kept.edges);
        return kept;
      },
      selectNodes: (nodeIds) => {
        setNodes((nds) => nds.map((n) => (n.selected === nodeIds.includes(n.id) ? n : { ...n, selected: nodeIds.includes(n.id) })));
      },
    }), [saveWorkflow, applyWorkflow, addLog, addNodeAtScreenPoint, addNodeFromLibrary, cancelNodeById, edges, fitWorkflowToCanvas, getViewport, runNodeById, setEdges, setNodes, setViewport, nodes]);

    // A restore with 'fit' or an add waits until React Flow has measured every node:
    // fitting earlier would use the wrong bounds.
    useEffect(() => {
      if (!fitPendingRef.current) return;
      if (nodes.some((n) => !n.width || !n.height)) return;
      const mode = fitPendingRef.current;
      fitPendingRef.current = false;
      if (mode !== 'add') { fitWorkflowToCanvas(); return; }
      // On compact mobile the library closes after an add (300ms width transition): fit once it has settled.
      const settle = document.querySelector('.viper-app')?.classList.contains('compact-mobile') ? 350 : 0;
      setTimeout(() => fitWorkflowToCanvas(1), settle);
    }, [nodes, fitWorkflowToCanvas]);

    // A restored (remembered) viewport may predate the current layout and leave nodes under the
    // MiniMap/Controls or fully outside the pane. Refit only then; any other viewport is the user's.
    const verifyViewportRef = useRef(false);
    useEffect(() => {
      if (!verifyViewportRef.current || nodes.length === 0) return;
      if (nodes.some((n) => !n.width || !n.height)) return;
      verifyViewportRef.current = false;
      // Wait (up to ~1s) until React Flow has rendered every node at the restored viewport.
      let tries = 0;
      const check = () => {
        const pane = document.querySelector('.react-flow')?.getBoundingClientRect();
        const rects = Array.from(document.querySelectorAll('.react-flow__node')).map((el) => el.getBoundingClientRect());
        // React Flow applies the restored viewport (and may adjust it) over the next frames: settle first
        if (!pane || pane.width === 0 || rects.length < nodes.length || tries < 20) {
          if (++tries < 80) requestAnimationFrame(check);
          return;
        }
        const obstacles = ['.viper-canvas-actions button', '.react-flow__minimap', '.viper-minimap-toggle', '.react-flow__controls']
          .flatMap((selector) => Array.from(document.querySelectorAll(selector)).map((el) => el.getBoundingClientRect()))
          .filter((rect) => rect.width > 0 && rect.height > 0);
        const underObstacle = rects.some((r) => obstacles.some((o) => r.right > o.left && r.left < o.right && r.bottom > o.top && r.top < o.bottom));
        const noneVisible = rects.every((r) => r.right < pane.left || r.left > pane.right || r.bottom < pane.top || r.top > pane.bottom);
        if (underObstacle || noneVisible) fitWorkflowToCanvas();
      };
      requestAnimationFrame(check);
    }, [nodes, fitWorkflowToCanvas]);

    useFlowHotkeys({ getPastePosition: () => lastMousePosRef.current, runNodeById, undo, redo, enabled: active });

    useEffect(() => {
      setNodes((nds) => {
        let changed = false;
        const updated = nds.map((n) => {
          if (n.data && typeof n.data.onRunNode === 'function' && typeof n.data.onCancelNode === 'function') return n;
          changed = true;
          return { ...n, data: { ...(n.data || {}), onRunNode: (id: string) => runNodeById(id), onCancelNode: (id: string) => cancelNodeById(id) } };
        });
        return changed ? updated : nds;
      });
    }, [cancelNodeById, nodes, runNodeById, setNodes]);


    useEffect(() => {
      if (!isRunning) {
        isCanceledRef.current = true;
        isProcessingRef.current = false;
        return;
      }

      if (isProcessingRef.current) return;

      isProcessingRef.current = true;
      isCanceledRef.current = false;

      const runAllNodes = async () => {
        try {
          addLog('🚀 Pipeline Started', 'info');

          const allNodes = getNodes();

          if (!allNodes || allNodes.length === 0) {
            addLog('⚠️ No nodes found to run.', 'warning');
            return;
          }

          const sortedNodes = allNodes.sort((a, b) => (nodeSpec(a.type)?.order ?? 100) - (nodeSpec(b.type)?.order ?? 100));

          for (const node of sortedNodes) {
            if (isCanceledRef.current) { addLog('Pipeline stopped.', 'warning'); break; }
            if (!node?.id || !node?.type) continue;

            const spec = nodeSpec(node.type);
            if (spec?.runsInPipeline === false) continue;

            try {
              await runNodeById(node.id);


              await new Promise(r => setTimeout(r, spec?.settleMs ?? 100));

            } catch (error) {
              console.warn(`Node ${node.id} failed.`, error);
              isCanceledRef.current = true;
              break;
            }
          }

          if (!isCanceledRef.current) addLog('🏁 Pipeline Finished', 'success');

        } finally {
          isProcessingRef.current = false;
          onPipelineDone?.();
        }
      };

      setTimeout(() => runAllNodes(), 0);

      return () => { isProcessingRef.current = false; };
    }, [addLog, getNodes, isRunning, onPipelineDone, runNodeById, setNodes]);

    const onValidateConnection = useCallback((connection: Connection) => {
      return validateConnection(connection, nodes, edges);
    }, [nodes, edges]);

    const onConnect = useCallback((conn: Edge | Connection) => setEdges((eds) => addEdge(conn, eds)), [setEdges]);
    const onDragOver = useCallback((e: React.DragEvent) => { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; }, []);
    const onDrop = useCallback((e: React.DragEvent) => {
      e.preventDefault();
      const type = e.dataTransfer.getData('application/reactflow');
      if (!type) return;
      addNodeAtScreenPoint(type, e.clientX, e.clientY);
    }, [addNodeAtScreenPoint]);

    return (
      <div className="relative flex-1 h-full flex flex-col">
        <div className="viper-canvas-actions viper-lab-canvas absolute left-16 right-3 top-2.5 z-10 flex justify-end gap-[7px]">
          <button type="button" onClick={() => fitWorkflowToCanvas()} title="Fit workflow to canvas" aria-label="Fit workflow to canvas" className="viper-fit-canvas-button flex min-h-8 min-w-8 touch-manipulation items-center justify-center gap-[5px] rounded-[5px] border border-[var(--lab-line)] bg-[var(--lab-panel)] px-2 text-xs text-[var(--lab-ink)] shadow-[0_1px_3px_rgba(0,0,0,0.12)] hover:border-[var(--lab-blue)] hover:bg-[var(--lab-subtle)] sm:px-[9px]">
            <Maximize2 size={15} aria-hidden="true" />
          </button>
          <button type="button" onClick={handleClearWorkflow} className="flex min-h-8 min-w-8 touch-manipulation items-center justify-center gap-[5px] rounded-[5px] border border-[var(--lab-line)] bg-[var(--lab-panel)] px-2 text-xs text-[var(--lab-ink)] shadow-[0_1px_3px_rgba(0,0,0,0.12)] hover:border-[var(--lab-blue)] hover:bg-[var(--lab-subtle)] sm:px-[9px]"><Trash2 size={15} aria-hidden="true" /><span className="hidden sm:inline">Clear</span></button>
          <input ref={fileInputRef} type="file" accept="application/json" className="hidden" onChange={handleFileChange} />
        </div>

        <div className="viper-lab-canvas flex-1 relative min-h-0 bg-[var(--lab-canvas)]">
          {/* redesign R9: canvas ว่างบอกขั้นแรก ไม่รับคลิก จึงไม่บังการลากวาง ; Lab ของบทเรียนมีแผงโจทย์แล้วจึงไม่แสดง
              อ่านจาก nodes ของ canvas โดยตรง (สถานะแท็บของ LabPage หน่วง 1 วินาที) */}
          {!lessonCtx && nodes.length === 0 && (
            <div className="lab-empty-hint pointer-events-none absolute inset-0 z-[4] flex items-center justify-center p-6 pl-[68px] md:pl-6">
              <div className="max-w-[380px] rounded-[4px] border border-dashed border-[var(--lab-line)] bg-[var(--lab-panel)] px-5 py-4 text-center">
                <p className="text-[15px] font-semibold text-[var(--lab-ink)]">เริ่มจากวางภาพก่อน</p>
                <p className="mt-1 text-[13px] leading-relaxed text-[var(--lab-muted)]">ลากโหนด Image Input จากหมวด “นำเข้าภาพ” ในคลังทางซ้ายมาวางที่นี่ หรือเลือก workflow สำเร็จรูปในหน้า Templates แล้วกด “เปิดใน Lab”</p>
              </div>
            </div>
          )}
          <ReactFlow
            nodes={nodes} edges={edges}
            onNodesChange={onNodesChange} onEdgesChange={onEdgesChange}
            onConnect={onConnect} onDrop={onDrop} onDragOver={onDragOver} onMouseMove={onMouseMove}
            nodeTypes={nodeTypes} defaultEdgeOptions={defaultEdgeOptions}
            connectionLineType={ConnectionLineType.SmoothStep}
            fitView minZoom={0.08} maxZoom={5}
            // ลิงก์ "React Flow" ย้ายไปอยู่ชิดขวาของแถบเหนือ canvas (LabPage .viper-canvas-toolbar)
            proOptions={{ hideAttribution: true }}
            onNodeDragStart={() => (isDraggingRef.current = true)}
            onNodeDragStop={() => (isDraggingRef.current = false)}
            isValidConnection={onValidateConnection}
            onEdgesDelete={onEdgesDelete}
            // A1: React Flow's own Backspace delete listens on the whole document; turn it off while
            // the editor is hidden or a Lab dialog is open (active is false then), as useFlowHotkeys does.
            deleteKeyCode={active ? 'Backspace' : null}
          >
            {mapOpen && (
              <MiniMap
                position="bottom-right"
                pannable
                zoomable
                style={{ width: 192, height: 118 }}
                maskColor="color-mix(in srgb, var(--lab-bg) 70%, transparent)"
                nodeColor={(n) => n.data?.status === 'success' ? '#22c55e' : '#94a3b8'}
              />
            )}

            <Controls position="bottom-left" />

            <Background variant={BackgroundVariant.Dots} gap={16} size={1} color="var(--lab-dots)" />
          </ReactFlow>
          <button
            type="button"
            onClick={() => setMapOpen((open) => !open)}
            // nokey: React Flow ดัก Space ไว้เลื่อน canvas (preventDefault) คลาสนี้ทำให้ Space กดปุ่มได้
            className={`viper-minimap-toggle nokey${mapOpen ? ' viper-minimap-toggle-open' : ''}`}
            title={mapOpen ? 'ซ่อนแผนที่ย่อ' : 'แสดงแผนที่ย่อ'}
            aria-label={mapOpen ? 'ซ่อนแผนที่ย่อ' : 'แสดงแผนที่ย่อ'}
            aria-expanded={mapOpen}
          >
            <span className="viper-minimap-label"><MapIcon size={13} aria-hidden="true" />MiniMap</span>
            {mapOpen
              ? <span className="viper-minimap-chevron"><ChevronDown size={14} aria-hidden="true" /></span>
              : <ChevronUp size={12} aria-hidden="true" />}
          </button>
        </div>
        <LogPanel logs={logs} onClear={() => setLogs([])} />
      </div>
    );
  });

export default FlowCanvas;
