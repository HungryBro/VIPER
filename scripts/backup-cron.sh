#!/usr/bin/env bash
# backup ประจำวัน (Q259): เรียก backup.sh แล้วเก็บไว้ 14 วัน
#
# ใช้: scripts/backup-cron.sh <โฟลเดอร์เก็บ backup>   (ตั้งใน crontab ดู docs/deploy.md)
# ลบเฉพาะ viper-auto-YYYY-MM-DD.tar.gz ในโฟลเดอร์นั้น และลบหลัง backup วันนี้สำเร็จเท่านั้น

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ $# -eq 1 ] || { echo "ใช้: scripts/backup-cron.sh <โฟลเดอร์เก็บ backup>" >&2; exit 1; }
mkdir -p -m 700 "$1"

"$ROOT/scripts/backup.sh" "$1/viper-auto-$(date +%F).tar.gz"
# 19440 นาที = 13.5 วัน: เผื่อ cron เริ่มคลาดกันเล็กน้อย จึงเหลือ 14 ไฟล์รายวันพอดี
find "$1" -maxdepth 1 -type f -name 'viper-auto-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].tar.gz' \
  -mmin +19440 -print -delete
