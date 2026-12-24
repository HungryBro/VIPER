// หน้า Users (T9) ย้ายจาก AdminUsers ของ mockup v2 ต่อผู้ใช้จริงจาก /api/admin/users
// รวมความสามารถของ AdminUserPanel เดิม: เปลี่ยน role, แบนแบบเลือกระยะเวลา, ยกเลิกแบน
// สิทธิ์ผู้สอน (can_teach) เปิด/ปิดผ่าน modal ยืนยัน (C-10) ฝั่ง server ตรวจสิทธิ์ admin ซ้ำทุกครั้ง
// B1: คำสั่งย้ายจากแต่ละแถวไปแถบคำสั่ง เลือกหลายคนแล้วสั่งครั้งเดียว (Q302) คนที่สั่งไม่ได้ถูกข้าม (Q305)
// B2: ลบบัญชีก็สั่งจากแถบเดียวกัน ต้องเห็นของที่จะหายรวมกันแล้วพิมพ์จำนวนคนจึงลบได้
import { useCallback, useEffect, useState } from 'react';
import { Clock3, Search, ShieldAlert, Trash2 } from 'lucide-react';

import { useAuth } from '../../auth/AuthContext';
import {
  banOptions,
  bulkUpdateAdminUsers,
  deleteAdminUser,
  deleteAdminUsers,
  listAdminUsers,
  previewBulkDeletion,
  previewUserDeletion,
  updateAdminUser,
  type AdminUser,
  type AdminUserUpdate,
  type BulkDeletion,
  type BulkResult,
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

// ปุ่มสั่งในแต่ละแถว (บทบาท สิทธิ์ผู้สอน แบน ยกเลิกแบน ลบ) ย้ายไปแถบคำสั่งแล้ว (Q302) ปิดไว้ ไม่ลบโค้ด
const SHOW_ROW_ACTIONS: boolean = false;
const BULK_LIMIT = 500; // ตรงกับ user_ids ของ server

type BulkOrder = { ids: number[]; title: string; message: string; update: AdminUserUpdate; banMs?: number };

const withBanEnd = (update: AdminUserUpdate, banMs?: number): AdminUserUpdate =>
  banMs === undefined ? update : { ...update, banned_until: new Date(Date.now() + banMs).toISOString() };

const matches = (account: AdminUser, query: string): boolean =>
  `${account.display_name} ${account.email} ${roleLabel(account)}`.toLowerCase().includes(query.trim().toLowerCase());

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

function NameList({ label, people }: { label: string; people: BulkDeletion['deleted'] }) {
  return (
    <ul className="bulk-names" aria-label={label} tabIndex={0}>
      {people.map((user) => (
        <li key={user.id}>
          {user.display_name} <small className="muted">{user.email}</small>
        </li>
      ))}
    </ul>
  );
}

function SkippedList({ skipped }: { skipped: BulkResult['skipped'] }) {
  if (!skipped.length) return null;
  return (
    <>
      <p><strong>ข้าม {skipped.length} คน</strong></p>
      <ul className="bulk-names" aria-label="คนที่ถูกข้าม" tabIndex={0}>
        {skipped.map((user) => (
          <li key={user.id}>
            {user.display_name} · {user.reason}
          </li>
        ))}
      </ul>
    </>
  );
}

/** กล่องยืนยันลบหลายบัญชี (B2): แสดงผลรวมของที่จะหายก่อน ต้องพิมพ์จำนวนคนจึงกดลบได้ */
function BulkDeleteDialog({ ids, onClose, onDeleted }: { ids: number[]; onClose: () => void; onDeleted: (result: BulkDeletion) => void }) {
  const [found, setFound] = useState<BulkDeletion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [typed, setTyped] = useState('');
  const [busy, setBusy] = useState(false);

  const look = useCallback(
    () =>
      previewBulkDeletion(ids)
        .then(setFound)
        .catch((err) => setError(err instanceof Error ? err.message : 'โหลดรายละเอียดไม่สำเร็จ')),
    [ids],
  );

  useEffect(() => {
    void look();
  }, [look]);

  const doomed = found?.deleted.length ?? 0;
  const lost = found ? COUNT_LABELS.filter(([key]) => found.counts[key] > 0) : [];

  const remove = async () => {
    if (!found) return;
    // ส่งเฉพาะคนที่แสดงชื่อให้เห็น คนอื่นใน selection ที่เพิ่งกลายเป็นลบได้จะไม่ถูกลบตามไปด้วย
    const listed = found.deleted.map((user) => user.id);
    setBusy(true);
    setError(null);
    try {
      const result = await deleteAdminUsers(listed, listed.length);
      if ('conflict' in result) {
        // สถานการณ์เปลี่ยนหลังผู้ดูแลดู: แสดงเหตุ ดูใหม่ และให้พิมพ์จำนวนใหม่
        setError(result.conflict);
        setTyped('');
        setFound(null);
        await look();
        setBusy(false);
      } else {
        // คนที่ถูกข้ามไม่ได้ถูกส่งไปกับคำสั่งลบ จึงรายงานจากที่ดูก่อนยืนยัน
        onDeleted({ ...result, skipped: found.skipped });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'ลบบัญชีไม่สำเร็จ');
      setBusy(false);
    }
  };

  return (
    <Modal title="ลบบัญชีที่เลือกถาวร?" onClose={onClose}>
      <div className="modal-body">
        {error && (
          <p className="auth-error" role="alert">
            {error}
          </p>
        )}
        {!found ? (
          !error && <p role="status">กำลังตรวจสิ่งที่ผูกกับบัญชีเหล่านี้…</p>
        ) : (
          <>
            {doomed > 0 ? (
              <>
                <p><strong>จะลบ {doomed} บัญชี · ลบแล้วกู้คืนไม่ได้</strong></p>
                <NameList label="บัญชีที่จะลบ" people={found.deleted} />
                <p>{lost.length ? 'สิ่งที่จะหายไปด้วย (รวมทุกบัญชี):' : 'บัญชีเหล่านี้ไม่มีงานหรือ Template ในระบบ'}</p>
                {lost.length > 0 && (
                  <ul className="delete-user-list">
                    {lost.map(([key, label]) => <li key={key}>{label} {found.counts[key]}</li>)}
                  </ul>
                )}
              </>
            ) : (
              <p><strong>ไม่มีบัญชีที่ลบได้</strong></p>
            )}
            <SkippedList skipped={found.skipped} />
            {doomed > 0 && (
              <>
                <p className="muted small">เจ้าของบัญชีกลับเข้ามาสร้างบัญชีใหม่ได้ ถ้าไม่ต้องการให้เข้า ให้แบนแทน</p>
                <label className="bulk-confirm">
                  พิมพ์ {doomed} เพื่อยืนยันจำนวนบัญชีที่จะลบ
                  <input inputMode="numeric" autoComplete="off" value={typed} onChange={(event) => setTyped(event.target.value)} />
                </label>
              </>
            )}
          </>
        )}
      </div>
      <div className="modal-actions">
        <Button kind="secondary" onClick={onClose}>
          {found && !doomed ? 'ปิด' : 'ยกเลิก'}
        </Button>
        {doomed > 0 && (
          <Button kind="danger" disabled={busy || typed.trim() !== String(doomed)} onClick={() => void remove()}>
            ลบถาวร
          </Button>
        )}
      </div>
    </Modal>
  );
}

/** กล่องยืนยันคำสั่งหลายคน (B1): ถาม server แบบ dry_run ก่อนว่าใครเปลี่ยนได้ ใครถูกข้ามเพราะอะไร */
function BulkDialog({ order, onClose, onDone }: { order: BulkOrder; onClose: () => void; onDone: (result: BulkResult) => void }) {
  const [preview, setPreview] = useState<BulkResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    bulkUpdateAdminUsers(order.ids, withBanEnd(order.update, order.banMs), true)
      .then(setPreview)
      .catch((err) => setError(err instanceof Error ? err.message : 'โหลดรายละเอียดไม่สำเร็จ'));
  }, [order]);

  const send = async () => {
    setBusy(true);
    setError(null);
    try {
      onDone(await bulkUpdateAdminUsers(order.ids, withBanEnd(order.update, order.banMs), false));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'อัปเดตผู้ใช้ไม่สำเร็จ');
      setBusy(false);
    }
  };

  const changing = preview?.updated.length ?? 0;
  return (
    <Modal title={order.title} onClose={onClose}>
      <div className="modal-body">
        {error && (
          <p className="auth-error" role="alert">
            {error}
          </p>
        )}
        {!preview ? (
          !error && <p role="status">กำลังตรวจว่าใครเปลี่ยนได้บ้าง…</p>
        ) : (
          <>
            {changing > 0 && <p>{order.message}</p>}
            <p><strong>{changing > 0 ? `จะเปลี่ยน ${changing} คน` : 'ไม่มีใครเปลี่ยนได้'}</strong></p>
            {changing > 0 && <NameList label="คนที่จะเปลี่ยน" people={preview.updated} />}
            <SkippedList skipped={preview.skipped} />
          </>
        )}
      </div>
      <div className="modal-actions">
        <Button kind="secondary" onClick={onClose}>
          {preview && !changing ? 'ปิด' : 'ยกเลิก'}
        </Button>
        {changing > 0 && (
          <Button disabled={busy} onClick={() => void send()}>
            ยืนยัน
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
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [order, setOrder] = useState<BulkOrder | null>(null);
  const [doomedIds, setDoomedIds] = useState<number[] | null>(null);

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

  const shown = users.filter((account) => matches(account, query));
  const picked = shown.filter((account) => selected.has(account.id));
  const allPicked = shown.length > 0 && picked.length === shown.length;
  const tooMany = picked.length > BULK_LIMIT;

  const search = (value: string) => {
    setQuery(value);
    // คนที่คำค้นซ่อนไม่ค้างการเลือก (คำสั่งต้องไม่โดนคนที่มองไม่เห็น)
    setSelected(new Set(users.filter((account) => selected.has(account.id) && matches(account, value)).map((a) => a.id)));
  };

  const toggle = (id: number) => {
    const next = new Set(selected);
    if (!next.delete(id)) next.add(id);
    setSelected(next);
  };

  const ask = (next: Omit<BulkOrder, 'ids'>) => setOrder({ ...next, ids: picked.map((account) => account.id) });

  const selectAll = (
    <input
      type="checkbox"
      aria-label="เลือกทุกคนที่แสดง"
      ref={(box) => {
        if (box) box.indeterminate = picked.length > 0 && !allPicked;
      }}
      checked={allPicked}
      onChange={() => setSelected(new Set(allPicked ? [] : shown.map((account) => account.id)))}
    />
  );

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <h1>Users</h1>
          <p>จัดการบัญชี สิทธิ์ผู้สอน และสถานะของผู้ใช้ · เลือกคนในตารางก่อนจึงสั่งได้</p>
        </div>
        <Badge>{users.length} ผู้ใช้</Badge>
      </div>
      <label className="search-field users-search">
        <Search size={17} />
        <input
          aria-label="ค้นหาผู้ใช้"
          value={query}
          onChange={(event) => search(event.target.value)}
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
          {/* จอแคบหัวตารางถูกซ่อน จึงมีช่องเลือกทั้งหมดอีกอันตรงนี้ (CSS แสดงทีละอัน) */}
          {shown.length > 0 && (
            <label className="users-select-all">
              {selectAll}
              <span aria-hidden="true">เลือกทุกคนที่แสดง</span>
            </label>
          )}
          <table ref={stackRef} className="stack-table users-table">
            <thead>
              <tr>
                <th>{selectAll}</th>
                <th>ผู้ใช้</th>
                <th>บทบาท</th>
                <th>สิทธิ์ผู้สอน</th>
                <th>เข้าใช้งานล่าสุด</th>
                <th>สถานะ</th>
                {SHOW_ROW_ACTIONS && <th>การจัดการ</th>}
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
                      <label className="users-pick">
                        <input
                          type="checkbox"
                          aria-label={`เลือก ${account.display_name} (${account.email})`}
                          checked={selected.has(account.id)}
                          onChange={() => toggle(account.id)}
                        />
                      </label>
                    </td>
                    <td>
                      <strong>
                        {account.display_name}
                        {isSelf ? ' (คุณ)' : ''}
                      </strong>
                      {system && <Badge tone="amber">บัญชีระบบ</Badge>}
                      <small>{account.email}</small>
                    </td>
                    <td>
                      {SHOW_ROW_ACTIONS ? (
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
                      ) : (
                        <Badge tone={isAdmin(account) ? 'violet' : 'neutral'}>{isAdmin(account) ? 'ผู้ดูแล' : 'ผู้ใช้'}</Badge>
                      )}
                      {/* redesign R15b: บทบาทแสดงครั้งเดียว (เดิมมีป้าย roleLabel ซ้ำใต้ช่องเลือก) สิทธิ์ผู้สอนอยู่ในคอลัมน์ถัดไป */}
                    </td>
                    <td>
                      {SHOW_ROW_ACTIONS ? (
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
                      ) : (
                        <Badge tone={isAdmin(account) || account.can_teach ? 'teal' : 'neutral'}>
                          {isAdmin(account) || account.can_teach ? 'มี' : 'ไม่มี'}
                        </Badge>
                      )}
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
                    {SHOW_ROW_ACTIONS && (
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
                    )}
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
      {!loading && !error && picked.length > 0 && (
        <section className="users-bulk-bar" aria-label="คำสั่งกับผู้ใช้ที่เลือก">
          <strong role="status">
            เลือก {picked.length} คน{tooMany ? ` (สั่งได้ครั้งละไม่เกิน ${BULK_LIMIT} คน)` : ''}
          </strong>
          <select
            value=""
            disabled={tooMany}
            aria-label="แบนคนที่เลือก"
            onChange={(event) => {
              const option = banOptions.find((item) => item.label === event.target.value);
              if (option)
                ask({
                  title: `แบนคนที่เลือก (${option.label})?`,
                  message: 'บัญชีเหล่านี้จะเข้าใช้งานไม่ได้จนกว่าจะครบกำหนด หรือจนกว่าผู้ดูแลจะยกเลิกแบน คนที่ถูกแบนอยู่จะได้เวลาสิ้นสุดใหม่',
                  update: { status: 'banned' },
                  banMs: option.durationMs,
                });
            }}
          >
            <option value="">แบนชั่วคราว…</option>
            {banOptions.map((option) => (
              <option key={option.label} value={option.label}>
                {option.label}
              </option>
            ))}
          </select>
          <Button
            kind="secondary"
            disabled={tooMany}
            onClick={() =>
              ask({ title: 'ยกเลิกแบนคนที่เลือก?', message: 'บัญชีเหล่านี้จะกลับมาเข้าใช้งานได้ทันที', update: { status: 'active' } })
            }
          >
            ยกเลิกแบน
          </Button>
          <Button
            kind="secondary"
            disabled={tooMany}
            onClick={() =>
              ask({
                title: 'เปิดสิทธิ์ผู้สอนให้คนที่เลือก?',
                message: 'บัญชีเหล่านี้จะสร้างคอร์ส ออกแบบ Lab และตรวจงานของผู้เรียนในคอร์สตัวเองได้',
                update: { can_teach: true },
              })
            }
          >
            เปิดสิทธิ์ผู้สอน
          </Button>
          <Button
            kind="secondary"
            disabled={tooMany}
            onClick={() =>
              ask({
                title: 'ปิดสิทธิ์ผู้สอนของคนที่เลือก?',
                message: 'บัญชีเหล่านี้จะสร้างคอร์สและตรวจงานไม่ได้อีก คอร์สที่มีอยู่จะยังอยู่ในระบบ',
                update: { can_teach: false },
              })
            }
          >
            ปิดสิทธิ์ผู้สอน
          </Button>
          <select
            value=""
            disabled={tooMany}
            aria-label="เปลี่ยนบทบาทคนที่เลือก"
            onChange={(event) => {
              const role = event.target.value as 'admin' | 'user' | '';
              if (role)
                ask({
                  title: `เปลี่ยนบทบาทคนที่เลือกเป็น${role === 'admin' ? 'ผู้ดูแล' : 'ผู้ใช้'}?`,
                  message:
                    role === 'admin'
                      ? 'ผู้ดูแลจัดการผู้ใช้ คอร์ส และการตั้งค่าระบบได้ทั้งหมด'
                      : 'บัญชีเหล่านี้จะใช้หน้าของผู้ดูแลไม่ได้อีก',
                  update: { role },
                });
            }}
          >
            <option value="">เปลี่ยนบทบาท…</option>
            <option value="user">ผู้ใช้</option>
            <option value="admin">ผู้ดูแล</option>
          </select>
          <Button kind="ghost" onClick={() => setSelected(new Set())}>
            ล้างการเลือก
          </Button>
          {/* ลบกู้คืนไม่ได้ จึงแยกจากคำสั่งที่ย้อนได้ */}
          <span className="users-bulk-divider" aria-hidden="true" />
          <Button
            kind="secondary"
            className="danger users-bulk-delete"
            disabled={tooMany}
            onClick={() => setDoomedIds(picked.map((account) => account.id))}
          >
            ลบบัญชี
          </Button>
        </section>
      )}
      <p className="muted small admin-note">
        แบนได้ครั้งละ 1 นาที 1 ชั่วโมง 24 ชั่วโมง หรือ 7 วัน · เปลี่ยนบทบาท แบน ปิดสิทธิ์ หรือลบบัญชีของตัวเองไม่ได้ ·
        ทุกการเปลี่ยนแปลงบันทึกใน Platform Logs
      </p>
      {order && (
        <BulkDialog
          order={order}
          onClose={() => setOrder(null)}
          onDone={(result) => {
            const changed = new Map(result.updated.map((user) => [user.id, user]));
            setUsers((current) => current.map((item) => changed.get(item.id) ?? item));
            setSelected(new Set());
            setOrder(null);
            notify(`เปลี่ยนแล้ว ${result.updated.length} คน ข้าม ${result.skipped.length} คน`);
          }}
        />
      )}
      {doomedIds && (
        <BulkDeleteDialog
          ids={doomedIds}
          onClose={() => setDoomedIds(null)}
          onDeleted={(result) => {
            const gone = new Set(result.deleted.map((user) => user.id));
            setUsers((current) => current.filter((item) => !gone.has(item.id)));
            setSelected(new Set());
            setDoomedIds(null);
            notify(`ลบแล้ว ${gone.size} บัญชี ข้าม ${result.skipped.length} บัญชี`);
          }}
        />
      )}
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
                void apply(user, withBanEnd(update, banMs), done);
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
