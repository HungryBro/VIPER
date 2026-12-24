// ส่วน "ตั้งค่าระบบ" ของ AdminDashboard (T11) ผ่าน GET/PATCH /api/admin/settings ช่วงค่าตรงกับ server/platform_settings.py
import { useState, type FormEvent } from 'react';

import { getPlatformSettings, updatePlatformSettings, type PlatformSettings } from '../lib/adminApi';
import { useToast } from './toast';
import { errorText, useLoaded } from './useLoaded';
import { Button } from './ui';

type Field = { name: keyof PlatformSettings; label: string; min: number; max: number; note: string };

// 4 หมวด (Q266, แยกค่าการตรวจงานออกจากทั่วไปตาม feedback ที่ปรึกษา 24 ธ.ค.) ช่วงค่าตรงกับ server/platform_settings.py ทุกค่ามีผลทันทีหลังบันทึก (Q265)
const GROUPS: { title: string; description: string; fields: Field[] }[] = [
  {
    title: 'ทั่วไป',
    description: 'การเก็บและลบข้อมูลของระบบ',
    fields: [
      { name: 'trash_retention_days', label: 'เก็บของในถังขยะ (วัน)', min: 7, max: 30, note: 'ของที่ถูกลบอยู่ในถังขยะได้กี่วันก่อนถูกลบถาวร ใช้เมื่อเปิดการลบอัตโนมัติ' },
    ],
  },
  {
    title: 'การตรวจงาน',
    description: 'เวลาและจำนวนงานที่ระบบตรวจให้ผู้เรียน',
    fields: [
      { name: 'grading_timeout_minutes', label: 'เวลาตรวจสูงสุด (นาที)', min: 1, max: 30, note: 'ถ้าตรวจงานนานเกินนี้จะหยุดตรวจ ใช้กับ Lab ที่ผู้สอนไม่ได้ตั้งเวลาเอง' },
      { name: 'grading_concurrency', label: 'จำนวนงานที่ตรวจพร้อมกัน', min: 1, max: 8, note: 'จำนวนงานส่งที่ตรวจได้ในเวลาเดียวกัน งานที่เกินจะรอคิว' },
      { name: 'reference_concurrency', label: 'จำนวนเฉลยที่รันพร้อมกัน', min: 1, max: 4, note: 'จำนวนเฉลยที่ระบบรันได้ในเวลาเดียวกัน งานที่เกินจะรอคิว' },
    ],
  },
  {
    title: 'การเทรนและรันโมเดล',
    description: 'เพดานของการเทรน YOLO ใน Lab',
    fields: [
      { name: 'yolo_train_concurrency', label: 'จำนวนงานเทรน YOLO พร้อมกัน', min: 1, max: 4, note: 'จำนวนการเทรนที่รันได้ในเวลาเดียวกัน งานที่เกินจะรอคิว · ถ้าตั้งมากกว่า 1 ผลเทรนอาจไม่เหมือนเดิมทุกครั้ง' },
      { name: 'train_epochs_max', label: 'Epochs สูงสุดของการเทรนใน Lab', min: 1, max: 1000, note: 'จำนวนรอบเทรนมากที่สุดที่ตั้งได้ ถ้าผู้สอนตั้งเพดานในบทไว้ต่ำกว่า จะใช้ค่าของผู้สอน' },
      { name: 'train_image_size_max', label: 'Image size สูงสุดของการเทรนใน Lab', min: 32, max: 2560, note: 'ขนาดภาพ (พิกเซล) มากที่สุดที่ใช้เทรนได้ ค่ายิ่งมากยิ่งใช้หน่วยความจำและเวลามาก' },
      { name: 'train_batch_max', label: 'Batch สูงสุดของการเทรนใน Lab', min: 1, max: 512, note: 'จำนวนภาพต่อรอบมากที่สุดที่ใช้เทรนได้ ค่ายิ่งมากยิ่งใช้หน่วยความจำมาก' },
    ],
  },
  {
    title: 'การอัปโหลดไฟล์',
    description: 'ขนาดสูงสุดต่อไฟล์',
    fields: [
      { name: 'upload_file_mb', label: 'ไฟล์ทั่วไปต่อไฟล์ (MB)', min: 1, max: 1024, note: 'ขนาดสูงสุดของภาพและไฟล์ model ที่อัปโหลดใน Lab' },
      { name: 'lesson_file_mb', label: 'ไฟล์ของบท (MB)', min: 1, max: 1024, note: 'ขนาดสูงสุดของไฟล์ประกอบบท เช่น ภาพ PDF docx pptx' },
      { name: 'lesson_dataset_mb', label: 'Dataset zip ของบท (MB)', min: 1, max: 1024, note: 'ขนาดสูงสุดของไฟล์ zip ชุดข้อมูลที่ผู้สอนอัปโหลดในบท' },
      { name: 'template_cover_mb', label: 'ภาพปก Template (MB)', min: 1, max: 1024, note: 'ขนาดสูงสุดของภาพปก Template (JPG PNG WEBP)' },
    ],
  },
];
const FIELDS = GROUPS.flatMap((group) => group.fields);

export function PlatformSettingsForm() {
  const { data, error } = useLoaded(getPlatformSettings, 'โหลดการตั้งค่าระบบไม่สำเร็จ');
  // เก็บเฉพาะช่องที่พิมพ์แก้ ช่องอื่นแสดงค่าจาก server
  const [edits, setEdits] = useState<Partial<Record<keyof PlatformSettings, string>>>({});
  const [saved, setSaved] = useState<PlatformSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const notify = useToast();
  const current = saved ?? data;

  const save = async (event: FormEvent) => {
    event.preventDefault(); // ช่วงค่าตรวจด้วย min/max ของ input ก่อนถึงตรงนี้
    if (!current) return;
    const update = { ...current };
    FIELDS.forEach(({ name }) => {
      if (edits[name] !== undefined) update[name] = Number(edits[name]);
    });
    setSaving(true);
    setSaveError(null);
    try {
      setSaved(await updatePlatformSettings(update));
      setEdits({});
      notify('บันทึกการตั้งค่าระบบแล้ว');
    } catch (failure) {
      setSaveError(errorText(failure, 'บันทึกการตั้งค่าไม่สำเร็จ'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="panel admin-settings" onSubmit={save}>
      <h2>ตั้งค่าระบบ</h2>
      {GROUPS.map(({ title, description, fields }) => (
        <fieldset key={title} className="admin-settings-group">
          <legend>{title}</legend>
          <p className="muted small">{description}</p>
          <div className="admin-settings-fields">
            {fields.map(({ name, label, min, max, note }) => (
              <label key={name} className="field">
                {label}
                <input
                  type="number"
                  name={name}
                  min={min}
                  max={max}
                  step={1}
                  required
                  disabled={!current}
                  value={edits[name] ?? current?.[name] ?? ''}
                  onChange={(event) => setEdits({ ...edits, [name]: event.target.value })}
                />
                <small>
                  {min}–{max} · {note}
                </small>
              </label>
            ))}
          </div>
        </fieldset>
      ))}
      {(error || saveError) && (
        <p className="muted small" role="alert">
          {saveError ?? error}
        </p>
      )}
      <Button type="submit" disabled={!current || saving}>
        บันทึก
      </Button>
    </form>
  );
}
