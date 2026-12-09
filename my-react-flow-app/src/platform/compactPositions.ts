// พรีวิวเฉลย (Q158, Q162): ตำแหน่งจาก Lab จริงห่างเกินไปสำหรับการ์ดพรีวิว จึงย่อทั้งภาพด้วยอัตราส่วนเดียว รูปร่างเดิม
// ไฟล์นี้ไม่ import อะไร เพื่อให้ tests/compactPositions.test.cjs โหลดตรง ๆ ได้
// ขนาดการ์ด .answer-preview-node ใน AnswerPreview.css (ui_checks_phase3.py วัดเทียบความสูงให้)
export const PREVIEW_NODE = { width: 200, height: 87 };
const GAP = { x: 40, y: 24 };
// 'layered' = จัดคอลัมน์ตามการไหล (Q158 ผู้ใช้เปลี่ยนเป็นแบบนี้) ; 'scaled' = ย่อตำแหน่งเดิมด้วยอัตราส่วนเดียว
export const PREVIEW_LAYOUT: 'layered' | 'scaled' = 'layered';

type Point = { x: number; y: number };

/** คอลัมน์ = เส้นทางที่ยาวที่สุดจากโหนดที่ไม่มีเส้นเข้า ; บนลงล่างตาม y, x ที่บันทึก แล้วตามลำดับใน nodes ;
 * คอลัมน์ที่สั้นกว่าอยู่กึ่งกลางแนวตั้ง (Q159) */
export function layeredPositions(
  nodes: Array<{ id: string; position?: Point }>,
  edges: Array<{ source: string; target: string }>,
): Point[] {
  const waiting = new Map<string, number>(nodes.map((node) => [node.id, 0]));
  const links = edges.filter((edge) => waiting.has(edge.source) && waiting.has(edge.target));
  links.forEach((edge) => waiting.set(edge.target, waiting.get(edge.target)! + 1));
  const depth = new Map<string, number>();
  const ready = nodes.filter((node) => !waiting.get(node.id)).map((node) => node.id);
  ready.forEach((id) => depth.set(id, 0));
  // ready ยาวขึ้นระหว่างวน แต่โหนดหนึ่งเข้าได้ครั้งเดียว: โหนดในวงวน (และที่ต่อจากวง) ไม่เคยเข้า
  for (let next = 0; next < ready.length; next += 1) {
    links.filter((edge) => edge.source === ready[next]).forEach(({ target }) => {
      depth.set(target, Math.max(depth.get(target) ?? 0, depth.get(ready[next])! + 1));
      waiting.set(target, waiting.get(target)! - 1);
      if (!waiting.get(target)) ready.push(target);
    });
  }
  const last = ready.reduce((max, id) => Math.max(max, depth.get(id)!), -1);
  const column = nodes.map((node) => (waiting.get(node.id) ? last + 1 : depth.get(node.id)!));

  const height = (rows: number) => rows * (PREVIEW_NODE.height + GAP.y) - GAP.y;
  const columns = new Map<number, number[]>();
  column.forEach((at, index) => columns.set(at, [...(columns.get(at) ?? []), index]));
  const tallest = Math.max(0, ...[...columns.values()].map((members) => height(members.length)));
  const positions: Point[] = [];
  const y = (index: number) => nodes[index].position?.y ?? Number.MAX_VALUE; // ไม่มี position = ต่อท้าย
  const x = (index: number) => nodes[index].position?.x ?? 0;
  columns.forEach((members, at) => {
    const top = (tallest - height(members.length)) / 2;
    [...members].sort((a, b) => y(a) - y(b) || x(a) - x(b) || a - b).forEach((index, row) => {
      positions[index] = { x: at * (PREVIEW_NODE.width + GAP.x), y: top + row * (PREVIEW_NODE.height + GAP.y) };
    });
  });
  return positions;
}

/** อัตราย่อที่เล็กที่สุดที่ทุกคู่ยังเว้นกันพอในแนวนอนหรือแนวตั้ง ; ไม่เกิน 1 คือไม่ขยาย */
export function compactScale(positions: Point[]): number {
  let scale = 0;
  positions.forEach((a, index) => positions.slice(index + 1).forEach((b) => {
    const dx = Math.abs(a.x - b.x);
    const dy = Math.abs(a.y - b.y);
    const pair = Math.min(
      dx ? (PREVIEW_NODE.width + GAP.x) / dx : Infinity,
      dy ? (PREVIEW_NODE.height + GAP.y) / dy : Infinity,
    );
    // Infinity = สองโหนดซ้อนจุดเดียวกัน ย่อเท่าไรก็แยกไม่ได้
    if (pair !== Infinity) scale = Math.max(scale, pair);
  }));
  return scale ? Math.min(1, scale) : 1;
}

export function compactPositions(positions: Point[]): Point[] {
  const scale = compactScale(positions);
  return positions.map(({ x, y }) => ({ x: x * scale, y: y * scale }));
}
