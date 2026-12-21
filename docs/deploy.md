# Deploy VIPER บน VM Ubuntu

VM 8 vCPU / 16 GB / 200 GB ไม่มี GPU, IP ภายใน `172.16.x.x`, ยังไม่มีโดเมน

ส่วนประกอบ (`docker-compose.prod.yml`): `web` (Caddy: หน้าเว็บ และ proxy `/api`, `/static`), `backend`, `postgres`
เปิดออกนอกเครื่องแค่พอร์ต 80 และ 443 (พอร์ตที่ Docker เปิดจะข้ามกฎของ `ufw`)

ที่เก็บข้อมูล:

| ข้อมูล | ที่อยู่ |
|---|---|
| ฐานข้อมูล | Docker volume `viper-prod_postgres_data` |
| ไฟล์ของบทเรียนและปก | `/data/storage` (ดิสก์ 2 TB, Q271) |
| ไฟล์อัปโหลดและโมเดลที่เทรน | `/data/outputs` (ดิสก์ 2 TB) |
| backup รายวัน | `/data/backups` (ดิสก์ 2 TB) |

ดิสก์ `/dev/sdb` ถูก format เป็น ext4 ชื่อ `viper-data` และ mount ที่ `/data` ผ่าน `/etc/fstab` (UUID, `nofail`) แล้ว

**ห้ามรัน `docker compose -f docker-compose.prod.yml down -v`** เพราะ `-v` ลบฐานข้อมูล

คำสั่งทั้งหมดด้านล่างรันบน VM ในโฟลเดอร์ repo เว้นแต่จะบอกไว้

## 1. ติดตั้ง Docker และเครื่องมือ

```bash
sudo apt-get update && sudo apt-get install -y git curl python3-venv
```

```bash
curl -fsSL https://get.docker.com | sudo sh
```

```bash
sudo timedatectl set-timezone Asia/Bangkok && sudo systemctl restart cron
```

## 2. ดึงโค้ด

```bash
git clone https://github.com/HungryBro/VIPER.git ~/VIPER && cd ~/VIPER
```

คัดลอกภาพตัวอย่างและปก Official ที่อยู่ใน repo ไปที่ดิสก์ข้อมูล (ทำซ้ำหลัง `git pull` ทุกครั้ง):

```bash
mkdir -p /data/outputs && cp -r outputs/samples /data/outputs/
```

## 3. สร้าง `.env`

```bash
cp .env.prod.example .env && chmod 600 .env
```

เติมค่าว่างใน `.env`:

- `POSTGRES_PASSWORD` และ `SESSION_SECRET`: สร้างคนละค่าด้วย `openssl rand -hex 32`
- `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`: ของ OAuth client เดิม
- `VIPER_ADMIN_EMAILS`: อีเมล admin คั่นด้วยจุลภาค

ตรวจไฟล์ (ไม่พิมพ์ค่าออกมา):

```bash
sudo docker compose -f docker-compose.prod.yml config -q
```

## 4. เพิ่ม redirect URI ใน Google OAuth

Google Cloud Console → Google Auth Platform → Clients → เลือก client เดิม → Authorized redirect URIs → เพิ่ม
(ของเครื่องพัฒนาคงไว้)

```
http://localhost:8080/api/auth/google/callback
```

เมื่อเปิด HTTPS ด้วยชื่อ DuckDNS (ข้อ 9) เพิ่มอีกอัน: `https://<ชื่อ>.duckdns.org/api/auth/google/callback`

## 5. ย้ายข้อมูลจากเครื่องเดิม (ทำก่อนเปิดระบบครั้งแรก)

บนเครื่องเดิม สร้าง backup แล้วส่งไป VM ไฟล์นี้มีข้อมูลผู้ใช้ทั้งหมด ให้เก็บเหมือนข้อมูลลับ

```bash
scripts/backup.sh ~/viper-backups/viper-deploy.tar.gz
```

```bash
scp ~/viper-backups/viper-deploy.tar.gz <user>@172.16.x.x:~/
```

บน VM เตรียม Python สำหรับ `backup.sh` และ `restore.sh` (ครั้งเดียว):

```bash
python3 -m venv .venv && .venv/bin/pip install $(grep -iE '^(fastapi|sqlalchemy|python-dotenv)==' requirements.txt)
```

เปิดเฉพาะฐานข้อมูล **อย่าเพิ่งเปิด backend** (ถ้าเปิดก่อน ฐานจะมีตารางแล้ว `restore.sh` จะไม่ยอมทับ):

```bash
sudo docker compose -f docker-compose.prod.yml up -d --wait postgres
```

คืนข้อมูล (สคริปต์จะให้พิมพ์ `viper_db` เพื่อยืนยัน):

```bash
sudo scripts/restore.sh ~/viper-deploy.tar.gz --target-db viper_db --target-storage /data/storage --target-uploads /data/outputs/uploads
```

ถ้าสคริปต์บอกว่าไฟล์สำรองไม่มี `uploads/` ก็ข้ามส่วนนั้นได้ เมื่อคืนสำเร็จแล้ว ลบไฟล์ backup ที่ส่งมา:

```bash
rm ~/viper-deploy.tar.gz
```

## 6. เปิดระบบ

ครั้งแรก build นาน เพราะ compile OpenCV

```bash
sudo docker compose -f docker-compose.prod.yml up -d --build
```

```bash
sudo docker compose -f docker-compose.prod.yml logs -f backend
```

## 7. ทดลองใช้ก่อนเปิด HTTPS (SSH tunnel)

Google ไม่รับ redirect URI ที่เป็น IP ภายใน แต่ยอมให้ `localhost`
บนเครื่องของผู้ทดลองใช้ เปิดค้างไว้:

```bash
ssh -L 8080:localhost:80 <user>@172.16.x.x
```

แล้วเปิด `http://localhost:8080` (ต้องตรงกับ `FRONTEND_URL` และ `BACKEND_URL` ใน `.env`)
การเปิดผ่าน `http://172.16.x.x` ตรงๆ จะ login ไม่ได้

หลังเปิดระบบครั้งแรก ให้ admin ตั้งจำนวนงานตรวจพร้อมกันเป็น **6**:
login ด้วยบัญชี admin → หน้าแรก (Dashboard ผู้ดูแล) → กล่อง **ตั้งค่าระบบ** → ช่อง **จำนวนงานที่ตรวจพร้อมกัน** → ใส่ `6` → **บันทึก**
(ค่าเริ่มต้น 4, ช่วง 1–8, เก็บในฐานข้อมูล จึงตั้งครั้งเดียว ไม่มีตัวแปรใน `.env`)

## 8. backup อัตโนมัติทุกวันตี 3 (เก็บ 14 วัน)

```bash
sudo crontab -e
```

เพิ่มบรรทัดนี้ (แก้ `<user>`):

```
0 3 * * * /home/<user>/VIPER/scripts/backup-cron.sh /data/backups >>/var/log/viper-backup.log 2>&1
```

ลองรันครั้งแรกด้วยมือ:

```bash
sudo scripts/backup-cron.sh /data/backups
```

backup อยู่บนดิสก์เดียวกับระบบ ถ้าดิสก์เสียจะหายพร้อมกัน ให้คัดลอกออกไปเก็บที่อื่นเป็นระยะ

## 9. เปิด HTTPS ด้วยชื่อ DuckDNS (Q282)

ยังไม่มีโดเมนของสถาบัน จึงใช้ชื่อฟรีของ DuckDNS เช่น `viper-cdti.duckdns.org` ชี้ไป IP ภายในของ VM
firewall ของสถาบันบล็อก DuckDNS (หมวด Dynamic DNS) ทั้งจาก VM และเครือข่ายสถาบัน
Caddy บน VM จึงขอใบรับรองเองไม่ได้ ต้องขอบนเครื่องตัวเองตอนต่อเน็ตนอกสถาบัน แล้วส่งขึ้น VM

### ครั้งแรก

1. ต่อเน็ตนอกสถาบัน เข้า duckdns.org → สมัคร → ตั้งชื่อ → ใส่ IP ของ VM → update ip
2. ใน OAuth client เดิม เพิ่ม redirect URI `https://<ชื่อ>.duckdns.org/api/auth/google/callback`
3. บนเครื่องตัวเอง (ต้องมี Docker) เก็บ token ของ DuckDNS ไว้ที่ `~/.viper-cert/duckdns-token`:

```bash
scripts/renew-cert.sh token
```

4. ยังต่อเน็ตนอกสถาบันอยู่ ขอใบรับรอง (การรันคือการยอมรับเงื่อนไขของ Let's Encrypt):

```bash
VIPER_DOMAIN=<ชื่อ>.duckdns.org scripts/renew-cert.sh get
```

5. บน VM แก้ `.env`:

```
FRONTEND_URL=https://<ชื่อ>.duckdns.org
BACKEND_URL=https://<ชื่อ>.duckdns.org
VIPER_SITE_ADDRESS=<ชื่อ>.duckdns.org
VIPER_TLS=tls /certs/cert.pem /certs/key.pem
VIPER_CERT_DIR=/data/certs
```

6. กลับมาต่อเน็ตสถาบัน ส่งใบรับรองขึ้น VM:

```bash
VIPER_DOMAIN=<ชื่อ>.duckdns.org VIPER_VM=<user>@172.16.x.x scripts/renew-cert.sh push
```

7. บน VM สร้าง container ใหม่ให้อ่าน `.env` ใหม่:

```bash
sudo docker compose -f docker-compose.prod.yml up -d
```

### ต่ออายุ (ทุกราว 60 วัน ทำด้วยมือ)

ใบรับรองอายุ 90 วัน ถ้าหมดอายุ browser จะไม่ให้เข้าเว็บเลย ทำข้อ 4 (นอกสถาบัน) แล้วข้อ 6 (ในสถาบัน) ซ้ำ ดูวันหมดอายุ:

```bash
VIPER_DOMAIN=<ชื่อ>.duckdns.org VIPER_VM=<user>@172.16.x.x scripts/renew-cert.sh status
```

### หมายเหตุ

- cookie จะเป็นแบบ `https_only` เมื่อ `BACKEND_URL` ขึ้นต้นด้วย `https://` จึงต้องแก้พร้อมกัน ถ้า `BACKEND_URL` เป็น https แต่เปิดเว็บด้วย http จะ login ไม่ได้
- token ของ DuckDNS อยู่บนเครื่องตัวเองเท่านั้น ไม่ขึ้น VM
- เมื่อได้โดเมนของสถาบัน: ตั้งสามค่าแรกเป็นโดเมนนั้น ถ้าอินเทอร์เน็ตเข้าถึงพอร์ต 80/443 ได้ ให้ `VIPER_TLS=` ว่าง Caddy จะขอใบรับรองเอง ถ้าเข้าถึงได้เฉพาะภายใน ให้ขอไฟล์ใบรับรองจากสถาบันมาวางใน `VIPER_CERT_DIR` ชื่อ `cert.pem` และ `key.pem`

## 10. เปิดด้วย IP โดยไม่ใช้ชื่อเว็บ (Q287–Q289)

ใช้ช่วงที่ยังไม่มีโดเมนของสถาบัน เพราะ DNS ของสถาบันบล็อกชื่อ DuckDNS (พบ 21 ธ.ค. 2026)
Google ไม่รับ redirect URI ที่เป็น IP จึงเข้าด้วยชื่อบัญชีแทน มีแค่ admin ที่ใช้รหัสผ่าน ต้องเปิดด้วย `https://` เพราะเครือข่ายสถาบันเข้าพอร์ต 80 ไม่ได้

1. บน VM สร้างใบรับรองของ IP (ออกเอง อายุ 1 ปี กุญแจไม่ออกจาก VM):

```bash
IP=172.16.x.x; openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=$IP" -addext "subjectAltName=IP:$IP" -keyout /data/certs/ip-key.pem -out /data/certs/ip-cert.pem && chmod 600 /data/certs/ip-key.pem
```

2. แก้ `.env`:

```
FRONTEND_URL=https://<IP>
BACKEND_URL=https://<IP>
VIPER_SITE_ADDRESS=<IP>
VIPER_TLS=tls /certs/ip-cert.pem /certs/ip-key.pem
VIPER_GOOGLE_LOGIN=false
VIPER_NAME_LOGIN=true
```

3. เพิ่ม `admin@viper.local` ใน `VIPER_ADMIN_EMAILS` ด้วย เพื่อไม่ให้ admin คนอื่นลดสิทธิ์ แล้วเปิดระบบใหม่:

```bash
sudo docker compose -f docker-compose.prod.yml up -d --build
```

4. สร้างบัญชี admin (ถามรหัสผ่านตอนรัน):

```bash
sudo docker compose -f docker-compose.prod.yml exec backend python -m server.set_password admin
```

- พิมพ์ชื่อ `admin` ที่หน้า login จะขึ้น popup ให้ใส่รหัสผ่าน ใส่ผิด 10 ครั้งใน 15 นาทีจะเข้าไม่ได้ชั่วคราว
- คนอื่นพิมพ์ชื่อที่ไม่ซ้ำแล้วเข้าได้เลย เป็น user ปกติ admin เปิดสิทธิ์ผู้สอนให้ในหน้า Users
- กลับเข้าชื่อเดิมได้จากเบราว์เซอร์ที่ใช้ครั้งแรกเท่านั้น (จำด้วย cookie 1 ปี) บนเครื่องที่ใช้ร่วมกัน คนอื่นพิมพ์ชื่อนั้นก็เข้าได้
- คนที่เปลี่ยนเครื่อง หรือคนที่จะให้เป็น admin: ตั้งรหัสผ่านให้ด้วยคำสั่งในข้อ 4 โดยใส่ชื่อบัญชีแทน `admin` แล้วเข้าได้จากทุกเครื่อง
- ลืมรหัสผ่าน: รันคำสั่งเดียวกันอีกครั้ง
- browser เตือนว่าไม่ปลอดภัยเพราะใบรับรองออกเอง กด ขั้นสูง → ไปต่อ
- เมื่อได้โดเมน: ตั้งค่ากลับตามข้อ 9, `VIPER_GOOGLE_LOGIN=true` และ `VIPER_NAME_LOGIN=false` บัญชีชื่อกับบัญชี Google เป็นคนละบัญชี งานไม่ย้ายตามให้เอง

## 11. อัปเดตระบบ

สำรองก่อน แล้วดึงโค้ดและ build ใหม่ งานเทรนที่กำลังรันอยู่จะถูกตัด

```bash
sudo scripts/backup.sh /data/backups/viper-before-update-$(date +%F-%H%M).tar.gz
```

```bash
git pull && cp -r outputs/samples /data/outputs/ && sudo docker compose -f docker-compose.prod.yml up -d --build
```
