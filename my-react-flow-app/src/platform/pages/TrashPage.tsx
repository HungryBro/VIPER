// ถังขยะ (T12): คอร์ส บท และ Lab ที่ลบ ผ่าน /api/admin/trash ฝั่ง server ตรวจสิทธิ์ admin ซ้ำทุกครั้ง
import { useCallback, useEffect, useState } from 'react';
import { Clock3, ShieldAlert, Trash2 } from 'lucide-react';

import { useAuth } from '../../auth/AuthContext';
import { listTrash, restoreTrashItem, type TrashItem, type TrashKind } from '../../lib/adminApi';
import { isAdmin } from '../permissions';
import { useToast } from '../toast';
import { TRASH_CHANGED } from '../trashEvents';
import { Badge, Button, Empty, Modal, time } from '../ui';

const KIND_LABELS: Record<TrashKind, string> = { course: 'คอร์ส', lesson: 'บท', lab: 'Lab' };

function TrashTable() {
  const notify = useToast();
  const [items, setItems] = useState<TrashItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<TrashItem | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      setItems(await listTrash());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'โหลดถังขยะไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const restore = async (item: TrashItem) => {
    setBusy(true);
    try {
      await restoreTrashItem(item.kind, item.id);
      notify(`กู้คืน${KIND_LABELS[item.kind]} "${item.name}" แล้ว`);
      window.dispatchEvent(new Event(TRASH_CHANGED));
    } catch (err) {
      notify(err instanceof Error ? err.message : 'กู้คืนไม่สำเร็จ');
    } finally {
      await load();
      setBusy(false);
    }
  };

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <h1>ถังขยะ</h1>
          <p>คอร์ส บท และ Lab ที่ลบไป กู้คืนได้จนกว่าจะถูกลบถาวร</p>
        </div>
        <Badge>{items.length} รายการ</Badge>
      </div>
      {error ? (
        <section className="panel">
          <Empty
            icon={ShieldAlert}
            title="โหลดถังขยะไม่สำเร็จ"
            action={<Button kind="secondary" onClick={() => void load()}>ลองอีกครั้ง</Button>}
          >
            {error}
          </Empty>
        </section>
      ) : loading ? (
        <section className="panel" role="status" aria-busy="true">
          <Empty icon={Clock3} title="กำลังโหลดถังขยะ">กรุณารอสักครู่</Empty>
        </section>
      ) : !items.length ? (
        <section className="panel">
          <Empty icon={Trash2} title="ถังขยะว่าง">ยังไม่มีรายการที่ถูกลบ</Empty>
        </section>
      ) : (
        <section className="panel table-scroll">
          <table>
            <thead>
              <tr>
                <th>ชนิด</th>
                <th>ชื่อ</th>
                <th>ผู้ลบ</th>
                <th>เหตุผล</th>
                <th>วันที่ลบ</th>
                <th>เวลาที่เหลือ</th>
                <th>การจัดการ</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={`${item.kind}-${item.id}`} data-trash={`${item.kind}-${item.id}`}>
                  <td><Badge tone="blue">{KIND_LABELS[item.kind]}</Badge></td>
                  <td>
                    <strong>{item.name}</strong>
                    <small>{item.context}</small>
                  </td>
                  <td>{item.deleted_by ?? 'ไม่ทราบ'}</td>
                  <td>{item.reason ?? (item.deleted_by ? '–' : 'ไม่ทราบ')}</td>
                  <td>{time(item.deleted_at)}</td>
                  <td>
                    <Badge tone={item.days_left <= 3 ? 'amber' : 'neutral'}>เหลืออีก {item.days_left} วัน</Badge>
                  </td>
                  <td>
                    <Button kind="secondary" disabled={busy} onClick={() => setConfirm(item)}>
                      กู้คืน
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      {confirm && (
        <Modal title={`กู้คืน${KIND_LABELS[confirm.kind]} "${confirm.name}"?`} onClose={() => setConfirm(null)}>
          <div className="modal-body">
            <p>
              {confirm.kind === 'course'
                ? 'คอร์สจะกลับมาพร้อมบท Lab และงานของผู้เรียนที่ถูกลบไปพร้อมกัน'
                : confirm.kind === 'lesson'
                  ? 'บทจะกลับไปอยู่ท้ายสุดของคอร์ส'
                  : 'Lab จะกลับไปอยู่ในบทเดิมพร้อมงานที่ส่งไว้'}
            </p>
          </div>
          <div className="modal-actions">
            <Button kind="secondary" onClick={() => setConfirm(null)}>
              ยกเลิก
            </Button>
            <Button
              onClick={() => {
                const item = confirm;
                setConfirm(null);
                void restore(item);
              }}
            >
              ยืนยัน
            </Button>
          </div>
        </Modal>
      )}
    </div>
  );
}

export default function TrashPage() {
  const { user } = useAuth();
  // ผู้ใช้ธรรมดาไม่เรียก API admin เลย (server ปฏิเสธอยู่แล้ว หน้านี้แค่แจ้งสถานะ)
  if (!user || !isAdmin(user)) {
    return (
      <div className="page">
        <Empty icon={ShieldAlert} title="สำหรับผู้ดูแลเท่านั้น">
          หน้านี้กู้คืนของที่ถูกลบ ต้องใช้บัญชีผู้ดูแลระบบ
        </Empty>
      </div>
    );
  }
  return <TrashTable />;
}
