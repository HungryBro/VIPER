// File: src/pages/LabPage.tsx (editor เดิมจาก src/App.tsx ย้ายมาเป็นหน้า /lab ใน T4)
import { useState, useRef, useEffect, useLayoutEffect, useCallback, useSyncExternalStore } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, CircleHelp, Play, Save, Square } from 'lucide-react';
import { ReactFlowProvider } from 'reactflow';
import 'reactflow/dist/style.css';

import Sidebar from '../components/sidebar';
import FlowCanvas, { type FlowCanvasHandle } from '../FlowCanvas';
import WorkflowControls from '../components/WorkflowControls';
import WorkflowTabs from '../components/WorkflowTabs';
import LabHelpDialog from '../platform/LabHelpDialog';

import { sanitizeWorkflowDocument, type TemplateDetail } from '../lib/templateApi';
import { AnswerAccessError, DraftRejectedError, InvalidAnswerRefsError, saveAnswerTemplate, saveLessonDraft } from '../lib/learningApi';
import { nodeSpec } from '../lib/nodeCatalog';
import { labBridge, type AnswerBridgePayload } from '../platform/labBridge';
import { STORAGE_KEY_APP_TABS, STORAGE_KEY_ACTIVE_TAB } from '../lib/labStorage';
import { usePlatformTheme } from '../platform/theme';
import SaveTemplateDialog from '../platform/SaveTemplateDialog';
import AnswerConfirmDialog from '../platform/AnswerConfirmDialog';
import LessonLabPanel from '../platform/LessonLabPanel';
import type { DraftStatus } from '../platform/draftStatus';
import { draftSignature, draftWorkflowOf, mergeServerLocked } from '../platform/draftSync';
import { LessonLabReactContext } from '../platform/lessonLabContext';
import type { ImportTarget, ImportedWorkflow } from '../platform/ImportWorkflowPanel';
import type { WorkflowTab, NodeStatus } from '../types';
import type { NextHint } from '../platform/types';

const COMPACT_MOBILE_QUERY = '(max-width: 767px), (max-height: 560px) and (pointer: coarse)';

// true = พื้นที่ทำงานของ Lab ล็อกชุดสีมืดเสมอ (แบบเดิม), false = ทดลองแบบ A: ตามธีมแพลตฟอร์ม รวมโหนดบน canvas (สีโหนดธีมสว่างอยู่ใน index.css)
const LAB_FORCE_DARK: boolean = false;

// true = canvas (พื้น เส้นเชื่อม Controls MiniMap ปุ่ม Save/Load/Clear) เป็นสีมืดเสมอ กรอบรอบๆ ตามธีม, false = canvas ตามธีม
const LAB_DARK_CANVAS: boolean = false;

// true = โหนดสว่างตามธีม (แบบ A), false = โหนดสีมืดเสมอ (แบบ B) มีผลเมื่อธีมสว่างและ canvas ตามธีม
const LAB_LIGHT_NODES: boolean = false;

// `active` เป็น false เมื่อ editor ถูกเก็บ mount ไว้แต่ซ่อนอยู่หลัง route อื่น (ดู LabHost ใน src/App.tsx)
// งานที่รัน การแก้ undo/redo, Log panel และ clipboard จึงอยู่ครบเมื่อกลับมา
// platformMenu: LabHost ส่งมาเฉพาะโทรศัพท์แนวนอนที่ซ่อน header แพลตฟอร์มไว้ (B7b) ปุ่มนี้เปิด/ปิด header นั้น
type PlatformMenuToggle = { open: boolean; toggle: () => void };

export default function LabPage({ active = true, platformMenu }: { active?: boolean; platformMenu?: PlatformMenuToggle }) {
  const navigate = useNavigate();
  const [theme] = usePlatformTheme();
  const [isRunning, setIsRunning] = useState(false);
  const [saveTemplateOpen, setSaveTemplateOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  // เก็บเฉลยสำเร็จ: รอถามว่าจะตั้งเป็นเฉลยที่ใช้งานอยู่เลยไหม (plan ข้อ 33)
  const [answerConfirm, setAnswerConfirm] = useState<{
    lessonId: string; templateId: string; inUseVersion: number | null; submissionCount: number;
  } | null>(null);
  const [savingAnswer, setSavingAnswer] = useState(false);
  // บันทึก draft อัตโนมัติของแท็บ lesson (T6a): sig ล่าสุดที่ตรงกับ server ของแต่ละแท็บ และสถานะที่แสดงในแผงโจทย์
  const draftSigRef = useRef<Record<string, string>>({});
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

          if (node.type === 'image-input') {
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
  const openAnswerTab = useCallback((payload: AnswerBridgePayload) => {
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
      const sameAsServer = mode !== 'lesson' || draftSignature(existing.nodes, existing.edges) === serverSig;
      const refreshed = mode === 'answer' || sameAsServer ? existing : { ...existing, nodes: cleanNodes, edges };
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
    syncCanvasToCurrentTab();
    const targetTab = tabs.find((t) => t.id === newTabId);
    if (targetTab && canvasRef.current) {
      setActiveTabId(newTabId);
      setTimeout(() => {
        const cleanNodes = targetTab.nodes.map(n => ({ ...n, data: { ...n.data, status: 'idle' as NodeStatus } }));
        canvasRef.current?.restoreSnapshot(cleanNodes, targetTab.edges, targetTab.viewport);
      }, 0);
    }
  };

  const handleAddTab = () => {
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

  const handleSaveAnswer = useCallback(async () => {
    if (!answerContext || savingAnswer) return;
    const snapshot = canvasRef.current?.getSnapshot();
    if (!snapshot || snapshot.nodes.length === 0) {
      setLabNotice('ยังไม่มีโหนดบน canvas จะเก็บเฉลยไม่ได้');
      return;
    }
    setSavingAnswer(true);
    try {
      // ส่ง snapshot เต็ม ไม่ผ่าน sanitizeWorkflowDocument: server ตัดผลรันเองแล้ว (T3b-2 ข้อ 6)
      const result = await saveAnswerTemplate(answerContext.lessonId, {
        workflow: { version: 1, nodes: snapshot.nodes, edges: snapshot.edges },
      });
      setAnswerConfirm({
        lessonId: answerContext.lessonId,
        templateId: result.template.id,
        inUseVersion: result.inUseVersion,
        submissionCount: result.submissionCount,
      });
    } catch (err) {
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
    } finally {
      setSavingAnswer(false);
    }
  }, [answerContext, savingAnswer]);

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
    const timer = setTimeout(() => {
      void (async () => {
        const latest = tabsRef.current.find((t) => t.id === tab.id);
        if (!latest) return;
        const sent = draftSignature(latest.nodes, latest.edges);
        setDraftStatus({ state: 'saving' });
        try {
          const saved = await saveLessonDraft(context.lessonId, draftWorkflowOf(latest.nodes, latest.edges));
          draftSigRef.current[tab.id] = sent;
          setDraftStatus({ state: 'saved', at: new Date() });
          // server อาจแทนโหนด locked ด้วยค่าเฉลย: เปลี่ยนเฉพาะโหนดนั้น ผลรันของโหนดอื่นอยู่ครบ
          if (activeTabIdRef.current === tab.id && canvasRef.current) {
            const snapshot = canvasRef.current.getSnapshot();
            const merged = mergeServerLocked(snapshot.nodes, saved.workflow);
            if (merged) {
              canvasRef.current.restoreSnapshot(merged, snapshot.edges, snapshot.viewport);
              draftSigRef.current[tab.id] = draftSignature(merged, snapshot.edges);
            }
          }
        } catch (err) {
          setDraftStatus({ state: 'error', message: err instanceof Error ? err.message : 'ไม่ทราบสาเหตุ' });
          if (err instanceof DraftRejectedError && activeTabIdRef.current === tab.id) {
            const faultIds = [...err.nodeIds, ...err.invalidRefs.map((ref) => ref.node_id)];
            if (faultIds.length > 0) {
              canvasRef.current?.setNodeFaults(faultIds.map((nodeId) => ({ nodeId, description: err.message })));
            }
          }
        }
      })();
    }, 2000);
    return () => clearTimeout(timer);
  }, [tabs, activeTabId]);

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
      <div className="viper-header relative z-30 flex min-h-11 items-center gap-2 border-b border-[var(--lab-line)] bg-[var(--lab-panel)] px-3 sm:gap-3 sm:px-5">
        <div className="flex min-w-0 flex-1 items-center gap-2 sm:gap-3">
          <button
            type="button"
            onClick={() => navigate('/')}
            aria-label="กลับหน้าหลัก"
            title="กลับหน้าหลัก"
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
            className="flex h-8 shrink-0 touch-manipulation items-center justify-center rounded-md border border-[var(--lab-line)] bg-[var(--lab-panel)] px-2 text-[11px] font-semibold text-[var(--lab-muted)] hover:border-[var(--lab-blue)]"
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
          aria-label={isRunning ? 'Stop' : 'Start'}
          className={`flex h-8 min-w-8 shrink-0 touch-manipulation items-center justify-center gap-1.5 rounded-md px-2.5 text-xs font-semibold sm:min-w-[82px] ${isRunning ? 'bg-[var(--lab-danger)] text-[color:var(--lab-on-danger)] hover:brightness-95' : 'bg-[var(--lab-action)] text-white hover:bg-[var(--lab-action-hover)]'}`}
        >
          {isRunning ? <Square size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
          <span className="workflow-control-label">{isRunning ? 'Stop' : 'Start'}</span>
        </button>
      </div>
      <WorkflowTabs tabs={tabs.map(t => ({ id: t.id, name: t.name }))} activeTabId={activeTabId} onSwitch={handleSwitchTab} onAdd={handleAddTab} onClose={handleCloseTab} onRename={handleRenameTab} />
      <div className="viper-canvas-toolbar flex items-center border-b border-[var(--lab-line)] bg-[var(--lab-panel)] px-3 py-1">
        <span className="rounded-[5px] border border-[var(--lab-line)] px-2 py-0.5 text-[11px] font-medium text-[var(--lab-muted)]">{activeTab?.nodes.length ?? 0} โหนด</span>
        <a href="https://reactflow.dev" target="_blank" rel="noopener noreferrer" aria-label="React Flow attribution" className="viper-flow-attribution ml-auto text-[10px] text-[var(--lab-muted)] hover:text-[var(--lab-ink)]">React Flow</a>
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
              <FlowCanvas ref={canvasRef} isRunning={isRunning} onPipelineDone={handleStop} onFlowChange={handleFlowChange} currentTabName={activeTabName} active={active && !saveTemplateOpen && !helpOpen} />
            </div>
            {/* แผงโจทย์เป็นคอลัมน์ข้าง canvas (จอแคบเป็นแถบลอยด้านล่าง) ไม่ทับโหนด */}
            {hasLessonPanel && activeLessonContext && (
              <LessonLabPanel context={activeLessonContext} draftStatus={draftStatus} onHintOpened={handleHintOpened} />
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
      {answerConfirm && (
        <AnswerConfirmDialog
          lessonId={answerConfirm.lessonId}
          templateId={answerConfirm.templateId}
          inUseVersion={answerConfirm.inUseVersion}
          submissionCount={answerConfirm.submissionCount}
          onClose={() => setAnswerConfirm(null)}
          onUsed={() => {
            setAnswerConfirm(null);
            setLabNotice('ใช้เป็นเฉลยของบทนี้แล้ว');
          }}
        />
      )}
    </div>
  );
}
