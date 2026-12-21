"""Create an account, or set a new password for one that exists (Q288).

    python -m server.set_password EMAIL [--admin] [--name NAME]

Asks for the password at the prompt; it is never an argument, so it stays out of the shell
history. Also how a forgotten password is reset. --admin makes the account an administrator;
without it the role of an existing account stays as it is.
"""
import argparse
import getpass
import sys

from pydantic import ValidationError
from sqlalchemy import select

from .database import SessionLocal
from .models import AuditLog, User
from .passwords import hash_password
from .schemas import PasswordRegister


def set_password(db, email: str, password: str, *, admin: bool = False, name: str | None = None) -> tuple[User, bool]:
    """Returns the account and whether it was created. The caller commits."""
    values = PasswordRegister(email=email, password=password, display_name=name or email.split("@")[0])
    user = db.scalar(select(User).where(User.email == values.email))
    created = user is None
    if created:
        user = User(
            provider="password",
            provider_subject=f"password:{values.email}",
            email=values.email,
            display_name=values.display_name,
        )
        db.add(user)
    elif user.provider == "system":
        raise ValueError("บัญชีของระบบตั้งรหัสผ่านไม่ได้")
    user.password_hash = hash_password(values.password)
    if admin:
        user.role = "admin"
    db.flush()
    db.add(AuditLog(
        actor_id=None,
        action="auth.password_set",
        target_type="user",
        target_id=str(user.id),
        details={"created": created, "admin": admin, "source": "command line"},
    ))
    return user, created


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m server.set_password")
    parser.add_argument("email")
    parser.add_argument("--admin", action="store_true")
    parser.add_argument("--name")
    args = parser.parse_args()

    password = getpass.getpass("รหัสผ่านใหม่ (อย่างน้อย 8 ตัว): ")
    if password != getpass.getpass("พิมพ์อีกครั้ง: "):
        print("รหัสผ่านสองครั้งไม่ตรงกัน ยังไม่ได้บันทึก", file=sys.stderr)
        return 1
    with SessionLocal() as db:
        try:
            user, created = set_password(db, args.email, password, admin=args.admin, name=args.name)
        except ValidationError as exc:
            # Never print the error itself: it repeats the password.
            fields = ", ".join(str(error["loc"][0]) for error in exc.errors())
            print(f"ค่าไม่ถูกต้อง: {fields} ยังไม่ได้บันทึก", file=sys.stderr)
            return 1
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 1
        db.commit()
        print(f"{'สร้างบัญชีแล้ว' if created else 'ตั้งรหัสผ่านใหม่แล้ว'}: {user.email} (role {user.role})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
