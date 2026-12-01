// แผงโจทย์ข้าง canvas ของแท็บ Lab ของบท (T6a): โจทย์ Markdown, คำใบ้ที่เปิดแล้ว, ปุ่มเปิดคำใบ้ถัดไป และปุ่มส่งงาน
// แสดงเฉพาะแท็บ mode 'lesson' และ 'preview' (LabPage ไม่ render ให้ Lab อิสระและโหมดเฉลย)
import { useState } from 'react';
import { ChevronDown, ChevronUp, Lightbulb } from 'lucide-react';

import { openNextHint } from '../lib/learningApi';
import type { LessonLabContext } from '../types';
import type { NextHint } from './types';
import { Markdown } from './ui';
import { draftStatusText, type DraftStatus } from './draftStatus';
import './styles/LessonLabPanel.css';

// ปุ่ม "ส่งงาน" ยังปิดอยู่จนถึง T10 (รูปแบบเดียวกับค่าคงที่ *_LATER ในหน้าอื่น)
const SUBMIT_LATER = 'การส่งงานจะเปิดในระยะถัดไป';

export default function LessonLabPanel({
  context,
  draftStatus,
  onHintOpened,
}: {
  context: LessonLabContext;
  draftStatus: DraftStatus;
  onHintOpened: (hint: NextHint) => void;
}) {
  const panel = context.panel;
  const isPreview = context.mode === 'preview';
  // จอแคบเริ่มแบบพับ canvas จะได้ไม่ถูกบังทั้งจอ
  const [open, setOpen] = useState(() => typeof window === 'undefined' || window.innerWidth >= 768);
  const [hintBusy, setHintBusy] = useState(false);
  const [hintError, setHintError] = useState('');
  if (!panel) return null;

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
          <div className="lesson-lab-panel-status" role="status">
            {isPreview ? 'พรีวิวแบบผู้เรียน: ไม่บันทึกอะไรและไม่นับคำใบ้' : draftStatusText(draftStatus)}
          </div>
          <div className="lesson-lab-panel-instructions">
            {panel.instructionsMd.trim() ? <Markdown text={panel.instructionsMd} /> : <p>ผู้สอนยังไม่ได้เขียนโจทย์</p>}
          </div>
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
          <button type="button" className="lesson-lab-panel-button" disabled title={SUBMIT_LATER}>
            ส่งงาน
          </button>
        </div>
      )}
    </aside>
  );
}
