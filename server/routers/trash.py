"""Admin trash: list and restore soft-deleted courses, lessons and Labs (todo T12)."""
import math
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from .. import platform_settings
from ..auth import require_admin, utc_now
from ..database import get_db
from ..models import AuditLog, Course, Lesson, LessonActivity, LessonAsset, Submission, User
from ..schemas import TrashItem
from .admin import _add_admin_audit
from .courses import _code_in_use, _flush_course, _lock_lessons, _touch

router = APIRouter(prefix="/api/admin/trash", tags=["administration"])

# kind in the API -> (audit target_type, the audit action that deleted it)
KINDS = {
    "course": ("course", "course.delete"),
    "lesson": ("lesson", "lesson.delete"),
    "lab": ("lesson_activity", "activity.delete"),
}
CODE_TAKEN = "รหัสคอร์สนี้มีคอร์สอื่นใช้อยู่ จึงกู้คืนไม่ได้"
RESTORE_COURSE_FIRST = "กู้คอร์สก่อน"
RESTORE_LESSON_FIRST = "กู้บทก่อน"
LAB_EXISTS = "บทนี้มี Lab ใหม่แล้ว จึงกู้คืนไม่ได้"


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)  # SQLite drops it


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


@router.get("", response_model=list[TrashItem])
def list_trash(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    found = []  # (kind, id, name, context, deleted_at)
    for course in db.scalars(select(Course).where(Course.deleted_at.is_not(None))):
        found.append(("course", course.id, course.title, course.code, course.deleted_at))

    lessons = db.execute(
        select(Lesson, Course).join(Course, Course.id == Lesson.course_id).where(Lesson.deleted_at.is_not(None))
    )
    for lesson, course in lessons:
        if lesson.deleted_at != course.deleted_at:  # else it is part of the deleted course's row
            found.append(("lesson", lesson.id, lesson.title, course.title, lesson.deleted_at))

    labs = db.execute(
        select(LessonActivity, Lesson.title, Course.title)
        .join(Lesson, Lesson.id == LessonActivity.lesson_id)
        .join(Course, Course.id == Lesson.course_id)
        .where(LessonActivity.deleted_at.is_not(None))
    )
    for activity, lesson_title, course_title in labs:
        found.append(("lab", activity.id, lesson_title, course_title, activity.deleted_at))

    logs = db.scalars(
        select(AuditLog)
        .options(joinedload(AuditLog.actor))
        .where(AuditLog.action.in_([action for _type, action in KINDS.values()]))
        .order_by(AuditLog.id)
    )
    deletions = {(log.action, log.target_id): log for log in logs}  # the latest one wins

    days = platform_settings.read(db)["trash_retention_days"]
    now = utc_now()
    items = []
    for kind, item_id, name, context, deleted_at in found:
        log = deletions.get((KINDS[kind][1], str(item_id)))
        left = _aware(deleted_at) + timedelta(days=days) - now
        items.append(TrashItem(
            kind=kind,
            id=item_id,
            name=name,
            context=context,
            deleted_by=log.actor.display_name if log and log.actor else None,
            reason=log.details.get("reason") if log else None,
            deleted_at=_aware(deleted_at),
            days_left=max(0, math.ceil(left / timedelta(days=1))),
        ))
    items.sort(key=lambda item: item.deleted_at, reverse=True)
    return items


def _deleted(db: Session, model, item_id: int):
    row = db.scalar(select(model).where(model.id == item_id, model.deleted_at.is_not(None)).with_for_update())
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ไม่พบรายการนี้ในถังขยะ")
    return row


def _restore_course(db: Session, course_id: int) -> str:
    course = _deleted(db, Course, course_id)
    if _code_in_use(db, course.code, exclude_id=course.id):
        raise _conflict(CODE_TAKEN)
    deleted_at = course.deleted_at
    course.deleted_at = None
    try:
        _flush_course(db)  # two requests can pass the check; the unique index stops the second
    except HTTPException as exc:
        raise _conflict(CODE_TAKEN) from exc
    # Only what went with the course: what was deleted on its own earlier stays in the trash.
    lesson_ids = list(db.scalars(select(Lesson.id).where(Lesson.course_id == course.id)))
    for model in (Lesson, LessonActivity, LessonAsset, Submission):
        column = Lesson.id if model is Lesson else model.lesson_id
        for row in db.scalars(select(model).where(column.in_(lesson_ids), model.deleted_at == deleted_at)):
            row.deleted_at = None
    return course.title


def _restore_lesson(db: Session, lesson_id: int) -> str:
    lesson = _deleted(db, Lesson, lesson_id)
    live = _lock_lessons(db, lesson.course_id)
    course = db.get(Course, lesson.course_id, populate_existing=True)
    if course.deleted_at is not None:
        raise _conflict(RESTORE_COURSE_FIRST)
    deleted_at = lesson.deleted_at
    lesson.deleted_at = None
    lesson.position = len(live) + 1
    for model in (LessonActivity, LessonAsset, Submission):
        for row in db.scalars(select(model).where(model.lesson_id == lesson.id, model.deleted_at == deleted_at)):
            row.deleted_at = None
    _touch(course)
    return lesson.title


def _restore_lab(db: Session, activity_id: int) -> str:
    activity = _deleted(db, LessonActivity, activity_id)
    lesson = db.get(Lesson, activity.lesson_id)
    _lock_lessons(db, lesson.course_id)
    db.refresh(lesson)
    course = db.get(Course, lesson.course_id, populate_existing=True)
    if course.deleted_at is not None:
        raise _conflict(RESTORE_COURSE_FIRST)
    if lesson.deleted_at is not None:
        raise _conflict(RESTORE_LESSON_FIRST)
    if db.scalar(select(LessonActivity.id).where(
            LessonActivity.lesson_id == lesson.id, LessonActivity.deleted_at.is_(None))) is not None:
        raise _conflict(LAB_EXISTS)
    deleted_at = activity.deleted_at
    activity.deleted_at = None
    for row in db.scalars(select(Submission).where(
            Submission.activity_id == activity.id, Submission.deleted_at == deleted_at)):
        row.deleted_at = None
    _touch(course)
    return lesson.title


@router.post("/{kind}/{item_id}/restore", status_code=status.HTTP_204_NO_CONTENT)
def restore(
    kind: Literal["course", "lesson", "lab"],
    item_id: int,
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    restore_row = {"course": _restore_course, "lesson": _restore_lesson, "lab": _restore_lab}[kind]
    name = restore_row(db, item_id)
    _add_admin_audit(db, admin_id=user.id, action="trash.restore", target_type=KINDS[kind][0],
                     target_id=item_id, details={"name": name}, request=request)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
