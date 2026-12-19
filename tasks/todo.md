# todo: Redesign VIPER

แผนและการตัดสินใจ: `tasks/plan.md` · branch `redesign` (จาก `main@20525517`) · commit ในเครื่องได้ ห้าม push ห้าม merge
ที่มาของงาน: critique 19 ธ.ค. 2569 ได้ 22/40 (ปัญหาหลัก 5 ข้อในแผน)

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

### [ ] R1 เครื่องมือถ่ายภาพหน้าเว็บด้วย API จำลอง
- ย้าย `shots.py` จาก scratchpad มาเป็น `scripts/design_shots.py` รับ `--out` และเลือกบทบาทหรือหน้าได้
- เติม mock ของ Lab บทเรียน (`/activity`, `/draft`, `/submissions/mine`) และหน้าแรกของผู้เยี่ยมชม ให้ไม่มีหน้าที่ขึ้น error เพราะ mock ขาด
- เกณฑ์รับ
  - [ ] ถ่ายได้ครบ 4 บทบาท 21 หน้า โดยไม่มีคำขอไปที่ :8000
  - [ ] เก็บภาพตั้งต้นที่ `outputs/redesign/baseline/`
- ตรวจ: รัน 2 ครั้งได้ภาพเหมือนกัน
- พึ่ง: ไม่มี · ขนาด: S · ไฟล์: `scripts/design_shots.py`

### [ ] R2 จัดรูปแบบ CSS ที่ถูกบีบเป็นบรรทัดเดียว
- จัดรูปแบบ `platform/styles/App.css` และ `Platform.css` (ไฟล์อื่นถ้าเป็นแบบเดียวกัน) ห้ามเปลี่ยน selector หรือค่า
- เกณฑ์รับ
  - [ ] ภาพทุกหน้าเหมือน baseline ทุก pixel
  - [ ] คอมเมนต์เดิมอยู่ครบ
- ตรวจ: `npx tsc -b`, เทียบภาพกับ baseline
- พึ่ง: R1 · ขนาด: S

### จุดตรวจ A: หลัง R0–R2
- [x] ผู้ใช้ให้ Claude เลือกทิศทาง (20 ธ.ค.) · `DESIGN.md` ย้ายไปหลังสร้างจริง
- [ ] ภาพตั้งต้นครบ และ CSS อ่านได้

## ระยะ 1: ตัวอักษร (ปัญหา 1)

### [ ] R3 ฟอนต์ไทยที่ host เอง
- ใส่ไฟล์ woff2 ของฟอนต์ที่เลือก (2–3 น้ำหนัก) แล้วประกาศ `@font-face` และ token `--font-sans` และ `--font-mono`
- แทน font stack ใน `platform/styles/App.css` และ `src/index.css` ด้วย token
- เกณฑ์รับ
  - [ ] ทุกหน้า รวม Lab และโหนด แสดงข้อความไทยด้วยฟอนต์ที่เลือก บน macOS และ Chromium
  - [ ] ไม่มีคำขอฟอนต์ไปโดเมนภายนอก
  - [ ] ปุ่ม Google ยังใช้ตัว G แบบเดิม
- ตรวจ: `npx tsc -b`, ภาพ, ดู network ว่าฟอนต์มาจาก origin เดียวกัน
- พึ่ง: R0, R2 · ขนาด: S · ไฟล์: `public/fonts/*`, `src/index.css`, `platform/styles/App.css`

### [ ] R4a สเกลตัวอักษรของหน้า platform
- เพิ่ม token สเกล (เช่น `--text-xs` ถึง `--text-2xl`) ตาม `DESIGN.md` แล้วแทน px ในไฟล์ CSS ของหน้า platform
- ตัวเนื้อหา 15–16px ขั้นต่ำ 12px และ line-height ของข้อความไทยอย่างน้อย 1.5
- เกณฑ์รับ
  - [ ] ไม่มี font-size ต่ำกว่า 12px ในไฟล์ที่แตะ
  - [ ] ไม่มีข้อความถูกตัดหรือล้นในหัวตาราง badge และปุ่ม ทุกบทบาท
- ตรวจ: `npx tsc -b`, ภาพ 4 แบบ (1440/375 × สว่าง/มืด)
- พึ่ง: R3 · ขนาด: M · ไฟล์: `platform/styles/{Theme,App,Platform,Learning,Density}.css`

### [ ] R4b สเกลตัวอักษรของ Lab
- ใช้ token เดียวกับ R4a ใน CSS ของ Lab โหนด และแผงบทเรียน
- เกณฑ์รับ
  - [ ] โหนดไม่ซ้อนกันหรือเปลี่ยนขนาดจนเส้นเชื่อมเพี้ยนใน workflow ตัวอย่าง
  - [ ] แผงคลังโหนด แผงโจทย์ และแผงผลตรวจอ่านได้ที่ 1440
- ตรวจ: `npx tsc -b`, `ui_checks_touch.py`, ภาพ Lab ทั้งแบบอิสระและแบบบทเรียน
- พึ่ง: R4a · ขนาด: M · ไฟล์: `src/index.css`, `src/App.css`, `platform/styles/{lab,LessonLabPanel,LessonLabDesigner,LessonLockedNode}.css`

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
