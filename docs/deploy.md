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

## 7. ทดลองใช้ระหว่างยังไม่มีโดเมน (SSH tunnel)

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

## 9. เมื่อได้โดเมน: เปิด HTTPS

แก้ `.env`:

```
FRONTEND_URL=https://viper.example.ac.th
BACKEND_URL=https://viper.example.ac.th
VIPER_SITE_ADDRESS=viper.example.ac.th
```

เพิ่ม `https://viper.example.ac.th/api/auth/google/callback` ใน OAuth client เดิม แล้วสร้าง container ใหม่:

```bash
sudo docker compose -f docker-compose.prod.yml up -d
```

- cookie จะเป็นแบบ `https_only` เมื่อ `BACKEND_URL` ขึ้นต้นด้วย `https://` จึงต้องแก้พร้อมกัน ถ้า `BACKEND_URL` เป็น https แต่เปิดเว็บด้วย http จะ login ไม่ได้
- Caddy ขอใบรับรองเองได้เมื่ออินเทอร์เน็ตเข้าถึงพอร์ต 80/443 ของโดเมนนั้นได้ ถ้าโดเมนชี้ไป IP ภายในอย่างเดียว จะขอไม่สำเร็จ ต้องให้มหาวิทยาลัยเปิดทางเข้า หรือขอใบรับรองจากมหาวิทยาลัยแล้วตั้งใน `deploy/Caddyfile`

## 10. อัปเดตระบบ

สำรองก่อน แล้วดึงโค้ดและ build ใหม่ งานเทรนที่กำลังรันอยู่จะถูกตัด

```bash
sudo scripts/backup.sh /data/backups/viper-before-update-$(date +%F-%H%M).tar.gz
```

```bash
git pull && cp -r outputs/samples /data/outputs/ && sudo docker compose -f docker-compose.prod.yml up -d --build
```
