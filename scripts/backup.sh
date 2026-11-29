#!/usr/bin/env bash
# สำรองฐานข้อมูลกับ storage/ เป็นไฟล์เดียวสำหรับย้ายเครื่อง (T0b) อ่านอย่างเดียว
#
# ใช้: scripts/backup.sh <ไฟล์ปลายทาง.tar.gz>
# ชื่อฐานมาจาก DATABASE_URL และโฟลเดอร์จาก VIPER_STORAGE_DIR (env หรือ .env เหมือน server)
# ตัว dump ทำใน container viper_postgres ฐานจึงต้องอยู่ใน container นั้น
# ไฟล์ที่ได้มีข้อมูลผู้ใช้ทั้งหมด ห้ามวางใต้ outputs/ และเก็บเหมือนข้อมูลลับ

set -euo pipefail
umask 077
export COPYFILE_DISABLE=1 # tar ของ macOS ไม่ต้องใส่ไฟล์ ._*

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${VIPER_PYTHON:-$ROOT/.venv/bin/python}"
die() { echo "หยุด: $1" >&2; exit 1; }

[ $# -eq 1 ] || die "ใช้: scripts/backup.sh <ไฟล์ปลายทาง.tar.gz>"
DEST="$1"
[[ "$DEST" == *.tar.gz ]] || die "ชื่อไฟล์ปลายทางต้องลงท้ายด้วย .tar.gz"
[ ! -e "$DEST" ] || die "มีไฟล์ $DEST อยู่แล้ว (ไม่ทับ)"
[ -d "$(dirname "$DEST")" ] || die "ไม่มีโฟลเดอร์ $(dirname "$DEST")"
[ -x "$PY" ] || die "ไม่พบ $PY"

WORK="$(mktemp -d "${TMPDIR:-/tmp}/viper-backup.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

(cd "$ROOT" && "$PY" - "$DEST" "$WORK" "$OLDPWD" <<'PY'
import os, sys
from pathlib import Path
from server import config
from server import utils_io
from sqlalchemy.engine import make_url

dest_dir = os.path.realpath(os.path.dirname(os.path.join(sys.argv[3], sys.argv[1])))
public = os.path.realpath(utils_io.OUT)
if os.path.commonpath([dest_dir, public]) == public:
    sys.exit("หยุด: ปลายทางอยู่ใต้ outputs/ ซึ่ง /static เปิดได้โดยไม่ต้อง login")
work = Path(sys.argv[2])
(work / "db-name").write_text(make_url(config.settings.database_url).database or "")
(work / "storage-dir").write_text(utils_io.STORAGE_DIR)
PY
) || exit 1
DB="$(cat "$WORK/db-name")"
STORAGE="$(cat "$WORK/storage-dir")"
[[ "$DB" =~ ^[A-Za-z0-9_]+$ ]] || die "ชื่อฐานจาก DATABASE_URL ใช้ไม่ได้: '$DB'"
echo "ฐาน: $DB"
echo "storage: $STORAGE"

# dump ก่อนแล้วค่อยคัดลอกไฟล์: ไฟล์ที่ dump อ้างถึงจึงอยู่ครบ
docker exec -e DB="$DB" viper_postgres \
  sh -c 'pg_dump --no-owner --no-privileges -U "$POSTGRES_USER" -d "$DB"' >"$WORK/db.sql" ||
  die "pg_dump ไม่สำเร็จ"
[ -s "$WORK/db.sql" ] || die "dump ว่าง"

mkdir "$WORK/storage"
if [ -d "$STORAGE" ]; then
  [ -z "$(find "$STORAGE" -type l -print -quit)" ] || die "storage มี symlink ซึ่ง restore ไม่รับ"
  cp -R "$STORAGE/." "$WORK/storage/"
  find "$WORK/storage" -type f -name '*.part' -delete # ไฟล์ที่ยังเขียนไม่เสร็จ
else
  echo "คำเตือน: ยังไม่มีโฟลเดอร์ storage (สำรองเฉพาะฐาน)"
fi
FILES="$(find "$WORK/storage" -type f | wc -l | tr -d ' ')"

{
  echo "created_at: $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  echo "database: $DB"
  echo "storage_files: $FILES"
  echo "git_commit: $(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo unknown)"
} >"$WORK/manifest.txt"

tar -czf "$WORK/archive.tar.gz" -C "$WORK" manifest.txt db.sql storage
# noclobber: ถ้ามีใครสร้างไฟล์ปลายทางขึ้นมาระหว่างนี้ ก็ยังไม่ทับ
(set -C && cat "$WORK/archive.tar.gz" >"$DEST") || die "เขียน $DEST ไม่ได้"
cat "$WORK/manifest.txt"
echo "สำรองแล้ว: $DEST"
