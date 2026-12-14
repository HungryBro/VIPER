"""Permanent purge of soft-deleted rows and their files (todo T12)."""
import logging
import os
import threading
from datetime import datetime, timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from . import platform_settings, utils_io
from .auth import utc_now
from .database import SessionLocal
from .models import (
    AuditLog,
    Comment,
    Course,
    Enrollment,
    Lesson,
    LessonActivity,
    LessonAnswerVersion,
    LessonAsset,
    LessonDraft,
    Submission,
    Template,
    TrainingJob,
)

# Q235: nothing is purged until the user has read the list of the real database and turns this on.
TRASH_PURGE_ENABLED = False
INTERVAL_SECONDS = 24 * 60 * 60
COVER_DIR = "template_covers"

log = logging.getLogger(__name__)


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError:
        log.exception("trash purge: could not remove %s", path)


def _remove_stored(key: str) -> None:
    try:
        path = utils_io.storage_path(key)
    except ValueError:
        log.warning("trash purge: invalid storage key %r", key)
        return
    _remove(path)
    _remove(os.path.join(utils_io.PRIVATE_CACHE_DIR, key))  # the copy materialize() made


def _record(db: Session, target_type: str, target_id: int | str, details: dict) -> None:
    db.add(AuditLog(actor_id=None, action="trash.purge", target_type=target_type,
                    target_id=str(target_id), details=details))


def _orphan_covers(db: Session, cutoff: datetime) -> list[str]:
    """Covers no template row names. Their age is the file's: replacing a cover touches the old file."""
    folder = utils_io.storage_path(COVER_DIR)
    if not os.path.isdir(folder):
        return []
    used = set(db.scalars(select(Template.cover_key).where(Template.cover_key.is_not(None))))
    with os.scandir(folder) as entries:
        return [
            f"{COVER_DIR}/{entry.name}"
            for entry in entries
            if entry.is_file(follow_symlinks=False)
            and f"{COVER_DIR}/{entry.name}" not in used
            and entry.stat().st_mtime < cutoff.timestamp()
        ]


def purge(db: Session, now: datetime | None = None) -> int:
    """Delete what has been in the trash longer than the retention setting. Returns the audit count."""
    if not TRASH_PURGE_ENABLED:
        return 0
    days = platform_settings.read(db)["trash_retention_days"]
    cutoff = (now or utc_now()) - timedelta(days=days)

    def rows(model, *conditions):
        return list(db.scalars(select(model).where(or_(*conditions)).with_for_update()))

    courses = rows(Course, Course.deleted_at < cutoff)
    course_ids = [row.id for row in courses]
    lessons = rows(Lesson, Lesson.deleted_at < cutoff, Lesson.course_id.in_(course_ids))
    lesson_ids = [row.id for row in lessons]
    activities = rows(LessonActivity, LessonActivity.deleted_at < cutoff, LessonActivity.lesson_id.in_(lesson_ids))
    activity_ids = [row.id for row in activities]
    assets = rows(LessonAsset, LessonAsset.deleted_at < cutoff, LessonAsset.lesson_id.in_(lesson_ids))
    submissions = rows(Submission, Submission.deleted_at < cutoff, Submission.lesson_id.in_(lesson_ids),
                       Submission.activity_id.in_(activity_ids))
    # A deleted Official template stays: its row is what stops the seed from creating it again.
    templates = list(db.scalars(select(Template).where(
        Template.deleted_at < cutoff, Template.official_key.is_(None)).with_for_update()))
    template_ids = [row.id for row in templates]

    for kind, found, name in (
        ("course", courses, lambda row: row.title),
        ("lesson", lessons, lambda row: row.title),
        ("lesson_activity", activities, lambda row: f"lesson {row.lesson_id}"),
        ("lesson_asset", assets, lambda row: row.name),
        ("submission", submissions, lambda row: f"user {row.user_id}, lesson {row.lesson_id}"),
        ("template", templates, lambda row: row.name),
    ):
        for row in found:
            _record(db, kind, row.id, {
                "name": name(row),
                "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None,
                "retention_days": days,
            })

    file_keys = {row.storage_key for row in assets if row.storage_key}
    cover_keys = {row.cover_key for row in templates if row.cover_key}

    def run(statement):
        db.execute(statement.execution_options(synchronize_session=False))

    run(update(Template).where(Template.lesson_id.in_(lesson_ids)).values(lesson_id=None))
    run(update(TrainingJob).where(TrainingJob.lesson_id.in_(lesson_ids)).values(lesson_id=None))
    run(update(LessonActivity).where(LessonActivity.source_template_id.in_(template_ids))
        .values(source_template_id=None))
    # Children first: SQLite does not run ON DELETE CASCADE.
    run(delete(Submission).where(Submission.id.in_([row.id for row in submissions])))
    run(delete(LessonDraft).where(LessonDraft.lesson_id.in_(lesson_ids)))
    run(delete(LessonAnswerVersion).where(LessonAnswerVersion.activity_id.in_(activity_ids)))
    run(delete(LessonActivity).where(LessonActivity.id.in_(activity_ids)))
    run(delete(LessonAsset).where(LessonAsset.id.in_([row.id for row in assets])))
    run(delete(Lesson).where(Lesson.id.in_(lesson_ids)))
    run(delete(Enrollment).where(Enrollment.course_id.in_(course_ids)))
    run(delete(Course).where(Course.id.in_(course_ids)))
    run(delete(Comment).where(Comment.template_id.in_(template_ids)))
    run(delete(Template).where(Template.id.in_(template_ids)))

    # A file another row still names is kept.
    file_keys -= set(db.scalars(select(LessonAsset.storage_key).where(LessonAsset.storage_key.in_(file_keys))))
    cover_keys -= set(db.scalars(select(Template.cover_key).where(Template.cover_key.in_(cover_keys))))
    orphans = set(_orphan_covers(db, cutoff)) - cover_keys
    for key in sorted(orphans):
        _record(db, "template_cover", key, {"retention_days": days})

    total = sum(map(len, (courses, lessons, activities, assets, submissions, templates, orphans)))
    db.commit()
    # shortcut: a crash here leaves files without rows; a sweep of storage/lessons would find them.
    for key in file_keys | cover_keys | orphans:
        _remove_stored(key)
    return total


def run_once() -> None:
    if not TRASH_PURGE_ENABLED:
        return
    with SessionLocal() as db:
        count = purge(db)
    log.info("trash purge: %s removed", count)


def start() -> threading.Event:
    """Purge now and every 24 hours on a daemon thread; set the returned event to stop it."""
    stop = threading.Event()

    def loop() -> None:
        while True:
            try:
                run_once()
            except Exception:
                log.exception("trash purge failed")
            if stop.wait(INTERVAL_SECONDS):
                return

    threading.Thread(target=loop, daemon=True, name="viper-trash-purge").start()
    return stop
