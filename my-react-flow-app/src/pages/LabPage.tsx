// File: src/pages/LabPage.tsx (editor เดิมจาก src/App.tsx ย้ายมาเป็นหน้า /lab ใน T4)
import { useState, useRef, useEffect, useLayoutEffect, useCallback, useSyncExternalStore } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, CircleHelp, FolderOpen, Monitor, Play, Save, Square, X } from 'lucide-react';
import { ReactFlowProvider } from 'reactflow';
import 'reactflow/dist/style.css';

import Sidebar from '../components/sidebar';
import FlowCanvas, { type FlowCanvasHandle } from '../FlowCanvas';
import WorkflowControls from '../components/WorkflowControls';
import WorkflowTabs from '../components/WorkflowTabs';
import LabHelpDialog from '../platform/LabHelpDialog';

import { sanitizeWorkflowDocument, type TemplateDetail } from '../lib/templateApi';
import { AnswerAccessError, DraftRejectedError, InvalidAnswerRefsError, getLessonActivity, getLessonDraft, getLessonLearnerActivity, saveAnswerTemplate, saveLessonDraft } from '../lib/learningApi';
import { KEEPALIVE_LIMIT_BYTES, draftBody, sendDraftKeepalive } from '../lib/draftKeepalive';
import { nodeSpec, unconnectedReason } from '../lib/nodeCatalog';
import { defaultParams } from '../lib/nodeDefaults';
import { labBridge, type AnswerBridgePayload } from '../platform/labBridge';
import { STORAGE_KEY_APP_TABS, STORAGE_KEY_ACTIVE_TAB } from '../lib/labStorage';
import { usePlatformTheme } from '../platform/theme';
import { lastPlatformPath } from '../platform/lastPlatformPath';
import SaveTemplateDialog from '../platform/SaveTemplateDialog';
import AnswerConfirmDialog from '../platform/AnswerConfirmDialog';
import AnswerTemplatePicker from '../platform/AnswerTemplatePicker';
import { adoptSampleImages } from '../lib/lessonAssetFiles';
import LessonLabPanel from '../platform/LessonLabPanel';
import type { DraftStatus } from '../platform/draftStatus';
import { draftNode, draftSignature, draftWorkflowOf, mergeServerLocked, nodeSignature } from '../platform/draftSync';
import { LessonLabReactContext } from '../platform/lessonLabContext';
import type { ImportTarget, ImportedWorkflow } from '../platform/ImportWorkflowPanel';
import type { WorkflowTab, NodeStatus } from '../types';
import type { NextHint } from '../platform/types';
import type { UnconnectedNode } from '../platform/UnconnectedDialog';

const COMPACT_MOBILE_QUERY = '(max-width: 767px), (max-height: 560px) and (pointer: coarse)';

// true = พื้นที่ทำงานของ Lab ล็อกชุดสีมืดเสมอ (แบบเดิม), false = ทดลองแบบ A: ตามธีมแพลตฟอร์ม รวมโหนดบน canvas (สีโหนดธีมสว่างอยู่ใน index.css)
const LAB_FORCE_DARK: boolean = false;
// redesign R16: ปิดแถบแจ้งจอแคบแล้วจำไว้จนปิดแท็บ
const SMALL_SCREEN_NOTICE_KEY = 'viper_lab_small_screen_notice_closed';

// true = canvas (พื้น เส้นเชื่อม Controls MiniMap ปุ่ม Save/Load/Clear) เป็นสีมืดเสมอ กรอบรอบๆ ตามธีม, false = canvas ตามธีม
const LAB_DARK_CANVAS: boolean = false;

// true = โหนดสว่างตามธีม (แบบ A), false = โหนดสีมืดเสมอ (แบบ B) มีผลเมื่อธีมสว่างและ canvas ตามธีม
const LAB_LIGHT_NODES: boolean = false;

// เทียบแท็บเฉลยกับของ server: ไม่นับลำดับ key (JSONB เรียงใหม่), ค่าเริ่มต้นที่การรันเติมให้ใน params
// และ job_id ของการเทรน (server ไม่เก็บในเฉลย)
function answerSignature(nodes: WorkflowTab['nodes'], edges: WorkflowTab['edges']): string {
  const comparable = nodes.map((n) => ({
    ...n,
    data: {
      ...n.data,
      payload: { ...n.data.payload, training_progress: undefined, params: { ...defaultParams(n.type), ...(n.data.payload?.params ?? n.data.params) } },
    },
  }));
  return JSON.stringify(draftWorkflowOf(comparable, edges), (_key, value) => (
    value && typeof value === 'object' && !Array.isArray(value)
      ? Object.fromEntries(Object.entries(value).sort(([a], [b]) => (a < b ? -1 : 1)))
      : value
  ));
}

// `active` เป็น false เมื่อ editor ถูกเก็บ mount ไว้แต่ซ่อนอยู่หลัง route อื่น (ดู LabHost ใน src/App.tsx)
// งานที่รัน การแก้ undo/redo, Log panel และ clipboard จึงอยู่ครบเมื่อกลับมา
// platformMenu: LabHost ส่งมาเฉพาะโทรศัพท์แนวนอนที่ซ่อน header แพลตฟอร์มไว้ (B7b) ปุ่มนี้เปิด/ปิด header นั้น
type PlatformMenuToggle = { open: boolean; toggle: () => void };

export default function LabPage({ active = true, platformMenu }: { active?: boolean; platformMenu?: PlatformMenuToggle }) {
  const [smallScreenNoticeClosed, setSmallScreenNoticeClosed] = useState(() => sessionStorage.getItem(SMALL_SCREEN_NOTICE_KEY) === '1');
  const closeSmallScreenNotice = () => {
    sessionStorage.setItem(SMALL_SCREEN_NOTICE_KEY, '1');
    setSmallScreenNoticeClosed(true);
  };

  const navigate = useNavigate();
  const [theme] = usePlatformTheme();
  const [isRunning, setIsRunning] = useState(false);
  const [saveTemplateOpen, setSaveTemplateOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  // เก็บเฉลย: บทที่มี Lab ถามก่อนแล้วเก็บและใช้เป็นเฉลยในครั้งเดียว (Q137, currentVersion มีค่า)
  // บทที่ยังไม่มี Lab เก็บก่อน แล้วถามว่าจะใช้เลยไหม (plan ข้อ 33)
  const [answerConfirm, setAnswerConfirm] = useState<{
    lessonId: string; save: () => Promise<string | null>; currentVersion: number | null;
    inUseVersion: number | null; submissionCount: number;
  } | null>(null);
  const [savingAnswer, setSavingAnswer] = useState(false);
  // บันทึก draft อัตโนมัติของแท็บ lesson (T6a): sig ล่าสุดที่ตรงกับ server ของแต่ละแท็บ และสถานะที่แสดงในแผงโจทย์
  const draftSigRef = useRef<Record<string, string>>({});
  const flushDraftRef = useRef<() => void>(() => {}); // flushLessonDraft (ประกาศไว้ด้านล่าง) ให้ callback ที่อยู่ก่อนหน้าเรียกได้
  const [draftStatus, setDraftStatus] = useState<DraftStatus>({ state: 'idle' });
  // ข้อความแจ้งสั้นๆ บน editor (เช่น เปิด template เป็นแท็บใหม่เบื้องหลังเพราะมีงานรันอยู่) หายเองใน 6 วินาที
  const [labNotice, setLabNotice] = useState<string | null>(null);
  // A4f: เพิ่มค่าเมื่อรายการ template ในคลังอาจเก่า (บันทึกจาก SAVE TEMPLATE หรือกลับมาที่ /lab)
  const [templateRefreshKey, setTemplateRefreshKey] = useState(0);
  const bumpTemplateList = useCallback(() => setTemplateRefreshKey((value) => value + 1), []);
  const [isCompactMobile, setIsCompactMobile] = useState(() => (
    typeof window !== 'undefined' && window.matchMedia(COMPACT_MOBILE_QUERY).matches
  ));
  
  const isInitializing = useRef(true); 

  const [tabs, setTabs] = useState<WorkflowTab[]>(() => {
    try {
      const savedTabs = localStorage.getItem(STORAGE_KEY_APP_TABS);
      if (savedTabs) {
        const parsedTabs = JSON.parse(savedTabs);
        
        const cleanTabs = parsedTabs.map((tab: any) => ({
          ...tab,
          nodes: tab.nodes.map((node: any) => ({
            ...node,
            data: {
              ...node.data,
              status: 'idle' as NodeStatus 
            }
          }))
        }));
        
        localStorage.setItem(STORAGE_KEY_APP_TABS, JSON.stringify(cleanTabs));
        return cleanTabs;
      }
    } catch (e) {
      console.error("Failed to load tabs", e);
    }
    return [{ 
      id: 'tab-1', name: 'Workflow 1', nodes: [], edges: [], viewport: { x: 0, y: 0, zoom: 1 } 
    }];
  });
  
  const [activeTabId, setActiveTabId] = useState<string>(() => {
    return localStorage.getItem(STORAGE_KEY_ACTIVE_TAB) || 'tab-1';
  });

  const canvasRef = useRef<FlowCanvasHandle>(null);
  const tabsRef = useRef(tabs);
  const activeTabIdRef = useRef(activeTabId);

  useEffect(() => {
    tabsRef.current = tabs;
    activeTabIdRef.current = activeTabId;
  }, [tabs, activeTabId]);

  useEffect(() => {
    isInitializing.current = true;
    const timer = setTimeout(() => {
        isInitializing.current = false;
        localStorage.setItem(STORAGE_KEY_APP_TABS, JSON.stringify(tabsRef.current));
    }, 500);
    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    const mediaQuery = window.matchMedia(COMPACT_MOBILE_QUERY);
    const syncCompactMode = () => setIsCompactMobile(mediaQuery.matches);
    syncCompactMode();
    mediaQuery.addEventListener('change', syncCompactMode);
    return () => mediaQuery.removeEventListener('change', syncCompactMode);
  }, []);

  useEffect(() => {
    if (isInitializing.current) return;

    try {
      const tabsToSave = tabs.map(tab => ({
        ...tab,
        nodes: tab.nodes.map(node => {
          const oldPayload = node.data.payload || {};
          let newPayload = undefined;

          if (node.type === 'image-input' || node.type === 'multi-image-input') {
             newPayload = oldPayload; 
          }
          else if (node.data.status === 'success') {
             const imgUrl = 
                oldPayload.vis_url || oldPayload.output_image ||         
                oldPayload.result_image_url || oldPayload.output?.image_url ||    
                oldPayload.output?.result_image_url || oldPayload.url || oldPayload.image_url;
             // What the next node reads survives the reload; the rest is trimmed to keep storage small.
             const result = oldPayload.result;

             if (imgUrl) {
                const json = oldPayload.json || oldPayload.json_data || {};
                const imgMeta = json.image || {};
                
                const inputShape = imgMeta.original_shape || json.input_resolution || oldPayload.input_shape;
                const outputShape = imgMeta.enhanced_shape || imgMeta.processed_shape || imgMeta.processed_orb_shape || imgMeta.processed_sift_shape || imgMeta.processed_surf_shape || json.output_resolution || oldPayload.output_shape;

                newPayload = { 
                    vis_url: imgUrl,           
                    output_image: imgUrl,      
                    result_image_url: imgUrl,  
                    url: imgUrl,
                    input_shape: inputShape,
                    output_shape: outputShape,
                    params: oldPayload.params,
                    psnr: oldPayload.psnr,
                    ssim: oldPayload.ssim,
                    brisque: oldPayload.brisque,
                    json_data: { detections: json.detections },
                    result,
                };
             } 
             else if (nodeSpec(node.type)?.group === 'Quality Assessment') {
                newPayload = oldPayload;
             }
          }

          // ค่าที่ผู้ใช้ตั้งเอง (params, กรอบ/class, ไฟล์ input) ต้องรอด reload ทุกโหนด ไม่ว่าสถานะรันเป็นอะไร
          const settings = draftNode(node).data.payload;
          if (Object.keys(settings).length) newPayload = { ...newPayload, ...settings };

          return {
            ...node,
            data: {
              ...node.data,
              payload: newPayload,
              status: 'idle' as NodeStatus 
            }
          };
        })
      }));

      localStorage.setItem(STORAGE_KEY_APP_TABS, JSON.stringify(tabsToSave));
      localStorage.setItem(STORAGE_KEY_ACTIVE_TAB, activeTabId);

    } catch (e) {
      console.error("Failed to save tabs", e);
    }
  }, [tabs, activeTabId]);


  useLayoutEffect(() => {
    const timer = setTimeout(() => {
      const currentTab = tabsRef.current.find(t => t.id === activeTabIdRef.current);
      if (currentTab && canvasRef.current) {
        const cleanNodes = currentTab.nodes.map(n => ({
            ...n,
            data: { ...n.data, status: 'idle' as NodeStatus }
        }));
        canvasRef.current.restoreSnapshot(
          cleanNodes,
          currentTab.edges,
          currentTab.viewport
        );
      }
    }, 50); 
    return () => clearTimeout(timer);
  }, []); 


  const syncCanvasToCurrentTab = useCallback(() => {
    if (!canvasRef.current) return;
    const snapshot = canvasRef.current.getSnapshot();
    setTabs((prevTabs) => prevTabs.map((tab) => tab.id === activeTabId ? { ...tab, ...snapshot } : tab));
  }, [activeTabId]);

  const handleFlowChange = useCallback((changes: { nodes: any[], edges: any[], viewport: any }) => {
    if (isInitializing.current) return;

    setTabs((prevTabs) => 
      prevTabs.map((tab) => {
        if (tab.id !== activeTabId) return tab;
        const safeNodes = changes.nodes.map(n => {
            if (!isRunning && n.data?.status === 'success') {
                return { ...n, data: { ...n.data, status: 'idle' as NodeStatus } };
            }
            return n;
        });
        return { ...tab, ...changes, nodes: safeNodes };
      })
    );
  }, [activeTabId, isRunning]);

  // อ่านสถานะรันล่าสุดใน callback ที่ถูกเก็บไว้ (labBridge เรียกผ่าน ref)
  const isRunningRef = useRef(isRunning);
  useEffect(() => {
    isRunningRef.current = isRunning;
  }, [isRunning]);

  const handleLoadTemplate = useCallback((template: { name: string; nodes: WorkflowTab['nodes']; edges: WorkflowTab['edges'] }) => {
    syncCanvasToCurrentTab();
    const newId = `tab-${Date.now()}`;
    const cleanNodes = template.nodes.map(n => ({ ...n, data: { ...n.data, status: 'idle' as NodeStatus } }));
    
    const newTab: WorkflowTab = {
      id: newId, name: template.name, nodes: cleanNodes, edges: template.edges, viewport: { x: 0, y: 0, zoom: 1 }
    };
    // มี pipeline รันอยู่ (A3 ผู้ใช้เลือกข้อ ข): เพิ่มแท็บใหม่ไว้เบื้องหลัง ไม่สลับแท็บและไม่ restore canvas
    // ผลของงานที่รันจึงอยู่ในแท็บเดิมครบ ผู้ใช้กดสลับไปแท็บใหม่เองเมื่อพร้อม
    if (isRunningRef.current) {
      setTabs((prev) => [...prev, newTab]);
      setLabNotice(`เปิด "${template.name}" เป็นแท็บใหม่แล้ว (ยังไม่สลับเพราะมี pipeline รันอยู่)`);
      return;
    }
    setTabs((prev) => [...prev, newTab]);
    setActiveTabId(newId);
    setTimeout(() => { canvasRef.current?.restoreSnapshot(cleanNodes, template.edges, 'fit'); }, 0);
  }, [syncCanvasToCurrentTab]);

  // เปิดแท็บ Lab ของบท (T3b-2 โหมดเฉลย, T6 โหมด lesson และ preview) ผ่านทาง labBridge เดียวกัน:
  // มีแท็บของบทนี้ในโหมดเดียวกันเปิดอยู่แล้วให้สลับไปแทน ไม่เปิดซ้ำ ไม่มี Template (answer ที่บทยังไม่มีเฉลย) ให้เปิดแท็บเปล่า
  // โหมด lesson: workflow จาก server (draft) ชนะแท็บเก่าใน localStorage ถ้าต่างกัน ถ้าเหมือนกันคงแท็บเดิมไว้ (ผลรันไม่หาย)
  // โหมด answer: เหมือนกันกับเฉลยบน server คงแท็บเดิม ต่างกันใช้ของ server พร้อมแจ้ง บทที่ยังไม่มีเฉลยคงแท็บเดิม
  const openAnswerTab = useCallback((payload: AnswerBridgePayload) => {
    flushDraftRef.current();
    syncCanvasToCurrentTab();
    const mode = payload.lessonContext.mode;
    const existing = tabsRef.current.find(
      (tab) => tab.lessonContext?.mode === mode && tab.lessonContext.lessonId === payload.lessonContext.lessonId,
    );
    const nodes = payload.template?.workflow.nodes ?? [];
    const edges = payload.template?.workflow.edges ?? [];
    // เฉลยเก่าที่เคยบันทึกไว้ก่อนมี position ต่อโหนด (ข้อมูลทดสอบของขั้นก่อนหน้า) ต้องไม่ทำให้ canvas ล่ม
    const cleanNodes = nodes.map((n, index) => ({
      ...n,
      position: n.position ?? { x: (index % 3) * 320, y: Math.floor(index / 3) * 220 },
      data: { ...n.data, status: 'idle' as NodeStatus },
    }));
    if (existing) {
      const serverSig = draftSignature(cleanNodes, edges);
      const keepExisting = mode === 'answer'
        ? !payload.template || answerSignature(existing.nodes, existing.edges) === answerSignature(cleanNodes, edges)
        : mode !== 'lesson' || draftSignature(existing.nodes, existing.edges) === serverSig;
      const refreshed = keepExisting ? existing : { ...existing, nodes: cleanNodes, edges };
      if (mode === 'answer' && !keepExisting) setLabNotice('แทนงานในแท็บที่ยังไม่ได้เก็บด้วยเฉลยล่าสุดจาก server แล้ว');
      setTabs((prev) => prev.map((tab) => (tab.id === existing.id
        ? { ...refreshed, lessonContext: mode === 'answer' ? tab.lessonContext : payload.lessonContext }
        : tab)));
      if (mode === 'lesson') draftSigRef.current[existing.id] = serverSig;
      setActiveTabId(existing.id);
      setTimeout(() => {
        const showNodes = refreshed.nodes.map((n) => ({ ...n, data: { ...n.data, status: 'idle' as NodeStatus } }));
        canvasRef.current?.restoreSnapshot(showNodes, refreshed.edges, refreshed === existing ? existing.viewport : 'fit');
      }, 0);
      return;
    }
    const newId = `tab-${Date.now()}`;
    const prefix = mode === 'answer' ? 'เฉลย' : mode === 'lesson' ? 'บท' : 'พรีวิว';
    const newTab: WorkflowTab = {
      id: newId, name: `${prefix}: ${payload.lessonContext.lessonTitle}`, nodes: cleanNodes, edges,
      viewport: { x: 0, y: 0, zoom: 1 }, lessonContext: payload.lessonContext,
    };
    if (mode === 'lesson') draftSigRef.current[newId] = draftSignature(cleanNodes, edges);
    setTabs((prev) => [...prev, newTab]);
    setActiveTabId(newId);
    setTimeout(() => { canvasRef.current?.restoreSnapshot(cleanNodes, edges, 'fit'); }, 0);
  }, [syncCanvasToCurrentTab]);

  const handleSwitchTab = (newTabId: string) => {
    if (newTabId === activeTabId) return;
    flushLessonDraft();
    syncCanvasToCurrentTab();
    const targetTab = tabs.find((t) => t.id === newTabId);
    if (targetTab && canvasRef.current) {
      setActiveTabId(newTabId);
      setTimeout(() => {
        const cleanNodes = targetTab.nodes.map(n => ({ ...n, data: { ...n.data, status: 'idle' as NodeStatus } }));
        canvasRef.current?.restoreSnapshot(cleanNodes, targetTab.edges, targetTab.viewport);
        if (targetTab.lessonContext?.mode === 'lesson') setTimeout(() => void refreshDraftRef.current(), 100);
      }, 0);
    }
  };

  const handleAddTab = () => {
    flushLessonDraft();
    syncCanvasToCurrentTab();
    const newId = `tab-${Date.now()}`;
    const newTab: WorkflowTab = {
      id: newId, name: `Workflow ${tabs.length + 1}`, nodes: [], edges: [], viewport: { x: 0, y: 0, zoom: 1 }
    };
    setTabs((prev) => [...prev, newTab]);
    setActiveTabId(newId);
    setTimeout(() => { canvasRef.current?.restoreSnapshot([], [], { x: 0, y: 0, zoom: 1 }); }, 0);
  };

  const handleCloseTab = (targetId: string) => {
    if (tabs.length <= 1) { alert("At least one workflow must remain open."); return; }
    if (targetId === activeTabId) flushLessonDraft();
    const targetIndex = tabs.findIndex(t => t.id === targetId);
    const newTabs = tabs.filter(t => t.id !== targetId);
    setTabs(newTabs);
    if (targetId === activeTabId) {
        const nextTab = newTabs[targetIndex - 1] || newTabs[0];
        setActiveTabId(nextTab.id);
        setTimeout(() => { canvasRef.current?.restoreSnapshot(nextTab.nodes, nextTab.edges, nextTab.viewport); }, 0);
    }
  };

  const handleRenameTab = (tabId: string, newName: string) => {
    setTabs((prevTabs) => prevTabs.map((tab) => tab.id === tabId ? { ...tab, name: newName || 'Untitled' } : tab));
  };

  const handleStart = useCallback(() => {
    const currentTab = tabs.find(t => t.id === activeTabId);
    
    if (!currentTab || currentTab.nodes.length === 0) {
      alert("Canvas is empty! Please add nodes before running.");
      return; 
    }

    setIsRunning(true);
  }, [tabs, activeTabId]);

  const handleStop = useCallback(() => setIsRunning(false), []);
  const activeTab = tabs.find(t => t.id === activeTabId);
  const activeTabName = activeTab?.name || 'Untitled';
  // แท็บนี้เป็นโหมดเฉลยของบท (ไม่ใช่ Lab อิสระ): toolbar สลับปุ่ม "เก็บ Template" เป็น "เก็บเฉลย" (T3b-2)
  // ครอบทุกโหมด (answer, lesson, preview): โหนด input อ่านค่านี้เพื่อใช้ไฟล์ของบท
  const activeLessonContext = activeTab?.lessonContext ?? null;
  // เฉพาะโหมดเฉลย: เก็บเฉลยได้ ; แท็บ lesson/preview ไม่มีทั้ง "เก็บเฉลย" และ "เก็บ Template"
  const answerContext = activeLessonContext?.mode === 'answer' ? activeLessonContext : null;
  const hasLessonPanel = activeLessonContext?.mode === 'lesson' || activeLessonContext?.mode === 'preview';

  const showSaveAnswerError = useCallback((err: unknown) => {
    if (err instanceof InvalidAnswerRefsError) {
      canvasRef.current?.setNodeFaults(
        err.invalidRefs.map((ref) => ({ nodeId: ref.node_id, description: 'ใช้ได้เฉพาะไฟล์ของบทนี้' })),
      );
      setLabNotice(err.message);
    } else if (err instanceof AnswerAccessError) {
      setLabNotice(err.message);
    } else {
      setLabNotice(err instanceof Error ? err.message : 'เก็บเฉลยไม่สำเร็จ');
    }
  }, []);

  const handleSaveAnswer = useCallback(async () => {
    if (!answerContext || savingAnswer) return;
    const snapshot = canvasRef.current?.getSnapshot();
    if (!snapshot || snapshot.nodes.length === 0) {
      setLabNotice('ยังไม่มีโหนดบน canvas จะเก็บเฉลยไม่ได้');
      return;
    }
    setSavingAnswer(true);
    const { lessonId } = answerContext;
    // ส่ง snapshot เต็ม ไม่ผ่าน sanitizeWorkflowDocument: server ตัดผลรันเองแล้ว (T3b-2 ข้อ 6)
    const put = () => saveAnswerTemplate(lessonId, { workflow: { version: 1, nodes: snapshot.nodes, edges: snapshot.edges } });
    try {
      const activity = await getLessonActivity(lessonId);
      if (activity) {
        setAnswerConfirm({
          lessonId,
          currentVersion: activity.version,
          inUseVersion: null,
          submissionCount: 0,
          save: async () => {
            try {
              return (await put()).template.id;
            } catch (err) {
              setAnswerConfirm(null);
              showSaveAnswerError(err);
              return null;
            }
          },
        });
        return;
      }
      const result = await put();
      setAnswerConfirm({
        lessonId,
        currentVersion: null,
        inUseVersion: result.inUseVersion,
        submissionCount: result.submissionCount,
        save: async () => result.template.id,
      });
    } catch (err) {
      showSaveAnswerError(err);
    } finally {
      setSavingAnswer(false);
    }
  }, [answerContext, savingAnswer, showSaveAnswerError]);

  // โหลด Template ลงแท็บเฉลยปัจจุบัน (แท็บใหม่ไม่ใช่แท็บเฉลย) ; ภาพตัวอย่างอัปโหลดครบก่อนจึงแทน canvas
  const [answerTemplateOpen, setAnswerTemplateOpen] = useState(false);
  const handleAnswerTemplate = useCallback(async (template: TemplateDetail) => {
    if (!answerContext) return;
    const tabId = activeTabIdRef.current;
    const hasNodes = (canvasRef.current?.getSnapshot().nodes.length ?? 0) > 0;
    if (hasNodes && !window.confirm(`แทนที่ canvas ของเฉลยด้วย "${template.name}"? งานในแท็บนี้ที่ยังไม่ได้เก็บจะหาย`)) return;
    const { nodes, skipped } = await adoptSampleImages(
      answerContext.lessonId,
      template.workflow.nodes.map((n) => ({ ...n, data: { ...n.data, status: 'idle' as NodeStatus } })),
    );
    if (activeTabIdRef.current !== tabId || isRunningRef.current) {
      throw new Error('สลับแท็บหรือมี pipeline รันระหว่างโหลด จึงยังไม่ได้แทน canvas ลองใหม่อีกครั้ง');
    }
    canvasRef.current?.restoreSnapshot(nodes, template.workflow.edges, 'fit');
    setAnswerTemplateOpen(false);
    setLabNotice(skipped.length
      ? `โหลดแล้ว แต่ไฟล์เหล่านี้ไม่ใช่ไฟล์ของบท ต้องเลือกใหม่ก่อนเก็บเฉลย: ${skipped.map((path) => path.split('/').pop()).join(', ')}`
      : `โหลด "${template.name}" ลงเฉลยแล้ว กด "เก็บเฉลย" เพื่อบันทึก`);
  }, [answerContext]);

  const getCurrentWorkflow = useCallback(() => {
    const snapshot = canvasRef.current?.getSnapshot();
    if (!snapshot) return null;
    return {
      name: activeTabName,
      workflow: sanitizeWorkflowDocument(snapshot.nodes, snapshot.edges),
    };
  }, [activeTabName]);

  // นำเข้าไฟล์ .json จาก dialog: เปิดเป็นแท็บใหม่ (ทางเดียวกับ template) หรือแทนแท็บปัจจุบัน (ทางเดิมของปุ่ม Load)
  const handleImportWorkflow = useCallback((imported: ImportedWorkflow, target: ImportTarget) => {
    if (target === 'new') handleLoadTemplate(imported);
    else canvasRef.current?.importWorkflow(imported.nodes, imported.edges);
    canvasRef.current?.log(`Imported ${imported.fileName}`);
    setSaveTemplateOpen(false);
  }, [handleLoadTemplate]);

  const handleLoadPlatformTemplate = useCallback((template: TemplateDetail) => {
    handleLoadTemplate({ name: template.name, nodes: template.workflow.nodes, edges: template.workflow.edges });
  }, [handleLoadTemplate]);

  // template ที่หน้า Templates ส่งมาทาง labBridge (T13): เปิดเป็นแท็บใหม่ผ่าน handleLoadPlatformTemplate เดิม
  // รอจน editor active และ canvas พร้อม (รอบ mount แรกมี restore ที่ 50ms) take() ล้างค่าทันที จึงไม่เปิดซ้ำใน StrictMode
  const pendingTemplate = useSyncExternalStore(labBridge.subscribe, labBridge.peek);
  const loadPlatformTemplateRef = useRef(handleLoadPlatformTemplate);
  useEffect(() => {
    loadPlatformTemplateRef.current = handleLoadPlatformTemplate;
  }, [handleLoadPlatformTemplate]);
  useEffect(() => {
    if (!pendingTemplate || !active) return;
    const timer = setTimeout(() => {
      const template = labBridge.take();
      if (template) loadPlatformTemplateRef.current(template);
    }, 150);
    return () => clearTimeout(timer);
  }, [pendingTemplate, active]);

  // แท็บเฉลยของบทที่หน้า /teach หรือ Templates ส่งมาทาง labBridge.pushAnswer (T3b-2) ทางเดียวกับข้างบน
  const pendingAnswer = useSyncExternalStore(labBridge.subscribe, labBridge.peekAnswer);
  const openAnswerTabRef = useRef(openAnswerTab);
  useEffect(() => {
    openAnswerTabRef.current = openAnswerTab;
  }, [openAnswerTab]);
  useEffect(() => {
    if (!pendingAnswer || !active) return;
    const timer = setTimeout(() => {
      const payload = labBridge.takeAnswer();
      if (payload) openAnswerTabRef.current(payload);
    }, 150);
    return () => clearTimeout(timer);
  }, [pendingAnswer, active]);

  // บันทึก draft ของแท็บ lesson ทันที (T6a): ใช้ทั้งตอน debounce ครบและตอน flush (ออกจากหน้า สลับแท็บ)
  // อ่านโหนดจาก canvas จริงเมื่อเป็นแท็บที่ active เพราะ tabs ตามหลัง canvas อยู่ ~1 วินาที
  // คืน true เมื่อ server มีงานตรงกับ canvas แล้ว ; force = PUT แม้ดูเหมือนไม่เปลี่ยน (ก่อนส่งงาน T10a)
  // PUT ต่อคิวกัน การส่งงานจึงรอ autosave ที่ค้างอยู่ และ PUT เก่าไม่ทับของใหม่
  const draftQueueRef = useRef<Promise<unknown>>(Promise.resolve());
  // given: the canvas as it is about to be (Q186 ลบโหนดแล้วส่ง: React ยังไม่ได้วาดใหม่)
  const saveDraftNow = useCallback((
    tabId: string, lessonId: string, force = false, given?: { nodes: WorkflowTab['nodes']; edges: WorkflowTab['edges'] },
  ): Promise<boolean> => {
    const isActiveTab = activeTabIdRef.current === tabId;
    const snapshot = given ?? (isActiveTab ? canvasRef.current?.getSnapshot() : undefined);
    const known = tabsRef.current.find((t) => t.id === tabId);
    // อ่านโหนดตอนถูกเรียก ไม่ใช่ตอนถึงคิว: หลังสลับแท็บ canvas เป็นของแท็บอื่นแล้ว
    const nodes = snapshot?.nodes ?? known?.nodes;
    const edges = snapshot?.edges ?? known?.edges;
    if (!nodes || !edges) return Promise.resolve(false);
    const sent = draftSignature(nodes, edges);
    const put = async (): Promise<boolean> => {
      if (!force && draftSigRef.current[tabId] === sent) return true;
      setDraftStatus({ state: 'saving' });
      try {
        const saved = await saveLessonDraft(lessonId, draftWorkflowOf(nodes, edges));
        draftSigRef.current[tabId] = sent;
        setDraftStatus({ state: 'saved', at: new Date() });
        // server อาจแทนโหนด locked ด้วยค่าเฉลย: เปลี่ยนเฉพาะโหนดนั้น ผลรันของโหนดอื่นอยู่ครบ
        if (activeTabIdRef.current === tabId && canvasRef.current) {
          const current = canvasRef.current.getSnapshot();
          const merged = mergeServerLocked(current.nodes, saved.workflow);
          if (merged) {
            canvasRef.current.restoreSnapshot(merged, current.edges, current.viewport);
            draftSigRef.current[tabId] = draftSignature(merged, current.edges);
          }
        }
      } catch (err) {
        setDraftStatus({ state: 'error', message: err instanceof Error ? err.message : 'ไม่ทราบสาเหตุ' });
        if (err instanceof DraftRejectedError && activeTabIdRef.current === tabId) {
          const faultIds = [...err.nodeIds, ...err.invalidRefs.map((ref) => ref.node_id)];
          if (faultIds.length > 0) {
            canvasRef.current?.setNodeFaults(faultIds.map((nodeId) => ({ nodeId, description: err.message })));
          }
        }
        return false;
      }
      return true;
    };
    const run = draftQueueRef.current.then(put);
    draftQueueRef.current = run.catch(() => false);
    return run;
  }, []);

  // แท็บ lesson ที่ active ตอนนี้ และมีการแก้ที่ยังไม่ถึง server หรือไม่ (dirty)
  const activeLessonDraftState = useCallback(() => {
    const tab = tabsRef.current.find((t) => t.id === activeTabIdRef.current);
    const context = tab?.lessonContext;
    if (!tab || context?.mode !== 'lesson') return null;
    const snapshot = canvasRef.current?.getSnapshot();
    const nodes = snapshot?.nodes ?? tab.nodes;
    const edges = snapshot?.edges ?? tab.edges;
    const known = draftSigRef.current[tab.id];
    const signature = draftSignature(nodes, edges);
    return { tabId: tab.id, lessonId: context.lessonId, nodes, edges, signature, dirty: known !== undefined && known !== signature };
  }, []);

  // flush ทันที (ไม่รอ debounce) ก่อนสลับ/ปิดแท็บ หรือออกจาก /lab: เฉพาะแท็บ lesson ที่มีการแก้ค้าง
  const flushLessonDraft = useCallback(() => {
    const state = activeLessonDraftState();
    if (state?.dirty) void saveDraftNow(state.tabId, state.lessonId);
  }, [activeLessonDraftState, saveDraftNow]);

  useEffect(() => {
    flushDraftRef.current = flushLessonDraft;
  }, [flushLessonDraft]);

  const saveDraftForSubmit = useCallback(() => {
    const state = activeLessonDraftState();
    return state ? saveDraftNow(state.tabId, state.lessonId, true) : Promise.resolve(false);
  }, [activeLessonDraftState, saveDraftNow]);

  // Q183: โหนดบน canvas ที่ต่อ input ไม่ครบ (server ข้ามโหนดเหล่านี้ตอนตรวจ)
  // Q193: ชื่อชนิดเท่านั้น ชนิดเดียวกันรวมเป็นบรรทัดเดียว ไม่มี #n ซึ่งชวนสับสนกับเลขของเกณฑ์
  const findUnconnected = useCallback((): UnconnectedNode[] => {
    const snapshot = canvasRef.current?.getSnapshot();
    if (!snapshot) return [];
    const groups = new Map<string, UnconnectedNode>();
    for (const n of snapshot.nodes) {
      if (unconnectedReason(n, snapshot.edges) === null) continue;
      const locked = n.deletable === false || n.data?.lesson_state === 'locked';
      const key = `${n.type}|${locked}`;
      const group = groups.get(key) ?? { ids: [], name: nodeSpec(n.type)?.label ?? n.type ?? '', locked };
      group.ids.push(n.id);
      groups.set(key, group);
    }
    return [...groups.values()];
  }, []);
  const highlightNodes = useCallback((nodeIds: string[]) => canvasRef.current?.selectNodes(nodeIds), []);

  // Q186: ลบทางเดียวกับปุ่ม Delete (undo ได้) แล้วบันทึก draft จากผลที่ลบแล้ว
  const removeAndSaveForSubmit = useCallback((nodeIds: string[]) => {
    const state = activeLessonDraftState();
    const kept = canvasRef.current?.deleteNodes(nodeIds);
    return state && kept ? saveDraftNow(state.tabId, state.lessonId, true, kept) : Promise.resolve(false);
  }, [activeLessonDraftState, saveDraftNow]);

  // บันทึก draft อัตโนมัติ (T6a): เมื่อ "โครงสร้าง" ของแท็บ lesson เปลี่ยน (โหนด เส้น params ไฟล์ input ตำแหน่ง)
  // รอ 2 วินาทีแล้ว PUT ครั้งเดียว ผลรัน/สถานะไม่นับ จึงไม่ยิงถี่ระหว่างรัน
  useEffect(() => {
    const tab = tabs.find((t) => t.id === activeTabId);
    const context = tab?.lessonContext;
    if (!tab || context?.mode !== 'lesson' || isInitializing.current) return;
    const signature = draftSignature(tab.nodes, tab.edges);
    if (draftSigRef.current[tab.id] === undefined) {
      draftSigRef.current[tab.id] = signature; // แท็บที่กลับมาจาก localStorage: ถือว่าตรงกับที่บันทึกไว้
      return;
    }
    if (draftSigRef.current[tab.id] === signature) return;
    const timer = setTimeout(() => void saveDraftNow(tab.id, context.lessonId), 2000);
    return () => clearTimeout(timer);
  }, [tabs, activeTabId, saveDraftNow]);

  // ออกจากหน้า (T6): แท็บถูกซ่อน/ปิด -> ส่ง draft ที่ค้างด้วย fetch keepalive (ไม่ใช้ sendBeacon: ส่งได้แค่ POST)
  // ใหญ่เกิน 60 KB ส่งแบบนี้ไม่ได้ จึงให้เบราว์เซอร์ถามก่อนปิดแทน (beforeunload) แท็บ preview/answer ไม่เกี่ยว
  useEffect(() => {
    const flushKeepalive = () => {
      const state = activeLessonDraftState();
      if (!state?.dirty) return;
      const { body, bytes } = draftBody(draftWorkflowOf(state.nodes, state.edges));
      if (bytes > KEEPALIVE_LIMIT_BYTES) return;
      sendDraftKeepalive(state.lessonId, body);
      draftSigRef.current[state.tabId] = state.signature;
    };
    const onVisibility = () => { if (document.visibilityState === 'hidden') flushKeepalive(); };
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      const state = activeLessonDraftState();
      if (!state?.dirty) return;
      if (draftBody(draftWorkflowOf(state.nodes, state.edges)).bytes <= KEEPALIVE_LIMIT_BYTES) return; // pagehide ส่งให้
      event.preventDefault();
      event.returnValue = 'ยังบันทึกไม่เสร็จ ออกจากหน้านี้ไหม?';
    };
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('pagehide', flushKeepalive);
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => {
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('pagehide', flushKeepalive);
      window.removeEventListener('beforeunload', onBeforeUnload);
    };
  }, [activeLessonDraftState]);

  // แท็บ lesson กลายเป็นแท็บที่ใช้งาน (เปิดจากปุ่ม, กลับเข้า /lab, สลับแท็บ, หน้าต่างกลับมา focus): flush ที่ค้างก่อน
  // แล้วขอ draft จาก server ใหม่ ถ้าต่าง (ผู้สอนเปลี่ยนสถานะโหนด) แทนโหนด/เส้นด้วยของ server โหนดที่ id เดิมและข้อมูลเท่าเดิมคงตัวเดิมไว้ (ผลรันอยู่)
  const lastRefreshRef = useRef(0);
  const doRefresh = useCallback(async (state: NonNullable<ReturnType<typeof activeLessonDraftState>>) => {
    lastRefreshRef.current = Date.now();
    if (state.dirty) await saveDraftNow(state.tabId, state.lessonId);
    let draft;
    try {
      draft = await getLessonDraft(state.lessonId);
    } catch {
      return; // ออฟไลน์หรือไม่มีสิทธิ์แล้ว: คงที่เห็นอยู่
    }
    const canvas = canvasRef.current;
    if (activeTabIdRef.current !== state.tabId || !canvas) return;
    const snapshot = canvas.getSnapshot();
    const serverNodes = draft.workflow.nodes.map((n, index) => ({
      ...n,
      position: n.position ?? { x: (index % 3) * 320, y: Math.floor(index / 3) * 220 },
      data: { ...n.data, status: 'idle' as NodeStatus },
    }));
    const serverSig = draftSignature(serverNodes, draft.workflow.edges);
    const liveSig = draftSignature(snapshot.nodes, snapshot.edges);
    // แก้ค้างระหว่างรอ server (liveSig ไม่ตรงกับที่บันทึกล่าสุด): ไม่แทนที่ ปล่อยให้ autosave จัดการ
    if (serverSig !== liveSig && liveSig === draftSigRef.current[state.tabId]) {
      const mine = new Map(snapshot.nodes.map((n) => [n.id, n]));
      const merged = serverNodes.map((sn) => {
        const existing = mine.get(sn.id);
        return existing && nodeSignature(existing) === nodeSignature(sn) ? existing : sn;
      });
      canvas.restoreSnapshot(merged, draft.workflow.edges, snapshot.viewport);
      draftSigRef.current[state.tabId] = serverSig;
      setTabs((prev) => prev.map((t) => (t.id === state.tabId ? { ...t, nodes: merged, edges: draft.workflow.edges } : t)));
      if (draft.adjusted) void saveLessonDraft(state.lessonId, draftWorkflowOf(merged, draft.workflow.edges)).catch(() => {});
    }
    setTabs((prev) => prev.map((t) => {
      const context = t.lessonContext;
      if (t.id !== state.tabId || context?.mode !== 'lesson' || !context.panel) return t;
      return { ...t, lessonContext: { ...context, panel: { ...context.panel, openedHints: draft.openedHints, adjusted: draft.adjusted || context.panel.adjusted } } };
    }));
  }, [saveDraftNow]);
  const refreshingRef = useRef(false);
  const refreshLessonDraft = useCallback(async () => {
    if (refreshingRef.current) return; // เข้า /lab กับ focus มาพร้อมกัน: รอบเดียวพอ
    const state = activeLessonDraftState();
    if (!state) return;
    refreshingRef.current = true;
    try {
      await doRefresh(state);
    } finally {
      refreshingRef.current = false;
    }
  }, [activeLessonDraftState, doRefresh]);
  const refreshDraftRef = useRef(refreshLessonDraft);
  useEffect(() => {
    refreshDraftRef.current = refreshLessonDraft;
  }, [refreshLessonDraft]);

  const firstActiveRef = useRef(true);
  useEffect(() => {
    if (!active) {
      // ออกจาก /lab แล้ว: ข้อความ "ผู้สอนปรับ…" ของรอบนี้หมดอายุ (ค้างไว้ตลอดที่ยังอยู่ใน Lab ไม่ให้หายเพราะ refresh ซ้ำ)
      setTabs((prev) => (prev.some((t) => t.lessonContext?.panel?.adjusted)
        ? prev.map((t) => (t.lessonContext?.panel?.adjusted ? { ...t, lessonContext: { ...t.lessonContext, panel: { ...t.lessonContext.panel, adjusted: false } } } : t))
        : prev));
      return;
    }
    // ครั้งแรกรอให้แท็บจาก localStorage ถูกคืนลง canvas และตั้ง baseline ก่อน (~500ms)
    const delay = firstActiveRef.current ? 900 : 0;
    firstActiveRef.current = false;
    const timer = setTimeout(() => void refreshDraftRef.current(), delay);
    return () => clearTimeout(timer);
  }, [active]);
  useEffect(() => {
    const onFocus = () => {
      if (document.visibilityState === 'visible' && Date.now() - lastRefreshRef.current > 1500) void refreshDraftRef.current();
    };
    document.addEventListener('visibilitychange', onFocus);
    window.addEventListener('focus', onFocus);
    return () => {
      document.removeEventListener('visibilitychange', onFocus);
      window.removeEventListener('focus', onFocus);
    };
  }, []);

  // ออกจาก route /lab ภายในแอป (LabHost เก็บ editor ไว้แต่ซ่อน -> active เป็น false): flush ทันที
  useEffect(() => {
    if (!active) flushLessonDraft();
  }, [active, flushLessonDraft]);

  // ผู้สอนแก้ Lab หลังผู้เรียนมี draft (T6): เลือกเริ่มใหม่จาก starter ล่าสุด หรือทำต่อจากงานเดิม
  // ทั้งสองทาง PUT draft แล้วใช้ผลจาก server (โหนด locked ถูกปรับ, version ของ draft อัปเดต) คำใบ้ที่เปิดแล้วอยู่ที่ server ไม่หาย
  const resolveStaleDraft = useCallback(async (choice: 'continue' | 'restart') => {
    const tab = tabsRef.current.find((t) => t.id === activeTabIdRef.current);
    const context = tab?.lessonContext;
    if (!tab || context?.mode !== 'lesson' || !context.panel) return;
    try {
      const activity = await getLessonLearnerActivity(context.lessonId);
      const snapshot = canvasRef.current?.getSnapshot();
      let saved: Awaited<ReturnType<typeof saveLessonDraft>>;
      if (choice === 'restart') {
        saved = await saveLessonDraft(context.lessonId, activity.starterWorkflow);
        const nodes = saved.workflow.nodes.map((n, index) => ({
          ...n,
          position: n.position ?? { x: (index % 3) * 320, y: Math.floor(index / 3) * 220 },
          data: { ...n.data, status: 'idle' as NodeStatus },
        }));
        canvasRef.current?.restoreSnapshot(nodes, saved.workflow.edges, 'fit');
        setTabs((prev) => prev.map((t) => (t.id === tab.id ? { ...t, nodes, edges: saved.workflow.edges } : t)));
        draftSigRef.current[tab.id] = draftSignature(nodes, saved.workflow.edges);
      } else {
        const nodes = snapshot?.nodes ?? tab.nodes;
        const edges = snapshot?.edges ?? tab.edges;
        saved = await saveLessonDraft(context.lessonId, draftWorkflowOf(nodes, edges));
        const merged = mergeServerLocked(nodes, saved.workflow);
        if (merged) canvasRef.current?.restoreSnapshot(merged, edges, snapshot?.viewport ?? 'fit');
        draftSigRef.current[tab.id] = draftSignature(merged ?? nodes, edges);
      }
      setDraftStatus({ state: 'saved', at: new Date() });
      setTabs((prev) => prev.map((t) => {
        if (t.id !== tab.id || !t.lessonContext?.panel) return t;
        return {
          ...t,
          lessonContext: {
            ...t.lessonContext,
            panel: {
              ...t.lessonContext.panel,
              version: activity.version,
              instructionsMd: activity.instructionsMd,
              instructionsHtml: activity.instructionsHtml,
              hintCount: activity.hintCount,
              openedHints: saved.openedHints,
              criteria: activity.criteria,
              allowedNodeTypes: activity.allowedNodeTypes,
              epochLimit: activity.epochLimit,
              staleDraft: undefined,
            },
          },
        };
      }));
    } catch (err) {
      setLabNotice(err instanceof Error ? err.message : 'ปรับงานให้ตรงกับ Lab ล่าสุดไม่สำเร็จ');
    }
  }, []);

  // คำใบ้ที่เพิ่งเปิด: เก็บในแผงของแท็บนั้น (server นับเอง ที่นี่แค่แสดง)
  const handleHintOpened = useCallback((hint: NextHint) => {
    setTabs((prev) => prev.map((tab) => {
      const context = tab.lessonContext;
      if (tab.id !== activeTabId || context?.mode !== 'lesson' || !context.panel) return tab;
      const openedHints = hint.opened > context.panel.openedHints.length
        ? [...context.panel.openedHints, hint.hint]
        : context.panel.openedHints;
      return { ...tab, lessonContext: { ...context, panel: { ...context.panel, openedHints, hintCount: hint.total } } };
    }));
  }, [activeTabId]);

  useEffect(() => {
    if (!labNotice) return;
    const timer = setTimeout(() => setLabNotice(null), 6000);
    return () => clearTimeout(timer);
  }, [labNotice]);

  const handleAddNodeFromLibrary = useCallback((nodeType: string) => {
    canvasRef.current?.addNode(nodeType);
  }, []);

  const handleAddNodeAt = useCallback((nodeType: string, clientX: number, clientY: number) => {
    canvasRef.current?.addNodeAt(nodeType, clientX, clientY);
  }, []);

  // กลับมาที่ /lab: รอให้ layout คำนวณขนาด canvas ใหม่ (หน้าต่างอาจเปลี่ยนขนาดระหว่างซ่อน) แล้ว fit view
  const wasActiveRef = useRef(active);
  useEffect(() => {
    const becameActive = active && !wasActiveRef.current;
    wasActiveRef.current = active;
    if (!becameActive) return;
    // ระหว่างซ่อน ผู้ใช้อาจแก้หรือลบ template ที่หน้า Templates: ให้คลังใน Lab โหลดรายการใหม่
    bumpTemplateList();
    let second = 0;
    const first = requestAnimationFrame(() => {
      second = requestAnimationFrame(() => canvasRef.current?.fitView());
    });
    return () => {
      cancelAnimationFrame(first);
      cancelAnimationFrame(second);
    };
  }, [active, bumpTemplateList]);

  return (
    <div data-lab-theme={theme} className={`viper-app w-screen h-[100dvh] flex flex-col overflow-hidden bg-[var(--lab-bg)] text-[color:var(--lab-ink)] ${isCompactMobile ? 'compact-mobile' : ''}`}>
      {/* หัวของแพลตฟอร์ม (Header) แสดงอยู่เหนือ editor ใน LabHost แล้ว (ชื่อผู้ใช้ แผงจัดการผู้ใช้ของ admin และ Log out อยู่ที่นั่น) */}
      {/* แถวหัว Lab และพื้นที่ทำงานใช้ชุดสีมืดเสมอ แม้แพลตฟอร์มเป็นธีมสว่าง (dialog ที่เปิดจากแถวหัวยังตามธีมแพลตฟอร์ม) */}
      <div data-lab-theme={LAB_FORCE_DARK ? 'dark' : theme} data-lab-canvas={LAB_DARK_CANVAS ? 'dark' : 'theme'} data-lab-nodes={LAB_LIGHT_NODES ? 'light' : 'dark'} className="contents">
      {/* redesign R16 (Q-D5): จอแคบแจ้งว่าใช้คอมพิวเตอร์สะดวกกว่า ปิดได้ จำไว้ในแท็บนี้ ; จอกว้างซ่อนด้วย CSS */}
      {!smallScreenNoticeClosed && (
        <div className="lab-small-screen-notice flex items-center gap-2 border-b border-[var(--lab-line)] bg-[var(--lab-subtle)] px-3 text-[13px] text-[var(--lab-ink)]" role="note">
          <Monitor size={16} aria-hidden="true" className="shrink-0 text-[var(--lab-muted)]" />
          <span className="min-w-0 flex-1 truncate">Lab ใช้บนคอมพิวเตอร์หรือแท็บเล็ตสะดวกกว่า</span>
          <button
            type="button"
            aria-label="ปิดคำแนะนำเรื่องขนาดจอ"
            className="flex h-8 w-8 shrink-0 touch-manipulation items-center justify-center rounded-md text-[var(--lab-muted)] hover:text-[var(--lab-ink)]"
            onClick={closeSmallScreenNotice}
          >
            <X size={16} />
          </button>
        </div>
      )}
      <div className="viper-header relative z-30 flex min-h-11 items-center gap-2 border-b border-[var(--lab-line)] bg-[var(--lab-panel)] px-3 sm:gap-3 sm:px-5">
        <div className="flex min-w-0 flex-1 items-center gap-2 sm:gap-3">
          <button
            type="button"
            onClick={() => navigate(lastPlatformPath() ?? '/')}
            aria-label="กลับหน้าก่อนหน้า"
            title="กลับหน้าก่อนหน้า"
            className="flex h-8 w-8 shrink-0 touch-manipulation items-center justify-center rounded-md border border-[var(--lab-line)] bg-[var(--lab-panel)] text-[var(--lab-ink)] hover:border-[var(--lab-blue)]"
          >
            <ArrowLeft size={16} />
          </button>
          <h1 className="min-w-0 truncate text-[13px] font-semibold text-[var(--lab-ink)]" title={activeTabName}>{activeTabName}</h1>
        </div>
        <WorkflowControls isRunning={isRunning} />
        {platformMenu && (
          <button
            type="button"
            onClick={platformMenu.toggle}
            aria-expanded={platformMenu.open}
            aria-label={platformMenu.open ? 'ซ่อนเมนูแพลตฟอร์ม' : 'เมนูแพลตฟอร์ม (บัญชี หน้าอื่น ออกจากระบบ)'}
            title="เมนูแพลตฟอร์ม"
            className="flex h-8 shrink-0 touch-manipulation items-center justify-center rounded-md border border-[var(--lab-line)] bg-[var(--lab-panel)] px-2 text-[12px] font-semibold text-[var(--lab-muted)] hover:border-[var(--lab-blue)]"
          >
            {platformMenu.open ? 'ซ่อนเมนู' : 'เมนู'}
          </button>
        )}
        <button
          type="button"
          onClick={() => setHelpOpen(true)}
          aria-label="วิธีใช้ VIPER Lab"
          title="วิธีใช้ VIPER Lab"
          className="flex h-8 w-8 shrink-0 touch-manipulation items-center justify-center rounded-full text-[var(--lab-muted)] hover:bg-[var(--lab-subtle)] hover:text-[var(--lab-ink)]"
        >
          <CircleHelp size={18} />
        </button>
        {answerContext && (
          <button
            type="button"
            onClick={() => setAnswerTemplateOpen(true)}
            disabled={isRunning || savingAnswer}
            aria-label="โหลด Template"
            title="โหลด Template"
            className="flex h-8 shrink-0 touch-manipulation items-center justify-center gap-1.5 rounded-md border border-[var(--lab-line)] bg-[var(--lab-panel)] px-2.5 text-xs font-semibold text-[var(--lab-ink)] hover:border-[var(--lab-blue)] hover:bg-[var(--lab-subtle)] disabled:cursor-not-allowed disabled:opacity-45"
          >
            <FolderOpen size={15} />
            <span className="hidden sm:inline">โหลด Template</span>
          </button>
        )}
        {activeLessonContext && !answerContext ? null : answerContext ? (
          <button
            type="button"
            onClick={() => void handleSaveAnswer()}
            disabled={isRunning || savingAnswer}
            aria-label="เก็บเฉลย"
            title="เก็บเฉลย"
            className="flex h-8 shrink-0 touch-manipulation items-center justify-center gap-1.5 rounded-md border border-[var(--lab-line)] bg-[var(--lab-panel)] px-2.5 text-xs font-semibold text-[var(--lab-ink)] hover:border-[var(--lab-blue)] hover:bg-[var(--lab-subtle)] disabled:cursor-not-allowed disabled:opacity-45"
          >
            <Save size={15} />
            <span className="hidden sm:inline">{savingAnswer ? 'กำลังเก็บ…' : 'เก็บเฉลย'}</span>
          </button>
        ) : (
          <button
            type="button"
            onClick={() => setSaveTemplateOpen(true)}
            disabled={isRunning}
            aria-label="เก็บ Template"
            title="Template"
            className="flex h-8 shrink-0 touch-manipulation items-center justify-center gap-1.5 rounded-md border border-[var(--lab-line)] bg-[var(--lab-panel)] px-2.5 text-xs font-semibold text-[var(--lab-ink)] hover:border-[var(--lab-blue)] hover:bg-[var(--lab-subtle)] disabled:cursor-not-allowed disabled:opacity-45"
          >
            <Save size={15} />
            <span className="hidden sm:inline">Template</span>
          </button>
        )}
        <button
          type="button"
          onClick={isRunning ? handleStop : handleStart}
          aria-label={isRunning ? 'หยุดรัน' : 'เริ่มรัน'}
          className={`flex h-8 min-w-8 shrink-0 touch-manipulation items-center justify-center gap-1.5 rounded-md px-2.5 text-xs font-semibold sm:min-w-[82px] ${isRunning ? 'bg-[var(--lab-danger)] text-[color:var(--lab-on-danger)] hover:brightness-95' : 'bg-[var(--lab-action)] text-[color:var(--lab-on-action)] hover:bg-[var(--lab-action-hover)]'}`}
        >
          {isRunning ? <Square size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
          <span className="workflow-control-label">{isRunning ? 'หยุด' : 'เริ่มรัน'}</span>
        </button>
      </div>
      <WorkflowTabs tabs={tabs.map(t => ({ id: t.id, name: t.name }))} activeTabId={activeTabId} onSwitch={handleSwitchTab} onAdd={handleAddTab} onClose={handleCloseTab} onRename={handleRenameTab} />
      <div className="viper-canvas-toolbar flex items-center border-b border-[var(--lab-line)] bg-[var(--lab-panel)] px-3 py-1">
        <span className="rounded-[5px] border border-[var(--lab-line)] px-2 py-0.5 text-[12px] font-medium text-[var(--lab-muted)]">{activeTab?.nodes.length ?? 0} โหนด</span>
        <a href="https://reactflow.dev" target="_blank" rel="noopener noreferrer" aria-label="React Flow attribution" className="viper-flow-attribution ml-auto text-[12px] text-[var(--lab-muted)] hover:text-[var(--lab-ink)]">React Flow</a>
      </div>
      <div className="flex flex-grow overflow-hidden relative">
        <LessonLabReactContext.Provider value={activeLessonContext}>
          <ReactFlowProvider>
            <Sidebar
              getCurrentWorkflow={getCurrentWorkflow}
              onLoadPlatformTemplate={handleLoadPlatformTemplate}
              onAddNode={handleAddNodeFromLibrary}
              onAddNodeAt={handleAddNodeAt}
              templateRefreshKey={templateRefreshKey}
            />
            <div className="flex-1 h-full relative">
              <FlowCanvas ref={canvasRef} isRunning={isRunning} onPipelineDone={handleStop} onFlowChange={handleFlowChange} currentTabName={activeTabName} active={active && !saveTemplateOpen && !helpOpen && !answerTemplateOpen} />
            </div>
            {/* แผงโจทย์เป็นคอลัมน์ข้าง canvas (จอแคบเป็นแถบลอยด้านล่าง) ไม่ทับโหนด */}
            {hasLessonPanel && activeLessonContext && (
              <LessonLabPanel context={activeLessonContext} draftStatus={draftStatus} onHintOpened={handleHintOpened} onResolveStale={resolveStaleDraft} onSaveDraft={saveDraftForSubmit} findUnconnected={findUnconnected} onHighlight={highlightNodes} onRemoveAndSave={removeAndSaveForSubmit} active={active} />
            )}
          </ReactFlowProvider>
        </LessonLabReactContext.Provider>
      </div>
      </div>
      {labNotice && (
        <div
          role="status"
          className="pointer-events-none fixed bottom-4 left-1/2 z-[120] max-w-[90vw] -translate-x-1/2 rounded-md border border-teal-500/50 bg-gray-900/95 px-4 py-2 text-sm text-teal-200 shadow-lg"
        >
          {labNotice}
        </div>
      )}
      {helpOpen && <LabHelpDialog onClose={() => setHelpOpen(false)} />}
      {saveTemplateOpen && (
        <SaveTemplateDialog getCurrentWorkflow={getCurrentWorkflow} onSaveFile={() => canvasRef.current?.saveFile()} onImport={handleImportWorkflow} onClose={() => setSaveTemplateOpen(false)} onSaved={bumpTemplateList} />
      )}
      {answerTemplateOpen && answerContext && (
        <AnswerTemplatePicker onPick={handleAnswerTemplate} onClose={() => setAnswerTemplateOpen(false)} />
      )}
      {answerConfirm && (
        <AnswerConfirmDialog
          lessonId={answerConfirm.lessonId}
          save={answerConfirm.save}
          currentVersion={answerConfirm.currentVersion}
          inUseVersion={answerConfirm.inUseVersion}
          submissionCount={answerConfirm.submissionCount}
          onClose={(error) => {
            setAnswerConfirm(null);
            if (error) setLabNotice(error);
          }}
          onUsed={(version) => {
            const same = version === answerConfirm.currentVersion;
            setAnswerConfirm(null);
            setLabNotice(same ? `เฉลยเหมือนเดิม ยังเป็น version ${version}` : 'ใช้เป็นเฉลยของบทนี้แล้ว');
          }}
        />
      )}
    </div>
  );
}
