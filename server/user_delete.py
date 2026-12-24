"""Permanent deletion of a user account by an admin (Q293)."""
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from . import trash
from .config import settings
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
    User,
)

BUSY = ("queued", "running")


def _count(db: Session, model, *conditions) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0


def blockers(db: Session, target: User, admin: User) -> list[str]:
    """Why this account cannot be deleted; empty when it can.

    A course is never deleted along with its owner: the database would cascade to every
    learner's submissions in it.
    """
    if target.provider == "system":
        return ["บัญชีระบบลบไม่ได้"]
    if target.id == admin.id:
        return ["ลบบัญชีของตัวเองไม่ได้"]
    if target.email.lower() in settings.admin_emails:
        return ["บัญชีผู้ดูแลหลักลบไม่ได้"]
    found = []
    courses = _count(db, Course, Course.owner_id == target.id)
    if courses:
        found.append(f"เป็นเจ้าของคอร์ส {courses} คอร์ส (รวมใน Bin) ต้องลบคอร์สและลบถาวรใน Bin ก่อน")
    official = _count(db, Template, Template.owner_id == target.id,
                      or_(Template.is_official.is_(True), Template.official_key.is_not(None)))
    if official:
        found.append(f"เป็นเจ้าของ Template Official {official} รายการ ต้องยกเลิก Official ก่อน")
    if (_count(db, Submission, Submission.user_id == target.id, Submission.status.in_(BUSY))
            or _count(db, TrainingJob, TrainingJob.user_id == target.id, TrainingJob.status.in_(BUSY))):
        found.append("มีงานที่กำลังตรวจหรือเทรนอยู่ รอให้เสร็จก่อน")
    return found


def counts(db: Session, *user_ids: int) -> dict[str, int]:
    """What goes with the account (or with all of them), the rows in the trash included."""
    return {
        "submissions": _count(db, Submission, Submission.user_id.in_(user_ids)),
        "templates": _count(db, Template, Template.owner_id.in_(user_ids), Template.kind != "lesson_answer"),
        "comments": _count(db, Comment, Comment.author_id.in_(user_ids)),
        "enrollments": _count(db, Enrollment, Enrollment.user_id.in_(user_ids)),
        "drafts": _count(db, LessonDraft, LessonDraft.user_id.in_(user_ids)),
    }


def delete_user(db: Session, target: User) -> set[str]:
    """Delete the account and its own work. Returns the file keys to remove after the commit.

    The caller has locked the row and checked blockers(). Children are handled here because
    SQLite does not run ON DELETE.
    """
    run, user_id = trash._run, target.id

    # The answer of someone else's lesson belongs to the lesson: it goes to the course owner.
    course_owner = (
        select(Course.owner_id).join(Lesson, Lesson.course_id == Course.id)
        .where(Lesson.id == Template.lesson_id).scalar_subquery()
    )
    run(db, update(Template).where(
        Template.owner_id == user_id, Template.kind == "lesson_answer", Template.lesson_id.is_not(None),
    ).values(owner_id=course_owner))
    file_keys = trash.delete_templates(db, list(db.scalars(select(Template).where(Template.owner_id == user_id))))

    run(db, delete(Comment).where(Comment.author_id == user_id))
    run(db, delete(Submission).where(Submission.user_id == user_id))
    run(db, delete(LessonDraft).where(LessonDraft.user_id == user_id))
    run(db, delete(Enrollment).where(Enrollment.user_id == user_id))
    for column in (LessonAsset.created_by, LessonActivity.created_by, LessonActivity.answer_set_by,
                   LessonAnswerVersion.created_by, TrainingJob.user_id, AuditLog.actor_id):
        run(db, update(column.class_).where(column == user_id).values({column.key: None}))
    run(db, delete(User).where(User.id == user_id))
    return file_keys
