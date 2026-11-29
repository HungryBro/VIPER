#!/usr/bin/env python3
"""ย้ายภาพปก Template จาก outputs/template_covers/ เข้า storage/ (T0b, รันครั้งเดียว)

ฐานที่ใช้มาจาก DATABASE_URL (env หรือ .env เหมือน server) และโฟลเดอร์ปลายทางจาก VIPER_STORAGE_DIR
คัดลอกไฟล์เท่านั้น ไฟล์เดิมใน outputs/ ไม่ถูกลบ รันซ้ำได้: แถวที่ย้ายแล้วไม่ถูกเลือกอีก

ใช้: .venv/bin/python scripts/migrate_covers_to_storage.py [--dry-run] [--yes-real-db]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server import config  # noqa: E402,F401  ต้องมาก่อน utils_io: โหลด .env
from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from server import utils_io  # noqa: E402
from server.database import engine  # noqa: E402
from server.main import _ensure_template_columns  # noqa: E402
from server.models import Template  # noqa: E402
from server.routers.templates import new_cover_url  # noqa: E402

OLD_PREFIX = "/static/template_covers/"
REAL_DB = "viper_db"


def migrate(bind, *, dry_run: bool) -> tuple[int, int]:
    """คืน (จำนวนแถวที่ย้าย หรือจะย้ายเมื่อ dry_run, จำนวนแถวที่ข้ามเพราะไฟล์ใช้ไม่ได้)"""
    if not dry_run:
        _ensure_template_columns(bind)
    moved = skipped = 0
    with Session(bind) as db:
        # เลือกเฉพาะคอลัมน์เดิม: dry run ต้องอ่านได้ก่อนมีคอลัมน์ cover_key
        rows = db.execute(
            select(Template.id, Template.cover_url)
            .where(Template.cover_url.startswith(OLD_PREFIX, autoescape=True))
            .order_by(Template.id)
        ).all()
        for template_id, url in rows:
            try:
                source = Path(utils_io.resolve_image_path(url))
                data = source.read_bytes()
            except (ValueError, OSError) as exc:
                print(f"ข้าม template {template_id}: อ่าน {url} ไม่ได้ ({exc})")
                skipped += 1
                continue
            ext = utils_io.COVER_IMAGE_FORMATS.get(utils_io.detect_image_format(data))
            if ext is None:
                print(f"ข้าม template {template_id}: {url} ไม่ใช่ภาพ JPEG, PNG หรือ WebP")
                skipped += 1
                continue
            moved += 1
            if dry_run:
                print(f"จะย้าย template {template_id}: {url} -> storage/template_covers/<uuid>{ext}")
                continue
            key = utils_io.store_bytes("template_covers", data, ext)
            db.execute(
                update(Template)
                .where(Template.id == template_id, Template.cover_url == url)
                # updated_at คงเดิม: การย้ายที่เก็บไม่ใช่การแก้ Template
                .values(cover_key=key, cover_url=new_cover_url(template_id),
                        updated_at=Template.updated_at)
            )
            db.commit()
            print(f"ย้ายแล้ว template {template_id}: {url} -> {key}")
    return moved, skipped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="พิมพ์สิ่งที่จะทำ ไม่เขียนอะไร")
    parser.add_argument("--yes-real-db", action="store_true", help=f"ยืนยันว่าจะทำกับฐาน {REAL_DB}")
    args = parser.parse_args()

    print(f"ฐาน: {engine.url.database}")
    print(f"storage: {utils_io.STORAGE_DIR}")
    if engine.url.database == REAL_DB and not args.yes_real_db:
        print(f"หยุด: ฐานคือ {REAL_DB} (ฐานจริง) ต้องใส่ --yes-real-db")
        return 2

    moved, skipped = migrate(engine, dry_run=args.dry_run)
    print(f"{'จะย้าย' if args.dry_run else 'ย้ายแล้ว'} {moved} แถว, ข้าม {skipped} แถว")
    return 1 if skipped else 0


if __name__ == "__main__":
    sys.exit(main())
