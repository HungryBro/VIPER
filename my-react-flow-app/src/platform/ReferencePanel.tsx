// ผลรันเฉลยในหน้าออกแบบ Lab (T8): สถานะการรัน และปุ่มเก็บภาพ/model เป็นไฟล์ของบท (ปิดด้วย SHOW_KEEP_REFERENCE_FILES)
import { useState } from 'react';
import { AlertTriangle, LoaderCircle } from 'lucide-react';

import { keepReferenceFile, runReference } from '../lib/learningApi';
import type { LessonActivityDetail, ReferenceOutputName } from './types';
import { Button, Modal } from './ui';
import { errorText } from './useLoaded';
import { useToast } from './toast';

const OUTPUT_LABEL: Record<ReferenceOutputName, string> = { image: 'ภาพ', mask: ' mask', model: ' model' };

// Q127: ภาพ input ของเฉลยเป็นไฟล์ของบทอยู่แล้ว ปุ่มเก็บผลลัพธ์ทำให้เข้าใจว่าซ้ำ จึงปิดไว้ (endpoint ยังอยู่)
const SHOW_KEEP_REFERENCE_FILES: boolean = false;

type Props = {
  lessonId: string;
  activity: Pick<LessonActivityDetail, 'referenceIdle' | 'referenceStatus' | 'referenceError' | 'referenceOutputs'>;
  onRan: (latest: LessonActivityDetail) => void;
};

export default function ReferencePanel({ lessonId, activity, onRan }: Props) {
  const notify = useToast();
  const [keeping, setKeeping] = useState(false);
  const [starting, setStarting] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const { referenceIdle: idle, referenceStatus: status, referenceError: error, referenceOutputs: outputs } = activity;

  const run = async (force = false) => {
    setStarting(true);
    try {
      onRan(await runReference(lessonId, { force }));
    } catch (failure) {
      notify(errorText(failure, 'รันเฉลยไม่สำเร็จ'));
    } finally {
      setStarting(false);
    }
  };

  const keep = async (nodeId: string, output: ReferenceOutputName) => {
    setKeeping(true);
    try {
      await keepReferenceFile(lessonId, nodeId, output);
      notify('เก็บเป็นไฟล์ของบทแล้ว');
    } catch (failure) {
      notify(errorText(failure, 'เก็บเป็นไฟล์ของบทไม่สำเร็จ'));
    } finally {
      setKeeping(false);
    }
  };

  return (
    <section className="panel">
      <h2>ผลของเฉลย</h2>
      {idle && (
        <div className="criterion-actions">
          <span className="muted small">ยังไม่ได้รันเฉลย</span>
          <Button kind="secondary" type="button" disabled={starting} onClick={() => void run()}>
            รันเฉลย
          </Button>
        </div>
      )}
      {!idle && (status === 'pending' || status === 'running') && (
        <p className="muted small flex items-center gap-2" role="status">
          <LoaderCircle size={14} className="animate-spin" aria-hidden="true" />
          กำลังรันเฉลย
        </p>
      )}
      {status === 'failed' && (
        <div className="validation-message" role="alert">
          <AlertTriangle size={14} />
          รันเฉลยไม่สำเร็จ: {error}
        </div>
      )}
      {status === 'done' && !SHOW_KEEP_REFERENCE_FILES && <p className="muted small">รันเฉลยแล้ว</p>}
      {SHOW_KEEP_REFERENCE_FILES && status === 'done' && outputs.length === 0 && <p className="muted small">รันเฉลยแล้ว ไม่มีภาพหรือ model ให้เก็บ</p>}
      {SHOW_KEEP_REFERENCE_FILES && status === 'done' && outputs.length > 0 && (
        <>
          <p className="muted small">รันเฉลยแล้ว ไฟล์ที่เก็บเป็นไฟล์ของบท ผู้เรียนของบทนี้เปิดได้</p>
          {outputs.map((item) => (
            <div key={item.nodeId} className="criterion-actions">
              <span>{item.label}</span>
              {item.outputs.map((output) => (
                <Button
                  key={output}
                  kind="secondary"
                  type="button"
                  disabled={keeping}
                  aria-label={`เก็บ${OUTPUT_LABEL[output]}ของ ${item.label} เป็นไฟล์ของบท`}
                  onClick={() => void keep(item.nodeId, output)}
                >
                  เก็บ{OUTPUT_LABEL[output]}เป็นไฟล์ของบท
                </Button>
              ))}
            </div>
          ))}
        </>
      )}
      {(status === 'done' || status === 'failed') && (
        <div className="criterion-actions">
          <Button kind="secondary" type="button" disabled={starting} onClick={() => setConfirming(true)}>
            รันเฉลยใหม่
          </Button>
        </div>
      )}
      {confirming && (
        <Modal title="รันเฉลยใหม่" onClose={() => setConfirming(false)}>
          <div className="modal-body">
            <p>แทนผลเฉลยเดิมด้วยการรันใหม่ งานที่ตรวจแล้วไม่เปลี่ยนจนกว่าจะสั่งตรวจใหม่</p>
            <p className="muted small">ระหว่างรัน ผู้เรียนส่งงานของบทนี้ไม่ได้</p>
          </div>
          <div className="modal-actions">
            <Button kind="secondary" type="button" onClick={() => setConfirming(false)}>
              ยกเลิก
            </Button>
            <Button
              type="button"
              onClick={() => {
                setConfirming(false);
                void run(true);
              }}
            >
              รันใหม่
            </Button>
          </div>
        </Modal>
      )}
    </section>
  );
}
