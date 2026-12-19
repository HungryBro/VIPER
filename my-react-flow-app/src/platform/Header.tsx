// header ของแพลตฟอร์ม (ย้ายจาก PlatformHeader ใน mockup) เมนูตามสิทธิ์จริงจาก useAuth()
import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { Bell, LogOut, Menu, Moon, Sun, UserRound, Users, X } from 'lucide-react';

import { useAuth } from '../auth/AuthContext';
import AdminUserPanel from '../components/AdminUserPanel';
import { listTrash } from '../lib/adminApi';
import { listNotifications } from '../lib/learningApi';
import { isAdmin, navItemsFor, roleLabel } from './permissions';
import type { PlatformTheme } from './theme';
import { TRASH_CHANGED } from './trashEvents';
import { useLoaded } from './useLoaded';
import { Badge, Empty, cx, time } from './ui';

// แผง Admin Control Center เดิม (AdminUserPanel) ซ่อนไว้ ผู้ใช้สั่งเอาออก 27 พ.ย. 2569 เพราะหน้า /users และ /logs ทำได้ครบแล้ว
// โค้ดของแผงยังอยู่ เปิดกลับได้ด้วยค่านี้
const SHOW_LEGACY_ADMIN_PANEL: boolean = false;

const isInternalPath =(to: string): boolean => to.startsWith('/') && !to.startsWith('//') && !to.startsWith('/\\');

export function Header({ theme, onToggleTheme }: { theme: PlatformTheme; onToggleTheme: () => void }) {
  const { user, logout } = useAuth();
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [adminPanelOpen, setAdminPanelOpen] = useState(false);
  // การแจ้งเตือนมาจาก learningApi เท่านั้น (T20) ตอนนี้ว่าง; readIds เก็บเฉพาะในหน้านี้จนกว่าจะมี API บันทึกสถานะอ่าน
  const notifications = useLoaded(listNotifications, 'โหลดการแจ้งเตือนไม่สำเร็จ');
  const [readIds, setReadIds] = useState<string[]>([]);
  const popup = useRef<HTMLDivElement>(null);
  const accountPopup = useRef<HTMLDivElement>(null);
  // ป้ายจำนวนบนเมนูถังขยะ (T12) นับใหม่เมื่อเปลี่ยนหน้าหรือกู้คืน โหลดไม่สำเร็จก็คงค่าเดิมไว้
  const [trashCount, setTrashCount] = useState(0);
  const admin = isAdmin(user);
  useEffect(() => {
    if (!admin) return;
    let active = true;
    const load = () => {
      listTrash()
        .then((items) => active && setTrashCount(items.length))
        .catch(() => undefined);
    };
    load();
    window.addEventListener(TRASH_CHANGED, load);
    return () => {
      active = false;
      window.removeEventListener(TRASH_CHANGED, load);
    };
  }, [admin, pathname]);

  useEffect(() => {
    const close = (event: PointerEvent) => {
      const target = event.target as Node;
      if (!popup.current?.contains(target)) setNotificationsOpen(false);
      if (!accountPopup.current?.contains(target)) setAccountOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setNotificationsOpen(false);
        setAccountOpen(false);
        setNavOpen(false);
      }
    };
    document.addEventListener('pointerdown', close);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', close);
      document.removeEventListener('keydown', escape);
    };
  }, []);

  if (!user) return null;
  const nav = navItemsFor(user);
  // หน้าแรกของรายการ (data.next ใช้ต่อเมื่อมีระบบแจ้งเตือนและปุ่มโหลดเพิ่ม)
  const allNotifications = (notifications.data?.items ?? []).map((item) => ({ ...item, read: item.read || readIds.includes(item.id) }));
  const unread = allNotifications.filter((item) => !item.read).length;
  const shownNotifications = unreadOnly ? allNotifications.filter((item) => !item.read) : allNotifications;
  const initials = user.display_name.slice(0, 2).toUpperCase();

  return (
    <>
      <a href="#main" className="skip-link">
        ข้ามไปเนื้อหา
      </a>
      <header className="global-header platform-header">
        <Link className="brand" to="/" aria-label="VIPER หน้าหลัก">
          <span className="header-wordmark">VIPER</span>
          <span className="header-brand-caption">
            <strong>Image Processing</strong>
            <small>Learning Platform</small>
          </span>
        </Link>
        <nav id="global-nav" className={cx('global-nav', navOpen && 'open')} aria-label="เมนูหลัก" onClick={() => setNavOpen(false)}>
          {nav.map((item) => (
            <NavLink
              key={item.label}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                cx(
                  (item.activeWhen
                    ? item.activeWhen(pathname, search)
                    : isActive || item.activePrefixes?.some((prefix) => pathname.startsWith(prefix))) && 'active',
                )
              }
            >
              {item.label}
              {item.to === '/admin/trash' && admin && trashCount > 0 && <Badge tone="amber">{trashCount}</Badge>}
            </NavLink>
          ))}
        </nav>
        <div className="header-tools">
          <button
            type="button"
            className="icon-btn theme-btn"
            onClick={onToggleTheme}
            aria-label={theme === 'dark' ? 'ใช้ธีมสว่าง' : 'ใช้ธีมมืด'}
          >
            {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          <div className="notification-anchor" ref={popup}>
            <button
              type="button"
              className={cx('icon-btn notification-bell', notificationsOpen && 'active')}
              aria-label={`การแจ้งเตือน ${unread} รายการยังไม่อ่าน`}
              aria-expanded={notificationsOpen}
              onClick={() => {
                setNotificationsOpen(!notificationsOpen);
                setAccountOpen(false);
              }}
            >
              <Bell size={19} />
              {unread > 0 && <span className="notification-count">{unread > 9 ? '9+' : unread}</span>}
            </button>
            {notificationsOpen && (
              <section className="notification-popup" aria-label="รายการแจ้งเตือน">
                <header>
                  <h2>การแจ้งเตือน</h2>
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() => setNotificationsOpen(false)}
                    aria-label="ปิดการแจ้งเตือน"
                  >
                    <X size={17} />
                  </button>
                </header>
                <div className="notification-toolbar">
                  <button type="button" className={unreadOnly ? '' : 'active'} onClick={() => setUnreadOnly(false)}>
                    ทั้งหมด
                  </button>
                  <button
                    type="button"
                    className={unreadOnly ? 'active' : ''}
                    onClick={() => setUnreadOnly(true)}
                    aria-label={`ยังไม่อ่าน ${unread} รายการ`}
                  >
                    ยังไม่อ่าน
                    {unread > 0 && (
                      <span className="unread-dot" aria-hidden="true">
                        {unread > 9 ? '9+' : unread}
                      </span>
                    )}
                  </button>
                  <button
                    type="button"
                    className="text-btn"
                    disabled={!unread}
                    onClick={() => setReadIds(allNotifications.map((item) => item.id))}
                  >
                    อ่านทั้งหมด
                  </button>
                </div>
                <div className="notification-list">
                  {notifications.error && <div className="validation-message" role="alert">{notifications.error}</div>}
                  {shownNotifications.map((item) => (
                    <button
                      type="button"
                      key={item.id}
                      className={cx('notification-item', !item.read && 'unread')}
                      onClick={() => {
                        setReadIds((ids) => [...ids, item.id]);
                        setNotificationsOpen(false);
                        // ปลายทางมาจาก server: ไปเฉพาะ path ภายในแอป ("/..." ไม่ใช่ "//host" หรือ URL ภายนอก)
                        if (isInternalPath(item.to)) navigate(item.to);
                      }}
                    >
                      <span className="notification-symbol">
                        <Bell size={16} />
                      </span>
                      <span>
                        <strong>{item.title}</strong>
                        <p>{item.description}</p>
                        <small>{time(item.at)}</small>
                      </span>
                      {!item.read && <span className="tiny-dot" />}
                    </button>
                  ))}
                  {!notifications.error && !shownNotifications.length && (
                    <Empty icon={Bell} title="ไม่มีการแจ้งเตือน">
                      รายการใหม่จะปรากฏเมื่อมีฟีดแบค ความคิดเห็น หรือการจัดการที่เกี่ยวข้อง
                    </Empty>
                  )}
                </div>
              </section>
            )}
          </div>
          <div className="account-anchor" ref={accountPopup}>
            <button
              type="button"
              className={cx('avatar', pathname === '/profile' && 'selected')}
              aria-label="เมนูบัญชี"
              aria-expanded={accountOpen}
              onClick={() => {
                setAccountOpen(!accountOpen);
                setNotificationsOpen(false);
              }}
            >
              {user.avatar_url ? (
                <img
                  src={user.avatar_url}
                  alt=""
                  referrerPolicy="no-referrer"
                  style={{ width: '100%', height: '100%', borderRadius: '50%', objectFit: 'cover' }}
                />
              ) : (
                initials
              )}
            </button>
            {accountOpen && (
              <div className="account-menu">
                <strong>{user.display_name}</strong>
                <small>{user.email}</small>
                <Badge tone="blue">{roleLabel(user)}</Badge>
                <Link to="/profile" onClick={() => setAccountOpen(false)}>
                  <UserRound size={16} />
                  โปรไฟล์และผลงาน
                </Link>
                {SHOW_LEGACY_ADMIN_PANEL && isAdmin(user) && (
                  <button
                    type="button"
                    onClick={() => {
                      setAccountOpen(false);
                      setAdminPanelOpen(true);
                    }}
                  >
                    <Users size={16} />
                    จัดการผู้ใช้ (แผงเดิม)
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setAccountOpen(false);
                    // ออกจากระบบแล้วกลับหน้าแรก (ไม่ให้ RequireAuth พาไป /login?next=หน้าเดิม)
                    // ถ้า POST /api/auth/logout ล้ม AuthContext ล้าง user แล้ว ก็ยังกลับหน้าแรกเหมือนกัน
                    // ไป "/" (หน้าสาธารณะ) ก่อนล้าง user: ถ้าล้างก่อน RequireAuth ของหน้าปัจจุบันจะพาไป /login?next= ก่อน navigate
                    // flushSync: ให้ React render "/" เสร็จก่อน (ไม่อย่างนั้น setUser(null) อาจถึงก่อนแล้วยังไปหน้า login)
                    navigate('/', { replace: true, flushSync: true });
                    void logout().catch(() => undefined);
                  }}
                >
                  <LogOut size={16} />
                  ออกจากระบบ
                </button>
              </div>
            )}
          </div>
          {/* redesign R14: จอแคบ (≤ 699px) เมนูหลักพับเป็นปุ่มนี้ แทนการเลื่อนแนวนอน ; จอกว้างซ่อนปุ่มด้วย CSS */}
          <button
            type="button"
            className="icon-btn nav-toggle"
            aria-expanded={navOpen}
            aria-controls="global-nav"
            aria-label={navOpen ? 'ปิดเมนูหลัก' : 'เปิดเมนูหลัก'}
            onClick={() => setNavOpen((open) => !open)}
          >
            {navOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
        </div>
      </header>
      {SHOW_LEGACY_ADMIN_PANEL && isAdmin(user) && (
        <AdminUserPanel open={adminPanelOpen} currentUserId={user.id} onClose={() => setAdminPanelOpen(false)} />
      )}
    </>
  );
}
