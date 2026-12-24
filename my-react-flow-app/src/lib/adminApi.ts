import type { AuthUser } from '../auth/AuthContext';
import { apiFetch } from './http';


export type AdminUser = AuthUser & {
  provider: string;
  last_login_at: string | null;
  created_at: string;
  group_id: number | null; // เห็นเฉพาะผู้ดูแล (B3)
};

export type AdminUserUpdate = {
  role?: 'admin' | 'user';
  status?: 'active' | 'banned';
  banned_until?: string | null;
  can_teach?: boolean;
};

// ตัวเลือกระยะเวลาแบน ใช้ร่วมกันระหว่าง AdminUserPanel (Lab) และหน้า Users ของแพลตฟอร์ม
export const banOptions = [
  { label: 'BAN 1M', durationMs: 60 * 1000 },
  { label: 'BAN 1H', durationMs: 60 * 60 * 1000 },
  { label: 'BAN 24H', durationMs: 24 * 60 * 60 * 1000 },
  { label: 'BAN 7D', durationMs: 7 * 24 * 60 * 60 * 1000 },
] as const;

export type AdminAuditActor = {
  id: number;
  email: string;
  display_name: string;
};

export type AdminAuditLog = {
  id: number;
  actor_id: number | null;
  actor: AdminAuditActor | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  details: Record<string, unknown>;
  request_path: string | null;
  status_code: number | null;
  created_at: string;
};


async function responseDetail(response: Response): Promise<string> {
  const body = await response.json().catch(() => ({}));
  return body.detail || `Request failed (${response.status})`;
}


// ยอดรวมจาก header X-Total-Count ถ้าไม่มี header (เช่น proxy ตัดทิ้ง) Number(null) จะได้ 0 จึงต้องเช็กเอง
// ไม่มี header: นับเท่าที่โหลดมาแล้ว และถ้าหน้านี้เต็มให้ถือว่ายังมีหน้าถัดไป (+1) ปุ่ม "โหลดเพิ่ม" จะยังแสดง
function pageTotal(response: Response, offset: number, limit: number, received: number): number {
  const header = response.headers.get('X-Total-Count');
  const total = header === null || header.trim() === '' ? Number.NaN : Number(header);
  if (Number.isFinite(total) && total >= 0) return total;
  return offset + received + (received >= limit ? 1 : 0);
}

export async function listAdminUsers(): Promise<AdminUser[]> {
  const response = await apiFetch('/api/admin/users');
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}


// สั่งหลายคนพร้อมกัน (B1): dryRun ตอบเหมือนสั่งจริงแต่ไม่เขียนอะไร ใช้เติมกล่องยืนยัน
export type BulkResult = {
  updated: AdminUser[];
  skipped: { id: number; display_name: string; reason: string }[];
  leaving?: Record<string, string>; // คำสั่งย้ายกลุ่มเท่านั้น: id ของคน → ชื่อกลุ่มที่จะออก
};

// ย้ายกลุ่มสั่งผ่าน bulk เท่านั้น (PATCH ไม่รับ) group_id null = ไม่มีกลุ่ม
export type BulkUpdate = AdminUserUpdate & { group_id?: number | null };

export async function bulkUpdateAdminUsers(userIds: number[], order: BulkUpdate, dryRun: boolean): Promise<BulkResult> {
  const response = await apiFetch('/api/admin/users/bulk', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...order, user_ids: userIds, dry_run: dryRun }),
  });
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}


// กลุ่มของผู้ใช้ (B3) คนหนึ่งอยู่ได้กลุ่มเดียว
export type AdminGroup = { id: number; name: string; members: number };

export async function listAdminGroups(): Promise<AdminGroup[]> {
  const response = await apiFetch('/api/admin/groups');
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}

// ไม่ส่ง id = สร้างกลุ่มใหม่ ส่ง id = เปลี่ยนชื่อ
export async function saveAdminGroup(name: string, id?: number): Promise<AdminGroup> {
  const response = await apiFetch(id === undefined ? '/api/admin/groups' : `/api/admin/groups/${id}`, {
    method: id === undefined ? 'POST' : 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  // 422 ของ pydantic เป็นรายการ ไม่ใช่ข้อความที่คนอ่าน
  if (response.status === 422) throw new Error('ชื่อกลุ่มต้องยาว 1 ถึง 80 ตัวอักษร และใช้ตัวอักษรที่มองเห็นได้');
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}

export async function deleteAdminGroup(id: number): Promise<void> {
  const response = await apiFetch(`/api/admin/groups/${id}`, { method: 'DELETE' });
  if (!response.ok) throw new Error(await responseDetail(response));
}


// ลบบัญชีถาวร (Q293): blockers = เหตุที่ลบไม่ได้, counts = สิ่งที่จะหายไปด้วย
export type UserDeletion = {
  blockers: string[];
  counts: { submissions: number; templates: number; comments: number; enrollments: number; drafts: number };
};

export async function previewUserDeletion(id: number): Promise<UserDeletion> {
  const response = await apiFetch(`/api/admin/users/${id}/deletion`);
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}

export async function deleteAdminUser(id: number): Promise<void> {
  const response = await apiFetch(`/api/admin/users/${id}`, { method: 'DELETE' });
  if (!response.ok) throw new Error(await responseDetail(response));
}


// ลบหลายบัญชี (B2): ดูก่อน (dry_run) ว่าใครจะถูกลบ ใครถูกข้าม และของรวมที่จะหาย
export type BulkDeletion = {
  deleted: { id: number; display_name: string; email: string }[];
  skipped: BulkResult['skipped'];
  counts: UserDeletion['counts'];
};

const postBulkDelete = (body: object): Promise<Response> =>
  apiFetch('/api/admin/users/bulk-delete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });

export async function previewBulkDeletion(userIds: number[]): Promise<BulkDeletion> {
  const response = await postBulkDelete({ user_ids: userIds, dry_run: true });
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}

// conflict: จำนวนที่ลบได้ไม่ตรงกับที่ยืนยันแล้ว (409) server ไม่ได้ลบใคร ต้องดูใหม่
export async function deleteAdminUsers(userIds: number[], expected: number): Promise<BulkDeletion | { conflict: string }> {
  const response = await postBulkDelete({ user_ids: userIds, expected });
  if (response.status === 409) return { conflict: await responseDetail(response) };
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}


export async function listAdminAuditLogs(limit = 200): Promise<AdminAuditLog[]> {
  const response = await apiFetch(`/api/admin/audit-logs?limit=${limit}`);
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}


export type AdminAuditLogQuery = {
  limit?: number;
  offset?: number;
  action?: string[];
  actionPrefix?: string[];
  q?: string;
};

export type AdminAuditLogPage = {
  items: AdminAuditLog[];
  // จำนวนแถวที่ตรงตัวกรองทั้งหมด (header X-Total-Count) ไม่ใช่แค่หน้านี้
  total: number;
};

export type AdminAuditActionCount = {
  action: string;
  count: number;
};


export async function listAdminAuditLogPage(query: AdminAuditLogQuery = {}): Promise<AdminAuditLogPage> {
  const params = new URLSearchParams();
  params.set('limit', String(query.limit ?? 100));
  params.set('offset', String(query.offset ?? 0));
  query.action?.forEach((value) => params.append('action', value));
  query.actionPrefix?.forEach((value) => params.append('action_prefix', value));
  if (query.q?.trim()) params.set('q', query.q.trim());
  const response = await apiFetch(`/api/admin/audit-logs?${params.toString()}`);
  if (!response.ok) throw new Error(await responseDetail(response));
  const items: AdminAuditLog[] = await response.json();
  return { items, total: pageTotal(response, query.offset ?? 0, query.limit ?? 100, items.length) };
}


export async function listAdminAuditActions(): Promise<AdminAuditActionCount[]> {
  const response = await apiFetch('/api/admin/audit-logs/actions');
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}


export async function updateAdminUser(
  userId: number,
  update: AdminUserUpdate,
): Promise<AdminUser> {
  const response = await apiFetch(`/api/admin/users/${userId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(update),
  });
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}


export type PlatformSettings = {
  trash_retention_days: number;
  grading_timeout_minutes: number;
  grading_concurrency: number;
  yolo_train_concurrency: number;
  reference_concurrency: number;
  train_epochs_max: number;
  train_image_size_max: number;
  train_batch_max: number;
  upload_file_mb: number;
  lesson_file_mb: number;
  lesson_dataset_mb: number;
  template_cover_mb: number;
};

export async function getPlatformSettings(): Promise<PlatformSettings> {
  const response = await apiFetch('/api/admin/settings');
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}

export async function updatePlatformSettings(update: PlatformSettings): Promise<PlatformSettings> {
  const response = await apiFetch('/api/admin/settings', {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(update),
  });
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}


export type TrashKind = 'course' | 'lesson' | 'lab';

export type TrashItem = {
  kind: TrashKind;
  id: number;
  name: string;
  context: string;
  deleted_by: string | null;
  reason: string | null;
  deleted_at: string;
  days_left: number;
};

export async function listTrash(): Promise<TrashItem[]> {
  const response = await apiFetch('/api/admin/trash');
  if (!response.ok) throw new Error(await responseDetail(response));
  return response.json();
}

export async function restoreTrashItem(kind: TrashKind, id: number): Promise<void> {
  const response = await apiFetch(`/api/admin/trash/${kind}/${id}/restore`, { method: 'POST' });
  if (!response.ok) throw new Error(await responseDetail(response));
}

export type TrashRef = { kind: TrashKind; id: number };

export type TrashCounts = {
  courses: number;
  lessons: number;
  labs: number;
  files: number;
  submissions: number;
  enrollments: number;
};

export type TrashPreview = {
  items: (TrashRef & { name: string; context: string; included_in: string | null; counts: TrashCounts })[];
  total: TrashCounts;
};

async function postTrashSelection(action: 'preview' | 'purge', items: TrashRef[]): Promise<Response> {
  const response = await apiFetch(`/api/admin/trash/${action}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ items: items.map(({ kind, id }) => ({ kind, id })) }),
  });
  if (!response.ok) throw new Error(await responseDetail(response));
  return response;
}

export async function previewTrashPurge(items: TrashRef[]): Promise<TrashPreview> {
  return (await postTrashSelection('preview', items)).json();
}

export async function purgeTrashItems(items: TrashRef[]): Promise<void> {
  await postTrashSelection('purge', items);
}
