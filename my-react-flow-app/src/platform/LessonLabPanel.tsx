// แผงโจทย์ข้าง canvas ของแท็บ Lab ของบท (T6a): โจทย์ Markdown, คำใบ้ที่เปิดแล้ว, ปุ่มเปิดคำใบ้ถัดไป และปุ่มส่งงาน
// แสดงเฉพาะแท็บ mode 'lesson' และ 'preview' (LabPage ไม่ render ให้ Lab อิสระและโหมดเฉลย)
import { useState } from 'react';
import { ChevronDown, ChevronUp, Lightbulb } from 'lucide-react';

import { openNextHint } from '../lib/learningApi';
import type { LessonLabContext } from '../types';
import type { NextHint } from './types';
import { RichContent } from './RichText';
import { learnerLabels } from './criteria';
import LessonSubmit from './LessonSubmit';
import type { UnconnectedNode } from './UnconnectedDialog';
import { draftStatusText, type DraftStatus } from './draftStatus';
import './styles/LessonLabPanel.css';

export default function LessonLabPanel({
  context,
  draftStatus,
  onHintOpened,
  onResolveStale,
  onSaveDraft,
  findUnconnected,
  onHighlight,
  onRemoveAndSave,
  active,
}: {
  context: LessonLabContext;
  draftStatus: DraftStatus;
  onHintOpened: (hint: NextHint) => void;
  onResolveStale: (choice: 'continue' | 'restart') => Promise<void>;
  /** บันทึก draft ที่อยู่บน canvas ให้ถึง server ก่อนส่งงาน ; false = บันทึกไม่สำเร็จ */
  onSaveDraft: () => Promise<boolean>;
  findUnconnected: () => UnconnectedNode[];
  onHighlight: (nodeIds: string[]) => void;
  onRemoveAndSave: (nodeIds: string[]) => Promise<boolean>;
  /** false เมื่อออกจาก /lab (editor ยังอยู่แต่ซ่อน): หยุด poll */
  active: boolean;
}) {
  const panel = context.panel;
  const isPreview = context.mode === 'preview';
  // จอแคบเริ่มแบบพับ canvas จะได้ไม่ถูกบังทั้งจอ
  const [open, setOpen] = useState(() => typeof window === 'undefined' || window.innerWidth >= 768);
  const [hintBusy, setHintBusy] = useState(false);
  const [hintError, setHintError] = useState('');
  const [staleBusy, setStaleBusy] = useState(false);
  if (!panel) return null;

  // เกณฑ์น้ำหนัก 0 (เช่น โครงสร้างโดยค่าเริ่มต้น) ไม่คิดคะแนน จึงไม่แสดง
  const criteria = (panel.criteria ?? []).filter((item) => item.weight > 0);
  const labels = learnerLabels(criteria);

  const opened = isPreview ? (panel.allHints?.length ?? 0) : panel.openedHints.length;
  const shownHints = isPreview ? (panel.allHints ?? []) : panel.openedHints;
  const canOpenNext = !isPreview && panel.hintCount > 0 && opened < panel.hintCount;

  const openHint = async () => {
    setHintBusy(true);
    setHintError('');
    try {
      onHintOpened(await openNextHint(context.lessonId));
    } catch (err) {
      setHintError(err instanceof Error ? err.message : 'เปิดคำใบ้ไม่สำเร็จ');
    } finally {
      setHintBusy(false);
    }
  };

  return (
    <aside className={`lesson-lab-panel${open ? ' lesson-lab-panel--open' : ''}`} aria-label="โจทย์ของบทนี้">
      <button
        type="button"
        className="lesson-lab-panel-toggle"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
      >
        <span>โจทย์: {context.lessonTitle}</span>
        {isPreview && <span className="lesson-lab-panel-badge">พรีวิว</span>}
        {open ? <ChevronUp size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
      </button>
      {open && (
        <div className="lesson-lab-panel-body">
          {panel.adjusted && !isPreview && (
            <div className="lesson-lab-panel-stale" role="status">ผู้สอนปรับการแสดงโหนดของ Lab นี้แล้ว</div>
          )}
          {panel.staleDraft && !isPreview && (
            <div className="lesson-lab-panel-stale" role="status">
              <strong>ผู้สอนแก้ Lab นี้แล้ว (v{panel.staleDraft.from} → v{panel.staleDraft.to})</strong>
              <div className="lesson-lab-panel-stale-actions">
                <button
                  type="button"
                  className="lesson-lab-panel-button"
                  disabled={staleBusy}
                  onClick={() => {
                    if (!window.confirm('เริ่มใหม่จากโจทย์ล่าสุด? งานที่ทำไว้ในแท็บนี้จะถูกแทนที่ (คำใบ้ที่เปิดแล้วยังอยู่)')) return;
                    setStaleBusy(true);
                    void onResolveStale('restart').finally(() => setStaleBusy(false));
                  }}
                >
                  เริ่มใหม่จากโจทย์ล่าสุด
                </button>
                <button
                  type="button"
                  className="lesson-lab-panel-button"
                  disabled={staleBusy}
                  onClick={() => {
                    setStaleBusy(true);
                    void onResolveStale('continue').finally(() => setStaleBusy(false));
                  }}
                >
                  ทำต่อจากงานเดิม
                </button>
              </div>
            </div>
          )}
          <div className="lesson-lab-panel-status" role="status">
            {isPreview ? 'พรีวิวแบบผู้เรียน: ไม่บันทึกอะไรและไม่นับคำใบ้' : draftStatusText(draftStatus)}
          </div>
          <div className="lesson-lab-panel-instructions">
            <RichContent html={panel.instructionsHtml} md={panel.instructionsMd} empty={<p>ผู้สอนยังไม่ได้เขียนโจทย์</p>} />
          </div>
          {criteria.length > 0 && (
            <div className="lesson-lab-panel-criteria">
              <strong>เกณฑ์การตรวจ</strong>
              <ul>
                {criteria.map((item, index) => (
                  <li key={item.id}>
                    <span>{labels[index]}</span>
                    <span>{item.weight}%</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {shownHints.map((hint, index) => (
            <div key={index} className="lesson-lab-panel-hint">
              <strong>คำใบ้ {index + 1}</strong>
              {isPreview && <span className="lesson-lab-panel-badge">พรีวิว</span>}
              <p>{hint}</p>
            </div>
          ))}
          {!isPreview && (
            <button type="button" className="lesson-lab-panel-button" onClick={() => void openHint()} disabled={!canOpenNext || hintBusy}>
              <Lightbulb size={14} aria-hidden="true" />
              ดูคำใบ้ถัดไป ({opened}/{panel.hintCount})
            </button>
          )}
          {hintError && <div className="lesson-lab-panel-error" role="alert">{hintError}</div>}
          <LessonSubmit
            key={context.lessonId}
            lessonId={context.lessonId}
            courseId={context.courseId}
            preview={isPreview}
            blocked={panel.staleDraft ? 'เลือกก่อนว่าจะเริ่มใหม่หรือทำต่อจากงานเดิม' : ''}
            criteria={panel.criteria ?? []}
            onSaveDraft={onSaveDraft}
            findUnconnected={findUnconnected}
            onHighlight={onHighlight}
            onRemoveAndSave={onRemoveAndSave}
            active={active}
          />
        </div>
      )}
    </aside>
  );
}
