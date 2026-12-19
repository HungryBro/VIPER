// ส่งงาน สถานะคิว ผลตรวจ และประวัติการส่งของผู้เรียน (T10a) อยู่ในแผงโจทย์ของ Lab
// ไม่แสดงชื่อโหนด ค่าอ้างอิง หรือไฟล์เป้าหมาย: ข้อมูลมาจาก SubmissionView ซึ่งไม่มีสิ่งเหล่านั้น
import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Loader2, Send } from 'lucide-react';

import { listLessons, listMySubmissions, submitLesson } from '../lib/learningApi';
import { learnerLabels } from './criteria';
import SubmissionScores from './SubmissionScores';
import UnconnectedDialog, { type UnconnectedNode } from './UnconnectedDialog';
import type { LearnerCriterion, Lesson, LessonSubmission, MySubmissions } from './types';

export const POLL_MS = 3000;

const pending = (item: LessonSubmission) => item.status === 'queued' || item.status === 'running';

function summary(item: LessonSubmission): string {
  if (item.status === 'queued') return 'รอคิว';
  if (item.status === 'running') return 'กำลังตรวจ';
  // ตรวจใหม่ที่ล้มเหลวไม่ลบคะแนนเดิม จึงดูคะแนนก่อนสถานะ
  if (item.score !== null) return `${item.score}/${item.maxScore}`;
  return 'ตรวจไม่สำเร็จ';
}

export default function LessonSubmit({
  lessonId,
  courseId,
  preview,
  blocked,
  criteria,
  onSaveDraft,
  findUnconnected,
  onHighlight,
  onRemoveAndSave,
  active,
}: {
  lessonId: string;
  /** redesign R10: หาบทถัดไปหลังตรวจสำเร็จ */
  courseId: string;
  preview: boolean;
  /** เหตุที่ยังส่งไม่ได้ ; ว่าง = ส่งได้ */
  blocked: string;
  /** ใช้หา metric ของค่าดิบเท่านั้น */
  criteria: LearnerCriterion[];
  onSaveDraft: () => Promise<boolean>;
  /** Q183: โหนดที่ต่อ input ไม่ครบ ; Q186: ลบโหนดเหล่านั้นแล้วบันทึก draft */
  findUnconnected: () => UnconnectedNode[];
  /** Q193: เลือกโหนดบน canvas ให้เห็นระหว่างที่กล่องเตือนเปิด ; [] = เอาออก */
  onHighlight: (nodeIds: string[]) => void;
  onRemoveAndSave: (nodeIds: string[]) => Promise<boolean>;
  active: boolean;
}) {
  const [loose, setLoose] = useState<UnconnectedNode[]>([]);
  useEffect(() => {
    if (loose.length === 0) return;
    onHighlight(loose.flatMap((group) => group.ids));
    return () => onHighlight([]);
  }, [loose, onHighlight]);
  const [data, setData] = useState<MySubmissions | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');
  // เพิ่มค่าเพื่อโหลดใหม่ (หลังส่งงาน และรอบ poll ถัดไป)
  const [round, setRound] = useState(0);
  const reload = useCallback(() => setRound((value) => value + 1), []);
  const waiting = data?.items.some(pending) ?? false;
  // redesign R10: บทถัดไปในคอร์ส (รายการบทที่ผู้เรียนเห็นอยู่แล้ว) โหลดครั้งเดียวเมื่อมีผลตรวจที่ได้คะแนน
  const [nextLesson, setNextLesson] = useState<Lesson | null>(null);
  const scored = data?.items.some((item) => item.score !== null) ?? false;
  useEffect(() => {
    if (preview || !scored || !courseId) return;
    let cancelled = false;
    listLessons(courseId)
      .then((lessons) => {
        if (cancelled) return;
        const index = lessons.findIndex((one) => one.id === lessonId);
        setNextLesson(index >= 0 ? lessons[index + 1] ?? null : null);
      })
      .catch(() => undefined);
    return () => { cancelled = true; };
  }, [courseId, lessonId, preview, scored]);

  useEffect(() => {
    if (preview || !active) return;
    let cancelled = false;
    listMySubmissions(lessonId)
      .then((found) => {
        if (cancelled) return;
        setData(found);
        setLoadError('');
      })
      .catch((err) => {
        if (!cancelled) setLoadError(err instanceof Error ? err.message : 'โหลดผลการส่งไม่สำเร็จ');
      });
    return () => { cancelled = true; };
  }, [lessonId, preview, active, round]);

  // poll เฉพาะตอนมีงานรอคิวหรือกำลังตรวจ ; ออกจากหน้าหรือปิดแผงแล้ว timer ถูกยกเลิก
  useEffect(() => {
    if (!active || !waiting) return;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [active, waiting, reload]);

  const send = () => {
    const found = findUnconnected();
    if (found.length > 0) {
      setLoose(found);
      return;
    }
    if (window.confirm('ส่งงานที่อยู่บน canvas ตอนนี้ให้ตรวจ?')) void handIn(onSaveDraft);
  };

  const handIn = async (save: () => Promise<boolean>) => {
    setLoose([]);
    setBusy(true);
    setError('');
    try {
      if (!(await save())) throw new Error('บันทึกงานไม่สำเร็จ จึงยังไม่ได้ส่ง');
      await submitLesson(lessonId);
      setSelectedId(null);
      reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'ส่งงานไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const items = data?.items ?? [];
  const shown = items.find((item) => item.id === selectedId) ?? items[0];
  const reason = preview ? 'พรีวิวแบบผู้เรียนส่งงานไม่ได้' : blocked || (waiting ? 'รอผลของงานที่ส่งแล้วก่อน' : '');

  return (
    <div className="lesson-submit">
      <button
        type="button"
        className="lesson-lab-panel-button"
        onClick={send}
        disabled={busy || reason !== ''}
        title={reason || undefined}
      >
        <Send size={14} aria-hidden="true" />
        ส่งงาน
      </button>
      {error && <div className="lesson-lab-panel-error" role="alert">{error}</div>}
      {loose.length > 0 && (
        <UnconnectedDialog
          nodes={loose}
          onRemove={() => void handIn(() => onRemoveAndSave(loose.filter((group) => !group.locked).flatMap((group) => group.ids)))}
          onKeep={() => void handIn(onSaveDraft)}
          onCancel={() => setLoose([])}
        />
      )}
      {loadError && <div className="lesson-lab-panel-error" role="alert">{loadError}</div>}

      {shown && (
        <section className="lesson-submit-result" aria-label="ผลการส่งงาน">
          {pending(shown) && (
            <div className="lesson-submit-waiting" role="status">
              <Loader2 size={14} className="animate-spin" aria-hidden="true" />
              {shown.status === 'queued' && shown.queueAheadRounds !== null
                ? `รอคิวตรวจเหลืออีก ${shown.queueAheadRounds} คิว`
                : 'กำลังตรวจ'}
            </div>
          )}
          {shown.status === 'failed' && (
            <div className="lesson-lab-panel-error" role="alert">
              <strong>ตรวจไม่สำเร็จ</strong>
              {shown.failureReason && <div>{shown.failureReason}</div>}
            </div>
          )}
          <SubmissionScores
            focusWorst={!pending(shown) && shown.score !== null}
            structurePct={shown.structurePct}
            totalPct={shown.totalPct}
            score={shown.score}
            maxScore={shown.maxScore}
            overridden={shown.overridden}
            // ระหว่างรอตรวจใหม่ ผลเดิมยังอยู่ในแถว จึงไม่แสดงให้สับสนกับผลใหม่
            rows={pending(shown) ? [] : shown.criteria.filter((item) => item.weight > 0).map((item, index, scored) => {
              const known = (id: string) => criteria.find((one) => one.id === id);
              const labels = learnerLabels(scored.map((row) => ({ kind: row.kind, nodeType: known(row.id)?.nodeType })));
              return { ...item, label: labels[index], metric: known(item.id)?.metric };
            })}
          />
          {!pending(shown) && shown.score !== null && nextLesson && (
            <Link className="lesson-submit-next" to={`/lessons/${nextLesson.id}`}>
              บทถัดไป: {nextLesson.title}
              <ArrowRight size={14} aria-hidden="true" />
            </Link>
          )}
        </section>
      )}

      {items.length > 0 && (
        <div className="lesson-submit-history">
          <strong>ประวัติการส่ง</strong>
          <ul>
            {items.map((item, index) => (
              <li key={item.id}>
                <button
                  type="button"
                  className="lesson-lab-panel-button"
                  aria-pressed={item.id === shown?.id}
                  onClick={() => setSelectedId(item.id)}
                >
                  <span>ครั้งที่ {items.length - index}</span>
                  <span>{new Date(item.createdAt).toLocaleString('th-TH', { dateStyle: 'short', timeStyle: 'short' })}</span>
                  <span>{summary(item)}</span>
                  {item.id === data?.bestId && <span className="lesson-lab-panel-badge">คะแนนดีที่สุด</span>}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
