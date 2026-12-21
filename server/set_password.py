"""Create the admin account, or set a new password for an account (Q288).

    python -m server.set_password admin              creates it the first time
    python -m server.set_password "account name"     an account that exists

Asks for the password at the prompt; it is never an argument, so it stays out of the shell
history. An account with a password can sign in from any browser.
"""
import argparse
import getpass
import sys

from sqlalchemy import select

from .database import SessionLocal
from .models import AuditLog, User
from .name_login import ADMIN_NAME, hash_password, name_email, name_key, name_subject

MIN_PASSWORD, MAX_PASSWORD = 8, 128  # the upper limit is NameLogin.password in schemas.py


def set_password(db, name: str, password: str) -> tuple[User, bool]:
    """Returns the account and whether it was created. The caller commits."""
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise ValueError(f"รหัสผ่านต้องยาว {MIN_PASSWORD} ถึง {MAX_PASSWORD} ตัว")
    user = db.scalar(select(User).where(User.provider_subject == name_subject(name)))
    created = user is None
    if created:
        if name_key(name) != ADMIN_NAME:
            raise ValueError("ไม่พบบัญชีชื่อนี้")
        user = User(
            provider="name",
            provider_subject=name_subject(name),
            email=name_email(name),
            display_name=ADMIN_NAME,
            role="admin",
        )
        db.add(user)
    user.password_hash = hash_password(password)
    db.flush()
    db.add(AuditLog(
        actor_id=None,
        action="auth.password_set",
        target_type="user",
        target_id=str(user.id),
        details={"created": created, "source": "command line"},
    ))
    return user, created


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m server.set_password")
    parser.add_argument("name")
    args = parser.parse_args()

    password = getpass.getpass(f"รหัสผ่านใหม่ (อย่างน้อย {MIN_PASSWORD} ตัว): ")
    if password != getpass.getpass("พิมพ์อีกครั้ง: "):
        print("รหัสผ่านสองครั้งไม่ตรงกัน ยังไม่ได้บันทึก", file=sys.stderr)
        return 1
    with SessionLocal() as db:
        try:
            user, created = set_password(db, args.name, password)
        except ValueError as exc:
            print(f"{exc} ยังไม่ได้บันทึก", file=sys.stderr)
            return 1
        db.commit()
        print(f"{'สร้างบัญชีแล้ว' if created else 'ตั้งรหัสผ่านใหม่แล้ว'}: {user.display_name} (role {user.role})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
