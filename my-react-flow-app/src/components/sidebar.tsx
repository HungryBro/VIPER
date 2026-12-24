// src/components/sidebar.tsx
import React, { useMemo, useState, useCallback, useEffect, useRef } from 'react';
import { ChevronDown, PanelLeftClose, PanelLeftOpen } from 'lucide-react';
import { TEMPLATE_INFO, type TemplateInfo } from '../lib/templateInfo';
import { listOfficialTemplates, loadPlatformTemplate, type CurrentWorkflow, type TemplateDetail } from '../lib/templateApi';
import { sidebarGroups } from '../lib/nodeCatalog';
import AlgorithmInfoModal from './modals/AlgorithmInfoModal';
import { useLessonLabContext } from '../platform/lessonLabContext';
import TemplatePlatformLibrary, { type PlatformTemplateView } from './TemplatePlatformLibrary';

interface TemplateJobGroup {
  name: string;
  headerColor: string;
  templates: TemplateInfo[];
  sortOrder: number;
}

interface SidebarProps {
  getCurrentWorkflow: () => CurrentWorkflow | null;
  onLoadPlatformTemplate: (template: TemplateDetail) => void;
  /** ส่งต่อให้ TemplatePlatformLibrary: เปลี่ยนค่าเมื่อรายการ template ต้องโหลดใหม่ (A4f) */
  templateRefreshKey?: number;
  onAddNode: (nodeType: string) => void;
  /** Drop a node under a screen point: a long-press drag with a finger or pen (HTML5 drag does not work with touch). */
  onAddNodeAt?: (nodeType: string, clientX: number, clientY: number) => void;
}

const COMPACT_MOBILE_QUERY = '(max-width: 767px), (max-height: 560px) and (pointer: coarse)';

// รายการ template แบบเก่าในแท็บ Official ถูกซ่อนไว้ ห้ามลบบล็อกนี้ เพราะเป็นทางเดียว
// ที่เปิดเมนูคลิกขวาและหน้า "About Algorithm" ได้ ตั้งเป็น true เพื่อเปิดกลับ
// ใส่ type เป็น boolean เพื่อให้ TypeScript ยังตรวจโค้ดในบล็อกนี้เหมือนโค้ดที่ทำงานจริง
const SHOW_LEGACY_TEMPLATE_LIST: boolean = false;

// ปุ่ม NODES/TEMPLATES ในคลังถูกซ่อนตาม mockup v2 (เปิด template ได้จากหน้า /templates ด้วย "เปิดใน Lab")
// โค้ด TemplatePlatformLibrary ยังอยู่ครบ ตั้งเป็น true เพื่อเปิดแท็บ TEMPLATES กลับมา
const SHOW_LAB_TEMPLATES_TAB: boolean = false;

// Library colours follow the node on the canvas: fill = {colour}-600 (the node's Run button), dark = {colour}-400 (node title,
// group heading on the dark theme), light = {colour}-700 (group heading on the light theme and the button hover).
const GROUP_PALETTE: Record<string, { fill: string; dark: string; light: string }> = {
  'Input': { fill: '#0d9488', dark: '#2dd4bf', light: '#0f766e' },
  'Enhancement': { fill: '#4f46e5', dark: '#818cf8', light: '#4338ca' },
  'Restoration': { fill: '#dc2626', dark: '#f87171', light: '#b91c1c' },
  'Segmentation': { fill: '#ca8a04', dark: '#facc15', light: '#a16207' },
  'Frequency Domain': { fill: '#4d7c0f', dark: '#a3e635', light: '#3f6212' },
  'Feature Extraction': { fill: '#16a34a', dark: '#4ade80', light: '#15803d' },
  'Matching': { fill: '#ea580c', dark: '#fb923c', light: '#c2410c' },
  'Object Alignment': { fill: '#9333ea', dark: '#c084fc', light: '#7e22ce' },
  'Classification': { fill: '#db2777', dark: '#f472b6', light: '#be185d' },
  'Evaluation': { fill: '#d97706', dark: '#fbbf24', light: '#b45309' },
  'Object Detection & XAI': { fill: '#0891b2', dark: '#22d3ee', light: '#0e7490' },
  'Quality Assessment': { fill: '#2563eb', dark: '#60a5fa', light: '#1d4ed8' },
  'Saver': { fill: '#4b5563', dark: '#9ca3af', light: '#374151' },
};
// redesign R6: ชื่อหมวดภาษาไทย ชื่อเดิมภาษาอังกฤษยังเป็นกุญแจของ GROUP_PALETTE และแสดงเป็นคำรอง
const GROUP_LABEL_TH: Record<string, string> = {
  'Input': 'นำเข้าภาพ',
  'Enhancement': 'ปรับปรุงภาพ',
  'Restoration': 'ฟื้นฟูภาพ',
  'Segmentation': 'แบ่งส่วนภาพ',
  'Frequency Domain': 'โดเมนความถี่',
  'Feature Extraction': 'สกัดจุดเด่น',
  'Matching': 'จับคู่จุดเด่น',
  'Object Alignment': 'จัดแนวภาพ',
  'Classification': 'จำแนกประเภท',
  'Evaluation': 'ประเมินผล',
  'Object Detection & XAI': 'ตรวจจับวัตถุและอธิบายผล',
  'Quality Assessment': 'วัดคุณภาพภาพ',
  'Saver': 'บันทึกผล',
};
// ผู้ใช้สั่ง (20 ธ.ค.): หัวหมวดโหนดกลับเป็นชื่ออังกฤษอย่างเดียว ตั้งเป็น true เพื่อแสดงชื่อไทยพร้อมชื่ออังกฤษรองอีกครั้ง
const SHOW_GROUP_LABEL_TH: boolean = false;
const GroupName = ({ name }: { name: string }) => (
  SHOW_GROUP_LABEL_TH ? (
    <span className="flex flex-col leading-tight">
      <span>{GROUP_LABEL_TH[name] ?? name}</span>
      {GROUP_LABEL_TH[name] && <span className="text-[12px] font-medium text-[var(--lab-muted)]">{name}</span>}
    </span>
  ) : <span className="uppercase">{name}</span>
);
const FALLBACK_PALETTE = { fill: '#4b5563', dark: '#9ca3af', light: '#374151' };

// --- Icons ---
const Icons: Record<string, React.FC<{ className?: string }>> = {
  Input: (p) => (
    <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="17 8 12 3 7 8" />
      <line x1="12" y1="3" x2="12" y2="15" />
    </svg>
  ),
  Template: (p) => (
    <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
      <polyline points="14 2 14 8 20 8"></polyline>
      <line x1="16" y1="13" x2="8" y2="13"></line>
      <line x1="16" y1="17" x2="8" y2="17"></line>
      <polyline points="10 9 9 9 8 9"></polyline>
    </svg>
  )
};

const Sidebar = ({ getCurrentWorkflow, onLoadPlatformTemplate, onAddNode, onAddNodeAt, templateRefreshKey }: SidebarProps) => {

  const [activeTab, setActiveTab] = useState<'nodes' | 'templates'>('nodes');
  const [templateView, setTemplateView] = useState<PlatformTemplateView>('official');
  const [openNodeGroups, setOpenNodeGroups] = useState<Record<string, boolean>>({});
  const [openTemplateGroups, setOpenTemplateGroups] = useState<Record<string, boolean>>({});
  const [collapsed, setCollapsed] = useState(() => (
    typeof window !== 'undefined' && window.matchMedia(COMPACT_MOBILE_QUERY).matches
  ));

  const [contextMenu, setContextMenu] = useState({
    visible: false,
    x: 0,
    y: 0,
    template: null as TemplateInfo | null,
  });

  const [aboutModal, setAboutModal] = useState({
    visible: false,
    template: null as TemplateInfo | null,
  });

  useEffect(() => {
    const close = () => setContextMenu((c) => ({ ...c, visible: false }));
    document.addEventListener("click", close);
    return () => document.removeEventListener("click", close);
  }, []);

  useEffect(() => {
    const mediaQuery = window.matchMedia(COMPACT_MOBILE_QUERY);
    const collapseForSmallScreens = () => {
      if (mediaQuery.matches) setCollapsed(true);
    };
    mediaQuery.addEventListener('change', collapseForSmallScreens);
    return () => mediaQuery.removeEventListener('change', collapseForSmallScreens);
  }, []);

  const addNodeFromLibrary = (nodeType: string) => {
    onAddNode(nodeType);
    if (window.matchMedia(COMPACT_MOBILE_QUERY).matches) setCollapsed(true);
  };

  const loadOfficialTemplate = useCallback(async (officialKey: string) => {
    const official = (await listOfficialTemplates()).find((item) => item.official_key === officialKey);
    if (official) onLoadPlatformTemplate(await loadPlatformTemplate(official.id));
  }, [onLoadPlatformTemplate]);

  const openContextMenu = (event: React.MouseEvent, t: TemplateInfo) => {
    event.preventDefault();
    setContextMenu({
      visible: true,
      x: event.clientX,
      y: event.clientY,
      template: t,
    });
  };

  const getTemplateStyles = (color: string) => {
    const colorMap: Record<string, { border: string, stripe: string, text: string, hoverText: string }> = {
      green: { border: 'hover:border-green-500/50', stripe: 'bg-green-500', text: 'text-green-400', hoverText: 'group-hover:text-green-300' },
      pink: { border: 'hover:border-pink-500/50', stripe: 'bg-pink-500', text: 'text-pink-400', hoverText: 'group-hover:text-pink-300' },
      orange: { border: 'hover:border-orange-500/50', stripe: 'bg-orange-500', text: 'text-orange-400', hoverText: 'group-hover:text-orange-300' },
      purple: { border: 'hover:border-purple-500/50', stripe: 'bg-purple-500', text: 'text-purple-400', hoverText: 'group-hover:text-purple-300' },
      blue: { border: 'hover:border-blue-500/50', stripe: 'bg-blue-500', text: 'text-blue-400', hoverText: 'group-hover:text-blue-300' },
      
      indigo: { border: 'hover:border-indigo-500/50', stripe: 'bg-indigo-500', text: 'text-indigo-400', hoverText: 'group-hover:text-indigo-300' },
      red: { border: 'hover:border-red-500/50', stripe: 'bg-red-500', text: 'text-red-400', hoverText: 'group-hover:text-red-300' },
      yellow: { border: 'hover:border-yellow-500/50', stripe: 'bg-yellow-500', text: 'text-yellow-400', hoverText: 'group-hover:text-yellow-300' },
      amber: { border: 'hover:border-amber-500/50', stripe: 'bg-amber-500', text: 'text-amber-400', hoverText: 'group-hover:text-amber-300' },
      
      teal: { border: 'hover:border-teal-500/50', stripe: 'bg-teal-500', text: 'text-teal-400', hoverText: 'group-hover:text-teal-300' },
      cyan: { border: 'hover:border-cyan-500/50', stripe: 'bg-cyan-500', text: 'text-cyan-400', hoverText: 'group-hover:text-cyan-300' },
      rose: { border: 'hover:border-rose-500/50', stripe: 'bg-rose-500', text: 'text-rose-400', hoverText: 'group-hover:text-rose-300' },
    };
    return colorMap[color] || colorMap['teal'];
  };

  // Touch/pen drag from the library: a ~250ms press picks the node up, lifting over the canvas adds it there.
  // A quick tap still adds the node (onClick) and a swipe scrolls the list. The mouse keeps using HTML5 drag.
  const TOUCH_PICKUP_MS = 250;
  const lastPointerType = useRef('mouse');
  const suppressClick = useRef(false);
  const touchDrag = useRef<{ type: string; label: string; x: number; y: number; sx: number; sy: number; picked: boolean; timer: number } | null>(null);
  const [ghost, setGhost] = useState<{ label: string; x: number; y: number } | null>(null);

  const blockScroll = useCallback((e: TouchEvent) => {
    if (touchDrag.current?.picked && e.cancelable) e.preventDefault();
  }, []);
  const endTouchDrag = useCallback(() => {
    if (touchDrag.current) window.clearTimeout(touchDrag.current.timer);
    touchDrag.current = null;
    setGhost(null);
    document.removeEventListener('touchmove', blockScroll);
  }, [blockScroll]);
  useEffect(() => endTouchDrag, [endTouchDrag]);

  const onNodePointerDown = (e: React.PointerEvent, nodeType: string, label: string) => {
    lastPointerType.current = e.pointerType;
    suppressClick.current = false;
    // iPadOS lifts a draggable element natively after a long press and cancels our pointer events: only the mouse uses HTML5 drag.
    (e.currentTarget as HTMLElement).draggable = e.pointerType === 'mouse';
    if (e.pointerType === 'mouse' || !onAddNodeAt || window.matchMedia(COMPACT_MOBILE_QUERY).matches) return;
    endTouchDrag();
    document.addEventListener('touchmove', blockScroll, { passive: false });
    const drag = {
      type: nodeType, label, x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, picked: false,
      timer: window.setTimeout(() => {
        drag.picked = true;
        suppressClick.current = true;
        setGhost({ label, x: drag.x, y: drag.y });
      }, TOUCH_PICKUP_MS),
    };
    touchDrag.current = drag;
  };
  const onNodePointerMove = (e: React.PointerEvent) => {
    const drag = touchDrag.current;
    if (!drag) return;
    drag.x = e.clientX;
    drag.y = e.clientY;
    if (drag.picked) { setGhost({ label: drag.label, x: e.clientX, y: e.clientY }); return; }
    const dx = e.clientX - drag.sx;
    const dy = e.clientY - drag.sy;
    if (Math.hypot(dx, dy) <= 8) return;
    if (Math.abs(dx) > Math.abs(dy) * 1.2) {
      // The list only scrolls up and down, so a sideways drag before the press timer is a drag out of the library: pick up at once.
      window.clearTimeout(drag.timer);
      drag.picked = true;
      suppressClick.current = true;
      setGhost({ label: drag.label, x: e.clientX, y: e.clientY });
    } else endTouchDrag(); // a vertical swipe: let the list scroll
  };
  const onNodePointerUp = (e: React.PointerEvent) => {
    const drag = touchDrag.current;
    if (drag?.picked) {
      const overCanvas = document.elementFromPoint(e.clientX, e.clientY)?.closest('.react-flow__pane, .react-flow__renderer');
      if (overCanvas) onAddNodeAt?.(drag.type, e.clientX, e.clientY);
    }
    endTouchDrag();
  };

  const onDragStart = (e: React.DragEvent, nodeType: string) => {
    if (lastPointerType.current !== 'mouse') { e.preventDefault(); return; }
    e.dataTransfer.setData('application/reactflow', nodeType);
    e.dataTransfer.effectAllowed = 'move';
  };

  // แท็บ Lab ของบท (lesson/preview, T6b): คลังแสดงเฉพาะชนิดที่ผู้สอนอนุญาต (answer และ Lab อิสระเห็นครบเหมือนเดิม)
  const lessonCtx = useLessonLabContext();
  const restrictedTo = lessonCtx && lessonCtx.mode !== 'answer' ? (lessonCtx.panel?.allowedNodeTypes ?? []) : null;
  const restrictedKey = restrictedTo ? restrictedTo.join('|') : null;
  const allGroups = useMemo(sidebarGroups, []);
  const jobs = useMemo(() => {
    const groups = allGroups;
    if (restrictedKey === null) return groups;
    const allowed = new Set(restrictedKey ? restrictedKey.split('|') : []);
    return groups
      .map((group) => ({ ...group, algorithms: group.algorithms.filter((alg) => allowed.has(alg.type)) }))
      .filter((group) => group.algorithms.length > 0);
  }, [allGroups, restrictedKey]);

  const templateJobs = useMemo(() => {
    const groups: Record<string, TemplateJobGroup> = {};

    TEMPLATE_INFO.filter(t => t.enabled).forEach(t => {
      let key = 'Other';
      let headerColor = 'text-teal-400';
      let sortOrder = 99;

      // if (t.color === 'indigo') { 
      //   key = 'Enhancement'; 
      //   headerColor = 'text-indigo-400'; 
      //   sortOrder = 1; 
      // }
      // else if (t.color === 'red') { 
      //   key = 'Restoration'; 
      //   headerColor = 'text-red-400'; 
      //   sortOrder = 2; 
      // }
      // else if (t.color === 'yellow') { 
      //   key = 'Segmentation'; 
      //   headerColor = 'text-yellow-400'; 
      //   sortOrder = 3; 
      // }
      if (t.color === 'green') { key = 'Feature Extraction'; headerColor = 'text-green-400'; sortOrder = 4; }
      else if (t.color === 'orange') { key = 'Matching'; headerColor = 'text-orange-400'; sortOrder = 5; }
      else if (t.color === 'purple') { key = 'Object Alignment'; headerColor = 'text-purple-400'; sortOrder = 6; }
      else if (t.color === 'pink') { key = 'Classification'; headerColor = 'text-pink-400'; sortOrder = 7; }
      else if (t.color === 'amber') { key = 'Evaluation'; headerColor = 'text-amber-400'; sortOrder = 8; }
      else if (t.color === 'blue') { key = 'Quality Assessment'; headerColor = 'text-blue-400'; sortOrder = 8; }
      else if (t.color === 'cyan') { key = 'Object Detection & XAI'; headerColor = 'text-cyan-400'; sortOrder = 9; }

      const cleanName = t.name.replace(/Lesson \d+: /g, '').trim();

      if (!groups[key]) groups[key] = { name: key, headerColor, templates: [], sortOrder };
      groups[key].templates.push({ ...t, name: cleanName });
    });

    return Object.values(groups).sort((a, b) => a.sortOrder - b.sortOrder);
  }, []);

  const toggleNodeGroup = (name: string) => setOpenNodeGroups(prev => ({ ...prev, [name]: !prev[name] }));
  const toggleTemplateGroup = (name: string) => setOpenTemplateGroups(prev => ({ ...prev, [name]: !prev[name] }));

  const expandAll = useCallback(() => {
    if (activeTab === 'nodes') {
      const next: Record<string, boolean> = {};
      jobs.forEach(j => next[j.name] = true);
      setOpenNodeGroups(next);
    } else {
      const next: Record<string, boolean> = {};
      templateJobs.forEach(j => next[j.name] = true);
      setOpenTemplateGroups(next);
    }
  }, [activeTab, jobs, templateJobs]);

  const collapseAll = useCallback(() => {
    if (activeTab === 'nodes') setOpenNodeGroups({});
    else setOpenTemplateGroups({});
  }, [activeTab]);

  return (
    <>
      {!collapsed && (
        <button
          type="button"
          aria-label="Close library"
          onClick={() => setCollapsed(true)}
          className="viper-sidebar-backdrop absolute inset-0 z-10 bg-black/60 backdrop-blur-[1px] md:hidden"
        />
      )}
      <aside className={[
        'viper-sidebar absolute inset-y-0 left-0 z-20 flex h-full flex-col border-r border-[var(--lab-line)] bg-[var(--lab-panel)] shadow-2xl transition-[width] duration-300 md:relative md:shadow-none',
        collapsed ? 'w-14' : 'w-[min(15rem,calc(100vw-2rem))] md:w-60',
      ].join(' ')} data-collapsed={collapsed}>
        
        <div className="flex min-h-12 items-center justify-between border-b border-[var(--lab-line)] px-3.5 py-3">
          {!collapsed && <div className="text-xs font-semibold uppercase tracking-[1px] text-[var(--lab-blue-ink)]">VIPER Library</div>}
          <button
            type="button"
            aria-label={collapsed ? 'Open library' : 'Close library'}
            aria-expanded={!collapsed}
            onClick={() => setCollapsed(s => !s)}
            className="flex h-8 w-8 touch-manipulation items-center justify-center rounded-md text-[var(--lab-muted)] hover:bg-[var(--lab-subtle)] hover:text-[var(--lab-ink)]"
          >
            {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
          </button>
        </div>

        {SHOW_LAB_TEMPLATES_TAB && !collapsed && (
          <div className="flex gap-1 border-b border-gray-800 p-2">
            <button type="button" onClick={() => setActiveTab('nodes')} className={`flex min-h-10 flex-1 touch-manipulation items-center justify-center gap-1 rounded-md py-1.5 text-xs font-bold transition-all ${activeTab === 'nodes' ? 'border border-teal-500/50 bg-teal-600/20 text-teal-400' : 'text-gray-500 hover:bg-gray-800'}`}>
              <Icons.Input className="w-3 h-3" /> NODES
            </button>
            <button type="button" onClick={() => setActiveTab('templates')} className={`flex min-h-10 flex-1 touch-manipulation items-center justify-center gap-1 rounded-md py-1.5 text-xs font-bold transition-all ${activeTab === 'templates' ? 'border border-teal-500/50 bg-teal-600/20 text-teal-400' : 'text-gray-500 hover:bg-gray-800'}`}>
              <Icons.Template className="w-3 h-3" /> TEMPLATES
            </button>
          </div>
        )}

        {!collapsed ? (
          <div className="custom-scrollbar flex-1 space-y-1 overflow-y-auto overscroll-contain px-2.5 py-3">
            {activeTab === 'templates' && (
              <div className="mb-2 grid grid-cols-3 gap-1 rounded-lg border border-gray-800 bg-gray-950/60 p-1">
                {(['official', 'public', 'private'] as const).map((view) => (
                  <button
                    key={view}
                    type="button"
                    onClick={() => setTemplateView(view)}
                    className={`min-h-9 touch-manipulation rounded-md px-1 py-1.5 text-[12px] font-black uppercase transition-colors ${templateView === view ? 'bg-teal-600/20 text-teal-300 ring-1 ring-teal-500/40' : 'text-gray-500 hover:bg-gray-800 hover:text-gray-300'}`}
                  >
                    {view}
                  </button>
                ))}
              </div>
            )}

            {activeTab === 'nodes' && (
              <div className="mb-3.5 flex gap-[7px]">
                <button type="button" onClick={expandAll} className="min-h-8 flex-1 touch-manipulation rounded-[5px] border border-[var(--lab-line)] bg-[var(--lab-subtle)] p-[7px] text-xs text-[var(--lab-muted)] hover:border-[var(--lab-blue)] hover:text-[var(--lab-ink)]">Open all</button>
                <button type="button" onClick={collapseAll} className="min-h-8 flex-1 touch-manipulation rounded-[5px] border border-[var(--lab-line)] bg-[var(--lab-subtle)] p-[7px] text-xs text-[var(--lab-muted)] hover:border-[var(--lab-blue)] hover:text-[var(--lab-ink)]">Close all</button>
              </div>
            )}

            {activeTab === 'nodes' && jobs.map(job => {
                const isOpen = openNodeGroups[job.name];
                const palette = GROUP_PALETTE[job.name] ?? FALLBACK_PALETTE;
                return (
                  <div key={job.name} style={{ '--group-fill': palette.fill, '--group-dark': palette.dark, '--group-light': palette.light } as React.CSSProperties} className="mb-[9px] overflow-hidden rounded-md border border-[var(--lab-line)] bg-[var(--lab-subtle)]">
                    <button type="button" aria-expanded={Boolean(isOpen)} className="flex min-h-10 w-full touch-manipulation items-center justify-between gap-2 px-[11px] py-[6px] text-left text-[13px] font-bold text-[var(--lab-ink)]" onClick={() => toggleNodeGroup(job.name)}>
                      <span className="flex items-center gap-2"><span aria-hidden="true" className="lab-group-dot h-[7px] w-[7px] shrink-0 rounded-full" /><GroupName name={job.name} /></span>
                      <ChevronDown size={14} className={`text-[var(--lab-muted)] transition-transform duration-200 ${isOpen ? '' : '-rotate-90'}`} />
                    </button>
                    {isOpen && (
                      <div className="flex flex-col gap-[7px] px-2 pb-[9px]">
                        {job.algorithms.map(alg => (
                          <button
                            key={alg.type}
                            type="button"
                            draggable
                            onDragStart={(e) => onDragStart(e, alg.type)}
                            onPointerDown={(e) => onNodePointerDown(e, alg.type, alg.label)}
                            onPointerMove={onNodePointerMove}
                            onPointerUp={onNodePointerUp}
                            onPointerCancel={endTouchDrag}
                            onContextMenu={(e) => { if (lastPointerType.current !== 'mouse') e.preventDefault(); }}
                            style={{ WebkitTouchCallout: 'none', WebkitUserSelect: 'none', userSelect: 'none' }}
                            // Touch screens cannot drag an HTML5 element, so a tap adds the node; with a mouse the button is drag-only.
                            onClick={() => {
                              if (suppressClick.current) { suppressClick.current = false; return; }
                              if (window.matchMedia(COMPACT_MOBILE_QUERY).matches || window.matchMedia('(pointer: coarse)').matches) addNodeFromLibrary(alg.type);
                            }}
                            aria-label={`เพิ่ม ${alg.label} ลง canvas`}
                            className="block min-h-11 w-full touch-manipulation rounded-[5px] border border-[var(--lab-line)] bg-[var(--lab-blue-soft)] px-[9px] py-2 text-center text-xs font-bold uppercase tracking-[0.03em] text-[var(--lab-blue-ink)] hover:bg-[var(--lab-action)] hover:text-[color:var(--lab-on-action)] focus-visible:bg-[var(--lab-action)] focus-visible:text-[color:var(--lab-on-action)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--lab-blue)] active:bg-[var(--lab-action)] active:text-[color:var(--lab-on-action)] md:min-h-[34px] [@media(pointer:coarse)]:min-h-11 md:cursor-grab md:active:cursor-grabbing"
                          >
                            {/* a name with a bracket, such as "Snake (Active Contour)", keeps the bracket on a second line */}
                            {alg.label.split(/ (?=\()/).map((part, i) => <React.Fragment key={i}>{i > 0 && <br />}{part}</React.Fragment>)}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}

            {activeTab === 'nodes' && restrictedTo && jobs.length === 0 && (
              <p role="status" className="px-1 pt-2 text-xs leading-relaxed text-[var(--lab-muted)]">บทนี้ไม่ให้เพิ่มโหนด</p>
            )}

            {activeTab === 'nodes' && (
              <p className="px-1 pt-2 text-xs leading-relaxed text-[var(--lab-muted)]">ลากโหนดจากคลังลงบน Canvas แล้วลากสายเชื่อมเอง (บนจอสัมผัสแตะที่ปุ่มโหนดเพื่อเพิ่ม)</p>
            )}

            {SHOW_LEGACY_TEMPLATE_LIST && activeTab === 'templates' && templateView === 'official' && templateJobs.map(job => {
                  const isOpen = openTemplateGroups[job.name];
                  return (
                    <div key={job.name} className="rounded-lg overflow-hidden border border-gray-800/50 bg-gray-800/30 mb-2">
                      <button type="button" aria-expanded={Boolean(isOpen)} className={`flex min-h-11 w-full touch-manipulation items-center justify-between p-2.5 text-left transition-colors ${isOpen ? 'bg-gray-800 text-gray-200' : 'text-gray-400 hover:bg-gray-800'}`} onClick={() => toggleTemplateGroup(job.name)}>
                        <div className="flex items-center gap-2">
                            <span className={`text-[13px] font-bold ${isOpen ? job.headerColor : ''}`}><GroupName name={job.name} /></span>
                        </div>
                        <svg className={`w-3 h-3 text-gray-500 transform transition-transform duration-200 ${isOpen ? 'rotate-90' : ''}`} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="3"><path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" /></svg>
                      </button>
                      {isOpen && (
                        <div className="px-2 pb-2 pt-1 space-y-2 bg-gray-900/50 animate-in fade-in slide-in-from-top-1 duration-200">
                          {job.templates.map((t, idx) => {
                            const style = getTemplateStyles(t.color ?? 'teal');
                            return (
                              <button type="button" key={idx} onClick={() => loadOfficialTemplate(t.name)} onContextMenu={(e) => openContextMenu(e, t)} className={`group w-full touch-manipulation rounded-lg border border-gray-700 bg-gray-800/50 p-2 text-left hover:bg-gray-800 ${style.border} relative overflow-hidden shadow-md transition`}>
                                <div className={`absolute left-0 top-0 bottom-0 w-1 ${style.stripe} opacity-0 group-hover:opacity-100 transition`} />
                                <h3 className={`text-[12px] font-black uppercase ${style.text} ${style.hoverText} mb-0.5`}>{t.name}</h3>
                                <p className="text-[12px] text-gray-500 leading-tight line-clamp-2">{t.description}</p>
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  );
                })}

            {activeTab === 'templates' && (
              <TemplatePlatformLibrary
                view={templateView}
                getCurrentWorkflow={getCurrentWorkflow}
                onLoad={onLoadPlatformTemplate}
                onViewChange={setTemplateView}
                refreshKey={templateRefreshKey}
              />
            )}
          </div>
        ) : <div className="flex-1" />}

        {!collapsed && <div className="border-t border-[var(--lab-line)] p-[11px] text-center text-xs uppercase tracking-[1px] text-[var(--lab-muted)]">All Nodes</div>}
      </aside>

      {contextMenu.visible && (
        <div className="fixed z-[9999] bg-gray-800 border border-gray-700 text-[12px] font-bold uppercase rounded-md shadow-2xl py-1 w-48 overflow-hidden" style={{ top: contextMenu.y, left: contextMenu.x }}>
          <button className="w-full text-left px-3 py-2 hover:bg-teal-600 text-white transition-colors flex items-center gap-2" onClick={() => { loadOfficialTemplate(contextMenu.template!.name); setContextMenu((c) => ({ ...c, visible: false })); }}>
             <span className="text-xs">▶</span> Load Template
          </button>
          <button className="w-full text-left px-3 py-2 hover:bg-indigo-600 text-white transition-colors flex items-center gap-2" onClick={() => { setAboutModal({ visible: true, template: contextMenu.template }); setContextMenu((c) => ({ ...c, visible: false })); }}>
             <span className="text-xs">🧩</span> About Algorithm
          </button>
        </div>
      )}

      {aboutModal.visible && (
        <AlgorithmInfoModal template={aboutModal.template} onClose={() => setAboutModal({ visible: false, template: null })} />
      )}
      {ghost && (
        <div
          aria-hidden="true"
          style={{ left: ghost.x, top: ghost.y }}
          className="pointer-events-none fixed z-[200] -translate-x-1/2 -translate-y-[130%] rounded-[5px] border border-[var(--lab-line)] bg-[var(--lab-action)] px-3 py-2 text-xs font-bold uppercase tracking-[0.03em] text-[color:var(--lab-on-action)] shadow-lg"
        >
          {ghost.label}
        </div>
      )}
    </>
  );
};

export default Sidebar;
