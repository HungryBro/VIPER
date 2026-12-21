// เลือก Template ลงแท็บเฉลยปัจจุบัน (จุดตรวจ 3 ข้อ 4) ; /lab อยู่นอก Layout จึงห่อ .viper-platform เหมือน LabHelpDialog
import { useEffect, useState } from 'react';
import { listMyTemplates, listOfficialTemplates, loadPlatformTemplate, type TemplateDetail, type TemplateSummary } from '../lib/templateApi';
import { Button, Modal } from './ui';
import { usePlatformTheme } from './theme';
import './styles/index.css';

type Props = {
  /** แทน canvas ด้วย template ; throw เมื่อทำไม่สำเร็จ (canvas เดิมยังอยู่) */
  onPick: (template: TemplateDetail) => Promise<void>;
  onClose: () => void;
};

export default function AnswerTemplatePicker({ onPick, onClose }: Props) {
  const [theme] = usePlatformTheme();
  const [groups, setGroups] = useState<[string, TemplateSummary[]][] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    Promise.all([listOfficialTemplates(), listMyTemplates()])
      .then(([official, mine]) => setGroups([['Template Official', official], ['Template ของฉัน', mine]]))
      .catch((cause) => setError(cause instanceof Error ? cause.message : 'โหลดรายการ Template ไม่สำเร็จ'));
  }, []);

  const pick = async (id: number) => {
    setBusy(true);
    setError('');
    try {
      await onPick(await loadPlatformTemplate(id));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'โหลด Template ไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  // กำลังอัปโหลดอยู่ห้ามปิด: ปิดแล้วผู้สอนจะแก้ canvas ต่อ แล้วถูกแทนทีหลัง
  const close = () => { if (!busy) onClose(); };

  return (
    <div className="viper-platform" data-theme={theme}>
      <Modal title="โหลด Template ลงเฉลย" subtitle="ภาพตัวอย่างของ Template จะถูกเก็บเป็นไฟล์ของบท (ผู้เรียนเห็น)" onClose={close}>
        <div className="modal-body" style={{ maxHeight: '55vh', overflowY: 'auto' }}>
          {error && <p role="alert">{error}</p>}
          {busy && <p role="status">กำลังโหลด Template…</p>}
          {!groups && !error && <p>กำลังโหลดรายการ…</p>}
          {groups?.map(([title, templates]) => (
            <section key={title}>
              <h3>{title}</h3>
              {!templates.length && <p>ยังไม่มี</p>}
              <div style={{ display: 'grid', gap: 6 }}>
                {templates.map((template) => (
                  <Button key={template.id} disabled={busy} onClick={() => void pick(template.id)}>{template.name}</Button>
                ))}
              </div>
            </section>
          ))}
        </div>
        <div className="modal-actions">
          <Button disabled={busy} onClick={close}>ปิด</Button>
        </div>
      </Modal>
    </div>
  );
}
