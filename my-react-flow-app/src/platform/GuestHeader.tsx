// header ของผู้เยี่ยมชม (ย้ายจาก GuestHeader ใน mockup) ลิงก์ที่ไม่ใช่หน้าแรกพาไป Login พร้อม next
import { useEffect, useRef, useState } from 'react';
import { Link, NavLink } from 'react-router-dom';
import { LogIn, Menu, Moon, Sun, UserRound, X } from 'lucide-react';

import { loginPathFor } from './safeNext';
import type { PlatformTheme } from './theme';
import { cx } from './ui';

const GUEST_NAV = [
  { to: '/', label: 'Dashboard', end: true },
  { to: '/courses', label: 'Courses' },
  { to: '/templates', label: 'Templates' },
  { to: '/lab', label: 'Lab' },
] as const;

export function GuestHeader({ theme, onToggleTheme }: { theme: PlatformTheme; onToggleTheme: () => void }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const menu = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const close = (event: PointerEvent) => {
      if (!menu.current?.contains(event.target as Node)) setMenuOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMenuOpen(false);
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

  return (
    <>
      <a href="#main" className="skip-link">
        ข้ามไปเนื้อหา
      </a>
      <header className="global-header platform-header guest-header">
        <Link className="brand" to="/" aria-label="VIPER หน้าหลัก">
          <span className="header-wordmark">VIPER</span>
          <span className="header-brand-caption">
            <strong>Image Processing</strong>
            <small>Learning Platform</small>
          </span>
        </Link>
        <nav id="global-nav" className={cx('global-nav', navOpen && 'open')} aria-label="เมนูหลัก" onClick={() => setNavOpen(false)}>
          {GUEST_NAV.map((item) =>
            // 23 พ.ย. (ผู้ใช้สั่ง): Dashboard, Courses, Templates เปิดได้โดยไม่ login ; Lab พาไป /login?next=/lab
            item.to !== '/lab' ? (
              <NavLink key={item.label} to={item.to} end={item.to === '/'} className={({ isActive }) => cx(isActive && 'active')}>
                {item.label}
              </NavLink>
            ) : (
              <Link key={item.label} to={loginPathFor(item.to)}>
                {item.label}
              </Link>
            ),
          )}
        </nav>
        <div className="header-tools">
          <button
            type="button"
            className="icon-btn theme-btn"
            aria-label={theme === 'dark' ? 'ใช้ธีมสว่าง' : 'ใช้ธีมมืด'}
            onClick={onToggleTheme}
          >
            {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          <Link className="btn primary guest-login-button" to="/login">
            Sign in
          </Link>
          <div ref={menu} className="account-anchor">
            <button
              type="button"
              className="avatar guest-avatar"
              aria-label="เมนูโปรไฟล์"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen(!menuOpen)}
            >
              <UserRound size={18} />
            </button>
            {menuOpen && (
              <div className="account-menu guest-account-menu">
                <strong>ยินดีต้อนรับสู่ VIPER</strong>
                <small>คุณยังไม่ได้เข้าสู่ระบบ</small>
                <Link to={loginPathFor('/profile')} onClick={() => setMenuOpen(false)}>
                  <UserRound size={16} />
                  โปรไฟล์
                </Link>
                <Link to="/login" onClick={() => setMenuOpen(false)}>
                  <LogIn size={16} />
                  เข้าสู่ระบบ
                </Link>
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
    </>
  );
}
