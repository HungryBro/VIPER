// หน้า Users (T9) ย้ายจาก AdminUsers ของ mockup v2 ต่อผู้ใช้จริงจาก /api/admin/users
// รวมความสามารถของ AdminUserPanel เดิม: เปลี่ยน role, แบนแบบเลือกระยะเวลา, ยกเลิกแบน
// สิทธิ์ผู้สอน (can_teach) เปิด/ปิดผ่าน modal ยืนยัน (C-10) ฝั่ง server ตรวจสิทธิ์ admin ซ้ำทุกครั้ง
import { useCallback, useEffect, useState } from 'react';
import { Clock3, Search, ShieldAlert, Trash2 } from 'lucide-react';

import { useAuth } from '../../auth/AuthContext';
import {
  banOptions,
  deleteAdminUser,
  listAdminUsers,
  previewUserDeletion,
  updateAdminUser,
  type AdminUser,
  type AdminUserUpdate,
  type UserDeletion,
} from '../../lib/adminApi';
import { isAdmin, roleLabel } from '../permissions';
import { useToast } from '../toast';
import { Badge, Button, Empty, Modal, cx, time } from '../ui';
import { useStackedTable } from '../useStackedTable';

// banMs: ระยะแบน คำนวณ banned_until ตอนกดยืนยัน ไม่ใช่ตอนเปิด modal (เปิดค้างไว้นานแล้วระยะจะไม่สั้นลง)
type Confirm = { title: string; message: string; update: AdminUserUpdate; done: string; user: AdminUser; banMs?: number };

// บัญชีระบบ (provider "system" เช่น VIPER Official ที่เป็นเจ้าของ template Official) แสดงในรายการแต่ล็อกทุกการแก้ไข
// server ปฏิเสธ (403) ซ้ำอยู่แล้ว
const isSystemAccount = (user: AdminUser): boolean => user.provider === 'system';

const joinedOn = (value: string): string =>
  new Date(value).toLocaleDateString('th-TH', { timeZone: 'Asia/Bangkok', day: 'numeric', month: 'short', year: 'numeric' });

const COUNT_LABELS: [keyof UserDeletion['counts'], string][] = [
  ['submissions', 'งานที่ส่ง'],
  ['templates', 'Template'],
  ['comments', 'ความคิดเห็น'],
  ['enrollments', 'การลงทะเบียน'],
  ['drafts', 'งานที่ทำค้าง'],
];

/** กล่องยืนยันลบบัญชี (Q293): ถาม server ก่อนว่าลบได้ไหมและอะไรจะหาย จึงกดยืนยันได้ */
function DeleteUserDialog({ user, onClose, onDeleted }: { user: AdminUser; onClose: () => void; onDeleted: () => void }) {
  const [found, setFound] = useState<UserDeletion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    previewUserDeletion(user.id)
      .then(setFound)
      .catch((err) => setError(err instanceof Error ? err.message : 'โหลดรายละเอียดไม่สำเร็จ'));
  }, [user.id]);

  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await deleteAdminUser(user.id);
      onDeleted();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'ลบบัญชีไม่สำเร็จ');
      setBusy(false);
    }
  };

  const lost = found ? COUNT_LABELS.filter(([key]) => found.counts[key] > 0) : [];
  return (
    <Modal title={`ลบบัญชี ${user.display_name} ถาวร?`} subtitle={user.email} onClose={onClose}>
      <div className="modal-body">
        {error && (
          <p className="auth-error" role="alert">
            {error}
          </p>
        )}
        {!found ? (
          !error && <p role="status">กำลังตรวจสิ่งที่ผูกกับบัญชีนี้</p>
        ) : found.blockers.length > 0 ? (
          <>
            <p><strong>ยังลบบัญชีนี้ไม่ได้</strong></p>
            <ul className="delete-user-list">
              {found.blockers.map((reason) => <li key={reason}>{reason}</li>)}
            </ul>
          </>
        ) : (
          <>
            <p><strong>ลบแล้วกู้คืนไม่ได้</strong></p>
            <p>{lost.length ? 'สิ่งที่จะหายไปด้วย:' : 'บัญชีนี้ไม่มีงานหรือ Template ในระบบ'}</p>
            {lost.length > 0 && (
              <ul className="delete-user-list">
                {lost.map(([key, label]) => <li key={key}>{label} {found.counts[key]}</li>)}
              </ul>
            )}
            <p className="muted small">เจ้าของบัญชีกลับเข้ามาสร้างบัญชีใหม่ได้ ถ้าไม่ต้องการให้เข้า ให้แบนแทน</p>
          </>
        )}
      </div>
      <div className="modal-actions">
        <Button kind="secondary" onClick={onClose}>
          {found?.blockers.length ? 'ปิด' : 'ยกเลิก'}
        </Button>
        {found?.blockers.length === 0 && (
          <Button kind="danger" disabled={busy} onClick={() => void remove()}>
            ลบถาวร
          </Button>
        )}
      </div>
    </Modal>
  );
}

function UsersTable({ currentUserId }: { currentUserId: number }) {
  const stackRef = useStackedTable();
  const notify = useToast();
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [updatingId, setUpdatingId] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [deleting, setDeleting] = useState<AdminUser | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setUsers(await listAdminUsers());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'โหลดรายชื่อผู้ใช้ไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const apply = async (user: AdminUser, update: AdminUserUpdate, done: string) => {
    setUpdatingId(user.id);
    try {
      const updated = await updateAdminUser(user.id, update);
      setUsers((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      notify(done);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'อัปเดตผู้ใช้ไม่สำเร็จ');
    } finally {
      setUpdatingId(null);
    }
  };

  const askTeach = (user: AdminUser) =>
    setConfirm({
      user,
      title: `${user.can_teach ? 'ปิด' : 'เปิด'}สิทธิ์ผู้สอนของ ${user.display_name}?`,
      message: user.can_teach
        ? 'บัญชีนี้จะสร้างคอร์สและตรวจงานไม่ได้อีก คอร์สที่มีอยู่จะยังอยู่ในระบบ'
        : 'บัญชีนี้จะสร้างคอร์ส ออกแบบ Lab และตรวจงานของผู้เรียนในคอร์สตัวเองได้',
      update: { can_teach: !user.can_teach },
      done: 'อัปเดตสิทธิ์ผู้สอนและบันทึก Platform Log แล้ว',
    });

  const askBan = (user: AdminUser, label: string, durationMs: number) =>
    setConfirm({
      user,
      title: `แบน ${user.display_name} (${label})?`,
      message: 'บัญชีนี้จะเข้าใช้งานไม่ได้จนกว่าจะครบกำหนด หรือจนกว่าผู้ดูแลจะยกเลิกแบน',
      update: { status: 'banned' },
      banMs: durationMs,
      done: 'แบนผู้ใช้แล้ว',
    });

  const needle = query.trim().toLowerCase();
  const shown = users.filter((account) =>
    `${account.display_name} ${account.email} ${roleLabel(account)}`.toLowerCase().includes(needle),
  );

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <h1>Users</h1>
          <p>จัดการบัญชี สิทธิ์ผู้สอน และสถานะของผู้ใช้</p>
        </div>
        <Badge>{users.length} ผู้ใช้</Badge>
      </div>
      <label className="search-field users-search">
        <Search size={17} />
        <input
          aria-label="ค้นหาผู้ใช้"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="ค้นหาชื่อ อีเมล หรือบทบาท"
        />
      </label>
      {error ? (
        <section className="panel">
          <Empty
            icon={ShieldAlert}
            title="โหลดรายชื่อผู้ใช้ไม่สำเร็จ"
            action={<Button kind="secondary" onClick={() => void load()}>ลองอีกครั้ง</Button>}
          >
            {error}
          </Empty>
        </section>
      ) : loading ? (
        <section className="panel" role="status" aria-busy="true">
          <Empty icon={Clock3} title="กำลังโหลดผู้ใช้">กรุณารอสักครู่</Empty>
        </section>
      ) : (
        <section className="panel table-scroll">
          <table ref={stackRef} className="stack-table">
            <thead>
              <tr>
                <th>ผู้ใช้</th>
                <th>บทบาท</th>
                <th>สิทธิ์ผู้สอน</th>
                <th>เข้าใช้งานล่าสุด</th>
                <th>สถานะ</th>
                <th>การจัดการ</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((account) => {
                const isSelf = account.id === currentUserId;
                const system = isSystemAccount(account);
                // locked: แก้บัญชีนี้ไม่ได้ (ตัวเอง หรือบัญชีระบบ)
                const locked = isSelf || system;
                const busy = account.id === updatingId;
                const banned = account.status === 'banned';
                return (
                  <tr key={account.id} data-user-id={account.id}>
                    <td>
                      <strong>
                        {account.display_name}
                        {isSelf ? ' (คุณ)' : ''}
                      </strong>
                      {system && <Badge tone="amber">บัญชีระบบ</Badge>}
                      <small>{account.email}</small>
                    </td>
                    <td>
                      <select
                        value={account.role}
                        disabled={locked || busy}
                        aria-label={`บทบาทของ ${account.email}`}
                        onChange={(event) =>
                          void apply(account, { role: event.target.value as 'admin' | 'user' }, 'อัปเดตบทบาทและบันทึก Platform Log แล้ว')
                        }
                      >
                        <option value="user">ผู้ใช้</option>
                        <option value="admin">ผู้ดูแล</option>
                      </select>
                      {/* redesign R15b: บทบาทแสดงครั้งเดียว (เดิมมีป้าย roleLabel ซ้ำใต้ช่องเลือก) สิทธิ์ผู้สอนอยู่ในคอลัมน์ถัดไป */}
                    </td>
                    <td>
                      <div className="comment-switch-row">
                        <button
                          type="button"
                          role="switch"
                          aria-checked={isAdmin(account) || account.can_teach}
                          aria-label={`สิทธิ์ผู้สอนของ ${account.display_name}`}
                          className={cx('toggle-switch', (isAdmin(account) || account.can_teach) && 'on')}
                          disabled={isAdmin(account) || locked || busy}
                          title={isAdmin(account) ? 'ผู้ดูแลสอนได้เสมอ' : undefined}
                          onClick={() => askTeach(account)}
                        >
                          <span />
                        </button>
                      </div>
                    </td>
                    <td>
                      <strong className="last-seen">
                        <Clock3 size={13} />
                        {time(account.last_login_at)}
                      </strong>
                      <small>เข้าร่วม {joinedOn(account.created_at)}</small>
                    </td>
                    <td>
                      <Badge tone={banned ? 'red' : 'teal'}>{banned ? 'ถูกแบน' : 'เปิดใช้งาน'}</Badge>
                      {banned && <small>ถึง {account.banned_until ? time(account.banned_until) : 'ไม่มีกำหนด'}</small>}
                    </td>
                    <td>
                      <div className="user-actions">
                        {banned ? (
                          <Button
                            kind="secondary"
                            disabled={locked || busy}
                            onClick={() => void apply(account, { status: 'active' }, 'ยกเลิกแบนแล้ว')}
                          >
                            ยกเลิกแบน
                          </Button>
                        ) : (
                          <select
                            value=""
                            disabled={locked || busy}
                            aria-label={`แบน ${account.email}`}
                            onChange={(event) => {
                              const option = banOptions.find((item) => item.label === event.target.value);
                              if (option) askBan(account, option.label, option.durationMs);
                            }}
                          >
                            <option value="">แบนชั่วคราว…</option>
                            {banOptions.map((option) => (
                              <option key={option.label} value={option.label}>
                                {option.label}
                              </option>
                            ))}
                          </select>
                        )}
                        <button
                          type="button"
                          className="icon-btn"
                          aria-label={`ลบบัญชี ${account.email}`}
                          title={isSelf ? 'ลบบัญชีของตัวเองไม่ได้' : system ? 'บัญชีระบบลบไม่ได้' : 'ลบบัญชี'}
                          disabled={locked || busy}
                          onClick={() => setDeleting(account)}
                        >
                          <Trash2 size={15} />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!shown.length && (
            <Empty icon={Search} title="ไม่พบผู้ใช้">
              ลองใช้คำค้นอื่น
            </Empty>
          )}
        </section>
      )}
      <p className="muted small admin-note">
        แบนได้ครั้งละ 1 นาที 1 ชั่วโมง 24 ชั่วโมง หรือ 7 วัน · เปลี่ยนบทบาท แบน ปิดสิทธิ์ หรือลบบัญชีของตัวเองไม่ได้ ·
        ทุกการเปลี่ยนแปลงบันทึกใน Platform Logs
      </p>
      {deleting && (
        <DeleteUserDialog
          user={deleting}
          onClose={() => setDeleting(null)}
          onDeleted={() => {
            setUsers((current) => current.filter((item) => item.id !== deleting.id));
            setDeleting(null);
            notify('ลบบัญชีและบันทึก Platform Log แล้ว');
          }}
        />
      )}
      {confirm && (
        <Modal title={confirm.title} onClose={() => setConfirm(null)}>
          <div className="modal-body">
            <p>{confirm.message}</p>
          </div>
          <div className="modal-actions">
            <Button kind="secondary" onClick={() => setConfirm(null)}>
              ยกเลิก
            </Button>
            <Button
              onClick={() => {
                const { user, update, done, banMs } = confirm;
                setConfirm(null);
                const finalUpdate =
                  banMs === undefined ? update : { ...update, banned_until: new Date(Date.now() + banMs).toISOString() };
                void apply(user, finalUpdate, done);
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

export default function UsersPage() {
  const { user } = useAuth();
  // ผู้ใช้ธรรมดาไม่เรียก API admin เลย (server ปฏิเสธอยู่แล้ว หน้านี้แค่แจ้งสถานะ)
  if (!user || !isAdmin(user)) {
    return (
      <div className="page">
        <Empty icon={ShieldAlert} title="สำหรับผู้ดูแลเท่านั้น">
          หน้านี้จัดการบัญชีผู้ใช้และสิทธิ์ผู้สอน ต้องใช้บัญชีผู้ดูแลระบบ
        </Empty>
      </div>
    );
  }
  return <UsersTable currentUserId={user.id} />;
}
