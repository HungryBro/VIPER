// ผลรันเฉลยในหน้าออกแบบ Lab (T8): สถานะการรัน และปุ่มเก็บภาพ/model เป็นไฟล์ของบท
import { useState } from 'react';
import { AlertTriangle, LoaderCircle } from 'lucide-react';

import { keepReferenceFile } from '../lib/learningApi';
import type { LessonActivityDetail, ReferenceOutputName } from './types';
import { Button } from './ui';
import { errorText } from './useLoaded';
import { useToast } from './toast';

const OUTPUT_LABEL: Record<ReferenceOutputName, string> = { image: 'ภาพ', mask: ' mask', model: ' model' };

type Props = {
  lessonId: string;
  activity: Pick<LessonActivityDetail, 'referenceStatus' | 'referenceError' | 'referenceOutputs'>;
};

export default function ReferencePanel({ lessonId, activity }: Props) {
  const notify = useToast();
  const [keeping, setKeeping] = useState(false);
  const { referenceStatus: status, referenceError: error, referenceOutputs: outputs } = activity;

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
      {(status === 'pending' || status === 'running') && (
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
      {status === 'done' && outputs.length === 0 && <p className="muted small">รันเฉลยแล้ว ไม่มีภาพหรือ model ให้เก็บ</p>}
      {status === 'done' && outputs.length > 0 && (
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
    </section>
  );
}
