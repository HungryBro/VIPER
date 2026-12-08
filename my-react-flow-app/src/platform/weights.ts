// น้ำหนักเกณฑ์สองชั้น (Q138–Q142): โครงสร้าง ↔ ผลลัพธ์ แล้วแบ่งผลลัพธ์ตามสัดส่วน
// server ยังเก็บ weight จำนวนเต็มรายเกณฑ์ รวม 100 ; ไฟล์นี้ไม่ import อะไร เพื่อให้ tests/weights.test.cjs โหลดตรง ๆ ได้
type Weighted = { id: string; kind: string; weight: number };
/** สัดส่วนที่ผู้สอนตั้งไว้ และ weight ที่ได้จากสัดส่วนนั้น (ใช้ตรวจว่ายังตรงกับฟอร์มอยู่) */
export type WeightMemo = { ratios: Record<string, number>; written: Record<string, number> };

export const isResult = (item: { kind: string }) => item.kind !== 'structure';
const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);
const clamp = (value: number, max: number) => Math.min(max, Math.max(0, Math.round(value)));

/** แบ่ง total (จำนวนเต็ม) ตามสัดส่วนแบบ largest remainder ; สัดส่วนเป็น 0 หมด = แบ่งเท่ากันแบบ _share ของ server */
export function split(total: number, ratios: number[]): number[] {
  const parts = ratios.some((ratio) => ratio > 0) ? ratios : ratios.map(() => 1);
  const whole = sum(parts);
  const shares = parts.map((part) => Math.floor((part * total) / whole));
  const left = total - sum(shares);
  parts
    .map((part, index) => ({ index, rest: (part * total) % whole }))
    .sort((a, b) => b.rest - a.rest || a.index - b.index)
    .slice(0, left)
    .forEach(({ index }) => { shares[index] += 1; });
  return shares;
}

/** สัดส่วนของเกณฑ์ผลลัพธ์ (เรียงตามรายการ): ค่าที่จำไว้ถ้ายังตรงกับ weight ปัจจุบัน ไม่งั้นใช้ weight ที่เก็บ */
export function ratiosOf(items: Weighted[], memo: WeightMemo | null): number[] {
  const results = items.filter(isResult);
  if (memo && results.every((item) => item.weight === (memo.written[item.id] ?? 0))) {
    return results.map((item) => memo.ratios[item.id] ?? 0);
  }
  return results.map((item) => item.weight);
}

export function remember(items: Weighted[], ratios: number[]): WeightMemo {
  const results = items.filter(isResult);
  const kept = ratios.some((ratio) => ratio > 0) ? ratios : split(100, ratios);
  return {
    ratios: Object.fromEntries(results.map((item, index) => [item.id, kept[index] ?? 0])),
    written: Object.fromEntries(results.map((item) => [item.id, item.weight])),
  };
}

export const structurePoints = (items: Weighted[]) =>
  (items.some(isResult) ? sum(items.filter((item) => !isResult(item)).map((item) => item.weight)) : 100);

export function applyWeights<T extends Weighted>(items: T[], structure: number, ratios: number[]): T[] {
  const others = items.filter((item) => !isResult(item));
  const top = !items.some(isResult) ? 100 : !others.length ? 0 : clamp(structure, 100);
  const results = split(100 - top, ratios);
  const rest = split(top, others.map((item) => item.weight));
  let result = 0;
  let other = 0;
  return items.map((item) => {
    const weight = isResult(item) ? results[result++] : rest[other++];
    return weight === item.weight ? item : { ...item, weight };
  });
}

/** ลบเกณฑ์: ส่วนของมันไปที่เกณฑ์ผลลัพธ์ที่เหลือตามสัดส่วน คืน [เกณฑ์ใหม่, สัดส่วนใหม่] */
export function removeCriterion<T extends Weighted>(items: T[], id: string, ratios: number[]): [T[], number[]] {
  const results = items.filter(isResult);
  const next = items.filter((item) => item.id !== id);
  const kept = ratios.filter((_, index) => results[index].id !== id);
  return [applyWeights(next, structurePoints(next), kept), kept];
}

/** เส้นคั่นที่ index: ช่องซ้ายเป็น left ช่องขวาได้ส่วนที่เหลือของสองช่องนี้ */
export function moveDivider(percents: number[], index: number, left: number): number[] {
  const pair = percents[index] + percents[index + 1];
  const value = clamp(left, pair);
  return percents.map((percent, at) => (at === index ? value : at === index + 1 ? pair - value : percent));
}

/** พิมพ์ % ของช่องหนึ่ง ช่องอื่นแบ่งส่วนที่เหลือตามสัดส่วนเดิม */
export function setPercent(percents: number[], index: number, value: number): number[] {
  if (percents.length < 2) return percents.map(() => 100);
  const own = clamp(value, 100);
  const others = split(100 - own, percents.filter((_, at) => at !== index));
  others.splice(index, 0, own);
  return others;
}
