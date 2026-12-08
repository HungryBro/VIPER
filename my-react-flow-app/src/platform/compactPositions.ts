// พรีวิวเฉลย (Q158, Q162): ตำแหน่งจาก Lab จริงห่างเกินไปสำหรับการ์ดพรีวิว จึงย่อทั้งภาพด้วยอัตราส่วนเดียว รูปร่างเดิม
// ไฟล์นี้ไม่ import อะไร เพื่อให้ tests/compactPositions.test.cjs โหลดตรง ๆ ได้
// ขนาดการ์ด .answer-preview-node ใน AnswerPreview.css (ui_checks_phase3.py วัดเทียบความสูงให้)
export const PREVIEW_NODE = { width: 200, height: 87 };
const GAP = { x: 40, y: 24 };

type Point = { x: number; y: number };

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
