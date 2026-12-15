#!/usr/bin/env bash
# คืนฐานข้อมูล storage/ และ outputs/uploads/ จากไฟล์ของ scripts/backup.sh (T0b, Q249)
#
# ใช้: scripts/restore.sh <ไฟล์.tar.gz> --target-db <ชื่อฐาน> --target-storage <โฟลเดอร์>
#        [--target-uploads <โฟลเดอร์>]   จำเป็นเมื่อไฟล์สำรองมี uploads/
# - ฐานปลายทางต้องยังไม่มี (จะสร้างให้) หรือว่างเปล่า สคริปต์ไม่ drop หรือทับฐานใด
# - โฟลเดอร์ปลายทางต้องยังไม่มีหรือว่าง
# - storage ห้ามอยู่ใต้ outputs/ ส่วน uploads อยู่ได้ (/static ตั้งใจเปิด) และสองโฟลเดอร์ห้ามซ้อนกัน
# - server อ่านไฟล์อัปโหลดจาก N2N_OUT/uploads โฟลเดอร์ปลายทางจึงควรชื่อ uploads
# - ฐานอยู่ใน container VIPER_DB_CONTAINER (env หรือ .env, ค่าเริ่มต้น viper_postgres)
# - dump เป็น SQL ที่ psql รันตามนั้น: ใช้เฉพาะไฟล์สำรองที่สร้างเองหรือเชื่อถือได้

set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${VIPER_PYTHON:-$ROOT/.venv/bin/python}"
REAL_DB="viper_db"
die() { echo "หยุด: $1" >&2; exit 1; }
usage="ใช้: scripts/restore.sh <ไฟล์.tar.gz> --target-db <ชื่อฐาน> --target-storage <โฟลเดอร์> [--target-uploads <โฟลเดอร์>]"

ARCHIVE="" DB="" STORAGE="" UPLOADS=""
while [ $# -gt 0 ]; do
  case "$1" in
  --target-db) [ $# -ge 2 ] || die "$usage"; DB="$2"; shift 2 ;;
  --target-storage) [ $# -ge 2 ] || die "$usage"; STORAGE="$2"; shift 2 ;;
  --target-uploads) [ $# -ge 2 ] || die "$usage"; UPLOADS="$2"; shift 2 ;;
  -*) die "$usage" ;;
  *) [ -z "$ARCHIVE" ] || die "$usage"; ARCHIVE="$1"; shift ;;
  esac
done
[ -n "$ARCHIVE" ] && [ -n "$DB" ] && [ -n "$STORAGE" ] || die "$usage"
[ -f "$ARCHIVE" ] || die "ไม่พบไฟล์ $ARCHIVE"
[[ "$DB" =~ ^[A-Za-z0-9_]+$ ]] || die "ชื่อฐานใช้ได้เฉพาะตัวอักษร ตัวเลข และ _"
[ -x "$PY" ] || die "ไม่พบ $PY"

# ตรวจปลายทางและไฟล์สำรองให้ครบก่อนเขียนอะไร
for target in "$STORAGE" "$UPLOADS"; do
  if [ -n "$target" ] && [ -e "$target" ]; then
    [ -d "$target" ] || die "$target ไม่ใช่โฟลเดอร์"
    [ -z "$(ls -A "$target")" ] || die "โฟลเดอร์ $target มีไฟล์อยู่แล้ว (ไม่ทับ)"
  fi
done

WORK="$(mktemp -d "${TMPDIR:-/tmp}/viper-restore.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

(cd "$ROOT" && "$PY" - "$ARCHIVE" "$WORK" "$STORAGE" "$OLDPWD" "$UPLOADS" <<'PY'
import os, sys, tarfile
from pathlib import Path
from server import config
from server import utils_io

archive, work, storage, cwd, uploads = sys.argv[1:]

def resolve(path):
    # casefold: ดิสก์ macOS ไม่แยกตัวพิมพ์
    return os.path.realpath(os.path.join(cwd, path)).casefold()

def inside(path, folder):
    return os.path.commonpath([path, folder]) == folder

public = resolve(utils_io.OUT)
target = resolve(storage)
if uploads and (inside(target, resolve(uploads)) or inside(resolve(uploads), target)):
    sys.exit("หยุด: --target-storage กับ --target-uploads เป็นที่เดียวกันหรือซ้อนกัน")
if inside(target, public):
    sys.exit("หยุด: --target-storage อยู่ใต้ outputs/ ซึ่ง /static เปิดได้โดยไม่ต้อง login")
with tarfile.open(os.path.join(cwd, archive), "r:gz") as tar:
    members = tar.getmembers()
    for member in members:
        parts = member.name.split("/")
        folder = parts[0] in ("storage", "uploads") and (len(parts) > 1 or member.isdir())
        expected = member.name in ("manifest.txt", "db.sql") or folder
        if not expected or ".." in parts or not (member.isfile() or member.isdir()):
            sys.exit(f"หยุด: ไฟล์สำรองมีรายการที่ไม่รับ: {member.name}")
    if not {"manifest.txt", "db.sql"} <= {member.name for member in members}:
        sys.exit("หยุด: ไม่ใช่ไฟล์สำรองของ VIPER (ไม่มี manifest.txt หรือ db.sql)")
    tar.extractall(work, filter="data")
(Path(work) / "db-container").write_text(os.getenv("VIPER_DB_CONTAINER") or "viper_postgres")
PY
) || exit 1
echo "--- manifest ---"
cat "$WORK/manifest.txt"
echo "----------------"
echo "ปลายทาง: ฐาน $DB, storage $STORAGE"
HAS_UPLOADS=""
if [ -d "$WORK/uploads" ]; then
  [ -n "$UPLOADS" ] || die "ไฟล์สำรองนี้มี uploads/ ต้องระบุ --target-uploads (ยังไม่ได้เขียนอะไร)
$usage"
  HAS_UPLOADS=1
  echo "ปลายทาง uploads: $UPLOADS"
else
  echo "ไฟล์สำรองนี้ไม่มี uploads/ จึงข้ามส่วนนี้"
fi

if [ "$DB" = "$REAL_DB" ]; then
  echo "คำเตือน: $REAL_DB คือฐานจริงของระบบ พิมพ์ชื่อฐานเพื่อยืนยัน:"
  read -r answer || answer=""
  [ "$answer" = "$REAL_DB" ] || die "ไม่ได้ยืนยัน"
fi

CONTAINER="$(cat "$WORK/db-container")"
pg() { docker exec -i -e DB="$DB" "$CONTAINER" sh -c "$1"; }

EXISTS="$(pg 'psql -U "$POSTGRES_USER" -d postgres -At -c "SELECT count(*) FROM pg_database WHERE datname = '\''$DB'\''"' </dev/null)" ||
  die "ต่อ PostgreSQL ใน $CONTAINER ไม่ได้"
if [ "$EXISTS" = "0" ]; then
  pg 'createdb -U "$POSTGRES_USER" "$DB"' </dev/null || die "สร้างฐาน $DB ไม่ได้"
  echo "สร้างฐาน $DB แล้ว"
else
  TABLES="$(pg 'psql -U "$POSTGRES_USER" -d "$DB" -At -c "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.relkind IN ('\''r'\'','\''p'\'','\''v'\'','\''m'\'','\''S'\'') AND n.nspname <> '\''information_schema'\'' AND n.nspname !~ '\''^pg_'\''"' </dev/null)" ||
    die "ตรวจตารางในฐาน $DB ไม่ได้"
  [ "$TABLES" = "0" ] || die "ฐาน $DB มีตารางหรือ sequence อยู่แล้ว $TABLES รายการ (ไม่ทับ และไม่ drop ให้)"
fi

# transaction เดียว: ผิดตรงไหน ฐานปลายทางยังว่างเหมือนเดิม
pg 'psql -U "$POSTGRES_USER" -d "$DB" -v ON_ERROR_STOP=1 --single-transaction -q' <"$WORK/db.sql" >/dev/null ||
  die "คืนฐานไม่สำเร็จ (ยังไม่ได้เขียนไฟล์)"

mkdir -p "$STORAGE"
if [ -d "$WORK/storage" ]; then cp -R "$WORK/storage/." "$STORAGE/"; fi
echo "คืนแล้ว: ฐาน $DB และไฟล์ $(find "$STORAGE" -type f | wc -l | tr -d ' ') ไฟล์ใน $STORAGE"
echo "ตั้ง DATABASE_URL ให้ชี้ฐาน $DB และ VIPER_STORAGE_DIR ให้ชี้โฟลเดอร์นี้ก่อนเปิด server"
if [ -n "$HAS_UPLOADS" ]; then
  mkdir -p "$UPLOADS"
  cp -R "$WORK/uploads/." "$UPLOADS/"
  echo "คืนแล้ว: uploads $(find "$UPLOADS" -type f | wc -l | tr -d ' ') ไฟล์ใน $UPLOADS"
  echo "ตั้ง N2N_OUT ให้ N2N_OUT/uploads คือ $UPLOADS ก่อนเปิด server"
fi
