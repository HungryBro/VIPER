# todo: Redesign VIPER

แผนและการตัดสินใจ: `tasks/plan.md` · branch `redesign` (จาก `main@20525517`) · commit ในเครื่องได้ ห้าม push ห้าม merge
ที่มาของงาน: critique 19 ธ.ค. 2569 ได้ 22/40 (ปัญหาหลัก 5 ข้อในแผน)

**commit (ผู้ใช้ตกลง 20 ธ.ค.):** 6 ก้อน R1–R4b · R5–R6 · R7–R10 · R11–R13 · R14–R16 · R17 ข้ามจุดตรวจกลางทาง ผู้ใช้ตรวจตอนจบ

**ตรวจทุกงาน**
- `npx tsc -b` ไม่มี error
- แตะ `.tsx`: ui_checks ชุดที่ครอบหน้านั้นต้องผ่านเท่าเดิมหรือมากกว่า
- ภาพก่อน/หลังด้วย `scripts/design_shots.py` (1440 สว่าง, 375 มืด) ที่ `outputs/redesign/<งาน>/`
- `impeccable detect --json <ไฟล์ที่แก้>` ไม่มีข้อใหม่
- จบด้วย commit ภาษาไทย 1 ก้อน

**skill:** `impeccable` (ตามคำสั่งที่ระบุในแต่ละงาน), `agent-skills:frontend-ui-engineering`, `agent-skills:incremental-implementation`

## ระยะ 0: ทิศทางและเครื่องมือ

### [x] R0 PRODUCT.md และทิศทาง
- [x] `/impeccable init` สัมภาษณ์ 2 รอบ แล้วเขียน `PRODUCT.md` (ผู้ใช้ 3 กลุ่ม, Q-D3–Q-D5, ข้อบังคับโครงสร้างเดิม ≥ 50%)
- [x] รอบเลือกทิศทาง (concept-seed, seed:735bb7835ccc0eac): ผู้ใช้ให้ Claude เลือกเอง โดยอิงโครงสร้างเดิมอย่างน้อย 50% → เลือก **Contact Sheet ห้องมืด**
- [x] direction contract ที่ `.impeccable/surfaces/my-react-flow-app-src-platform-layout-tsx.md`
- [x] ภาพตัวอย่างก่อน/หลัง (CSS ชั่วคราวทับเว็บจริง + API จำลอง) ที่ `outputs/redesign/r0-preview/` · CSS ตัวอย่าง `.impeccable/mocks/preview/contact-sheet.css` (ไม่ commit)
- ตัดสินใจ:
  - Q-D1/Q-D2 ใช้ทิศทาง Contact Sheet, ฟอนต์ Anuphan ทั้งระบบ, Martian Mono เฉพาะตัวเลขและป้ายละติน
  - Q-D3 เมนูคงอังกฤษ · Q-D4 ลายน้ำ React Flow คงไว้แต่จัดให้เนียน · Q-D5 Lab ที่ 375 แจ้งว่าใช้คอมพิวเตอร์ดีกว่า
  - `DESIGN.md` เขียนหลังสร้างจริง (ตาม impeccable: เขียนจากของที่สร้างแล้ว) ย้ายไปทำใน R11 และ R17
- กติกาที่ได้จากภาพตัวอย่าง: ห้ามใส่ letter-spacing หรือฟอนต์ mono ที่ไม่มีอักษรไทยกับข้อความไทย
- ยังไม่ได้ตรวจ: ภาพตัวอย่างเป็น CSS ทับชั่วคราว ยังไม่ใช่โค้ดจริง, ภาพย่อในแถบฟิล์มรอ R7/R8, ดินสอแดงในตัวอย่างวางไว้ที่บท 2 ตายตัว

### [x] R1 เครื่องมือถ่ายภาพหน้าเว็บด้วย API จำลอง
- [x] `scripts/design_shots.py --out <dir> [--roles] [--sizes 1440light,375dark] [--css]` ถ่าย 4 บทบาท 21 หน้า ไม่มีคำขอไป :8000 (สคริปต์ตรวจและพิมพ์ถ้ามี)
- [x] แท็บ Lab ตั้งต้นจาก Template Official 2 ชุด (Homography, YOLO) เพื่อให้เห็นโหนดจริง
- [x] ภาพตั้งต้น `outputs/redesign/baseline/` · รัน 2 ครั้งต่างกัน 1 ภาพระดับ sub-pixel (select ใน Logs 375)
- ยังไม่ได้ทำ: mock ของ Lab บทเรียน (`/activity`, `/draft`) ยังไม่มี · หน้าแรกผู้เยี่ยมชมขึ้น "ยังไม่มีคอร์ส" เพราะโค้ดเขียนตายตัว (แก้ใน R13)

### [x] R2 จัดรูปแบบ CSS ที่ถูกบีบเป็นบรรทัดเดียว
- [x] `App.css` 12 → 4,033 บรรทัด, `Platform.css` 47 → 2,238, `Learning.css` 64 → 782 · เพิ่มแค่ช่องว่าง (สคริปต์ยืนยันว่าเมื่อลบช่องว่างแล้วเหมือนเดิม) คอมเมนต์ครบ
- [x] ภาพ 40/42 ตรงทุก pixel อีก 2 ภาพต่าง 6 และ 20 pixel ที่ขอบแผง (anti-aliasing)

### จุดตรวจ A: หลัง R0–R2
- [x] ผู้ใช้ให้ Claude เลือกทิศทาง (20 ธ.ค.) · `DESIGN.md` ย้ายไปหลังสร้างจริง
- [x] ภาพตั้งต้นครบ และ CSS อ่านได้

## ระยะ 1: ตัวอักษร (ปัญหา 1)

### [x] R3 ฟอนต์ไทยที่ host เอง
- [x] Anuphan (ไทย, ละติน, ละตินขยาย) + Martian Mono (ละติน) variable woff2 รวม 101 KB ที่ `public/fonts/` พร้อม `FONTS-LICENSE.md` (OFL 1.1) · ผู้ใช้อนุญาตให้ดาวน์โหลดจาก Google Fonts (20 ธ.ค.)
- [x] `@font-face` และ token `--font-sans`, `--font-mono` ใน `src/index.css` · body และ `.viper-platform` ใช้ `--font-sans`
- [x] detector ไม่เจอ `overused-font` (Inter) แล้ว เหลือ Arial ของตัว G ปุ่ม Google (false positive)
- ยังไม่ได้ตรวจ: Windows (Tahoma เป็นฟอนต์สำรอง)

### [x] R4a สเกลตัวอักษรของหน้า platform
- [x] token `--text-xs` 12 ถึง `--text-3xl` 32 ใน `src/index.css` แทน px 701 จุดใน CSS ทุกไฟล์ (ขนาด ≤ 8px คงไว้ เป็นจุดและตัวนับเล็ก, ≥ 34px คงไว้)
- [x] เนื้อหาหลัก 14 → 15px, ขั้นต่ำ 12px
- [x] การ์ดพรีวิวเฉลยสูงขึ้น 87 → 90px: แก้ `PREVIEW_NODE.height` เป็น 92 แล้วแก้ค่าที่คาดใน Q158 และข้อมูลเทสต์ `compactPositions.test.cjs` (4 แถว = 464)

### [x] R4b สเกลตัวอักษรของ Lab
- [x] แถบ Lab (sidebar, LogPanel, LabPage, คลัง Template, เมนูคลิกขวา): `text-[9–11px]` → 12px, `text-[7–8px]` → 10px
- [x] โหนดบน canvas ยกขึ้น 1 ขั้น (7,8 → 9, 9 → 10, 10 → 11, 11 → 12) เพราะ canvas ซูมได้ จึงไม่บังคับขั้นต่ำ 12px
- [x] workflow Homography 6 โหนดไม่ซ้อนกัน
- `ui_checks_touch.py` ล้มก่อนงานนี้ (แท็บ Lab ไม่มีเจ้าของตาม Q201 ตั้งแต่ 12 ธ.ค.) แก้ข้อมูลตั้งต้นแบบเดียวกับ ui_checks.py แล้วผ่าน 19/19

## ระยะ 2: ภาษา (ปัญหา 4)

### [ ] R5 อภิธานศัพท์และป้ายสถานะ
- เขียนอภิธานศัพท์ไทยใน `DESIGN.md` แล้วเปลี่ยนป้าย Draft/Published/Archived, Official/Public/Private, หัวหน้า และลิงก์ย้อนกลับให้ใช้คำชุดเดียว
- เกณฑ์รับ
  - [ ] หัวหน้าทุกหน้าใช้ภาษาเดียวกันตาม Q-D3
  - [ ] ลิงก์ย้อนกลับใช้รูปแบบเดียว
  - [ ] ui_checks ที่ตรวจคำเดิมแก้ค่าที่คาดแล้วและผ่าน
- ตรวจ: `npx tsc -b`, `ui_checks.py`, `ui_checks_phase3.py`
- พึ่ง: R0 · ขนาด: M · ไฟล์: `platform/types.ts`, `TemplateBadges.tsx`, `SaveTemplateDialog.tsx`, `pages/TemplatesPage.tsx`, `scripts/ui_checks*.py`

### [ ] R6 ภาษาใน Lab
- ชื่อหมวดคลังโหนดเป็นไทย (คงชื่ออังกฤษเป็นคำรอง) และ `WorkflowControls` เปลี่ยน "Running/Stopped" สีแดงเป็น "กำลังรัน/พร้อม" สีกลาง
- ลายน้ำ React Flow ตาม Q-D4
- เกณฑ์รับ
  - [ ] ไม่มีป้ายสีแดงตอน Lab ยังไม่ได้รัน
  - [ ] ชื่อหมวดไม่เป็นตัวพิมพ์ใหญ่ทั้งหมด
- ตรวจ: `npx tsc -b`, ui_checks ที่ครอบ Lab, ภาพ Lab
- พึ่ง: R5 · ขนาด: S · ไฟล์: `components/WorkflowControls.tsx`, ไฟล์คลังโหนดใน `src/`

### จุดตรวจ B: หลังระยะ 1–2
- [ ] ui_checks ทั้ง 3 ชุดผ่าน
- [ ] ผู้ใช้ลองบน `viper_course_tmp` ทั้ง 3 บทบาท

## ระยะ 3: เส้นทางผู้เรียน (ปัญหา 2) · `/impeccable onboard`, `/impeccable layout`

### [ ] R7 ความคืบหน้าในหน้าคอร์ส
- แต่ละบทใน `/courses/:id` แสดงสถานะ: ยังไม่เริ่ม / ส่งแล้ว (คะแนนดีที่สุด) / ตรวจไม่สำเร็จ / บทอ่าน (ไม่มี Lab) คำนวณจาก `listSubmissionSummaries('mine')`
- หัวคอร์สมีสรุปจำนวนบทที่ส่งแล้ว
- เกณฑ์รับ
  - [ ] สถานะไม่ได้ใช้สีอย่างเดียว (มีไอคอนหรือข้อความ)
  - [ ] ผู้เยี่ยมชมและผู้ที่ยังไม่ลงทะเบียนไม่เห็นแถบความคืบหน้า และไม่เรียก API นี้
- ตรวจ: `npx tsc -b`, `ui_checks_phase3.py`, ภาพบทบาทผู้เรียนและผู้เยี่ยมชม
- พึ่ง: R4a · ขนาด: M · ไฟล์: `platform/pages/CoursesPage.tsx`, `platform/styles/Learning.css`

### [ ] R8 หน้าบทเรียนแสดงภาพและเข้า Lab ได้ชัด
- ไฟล์ของบทที่เป็นภาพและไม่ซ่อน แสดงเป็นภาพตัวอย่างใน `LessonDocuments`
- รวมการ์ดโจทย์กับปุ่มเปิด Lab เป็นการ์ดเดียว ให้ปุ่มเป็นจุดเด่นของหน้า
- เกณฑ์รับ
  - [ ] ยืนยันแล้วว่า server ไม่ส่งไฟล์ที่ซ่อนให้ผู้เรียน และมีเทสต์ข้อมูลรั่วครอบ (ถ้าไม่มี ให้หยุดถาม)
  - [ ] บทที่ไม่มีภาพแสดงเหมือนเดิม
- ตรวจ: `npx tsc -b`, ui_checks ที่ครอบหน้าบทเรียน, ภาพ
- พึ่ง: R4a · ขนาด: M · ไฟล์: `platform/LessonAssets.tsx`, `platform/pages/CoursesPage.tsx`, `platform/styles/Learning.css`

### [ ] R9 Lab ว่างบอกขั้นแรก
- `/lab` ที่ไม่มีโหนดแสดงคำแนะนำบน canvas: ลากโหนด Image Input จากคลัง หรือเปิด Template
- เกณฑ์รับ
  - [ ] คำแนะนำหายเมื่อมีโหนดแรก และไม่บังการลากวาง
  - [ ] Lab ของบทเรียนไม่แสดงคำแนะนำนี้ (มีแผงโจทย์อยู่แล้ว)
- ตรวจ: `npx tsc -b`, `ui_checks_touch.py`, ภาพ
- พึ่ง: R6 · ขนาด: S · ไฟล์: `src/pages/LabPage.tsx`, `FlowCanvas.tsx`, CSS ของ Lab

### [ ] R10 ผลตรวจชวนไปต่อ
- ผลตรวจที่สำเร็จมีปุ่มไปบทถัดไป (ถ้ามี) และบอกเกณฑ์ที่เสียคะแนนมากที่สุดเป็นข้อแรก
- เกณฑ์รับ
  - [ ] ไม่เปิดเผยค่าอ้างอิงหรือโหนดที่ซ่อนเกินจากที่ API ส่งมาเดิม
  - [ ] ผลที่ตรวจไม่สำเร็จแสดงเหมือนเดิม
- ตรวจ: `npx tsc -b`, `ui_checks_phase3.py`, ภาพ
- พึ่ง: R7 · ขนาด: S · ไฟล์: `platform/SubmissionScores.tsx`, `platform/LessonSubmit.tsx`, `platform/styles/SubmissionScores.css`

### จุดตรวจ C: หลังระยะ 3
- [ ] ผู้ใช้เดินเส้นทาง คอร์ส → บท → Lab → ส่งงาน → ผล บน `viper_course_tmp` ในบทบาทผู้เรียน

## ระยะ 4: เอกลักษณ์ (ปัญหา 3) · `/impeccable bolder` (จำกัดขอบเขต)

### [ ] R11 สีประจำแบรนด์จากสีหมวดโหนด
- เพิ่ม token สีเน้นตาม `DESIGN.md` ใช้กับปุ่มหลัก เมนูที่เลือก badge และหัวการ์ด
- เกณฑ์รับ
  - [ ] contrast ของข้อความและปุ่มผ่าน 4.5:1 ทั้งธีมสว่างและมืด
  - [ ] สีหมวดโหนดใน Lab ไม่เปลี่ยนความหมาย
- ตรวจ: `npx tsc -b`, ภาพ 4 แบบทุกบทบาท
- พึ่ง: R0, R4a · ขนาด: M · ไฟล์: `platform/styles/Theme.css`, `platform/theme.ts`

### [ ] R12 การ์ด Template และคอร์สมีภาพ
- Template ที่ไม่มี `cover_url` แสดงภาพย่อ workflow (แถบโหนดตามสีหมวด) แทนไอคอนบนพื้นเทา
- การ์ดคอร์สมีแถบสีหรือลายจากสีบทเรียน (ไม่เพิ่ม field ฝั่ง server)
- เกณฑ์รับ
  - [ ] Template ที่มีภาพปกแสดงภาพปกเหมือนเดิม
  - [ ] ภาพย่อไม่โหลด workflow เต็มของทุก Template ในหน้ารายการ (ใช้ข้อมูลที่ API รายการส่งมาแล้ว ถ้าไม่มีให้หยุดถาม)
- ตรวจ: `npx tsc -b`, `ui_checks.py`, ภาพ
- พึ่ง: R11 · ขนาด: M · ไฟล์: `platform/pages/TemplatesPage.tsx`, `platform/pages/CoursesPage.tsx`, `platform/styles/Templates.css`

### [ ] R13 หน้าแรกของผู้เยี่ยมชมและผู้เรียน
- หน้าแรกผู้เยี่ยมชม: หัวเรื่องสั้นลงที่ 375 และแสดงคอร์สที่เปิดสอนได้จริง (ตรวจว่ากรณี "ยังไม่มีคอร์ส" มาจาก mock หรือโค้ด)
- Dashboard ผู้เรียน: ปุ่มหลักเหลือปุ่มเดียว (เรียนต่อ) และพื้นที่ว่างที่ 1440 ใช้แสดงบทถัดไป
- เกณฑ์รับ
  - [ ] ที่ 375 เห็นปุ่มหลักโดยไม่ต้องเลื่อน
  - [ ] ผลรันล่าสุดบอกสถานะด้วยข้อความ ไม่ใช่จุดสีอย่างเดียว
- ตรวจ: `npx tsc -b`, `ui_checks_phase3.py`, ภาพ
- พึ่ง: R7, R11 · ขนาด: M · ไฟล์: `platform/pages/{GuestHome,DashboardPage}.tsx`, `platform/DashboardParts.tsx`, CSS

### จุดตรวจ D: หลังระยะ 4
- [ ] ผู้ใช้ดูภาพทุกหน้าและอนุมัติทิศทาง

## ระยะ 5: มือถือ (ปัญหา 5) · `/impeccable adapt`

### [ ] R14 เมนูหลักที่ 375
- เมนูหลักไม่เลื่อนแนวนอน (ย่อเป็นปุ่มเมนูหรือแถบล่าง) และแท็บ Lab เห็นได้
- เกณฑ์รับ
  - [ ] ทุกเมนูกดได้ด้วยคีย์บอร์ดและมี aria-label
  - [ ] ที่ 1440 เมนูเหมือนเดิม
- ตรวจ: `npx tsc -b`, `ui_checks_phase3.py` (ตรวจ `.global-nav`), ภาพ
- พึ่ง: R5 · ขนาด: S · ไฟล์: `platform/Header.tsx`, CSS

### [ ] R15a ตารางของผู้เรียนและผู้สอนที่ 375
- ตาราง `/submissions` และแถวบทใน `/teach/:id` เป็นการ์ดบนจอเล็ก
- ปุ่มไอคอน 7 ปุ่มในแถวบทของผู้สอนมีป้ายชื่อ หรือย้ายปุ่มที่ใช้ไม่บ่อยไปเมนู "เพิ่มเติม" และแยกปุ่มลบออกจากปุ่มแก้ไข
- เกณฑ์รับ
  - [ ] ที่ 375 เห็นคะแนนและสถานะครบ
  - [ ] ปุ่มลบอยู่ห่างจากปุ่มแก้ไขและยังมี confirm เดิม
- ตรวจ: `npx tsc -b`, `ui_checks_phase3.py`, ภาพ
- พึ่ง: R4a · ขนาด: M · ไฟล์: `platform/pages/{SubmissionsPage,TeachPage}.tsx`, CSS

### [ ] R15b ตารางของผู้ดูแลที่ 375
- `/users`, `/logs` และ `/admin/trash` ใช้ได้ที่ 375 และปุ่ม "แบนชั่วคราว…" ไม่ถูกตัด
- เกณฑ์รับ
  - [ ] ไม่มีข้อความถูกตัดในตาราง
  - [ ] บทบาทของผู้ใช้แสดงครั้งเดียว
- ตรวจ: `npx tsc -b`, `ui_checks.py`, ภาพ
- พึ่ง: R4a · ขนาด: M · ไฟล์: `platform/pages/{UsersPage,LogsPage,TrashPage}.tsx`, CSS

### [ ] R16 Lab ที่ 375
- ทำตาม Q-D5: แถบแจ้งที่ปิดได้ หรือปรับคลังโหนดสำหรับจอสัมผัส
- เกณฑ์รับ
  - [ ] `ui_checks_touch.py` ผ่านเท่าเดิม
- ตรวจ: `npx tsc -b`, `ui_checks_touch.py`, ภาพ 375 ทั้งสองธีม
- พึ่ง: R4b, R9 · ขนาด: S–M · ไฟล์: `src/pages/LabPage.tsx`, CSS ของ Lab

## ระยะ 6: ปิดงาน

### [ ] R17 critique ซ้ำและ polish
- รัน `/impeccable critique` ทั้งเว็บอีกครั้ง แล้วทำ `/impeccable polish` กับข้อที่เหลือ
- เกณฑ์รับ
  - [ ] คะแนนสูงกว่า 22/40 และไม่มีปัญหา P1
  - [ ] ui_checks ทั้ง 3 ชุดผ่าน `npx tsc -b` ผ่าน
- พึ่ง: R1–R16

### จุดตรวจ E: ก่อนรวมเข้า main
- [ ] ผู้ใช้ลองทุกบทบาทบน `viper_course_tmp`
- [ ] ผู้ใช้สั่งรวม `redesign` → `main` แล้วจึงตรวจต่อ และรวมเข้า `deploy` ก่อนขึ้น server

## ค้างจากแผนเดิม (Lab ของบทเรียน, `tasks/archive/lesson-lab/todo.md`)
- [ ] Q269 รันเฉลยใหม่ทุกบทที่ใช้ Template YOLO บน VM หลัง restore (แสดงรายการบทให้ผู้ใช้ดูก่อน)
- [ ] รันเฉลยใหม่ทุกบทที่ใช้ Template YOLO ใน `viper_db` (Q100/Q103)
- [ ] Q101/Q104 classification-evaluation ประเมินจากชุด val แทนภาพเดียว (งานแยก ยังไม่ทำ)
- [ ] T10: หน้า `/submissions` เดิม ต่อข้อมูลจริงเฉพาะส่วนที่ตรงกับข้อมูลใหม่
