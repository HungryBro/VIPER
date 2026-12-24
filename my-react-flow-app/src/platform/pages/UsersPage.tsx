// หน้า Users (T9) ย้ายจาก AdminUsers ของ mockup v2 ต่อผู้ใช้จริงจาก /api/admin/users
// รวมความสามารถของ AdminUserPanel เดิม: เปลี่ยน role, แบนแบบเลือกระยะเวลา, ยกเลิกแบน
// สิทธิ์ผู้สอน (can_teach) เปิด/ปิดผ่าน modal ยืนยัน (C-10) ฝั่ง server ตรวจสิทธิ์ admin ซ้ำทุกครั้ง
// B1: คำสั่งย้ายจากแต่ละแถวไปแถบคำสั่ง เลือกหลายคนแล้วสั่งครั้งเดียว (Q302) คนที่สั่งไม่ได้ถูกข้าม (Q305)
// B2: ลบบัญชีก็สั่งจากแถบเดียวกัน ต้องเห็นของที่จะหายรวมกันแล้วพิมพ์จำนวนคนจึงลบได้
// B3: กลุ่มของผู้ใช้ (ปกติคือชั้นปี) จัดการในกล่อง "จัดการกลุ่ม" ย้ายคนด้วยปุ่ม "ย้ายกลุ่ม" ในแถบเดียวกัน
// B4: กรองตามกลุ่ม บทบาท และสถานะ ร่วมกับช่องค้นหา เลือกทั้งหมดตอนกรองกลุ่มอยู่ = สั่งทั้งกลุ่ม
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { Clock3, Search, ShieldAlert, Trash2, Users } from 'lucide-react';

import { useAuth } from '../../auth/AuthContext';
import {
  banOptions,
  bulkUpdateAdminUsers,
  deleteAdminGroup,
  deleteAdminUser,
  deleteAdminUsers,
  listAdminGroups,
  listAdminUsers,
  previewBulkDeletion,
  previewUserDeletion,
  saveAdminGroup,
  updateAdminUser,
  type AdminGroup,
  type AdminUser,
  type AdminUserUpdate,
  type BulkDeletion,
  type BulkResult,
  type UserDeletion,
} from '../../lib/adminApi';
import { isAdmin, roleKey, roleLabel, type RoleKey } from '../permissions';
import { useToast } from '../toast';
import { Badge, Button, Empty, Modal, cx, time } from '../ui';
import { useStackedTable } from '../useStackedTable';
import { isBanned, useBanExpiry } from '../bans';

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

// '' = ไม่กรอง, group เป็น 'none' (ไม่มีกลุ่ม) หรือ id ของกลุ่ม
type Filters = { group: string; role: '' | RoleKey; status: '' | 'active' | 'banned' };
const NO_FILTERS: Filters = { group: '', role: '', status: '' };

const passes = (account: AdminUser, { group, role, status }: Filters): boolean =>
  (!group || String(account.group_id ?? 'none') === group) &&
  (!role || roleKey(account) === role) &&
  (!status || isBanned(account) === (status === 'banned'));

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

function NameList({ label, people, note }: { label: string; people: BulkDeletion['deleted']; note?: (id: number) => string }) {
  return (
    <ul className="bulk-names" aria-label={label} tabIndex={0}>
      {people.map((user) => (
        <li key={user.id}>
          {user.display_name} <small className="muted">{user.email}</small>
          {note?.(user.id) && <small> · {note(user.id)}</small>}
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

/** ผลของคำสั่งหลายคนจาก dry_run: ใครจะเปลี่ยน (คำสั่งย้ายบอกกลุ่มที่ออกด้วย) ใครถูกข้าม */
function BulkPreview({ preview, message }: { preview: BulkResult; message: string }) {
  const changing = preview.updated.length;
  return (
    <>
      {changing > 0 && <p>{message}</p>}
      <p><strong>{changing > 0 ? `จะเปลี่ยน ${changing} คน` : 'ไม่มีใครเปลี่ยนได้'}</strong></p>
      {changing > 0 && (
        <NameList
          label="คนที่จะเปลี่ยน"
          people={preview.updated}
          note={(id) => (preview.leaving?.[id] ? `ออกจาก ${preview.leaving[id]}` : '')}
        />
      )}
      <SkippedList skipped={preview.skipped} />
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
          <BulkPreview preview={preview} message={order.message} />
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

/** ฟอร์มสร้างกลุ่ม ใช้ร่วมกันสองกล่อง onCreate ตอบ false เมื่อสร้างไม่ได้ ชื่อที่พิมพ์จะยังอยู่ */
function NewGroupForm({ busy, onCreate }: { busy: boolean; onCreate: (name: string) => Promise<boolean> }) {
  const [name, setName] = useState('');
  return (
    <form
      className="group-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (!busy && name.trim()) void onCreate(name).then((made) => made && setName(''));
      }}
    >
      <input aria-label="ชื่อกลุ่มใหม่" maxLength={80} placeholder="เช่น นักศึกษาปี 68" value={name} onChange={(event) => setName(event.target.value)} />
      <Button type="submit" disabled={busy || !name.trim()}>สร้างกลุ่ม</Button>
    </form>
  );
}

/** แถวของกลุ่ม ใช้ร่วมกันสองกล่อง: row วาดเนื้อในแถว children คือแถวท้ายที่ไม่ใช่กลุ่ม */
function GroupList({ label, groups, row, children }: { label: string; groups: AdminGroup[]; row: (group: AdminGroup) => ReactNode; children?: ReactNode }) {
  return (
    <ul className="group-list" aria-label={label}>
      {groups.map((group) => (
        <li key={group.id}>{row(group)}</li>
      ))}
      {children}
    </ul>
  );
}

function GroupName({ name, members }: { name: string; members?: number }) {
  return (
    <span className="group-name">
      {name} {members !== undefined && <small className="muted">{members} คน</small>}
    </span>
  );
}

/** กล่องย้ายกลุ่ม (B3): เลือกปลายทางแล้วเห็นผลจาก dry_run ในกล่องเดียวกันก่อนยืนยัน */
function MoveDialog({
  ids,
  groups,
  onClose,
  onMoved,
  onChanged,
}: {
  ids: number[];
  groups: AdminGroup[];
  onClose: () => void;
  onMoved: (result: BulkResult) => void;
  onChanged: () => Promise<void>;
}) {
  // undefined = ยังไม่ได้เลือก, null = ไม่มีกลุ่ม
  const [choice, setChoice] = useState<number | null | undefined>(undefined);
  const [preview, setPreview] = useState<BulkResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);

  // ล้างตัวเลือกด้วย: กลุ่มปลายทางอาจถูกลบไปแล้ว ให้ดูรายการใหม่แล้วเลือกอีกครั้ง
  const fail = async (err: unknown) => {
    setError(err instanceof Error ? err.message : 'ย้ายกลุ่มไม่สำเร็จ');
    setChoice(undefined);
    setPreview(null);
    setBusy(false);
    await onChanged();
  };

  const choose = async (next: number | null) => {
    const turn = ++latest.current;
    setChoice(next);
    setPreview(null);
    setError(null);
    try {
      const result = await bulkUpdateAdminUsers(ids, { group_id: next }, true);
      // คำตอบของตัวเลือกก่อนหน้าที่มาช้าต้องไม่ทับตัวเลือกล่าสุด
      if (turn === latest.current) setPreview(result);
    } catch (err) {
      if (turn === latest.current) await fail(err);
    }
  };

  const create = async (name: string) => {
    setBusy(true);
    setError(null);
    let made: AdminGroup | null = null;
    try {
      made = await saveAdminGroup(name);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'บันทึกกลุ่มไม่สำเร็จ');
    }
    await onChanged();
    setBusy(false);
    if (made) void choose(made.id);
    return made !== null;
  };

  const send = async () => {
    if (choice === undefined) return;
    setBusy(true);
    setError(null);
    try {
      onMoved(await bulkUpdateAdminUsers(ids, { group_id: choice }, false));
    } catch (err) {
      await fail(err);
    }
  };

  const option = (value: number | null, name: string, members?: number) => (
    <label className="group-row group-choice">
      <input type="radio" name="move-group" checked={choice === value} disabled={busy} onChange={() => void choose(value)} />
      <GroupName name={name} members={members} />
    </label>
  );

  return (
    <Modal title={`ย้าย ${ids.length} คนไปกลุ่ม`} onClose={onClose}>
      <div className="modal-body move-body">
        {error && (
          <p className="auth-error" role="alert">
            {error}
          </p>
        )}
        <NewGroupForm busy={busy} onCreate={create} />
        {!groups.length && <p className="muted small">ยังไม่มีกลุ่ม ตั้งชื่อด้านบนเพื่อสร้าง</p>}
        <div role="radiogroup" aria-label="กลุ่มปลายทาง">
          <GroupList label="ตัวเลือกกลุ่ม" groups={groups} row={(group) => option(group.id, group.name, group.members)}>
            <li>{option(null, 'ไม่มีกลุ่ม')}</li>
          </GroupList>
        </div>
        {preview ? (
          <BulkPreview preview={preview} message="คนหนึ่งอยู่ได้กลุ่มเดียว การย้ายกลุ่มไม่เปลี่ยนสิทธิ์หรืองานของใคร" />
        ) : (
          choice !== undefined && <p role="status">กำลังตรวจว่าใครเปลี่ยนได้บ้าง…</p>
        )}
      </div>
      <div className="modal-actions">
        <Button kind="secondary" onClick={onClose}>
          ยกเลิก
        </Button>
        <Button disabled={busy || !preview?.updated.length} onClick={() => void send()}>
          ยืนยัน
        </Button>
      </div>
    </Modal>
  );
}

/** กล่องจัดการกลุ่ม (B3): สร้าง เปลี่ยนชื่อในแถว และลบ (ไม่มีบัญชีใดถูกลบ) */
function GroupsDialog({ groups, onClose, onChanged }: { groups: AdminGroup[]; onClose: () => void; onChanged: () => Promise<void> }) {
  const [renaming, setRenaming] = useState<{ id: number; name: string } | null>(null);
  const [removing, setRemoving] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async (send: () => Promise<unknown>, done?: () => void) => {
    let sent = false;
    setBusy(true);
    setError(null);
    try {
      await send();
      await onChanged();
      done?.();
      sent = true;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'บันทึกกลุ่มไม่สำเร็จ');
      await onChanged(); // ผู้ดูแลคนอื่นอาจเปลี่ยนรายการไปแล้ว
    }
    setBusy(false);
    return sent;
  };

  return (
    <Modal title="จัดการกลุ่ม" onClose={onClose}>
      <div className="modal-body">
        {error && (
          <p className="auth-error" role="alert">
            {error}
          </p>
        )}
        <NewGroupForm busy={busy} onCreate={(name) => run(() => saveAdminGroup(name))} />
        {!groups.length ? (
          <Empty icon={Users} title="ยังไม่มีกลุ่ม">
            ตั้งชื่อกลุ่มแรกด้านบน แล้วเลือกคนในตารางเพื่อย้ายเข้ากลุ่ม
          </Empty>
        ) : (
          <GroupList
            label="กลุ่มทั้งหมด"
            groups={groups}
            row={(group) =>
              renaming?.id === group.id ? (
                <form
                  className="group-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    if (!busy && renaming.name.trim()) void run(() => saveAdminGroup(renaming.name, group.id), () => setRenaming(null));
                  }}
                >
                  <input
                    autoFocus
                    aria-label={`ชื่อใหม่ของกลุ่ม ${group.name}`}
                    maxLength={80}
                    value={renaming.name}
                    onChange={(event) => setRenaming({ id: group.id, name: event.target.value })}
                    onKeyDown={(event) => {
                      if (event.key !== 'Escape') return;
                      event.stopPropagation(); // Escape ยกเลิกการแก้ชื่อ ไม่ปิดทั้งกล่อง
                      setRenaming(null);
                    }}
                  />
                  <Button type="submit" disabled={busy || !renaming.name.trim()}>บันทึก</Button>
                  <Button kind="ghost" onClick={() => setRenaming(null)}>ยกเลิก</Button>
                </form>
              ) : removing === group.id ? (
                <div className="group-row confirm">
                  <span className="group-name">
                    <strong>ลบกลุ่ม “{group.name}”?</strong>
                    <br />
                    {group.members ? `${group.members} คนจะไม่มีกลุ่ม` : 'กลุ่มนี้ยังไม่มีคน'} · ไม่มีบัญชีใดถูกลบ
                  </span>
                  <Button kind="secondary" onClick={() => setRemoving(null)}>ยกเลิก</Button>
                  <Button kind="danger" disabled={busy} onClick={() => void run(() => deleteAdminGroup(group.id), () => setRemoving(null))}>
                    ลบกลุ่ม
                  </Button>
                </div>
              ) : (
                <div className="group-row">
                  <GroupName name={group.name} members={group.members} />
                  <Button
                    kind="ghost"
                    aria-label={`เปลี่ยนชื่อกลุ่ม ${group.name}`}
                    onClick={() => {
                      setRemoving(null);
                      setRenaming({ id: group.id, name: group.name });
                    }}
                  >
                    เปลี่ยนชื่อ
                  </Button>
                  <Button
                    kind="ghost"
                    aria-label={`ลบกลุ่ม ${group.name}`}
                    onClick={() => {
                      setRenaming(null);
                      setRemoving(group.id);
                    }}
                  >
                    ลบ
                  </Button>
                </div>
              )
            }
          />
        )}
      </div>
    </Modal>
  );
}

function UsersTable({ currentUserId }: { currentUserId: number }) {
  const stackRef = useStackedTable();
  const notify = useToast();
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [groups, setGroups] = useState<AdminGroup[]>([]);
  const [managing, setManaging] = useState(false);
  const [moveIds, setMoveIds] = useState<number[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [updatingId, setUpdatingId] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [deleting, setDeleting] = useState<AdminUser | null>(null);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [order, setOrder] = useState<BulkOrder | null>(null);
  const [doomedIds, setDoomedIds] = useState<number[] | null>(null);
  useBanExpiry(users);

  const fetchAll = useCallback(async () => {
    const [nextUsers, nextGroups] = await Promise.all([listAdminUsers(), listAdminGroups()]);
    setUsers(nextUsers);
    setGroups(nextGroups);
  }, []);

  // โหลดใหม่เงียบ ๆ หลังการเปลี่ยนแปลง ให้ตาราง จำนวนในกลุ่ม และช่องเลือกตรงกัน
  const refresh = useCallback(
    () => fetchAll().catch(() => notify('โหลดข้อมูลล่าสุดไม่สำเร็จ กรุณาโหลดหน้านี้ใหม่')),
    [fetchAll, notify],
  );

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      await fetchAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'โหลดรายชื่อผู้ใช้ไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  }, [fetchAll]);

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

  const groupNames = new Map(groups.map((group) => [group.id, group.name]));
  // กลุ่มที่กรองอยู่ถูกลบไปแล้ว = ทุกกลุ่ม (เปลี่ยนชื่อ id เดิม ตัวกรองจึงอยู่ต่อ)
  const groupFilter = filters.group === 'none' || groupNames.has(Number(filters.group)) ? filters.group : '';
  const active = { ...filters, group: groupFilter };
  const filtered = Boolean(query.trim() || active.group || active.role || active.status);
  const shown = users.filter((account) => matches(account, query) && passes(account, active));
  const picked = shown.filter((account) => selected.has(account.id));
  const allPicked = shown.length > 0 && picked.length === shown.length;
  const tooMany = picked.length > BULK_LIMIT;

  // คนที่ไม่แสดงต้องไม่ค้างการเลือก ตัดที่นี่ที่เดียว ไม่ว่าจะหายเพราะคำค้น ตัวกรอง คำสั่ง แบนครบเวลา หรือโหลดใหม่
  if (selected.size !== picked.length) setSelected(new Set(picked.map((account) => account.id)));

  // กล่องคำสั่งที่เปิดอยู่ถือรายชื่อตอนกดปุ่ม ถ้ามีคนหายจากตารางระหว่างนั้น ปิดกล่องแล้วให้สั่งใหม่
  const orderIds = order?.ids ?? moveIds ?? doomedIds;
  const orderStale = orderIds?.some((id) => !picked.some((account) => account.id === id)) ?? false;
  useEffect(() => {
    if (!orderStale) return;
    setOrder(null);
    setMoveIds(null);
    setDoomedIds(null);
    notify('รายชื่อที่แสดงเปลี่ยนไป จึงปิดกล่องคำสั่ง กรุณาเลือกแล้วสั่งใหม่');
  }, [orderStale, notify]);

  const clearFilters = () => {
    setQuery('');
    setFilters(NO_FILTERS);
  };
  const clearButton = (
    <Button kind="ghost" className="users-filter-clear" onClick={clearFilters}>
      ล้างตัวกรอง
    </Button>
  );

  const toggle = (id: number) => {
    const next = new Set(selected);
    if (!next.delete(id)) next.add(id);
    setSelected(next);
  };

  const finishBulk = (result: BulkResult) => {
    const changed = new Map(result.updated.map((user) => [user.id, user]));
    setUsers((current) => current.map((item) => changed.get(item.id) ?? item));
    setSelected(new Set());
    notify(`เปลี่ยนแล้ว ${result.updated.length} คน ข้าม ${result.skipped.length} คน`);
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
        <div className="users-heading-actions">
          <Badge>{filtered ? `แสดง ${shown.length} จาก ${users.length} คน` : `${users.length} ผู้ใช้`}</Badge>
          <Button kind="secondary" disabled={loading || !!error} onClick={() => setManaging(true)}>
            <Users size={16} />
            จัดการกลุ่ม
          </Button>
        </div>
      </div>
      <div className="users-filters">
        <label className="search-field users-search">
          <Search size={17} />
          <input
            aria-label="ค้นหาผู้ใช้"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="ค้นหาชื่อ อีเมล หรือบทบาท"
          />
        </label>
        <select aria-label="กรองตามกลุ่ม" value={groupFilter} onChange={(event) => setFilters({ ...filters, group: event.target.value })}>
          <option value="">ทุกกลุ่ม</option>
          {groups.map((group) => (
            <option key={group.id} value={group.id}>
              {group.name}
            </option>
          ))}
          <option value="none">ไม่มีกลุ่ม</option>
        </select>
        <select
          aria-label="กรองตามบทบาท"
          value={filters.role}
          onChange={(event) => setFilters({ ...filters, role: event.target.value as Filters['role'] })}
        >
          <option value="">ทุกบทบาท</option>
          <option value="learner">ผู้ใช้</option>
          <option value="instructor">ผู้สอน</option>
          <option value="admin">ผู้ดูแล</option>
        </select>
        <select
          aria-label="กรองตามสถานะ"
          value={filters.status}
          onChange={(event) => setFilters({ ...filters, status: event.target.value as Filters['status'] })}
        >
          <option value="">ทุกสถานะ</option>
          <option value="active">เปิดใช้งาน</option>
          <option value="banned">ถูกแบน</option>
        </select>
        {filtered && clearButton}
      </div>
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
                <th>กลุ่ม</th>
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
                const banned = isBanned(account);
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
                    <td className="users-group">
                      {groupNames.get(account.group_id ?? 0) ?? <span className="muted">ไม่มีกลุ่ม</span>}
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
            <Empty icon={Search} title="ไม่พบผู้ใช้" action={filtered ? clearButton : undefined}>
              ลองใช้คำค้นหรือตัวกรองอื่น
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
          <Button kind="secondary" disabled={tooMany} onClick={() => setMoveIds(picked.map((account) => account.id))}>
            ย้ายกลุ่ม
          </Button>
          <Button kind="ghost" className="users-bulk-clear" onClick={() => setSelected(new Set())}>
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
      {managing && <GroupsDialog groups={groups} onClose={() => setManaging(false)} onChanged={refresh} />}
      {moveIds && (
        <MoveDialog
          ids={moveIds}
          groups={groups}
          onChanged={refresh}
          onClose={() => setMoveIds(null)}
          onMoved={(result) => {
            setMoveIds(null);
            finishBulk(result);
            void refresh(); // จำนวนคนในกลุ่ม
          }}
        />
      )}
      {order && (
        <BulkDialog
          order={order}
          onClose={() => setOrder(null)}
          onDone={(result) => {
            setOrder(null);
            finishBulk(result);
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
            void refresh();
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
            void refresh();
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
