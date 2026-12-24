---
name: VIPER Image Processing Learning Platform
description: แพลตฟอร์มเรียนประมวลผลภาพด้วย workflow แบบลากต่อโหนด โครง Contact Sheet ในโทนสีเดิมของ main (Persevere blue)
colors:
  paper: "#ffffff"
  ground: "#f2f3f7"
  subtle: "#f8f9fc"
  ink: "#252831"
  muted: "#677080"
  hairline: "#e1e4ec"
  persevere-blue: "#4b78f5"
  action-blue: "#436bdc"
  blue-ink: "#365bc2"
  blue-soft: "#edf2ff"
  rebate: "#1c202b"
  edge-blue: "#94b0ff"
  grease-red: "#d6302a"
  teal: "#2a7347"
  teal-soft: "#e7f1ea"
  amber: "#8a5207"
  amber-soft: "#fbf0dc"
  danger: "#b42318"
  dark-ground: "#151821"
  dark-panel: "#1c202b"
  dark-subtle: "#222735"
  dark-line: "#333b4d"
  dark-ink: "#e8ebf3"
  dark-muted: "#a3adbf"
  dark-action: "#506ddf"
  dark-rebate: "#0f1218"
  dark-grease-red: "#f0544a"
typography:
  display:
    fontFamily: "Anuphan, Thonburi, Tahoma, sans-serif"
    fontSize: "32px"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "0em"
  title:
    fontFamily: "Anuphan, Thonburi, Tahoma, sans-serif"
    fontSize: "21px"
    fontWeight: 650
    lineHeight: 1.4
  body:
    fontFamily: "Anuphan, Thonburi, Tahoma, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.7
  small:
    fontFamily: "Anuphan, Thonburi, Tahoma, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.6
  edge-print:
    fontFamily: "'Martian Mono', ui-monospace, monospace"
    fontSize: "13px"
    fontWeight: 600
    lineHeight: 1
rounded:
  hair: "2px"
  sm: "4px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "20px"
  xxl: "24px"
  section: "32px"
components:
  button-primary:
    backgroundColor: "{colors.action-blue}"
    textColor: "{colors.paper}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "37px"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "37px"
  button-on-rebate:
    backgroundColor: "{colors.action-blue}"
    textColor: "{colors.paper}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
  panel:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "20px"
  header-rebate:
    backgroundColor: "{colors.rebate}"
    textColor: "{colors.paper}"
    height: "58px"
  badge:
    backgroundColor: "{colors.blue-soft}"
    textColor: "{colors.ink}"
    rounded: "{rounded.hair}"
    padding: "1px 8px"
    typography: "{typography.small}"
---

# Design System: VIPER Image Processing Learning Platform

## Overview

**Creative North Star: "Contact Sheet"** (โครงแถบฟิล์มจาก R0 สีกลับเป็นโทน main ตามที่ผู้ใช้สั่งใน R19)

ผลของทุกขั้นคือเฟรมบนแถบฟิล์ม ผู้เรียนเห็นภาพก่อนตัวเลข VIPER เป็นเครื่องมือเรียน (โหมด Operate) หน้าอ่านบทเรียนเป็นโหมด Read โครงหน้าเดิมคงไว้อย่างน้อยครึ่งหนึ่งตามที่ผู้ใช้กำหนด (เมนู layout แผง ตาราง ปุ่ม) โลกใหม่มาแค่ ฟอนต์ สี ความแน่น และ signature move หนึ่งอย่าง คือขอบฟิล์ม

แหล่งค่าจริง: `my-react-flow-app/src/platform/styles/Theme.css` (token แพลตฟอร์ม), `my-react-flow-app/src/index.css` (token `--lab-*` ของ Lab, `@font-face`, สเกลตัวอักษร), `my-react-flow-app/src/platform/styles/Brand.css` (แถบหัว แถบฟิล์ม การ์ด จอแคบ) ทิศทางเต็มอยู่ที่ `.impeccable/surfaces/my-react-flow-app-src-platform-layout-tsx.md`

**Key Characteristics:**
- แผงขาวบนพื้นเทาอมฟ้า (ค่าของ main) เส้น 1px แทนเงา มุม 4px
- แถบหัวสีแผงแบบ main เส้นล่าง 1px เมนูที่เลือกขีดฟ้า
- เลขเฟรม 01, 02 สีฟ้าอ่อนบนแถบฟิล์มแบบ Martian Mono ตัวเลขทุกที่เป็น tabular
- ดินสอเขียนฟิล์มสีแดงใช้วงบทที่ส่งแล้วพร้อมคะแนนเท่านั้น
- ธีมมืดใช้ชุดสีมืดของ main

## Colors

โทนสีของ main (Persevere blue) ผู้ใช้สั่งใน R19 (20 ธ.ค. 2569) หลังลองสี CDTI ฟ้า-เหลือง (R18) แล้วไม่ใช้

### Primary
- **ฟ้า Persevere** (`--action` #436bdc hover #365bc2; มืด #506ddf): ปุ่มหลัก ตัวอักษรบนปุ่ม `--on-action` ขาว · `--blue` #4b78f5 (มืด #94b0ff) ป้ายและเมนูที่เลือก · ตัวอักษรฟ้าบนพื้นขาวใช้ `--blue-ink` #365bc2 (`--blue` ได้แค่ 3.96:1)
- **แถบหัว** (`--hdr-*`): สีแผงแบบ main เส้นล่าง 1px เมนูที่เลือกขีดฟ้า ไม่มีเส้นประ

### Secondary
- **แถบฟิล์ม** (`--rebate` #1c202b; มืด #0f1218): รายการบทในหน้าคอร์ส รายการคอร์สใน Dashboard ผู้สอน เฟรม Template เลขเฟรม `--edge` #94b0ff
- **ดินสอเขียนฟิล์ม** (`--mark`, #d6302a; มืด #f0544a): วงรอบคะแนนของบทที่ส่งแล้วในหน้าคอร์ส ที่เดียว

### Tertiary
- **สถานะ**: `--teal` #2a7347 สำเร็จ/เผยแพร่แล้ว, `--amber` #8a5207 รอ/ฉบับร่าง, `--danger` #b42318 ผิดพลาด/ลบ ทุกสีมีคู่ `-soft` สำหรับพื้น badge

### Neutral
- **แผง** `--panel` #ffffff · **พื้น** `--bg` #f2f3f7 · **รอง** `--subtle` #f5f6fa · **เส้น** `--line` #e1e4e8 · **คำรอง** `--muted` #5e6a7e
- **ธีมมืด (น้ำเงินกลางคืน)**: พื้น #0e1525 แผง #151e33 เส้น #2a3654 ตัวอักษร #e6edfc คำรอง #a3b0c8
- Lab ใช้ชุดเดียวกันผ่าน `--lab-*` ใน `src/index.css`

### Named Rules
**The 4.5 Rule.** ตัวอักษรทุกจุดผ่าน 4.5:1 (ตัวใหญ่ 3:1) ทั้งสองธีม ตรวจด้วย `.venv/bin/python scripts/design_shots.py --out <dir> --sizes 1440light,1440dark,375light,375dark --audit` ต้องไม่มีบรรทัด `LOW`

**The One Red Rule.** สีแดงดินสอมีความหมายเดียว: ส่งแล้วพร้อมคะแนน สถานะผิดพลาดใช้ `--danger` พร้อมไอคอนและข้อความเสมอ

**The Node Palette Rule.** สีหมวดโหนดใน Lab (`GROUP_PALETTE` ใน `components/sidebar.tsx`) เป็นความหมายของหมวด ไม่ใช่สีแบรนด์ ห้ามเปลี่ยนตามธีม

## Typography

**Display/Body Font:** Anuphan (OFL, host เองที่ `public/fonts/`, ไม่มี CDN เพราะ VM อยู่หลัง firewall) สำรอง Thonburi, Tahoma
**Label/Mono Font:** Martian Mono เฉพาะตัวเลขและป้ายละติน

### Hierarchy
- **Display** (700, `--text-3xl` 32px, 1.3): h1 ของหน้า
- **Title** (650, `--text-xl` 21px): หัวแผงและการ์ด
- **Body** (400, `--text-base` 15px, 1.7): เนื้อหาและแบบฟอร์ม
- **Small** (400, `--text-sm` 13px): คำรอง ป้ายตาราง ขั้นต่ำของแพลตฟอร์มคือ `--text-xs` 12px
- **Edge print** (Martian Mono 600, 10–15px): เลขเฟรม รหัสคอร์ส

สเกลเต็ม: `--text-xs` 12 · `--text-sm` 13 · `--text-ui` 14 · `--text-base` 15 · `--text-md` 16 · `--text-lg` 18 · `--text-xl` 21 · `--text-2xl` 25 · `--text-3xl` 32 (ใน `src/index.css`) แถบเครื่องมือ Lab ขั้นต่ำ 12px โหนดบน canvas ขั้นต่ำ 9px เพราะ canvas ซูมได้

### Named Rules
**The Thai Spacing Rule.** ห้ามใส่ letter-spacing หรือ Martian Mono ให้ข้อความไทย สระและวรรณยุกต์จะแตกออกจากพยัญชนะ

## Layout

- หน้ากว้างสูงสุด 1360px ระยะขอบ `--page-gutter` 32px (จอแคบ 16px) ระยะห่างตามสเกล `--space-1`..`--space-8` (4–32px) ใน `Density.css`
- จอ ≤ 699px: เมนูหลักพับเป็นปุ่ม ☰ (`.nav-toggle`) แถบหัวแถวเดียว 58px · ตารางที่ใส่ `className="stack-table"` และ `useStackedTable()` กลายเป็นการ์ด ป้ายช่องจากหัวตาราง · Lab แสดงแถบแจ้งว่าใช้คอมพิวเตอร์สะดวกกว่า (ปิดได้)
- จอ ≤ 420px: ซ่อนคำรองข้าง VIPER

## Elevation & Depth

ไม่มีเงา ความลึกมาจากเส้น 1px และพื้นสามระดับ (พื้น → แผง → รอง) แถบฟิล์มเป็นระดับเดียวที่ทึบเข้ม

## Shapes

มุม 4px สำหรับแผง ปุ่ม ช่องกรอก · 2px สำหรับ badge และเฟรมย่อย · วงดินสอเป็นวงรีไม่สมบูรณ์ (`border-radius: 48% 52% 46% 54% / 55% 45% 55% 45%`) เอียง -2°

## Components

### Buttons
- **Primary** (`.btn.primary`): พื้นฟ้า `--action` ตัวอักษร `--on-action` หนึ่งหน้ามีปุ่มหลักเดียว (เช่น Dashboard ผู้เรียน "เรียนต่อ")
- **Secondary** (`.btn.secondary`): โปร่ง เส้น `--ink` 1px
- **บนแถบหัว**: ปุ่ม Sign in เป็นปุ่มหลักสีฟ้าเหมือนส่วนอื่น
- **ปุ่มลบในแถว**: สีแดง แยกชิดขวาห่างจากปุ่มแก้ไข confirm ทุกครั้ง

### Chips
Badge มุม 2px ตัวหนา 600 สีตามสถานะ ป้ายไทยตามอภิธานศัพท์ด้านล่าง

### Cards / Containers
แผง (`.panel`) กระดาษ เส้น 1px มุม 4px ไม่มีเงา · แถบฟิล์มบนการ์ดคอร์สปิดไว้ (`SHOW_COURSE_STRIP = false`, ผู้ใช้สั่ง R19) · Template ที่ไม่มีภาพปกเป็นเฟรมฟิล์มว่าง (`TemplateFrame`) เลขเฟรมฟ้าอ่อนและชื่อย่อละติน

### Inputs / Fields
มุม 4px เส้น `--line` focus ring 2px สี `--focus` (#436bdc สว่าง, #94b0ff มืด)

### Navigation
แถบหัว (`.global-header.platform-header`) สีแผง ชื่อเมนูภาษาอังกฤษตามข้อตัดสิน Q-D3 สีคำ `--hdr-muted` เมนูที่เลือกขีดฟ้าด้านล่าง ไม่มีเส้นประ

### Film Strip (signature)
รายการบทในหน้าคอร์ส (`.course-lesson-list`) เป็นแถบฟิล์มสีเข้ม (รายการคอร์สใน Dashboard ผู้สอนใช้โครงเดียวกันแต่พื้นเป็นสีแผง ผู้ใช้สั่ง 24 ธ.ค.) แต่ละแถวเป็นเฟรมสีแผงมีเลข 01–NN สีฟ้าอ่อนในขอบทางซ้าย สถานะของบท (บทอ่าน / ยังไม่เริ่ม / ส่งแล้ว x/y / รอตรวจ / ตรวจไม่สำเร็จ) มีไอคอนและข้อความเสมอ บทที่ส่งแล้ววงด้วยดินสอแดง

### อภิธานศัพท์ (R5)
Draft = ฉบับร่าง · Published = เผยแพร่แล้ว · Publish = เผยแพร่ · Unpublish = ยกเลิกเผยแพร่ · Archive(d) = เก็บถาวร(แล้ว) · Official / Public / Private คงอังกฤษ (ผู้ใช้สั่ง R19) · ปุ่มและสถานะใน Lab เป็นอังกฤษ: Start/Stop, Status: Running/Stopped (Stopped สีกลาง), Open all/Close all, All Nodes (ผู้ใช้สั่ง R19) · เมนูหลักคงภาษาอังกฤษ · หัวข้อหน้า (h1) ใช้ชื่อเดียวกับเมนู · ใน Lab ชื่อโหนดและหัวหมวดโหนดเป็นอังกฤษ (ผู้ใช้สั่ง 20 ธ.ค.)

## Do's and Don'ts

### Do:
- **Do** ใช้ token (`var(--ink)`, `var(--on-action)`, `var(--lab-on-action)`) แทนค่าสีตายตัว
- **Do** ให้ทุกสถานะมีไอคอนหรือข้อความ ไม่ใช้สีอย่างเดียว
- **Do** รัน `design_shots.py --audit` หลังแก้สีหรือ layout
- **Do** ใช้ตัวเลข tabular ในตาราง คะแนน และเวลา

### Don't:
- **Don't** ใส่ letter-spacing หรือ Martian Mono ให้ข้อความไทย
- **Don't** ใช้ `text-white` หรือ `color: #fff` บนปุ่มหลัก ในธีมมืดปุ่มเป็นสีอ่อน
- **Don't** ใส่ลายฟิล์มทุกการ์ด ใช้เฉพาะ shell, ความคืบหน้า, การ์ดคอร์ส/Template และผลภาพ
- **Don't** ใช้สีแดงดินสอกับข้อผิดพลาด
- **Don't** โหลดฟอนต์หรือ asset จาก CDN
