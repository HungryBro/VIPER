// งานที่ส่งของบทเดียว ฝั่งผู้สอน (T10b): ตารางผู้เรียน, แต่ละครั้งที่ส่ง, แก้คะแนน และตรวจใหม่ทั้งหมด
import { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, RefreshCw } from 'lucide-react';

import {
  getLessonActivity,
  getManagedSubmission,
  listLessonSubmissions,
  overrideSubmissionScore,
  regradeSubmissions,
} from '../lib/learningApi';
import AnswerPreview, { type PreviewWorkflowEdge, type PreviewWorkflowNode } from './AnswerPreview';
import { criterionSentence, learnerSentence } from './criteria';
import { POLL_MS } from './LessonSubmit';
import SubmissionScores from './SubmissionScores';
import type { Criterion, LessonSubmissionList, ManagedSubmission, SubmissionBrief } from './types';
import { errorText, useLoaded } from './useLoaded';
import { Button, Modal, time } from './ui';
import './styles/LessonSubmissions.css';

const STATUS: Record<SubmissionBrief['status'], string> = {
  queued: 'รอคิว', running: 'กำลังตรวจ', done: 'ตรวจแล้ว', failed: 'ตรวจไม่สำเร็จ',
};

function OverrideForm({ submission, onSaved }: { submission: ManagedSubmission; onSaved: (next: ManagedSubmission) => void }) {
  const [open, setOpen] = useState(false);
  const [score, setScore] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const value = Number(score);
  const valid = score.trim() !== '' && value >= 0 && value <= submission.maxScore && reason.trim() !== '';

  if (!open) {
    return <Button kind="secondary" onClick={() => setOpen(true)}>แก้คะแนน</Button>;
  }
  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError('');
    try {
      onSaved(await overrideSubmissionScore(submission.id, value, reason.trim()));
      setOpen(false);
      setScore('');
      setReason('');
    } catch (failure) {
      setError(errorText(failure, 'แก้คะแนนไม่สำเร็จ'));
    }
    setBusy(false);
  };
  return (
    <form className="lesson-submissions-override" onSubmit={(event) => void save(event)}>
      <label className="field">
        คะแนนใหม่ (เต็ม {submission.maxScore})
        <input type="number" min={0} max={submission.maxScore} step="any" value={score} onChange={(event) => setScore(event.target.value)} />
      </label>
      <label className="field">
        เหตุผล (ผู้เรียนไม่เห็น)
        <textarea rows={2} maxLength={1000} value={reason} onChange={(event) => setReason(event.target.value)} />
      </label>
      {error && <div className="validation-message" role="alert">{error}</div>}
      <div className="lesson-submissions-actions">
        <Button type="submit" disabled={busy || !valid}>บันทึกคะแนน</Button>
        <Button kind="secondary" onClick={() => setOpen(false)} disabled={busy}>ยกเลิก</Button>
      </div>
    </form>
  );
}

function Attempt({ submission, criteria, onSaved }: {
  submission: ManagedSubmission;
  criteria: Criterion[];
  onSaved: (next: ManagedSubmission) => void;
}) {
  const rows = submission.criteria.map((item) => {
    // เกณฑ์ของ Lab ตอนนี้ใช้ทำประโยค ; ถูกลบไปแล้วใช้ประโยคกลาง
    const current = criteria.find((known) => known.id === item.id);
    const sentence = current
      ? criterionSentence({ ...current, targetValue: String(current.targetValue ?? '') })
      : learnerSentence(item);
    return { ...item, label: `${sentence} (น้ำหนัก ${item.weight}%)` };
  });
  return (
    <section className="lesson-submissions-attempt" aria-label="งานที่เลือก">
      <p className="muted small">
        ส่งเมื่อ {time(submission.createdAt)} · {STATUS[submission.status]} · Lab v{submission.activityVersion}
      </p>
      {submission.failureReason && <div className="validation-message" role="alert">{submission.failureReason}</div>}
      <SubmissionScores
        structurePct={submission.structurePct}
        totalPct={submission.totalPct}
        score={submission.score}
        maxScore={submission.maxScore}
        overridden={submission.overrideScore !== null}
        rows={rows}
      />
      <p className="small">
        คะแนนอัตโนมัติ: {submission.autoScore ?? '–'}
        {submission.overrideScore !== null && ` · คะแนนที่แก้: ${submission.overrideScore} · เหตุผล: ${submission.overrideReason}`}
      </p>
      <OverrideForm submission={submission} onSaved={onSaved} />
      <h3>Workflow ที่ส่ง</h3>
      <AnswerPreview
        nodes={submission.workflow.nodes as unknown as PreviewWorkflowNode[]}
        edges={submission.workflow.edges as unknown as PreviewWorkflowEdge[]}
      />
    </section>
  );
}

export default function LessonSubmissions({ lessonId, lessonTitle, onClose }: { lessonId: string; lessonTitle: string; onClose: () => void }) {
  // ใช้ทำประโยคของเกณฑ์เท่านั้น: โหลดไม่ได้ก็ยังดูงานได้
  const activity = useLoaded(() => getLessonActivity(lessonId), 'โหลด Lab ไม่สำเร็จ');
  const [list, setList] = useState<LessonSubmissionList | null>(null);
  const [userId, setUserId] = useState<string | null>(null);
  const [submissionId, setSubmissionId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ManagedSubmission | null>(null);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [round, setRound] = useState(0);
  const reload = useCallback(() => setRound((value) => value + 1), []);

  useEffect(() => {
    let cancelled = false;
    listLessonSubmissions(lessonId)
      .then((found) => { if (!cancelled) setList(found); })
      .catch((failure) => { if (!cancelled) setError(errorText(failure, 'โหลดงานที่ส่งไม่สำเร็จ')); });
    return () => { cancelled = true; };
  }, [lessonId, round]);

  const learner = list?.learners.find((item) => item.userId === userId);
  // ครั้งล่าสุดอยู่บนสุด และเป็นครั้งที่เปิดให้ก่อน
  const attempts = learner ? [...learner.submissions].reverse() : [];
  const openId = attempts.find((item) => item.id === submissionId)?.id ?? attempts[0]?.id;

  useEffect(() => {
    if (!openId) return;
    let cancelled = false;
    getManagedSubmission(openId)
      .then((found) => { if (!cancelled) setDetail(found); })
      .catch((failure) => { if (!cancelled) setError(errorText(failure, 'โหลดงานไม่สำเร็จ')); });
    return () => { cancelled = true; };
  }, [openId, round]);

  // ถามซ้ำเฉพาะตอนมีแถวรอคิวหรือกำลังตรวจ ; ปิดหน้าต่างแล้ว timer ถูกยกเลิก
  const waiting = list?.learners.some((item) => item.submissions.some((s) => s.status === 'queued' || s.status === 'running')) ?? false;
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, reload]);

  const regrade = async () => {
    if (!window.confirm('ตรวจใหม่ทั้งหมด? งานทุกชิ้นของบทนี้จะเข้าคิวตรวจกับเฉลยและเกณฑ์ปัจจุบัน คะแนนที่ผู้สอนแก้ไว้ยังคงเดิม')) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      setMessage(`เข้าคิวตรวจใหม่ ${await regradeSubmissions(lessonId)} งาน`);
      reload();
    } catch (failure) {
      setError(errorText(failure, 'สั่งตรวจใหม่ไม่สำเร็จ'));
    }
    setBusy(false);
  };

  return (
    <Modal title={`งานที่ส่ง · ${lessonTitle}`} onClose={onClose} wide>
      <div className="modal-body lesson-submissions">
        <div className="lesson-submissions-actions">
          {learner && (
            <Button kind="secondary" onClick={() => { setUserId(null); setSubmissionId(null); }}>
              <ArrowLeft size={14} aria-hidden="true" />
              ผู้เรียนทั้งหมด
            </Button>
          )}
          <Button kind="secondary" onClick={() => { setError(''); reload(); }}>
            <RefreshCw size={14} aria-hidden="true" />
            โหลดใหม่
          </Button>
          <Button kind="secondary" onClick={() => void regrade()} disabled={busy || !list?.learners.length}>
            ตรวจใหม่ทั้งหมด
          </Button>
        </div>
        {message && <p className="small" role="status">{message}</p>}
        {error && <div className="validation-message" role="alert">{error}</div>}
        {!list && !error && <p className="muted small" role="status">กำลังโหลด...</p>}
        {list && !list.learners.length && <p className="muted small">ยังไม่มีงานที่ส่ง</p>}

        {!learner && !!list?.learners.length && (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>ผู้เรียน</th>
                  <th>คะแนนดีที่สุด</th>
                  <th>จำนวนครั้ง</th>
                  <th>ส่งล่าสุด</th>
                </tr>
              </thead>
              <tbody>
                {list.learners.map((item) => (
                  <tr key={item.userId}>
                    <td>
                      <button type="button" className="lesson-submissions-link" onClick={() => setUserId(item.userId)}>
                        {item.userName}
                      </button>
                    </td>
                    <td>{item.bestScore === null ? '–' : `${item.bestScore}/${list.maxScore}`}</td>
                    <td>{item.attempts}</td>
                    <td>{time(item.lastSubmittedAt)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {learner && (
          <>
            <h3>{learner.userName}</h3>
            <div className="lesson-submissions-actions" role="group" aria-label="ครั้งที่ส่ง">
              {attempts.map((item, index) => (
                <Button key={item.id} kind="secondary" aria-pressed={item.id === openId} onClick={() => setSubmissionId(item.id)}>
                  ครั้งที่ {attempts.length - index} · {item.score === null ? STATUS[item.status] : `คะแนน ${item.score}`}
                </Button>
              ))}
            </div>
            {detail && detail.id === openId ? (
              <Attempt
                key={detail.id}
                submission={detail}
                criteria={activity.data?.criteria ?? []}
                onSaved={(next) => { setDetail(next); reload(); }}
              />
            ) : (
              !error && <p className="muted small" role="status">กำลังโหลด...</p>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}
