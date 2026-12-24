// เกณฑ์การตรวจ Lab (T6c): ตารางชนิดผล ข้อความประโยค และค่าฟอร์ม (tasks/lab-grading-spec.md ส่วนที่ 1)
import { nodeSpec, NODE_CATALOG, NODE_GROUPS } from '../lib/nodeCatalog';
import type {
  Criterion,
  CriterionKind,
  CriterionMetric,
  CriterionSource,
  CriterionStrictness,
  PercentTable,
} from './types';

// ต้องตรงกับ NODE_RESULT_KIND ใน server/schemas.py (ui_checks_phase3.py เทียบให้)
export const NODE_RESULT_KIND: Record<string, CriterionKind> = {
  clahe: 'image', msrcr: 'image', zeroDce: 'image', dncnn: 'image', realesrgan: 'image', swinir: 'image',
  'fourier-spectrum': 'image', 'frequency-filter': 'image', 'notch-filter': 'image', 'fourier-combine': 'image', 'gaussian-convolution': 'image',
  otsu: 'mask', snake: 'mask',
  'yolo-train': 'higher', 'classification-evaluation': 'higher', 'detection-evaluation': 'higher', psnr: 'higher', ssim: 'higher',
  brisque: 'lower',
  sift: 'count', orb: 'count', surf: 'count', bfmatcher: 'count', flannmatcher: 'count',
  'yolo-detect': 'bbox',
  'homography-align': 'align', 'affine-align': 'align',
};

// ต้องตรงกับ STRICTNESS_* ใน server/routers/lesson_activities.py ; ใช้เติมช่องขั้นสูงเท่านั้น server เป็นผู้คิดคะแนน
// Q165: เทียบกับเฉลยใช้ตาราง % ที่ server ส่งมา (PercentTable) ; ค่าชุดนี้เหลือใช้กับไฟล์เป้าหมาย ตัวเลข และภาพ
export const STRICTNESS_POINTS: Partial<Record<CriterionMetric, Record<string, [number, number]>>> = {
  psnr: { lenient: [15, 30], normal: [20, 40], strict: [25, 45] },
  corner_px: { lenient: [40, 10], normal: [20, 5], strict: [10, 2] },
  iou: { lenient: [0.3, 0.7], normal: [0.5, 0.85], strict: [0.6, 0.95] },
};
const COUNT_PCT: Record<string, number> = { lenient: 20, normal: 10, strict: 5 };
const COUNT_PCT_NORMAL: Record<string, number> = { flannmatcher: 25, 'yolo-train': 15 };
const COUNT_PCT_LENIENT: Record<string, number> = { flannmatcher: 40 }; // MATCHER_LENIENT ของ server (Q171)
export const STRICTNESS_RATIO: Record<string, Record<string, number>> = {
  higher: { lenient: 0.8, normal: 0.9, strict: 0.95 },
  lower: { lenient: 1.2, normal: 1.1, strict: 1.05 },
};

// ต้องตรงกับ RATIO_ZERO_SPAN ใน server/grading.py: ระดับสำเร็จรูปได้ 0% ที่ห่างจาก 1.0 เป็นกี่เท่าของจุด 100%
export const RATIO_ZERO_SPAN = 2;

export const STRICTNESS_LABELS: Array<[Exclude<CriterionStrictness, 'custom'>, string]> = [
  ['lenient', 'ผ่อนปรน'],
  ['normal', 'ปกติ'],
  ['strict', 'เข้มงวด'],
];

export const KIND_LABELS: Record<CriterionKind, string> = {
  image: 'ภาพที่ปรับแล้ว',
  mask: 'พื้นที่ที่แบ่ง (mask)',
  count: 'จำนวน',
  higher: 'ค่ายิ่งสูงยิ่งดี',
  lower: 'ค่ายิ่งต่ำยิ่งดี',
  bbox: 'กรอบวัตถุ',
  align: 'ภาพจัดตำแหน่ง',
  structure: 'โครงสร้าง',
};

export const METRIC_LABELS: Record<CriterionMetric, string> = {
  psnr: 'PSNR (dB)',
  iou: 'IoU ของ mask',
  count_pct: 'ช่วงต่างของจำนวน (±%)',
  ratio: 'สัดส่วนต่อค่าอ้างอิง',
  f1: 'F1 ของกรอบ',
  corner_px: 'ระยะคลาดมุมภาพ (px)',
  structure: 'โหนดและเส้นเชื่อม',
};

// ป้ายของค่า raw ที่ server/grading.py ส่งมา (ค่าของงานผู้เรียน) ; METRIC_LABELS คือชื่อตัววัดในหน้าตั้งเกณฑ์
export const RAW_LABELS: Record<CriterionMetric, string> = {
  psnr: 'PSNR (dB)',
  iou: 'IoU ของ mask',
  count_pct: 'จำนวนที่ได้',
  ratio: 'ค่าที่ได้',
  f1: 'F1 ของกรอบ',
  corner_px: 'ระยะคลาดมุมภาพ (px)',
  structure: 'โครงสร้างที่ตรง (%)',
};

export const SOURCE_LABELS: Record<CriterionSource, string> = {
  answer: 'เฉลย',
  target_file: 'ไฟล์เป้าหมาย',
  number: 'ตัวเลข',
};

const VALUE_NAMES: Record<string, string> = {
  'yolo-train': 'mAP ของโมเดล',
  'classification-evaluation': 'ผลประเมินการจำแนก',
  'detection-evaluation': 'ผลประเมินการตรวจจับ',
  psnr: 'ค่า PSNR',
  ssim: 'ค่า SSIM',
  brisque: 'ค่า BRISQUE',
};

export const nodeLabel = (type: string) => nodeSpec(type)?.label ?? type;

export type AnswerNode = { id: string; type: string; name: string };

/** โหนดของเฉลยตามลำดับจาก server ; ชนิดที่มีหลายโหนดตั้งชื่อ "<ชนิด> #1, #2" (Q152) */
export function answerNodes(nodes: Array<{ id: string; type?: string }>, order: string[] = []): AnswerNode[] {
  const sorted = [...nodes].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
  return sorted.map(({ id, type = '' }, index) => {
    const several = sorted.filter((other) => other.type === type).length > 1;
    const number = sorted.slice(0, index + 1).filter((other) => other.type === type).length;
    return { id, type, name: several ? `${nodeLabel(type)} #${number}` : nodeLabel(type) };
  });
}

export function criterionNodeName(item: { nodeId?: string | null; nodeType: string | null }, nodes: AnswerNode[]): string | null {
  if (!item.nodeType) return null;
  return nodes.find((node) => node.id === item.nodeId)?.name ?? nodeLabel(item.nodeType);
}

/** โหนดของเฉลยที่ยังเพิ่มเกณฑ์ได้ (Q157) ; เกณฑ์ตามชนิดแบบเดิมนับว่าครอบทุกโหนดของชนิดนั้น */
export function nodesWithoutCriterion(nodes: AnswerNode[], criteria: Array<{ nodeId?: string | null; nodeType: string | null }>): AnswerNode[] {
  return nodes.filter((node) => {
    const kind = NODE_RESULT_KIND[node.type];
    return kind !== undefined && kind !== 'bbox'
      && !criteria.some((item) => (item.nodeId ? item.nodeId === node.id : item.nodeType === node.type));
  });
}

// โหนดของกลุ่มที่เปิดอยู่ ที่ให้ผลชนิดนี้
export function nodesOfKind(kind: CriterionKind): string[] {
  const enabled = new Set<string>(NODE_GROUPS.filter((group) => group.enabled).map((group) => group.name));
  return NODE_CATALOG.filter((spec) => enabled.has(spec.group) && NODE_RESULT_KIND[spec.type] === kind).map((spec) => spec.type);
}

export function sourcesFor(kind: CriterionKind): CriterionSource[] {
  if (kind === 'count' || kind === 'higher' || kind === 'lower') return ['answer', 'number'];
  return kind === 'structure' ? ['answer'] : ['answer', 'target_file'];
}

export function metricFor(kind: CriterionKind, source: CriterionSource): CriterionMetric {
  if (kind === 'align') return source === 'target_file' ? 'psnr' : 'corner_px';
  const metrics: Record<Exclude<CriterionKind, 'align'>, CriterionMetric> = {
    image: 'psnr', mask: 'iou', count: 'count_pct', higher: 'ratio', lower: 'ratio', bbox: 'f1', structure: 'structure',
  };
  return metrics[kind];
}

// ประโยคของผู้สอน
export function criterionSentence(item: { kind: CriterionKind; nodeType: string | null; source: CriterionSource; targetValue: string }): string {
  const { kind, nodeType, source } = item;
  const type = nodeType ?? '';
  const reference = source === 'target_file' ? 'ภาพเป้าหมาย' : source === 'number' ? 'ค่าที่กำหนด' : 'เฉลย';
  const number = source === 'number' ? item.targetValue.trim() || '…' : null;
  if (kind === 'structure') return 'โครงสร้างของ workflow ตรงกับเฉลย';
  if (kind === 'image') return `ภาพผลลัพธ์ใกล้เคียง${reference}`;
  if (kind === 'mask') return `พื้นที่ที่แบ่งได้ตรงกับ${reference}`;
  if (kind === 'bbox') return `ตรวจจับวัตถุได้ตรงกับ${reference}`;
  if (kind === 'align') return `ภาพจัดตำแหน่งได้ตรงกับ${reference}`;
  if (kind === 'count') {
    const what = type.endsWith('matcher') ? 'คู่ที่จับได้' : 'จุดเด่น';
    return number === null ? `จำนวน${what}ใกล้เคียง${reference}` : `จำนวน${what}อย่างน้อย ${number}`;
  }
  const name = VALUE_NAMES[type] ?? nodeLabel(type);
  return `${name}${kind === 'higher' ? 'ไม่ต่ำกว่า' : 'ไม่สูงกว่า'}${number === null ? reference : ` ${number}`}`;
}

// ประโยคของผู้เรียน: server ส่งมาแค่ kind, metric และชนิดโหนดที่ผู้เรียนรู้อยู่แล้ว จึงไม่มีทางแสดงค่าหรือไฟล์เป้าหมาย
// index คือลำดับในรายการที่แสดง ใช้แยกเกณฑ์ higher/lower ที่ไม่มีชื่อโหนด
export function learnerSentence(item: { kind: CriterionKind; nodeType?: string | null }, index?: number): string {
  const sentences: Record<CriterionKind, string> = {
    image: 'ภาพผลลัพธ์ใกล้เคียงที่กำหนด',
    mask: 'พื้นที่ที่แบ่งได้ตรงกับที่กำหนด',
    count: 'จำนวนที่ได้ตามที่กำหนด',
    higher: 'ค่าที่วัดได้ไม่ต่ำกว่าที่กำหนด',
    lower: 'ค่าที่วัดได้ไม่สูงกว่าที่กำหนด',
    bbox: 'ตรวจจับวัตถุได้ตรงกับที่กำหนด',
    align: 'ภาพจัดตำแหน่งได้ตรงกับที่กำหนด',
    structure: 'โครงสร้างของ workflow',
  };
  const { kind, nodeType } = item;
  if (kind !== 'higher' && kind !== 'lower') return sentences[kind];
  if (nodeType) return `${VALUE_NAMES[nodeType] ?? nodeLabel(nodeType)}${kind === 'higher' ? 'ไม่ต่ำกว่า' : 'ไม่สูงกว่า'}ที่กำหนด`;
  return index === undefined ? sentences[kind] : `${sentences[kind]} (ข้อ ${index + 1})`;
}

/** ข้อที่ประโยคซ้ำกัน (เกณฑ์รายโหนด) แยกด้วย "ข้อ N" และชนิดโหนดเฉพาะที่ server ส่งมา ; ไม่มีเลขลำดับโหนดของเฉลย (Q151) */
export function learnerLabels(items: Array<{ kind: CriterionKind; nodeType?: string | null }>): string[] {
  const plain = items.map((item) => learnerSentence(item));
  return items.map((item, index) => {
    if (plain.indexOf(plain[index]) === plain.lastIndexOf(plain[index])) return learnerSentence(item, index);
    const name = item.nodeType ? `${nodeLabel(item.nodeType)}, ` : '';
    return `${plain[index]} (${name}ข้อ ${index + 1})`;
  });
}

// ---- ค่าฟอร์ม: ตัวเลขเป็น string ให้ลบจนว่างได้ ----
export type CriterionForm = {
  nodeId?: string | null;
  id: string;
  kind: CriterionKind;
  metric: CriterionMetric;
  nodeType: string | null;
  source: CriterionSource;
  targetAssetId: string;
  targetValue: string;
  strictness: CriterionStrictness;
  zeroAt: string;
  fullAt: string;
  fullPct: string;
  zeroPct: string;
  weight: number;
};

const text = (value: number | string | null) => (value === null ? '' : String(value));

export function toCriterionForm(item: Criterion): CriterionForm {
  return {
    ...item,
    targetAssetId: text(item.targetAssetId),
    targetValue: text(item.targetValue),
    zeroAt: text(item.zeroAt),
    fullAt: text(item.fullAt),
    fullPct: text(item.fullPct ?? null),
    zeroPct: text(item.zeroPct ?? null),
  };
}

const numberOrNull = (value: string) => (value.trim() === '' ? null : Number(value));

// เกณฑ์จำนวน (Q79): ไม่ใส่ 0% = 2 × ช่วง 100% (server รับ zero_at เท่า full_at ไม่ได้ จึงใช้ 1 เมื่อช่วงเป็น 0)
function zeroAtOf(item: CriterionForm): number | null {
  if (item.metric === 'count_pct' && item.zeroAt.trim() === '' && item.fullAt.trim() !== '') return Number(item.fullAt) * 2 || 1;
  return numberOrNull(item.zeroAt);
}

export function fromCriterionForm(item: CriterionForm): Criterion {
  const custom = item.strictness === 'custom';
  return {
    id: item.id,
    kind: item.kind,
    metric: item.metric,
    nodeType: item.nodeType,
    ...(item.nodeId ? { nodeId: item.nodeId } : {}),
    source: item.source,
    targetAssetId: item.source === 'target_file' ? item.targetAssetId || null : null,
    targetValue: item.source === 'number' ? numberOrNull(item.targetValue) : null,
    strictness: item.strictness,
    zeroAt: custom ? zeroAtOf(item) : null,
    fullAt: custom ? numberOrNull(item.fullAt) : null,
    ...(item.fullPct.trim() ? { fullPct: Number(item.fullPct) } : {}),
    ...(item.zeroPct.trim() ? { zeroPct: Number(item.zeroPct) } : {}),
    weight: item.weight,
  };
}

/** ค่าของระดับสำเร็จรูป ใช้เติมช่องขั้นสูง: [ค่าที่ได้ 0%, ค่าที่ได้ 100%] ; null = ไม่มีค่าสำเร็จรูป */
export function presetPoints(item: CriterionForm): [number, number] | null {
  const level = item.strictness === 'custom' ? 'normal' : item.strictness;
  if (item.metric === 'count_pct') {
    const own = level === 'normal' ? COUNT_PCT_NORMAL : level === 'lenient' ? COUNT_PCT_LENIENT : {};
    const full = own[item.nodeType ?? ''] ?? COUNT_PCT[level];
    return [full * 2, full];
  }
  return STRICTNESS_POINTS[item.metric]?.[level] ?? null;
}

export function withWeights(items: CriterionForm[]): CriterionForm[] {
  // เกณฑ์เดียวต้องเป็น 100 เสมอ
  return items.length === 1 && items[0].weight !== 100 ? [{ ...items[0], weight: 100 }] : items;
}

export function newCriterion(
  items: CriterionForm[],
  kind: CriterionKind,
  nodeType: string | null,
  source: CriterionSource,
  values: { targetAssetId?: string; targetValue?: string; nodeId?: string } = {},
): CriterionForm[] {
  const used = new Set(items.map((item) => item.id));
  let id = `c-${kind}`;
  for (let number = 2; used.has(id); number += 1) id = `c-${kind}-${number}`;
  return withWeights([
    ...items,
    {
      id, kind, metric: metricFor(kind, source), nodeType, source,
      ...(values.nodeId ? { nodeId: values.nodeId } : {}),
      targetAssetId: values.targetAssetId ?? '', targetValue: values.targetValue ?? '',
      strictness: 'normal', zeroAt: '', fullAt: '', fullPct: '', zeroPct: '', weight: 0,
    },
  ]);
}

export const weightSum = (items: CriterionForm[]) => items.reduce((total, item) => total + item.weight, 0);

/** กลุ่มของข้อที่ตรวจด้วย % ห่างจากเฉลย (Q164) ; undefined = ใช้ค่าแบบเดิม (ไฟล์เป้าหมาย ตัวเลข ภาพ โครงสร้าง) */
export const percentGroup = (item: CriterionForm, table: PercentTable): string | undefined =>
  (table.on && item.source === 'answer' && item.strictness !== 'custom' ? table.groups[item.nodeType ?? ''] : undefined);

/** [ได้เต็มถ้าห่างไม่เกิน, ได้ 0 ถ้าห่างตั้งแต่] ที่ข้อนี้ใช้จริง: ช่องที่เว้นว่างใช้ค่าตามระดับ (Q166) */
export function percentPair(item: CriterionForm, table: PercentTable, group: string): [number, number] {
  const [full, zero] = table.bands[group][item.strictness];
  return [item.fullPct.trim() ? Number(item.fullPct) : full, item.zeroPct.trim() ? Number(item.zeroPct) : zero];
}

/** ข้อความที่ทำให้บันทึกเกณฑ์ไม่ได้ หรือ null */
export function criteriaError(items: CriterionForm[], table: PercentTable): string | null {
  if (!items.length) return 'ต้องมีเกณฑ์อย่างน้อย 1 ข้อ';
  if (weightSum(items) !== 100) return `น้ำหนักของเกณฑ์ต้องรวมกันได้ 100 (ตอนนี้รวม ${weightSum(items)})`;
  for (const [index, form] of items.entries()) {
    const group = percentGroup(form, table);
    if (group) {
      const [full, zero] = percentPair(form, table, group);
      if (!(full >= 0 && full < zero && zero <= 100)) {
        return `เกณฑ์ข้อที่ ${index + 1}: ต้องเป็น 0 ≤ ได้เต็ม (${full}%) < ได้ 0 (${zero}%) ≤ 100`;
      }
    }
    const item = fromCriterionForm(form);
    if (item.source === 'target_file' && item.targetAssetId === null) return 'เลือกไฟล์เป้าหมายให้ครบ';
    if (item.source === 'number' && !Number.isFinite(item.targetValue)) return 'ใส่ค่าตัวเลขของเกณฑ์ให้ครบ';
    if (item.strictness === 'custom' && (!Number.isFinite(item.zeroAt) || !Number.isFinite(item.fullAt) || item.zeroAt === item.fullAt)) {
      return 'เกณฑ์แบบกำหนดเองต้องใส่ค่า 0% และ 100% ที่ไม่เท่ากัน';
    }
  }
  return null;
}
