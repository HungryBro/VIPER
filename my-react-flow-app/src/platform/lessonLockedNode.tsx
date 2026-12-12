// โหนด locked ของ Lab ของบท (T6b): ห่อ component ของโหนดจริง "จุดเดียว" ที่ FlowCanvas (ไม่แก้ไฟล์โหนดทีละไฟล์)
// โหนดที่ data.lesson_state === 'locked' แสดงไอคอนกุญแจ ปิดปุ่มตั้งค่า (ไอคอน data-settings-icon) ช่องกรอก
// และสำหรับโหนด input ปิดปุ่มเลือกไฟล์ด้วย ส่วนปุ่ม Run และผลลัพธ์ใช้ได้ตามเดิม
// โหนดอื่นคืน component เดิมโดยไม่ห่ออะไร จึงไม่กระทบ Lab อิสระ
/* eslint-disable react-refresh/only-export-components */
import { useEffect, useRef, type ComponentType } from 'react';
import { Lock } from 'lucide-react';
import type { NodeProps, NodeTypes } from 'reactflow';

import type { CustomNodeData } from '../types';
import './styles/LessonLockedNode.css';

const INPUT_TYPES = new Set(['image-input', 'multi-image-input', 'model-input']);
const LOCKED_TITLE = 'โหนดนี้ผู้สอนล็อกไว้ แก้ค่าไม่ได้';

function applyLock(root: HTMLElement, isInput: boolean) {
  const targets = new Set<HTMLElement>();
  root.querySelectorAll<HTMLElement>('input, select, textarea').forEach((el) => targets.add(el));
  root.querySelectorAll('svg[data-settings-icon]').forEach((icon) => {
    const button = icon.closest('button');
    if (button) targets.add(button);
  });
  if (isInput) root.querySelectorAll<HTMLElement>('button').forEach((el) => targets.add(el));
  targets.forEach((el) => {
    if (el.hasAttribute('data-lesson-lock')) return;
    el.setAttribute('data-lesson-lock', '');
    el.setAttribute('aria-disabled', 'true');
    el.setAttribute('title', LOCKED_TITLE);
    if ('disabled' in el) (el as HTMLButtonElement).disabled = true;
    else el.setAttribute('tabindex', '-1');
  });
}

function LockedShell({ Component, props }: { Component: ComponentType<NodeProps<CustomNodeData>>; props: NodeProps<CustomNodeData> }) {
  const ref = useRef<HTMLDivElement>(null);
  const isInput = INPUT_TYPES.has(props.type);
  useEffect(() => {
    const root = ref.current;
    if (!root) return;
    applyLock(root, isInput);
    // ตัวโหนดวาดปุ่ม/ช่องใหม่ได้ตอนสถานะเปลี่ยน: ล็อกซ้ำทุกครั้งที่ DOM ในโหนดเปลี่ยน
    const observer = new MutationObserver(() => applyLock(root, isInput));
    observer.observe(root, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [isInput]);
  return (
    <div ref={ref} className="lesson-locked-node" data-lesson-locked="">
      <span className="lesson-locked-badge" role="img" aria-label="โหนดนี้ถูกล็อก">
        <Lock size={12} aria-hidden="true" />
      </span>
      <Component {...props} />
    </div>
  );
}

// ไฟล์นี้ไม่ใช่ module ของ component ที่ต้อง fast refresh: ฟังก์ชันนี้ถูกเรียกครั้งเดียวตอนโหลด FlowCanvas
export function withLessonLock(types: NodeTypes): NodeTypes {
  return Object.fromEntries(
    Object.entries(types).map(([name, Component]) => {
      const Inner = Component as ComponentType<NodeProps<CustomNodeData>>;
      const Wrapped = (props: NodeProps<CustomNodeData>) =>
        props.data?.lesson_state === 'locked' ? <LockedShell Component={Inner} props={props} /> : <Inner {...props} />;
      Wrapped.displayName = `LessonLock(${name})`;
      return [name, Wrapped];
    }),
  );
}
