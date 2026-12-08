// ถามหลังกด "เก็บเฉลย": บทที่มี Lab ถามก่อนเก็บ แล้วเก็บ Template และตั้งเป็นเฉลยต่อกัน (Q137)
// บทที่ยังไม่มี Lab เก็บ Template แล้ว จึงถามว่าจะใช้เป็นเฉลยเลยไหม (T3b-2, plan ข้อ 33)
// /lab อยู่นอก Layout ของแพลตฟอร์ม เหมือน SaveTemplateDialog จึงห่อด้วย .viper-platform เองเพื่อให้ Modal มีสไตล์
import { useState } from 'react';
import { CircleCheck } from 'lucide-react';

import { useAsLessonAnswer } from '../lib/learningApi';
import { usePlatformTheme } from './theme';
import { Button, Modal } from './ui';

export default function AnswerConfirmDialog({
  lessonId,
  save,
  currentVersion,
  inUseVersion,
  submissionCount,
  onClose,
  onUsed,
}: {
  lessonId: string;
  save: () => Promise<string | null>; // คืน id ของ Template ; null = เก็บไม่ได้ ผู้เรียกแจ้งเหตุและปิดเอง
  currentVersion: number | null; // null = บทยังไม่มี Lab (Template เก็บแล้ว)
  inUseVersion: number | null;
  submissionCount: number;
  onClose: (error: string) => void;
  onUsed: (version: number) => void;
}) {
  const hasLab = currentVersion !== null;
  const [theme] = usePlatformTheme();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const confirmUse = async () => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const templateId = await save();
      if (templateId === null) return;
      // ไม่ใช่ hook: ชื่อฟังก์ชัน API ขึ้นต้นด้วย "use" ตามสเปก ไม่เกี่ยวกับ React Hook
      // eslint-disable-next-line react-hooks/rules-of-hooks
      onUsed((await useAsLessonAnswer(lessonId, templateId)).version);
    } catch (err) {
      const reason = err instanceof Error ? err.message : 'ใช้เป็นเฉลยไม่สำเร็จ';
      setError(hasLab ? `บันทึก Template แล้ว แต่ยังไม่ได้ตั้งเป็นเฉลย: ${reason}` : reason);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="viper-platform" data-theme={theme}>
      <Modal title={hasLab ? 'เก็บและใช้เป็นเฉลยของบทนี้?' : 'ใช้เป็นเฉลยของบทนี้เลยไหม?'} onClose={() => onClose(error)}>
        <div className="modal-body">
          {hasLab ? (
            <>
              <p>ถ้าเฉลยหรือเกณฑ์เปลี่ยน จะเป็น version {currentVersion + 1} งานที่ส่งแล้วยังคงคะแนนเดิม</p>
              <p className="muted small">เกณฑ์การตรวจจะปรับตามเฉลย เกณฑ์ที่ใช้กับเฉลยนี้ไม่ได้จะถูกเอาออก</p>
            </>
          ) : (
            <p>
              <CircleCheck size={16} aria-hidden="true" style={{ display: 'inline', marginRight: 6 }} />
              เก็บเฉลยแล้ว
            </p>
          )}
          {inUseVersion != null && (
            <p className="muted small">
              เฉลยจะเปลี่ยนเป็น version {inUseVersion + 1} งานที่ส่งแล้ว {submissionCount} งานยังคงคะแนนเดิม
            </p>
          )}
          {error && (
            <p className="auth-error" role="alert">
              {error}
            </p>
          )}
        </div>
        <div className="modal-actions">
          <Button kind="secondary" type="button" onClick={() => onClose(error)} disabled={busy}>
            {hasLab ? 'ยกเลิก' : 'ยังไม่ใช้'}
          </Button>
          <Button type="button" onClick={() => void confirmUse()} disabled={busy} autoFocus>
            {busy ? 'กำลังใช้…' : hasLab ? 'เก็บและใช้เลย' : 'ใช้เลย'}
          </Button>
        </div>
      </Modal>
    </div>
  );
}
