// ถาม "ใช้เป็นเฉลยของบทนี้เลยไหม?" หลังกด "เก็บเฉลย" สำเร็จ (T3b-2, plan ข้อ 33)
// /lab อยู่นอก Layout ของแพลตฟอร์ม เหมือน SaveTemplateDialog จึงห่อด้วย .viper-platform เองเพื่อให้ Modal มีสไตล์
import { useState } from 'react';
import { CircleCheck } from 'lucide-react';

import { useAsLessonAnswer } from '../lib/learningApi';
import { usePlatformTheme } from './theme';
import { Button, Modal } from './ui';

export default function AnswerConfirmDialog({
  lessonId,
  templateId,
  inUseVersion,
  submissionCount,
  onClose,
  onUsed,
}: {
  lessonId: string;
  templateId: string;
  inUseVersion: number | null;
  submissionCount: number;
  onClose: () => void;
  onUsed: () => void;
}) {
  const [theme] = usePlatformTheme();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const confirmUse = async () => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      // ไม่ใช่ hook: ชื่อฟังก์ชัน API ขึ้นต้นด้วย "use" ตามสเปก ไม่เกี่ยวกับ React Hook
      // eslint-disable-next-line react-hooks/rules-of-hooks
      await useAsLessonAnswer(lessonId, templateId);
      onUsed();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'ใช้เป็นเฉลยไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="viper-platform" data-theme={theme}>
      <Modal title="ใช้เป็นเฉลยของบทนี้เลยไหม?" onClose={onClose}>
        <div className="modal-body">
          <p>
            <CircleCheck size={16} aria-hidden="true" style={{ display: 'inline', marginRight: 6 }} />
            เก็บเฉลยแล้ว
          </p>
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
          <Button kind="secondary" type="button" onClick={onClose} disabled={busy}>
            ยังไม่ใช้
          </Button>
          <Button type="button" onClick={() => void confirmUse()} disabled={busy} autoFocus>
            {busy ? 'กำลังใช้…' : 'ใช้เลย'}
          </Button>
        </div>
      </Modal>
    </div>
  );
}
