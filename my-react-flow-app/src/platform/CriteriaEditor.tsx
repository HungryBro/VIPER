// รายการเกณฑ์การตรวจในหน้าออกแบบ Lab (T6c, แบบ A) ; แก้เฉพาะค่าในฟอร์ม บันทึกด้วยปุ่มของหน้า
// ยกเว้นการอัปโหลดไฟล์เป้าหมายซึ่งขึ้น server ทันที (แบบซ่อนจากผู้เรียน)
import { useRef, useState } from 'react';
import { AlertTriangle, Info, Plus, Trash2, Upload } from 'lucide-react';

import { listLessonAssets, uploadLessonAsset } from '../lib/learningApi';
import {
  criteriaError,
  criterionNodeName,
  criterionSentence,
  KIND_LABELS,
  METRIC_LABELS,
  metricFor,
  newCriterion,
  NODE_RESULT_KIND,
  nodeLabel,
  nodesOfKind,
  nodesWithoutCriterion,
  percentGroup,
  percentPair,
  presetPoints,
  SOURCE_LABELS,
  sourcesFor,
  STRICTNESS_LABELS,
  RATIO_ZERO_SPAN,
  STRICTNESS_RATIO,
  weightSum,
  type AnswerNode,
  type CriterionForm,
} from './criteria';
import type { CriterionKind, CriterionSource, LessonAsset, PercentTable } from './types';
import { errorText, useLoaded } from './useLoaded';
import { Button, Modal } from './ui';
import WeightSplit from './WeightSplit';
import { isResult, ratiosOf, remember, removeCriterion, type WeightMemo } from './weights';

// slider น้ำหนักรายเกณฑ์เดิม แทนด้วย WeightSplit (Q138)
const SHOW_PER_CRITERION_WEIGHTS: boolean = false;
// ปุ่มความเข้มงวดรายการ์ดเดิม แทนด้วยปุ่มชุดเดียวใต้น้ำหนักคะแนน (Q155)
const SHOW_PER_CRITERION_STRICTNESS: boolean = false;
// อ้างอิงเฉลยเสมอ (Q154): ซ่อนตัวเลือกแหล่งอ้างอิง และการเพิ่มเกณฑ์แบบไฟล์เป้าหมาย/ตัวเลข ; เกณฑ์เดิมแบบนั้นอ่านได้อย่างเดียว
const SHOW_REFERENCE_SOURCE: boolean = false;
const SHOW_NON_ANSWER_MODES: boolean = false;

const STRICTNESS_SENTENCES = {
  lenient: 'ใกล้เฉลยพอประมาณก็ได้คะแนน',
  normal: 'ต้องใกล้เฉลยระดับปานกลาง',
  strict: 'ต้องใกล้เฉลยมาก',
};

// ข้อความในหน้าต่างปุ่ม (i): % ห่างคิดยังไง (Q164) และเหตุผลของค่าแต่ละกลุ่ม (Q165) ; ตัวเลขมาจาก server
const OFF_SENTENCES: Partial<Record<CriterionKind, string>> = {
  count: '% ห่าง = จำนวนของผู้เรียนต่างจากเฉลยกี่ % ของจำนวนในเฉลย นับทั้งมากกว่าและน้อยกว่า',
  higher: '% ห่าง = ค่าของผู้เรียนต่ำกว่าเฉลยกี่ % ของค่าในเฉลย ถ้าสูงกว่าเฉลยได้เต็ม',
  lower: '% ห่าง = ค่าของผู้เรียนสูงกว่าเฉลยกี่ % ของค่าในเฉลย ถ้าต่ำกว่าเฉลยได้เต็ม',
  mask: '% ห่าง = 100 − IoU×100 ของ mask ผู้เรียนเทียบกับ mask ของเฉลย',
  align: '% ห่าง = ระยะคลาดเฉลี่ยของมุมภาพ คิดเป็น % ของด้านยาวของภาพ',
};
const GROUP_REASONS: Record<string, string> = {
  base: 'รันซ้ำด้วยภาพและค่าเดิมได้ผลเท่าเดิมทุกครั้ง ถ้าค่าต่างจากเฉลยแปลว่าผู้เรียนเลือกค่าต่างจากเฉลยจริง',
  random: 'FLANN ค้นหาคู่จุดแบบประมาณด้วยต้นไม้สุ่ม จำนวนคู่ที่ได้จึงเปลี่ยนเล็กน้อยทุกครั้งที่รัน แม้ใช้ค่าเดียวกับเฉลย',
  training: 'การเทรนสุ่มน้ำหนักเริ่มต้นและลำดับข้อมูล ทำเหมือนเฉลยทุกอย่างก็ยังได้ผลต่างกันได้ ถ้าได้สูงกว่าเฉลยถือว่าได้เต็ม',
  mask: 'ขอบของ mask ขยับไปไม่กี่พิกเซล IoU ก็ลดลงมาก โดยเฉพาะวัตถุเล็ก Snake ยังขึ้นกับจุดเริ่มต้นด้วย',
  align: 'คิดเป็น % ของด้านยาวของภาพ ค่าจึงเล็ก เช่น ภาพกว้าง 640px ที่ 1% คือคลาดได้ประมาณ 6px',
};

// หน่วยเดิมของตัววัด ใช้เมื่อปิดระบบ % (Q170, Q172) ; ตัวเลขมาจากค่าชุดเดียวกับช่องขั้นสูง
const UNIT_SENTENCES: Partial<Record<CriterionKind, string>> = {
  count: 'วัดว่าจำนวนของผู้เรียนต่างจากเฉลยกี่ % ของจำนวนในเฉลย นับทั้งมากกว่าและน้อยกว่า',
  higher: 'วัดว่าค่าของผู้เรียนเป็นกี่เท่าของค่าในเฉลย ถ้าสูงกว่าเฉลยได้เต็ม',
  lower: 'วัดว่าค่าของผู้เรียนเป็นกี่เท่าของค่าในเฉลย ถ้าต่ำกว่าเฉลยได้เต็ม',
  mask: 'วัด IoU ระหว่าง mask ของผู้เรียนกับ mask ของเฉลย (1 = ซ้อนกันพอดี)',
  align: 'วัดระยะคลาดเฉลี่ยของมุมภาพเทียบกับเฉลยเป็นพิกเซล',
};
const PIXEL_REASON = 'วัดระยะคลาดเฉลี่ยของมุมภาพเป็นพิกเซล ภาพใหญ่คลาดเป็นพิกเซลได้มากกว่าภาพเล็ก ถ้าภาพเฉลยใหญ่มากควรตั้งค่าเอง';

/** [ได้เต็ม, ได้ 0] ของระดับสำเร็จรูป */
function levelNumbers(item: CriterionForm, level: 'lenient' | 'normal' | 'strict'): [number, number] {
  if (item.metric === 'ratio') {
    const factor = STRICTNESS_RATIO[item.kind][level];
    return [factor, Number((1 + RATIO_ZERO_SPAN * (factor - 1)).toFixed(4))];
  }
  const [zero, full] = presetPoints({ ...item, strictness: level })!;
  return [full, zero];
}

function unitCells(item: CriterionForm, full: number | string, zero: number | string): [string, string] {
  if (item.metric === 'count_pct') return [`ต่างไม่เกิน ±${full}%`, `ต่างตั้งแต่ ±${zero}%`];
  if (item.metric === 'ratio') {
    const [good, bad] = item.kind === 'lower' ? ['≤', '≥'] : ['≥', '≤'];
    return [`${good} ${full} เท่าของเฉลย`, `${bad} ${zero} เท่า`];
  }
  if (item.metric === 'iou') return [`IoU ≥ ${full}`, `IoU ≤ ${zero}`];
  return [`คลาดไม่เกิน ${full} px`, `คลาดตั้งแต่ ${zero} px`];
}

function ToleranceInfo({
  item,
  table,
  group,
  nodeName,
  onClose,
}: {
  item: CriterionForm;
  table: PercentTable;
  group: string;
  nodeName: string;
  onClose: () => void;
}) {
  const cells = (level: 'lenient' | 'normal' | 'strict'): [string, string] => (table.on
    ? [`${table.bands[group][level][0]}%`, `${table.bands[group][level][1]}%`]
    : unitCells(item, ...levelNumbers(item, level)));
  let own: string | null = null;
  if (table.on && (item.fullPct.trim() || item.zeroPct.trim())) {
    const [full, zero] = percentPair(item, table, group);
    own = `ได้เต็มถ้าห่างไม่เกิน ${full}% และได้ 0 ถ้าห่างตั้งแต่ ${zero}%`;
  } else if (!table.on && item.strictness === 'custom') {
    // เกณฑ์จำนวนที่เว้น 0% ไว้ = 2 เท่าของช่วง 100% (Q79)
    const zero = item.zeroAt || (item.metric === 'count_pct' ? Number(item.fullAt) * 2 : '');
    const [good, bad] = unitCells(item, item.fullAt, zero);
    own = `ได้เต็ม: ${good} · ได้ 0: ${bad}`;
  }
  return (
    <Modal title={`ความคลาดเคลื่อนของ ${nodeName}`} onClose={onClose}>
      <div className="modal-body">
        <p>{(table.on ? OFF_SENTENCES : UNIT_SENTENCES)[item.kind]}</p>
        <table className="tolerance-table">
          <thead>
            <tr>
              <th scope="col">ระดับ</th>
              <th scope="col">{table.on ? 'ได้เต็มถ้าห่างไม่เกิน' : 'ได้เต็ม'}</th>
              <th scope="col">{table.on ? 'ได้ 0 ถ้าห่างตั้งแต่' : 'ได้ 0'}</th>
            </tr>
          </thead>
          <tbody>
            {[...STRICTNESS_LABELS].reverse().map(([level, label]) => (
              <tr key={level} aria-current={item.strictness === level ? 'true' : undefined}>
                <th scope="row">{label}{item.strictness === level && ' (ใช้อยู่)'}</th>
                {cells(level).map((cell) => <td key={cell}>{cell}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
        {own && <p>ข้อนี้กำหนดเอง: {own}</p>}
        <p>{!table.on && group === 'align' ? PIXEL_REASON : GROUP_REASONS[group]}</p>
        <p className="muted small">ตัวเลขในตารางเป็นค่าเริ่มต้น ยังต้องลองกับงานตัวอย่างจริง</p>
      </div>
    </Modal>
  );
}

// ข้อที่ตั้งตัวเลขเอง ปุ่มความเข้มงวดชุดกลางไม่เปลี่ยน (Q155) ; ค่า % ที่ซ่อนอยู่ตอนปิดระบบ % ไม่นับ (Q173)
const isCustom = (item: CriterionForm, table: PercentTable) =>
  item.strictness === 'custom' || (table.on && Boolean(item.fullPct.trim() || item.zeroPct.trim()));

type AddMode = 'answer' | 'target_file' | 'number';
// รับเป็นฟังก์ชันได้: ระหว่างรออัปโหลด ผู้สอนอาจแก้เกณฑ์ข้ออื่นไปแล้ว
export type CriteriaChange = CriterionForm[] | ((current: CriterionForm[]) => CriterionForm[]);

// image ยังไม่มีโหนดที่เปิดใช้ ส่วนกรอบวัตถุ (bbox) เป็นงานรอบสอง
const ADD_KINDS: Record<AddMode, CriterionKind[]> = {
  answer: ['mask', 'align', 'count', 'higher', 'lower', 'image', 'structure'],
  target_file: ['mask', 'align', 'image'],
  number: ['count', 'higher', 'lower'],
};
// โหมด answer เลือกจากโหนดของเฉลยที่ยังไม่มีเกณฑ์ (Q157) โหมดอื่นเลือกจากคลังโหนด
const addKinds = (mode: AddMode, criteria: CriterionForm[], free: AnswerNode[]) => ADD_KINDS[mode].filter((kind) => {
  if (kind === 'structure') return !criteria.some((item) => item.kind === kind);
  return mode === 'answer' ? free.some((node) => NODE_RESULT_KIND[node.type] === kind) : nodesOfKind(kind).length > 0;
});
const ADD_TITLES: Record<AddMode, string> = {
  answer: 'เพิ่มเกณฑ์',
  target_file: 'อัปโหลดผลลัพธ์ที่ต้องการ',
  number: 'กำหนดค่าขั้นต่ำ',
};

function AddCriterion({
  mode,
  criteria,
  free,
  onAdd,
  onUpload,
  onClose,
}: {
  mode: AddMode;
  criteria: CriterionForm[];
  free: AnswerNode[];
  onAdd: (next: CriteriaChange) => void;
  onUpload: (file: File) => Promise<LessonAsset>;
  onClose: () => void;
}) {
  const kinds = addKinds(mode, criteria, free);
  const [kind, setKind] = useState<CriterionKind>(kinds[0]);
  const [node, setNode] = useState('');
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const nodes = kind === 'structure' ? [] : mode === 'answer'
    ? free.filter((item) => NODE_RESULT_KIND[item.type] === kind).map((item) => ({ value: item.id, type: item.type, name: item.name }))
    : nodesOfKind(kind).map((type) => ({ value: type, type, name: nodeLabel(type) }));
  const chosen = nodes.find((item) => item.value === node) ?? nodes[0];
  const nodeType = chosen?.type ?? null;

  const add = (values: { targetAssetId?: string; targetValue?: string } = {}) => {
    const nodeId = mode === 'answer' ? chosen?.value : undefined;
    onAdd((current) => newCriterion(current, kind, nodeType, mode, { ...values, nodeId }));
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
      {chosen && (
        <label className="field">
          โหนด
          <select value={chosen.value} onChange={(event) => setNode(event.target.value)}>
            {nodes.map((item) => <option key={item.value} value={item.value}>{item.name}</option>)}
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
  percent,
  nodeName,
  onChange,
}: {
  item: CriterionForm;
  hasAnswer: boolean;
  images: LessonAsset[];
  percent: PercentTable;
  nodeName: string;
  onChange: (next: CriterionForm) => void;
}) {
  const [info, setInfo] = useState(false);
  const group = percentGroup(item, percent);
  // ปุ่ม (i) มีทุกข้อที่เทียบกับเฉลย ทั้งสองระบบ (Q172)
  const explained = percent.on ? group : item.source === 'answer' ? percent.groups[item.nodeType ?? ''] : undefined;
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
  const factor = ratio && item.strictness !== 'custom' ? STRICTNESS_RATIO[item.kind]?.[item.strictness] : undefined;
  const count = item.metric === 'count_pct';
  const sources = sourcesFor(item.kind).filter((source) => source !== 'answer' || hasAnswer || item.source === 'answer');

  return (
    <>
    <details className="criterion-advanced">
      <summary>
        ขั้นสูง
        {explained && (
          <button
            type="button"
            className="icon-btn"
            aria-label={`เหตุผลของค่าความคลาดเคลื่อน ${nodeName}`}
            onClick={(event) => {
              // ปุ่มอยู่ใน summary: ไม่ให้ส่วนขั้นสูงเปิดปิดตาม
              event.preventDefault();
              event.stopPropagation();
              setInfo(true);
            }}
          >
            <Info size={15} />
          </button>
        )}
      </summary>
      <fieldset className="criterion-advanced-body" disabled={!SHOW_REFERENCE_SOURCE && item.source !== 'answer'}>
        {SHOW_REFERENCE_SOURCE && (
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
        )}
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
        {group ? (
          ([['fullPct', 'ได้เต็มถ้าห่างไม่เกิน (%)', 0], ['zeroPct', 'ได้ 0 ถ้าห่างตั้งแต่ (%)', 1]] as const).map(([key, label, index]) => (
            <label key={key} className="field">
              {label}
              <input
                type="number"
                step="any"
                min={0}
                max={100}
                placeholder={String(percent.bands[group][item.strictness][index])}
                value={item[key]}
                onChange={(event) => onChange({ ...item, [key]: event.target.value })}
              />
            </label>
          ))
        ) : (
        <>
        <label className="field">
          {count ? 'ช่วงต่างที่ได้ 0% (±%, ว่าง = 2 เท่าของช่วง 100%)' : ratio ? 'ได้ 0% ที่ (เท่าของค่าอ้างอิง)' : 'ค่าที่ได้ 0%'}
          <input
            type="number"
            step="any"
            placeholder={factor === undefined ? undefined : String(Number((1 + RATIO_ZERO_SPAN * (factor - 1)).toFixed(4)))}
            value={shown('zeroAt', 0)}
            onChange={(event) => setPoint('zeroAt', event.target.value)}
          />
        </label>
        <label className="field">
          {count ? 'ช่วงต่างที่ยังได้ 100% (±%)' : ratio ? 'ได้ 100% ที่ (เท่าของค่าอ้างอิง)' : 'ค่าที่ได้ 100%'}
          <input
            type="number"
            step="any"
            placeholder={factor === undefined ? undefined : String(factor)}
            value={shown('fullAt', 1)}
            onChange={(event) => setPoint('fullAt', event.target.value)}
          />
        </label>
        </>
        )}
      </fieldset>
    </details>
    {info && explained && <ToleranceInfo item={item} table={percent} group={explained} nodeName={nodeName} onClose={() => setInfo(false)} />}
    </>
  );
}

export default function CriteriaEditor({
  lessonId,
  criteria,
  hasAnswer,
  changed,
  warnings,
  nodes,
  percent,
  onChange,
}: {
  lessonId: string;
  percent: PercentTable;
  nodes: AnswerNode[];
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
  const error = changed ? criteriaError(criteria, percent) : null;
  const modes: AddMode[] = hasAnswer ? ['answer'] : SHOW_NON_ANSWER_MODES ? ['target_file', 'number'] : [];
  const free = nodesWithoutCriterion(nodes, criteria);
  const compared = criteria.filter((item) => isResult(item) && item.source === 'answer');
  const levelled = compared.filter((item) => !isCustom(item, percent));
  const level = levelled.length && levelled.every((item) => item.strictness === levelled[0].strictness)
    ? (levelled[0].strictness as keyof typeof STRICTNESS_SENTENCES) : null;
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
          {hasAnswer || !SHOW_NON_ANSWER_MODES ? 'ยังไม่มีเกณฑ์' : 'ยังไม่มีเกณฑ์ เลือกว่าจะเทียบกับภาพผลลัพธ์ที่อัปโหลด หรือกำหนดค่าขั้นต่ำ'}
        </p>
      )}
      <WeightSplit criteria={criteria} ratios={ratios} nodes={nodes} onChange={reweigh} />
      {compared.length > 0 && (
        <div className="strictness-all">
          <div className="criterion-strictness" role="group" aria-label="ความเข้มงวด">
            {STRICTNESS_LABELS.map(([value, label]) => (
              <Button
                key={value}
                kind={level === value ? 'primary' : 'secondary'}
                aria-pressed={level === value}
                disabled={!levelled.length}
                onClick={() => onChange(criteria.map((item) => (
                  levelled.includes(item) ? { ...item, strictness: value, zeroAt: '', fullAt: '' } : item)))}
              >
                {label}
              </Button>
            ))}
          </div>
          {levelled.length > 0 && <p className="muted small">{level ? STRICTNESS_SENTENCES[level] : 'แต่ละเกณฑ์ตั้งไม่เท่ากัน'}</p>}
        </div>
      )}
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
                    {item.nodeType && ` · โหนด ${criterionNodeName(item, nodes)}`}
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
              {!SHOW_PER_CRITERION_STRICTNESS && isCustom(item, percent) && <span className="muted small">กำหนดเอง</span>}
              {SHOW_PER_CRITERION_STRICTNESS && item.kind !== 'structure' && (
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
              {item.kind !== 'structure' && (
                <Advanced item={item} hasAnswer={hasAnswer} images={images} percent={percent} nodeName={criterionNodeName(item, nodes) ?? ''} onChange={update} />
              )}
            </li>
          );
        })}
      </ul>
      {SHOW_PER_CRITERION_WEIGHTS && criteria.length > 1 && <p className="muted small">น้ำหนักรวม {weightSum(criteria)}%</p>}
      {error && <div className="validation-message" role="alert">{error}</div>}
      {!hasAnswer && <p className="muted small">ตั้งเฉลยก่อนจึงเพิ่มเกณฑ์ได้</p>}
      {adding ? (
        <AddCriterion mode={adding} criteria={criteria} free={free} onAdd={add} onUpload={upload} onClose={() => setAdding(null)} />
      ) : (
        <div className="criterion-actions">
          {modes.map((mode) => (
            <Button
              key={mode}
              kind="secondary"
              type="button"
              disabled={criteria.length >= 20 || !addKinds(mode, criteria, free).length}
              onClick={() => setAdding(mode)}
            >
              {mode === 'target_file' ? <Upload size={14} /> : <Plus size={14} />}
              {ADD_TITLES[mode]}
            </Button>
          ))}
        </div>
      )}
    </section>
  );
}
