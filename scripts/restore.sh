#!/usr/bin/env bash
# คืนฐานข้อมูลกับ storage/ จากไฟล์ของ scripts/backup.sh (T0b)
#
# ใช้: scripts/restore.sh <ไฟล์.tar.gz> --target-db <ชื่อฐาน> --target-storage <โฟลเดอร์>
# - ฐานปลายทางต้องยังไม่มี (จะสร้างให้) หรือว่างเปล่า สคริปต์ไม่ drop หรือทับฐานใด
# - โฟลเดอร์ปลายทางต้องยังไม่มีหรือว่าง
# - dump เป็น SQL ที่ psql รันตามนั้น: ใช้เฉพาะไฟล์สำรองที่สร้างเองหรือเชื่อถือได้

set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${VIPER_PYTHON:-$ROOT/.venv/bin/python}"
REAL_DB="viper_db"
die() { echo "หยุด: $1" >&2; exit 1; }
usage="ใช้: scripts/restore.sh <ไฟล์.tar.gz> --target-db <ชื่อฐาน> --target-storage <โฟลเดอร์>"

ARCHIVE="" DB="" STORAGE=""
while [ $# -gt 0 ]; do
  case "$1" in
  --target-db) [ $# -ge 2 ] || die "$usage"; DB="$2"; shift 2 ;;
  --target-storage) [ $# -ge 2 ] || die "$usage"; STORAGE="$2"; shift 2 ;;
  -*) die "$usage" ;;
  *) [ -z "$ARCHIVE" ] || die "$usage"; ARCHIVE="$1"; shift ;;
  esac
done
[ -n "$ARCHIVE" ] && [ -n "$DB" ] && [ -n "$STORAGE" ] || die "$usage"
[ -f "$ARCHIVE" ] || die "ไม่พบไฟล์ $ARCHIVE"
[[ "$DB" =~ ^[A-Za-z0-9_]+$ ]] || die "ชื่อฐานใช้ได้เฉพาะตัวอักษร ตัวเลข และ _"
[ -x "$PY" ] || die "ไม่พบ $PY"

# ตรวจปลายทางและไฟล์สำรองให้ครบก่อนเขียนอะไร
if [ -e "$STORAGE" ]; then
  [ -d "$STORAGE" ] || die "$STORAGE ไม่ใช่โฟลเดอร์"
  [ -z "$(ls -A "$STORAGE")" ] || die "โฟลเดอร์ $STORAGE มีไฟล์อยู่แล้ว (ไม่ทับ)"
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/viper-restore.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

(cd "$ROOT" && "$PY" - "$ARCHIVE" "$WORK" "$STORAGE" "$OLDPWD" <<'PY'
import os, sys, tarfile
from server import config
from server import utils_io

archive, work, storage, cwd = sys.argv[1:]
public = os.path.realpath(utils_io.OUT)
target = os.path.realpath(os.path.join(cwd, storage))
if os.path.commonpath([target, public]) == public:
    sys.exit("หยุด: --target-storage อยู่ใต้ outputs/ ซึ่ง /static เปิดได้โดยไม่ต้อง login")
with tarfile.open(os.path.join(cwd, archive), "r:gz") as tar:
    members = tar.getmembers()
    for member in members:
        parts = member.name.split("/")
        expected = member.name in ("manifest.txt", "db.sql") or parts[0] == "storage"
        if not expected or ".." in parts or not (member.isfile() or member.isdir()):
            sys.exit(f"หยุด: ไฟล์สำรองมีรายการที่ไม่รับ: {member.name}")
    if not {"manifest.txt", "db.sql"} <= {member.name for member in members}:
        sys.exit("หยุด: ไม่ใช่ไฟล์สำรองของ VIPER (ไม่มี manifest.txt หรือ db.sql)")
    tar.extractall(work, filter="data")
PY
) || exit 1
echo "--- manifest ---"
cat "$WORK/manifest.txt"
echo "----------------"
echo "ปลายทาง: ฐาน $DB, storage $STORAGE"

if [ "$DB" = "$REAL_DB" ]; then
  echo "คำเตือน: $REAL_DB คือฐานจริงของระบบ พิมพ์ชื่อฐานเพื่อยืนยัน:"
  read -r answer || answer=""
  [ "$answer" = "$REAL_DB" ] || die "ไม่ได้ยืนยัน"
fi

pg() { docker exec -i -e DB="$DB" viper_postgres sh -c "$1"; }

EXISTS="$(pg 'psql -U "$POSTGRES_USER" -d postgres -At -c "SELECT count(*) FROM pg_database WHERE datname = '\''$DB'\''"' </dev/null)" ||
  die "ต่อ PostgreSQL ใน viper_postgres ไม่ได้"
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
  die "คืนฐานไม่สำเร็จ (ยังไม่ได้เขียน storage)"

mkdir -p "$STORAGE"
if [ -d "$WORK/storage" ]; then cp -R "$WORK/storage/." "$STORAGE/"; fi
echo "คืนแล้ว: ฐาน $DB และไฟล์ $(find "$STORAGE" -type f | wc -l | tr -d ' ') ไฟล์ใน $STORAGE"
echo "ตั้ง DATABASE_URL ให้ชี้ฐาน $DB และ VIPER_STORAGE_DIR ให้ชี้โฟลเดอร์นี้ก่อนเปิด server"
