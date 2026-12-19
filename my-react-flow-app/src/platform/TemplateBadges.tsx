// ป้ายการมองเห็นของ template (VisibilityBadge ของ mockup) และตัวย่อชื่อเจ้าของ
import { Globe2, LockKeyhole, ShieldCheck, Workflow } from 'lucide-react';

import { Badge } from './ui';
import type { TemplateKind } from './templateAccess';

export function VisibilityBadge({ kind }: { kind: TemplateKind }) {
  return (
    <Badge tone={kind === 'official' ? 'blue' : kind === 'public' ? 'teal' : 'amber'}>
      {kind === 'official' ? <ShieldCheck size={12} /> : kind === 'public' ? <Globe2 size={12} /> : <LockKeyhole size={12} />}{' '}
      {kind === 'official' ? 'ทางการ' : kind === 'public' ? 'สาธารณะ' : 'ส่วนตัว'}
    </Badge>
  );
}

// redesign R12 (ผู้ใช้เลือกแบบ A 20 ธ.ค.): Template ที่ไม่มีภาพปกแสดงเป็นเฟรมฟิล์มว่าง เลขเฟรมกับชื่อย่อ ไม่แตะ server
// ชื่อย่อเอาแค่อักษรละตินหรือตัวเลขตัวแรกของแต่ละคำ (Martian Mono ไม่มีอักษรไทย) ไม่มีเลยใช้ไอคอน workflow แทน
export function TemplateFrame({ name, frame }: { name: string; frame?: number }) {
  const initials = name
    .split(/\s+/)
    .map((word) => /^[A-Za-z0-9]/.exec(word)?.[0] ?? '')
    .join('')
    .slice(0, 3)
    .toUpperCase();
  return (
    <span className="template-frame" aria-hidden="true">
      <span className="template-frame-inner">
        {frame !== undefined && <span className="template-frame-edge">{String(frame).padStart(2, '0')}</span>}
        <span className="template-frame-edge right">VIPER</span>
        {initials ? <span className="template-frame-initials">{initials}</span> : <Workflow size={36} />}
      </span>
    </span>
  );
}

export function Avatar({ name }: { name: string }) {
  return <span className="mini-avatar">{name.slice(0, 2).toUpperCase()}</span>;
}
