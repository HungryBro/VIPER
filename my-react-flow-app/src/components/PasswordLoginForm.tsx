// login และสมัครด้วยอีเมลกับรหัสผ่าน (Q287, Q288) ใช้ตอนเปิดเว็บด้วย IP ซึ่ง Google login ใช้ไม่ได้
import { useState, type FormEvent } from 'react';

import { useAuth } from '../auth/AuthContext';
import { apiUrl } from '../lib/http';
import { Button } from '../platform/ui';

const MIN_PASSWORD = 8; // เท่ากับ PasswordRegister ใน server/schemas.py


export default function PasswordLoginForm() {
  const { refresh } = useAuth();
  const [signUp, setSignUp] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (signUp && form.get('password') !== form.get('confirm')) {
      setError('รหัสผ่านสองช่องไม่ตรงกัน');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      // ไม่ใช้ apiFetch: 401 ที่นี่คือรหัสผิด ไม่ใช่ session หมดอายุ
      const response = await fetch(apiUrl(`/api/auth/password/${signUp ? 'register' : 'login'}`), {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email: form.get('email'),
          password: form.get('password'),
          ...(signUp ? { display_name: form.get('display_name') } : {}),
        }),
      });
      if (response.ok) {
        await refresh(); // ได้ user แล้ว LoginPage พาไป next เอง
        return;
      }
      const { detail } = await response.json().catch(() => ({ detail: null }));
      setError(typeof detail === 'string' ? detail : 'ข้อมูลไม่ถูกต้อง ตรวจอีเมล ชื่อ และรหัสผ่านอีกครั้ง');
    } catch {
      setError('เชื่อมต่อ server ไม่ได้ ลองอีกครั้ง');
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit}>
      {error && (
        <p className="auth-error" role="alert">
          {error}
        </p>
      )}
      {signUp && (
        <label className="field">
          ชื่อที่แสดง
          <input name="display_name" autoComplete="name" maxLength={255} required />
        </label>
      )}
      <label className="field">
        อีเมล
        <input name="email" type="email" autoComplete="username" maxLength={320} required />
      </label>
      <label className="field">
        {signUp ? `รหัสผ่าน (อย่างน้อย ${MIN_PASSWORD} ตัว)` : 'รหัสผ่าน'}
        <input
          name="password"
          type="password"
          autoComplete={signUp ? 'new-password' : 'current-password'}
          minLength={signUp ? MIN_PASSWORD : undefined}
          maxLength={128}
          required
        />
      </label>
      {signUp && (
        <label className="field">
          ยืนยันรหัสผ่าน
          <input name="confirm" type="password" autoComplete="new-password" maxLength={128} required />
        </label>
      )}
      <Button className="full" type="submit" disabled={busy}>
        {signUp ? 'สมัครใช้งาน' : 'เข้าสู่ระบบ'}
      </Button>
      <p className="login-switch">
        {signUp ? 'มีบัญชีแล้ว?' : 'ยังไม่มีบัญชี?'}{' '}
        <button
          type="button"
          className="text-btn"
          onClick={() => {
            setSignUp(!signUp);
            setError(null);
          }}
        >
          {signUp ? 'เข้าสู่ระบบ' : 'สมัครใช้งาน'}
        </button>
      </p>
    </form>
  );
}
