#!/usr/bin/env python3
"""สร้างภาพรูปทรงเพิ่มให้ชุดตัวอย่าง outputs/samples/shapes-yolo (Q96) ด้วย seed คงที่

หน้าตาเลียนแบบภาพเดิม 9 ภาพ: 640x640 พื้นสีอ่อนเรียบ รูปทรงสีทึบเข้มหรือเทา ไม่ซ้อนกัน
คลาส 0 circle, 1 triangle, 2 square และป้ายแบบ YOLO ใน labels/
เขียนเฉพาะชื่อใหม่ ภาพเดิม 9 ภาพไม่ถูกแตะ (สคริปต์สร้างภาพเดิมไม่ได้อยู่ใน git)

ใช้: .venv/bin/python scripts/make_shapes_samples.py
"""
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw

FOLDER = Path(__file__).resolve().parents[1] / "outputs" / "samples" / "shapes-yolo"
SIZE = 640
SEED = 89
CIRCLE, TRIANGLE, SQUARE = 0, 1, 2
NEW_IMAGES = [f"multi_{n:03d}" for n in range(6, 21)] + [
    f"{name}_{n:03d}" for name in ("circle", "triangle", "square") for n in (1, 2)
]


def _shape(rng: random.Random, kind: int):
    """(vertices around (0, 0), or the diameter of a circle) plus the box width and height."""
    width = rng.randint(112, 240)
    if kind == CIRCLE:
        return width, width, width
    sides = 3 if kind == TRIANGLE else 4
    turn = rng.uniform(0, 2 * math.pi / sides)
    points = [(math.cos(turn + 2 * math.pi * i / sides), math.sin(turn + 2 * math.pi * i / sides))
              for i in range(sides)]
    xs, ys = [x for x, _ in points], [y for _, y in points]
    scale = width / max(max(xs) - min(xs), max(ys) - min(ys))
    points = [(round((x - min(xs)) * scale), round((y - min(ys)) * scale)) for x, y in points]
    return points, max(x for x, _ in points), max(y for _, y in points)


def _picture(rng: random.Random, kinds: list[int]):
    image = Image.new("RGB", (SIZE, SIZE), tuple(rng.randint(210, 242) for _ in range(3)))
    draw = ImageDraw.Draw(image)
    labels, taken = [], []
    for kind in kinds:
        shape, width, height = _shape(rng, kind)
        while True:
            left, top = rng.randint(8, SIZE - width - 8), rng.randint(8, SIZE - height - 8)
            if all(left > r + 12 or left + width + 12 < l or top > b + 12 or top + height + 12 < t
                   for l, t, r, b in taken):
                break
        taken.append((left, top, left + width, top + height))
        color = (120, 120, 120) if rng.random() < 0.35 else tuple(rng.randint(18, 104) for _ in range(3))
        if kind == CIRCLE:
            draw.ellipse((left, top, left + width, top + height), fill=color)
        else:
            draw.polygon([(left + x, top + y) for x, y in shape], fill=color)
        labels.append(f"{kind} {(left + width / 2) / SIZE:.6f} {(top + height / 2) / SIZE:.6f} "
                      f"{width / SIZE:.6f} {height / SIZE:.6f}")
    return image, labels


def make(folder: Path) -> list[str]:
    rng = random.Random(SEED)
    (folder / "labels").mkdir(parents=True, exist_ok=True)
    for name in NEW_IMAGES:
        prefix = name.split("_")[0]
        if prefix == "multi":
            kinds = rng.sample([CIRCLE, TRIANGLE, SQUARE], rng.choice((2, 3)))
        else:
            kinds = [{"circle": CIRCLE, "triangle": TRIANGLE, "square": SQUARE}[prefix]]
        image, labels = _picture(rng, kinds)
        image.save(folder / f"{name}.jpg", quality=95)
        (folder / "labels" / f"{name}.txt").write_text("\n".join(labels) + "\n", encoding="utf-8")
    return NEW_IMAGES


if __name__ == "__main__":
    print(f"สร้าง {len(make(FOLDER))} ภาพใน {FOLDER}")
