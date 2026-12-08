// รายการเกณฑ์การตรวจในหน้าออกแบบ Lab (T6c, แบบ A) ; แก้เฉพาะค่าในฟอร์ม บันทึกด้วยปุ่มของหน้า
// ยกเว้นการอัปโหลดไฟล์เป้าหมายซึ่งขึ้น server ทันที (แบบซ่อนจากผู้เรียน)
import { useRef, useState } from 'react';
import { AlertTriangle, Plus, Trash2, Upload } from 'lucide-react';

import { listLessonAssets, uploadLessonAsset } from '../lib/learningApi';
import {
  criteriaError,
  criterionSentence,
  KIND_LABELS,
  METRIC_LABELS,
  metricFor,
  newCriterion,
  nodeLabel,
  nodesOfKind,
  presetPoints,
  SOURCE_LABELS,
  sourcesFor,
  STRICTNESS_LABELS,
  STRICTNESS_RATIO,
  weightSum,
  type CriterionForm,
} from './criteria';
import type { CriterionKind, CriterionSource, LessonAsset } from './types';
import { errorText, useLoaded } from './useLoaded';
import { Button } from './ui';
import WeightSplit from './WeightSplit';
import { ratiosOf, remember, removeCriterion, type WeightMemo } from './weights';

// slider น้ำหนักรายเกณฑ์เดิม แทนด้วย WeightSplit (Q138)
const SHOW_PER_CRITERION_WEIGHTS: boolean = false;

type AddMode = 'answer' | 'target_file' | 'number';
// รับเป็นฟังก์ชันได้: ระหว่างรออัปโหลด ผู้สอนอาจแก้เกณฑ์ข้ออื่นไปแล้ว
export type CriteriaChange = CriterionForm[] | ((current: CriterionForm[]) => CriterionForm[]);

// image ยังไม่มีโหนดที่เปิดใช้ ส่วนกรอบวัตถุ (bbox) เป็นงานรอบสอง
const ADD_KINDS: Record<AddMode, CriterionKind[]> = {
  answer: ['mask', 'align', 'count', 'higher', 'lower', 'image', 'structure'],
  target_file: ['mask', 'align', 'image'],
  number: ['count', 'higher', 'lower'],
};
const ADD_TITLES: Record<AddMode, string> = {
  answer: 'เพิ่มเกณฑ์',
  target_file: 'อัปโหลดผลลัพธ์ที่ต้องการ',
  number: 'กำหนดค่าขั้นต่ำ',
};

function AddCriterion({
  mode,
  criteria,
  onAdd,
  onUpload,
  onClose,
}: {
  mode: AddMode;
  criteria: CriterionForm[];
  onAdd: (next: CriteriaChange) => void;
  onUpload: (file: File) => Promise<LessonAsset>;
  onClose: () => void;
}) {
  const kinds = ADD_KINDS[mode].filter(
    (kind) => (kind === 'structure' ? !criteria.some((item) => item.kind === kind) : nodesOfKind(kind).length > 0),
  );
  const [kind, setKind] = useState<CriterionKind>(kinds[0]);
  const [node, setNode] = useState('');
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const nodes = kind === 'structure' ? [] : nodesOfKind(kind);
  const nodeType = kind === 'structure' ? null : nodes.includes(node) ? node : nodes[0];

  const add = (values: { targetAssetId?: string; targetValue?: string } = {}) => {
    onAdd((current) => newCriterion(current, kind, nodeType, mode, values));
    onClose();
  };
  const upload = async (file: File) => {
    setBusy(true);
    setError('');
    try {
      const asset = await onUpload(file);
      add({ targetAssetId: asset.id });
    } catch (failure) {
      setError(errorText(failure, 'อัปโหลดไม่สำเร็จ'));
      setBusy(false);
    }
  };

  return (
    <div className="criterion-add" role="group" aria-label={ADD_TITLES[mode]}>
      <label className="field">
        ชนิดผล
        <select value={kind} onChange={(event) => setKind(event.target.value as CriterionKind)}>
          {kinds.map((item) => <option key={item} value={item}>{KIND_LABELS[item]}</option>)}
        </select>
      </label>
      {nodeType !== null && (
        <label className="field">
          โหนด
          <select value={nodeType} onChange={(event) => setNode(event.target.value)}>
            {nodes.map((type) => <option key={type} value={type}>{nodeLabel(type)}</option>)}
          </select>
        </label>
      )}
      {mode === 'number' && (
        <label className="field">
          {kind === 'lower' ? 'ค่าสูงสุดที่ยอมรับ' : 'ค่าขั้นต่ำ'}
          <input type="number" value={value} onChange={(event) => setValue(event.target.value)} />
        </label>
      )}
      {mode === 'target_file' ? (
        <>
          <input
            ref={input}
            type="file"
            hidden
            accept="image/png,image/jpeg,image/webp"
            aria-label="เลือกภาพเป้าหมาย"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = '';
              if (file) void upload(file);
            }}
          />
          <Button type="button" disabled={busy} onClick={() => input.current?.click()}>
            <Upload size={15} />
            {busy ? 'กำลังอัปโหลด…' : 'เลือกภาพเป้าหมาย'}
          </Button>
          <p className="muted small">ผู้เรียนจะไม่เห็นไฟล์นี้</p>
        </>
      ) : (
        <Button type="button" disabled={mode === 'number' && value.trim() === ''} onClick={() => add({ targetValue: value })}>
          เพิ่ม
        </Button>
      )}
      <Button kind="secondary" type="button" disabled={busy} onClick={onClose}>ยกเลิก</Button>
      {error && <div className="validation-message" role="alert">{error}</div>}
    </div>
  );
}

function Advanced({
  item,
  hasAnswer,
  images,
  onChange,
}: {
  item: CriterionForm;
  hasAnswer: boolean;
  images: LessonAsset[];
  onChange: (next: CriterionForm) => void;
}) {
  const points = presetPoints(item);
  // แก้ช่องใดช่องหนึ่ง = กำหนดเอง โดยอีกช่องเริ่มจากค่าของระดับที่ใช้อยู่
  const setPoint = (key: 'zeroAt' | 'fullAt', value: string) => {
    const start = item.strictness === 'custom' || !points
      ? {}
      : { zeroAt: String(points[0]), fullAt: String(points[1]) };
    onChange({ ...item, ...start, strictness: 'custom', [key]: value });
  };
  const shown = (key: 'zeroAt' | 'fullAt', index: 0 | 1) =>
    item.strictness === 'custom' ? item[key] : points ? String(points[index]) : '';
  const ratio = item.metric === 'ratio';
  const count = item.metric === 'count_pct';
  const sources = sourcesFor(item.kind).filter((source) => source !== 'answer' || hasAnswer || item.source === 'answer');

  return (
    <details className="criterion-advanced">
      <summary>ขั้นสูง</summary>
      <div className="criterion-advanced-body">
        <label className="field">
          แหล่งอ้างอิง
          <select
            value={item.source}
            onChange={(event) => {
              const source = event.target.value as CriterionSource;
              const metric = metricFor(item.kind, source);
              // หน่วยของตัวเลขเปลี่ยนตามตัววัด ค่าที่กำหนดเองเดิมจึงใช้ต่อไม่ได้
              const reset = metric === item.metric ? {} : { strictness: 'normal' as const, zeroAt: '', fullAt: '' };
              onChange({ ...item, ...reset, source, metric });
            }}
          >
            {sources.map((source) => <option key={source} value={source}>{SOURCE_LABELS[source]}</option>)}
          </select>
        </label>
        {item.source === 'target_file' && (
          <label className="field">
            ไฟล์เป้าหมาย
            <select value={item.targetAssetId} onChange={(event) => onChange({ ...item, targetAssetId: event.target.value })}>
              <option value="">เลือกไฟล์ภาพของบท</option>
              {images.map((asset) => <option key={asset.id} value={asset.id}>{asset.name}</option>)}
            </select>
          </label>
        )}
        {item.source === 'number' && (
          <label className="field">
            ค่าอ้างอิง
            <input type="number" value={item.targetValue} onChange={(event) => onChange({ ...item, targetValue: event.target.value })} />
          </label>
        )}
        <label className="field">
          {count ? 'ช่วงต่างที่ได้ 0% (±%, ว่าง = 2 เท่าของช่วง 100%)' : ratio ? 'ได้ 0% ที่ (เท่าของค่าอ้างอิง)' : 'ค่าที่ได้ 0%'}
          <input type="number" step="any" value={shown('zeroAt', 0)} onChange={(event) => setPoint('zeroAt', event.target.value)} />
        </label>
        <label className="field">
          {count ? 'ช่วงต่างที่ยังได้ 100% (±%)' : ratio ? 'ได้ 100% ที่ (เท่าของค่าอ้างอิง)' : 'ค่าที่ได้ 100%'}
          <input
            type="number"
            step="any"
            placeholder={ratio && item.strictness !== 'custom' ? String(STRICTNESS_RATIO[item.kind]?.[item.strictness] ?? '') : undefined}
            value={shown('fullAt', 1)}
            onChange={(event) => setPoint('fullAt', event.target.value)}
          />
        </label>
      </div>
    </details>
  );
}

export default function CriteriaEditor({
  lessonId,
  criteria,
  hasAnswer,
  changed,
  warnings,
  onChange,
}: {
  lessonId: string;
  criteria: CriterionForm[];
  hasAnswer: boolean;
  changed: boolean;
  warnings: string[];
  onChange: (next: CriteriaChange) => void;
}) {
  const loaded = useLoaded(() => listLessonAssets(lessonId), 'โหลดไฟล์ของบทไม่สำเร็จ');
  const [uploaded, setUploaded] = useState<LessonAsset[]>([]);
  const [adding, setAdding] = useState<AddMode | null>(null);
  const images = [...(loaded.data ?? []), ...uploaded].filter((asset) => asset.kind === 'image');
  const error = changed ? criteriaError(criteria) : null;
  const modes: AddMode[] = hasAnswer ? ['answer'] : ['target_file', 'number'];
  const [memo, setMemo] = useState<WeightMemo | null>(null);
  const ratios = ratiosOf(criteria, memo);
  const reweigh = (next: CriterionForm[], nextRatios: number[]) => {
    setMemo(remember(next, nextRatios));
    onChange(next);
  };
  // จำสัดส่วนก่อนเพิ่ม เกณฑ์ใหม่จึงเป็นช่องท้ายที่ 0 แม้ส่วนผลลัพธ์จะเป็น 0 อยู่
  const add = (change: CriteriaChange) => {
    setMemo(remember(criteria, ratios));
    onChange(change);
  };

  const update = (next: CriterionForm) => onChange(criteria.map((item) => (item.id === next.id ? next : item)));
  const upload = async (file: File) => {
    const asset = await uploadLessonAsset(lessonId, file, { hidden: true });
    if (asset.kind !== 'image') throw new Error('ไฟล์เป้าหมายต้องเป็นภาพ');
    setUploaded((current) => [...current, asset]);
    return asset;
  };

  return (
    <section className="panel criteria-editor" aria-label="เกณฑ์การตรวจ">
      <h2>เกณฑ์การตรวจ</h2>
      {!criteria.length && (
        <p className="muted small">
          {hasAnswer ? 'ยังไม่มีเกณฑ์' : 'ยังไม่มีเกณฑ์ เลือกว่าจะเทียบกับภาพผลลัพธ์ที่อัปโหลด หรือกำหนดค่าขั้นต่ำ'}
        </p>
      )}
      <WeightSplit criteria={criteria} ratios={ratios} onChange={reweigh} />
      <ul className="criteria-list">
        {criteria.map((item, index) => {
          const sentence = criterionSentence(item);
          const own = `เกณฑ์ ${item.id}:`;
          return (
            <li key={item.id} className="criterion" aria-label={`เกณฑ์ข้อที่ ${index + 1}`}>
              <div className="criterion-head">
                <div>
                  <strong>{sentence}</strong>
                  <small className="muted">
                    ตัววัด: {METRIC_LABELS[item.metric]}
                    {item.nodeType && ` · โหนด ${nodeLabel(item.nodeType)}`}
                  </small>
                </div>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={`ลบเกณฑ์ข้อที่ ${index + 1}`}
                  onClick={() => reweigh(...removeCriterion(criteria, item.id, ratios))}
                >
                  <Trash2 size={14} />
                </button>
              </div>
              {warnings.filter((warning) => warning.startsWith(own)).map((warning) => (
                <div key={warning} className="validation-message" role="alert">
                  <AlertTriangle size={14} />
                  {warning.slice(own.length).trim()}
                </div>
              ))}
              {item.kind !== 'structure' && (
                <div className="criterion-strictness" role="group" aria-label={`ความเข้มงวดของเกณฑ์ข้อที่ ${index + 1}`}>
                  {STRICTNESS_LABELS.map(([value, label]) => (
                    <Button
                      key={value}
                      kind={item.strictness === value ? 'primary' : 'secondary'}
                      aria-pressed={item.strictness === value}
                      onClick={() => update({ ...item, strictness: value, zeroAt: '', fullAt: '' })}
                    >
                      {label}
                    </Button>
                  ))}
                  {item.strictness === 'custom' && <span className="muted small">กำหนดเอง</span>}
                </div>
              )}
              {SHOW_PER_CRITERION_WEIGHTS && criteria.length > 1 && (
                <label className="field">
                  <span>น้ำหนัก {item.weight}%</span>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    step={5}
                    aria-label={`น้ำหนักของเกณฑ์ข้อที่ ${index + 1}`}
                    value={item.weight}
                    onChange={(event) => update({ ...item, weight: Number(event.target.value) })}
                  />
                </label>
              )}
              {item.kind !== 'structure' && <Advanced item={item} hasAnswer={hasAnswer} images={images} onChange={update} />}
            </li>
          );
        })}
      </ul>
      {SHOW_PER_CRITERION_WEIGHTS && criteria.length > 1 && <p className="muted small">น้ำหนักรวม {weightSum(criteria)}%</p>}
      {error && <div className="validation-message" role="alert">{error}</div>}
      {adding ? (
        <AddCriterion mode={adding} criteria={criteria} onAdd={add} onUpload={upload} onClose={() => setAdding(null)} />
      ) : (
        <div className="criterion-actions">
          {modes.map((mode) => (
            <Button key={mode} kind="secondary" type="button" disabled={criteria.length >= 20} onClick={() => setAdding(mode)}>
              {mode === 'target_file' ? <Upload size={14} /> : <Plus size={14} />}
              {ADD_TITLES[mode]}
            </Button>
          ))}
        </div>
      )}
    </section>
  );
}
