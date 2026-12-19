// ถังขยะ (T12): กู้คืนหรือลบถาวร (Q244–Q246) คอร์ส บท และ Lab ที่ลบ ผ่าน /api/admin/trash ฝั่ง server ตรวจสิทธิ์ admin ซ้ำทุกครั้ง
import { useCallback, useEffect, useState } from 'react';
import { Clock3, ShieldAlert, Trash2 } from 'lucide-react';

import { useAuth } from '../../auth/AuthContext';
import {
  listTrash,
  previewTrashPurge,
  purgeTrashItems,
  restoreTrashItem,
  type TrashCounts,
  type TrashItem,
  type TrashKind,
  type TrashPreview,
} from '../../lib/adminApi';
import { isAdmin } from '../permissions';
import { useToast } from '../toast';
import { TRASH_CHANGED } from '../trashEvents';
import { Badge, Button, Empty, Modal, time } from '../ui';
import { useStackedTable } from '../useStackedTable';

const KIND_LABELS: Record<TrashKind, string> = { course: 'คอร์ส', lesson: 'บท', lab: 'Lab' };
const PICK_LIMIT = 200; // ตรงกับ TRASH_PICK_LIMIT ของ server
const COUNT_LABELS: [keyof TrashCounts, string][] = [
  ['courses', 'คอร์ส'],
  ['lessons', 'บท'],
  ['labs', 'Lab'],
  ['files', 'ไฟล์'],
  ['submissions', 'งานที่ส่ง'],
  ['enrollments', 'ผู้ลงทะเบียน'],
];

const keyOf = (item: { kind: TrashKind; id: number }) => `${item.kind}-${item.id}`;

const countText = (counts: TrashCounts) =>
  COUNT_LABELS.filter(([key]) => counts[key] > 0)
    .map(([key, label]) => `${label} ${counts[key]}`)
    .join(' · ');

/** กล่องยืนยันการลบถาวร: ขอสรุปจาก server ก่อน จึงกดยืนยันได้เมื่อเห็นสิ่งที่จะหายแล้ว */
function PurgeDialog({ items, onClose, onConfirm }: { items: TrashItem[]; onClose: () => void; onConfirm: () => void }) {
  const [preview, setPreview] = useState<TrashPreview | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    previewTrashPurge(items)
      .then(setPreview)
      .catch((err) => setError(err instanceof Error ? err.message : 'โหลดรายละเอียดไม่สำเร็จ'));
  }, [items]);

  const one = items.length === 1 ? items[0] : null;
  return (
    <Modal
      title={one ? `ลบ${KIND_LABELS[one.kind]} "${one.name}" ถาวร?` : `ลบ ${items.length} รายการถาวร?`}
      onClose={onClose}
      wide
    >
      <div className="modal-body">
        <p><strong>ลบแล้วกู้คืนไม่ได้</strong></p>
        {error ? (
          <p role="alert">{error}</p>
        ) : !preview ? (
          <p role="status">กำลังตรวจว่ามีอะไรจะหายไปด้วย…</p>
        ) : (
          <>
            <ul className="trash-preview">
              {preview.items.map((item) => (
                <li key={keyOf(item)}>
                  <strong>{KIND_LABELS[item.kind]} "{item.name}"</strong>
                  <small>{item.context}</small>
                  <small>
                    {item.included_in
                      ? `รวมอยู่ใน${item.included_in} ที่เลือกแล้ว นับครั้งเดียว`
                      : countText(item.counts)
                        ? `หายไปด้วย: ${countText(item.counts)}`
                        : 'ไม่มีของอื่นหายไปด้วย'}
                  </small>
                </li>
              ))}
            </ul>
            {!one && <p>รวมที่จะลบ: {countText(preview.total)}</p>}
          </>
        )}
      </div>
      <div className="modal-actions">
        <Button kind="secondary" onClick={onClose}>
          ยกเลิก
        </Button>
        <Button kind="secondary" className="danger" disabled={!preview} onClick={onConfirm}>
          ลบถาวร
        </Button>
      </div>
    </Modal>
  );
}

function TrashTable() {
  const stackRef = useStackedTable();
  const notify = useToast();
  const [items, setItems] = useState<TrashItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<TrashItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [purging, setPurging] = useState<TrashItem[] | null>(null);
  const picked = items.filter((item) => selected.has(keyOf(item)));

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

  const change = async (action: () => Promise<void>, done: string, failed: string) => {
    setBusy(true);
    try {
      await action();
      notify(done);
      window.dispatchEvent(new Event(TRASH_CHANGED));
    } catch (err) {
      notify(err instanceof Error ? err.message : failed);
    } finally {
      setSelected(new Set());
      await load();
      setBusy(false);
    }
  };

  const restore = (item: TrashItem) =>
    change(
      () => restoreTrashItem(item.kind, item.id),
      `กู้คืน${KIND_LABELS[item.kind]} "${item.name}" แล้ว`,
      'กู้คืนไม่สำเร็จ',
    );

  const purge = (targets: TrashItem[]) =>
    change(() => purgeTrashItems(targets), `ลบถาวร ${targets.length} รายการแล้ว`, 'ลบถาวรไม่สำเร็จ');

  const toggle = (key: string) => {
    const next = new Set(selected);
    if (!next.delete(key)) next.add(key);
    setSelected(next);
  };

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <h1>Bin</h1>
          <p>คอร์ส บท และ Lab ที่ลบไป กู้คืนได้จนกว่าจะถูกลบถาวร</p>
        </div>
        <div className="trash-actions">
          <Badge>{items.length} รายการ</Badge>
          {items.length > 0 && (
            <Button
              kind="secondary"
              className="danger"
              disabled={busy || !picked.length || picked.length > PICK_LIMIT}
              onClick={() => setPurging(picked)}
            >
              ลบถาวรที่เลือก ({picked.length})
            </Button>
          )}
          {picked.length > PICK_LIMIT && <small>เลือกได้ครั้งละไม่เกิน {PICK_LIMIT} รายการ</small>}
        </div>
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
          <table ref={stackRef} className="stack-table">
            <thead>
              <tr>
                <th>
                  <input
                    type="checkbox"
                    aria-label="เลือกทั้งหน้า"
                    checked={picked.length === items.length}
                    onChange={() => setSelected(new Set(picked.length === items.length ? [] : items.map(keyOf)))}
                  />
                </th>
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
                <tr key={keyOf(item)} data-trash={keyOf(item)}>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`เลือก${KIND_LABELS[item.kind]} "${item.name}"`}
                      checked={selected.has(keyOf(item))}
                      onChange={() => toggle(keyOf(item))}
                    />
                  </td>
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
                    <div className="trash-actions">
                      <Button kind="secondary" disabled={busy} onClick={() => setConfirm(item)}>
                        กู้คืน
                      </Button>
                      <Button kind="secondary" className="danger" disabled={busy} onClick={() => setPurging([item])}>
                        ลบถาวร
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      {purging && (
        <PurgeDialog
          items={purging}
          onClose={() => setPurging(null)}
          onConfirm={() => {
            const targets = purging;
            setPurging(null);
            void purge(targets);
          }}
        />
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
          หน้านี้กู้คืนและลบถาวรของที่ถูกลบ ต้องใช้บัญชีผู้ดูแลระบบ
        </Empty>
      </div>
    );
  }
  return <TrashTable />;
}
