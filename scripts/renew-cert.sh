#!/usr/bin/env bash
# ใบรับรอง HTTPS ของชื่อ DuckDNS (Q282): ขอบนเครื่องตัวเอง แล้วส่งขึ้น VM
#
# firewall ของสถาบันบล็อก DuckDNS ทั้งจาก VM และเครือข่ายสถาบัน Caddy บน VM จึงขอใบรับรองเองไม่ได้
# ใบรับรอง Let's Encrypt อายุ 90 วัน ต่ออายุด้วยมือทุกราว 60 วัน (ดู docs/deploy.md ข้อ 9)
#
# ใช้:
#   scripts/renew-cert.sh token    เก็บ token ของ DuckDNS (พิมพ์ครั้งเดียว ไม่แสดงบนจอ)
#   scripts/renew-cert.sh get      ขอใบรับรองใหม่ ต้องต่อเน็ตนอกสถาบัน และต้องมี Docker
#   scripts/renew-cert.sh push     ส่งใบรับรองขึ้น VM แล้ว restart web ต้องต่อเน็ตสถาบัน
#   scripts/renew-cert.sh status   ดูวันหมดอายุบนเครื่องนี้และบน VM
#
# ตัวแปร: VIPER_DOMAIN (เช่น viper-cdti.duckdns.org), VIPER_VM (เช่น root@172.16.x.x)
#         VIPER_CERT_HOME (ค่าเริ่มต้น ~/.viper-cert), VIPER_VM_DIR (โฟลเดอร์ repo บน VM, ค่าเริ่มต้น VIPER)
#         VIPER_VM_CERT_DIR (ค่าเริ่มต้น /data/certs ต้องตรงกับ VIPER_CERT_DIR ใน .env ของ VM)

set -euo pipefail

die() { echo "หยุด: $*" >&2; exit 1; }

HOME_DIR="${VIPER_CERT_HOME:-$HOME/.viper-cert}"
TOKEN_FILE="$HOME_DIR/duckdns-token"
LEGO_IMAGE="goacme/lego:v4.31.0"
VM_DIR="${VIPER_VM_DIR:-VIPER}"
VM_CERT_DIR="${VIPER_VM_CERT_DIR:-/data/certs}"

need_domain() {
  [ -n "${VIPER_DOMAIN:-}" ] || die "ตั้ง VIPER_DOMAIN ก่อน เช่น export VIPER_DOMAIN=viper-cdti.duckdns.org"
  [[ "$VIPER_DOMAIN" =~ ^[a-z0-9-]+\.duckdns\.org$ ]] || die "VIPER_DOMAIN ต้องเป็นชื่อ <ชื่อ>.duckdns.org: '$VIPER_DOMAIN'"
}
need_vm() { [ -n "${VIPER_VM:-}" ] || die "ตั้ง VIPER_VM ก่อน เช่น export VIPER_VM=root@172.16.x.x"; }

cmd="${1:-}"
case "$cmd" in
  token)
    mkdir -p -m 700 "$HOME_DIR"
    read -rsp "วาง token ของ DuckDNS แล้วกด Enter (ไม่แสดงบนจอ): " token; echo
    [[ "$token" =~ ^[0-9a-f-]{36}$ ]] || die "token ไม่ใช่รูปแบบของ DuckDNS (36 ตัว เช่น xxxxxxxx-xxxx-...)"
    (umask 077; printf '%s' "$token" >"$TOKEN_FILE")
    echo "เก็บแล้ว: $TOKEN_FILE"
    ;;
  get)
    need_domain
    [ -s "$TOKEN_FILE" ] || die "ยังไม่มี token รัน scripts/renew-cert.sh token ก่อน"
    mkdir -p -m 700 "$HOME_DIR/lego"
    # การรันคำสั่งนี้คือการยอมรับเงื่อนไขของ Let's Encrypt (--accept-tos)
    # DuckDNS ตอบ TXT ช้า จึงรอได้ถึง 5 นาที และถามผ่าน resolver สาธารณะ
    DUCKDNS_TOKEN="$(cat "$TOKEN_FILE")" docker run --rm -e DUCKDNS_TOKEN \
      -e DUCKDNS_PROPAGATION_TIMEOUT=300 -v "$HOME_DIR/lego:/data" "$LEGO_IMAGE" \
      --accept-tos --dns duckdns --dns.resolvers 1.1.1.1:53 --domains "$VIPER_DOMAIN" --path /data run
    crt="$HOME_DIR/lego/certificates/$VIPER_DOMAIN.crt"
    [ -s "$crt" ] || die "ไม่พบไฟล์ใบรับรอง $crt"
    openssl x509 -in "$crt" -noout -enddate
    echo "ต่อไป: ต่อเน็ตสถาบัน แล้วรัน scripts/renew-cert.sh push"
    ;;
  push)
    need_domain; need_vm
    crt="$HOME_DIR/lego/certificates/$VIPER_DOMAIN.crt"
    key="$HOME_DIR/lego/certificates/$VIPER_DOMAIN.key"
    [ -s "$crt" ] && [ -s "$key" ] || die "ยังไม่มีใบรับรอง รัน scripts/renew-cert.sh get ก่อน (นอกสถาบัน)"
    openssl x509 -in "$crt" -noout -checkend 0 >/dev/null || die "ใบรับรองบนเครื่องนี้หมดอายุแล้ว รัน get ใหม่"
    ssh "$VIPER_VM" "install -d -m 700 '$VM_CERT_DIR'"
    scp -q "$crt" "$VIPER_VM:$VM_CERT_DIR/cert.pem"
    scp -q "$key" "$VIPER_VM:$VM_CERT_DIR/key.pem"
    ssh "$VIPER_VM" "chmod 600 '$VM_CERT_DIR/key.pem' && cd '$VM_DIR' && docker compose -f docker-compose.prod.yml restart web && openssl x509 -in '$VM_CERT_DIR/cert.pem' -noout -enddate"
    echo "ส่งแล้ว ลองเปิด https://$VIPER_DOMAIN"
    ;;
  status)
    need_domain
    crt="$HOME_DIR/lego/certificates/$VIPER_DOMAIN.crt"
    if [ -s "$crt" ]; then echo "เครื่องนี้: $(openssl x509 -in "$crt" -noout -enddate)"; else echo "เครื่องนี้: ยังไม่มีใบรับรอง"; fi
    if [ -n "${VIPER_VM:-}" ]; then
      echo "VM: $(ssh "$VIPER_VM" "openssl x509 -in '$VM_CERT_DIR/cert.pem' -noout -enddate 2>/dev/null || echo 'ยังไม่มีใบรับรอง'")"
    fi
    ;;
  *)
    echo "ใช้: scripts/renew-cert.sh token|get|push|status" >&2
    exit 1
    ;;
esac
