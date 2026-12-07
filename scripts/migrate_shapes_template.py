#!/usr/bin/env python3
"""อัปเดต workflow ของ Template ทางการ Shapes — End-to-End ในฐาน (Q97, รันครั้งเดียว)

ensure_official_template_records เติมเฉพาะ workflow ที่ว่าง ฐานที่มี Template อยู่แล้วจึงไม่ได้รุ่นใหม่
แทนเฉพาะเมื่อ workflow ในฐานยังตรงกับ seed รุ่นเก่ารุ่นใดรุ่นหนึ่ง (shapes_e2e_old_seeds.json) ทุกค่า
มี 2 รุ่น: 100 epoch (16 พ.ย.) และ 10 epoch (24 พ.ย.) ถ้า Admin แก้แล้วจะข้าม บทที่คัดลอก Template ไปแล้วไม่ถูกแตะ รันซ้ำได้

ฐานที่ใช้มาจาก DATABASE_URL (env หรือ .env เหมือน server)

ใช้: .venv/bin/python scripts/migrate_shapes_template.py [--dry-run] [--yes-real-db]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server import config  # noqa: E402,F401  โหลด .env ก่อนสร้าง engine
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from server.database import engine  # noqa: E402
from server.models import Template  # noqa: E402
from server.official_templates import SEED_FILE  # noqa: E402

KEY = "Shapes — End-to-End Training & Evaluation"
OLD_FILE = Path(__file__).with_name("shapes_e2e_old_seeds.json")
REAL_DB = "viper_db"


def _same(a: dict, b: dict) -> bool:
    # เทียบเป็นข้อความ JSON: == ของ Python ถือว่า 10, 10.0 เท่ากัน
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _describe(workflow: dict) -> str:
    payloads = {node.get("type"): node.get("data", {}).get("payload", {}) for node in workflow.get("nodes", [])}
    images = len(payloads.get("multi-image-input", {}).get("dataset_images", []))
    epochs = payloads.get("yolo-train", {}).get("params", {}).get("epochs")
    return f"{images} ภาพ, {epochs} epoch"


def migrate(bind, *, dry_run: bool) -> str:
    """คืน "replaced" (หรือจะแทนเมื่อ dry_run), "current", "edited" หรือ "missing" """
    old_seeds = json.loads(OLD_FILE.read_text(encoding="utf-8"))
    new = next(
        entry["workflow"] for entry in json.loads(SEED_FILE.read_text(encoding="utf-8"))
        if entry["official_key"] == KEY
    )
    with Session(bind) as db:
        template = db.scalar(
            select(Template)
            .where(Template.is_official.is_(True), Template.official_key == KEY, Template.deleted_at.is_(None))
            .with_for_update()
        )
        if template is None:
            print("ข้าม: ไม่มี Template นี้ในฐาน (หรืออยู่ในถังขยะ)")
            return "missing"
        if _same(template.workflow, new):
            print(f"ข้าม: template {template.id} เป็นรุ่นใหม่อยู่แล้ว")
            return "current"
        old = next((seed for seed in old_seeds if _same(template.workflow, seed)), None)
        if old is None:
            print(f"ข้าม: template {template.id} ไม่ตรงกับ seed เดิมรุ่นใดเลย (ถูกแก้แล้ว) ในฐานคือ {_describe(template.workflow)}")
            return "edited"
        change = f"template {template.id} (ตรงกับรุ่น {_describe(old)}) -> {_describe(new)}"
        if dry_run:
            print(f"จะแทน {change}")
            return "replaced"
        template.workflow = new
        db.commit()
        print(f"แทนแล้ว {change}")
        return "replaced"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="พิมพ์สิ่งที่จะทำ ไม่เขียนอะไร")
    parser.add_argument("--yes-real-db", action="store_true", help=f"ยืนยันว่าจะทำกับฐาน {REAL_DB}")
    args = parser.parse_args()

    print(f"ฐาน: {engine.url.database}")
    if engine.url.database == REAL_DB and not args.yes_real_db:
        print(f"หยุด: ฐานคือ {REAL_DB} (ฐานจริง) ต้องใส่ --yes-real-db")
        return 2

    return 1 if migrate(engine, dry_run=args.dry_run) in ("edited", "missing") else 0


if __name__ == "__main__":
    sys.exit(main())
