// ส่วนที่ Dashboard 3 แบบใช้ร่วมกัน (T17): Stat ของ mockup
import type { ComponentType, ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';

export function Stat({
  label,
  value,
  icon: Icon,
  note,
  to,
}: {
  label: string;
  value: ReactNode;
  icon: ComponentType<{ size?: number }>;
  note?: string;
  /** R17: ตัวเลขพาไปหน้าที่จัดการเรื่องนั้น */
  to?: string;
}) {
  const body = (
    <>
      <span>
        <Icon size={19} />
        {label}
      </span>
      <strong>{value}</strong>
      {note && <small className="muted">{note}</small>}
    </>
  );
  return to ? (
    <Link className="panel overview-stat linked" to={to}>
      {body}
      <ArrowRight className="overview-stat-go" size={16} aria-hidden="true" />
    </Link>
  ) : (
    <div className="panel overview-stat">{body}</div>
  );
}
