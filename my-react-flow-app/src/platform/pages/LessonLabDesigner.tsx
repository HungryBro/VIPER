// หน้าออกแบบ Lab ของบท (T4): ผู้สอนเลือกเฉลย ตั้งสถานะโหนด เลือกคลัง เขียนโจทย์/คำใบ้ และตั้งเกณฑ์ตรวจ
// route: /teach/:courseId/lessons/:lessonId/lab — สิทธิ์และการโหลดแบบเดียวกับ TeachCourseRoute (TeachPage.tsx)
// พรีวิวเฉลยอยู่แยกไฟล์ (AnswerPreview.tsx) เพราะต้องใช้ React Flow เอง ไม่ใช่ component ของโหนดจริง
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useBlocker, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  Eye,
  Play,
  Plus,
  RefreshCw,
  Save,
  Trash2,
} from 'lucide-react';

import {
  AnswerAccessError,
  createLessonActivity,
  deleteLessonActivity,
  listLessonSubmissions,
  getAnswerTemplate,
  getCourse,
  getLesson,
  getLessonActivity,
  updateLessonActivity,
  useAsLessonAnswer,
  type AnswerTemplateDetail,
} from '../../lib/learningApi';
import { nodeSpec, NODE_CATALOG, NODE_GROUPS } from '../../lib/nodeCatalog';
import AnswerPreview from '../AnswerPreview';

// ผู้ใช้ตัดสินใจเมื่อ 1 ธ.ค. 2569 ให้ผู้เรียนใช้ได้ทุกโหนด จึงซ่อนส่วนเลือกคลังโหนดและคำเตือนของมัน (server: LESSON_LIBRARY_RESTRICTED)
// ตั้งเป็น true เพื่อเปิดกลับ (ต้องเปิดค่าคงที่ฝั่ง server เป็น True ด้วย) โค้ดส่วนนี้ยังอยู่ครบ
const SHOW_LESSON_LIBRARY_PICKER: boolean = false;
// Q137: "เก็บเฉลย" ใน Lab ตั้งเป็นเฉลยทันทีแล้ว ปุ่ม "อัปเดตเฉลยจาก Template" จึงปิดไว้
const SHOW_UPDATE_FROM_TEMPLATE: boolean = false;
// T6c: เกณฑ์การตรวจ (CriteriaEditor) แทน slider โครงสร้าง/ผลลัพธ์ และช่องคลาดเคลื่อนรายโหนด โค้ดเดิมยังอยู่ครบ
const SHOW_LEGACY_WEIGHTS: boolean = false;
import CriteriaEditor from '../CriteriaEditor';
import ReferencePanel from '../ReferencePanel';
import { answerNodes as namedAnswerNodes, criteriaError, fromCriterionForm, toCriterionForm, type CriterionForm } from '../criteria';
import { nextNodeState } from '../nodeState';
import { openAnswerInLab } from '../openAnswerInLab';
import { openPreviewInLab } from '../openLessonInLab';
import { errorText, useLoaded } from '../useLoaded';
import { useToast } from '../toast';
import type { LessonActivityChanges, LessonActivityDetail, NodeState, ScoreBand } from '../types';
import { Button, Empty, Modal } from '../ui';
import { RichTextEditor } from '../RichText';
import { initialHtml } from '../initialHtml';
import '../styles/LessonLabDesigner.css';

const MAX_HINTS = 10;
const INPUT_NODE_TYPES = new Set(['image-input', 'multi-image-input']);

// ---- ฟอร์ม: ค่าทุกช่องเป็น string เพื่อให้ผู้ใช้ลบจนว่างได้โดยไม่ถูกบังคับเป็น 0 ----
type ScoreBandRow = { percent: string; score: string };
type FormState = {
  nodeStates: Record<string, NodeState>;
  allowedNodeTypes: string[];
  instructionsMd: string;
  instructionsHtml: string;
  hints: string[];
  structure: string;
  result: string;
  tolerances: Record<string, string>;
  scoreBandRows: ScoreBandRow[];
  maxScore: string;
  timeoutMinutes: string;
  criteria: CriterionForm[];
};

function formFromActivity(activity: LessonActivityDetail): FormState {
  return {
    nodeStates: { ...activity.nodeStates },
    allowedNodeTypes: [...activity.allowedNodeTypes],
    instructionsMd: activity.instructionsMd,
    instructionsHtml: initialHtml(activity.instructionsHtml, activity.instructionsMd),
    hints: [...activity.hints],
    structure: String(activity.weights.structure),
    result: String(activity.weights.result),
    tolerances: Object.fromEntries(Object.entries(activity.tolerances).map(([key, value]) => [key, String(value)])),
    scoreBandRows: (activity.scoreBands ?? []).map(([percent, score]) => ({ percent: String(percent), score: String(score) })),
    maxScore: activity.maxScore === null ? '' : String(activity.maxScore),
    timeoutMinutes: activity.timeoutMinutes === null ? '' : String(activity.timeoutMinutes),
    criteria: activity.criteria.map(toCriterionForm),
  };
}

// สำหรับเทียบว่าฟอร์มแก้ไปจาก baseline หรือยัง (ช่องว่างไม่นับเป็นค่าต่าง)
function normalizeForm(form: FormState) {
  return {
    nodeStates: Object.fromEntries(Object.entries(form.nodeStates).sort()),
    allowedNodeTypes: [...form.allowedNodeTypes].sort(),
    instructionsHtml: form.instructionsHtml,
    hints: form.hints,
    structure: form.structure,
    result: form.result,
    tolerances: Object.fromEntries(Object.entries(form.tolerances).filter(([, v]) => v.trim() !== '').sort()),
    scoreBandRows: form.scoreBandRows.filter((row) => row.percent.trim() !== '' || row.score.trim() !== ''),
    maxScore: form.maxScore,
    timeoutMinutes: form.timeoutMinutes,
    criteria: form.criteria,
  };
}

function sameForm(a: FormState, b: FormState): boolean {
  return JSON.stringify(normalizeForm(a)) === JSON.stringify(normalizeForm(b));
}

// กติกาเดียวกับ server/routers/lesson_activities.py::_warnings — ชนิดโหนดที่ซ่อนแต่ไม่อยู่ในคลัง
function computeWarnings(nodes: Array<{ id: string; type: string }>, nodeStates: Record<string, NodeState>, allowed: string[]): string[] {
  const allowedSet = new Set(allowed);
  const types = new Set<string>();
  for (const node of nodes) {
    const state = nodeStates[node.id] ?? 'hidden';
    if (state === 'hidden' && !allowedSet.has(node.type)) types.add(node.type);
  }
  return [...types].sort();
}

function validateScoreBands(rows: ScoreBandRow[]): string | null {
  const filled = rows.filter((row) => row.percent.trim() !== '' || row.score.trim() !== '');
  for (const row of filled) {
    if (row.percent.trim() === '' || row.score.trim() === '') return 'กรอกช่วงคะแนนให้ครบทั้งสองช่อง หรือเว้นว่างทั้งแถว';
  }
  const percents = filled.map((row) => Number(row.percent));
  for (const percent of percents) {
    if (Number.isNaN(percent) || percent < 0 || percent > 100) return 'เปอร์เซ็นต์ต้องอยู่ระหว่าง 0–100';
  }
  for (let i = 1; i < percents.length; i += 1) {
    if (percents[i] >= percents[i - 1]) return 'ช่วงคะแนนต้องเรียงเปอร์เซ็นต์จากมากไปน้อยและไม่ซ้ำ';
  }
  return null;
}

function computeChanges(baseline: FormState, form: FormState): LessonActivityChanges {
  const nb = normalizeForm(baseline);
  const nf = normalizeForm(form);
  const changes: LessonActivityChanges = {};
  if (JSON.stringify(nb.nodeStates) !== JSON.stringify(nf.nodeStates)) changes.nodeStates = { ...form.nodeStates };
  // ส่วนเลือกคลังซ่อนอยู่: ไม่ส่ง allowed_node_types (ที่ server ยังเก็บค่าเดิมไว้)
  if (SHOW_LESSON_LIBRARY_PICKER && JSON.stringify(nb.allowedNodeTypes) !== JSON.stringify(nf.allowedNodeTypes)) changes.allowedNodeTypes = [...form.allowedNodeTypes];
  if (nb.instructionsHtml !== nf.instructionsHtml) changes.instructionsHtml = form.instructionsHtml;
  if (JSON.stringify(nb.hints) !== JSON.stringify(nf.hints)) changes.hints = [...form.hints];
  if (nb.structure !== nf.structure || nb.result !== nf.result) {
    changes.weights = { structure: Number(form.structure) || 0, result: Number(form.result) || 0 };
  }
  if (JSON.stringify(nb.tolerances) !== JSON.stringify(nf.tolerances)) {
    changes.tolerances = Object.fromEntries(
      Object.entries(form.tolerances).filter(([, v]) => v.trim() !== '').map(([key, value]) => [key, Number(value)]),
    );
  }
  if (JSON.stringify(nb.scoreBandRows) !== JSON.stringify(nf.scoreBandRows)) {
    const filled = form.scoreBandRows.filter((row) => row.percent.trim() !== '' && row.score.trim() !== '');
    changes.scoreBands = filled.length ? (filled.map((row) => [Number(row.percent), Number(row.score)]) as ScoreBand[]) : null;
  }
  if (nb.maxScore !== nf.maxScore) changes.maxScore = form.maxScore.trim() === '' ? null : Number(form.maxScore);
  if (nb.timeoutMinutes !== nf.timeoutMinutes) {
    changes.timeoutMinutes = form.timeoutMinutes.trim() === '' ? null : Number(form.timeoutMinutes);
  }
  if (JSON.stringify(nb.criteria) !== JSON.stringify(nf.criteria)) changes.criteria = form.criteria.map(fromCriterionForm);
  return changes;
}

// ---- คลังโหนด: checkbox ตามกลุ่มที่เปิดอยู่ (NODE_GROUPS.enabled) ----
function NodeLibraryPicker({
  allowed,
  onChange,
}: {
  allowed: string[];
  onChange: (next: string[]) => void;
}) {
  const groups = NODE_GROUPS.filter((group) => group.enabled);
  const toggleGroup = (types: string[], allChecked: boolean) => {
    onChange(allChecked ? allowed.filter((t) => !types.includes(t)) : [...new Set([...allowed, ...types])]);
  };
  const toggleType = (type: string) => {
    onChange(allowed.includes(type) ? allowed.filter((t) => t !== type) : [...allowed, type]);
  };
  return (
    <div className="node-library-picker">
      {groups.map((group) => {
        const types = NODE_CATALOG.filter((spec) => spec.group === group.name).map((spec) => spec.type);
        const checkedCount = types.filter((t) => allowed.includes(t)).length;
        const allChecked = checkedCount === types.length;
        const indeterminate = checkedCount > 0 && !allChecked;
        return (
          <div key={group.name} className="node-library-group">
            <label className="node-library-group-head">
              <input
                type="checkbox"
                checked={allChecked}
                ref={(el) => {
                  if (el) el.indeterminate = indeterminate;
                }}
                onChange={() => toggleGroup(types, allChecked)}
              />
              <strong>{group.name}</strong>
            </label>
            <div className="node-library-types">
              {types.map((type) => (
                <label key={type}>
                  <input type="checkbox" checked={allowed.includes(type)} onChange={() => toggleType(type)} />
                  {nodeSpec(type)?.label ?? type}
                </label>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ---- คำใบ้: เพิ่ม ลบ เลื่อนขึ้นลง (ไม่ใช้ drag) ----
function HintsEditor({ hints, onChange }: { hints: string[]; onChange: (next: string[]) => void }) {
  const move = (index: number, direction: -1 | 1) => {
    const target = index + direction;
    if (target < 0 || target >= hints.length) return;
    const next = [...hints];
    [next[index], next[target]] = [next[target], next[index]];
    onChange(next);
  };
  return (
    <div className="field">
      <span>คำใบ้ (สูงสุด {MAX_HINTS} ข้อ)</span>
      {hints.map((hint, index) => (
        <div key={index} className="hint-row">
          <textarea
            aria-label={`คำใบ้ข้อที่ ${index + 1}`}
            rows={2}
            maxLength={1000}
            value={hint}
            onChange={(event) => {
              const next = [...hints];
              next[index] = event.target.value;
              onChange(next);
            }}
          />
          <div className="hint-row-actions">
            <button type="button" className="icon-btn" aria-label={`เลื่อนคำใบ้ข้อที่ ${index + 1} ขึ้น`} disabled={index === 0} onClick={() => move(index, -1)}>
              <ArrowUp size={14} />
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-label={`เลื่อนคำใบ้ข้อที่ ${index + 1} ลง`}
              disabled={index === hints.length - 1}
              onClick={() => move(index, 1)}
            >
              <ArrowDown size={14} />
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-label={`ลบคำใบ้ข้อที่ ${index + 1}`}
              onClick={() => onChange(hints.filter((_, i) => i !== index))}
            >
              <Trash2 size={14} />
            </button>
          </div>
        </div>
      ))}
      <Button kind="secondary" type="button" disabled={hints.length >= MAX_HINTS} onClick={() => onChange([...hints, ''])}>
        <Plus size={14} />
        เพิ่มคำใบ้
      </Button>
    </div>
  );
}

function UpdateFromTemplateModal({
  inUseVersion,
  onClose,
  onConfirm,
}: {
  inUseVersion: number;
  onClose: () => void;
  onConfirm: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const confirm = async () => {
    setBusy(true);
    setError('');
    try {
      await onConfirm();
    } catch (failure) {
      setError(errorText(failure, 'อัปเดตเฉลยไม่สำเร็จ'));
      setBusy(false);
    }
  };
  return (
    <Modal title="อัปเดตเฉลยจาก Template" onClose={onClose}>
      <div className="modal-body">
        <p>
          เฉลยจะเปลี่ยนเป็น version {inUseVersion + 1} งานที่ส่งแล้วยังคงคะแนนเดิม · การตั้งค่าของโหนดที่เปลี่ยนชนิดจะกลับเป็นซ่อน
        </p>
        {error && <div className="validation-message" role="alert">{error}</div>}
      </div>
      <div className="modal-actions">
        <Button kind="secondary" onClick={onClose} disabled={busy}>
          ยกเลิก
        </Button>
        <Button onClick={() => void confirm()} disabled={busy}>
          {busy ? 'กำลังอัปเดต…' : 'อัปเดตเฉลย'}
        </Button>
      </div>
    </Modal>
  );
}

function RemoveLabModal({ lessonId, onClose, onConfirm }: { lessonId: string; onClose: () => void; onConfirm: () => Promise<void> }) {
  // นับไม่ได้ (โหลดไม่สำเร็จ) ก็ยังเอา Lab ออกได้ แค่ไม่แสดงตัวเลข
  const submissions = useLoaded(() => listLessonSubmissions(lessonId), 'โหลดจำนวนงานที่ส่งไม่สำเร็จ');
  const count = submissions.data?.learners.reduce((total, learner) => total + learner.attempts, 0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const confirm = async () => {
    setBusy(true);
    setError('');
    try {
      await onConfirm();
    } catch (failure) {
      setError(errorText(failure, 'เอา Lab ออกไม่สำเร็จ'));
      setBusy(false);
    }
  };
  return (
    <Modal title="เอา Lab ออกจากบทนี้" onClose={onClose}>
      <div className="modal-body">
        <p>ผู้เรียนจะไม่เห็น Lab ของบทนี้ งานที่ส่งแล้วจะยังเก็บไว้</p>
        {count !== undefined && <p>มีงานที่ส่งแล้ว {count} งาน</p>}
        {error && <div className="validation-message" role="alert">{error}</div>}
      </div>
      <div className="modal-actions">
        <Button kind="secondary" onClick={onClose} disabled={busy}>
          ยกเลิก
        </Button>
        <Button className="danger" onClick={() => void confirm()} disabled={busy}>
          {busy ? 'กำลังเอาออก…' : 'เอา Lab ออก'}
        </Button>
      </div>
    </Modal>
  );
}

export default function LessonLabDesigner({ courseId, lessonId }: { courseId: string; lessonId: string }) {
  const navigate = useNavigate();
  const notify = useToast();
  const course = useLoaded(() => getCourse(courseId), 'โหลดคอร์สไม่สำเร็จ');
  const lesson = useLoaded(() => getLesson(lessonId), 'โหลดบทเรียนไม่สำเร็จ');

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [noAccess, setNoAccess] = useState(false);
  const [activity, setActivity] = useState<LessonActivityDetail | null>(null);
  const [answerTemplate, setAnswerTemplate] = useState<AnswerTemplateDetail | null>(null);
  const [form, setForm] = useState<FormState | null>(null);
  const [baseline, setBaseline] = useState<FormState | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState('');
  const [openingAnswer, setOpeningAnswer] = useState(false);
  const [updatingFromTemplate, setUpdatingFromTemplate] = useState(false);
  const [removingLab, setRemovingLab] = useState(false);

  const loadActivityAndTemplate = useCallback(async () => {
    const [activityResult, templateResult] = await Promise.all([getLessonActivity(lessonId), getAnswerTemplate(lessonId)]);
    setActivity(activityResult);
    setAnswerTemplate(templateResult);
    if (activityResult) {
      const next = formFromActivity(activityResult);
      setForm(next);
      setBaseline(next);
    } else {
      setForm(null);
      setBaseline(null);
    }
  }, [lessonId]);

  const courseManageable = course.data?.canManage ?? false;

  // ไม่ใช่ผู้จัดการคอร์สนี้: เห็นแค่ Empty "ไม่มีสิทธิ์" ไม่เรียก GET/PUT อะไรของ activity เลย
  useEffect(() => {
    if (course.loading) return;
    if (!course.data || !course.data.canManage) {
      setNoAccess(true);
      setLoading(false);
      return;
    }
    let active = true;
    (async () => {
      setLoading(true);
      setLoadError(null);
      setNoAccess(false);
      try {
        await loadActivityAndTemplate();
      } catch (failure) {
        if (!active) return;
        if (failure instanceof AnswerAccessError) setNoAccess(true);
        else setLoadError(errorText(failure, 'โหลดไม่สำเร็จ'));
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [course.loading, course.data, loadActivityAndTemplate]);

  const lessonTitle = lesson.data && !lesson.data.locked ? lesson.data.lesson.title : '';

  // T8: ถามผลรันเฉลยทุก 3 วินาทีเฉพาะตอนที่ยังไม่จบ อัปเดตเฉพาะช่องผล ฟอร์มที่กำลังแก้ไม่ถูกแตะ
  const answerRunning = Boolean(activity?.referenceNeeded && !activity.referenceIdle && (activity.referenceStatus === 'pending' || activity.referenceStatus === 'running'));
  const applyReference = useCallback((latest: LessonActivityDetail) => {
    // warnings มาด้วย: คำเตือนค่าอ้างอิงเป็น 0 รู้ได้หลังรันเฉลยเสร็จ
    const { referenceNeeded, referenceIdle, referenceStatus, referenceError, referenceOutputs, warnings } = latest;
    setActivity((previous) => previous && { ...previous, referenceNeeded, referenceIdle, referenceStatus, referenceError, referenceOutputs, warnings });
  }, []);
  useEffect(() => {
    if (!answerRunning) return;
    let active = true;
    const timer = window.setInterval(async () => {
      try {
        const latest = await getLessonActivity(lessonId);
        if (!active || !latest) return;
        applyReference(latest);
      } catch {
        // ถามใหม่รอบถัดไป
      }
    }, 3000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [answerRunning, lessonId, applyReference]);

  const isDirty = Boolean(form && baseline && !sameForm(form, baseline));
  const blocker = useBlocker(isDirty);
  useEffect(() => {
    if (blocker.state !== 'blocked') return;
    if (window.confirm('ทิ้งการแก้ไขที่ยังไม่บันทึก?')) blocker.proceed();
    else blocker.reset();
  }, [blocker]);
  useEffect(() => {
    const handler = (event: BeforeUnloadEvent) => {
      if (!isDirty) return;
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [isDirty]);

  const answerNodes = useMemo(
    () => activity?.answerWorkflow.nodes.map((n) => ({ id: n.id, type: n.type ?? '' })) ?? [],
    [activity],
  );
  const nodeNames = useMemo(
    () => namedAnswerNodes(activity?.answerWorkflow.nodes ?? [], activity?.nodeOrder),
    [activity],
  );
  const liveWarnings = useMemo(
    () => (form ? computeWarnings(answerNodes, form.nodeStates, form.allowedNodeTypes) : []),
    [answerNodes, form],
  );
  const weightsSum = form ? (Number(form.structure) || 0) + (Number(form.result) || 0) : 100;
  const scoreBandError = form ? validateScoreBands(form.scoreBandRows) : null;
  const timeoutInvalid = Boolean(form?.timeoutMinutes.trim() && (Number(form.timeoutMinutes) < 1 || Number(form.timeoutMinutes) > 30));
  const criteriaChanged = Boolean(form && baseline && JSON.stringify(form.criteria) !== JSON.stringify(baseline.criteria));
  const percent = { on: activity?.percentCriteria ?? false, bands: activity?.percentBands ?? {}, groups: activity?.percentGroups ?? {} };
  const criteriaInvalid = Boolean(form && criteriaChanged && criteriaError(form.criteria, percent));
  const canSave = Boolean(form && baseline && !sameForm(form, baseline) && weightsSum === 100 && !criteriaInvalid && !scoreBandError && !timeoutInvalid && !saving);
  // Lab ไม่มีเฉลย: server สร้าง Template จากโหนด input ว่างให้เอง ซึ่งยังไม่ใช่เฉลยที่ควรเสนอให้ใช้
  const noAnswer = activity?.hasAnswer === false;
  const templateIsAnswer = !noAnswer || Boolean(answerTemplate?.workflow.nodes.some((n) => !INPUT_NODE_TYPES.has(n.type ?? '')));

  const openAnswer = async () => {
    if (openingAnswer || !lessonTitle) return;
    setOpeningAnswer(true);
    try {
      await openAnswerInLab(navigate, { lessonId, lessonTitle, courseId });
    } catch (failure) {
      notify(errorText(failure, 'เปิดเฉลยใน Lab ไม่สำเร็จ'));
    } finally {
      setOpeningAnswer(false);
    }
  };

  // ไม่ใช่ hook: ชื่อฟังก์ชัน API ขึ้นต้นด้วย "use" ตามสเปก ไม่เกี่ยวกับ React Hook
  const applyThisAnswer = async () => {
    if (!answerTemplate) return;
    try {
      // eslint-disable-next-line react-hooks/rules-of-hooks
      const result = await useAsLessonAnswer(lessonId, answerTemplate.id);
      setActivity(result);
      const next = formFromActivity(result);
      setForm(next);
      setBaseline(next);
      notify('ใช้เฉลยนี้แล้ว');
    } catch (failure) {
      notify(errorText(failure, 'ใช้เฉลยไม่สำเร็จ'));
    }
  };

  const confirmUpdateFromTemplate = async () => {
    if (!answerTemplate) return;
    // eslint-disable-next-line react-hooks/rules-of-hooks
    const result = await useAsLessonAnswer(lessonId, answerTemplate.id);
    setActivity(result);
    const next = formFromActivity(result);
    setForm(next);
    setBaseline(next);
    setUpdatingFromTemplate(false);
    notify(`อัปเดตเฉลยเป็น version ${result.version} แล้ว`);
  };

  const save = async () => {
    if (!form || !baseline || !canSave) return;
    const changes = computeChanges(baseline, form);
    if (Object.keys(changes).length === 0) return;
    setSaving(true);
    setSaveError('');
    try {
      const result = await updateLessonActivity(lessonId, changes);
      setActivity(result);
      const next = formFromActivity(result);
      setForm(next);
      setBaseline(next);
      notify('บันทึก Lab ของบทนี้แล้ว');
    } catch (failure) {
      setSaveError(errorText(failure, 'บันทึกไม่สำเร็จ'));
    } finally {
      setSaving(false);
    }
  };

  const createWithoutAnswer = async () => {
    try {
      await createLessonActivity(lessonId);
      await loadActivityAndTemplate();
      notify('สร้าง Lab แบบไม่มีเฉลยแล้ว');
    } catch (failure) {
      notify(errorText(failure, 'สร้าง Lab ไม่สำเร็จ'));
    }
  };

  const confirmRemove = async () => {
    await deleteLessonActivity(lessonId);
    setRemovingLab(false);
    notify('เอา Lab ออกจากบทนี้แล้ว');
    navigate(`/teach/${courseId}`);
  };

  if (loading || course.loading || lesson.loading) {
    return <div className="page"><p className="muted small" role="status">กำลังโหลด...</p></div>;
  }

  if (noAccess || loadError || !courseManageable) {
    return (
      <div className="page">
        <Empty title="ไม่มีสิทธิ์" action={<Link className="btn primary" to={`/teach/${courseId}`}>กลับหน้าคอร์ส</Link>}>
          {loadError ?? 'คุณไม่มีสิทธิ์ออกแบบ Lab ของบทนี้ เฉพาะผู้จัดการคอร์สนี้เท่านั้นที่เข้าได้'}
        </Empty>
      </div>
    );
  }

  const inputNodesWithoutRefs = activity && !noAnswer
    ? activity.answerWorkflow.nodes.some((n) => INPUT_NODE_TYPES.has(n.type ?? '')) && activity.inputRefs.length === 0
    : false;

  return (
    <div className="page">
      <Link className="back-link" to={`/teach/${courseId}`}>
        <ArrowLeft size={15} />
        กลับไปที่คอร์ส
      </Link>
      <div className="page-heading">
        <div>
          <h1>ออกแบบ Lab: {lessonTitle}</h1>
          {activity && <p>version {activity.version}</p>}
        </div>
        <div className="course-heading-actions">
          <Button kind="secondary" disabled={openingAnswer} onClick={() => void openAnswer()}>
            <Play size={15} />
            {(activity && !noAnswer) || (!activity && answerTemplate) ? 'แก้เฉลยใน Lab' : 'สร้างเฉลยใน Lab'}
          </Button>
          {activity && (
            <Button
              kind="secondary"
              title="ดูแบบผู้เรียนตามที่บันทึกไว้ (ไม่บันทึก draft และไม่นับคำใบ้)"
              onClick={() => openPreviewInLab(navigate, { lessonId, lessonTitle: lessonTitle ?? '', courseId }, activity)}
            >
              <Eye size={15} />
              พรีวิวแบบผู้เรียน
            </Button>
          )}
          {SHOW_UPDATE_FROM_TEMPLATE && activity && answerTemplate && templateIsAnswer && new Date(answerTemplate.updatedAt) > new Date(activity.answerCopiedAt ?? 0) && (
            <Button kind="secondary" onClick={() => setUpdatingFromTemplate(true)}>
              <RefreshCw size={15} />
              อัปเดตเฉลยจาก Template
            </Button>
          )}
        </div>
      </div>

      {!activity && !answerTemplate && (
        <Empty
          title="บทนี้ยังไม่มีเฉลย"
          action={<Button kind="secondary" onClick={() => void createWithoutAnswer()}>สร้าง Lab แบบไม่มีเฉลย</Button>}
        >
          สร้างเฉลยใน Lab ก่อนจึงจะออกแบบ Lab ของบทนี้ได้
        </Empty>
      )}

      {!activity && answerTemplate && (
        <section className="panel">
          <p>บทนี้มี Template เฉลยอยู่แล้ว แต่ยังไม่ได้ใช้เป็นเฉลยของบทนี้</p>
          <div className="criterion-actions">
            <Button onClick={() => void applyThisAnswer()}>ใช้เฉลยนี้</Button>
            <Button kind="secondary" onClick={() => void createWithoutAnswer()}>สร้าง Lab แบบไม่มีเฉลย</Button>
          </div>
        </section>
      )}

      {activity && form && (
        <>
          {inputNodesWithoutRefs && (
            <div className="validation-message" role="alert">
              <AlertTriangle size={14} />
              เฉลยนี้ไม่มีภาพ input กรุณาแก้เฉลยใน Lab แล้วเลือกไฟล์ของบท
            </div>
          )}

          <section className="panel">
            <div className="section-title">
              <h2>{noAnswer ? 'โหนดเริ่มต้นของผู้เรียน (ไม่มีเฉลย)' : 'พรีวิวเฉลย'}</h2>
              <div className="course-heading-actions">
                <Button
                  kind="secondary"
                  type="button"
                  onClick={() => setForm({ ...form, nodeStates: Object.fromEntries(answerNodes.map((n) => [n.id, 'hidden'])) })}
                >
                  ซ่อนทั้งหมด
                </Button>
                <Button
                  kind="secondary"
                  type="button"
                  onClick={() => setForm({ ...form, nodeStates: Object.fromEntries(answerNodes.map((n) => [n.id, 'locked'])) })}
                >
                  แสดงทั้งหมด (ล็อก)
                </Button>
              </div>
            </div>
            <AnswerPreview
              nodes={activity.answerWorkflow.nodes}
              edges={activity.answerWorkflow.edges}
              nodeStates={form.nodeStates}
              names={nodeNames}
              onCycle={(nodeId) =>
                setForm({ ...form, nodeStates: { ...form.nodeStates, [nodeId]: nextNodeState(form.nodeStates[nodeId] ?? 'hidden') } })
              }
            />
          </section>

          {activity.referenceNeeded && <ReferencePanel lessonId={lessonId} activity={activity} onRan={applyReference} />}

          {SHOW_LESSON_LIBRARY_PICKER ? (
          <section className="panel">
            <h2>คลังโหนดที่ผู้เรียนเพิ่มเองได้</h2>
            <NodeLibraryPicker allowed={form.allowedNodeTypes} onChange={(next) => setForm({ ...form, allowedNodeTypes: next })} />
            {liveWarnings.length > 0 && (
              <div className="validation-message" role="alert">
                <AlertTriangle size={14} />
                {liveWarnings.map((type) => `ผู้เรียนจะเพิ่มโหนด ${nodeSpec(type)?.label ?? type} ไม่ได้`).join(' · ')}
              </div>
            )}
          </section>
          ) : (
            <section className="panel">
              <h2>คลังโหนดของผู้เรียน</h2>
              <p className="muted small">ผู้เรียนเพิ่มโหนดได้ทุกชนิดใน Lab</p>
            </section>
          )}

          <section className="panel">
            <h2>โจทย์และคำใบ้</h2>
            <div className="field">
              <span>โจทย์</span>
              <RichTextEditor label="โจทย์" value={form.instructionsHtml} onChange={(html) => setForm((previous) => (previous ? { ...previous, instructionsHtml: html } : previous))} />
            </div>
            <HintsEditor hints={form.hints} onChange={(next) => setForm({ ...form, hints: next })} />
          </section>

          <CriteriaEditor
            lessonId={lessonId}
            criteria={form.criteria}
            hasAnswer={!noAnswer}
            changed={criteriaChanged}
            warnings={activity.warnings}
            nodes={nodeNames}
            percent={percent}
            onChange={(next) => setForm((previous) => (previous ? { ...previous, criteria: typeof next === 'function' ? next(previous.criteria) : next } : previous))}
          />

          {SHOW_LEGACY_WEIGHTS && (
          <>
          <section className="panel">
            <h2>น้ำหนักการให้คะแนน</h2>
            <label className="field">
              <span>โครงสร้าง {Number(form.structure) || 0}% · ผลลัพธ์ {Number(form.result) || 0}%</span>
              <input
                type="range"
                min={0}
                max={100}
                step={5}
                aria-label="สัดส่วนน้ำหนักโครงสร้าง (ผลลัพธ์ = 100 − โครงสร้าง)"
                value={Number(form.structure) || 0}
                onChange={(event) => {
                  const structure = Number(event.target.value);
                  setForm({ ...form, structure: String(structure), result: String(100 - structure) });
                }}
              />
            </label>
            {weightsSum !== 100 && <div className="validation-message" role="alert">น้ำหนักทั้งสองช่องต้องรวมกันได้ 100 (ตอนนี้รวม {weightsSum})</div>}
          </section>

          <section className="panel">
            <h2>ช่วงคลาดเคลื่อนรายโหนด</h2>
            {answerNodes.map((node) => (
              <label key={node.id} className="field">
                {nodeSpec(node.type)?.label ?? node.type} (±%)
                <input
                  type="number"
                  min={0}
                  max={100}
                  placeholder={String(activity.effectiveTolerances[node.id] ?? 10)}
                  value={form.tolerances[node.id] ?? ''}
                  onChange={(event) => setForm({ ...form, tolerances: { ...form.tolerances, [node.id]: event.target.value } })}
                />
              </label>
            ))}
          </section>
          </>
          )}

          <section className="panel">
            <h2>ช่วงคะแนน</h2>
            <label className="field">
              คะแนนเต็ม
              <input
                type="number"
                min={1}
                max={100}
                placeholder={String(activity.effectiveMaxScore)}
                value={form.maxScore}
                onChange={(event) => setForm({ ...form, maxScore: event.target.value })}
              />
            </label>
            {form.scoreBandRows.map((row, index) => (
              <div key={index} className="hint-row">
                <label className="field">
                  ≥ เปอร์เซ็นต์
                  <input
                    type="number"
                    min={0}
                    max={100}
                    placeholder={String(activity.effectiveScoreBands[index]?.[0] ?? '')}
                    value={row.percent}
                    onChange={(event) => {
                      const next = [...form.scoreBandRows];
                      next[index] = { ...next[index], percent: event.target.value };
                      setForm({ ...form, scoreBandRows: next });
                    }}
                  />
                </label>
                <label className="field">
                  คะแนน
                  <input
                    type="number"
                    min={0}
                    max={100}
                    placeholder={String(activity.effectiveScoreBands[index]?.[1] ?? '')}
                    value={row.score}
                    onChange={(event) => {
                      const next = [...form.scoreBandRows];
                      next[index] = { ...next[index], score: event.target.value };
                      setForm({ ...form, scoreBandRows: next });
                    }}
                  />
                </label>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={`ลบช่วงคะแนนแถวที่ ${index + 1}`}
                  onClick={() => setForm({ ...form, scoreBandRows: form.scoreBandRows.filter((_, i) => i !== index) })}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
            <Button
              kind="secondary"
              type="button"
              disabled={form.scoreBandRows.length >= 10}
              onClick={() => setForm({ ...form, scoreBandRows: [...form.scoreBandRows, { percent: '', score: '' }] })}
            >
              <Plus size={14} />
              เพิ่มช่วงคะแนน
            </Button>
            {scoreBandError && <div className="validation-message" role="alert">{scoreBandError}</div>}
          </section>

          <section className="panel">
            <h2>เวลาตรวจ</h2>
            <p className="muted small">
              เวลาสูงสุดที่ระบบใช้รัน Lab ของผู้เรียนและรันเฉลยของผู้สอนเพื่อตรวจงาน ถ้ารันนานเกินเวลานี้จะถือว่าตรวจไม่สำเร็จ
              ไม่ใช่เวลาที่ผู้เรียนมีสำหรับทำงาน
            </p>
            <label className="field">
              นาที (1–30, ว่าง = ใช้ค่าที่ admin ตั้ง)
              <input
                type="number"
                min={1}
                max={30}
                value={form.timeoutMinutes}
                onChange={(event) => setForm({ ...form, timeoutMinutes: event.target.value })}
              />
            </label>
            {timeoutInvalid && <div className="validation-message" role="alert">เวลาตรวจต้องอยู่ระหว่าง 1–30 นาที</div>}
            {activity.epochLimit !== null && (
              <p className="muted small">เพดาน epoch ของ YOLO Train ในบทนี้: {activity.epochLimit}</p>
            )}
          </section>

          {saveError && <div className="validation-message" role="alert">{saveError}</div>}
          <div className="modal-actions">
            <Button kind="secondary" className="danger" onClick={() => setRemovingLab(true)}>
              <Trash2 size={15} />
              เอา Lab ออกจากบท
            </Button>
            <Button disabled={!canSave} onClick={() => void save()}>
              <Save size={15} />
              {saving ? 'กำลังบันทึก…' : 'บันทึก'}
            </Button>
          </div>
        </>
      )}

      {updatingFromTemplate && activity && (
        <UpdateFromTemplateModal
          inUseVersion={activity.version}
          onClose={() => setUpdatingFromTemplate(false)}
          onConfirm={confirmUpdateFromTemplate}
        />
      )}
      {removingLab && <RemoveLabModal lessonId={lessonId} onClose={() => setRemovingLab(false)} onConfirm={confirmRemove} />}
    </div>
  );
}
