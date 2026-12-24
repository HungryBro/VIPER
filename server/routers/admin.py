from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from .. import grading_runner, platform_settings, reference_runner, trash, user_delete
from ..auth import end_passed_bans, require_admin, user_is_banned, utc_now
from ..config import settings
from ..database import get_db
from ..models import AuditLog, PlatformSetting, Template, User, UserGroup
from ..name_login import name_key
from . import detection
from ..schemas import (
    AdminAuditActionCount,
    AdminAuditLogPublic,
    AdminGroup,
    AdminGroupName,
    AdminSettings,
    AdminSettingsUpdate,
    AdminTemplateCommentsUpdate,
    AdminUserBulk,
    AdminUserBulkDelete,
    AdminUserBulkDeleteResult,
    AdminUserBulkResult,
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
    request: Request,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    end_passed_bans(db, request)  # or the list says "banned" until that person next opens the site
    return db.scalars(select(User).order_by(User.created_at.desc(), User.id.desc())).all()


def _refusal(target: User, admin: User, payload: AdminUserUpdate) -> tuple[int, str, str] | None:
    """Why this account cannot take this change: (PATCH status, PATCH message, bulk reason), or None."""
    if target.provider == "system":
        # The system account (VIPER Official, owner of the Official templates)
        # is not a person: its role, status and teaching flag never change.
        return status.HTTP_403_FORBIDDEN, "The system account cannot be changed", "บัญชีระบบแก้ไขไม่ได้"
    protected_admin = target.id == admin.id or target.email.lower() in settings.admin_emails
    if payload.role == "user" and protected_admin:
        return (
            status.HTTP_400_BAD_REQUEST,
            "Bootstrap or current administrator cannot be demoted",
            "ผู้ดูแลหลักลดสิทธิ์ไม่ได้",
        )
    if payload.status == "banned" and protected_admin:
        return (
            status.HTTP_400_BAD_REQUEST,
            "Bootstrap or current administrator cannot be banned",
            "ผู้ดูแลหลักแบนไม่ได้",
        )
    return None


def _ban_end(banned_until: datetime | None) -> datetime:
    if banned_until is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A temporary ban requires banned_until",
        )
    if banned_until.tzinfo is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="banned_until must include a timezone",
        )
    banned_until = banned_until.astimezone(timezone.utc)
    if banned_until <= utc_now():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="banned_until must be in the future",
        )
    return banned_until


def _apply_access(
    db: Session, target: User, payload: AdminUserUpdate, admin: User, request: Request
) -> None:
    """Change one account and add its audit rows. The caller has checked _refusal and commits."""
    requested = payload.model_fields_set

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
        banned_until = _ban_end(payload.banned_until)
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
    refusal = _refusal(target, admin, payload)
    # The system account is refused before the body is looked at; the other refusals come after.
    if refusal and refusal[0] == status.HTTP_403_FORBIDDEN:
        raise HTTPException(status_code=refusal[0], detail=refusal[1])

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
    if refusal:
        raise HTTPException(status_code=refusal[0], detail=refusal[1])

    _apply_access(db, target, payload, admin, request)
    db.commit()
    db.refresh(target)
    return target


def _bulk_skip(target: User, admin: User, order: AdminUserBulk) -> str | None:
    """Why the bulk order leaves this account alone (Q305), or None."""
    moving = "group_id" in order.model_fields_set
    # Any person may be put in a group, the admin's own account too: it changes no access.
    if target.id == admin.id and not moving:
        return "บัญชีของคุณเอง"
    refusal = _refusal(target, admin, order)
    if refusal:
        return refusal[2]
    if moving and target.group_id == order.group_id:
        return "ไม่มีกลุ่มอยู่แล้ว" if order.group_id is None else "อยู่กลุ่มนี้อยู่แล้ว"
    if order.can_teach is not None:
        if target.role == "admin":
            return "ผู้ดูแลสอนได้เสมอ"
        if target.can_teach == order.can_teach:
            return "มีสิทธิ์ผู้สอนอยู่แล้ว" if order.can_teach else "ไม่มีสิทธิ์ผู้สอนอยู่แล้ว"
    if order.role is not None and target.role == order.role:
        return "เป็นผู้ดูแลอยู่แล้ว" if order.role == "admin" else "เป็นผู้ใช้อยู่แล้ว"
    # A new ban on a banned account is allowed: it changes the end time.
    # A passed ban can still be stored as "banned" if another request held its row a moment ago.
    if order.status == "active" and not user_is_banned(target) and (target.status == "banned" or target.banned_until is None):
        return "ไม่ได้ถูกแบนอยู่"
    return None


def _lock_users(db: Session, user_ids: list[int], *, removing: bool = False) -> dict[int, User]:
    # Locked in id order, so two bulk orders cannot deadlock. A change takes FOR NO KEY UPDATE:
    # FOR UPDATE would also block the KEY SHARE that every audit row takes on its admin's row,
    # and admins working on each other deadlocked. Only removing rows needs FOR UPDATE.
    # populate_existing: the admin's own account is already in the session, read it under the lock.
    rows = db.scalars(
        select(User).where(User.id.in_(user_ids)).order_by(User.id).with_for_update(key_share=not removing)
        .execution_options(populate_existing=True)
    )
    return {user.id: user for user in rows}


def _gone(user_id: int) -> dict:
    return {"id": user_id, "display_name": f"ผู้ใช้ #{user_id}", "reason": "ไม่มีบัญชีนี้แล้ว"}


@router.post("/users/bulk", response_model=AdminUserBulkResult)
def update_users_access(
    payload: AdminUserBulk,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """One order for several accounts, in one transaction (B1)."""
    if payload.status == "banned":
        _ban_end(payload.banned_until)  # a bad order is a 422 even if everyone would be skipped
    # Commits on its own, before the locks below: a dry_run rolls back the order, not this.
    end_passed_bans(db, request)
    moving = "group_id" in payload.model_fields_set
    if moving and payload.group_id is not None:
        # The group before the users, as delete_group does, so the two cannot deadlock.
        destination = select(UserGroup.id).where(UserGroup.id == payload.group_id).with_for_update(read=True)
        if db.scalar(destination) is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="กลุ่มนี้ถูกลบไปแล้ว จึงยังไม่ได้ย้ายใคร")
    found = _lock_users(db, payload.user_ids)
    group_names = dict(db.execute(select(UserGroup.id, UserGroup.name)).tuples().all()) if moving else {}
    updated, skipped, leaving = [], [], {}
    for user_id in sorted(payload.user_ids):
        target = found.get(user_id)
        if target is None:
            skipped.append(_gone(user_id))
            continue
        reason = _bulk_skip(target, admin, payload)
        if reason:
            skipped.append({"id": user_id, "display_name": target.display_name, "reason": reason})
            continue
        if moving:
            previous = group_names.get(target.group_id)
            if previous is not None:
                leaving[user_id] = previous
            target.group_id = payload.group_id
            _add_admin_audit(
                db,
                admin_id=admin.id,
                action="user.group_update",
                target_type="user",
                target_id=user_id,
                details={"group": {"from": previous, "to": group_names.get(payload.group_id)}},
                request=request,
            )
        else:
            _apply_access(db, target, payload, admin, request)
        updated.append(target)

    # Read the answer before commit or rollback expires the objects.
    result = AdminUserBulkResult.model_validate({
        "updated": [AdminUserPublic.model_validate(user) for user in updated],
        "skipped": skipped,
        "leaving": leaving,
    })
    if payload.dry_run:
        db.rollback()
    else:
        db.commit()
    return result


def _deletion_target(db: Session, user_id: int) -> User:
    # Locked until the commit, so no course can be created for this owner in between.
    target = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ไม่พบผู้ใช้นี้")
    return target


def _delete_account(db: Session, target: User, had: dict, admin: User, request: Request) -> set[str]:
    """Delete one account that passed blockers() and audit it. had: its counts().

    The caller commits, and only then removes the files this returns.
    """
    user_id = target.id
    details = {"name": target.display_name, "email": target.email, **had}
    file_keys = user_delete.delete_user(db, target)
    _add_admin_audit(db, admin_id=admin.id, action="user.delete", target_type="user", target_id=user_id,
                     details=details, request=request)
    return file_keys


@router.post("/users/bulk-delete", response_model=AdminUserBulkDeleteResult)
def delete_users(
    payload: AdminUserBulkDelete,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Delete several accounts in one transaction (B2), by the rules of the single delete."""
    found = _lock_users(db, payload.user_ids, removing=True)
    doomed, skipped = [], []
    for user_id in sorted(payload.user_ids):
        target = found.get(user_id)
        if target is None:
            skipped.append(_gone(user_id))
            continue
        blockers = user_delete.blockers(db, target, admin)
        if blockers:
            skipped.append({"id": user_id, "display_name": target.display_name, "reason": " · ".join(blockers)})
            continue
        doomed.append(target)

    result = AdminUserBulkDeleteResult.model_validate({
        "deleted": [{"id": user.id, "display_name": user.display_name, "email": user.email} for user in doomed],
        "skipped": skipped,
        "counts": user_delete.counts(db, *(user.id for user in doomed)),
    })
    if payload.dry_run:
        return result
    if len(doomed) != payload.expected:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"ข้อมูลเปลี่ยนไปหลังตรวจ: ยืนยันไว้ {payload.expected} บัญชี ตอนนี้ลบได้ {len(doomed)} บัญชี จึงยังไม่ได้ลบใคร",
        )

    # Counted before anyone is deleted: deleting one person's template also removes another's comment on it.
    had = [user_delete.counts(db, user.id) for user in doomed]
    file_keys: set[str] = set()
    for target, counted in zip(doomed, had):
        file_keys |= _delete_account(db, target, counted, admin, request)
    db.commit()
    for key in file_keys:
        trash._remove_stored(key)
    return result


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
    file_keys = _delete_account(db, target, user_delete.counts(db, user_id), admin, request)
    db.commit()
    for key in file_keys:
        trash._remove_stored(key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _group_out(group: UserGroup, members: int) -> dict:
    return {"id": group.id, "name": group.name, "members": members}


def _locked_group(db: Session, group_id: int) -> UserGroup:
    group = db.scalar(select(UserGroup).where(UserGroup.id == group_id).with_for_update())
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ไม่พบกลุ่มนี้ อาจถูกลบไปแล้ว")
    return group


def _name_group(db: Session, group: UserGroup, name: str) -> None:
    """Give the group its name, 409 if another group has it."""
    group.name = name
    group.name_key = name_key(name)
    db.add(group)
    try:
        db.flush()  # the unique key decides, also when two admins send one name at once
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="มีกลุ่มชื่อนี้อยู่แล้ว") from exc


@router.get("/groups", response_model=list[AdminGroup])
def list_groups(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.execute(
        select(UserGroup, func.count(User.id))
        .outerjoin(User, User.group_id == UserGroup.id)
        .group_by(UserGroup.id)
        .order_by(UserGroup.name_key)
    ).all()
    return [_group_out(group, members) for group, members in rows]


@router.post("/groups", response_model=AdminGroup, status_code=status.HTTP_201_CREATED)
def create_group(
    payload: AdminGroupName,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    group = UserGroup()
    _name_group(db, group, payload.name)
    _add_admin_audit(db, admin_id=admin.id, action="group.create", target_type="user_group", target_id=group.id,
                     details={"name": group.name}, request=request)
    result = _group_out(group, 0)
    db.commit()
    return result


@router.patch("/groups/{group_id}", response_model=AdminGroup)
def rename_group(
    group_id: int,
    payload: AdminGroupName,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    group = _locked_group(db, group_id)
    previous = group.name
    if payload.name != previous:
        _name_group(db, group, payload.name)
        _add_admin_audit(db, admin_id=admin.id, action="group.rename", target_type="user_group", target_id=group_id,
                         details={"name": {"from": previous, "to": payload.name}}, request=request)
    result = _group_out(group, db.scalar(select(func.count(User.id)).where(User.group_id == group_id)))
    db.commit()
    return result


@router.delete("/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_group(
    group_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Delete a group. Its members get no group; no account is deleted."""
    group = _locked_group(db, group_id)  # the group before the users, as the bulk move does
    members = db.scalars(
        # The same lock and id order as _lock_users. populate_existing: the admin may be a member.
        select(User).where(User.group_id == group_id).order_by(User.id)
        .with_for_update(key_share=True).execution_options(populate_existing=True)
    ).all()
    for user in members:
        user.group_id = None  # set here: SQLite does not run ON DELETE SET NULL
    db.flush()
    _add_admin_audit(db, admin_id=admin.id, action="group.delete", target_type="user_group", target_id=group_id,
                     details={"name": group.name, "members": len(members)}, request=request)
    db.delete(group)
    db.commit()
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
