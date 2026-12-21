"""Permanent purge of soft-deleted rows and their files (todo T12)."""
import logging
import os
import threading
from datetime import datetime, timedelta

from sqlalchemy import delete, false, or_, select, update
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

# Q235 kept this off until the user had read the list of the real database; Q247 turned it on.
# Warning: with this on, a server deletes rows and their files by ITS database. A test backend
# (viper_course_tmp) must set VIPER_STORAGE_DIR to a scratch folder, never the repo's storage/.
TRASH_PURGE_ENABLED = True
# Off (Q248): the purge removes only what went through the trash. A replaced cover never did, and
# sweeping unnamed files could delete another database's covers when storage/ is shared.
PURGE_ORPHAN_COVERS = False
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


def _record(db: Session, target_type: str, target_id: int | str, details: dict, actor_id: int | None = None) -> None:
    db.add(AuditLog(actor_id=actor_id, action="trash.purge", target_type=target_type,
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


def collect(db: Session, courses, lessons, activities, assets=false(), submissions=false()) -> dict[str, list]:
    """The rows that match each condition plus everything under them, locked; keyed by audit target_type."""

    def rows(model, *conditions):
        return list(db.scalars(select(model).where(or_(*conditions)).with_for_update()))

    found_courses = rows(Course, courses)
    found_lessons = rows(Lesson, lessons, Lesson.course_id.in_([row.id for row in found_courses]))
    lesson_ids = [row.id for row in found_lessons]
    found_activities = rows(LessonActivity, activities, LessonActivity.lesson_id.in_(lesson_ids))
    return {
        "course": found_courses,
        "lesson": found_lessons,
        "lesson_activity": found_activities,
        "lesson_asset": rows(LessonAsset, assets, LessonAsset.lesson_id.in_(lesson_ids)),
        "submission": rows(Submission, submissions, Submission.lesson_id.in_(lesson_ids),
                           Submission.activity_id.in_([row.id for row in found_activities])),
    }


_NAMES = {
    "course": lambda row: row.title,
    "lesson": lambda row: row.title,
    "lesson_activity": lambda row: f"lesson {row.lesson_id}",
    "lesson_asset": lambda row: row.name,
    "submission": lambda row: f"user {row.user_id}, lesson {row.lesson_id}",
    "template": lambda row: row.name,
}


def _record_rows(db: Session, kind: str, rows: list, details: dict, actor_id: int | None = None) -> None:
    for row in rows:
        _record(db, kind, row.id, {
            "name": _NAMES[kind](row),
            "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None,
            **details,
        }, actor_id)


def _run(db: Session, statement) -> None:
    db.execute(statement.execution_options(synchronize_session=False))


def _delete_collected(db: Session, found: dict[str, list], details: dict, actor_id: int | None = None) -> set[str]:
    """Audit and delete what collect() found. Returns the file keys to remove after the commit."""
    for kind, rows in found.items():
        _record_rows(db, kind, rows, details, actor_id)
    ids = {kind: [row.id for row in rows] for kind, rows in found.items()}
    lesson_ids, activity_ids = ids["lesson"], ids["lesson_activity"]
    file_keys = {row.storage_key for row in found["lesson_asset"] if row.storage_key}

    _run(db, update(Template).where(Template.lesson_id.in_(lesson_ids)).values(lesson_id=None))
    _run(db, update(TrainingJob).where(TrainingJob.lesson_id.in_(lesson_ids)).values(lesson_id=None))
    # Children first: SQLite does not run ON DELETE CASCADE.
    _run(db, delete(Submission).where(Submission.id.in_(ids["submission"])))
    _run(db, delete(LessonDraft).where(LessonDraft.lesson_id.in_(lesson_ids)))
    _run(db, delete(LessonAnswerVersion).where(LessonAnswerVersion.activity_id.in_(activity_ids)))
    _run(db, delete(LessonActivity).where(LessonActivity.id.in_(activity_ids)))
    _run(db, delete(LessonAsset).where(LessonAsset.id.in_(ids["lesson_asset"])))
    _run(db, delete(Lesson).where(Lesson.id.in_(lesson_ids)))
    _run(db, delete(Enrollment).where(Enrollment.course_id.in_(ids["course"])))
    _run(db, delete(Course).where(Course.id.in_(ids["course"])))

    # A file another row still names is kept.
    return file_keys - set(db.scalars(select(LessonAsset.storage_key).where(LessonAsset.storage_key.in_(file_keys))))


def delete_templates(db: Session, templates: list[Template]) -> set[str]:
    """Delete the templates and their comments. Returns the cover files to remove after the commit."""
    template_ids = [row.id for row in templates]
    cover_keys = {row.cover_key for row in templates if row.cover_key}
    _run(db, update(LessonActivity).where(LessonActivity.source_template_id.in_(template_ids))
         .values(source_template_id=None))
    _run(db, delete(Comment).where(Comment.template_id.in_(template_ids)))
    _run(db, delete(Template).where(Template.id.in_(template_ids)))
    # A file another row still names is kept.
    return cover_keys - set(db.scalars(select(Template.cover_key).where(Template.cover_key.in_(cover_keys))))


def collect_picked(db: Session, picks: set[tuple[str, int]]) -> dict[str, list]:
    """collect() for the trash rows an admin picked: (kind, id) with kind course, lesson or lab."""

    def ids(kind: str) -> list[int]:
        return [item_id for picked, item_id in picks if picked == kind]

    return collect(db, Course.id.in_(ids("course")), Lesson.id.in_(ids("lesson")),
                   LessonActivity.id.in_(ids("lab")))


def purge_picked(db: Session, picks: set[tuple[str, int]], actor_id: int) -> None:
    """Delete the picked trash rows now, whatever their age or TRASH_PURGE_ENABLED (Q244).

    The caller has checked that every pick is in the trash. One commit: all or nothing.
    """
    file_keys = _delete_collected(db, collect_picked(db, picks), {"manual": True}, actor_id)
    db.commit()
    for key in file_keys:
        _remove_stored(key)


def purge(db: Session, now: datetime | None = None) -> int:
    """Delete what has been in the trash longer than the retention setting. Returns the audit count."""
    if not TRASH_PURGE_ENABLED:
        return 0
    days = platform_settings.read(db)["trash_retention_days"]
    cutoff = (now or utc_now()) - timedelta(days=days)
    details = {"retention_days": days}

    found = collect(db, Course.deleted_at < cutoff, Lesson.deleted_at < cutoff, LessonActivity.deleted_at < cutoff,
                    LessonAsset.deleted_at < cutoff, Submission.deleted_at < cutoff)
    # A deleted Official template stays: its row is what stops the seed from creating it again.
    templates = list(db.scalars(select(Template).where(
        Template.deleted_at < cutoff, Template.official_key.is_(None)).with_for_update()))
    _record_rows(db, "template", templates, details)

    file_keys = _delete_collected(db, found, details)
    cover_keys = delete_templates(db, templates)
    orphans = set(_orphan_covers(db, cutoff)) - cover_keys if PURGE_ORPHAN_COVERS else set()
    for key in sorted(orphans):
        _record(db, "template_cover", key, details)

    total = sum(map(len, (*found.values(), templates, orphans)))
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
