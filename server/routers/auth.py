from authlib.integrations.base_client.errors import OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import get_authenticated_user, oauth, require_active_user, sync_google_user, utc_now
from ..config import settings
from ..database import get_db
from ..models import AuditLog, User
from ..passwords import failure_limit, hash_password, verify_password
from ..schemas import PasswordLogin, PasswordRegister, UserPublic


router = APIRouter(prefix="/api/auth", tags=["authentication"])


@router.get("/google/login")
async def google_login(request: Request):
    if not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google SSO is not configured",
        )

    redirect_uri = f"{settings.backend_url}/api/auth/google/callback"
    return await oauth.google.authorize_redirect(request, redirect_uri)


@router.get("/google/callback")
async def google_callback(request: Request, db: Session = Depends(get_db)):
    try:
        token = await oauth.google.authorize_access_token(request)
    except OAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google authentication failed",
        ) from exc

    user_info = token.get("userinfo")
    if not user_info:
        user_info = await oauth.google.parse_id_token(request, token)

    user = sync_google_user(db, dict(user_info or {}))
    db.add(
        AuditLog(
            actor=user,
            action="auth.login",
            target_type="user",
            target_id=str(user.id),
            details={"provider": "google"},
            request_path=str(request.url.path),
            status_code=status.HTTP_302_FOUND,
        )
    )
    db.commit()
    db.refresh(user)

    request.session.clear()
    request.session["user_id"] = user.id
    return RedirectResponse(url=settings.frontend_url, status_code=status.HTTP_302_FOUND)


@router.get("/providers")
def login_providers() -> dict[str, bool]:
    """Which ways to sign in the login page shows."""
    return {"google": settings.google_login, "password": settings.password_login}


def _require_password_login() -> None:
    if not settings.password_login:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


def _start_password_session(request: Request, db: Session, user: User, action: str) -> dict[str, str]:
    user.last_login_at = utc_now()
    db.add(
        AuditLog(
            actor_id=user.id,
            action=action,
            target_type="user",
            target_id=str(user.id),
            details={"provider": "password"},
            request_path=str(request.url.path),
            status_code=status.HTTP_200_OK,
        )
    )
    db.commit()
    request.session.clear()
    request.session["user_id"] = user.id
    return {"status": "ok"}


@router.post("/password/register", dependencies=[Depends(_require_password_login)])
def password_register(payload: PasswordRegister, request: Request, db: Session = Depends(get_db)):
    """Open sign-up (Q288): always an ordinary user; an admin changes the role afterwards."""
    taken = HTTPException(status_code=status.HTTP_409_CONFLICT, detail="อีเมลนี้ใช้สมัครไม่ได้ หรือมีบัญชีอยู่แล้ว")
    # The email is not verified, so an administrator's address must not be claimed here.
    if payload.email in settings.admin_emails or db.scalar(select(User.id).where(User.email == payload.email)):
        raise taken
    user = User(
        provider="password",
        provider_subject=f"password:{payload.email}",
        email=payload.email,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:  # the same email signed up at the same moment
        db.rollback()
        raise taken from exc
    return _start_password_session(request, db, user, action="auth.register")


@router.post("/password/login", dependencies=[Depends(_require_password_login)])
def password_login(payload: PasswordLogin, request: Request, db: Session = Depends(get_db)):
    if not failure_limit.start(payload.email):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="ใส่รหัสผ่านผิดหลายครั้ง ลองใหม่ในอีก 15 นาที",
        )
    user = db.scalar(select(User).where(User.email == payload.email))
    if not verify_password(payload.password, user.password_hash if user else None):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="อีเมลหรือรหัสผ่านไม่ถูกต้อง")
    failure_limit.clear(payload.email)
    return _start_password_session(request, db, user, action="auth.login")


@router.get("/me", response_model=UserPublic)
def current_user(user: User = Depends(require_active_user)):
    return user


@router.post("/logout")
def logout(
    request: Request,
    user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
):
    db.add(
        AuditLog(
            actor_id=user.id,
            action="auth.logout",
            target_type="user",
            target_id=str(user.id),
            details={},
            request_path=str(request.url.path),
            status_code=status.HTTP_200_OK,
        )
    )
    db.commit()
    request.session.clear()
    return {"status": "ok"}
