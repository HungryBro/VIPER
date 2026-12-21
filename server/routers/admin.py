from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from .. import grading_runner, platform_settings, reference_runner, trash, user_delete
from ..auth import require_admin, utc_now
from ..config import settings
from ..database import get_db
from ..models import AuditLog, PlatformSetting, Template, User
from . import detection
from ..schemas import (
    AdminAuditActionCount,
    AdminAuditLogPublic,
    AdminSettings,
    AdminSettingsUpdate,
    AdminTemplateCommentsUpdate,
    AdminUserDeletion,
    AdminUserPublic,
    AdminUserUpdate,
    TemplateSummary,
)


router = APIRouter(prefix="/api/admin", tags=["administration"])


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _add_admin_audit(
    db: Session,
    *,
    admin_id: int,
    action: str,
    target_type: str,
    target_id: int | str,
    details: dict,
    request: Request,
) -> None:
    db.add(
        AuditLog(
            actor_id=admin_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            details=details,
            request_path=str(request.url.path),
            status_code=status.HTTP_200_OK,
        )
    )


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/audit-logs", response_model=list[AdminAuditLogPublic])
def list_audit_logs(
    response: Response,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    action: list[str] | None = Query(default=None),
    action_prefix: list[str] | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    # รูปแบบ response ยังเป็น list เดิม ยอดรวมที่ตรงตัวกรองส่งทาง header X-Total-Count
    conditions = []
    if action:
        conditions.append(AuditLog.action.in_(action))
    if action_prefix:
        conditions.append(
            or_(*[AuditLog.action.like(f"{_escape_like(prefix)}%", escape="\\") for prefix in action_prefix])
        )
    term = (q or "").strip()
    if term:
        pattern = f"%{_escape_like(term)}%"
        conditions.append(
            or_(
                AuditLog.action.ilike(pattern, escape="\\"),
                AuditLog.target_type.ilike(pattern, escape="\\"),
                AuditLog.target_id.ilike(pattern, escape="\\"),
                AuditLog.request_path.ilike(pattern, escape="\\"),
                AuditLog.actor.has(
                    or_(
                        User.display_name.ilike(pattern, escape="\\"),
                        User.email.ilike(pattern, escape="\\"),
                    )
                ),
            )
        )

    total = db.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    response.headers["X-Total-Count"] = str(total)
    return db.scalars(
        select(AuditLog)
        .options(joinedload(AuditLog.actor))
        .where(*conditions)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()


@router.get("/audit-logs/actions", response_model=list[AdminAuditActionCount])
def list_audit_actions(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(AuditLog.action, func.count(AuditLog.id))
        .group_by(AuditLog.action)
        .order_by(AuditLog.action)
    ).all()
    return [{"action": name, "count": count} for name, count in rows]


@router.get("/settings", response_model=AdminSettings)
def get_platform_settings(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return platform_settings.read(db)


@router.patch("/settings", response_model=AdminSettings)
def update_platform_settings(
    payload: AdminSettingsUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    current = platform_settings.read(db)
    changes = {
        name: {"from": current[name], "to": value}
        for name, value in payload.model_dump(exclude_unset=True).items()
        if value != current[name]
    }
    if changes:
        for name, change in changes.items():
            db.merge(PlatformSetting(key=name, value=change["to"]))
        _add_admin_audit(
            db,
            admin_id=admin.id,
            action="settings.update",
            target_type="platform_settings",
            target_id="platform",
            details=changes,
            request=request,
        )
        db.commit()
        if "grading_concurrency" in changes:
            grading_runner.slots_changed()
        if "yolo_train_concurrency" in changes:
            detection.train_slots.changed()
        if "reference_concurrency" in changes:
            reference_runner.slots.changed()
    return platform_settings.read(db)


@router.get("/users", response_model=list[AdminUserPublic])
def list_users(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return db.scalars(select(User).order_by(User.created_at.desc(), User.id.desc())).all()


@router.patch("/users/{user_id}", response_model=AdminUserPublic)
def update_user_access(
    user_id: int,
    payload: AdminUserUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    if target.provider == "system":
        # The system account (VIPER Official, owner of the Official templates)
        # is not a person: its role, status and teaching flag never change.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The system account cannot be changed",
        )

    requested = payload.model_fields_set
    if not requested:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one access field is required",
        )

    if "banned_until" in requested and payload.status != "banned":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="banned_until requires status='banned'",
        )

    protected_admin = target.email.lower() in settings.admin_emails
    if payload.role == "user" and (target.id == admin.id or protected_admin):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bootstrap or current administrator cannot be demoted",
        )
    if payload.status == "banned" and (target.id == admin.id or protected_admin):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bootstrap or current administrator cannot be banned",
        )

    if payload.role is not None and payload.role != target.role:
        previous_role = target.role
        target.role = payload.role
        _add_admin_audit(
            db,
            admin_id=admin.id,
            action="permission.role_update",
            target_type="user",
            target_id=target.id,
            details={"role": {"from": previous_role, "to": payload.role}},
            request=request,
        )

    if "can_teach" in requested:
        if payload.can_teach is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="can_teach must be true or false",
            )
        # Unlike role, can_teach cannot lock an administrator out, so an admin
        # may change it on any account, including their own.
        if payload.can_teach != target.can_teach:
            previous_can_teach = target.can_teach
            target.can_teach = payload.can_teach
            _add_admin_audit(
                db,
                admin_id=admin.id,
                action="permission.can_teach_update",
                target_type="user",
                target_id=target.id,
                details={"can_teach": {"from": previous_can_teach, "to": payload.can_teach}},
                request=request,
            )

    if payload.status == "banned":
        if payload.banned_until is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="A temporary ban requires banned_until",
            )
        if payload.banned_until.tzinfo is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="banned_until must include a timezone",
            )

        banned_until = payload.banned_until.astimezone(timezone.utc)
        if banned_until <= utc_now():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="banned_until must be in the future",
            )

        previous_status = target.status
        previous_until = target.banned_until
        target.status = "banned"
        target.banned_until = banned_until
        if previous_status != target.status or previous_until != banned_until:
            _add_admin_audit(
                db,
                admin_id=admin.id,
                action="ban.apply",
                target_type="user",
                target_id=target.id,
                details={
                    "status": {"from": previous_status, "to": "banned"},
                    "banned_until": {
                        "from": _iso(previous_until),
                        "to": _iso(banned_until),
                    },
                },
                request=request,
            )
    elif payload.status == "active":
        previous_status = target.status
        previous_until = target.banned_until
        target.status = "active"
        target.banned_until = None
        if previous_status != "active" or previous_until is not None:
            _add_admin_audit(
                db,
                admin_id=admin.id,
                action="ban.remove",
                target_type="user",
                target_id=target.id,
                details={
                    "status": {"from": previous_status, "to": "active"},
                    "banned_until": {"from": _iso(previous_until), "to": None},
                },
                request=request,
            )

    db.commit()
    db.refresh(target)
    return target


def _deletion_target(db: Session, user_id: int) -> User:
    # Locked until the commit, so no course can be created for this owner in between.
    target = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ไม่พบผู้ใช้นี้")
    return target


@router.get("/users/{user_id}/deletion", response_model=AdminUserDeletion)
def preview_user_deletion(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    target = _deletion_target(db, user_id)
    return {"blockers": user_delete.blockers(db, target, admin), "counts": user_delete.counts(db, user_id)}


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Delete an account and its own work for good (Q293). Courses are never deleted this way."""
    target = _deletion_target(db, user_id)
    blockers = user_delete.blockers(db, target, admin)
    if blockers:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=" · ".join(blockers))
    details = {"name": target.display_name, "email": target.email, **user_delete.counts(db, user_id)}
    file_keys = user_delete.delete_user(db, target)
    _add_admin_audit(db, admin_id=admin.id, action="user.delete", target_type="user", target_id=user_id,
                     details=details, request=request)
    db.commit()
    for key in file_keys:
        trash._remove_stored(key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch(
    "/templates/{template_id}/comments",
    response_model=TemplateSummary,
)
def update_template_comments(
    template_id: int,
    payload: AdminTemplateCommentsUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    template = db.scalar(
        select(Template)
        .options(joinedload(Template.owner))
        .where(Template.id == template_id, Template.deleted_at.is_(None))
    )
    if template is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found",
        )
    if template.visibility == "private" and template.owner_id != admin.id:
        # An admin may read someone else's private template, never change it.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Comments on someone else's private template cannot be changed",
        )

    previous = template.comments_enabled
    template.comments_enabled = payload.comments_enabled
    if previous != payload.comments_enabled:
        _add_admin_audit(
            db,
            admin_id=admin.id,
            action="permission.comments_update",
            target_type="template",
            target_id=template.id,
            details={
                "comments_enabled": {
                    "from": previous,
                    "to": payload.comments_enabled,
                }
            },
            request=request,
        )

    db.commit()
    return db.scalar(
        select(Template)
        .options(joinedload(Template.owner))
        .where(Template.id == template.id)
    )
