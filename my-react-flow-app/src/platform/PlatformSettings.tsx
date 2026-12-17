// ส่วน "ตั้งค่าระบบ" ของ AdminDashboard (T11) ผ่าน GET/PATCH /api/admin/settings ช่วงค่าตรงกับ server/platform_settings.py
import { useState, type FormEvent } from 'react';

import { getPlatformSettings, updatePlatformSettings, type PlatformSettings } from '../lib/adminApi';
import { useToast } from './toast';
import { errorText, useLoaded } from './useLoaded';
import { Button } from './ui';

type Field = { name: keyof PlatformSettings; label: string; min: number; max: number; note: string };

// 3 กลุ่ม (Q266) ช่วงค่าตรงกับ server/platform_settings.py ทุกค่ามีผลทันทีหลังบันทึก (Q265)
const GROUPS: { title: string; fields: Field[] }[] = [
  {
    title: 'ทั่วไป',
    fields: [
      { name: 'trash_retention_days', label: 'เก็บของในถังขยะ (วัน)', min: 7, max: 30, note: 'ใช้เมื่อระบบถังขยะเปิด (T12)' },
      { name: 'grading_timeout_minutes', label: 'เวลาตรวจสูงสุด (นาที)', min: 1, max: 30, note: 'ใช้กับ Lab ที่ไม่ได้ตั้งเวลาเอง' },
      { name: 'grading_concurrency', label: 'จำนวนงานที่ตรวจพร้อมกัน', min: 1, max: 8, note: 'มีผลกับงานที่เริ่มตรวจหลังบันทึก' },
    ],
  },
  {
    title: 'การรันและเทรน',
    fields: [
      { name: 'yolo_train_concurrency', label: 'จำนวนงานเทรน YOLO พร้อมกัน', min: 1, max: 4, note: 'งานที่เทรนอยู่ทำต่อจนจบ · มากกว่า 1 ผลเทรนอาจไม่เหมือนเดิมทุกครั้ง (Q105)' },
      { name: 'reference_concurrency', label: 'จำนวนเฉลยที่รันพร้อมกัน', min: 1, max: 4, note: 'งานที่รันอยู่ทำต่อจนจบ' },
      { name: 'train_epochs_max', label: 'Epochs สูงสุดของการเทรนใน Lab', min: 1, max: 1000, note: 'เพดานรายบทที่ผู้สอนตั้งยังใช้ต่างหาก' },
      { name: 'train_image_size_max', label: 'Image size สูงสุดของการเทรนใน Lab', min: 32, max: 2560, note: 'มีผลกับคำขอถัดไป' },
      { name: 'train_batch_max', label: 'Batch สูงสุดของการเทรนใน Lab', min: 1, max: 512, note: 'มีผลกับคำขอถัดไป' },
    ],
  },
  {
    title: 'อัปโหลด',
    fields: [
      { name: 'upload_file_mb', label: 'ไฟล์ทั่วไปต่อไฟล์ (MB)', min: 1, max: 1024, note: 'ภาพและ model ใน Lab มีผลกับคำขอถัดไป' },
      { name: 'lesson_file_mb', label: 'ไฟล์ของบท (MB)', min: 1, max: 1024, note: 'ภาพ PDF docx pptx' },
      { name: 'lesson_dataset_mb', label: 'Dataset zip ของบท (MB)', min: 1, max: 1024, note: 'ไฟล์ zip ที่ผู้สอนอัปโหลด' },
      { name: 'template_cover_mb', label: 'ภาพปก Template (MB)', min: 1, max: 1024, note: 'JPG PNG WEBP' },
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
      {GROUPS.map(({ title, fields }) => (
        <fieldset key={title} className="admin-settings-group">
          <legend>{title}</legend>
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
