from authlib.integrations.base_client.errors import OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import get_authenticated_user, oauth, require_active_user, sync_google_user, utc_now
from ..config import settings
from ..database import get_db
from ..models import AuditLog, User
from ..name_login import (
    ADMIN_NAME, failure_limit, name_email, name_key, name_subject, owned_accounts, remember_account, verify_password,
)
from ..schemas import NameLogin, UserPublic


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
    return {"google": settings.google_login, "name": settings.name_login}


def _create_named_user(db: Session, name: str) -> User:
    """A new name: always an ordinary user (Q288); an admin changes the rights afterwards."""
    taken = HTTPException(status_code=status.HTTP_409_CONFLICT, detail="ชื่อนี้มีคนใช้แล้ว ลองชื่ออื่น")
    if name_key(name) == ADMIN_NAME:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="ยังไม่ได้สร้างบัญชี admin")
    # Accounts that came from Google keep their names too.
    if name_email(name) in settings.admin_emails or db.scalar(
        select(User.id).where(func.lower(User.display_name) == name.lower()).limit(1)
    ):
        raise taken
    user = User(provider="name", provider_subject=name_subject(name), email=name_email(name), display_name=name)
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:  # the same name was taken at the same moment
        db.rollback()
        raise taken from exc
    return user


@router.post("/name/login")
def name_login(payload: NameLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    """Sign in by account name. {"status": "password_required"} asks the page for the password."""
    if not settings.name_login:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

    action = "auth.login"
    user = db.scalar(select(User).where(User.provider_subject == name_subject(payload.name)))
    if user is None:
        user = _create_named_user(db, payload.name)
        action = "auth.register"
    elif user.password_hash:
        if payload.password is None:
            return {"status": "password_required"}
        if not failure_limit.start(user.id):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="ใส่รหัสผ่านผิดหลายครั้ง ลองใหม่ในอีก 15 นาที",
            )
        if not verify_password(payload.password, user.password_hash):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="รหัสผ่านไม่ถูกต้อง")
        failure_limit.clear(user.id)
    elif user.role == "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="บัญชีผู้ดูแลต้องตั้งรหัสผ่านก่อน")
    elif user.id not in owned_accounts(request):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="ชื่อนี้มีคนใช้แล้ว ลองชื่ออื่น ถ้าเป็นชื่อของคุณ ให้เข้าจากเบราว์เซอร์เดิมที่ใช้ครั้งแรก",
        )

    user.last_login_at = utc_now()
    db.add(
        AuditLog(
            actor_id=user.id,
            action=action,
            target_type="user",
            target_id=str(user.id),
            details={"provider": "name"},
            request_path=str(request.url.path),
            status_code=status.HTTP_200_OK,
        )
    )
    db.commit()
    if not user.password_hash:
        remember_account(request, response, user.id)
    request.session.clear()
    request.session["user_id"] = user.id
    return {"status": "ok"}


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
