// เข้าด้วยชื่อบัญชี (Q287, Q288) ใช้ตอนเปิดเว็บด้วย IP ซึ่ง Google login ใช้ไม่ได้
// ผู้ใช้ทั่วไปใส่แค่ชื่อที่ไม่ซ้ำ ส่วนบัญชีที่มีรหัสผ่าน เช่น admin server จะตอบ password_required แล้วเปิด popup
import { useState, type FormEvent } from 'react';

import { useAuth } from '../auth/AuthContext';
import { apiUrl } from '../lib/http';
import { Button, Modal } from '../platform/ui';


export default function NameLoginForm() {
  const { refresh } = useAuth();
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      // ไม่ใช้ apiFetch: 401 ที่นี่คือรหัสผิด ไม่ใช่ session หมดอายุ
      const response = await fetch(apiUrl('/api/auth/name/login'), {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(asking ? { name, password } : { name }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(typeof body.detail === 'string' ? body.detail : 'ใช้ชื่อนี้ไม่ได้ ลองชื่ออื่น');
      } else if (body.status === 'password_required') {
        setPassword('');
        setAsking(true);
      } else {
        await refresh(); // ได้ user แล้ว LoginPage พาไป next เอง
      }
    } catch {
      setError('เชื่อมต่อ server ไม่ได้ ลองอีกครั้ง');
    } finally {
      setBusy(false);
    }
  };

  const message = error && (
    <p className="auth-error" role="alert">
      {error}
    </p>
  );

  return (
    <>
      <form onSubmit={submit}>
        {!asking && message}
        <label className="field">
          ชื่อบัญชี
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
            autoComplete="username"
            maxLength={60}
            required
          />
        </label>
        <Button className="full" type="submit" disabled={busy}>
          เข้าใช้งาน
        </Button>
        <p className="login-hint">
          ครั้งแรกตั้งชื่อที่ไม่ซ้ำกับคนอื่น ครั้งต่อไปใช้ชื่อเดิมจากเบราว์เซอร์นี้ เปลี่ยนเครื่องหรือล้างข้อมูลเบราว์เซอร์แล้วจะกลับเข้าชื่อเดิมไม่ได้
        </p>
      </form>
      {asking && (
        <Modal
          title="ใส่รหัสผ่าน"
          subtitle={`บัญชี ${name.trim()}`}
          onClose={() => {
            setAsking(false);
            setError(null);
          }}
        >
          <form onSubmit={submit}>
            <div className="modal-body">
              {message}
              <label className="field">
                รหัสผ่าน
                <input
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  ref={focusOnOpen}
                  autoComplete="current-password"
                  maxLength={128}
                  required
                />
              </label>
            </div>
            <div className="modal-actions">
              <Button type="submit" disabled={busy}>
                เข้าสู่ระบบ
              </Button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}

// Modal ดึง focus ไปที่กรอบของตัวเองตอนเปิด จึงย้ายมาที่ช่องรหัสหลังจากนั้น
function focusOnOpen(input: HTMLInputElement | null) {
  if (input) requestAnimationFrame(() => input.focus());
}
