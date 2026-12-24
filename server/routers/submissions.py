"""Handing work in for grading and reading the outcome (todo T9a).

A learner sees only their own submissions, and of those never a reference value, a target
value, a threshold or the type of a hidden node: the learner view is built field by field.
"""
import math
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from .. import grading, grading_runner, platform_settings
from .. import workflow_runner as runner
from ..auth import require_active_user, utc_now
from ..database import get_db
from ..models import Course, Enrollment, Lesson, LessonActivity, Submission, User, UserGroup
from ..schemas import (
    MySubmissions,
    RegradeResult,
    ScoreOverride,
    SubmissionBrief,
    SubmissionCriterionResult,
    SubmissionDetail,
    SubmissionGroup,
    SubmissionLearner,
    SubmissionList,
    SubmissionOverview,
    SubmissionSummary,
    SubmissionView,
)
from .courses import (
    _active_enrollment,
    _add_audit,
    _can_manage,
    _get_visible_lesson,
    _lock_lessons,
    _lock_managed_lesson,
    _require_managed_course,
)
from .lesson_activities import (
    _activity_not_found,
    _draft_row,
    _effective_bands,
    _live_activity,
    _public_workflow,
    _reconcile_draft,
    answer_fingerprint,
    needs_reference,
)

router = APIRouter(prefix="/api", tags=["submissions"])

# The only warnings a learner gets: the others say something about a reference or target value.
_LEARNER_WARNINGS = (grading.RESIZED_PICTURE, grading.RESIZED_MASK)
# grading.py names the node type it looked for, which may be a hidden node of the answer.
MISSING_NODE = "ไม่พบโหนดผลลัพธ์ที่เกณฑ์นี้ตรวจ"
REFERENCE_NOT_READY = "ระบบยังเตรียมผลของเฉลยไม่เสร็จ"
NO_TRAINED_MODEL = "ยังไม่มีโมเดลที่เทรนสำเร็จ กรุณาเทรนก่อนส่ง"
CRITERIA_FAILURE_FOR_LEARNER = "ผู้สอนต้องแก้เกณฑ์ของบทนี้ก่อน ส่งใหม่ตอนนี้จะตรวจไม่สำเร็จเหมือนเดิม"


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")


def _conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def _require_reference(activity: LessonActivity) -> None:
    if needs_reference(activity) and not (
        activity.reference_status == "done"
        and (activity.reference_results or {}).get("fingerprint") == answer_fingerprint(activity)
    ):
        raise _conflict(REFERENCE_NOT_READY)


def _require_trained_models(db: Session, lesson_id: int, user: User, workflow: dict) -> None:
    """Q178: every YOLO Train node handed in has a model that grading will be able to use."""
    for node in workflow["nodes"]:
        if node["type"] == "yolo-train":
            try:
                runner.trained_model(db, lesson_id, user, node)
            except runner.NodeError:
                raise _conflict(NO_TRAINED_MODEL) from None


def _next_seq(db: Session) -> int:
    return (db.scalar(select(func.max(Submission.queue_seq))) or 0) + 1


def _queue_ahead_rounds(db: Session, row: Submission) -> int | None:
    if row.status != "queued":
        return None
    position = db.scalar(select(func.count(Submission.id)).where(
        Submission.status == "queued", Submission.deleted_at.is_(None),
        or_(Submission.queue_seq < row.queue_seq,
            and_(Submission.queue_seq == row.queue_seq, Submission.id <= row.id)),
    ))
    return math.ceil(position / platform_settings.read(db)["grading_concurrency"])


def _best_score(db: Session, activity_id: int, user_id: int) -> float | None:
    """The mark of the Lab: the best attempt, each counted at its override when it has one."""
    return db.scalar(select(func.max(Submission.score)).where(
        Submission.activity_id == activity_id, Submission.user_id == user_id, Submission.deleted_at.is_(None)
    ))


def _tally(attempts: list) -> dict:
    """What a list of one learner's attempts at one Lab (oldest first) adds up to."""
    return {
        "best_score": max((a.score for a in attempts if a.score is not None), default=None),
        "attempts": len(attempts),
        "last_submitted_at": attempts[-1].created_at,
    }


def _max_score(activity: LessonActivity, row: Submission) -> int:
    return (row.feedback or {}).get("max_score") or _effective_bands(activity.score_bands, activity.max_score)[1]


def _learner_criterion(item: dict, *, manager: bool = False) -> SubmissionCriterionResult:
    reason, warning = item.get("reason"), item.get("warning")
    if not manager:
        reason = item.get("learner_reason") or reason
    return SubmissionCriterionResult(
        id=item["id"], kind=item["kind"], weight=item["weight"], pct=item["pct"],
        raw=item.get("raw"),  # always measured on the learner's own result (grading.py)
        reason=MISSING_NODE if reason and reason.startswith("ไม่พบโหนด") else reason,
        warning=warning if warning in _LEARNER_WARNINGS else None,
    )


def _learner_failure(reason: str | None) -> str | None:
    if reason and reason.startswith(grading_runner.CRITERIA_FAILURE):
        return CRITERIA_FAILURE_FOR_LEARNER
    if reason == grading_runner.SYSTEM_FAILURE:
        return f"{reason} กรุณาส่งใหม่อีกครั้ง"
    return reason


def _learner_view(db: Session, row: Submission, *, manager: bool = False) -> SubmissionView:
    """manager is for _detail_view only: a learner is told nothing of a criterion of weight 0,
    nor which criterion could not be graded."""
    activity = db.get(LessonActivity, row.activity_id)
    return SubmissionView(
        id=row.id, lesson_id=row.lesson_id, activity_version=row.activity_version, status=row.status,
        queue_ahead_rounds=_queue_ahead_rounds(db, row), structure_pct=row.structure_pct,
        result_pct=row.result_pct, total_pct=row.total_pct, score=row.score,
        max_score=_max_score(activity, row), overridden=row.override_score is not None,
        best_score=_best_score(db, row.activity_id, row.user_id),
        criteria=[
            _learner_criterion(item, manager=manager) for item in (row.feedback or {}).get("criteria", [])
            if manager or item["weight"]
        ],
        failure_reason=row.failure_reason if manager else _learner_failure(row.failure_reason),
        created_at=row.created_at, graded_at=row.graded_at,
    )


def _detail_view(db: Session, row: Submission) -> SubmissionDetail:
    base = _learner_view(db, row, manager=True).model_dump(exclude={"role"})
    return SubmissionDetail(
        **base, user_id=row.user_id, user_name=db.get(User, row.user_id).display_name, workflow=row.workflow,
        feedback=row.feedback, auto_score=row.auto_score, override_score=row.override_score,
        override_reason=row.override_reason,
    )


def _visible_submission(db: Session, submission_id: int, user: User, *, lock: bool = False) -> tuple[Submission, Course]:
    """The submission, for its owner or a course manager; to anyone else it does not exist."""
    query = select(Submission).where(Submission.id == submission_id, Submission.deleted_at.is_(None))
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise _not_found()
    try:
        _, course = _get_visible_lesson(db, row.lesson_id, user)
    except HTTPException:
        raise _not_found() from None
    if not (_can_manage(user, course) or row.user_id == user.id):
        raise _not_found()
    return row, course


@router.post("/lessons/{lesson_id}/submissions", response_model=SubmissionView, status_code=status.HTTP_201_CREATED)
def create_submission(
    lesson_id: int,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Hand in the draft the server holds: no workflow is taken from the request."""
    lesson, course = _get_visible_lesson(db, lesson_id, user)
    _lock_lessons(db, course.id)  # the Lab does not change between the checks and the row
    activity = _live_activity(db, lesson.id)
    if activity is None:
        raise _activity_not_found()
    if _active_enrollment(db, course.id, user) is None:
        if not _can_manage(user, course):
            raise _activity_not_found()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="ต้องลงทะเบียนเรียนจึงส่งงานได้")
    if course.status == "archived":
        raise _conflict("คอร์สนี้เก็บถาวรแล้ว ส่งงานไม่ได้")
    _require_reference(activity)
    draft = _draft_row(db, lesson.id, user)
    if draft is None:
        raise _conflict("ยังไม่มีงานที่บันทึกไว้ให้ส่ง")
    # Whatever the browser saved: hidden nodes of the answer go, locked ones are the answer's.
    workflow = _public_workflow(_reconcile_draft(activity, draft.workflow, None))
    _require_trained_models(db, lesson.id, user, workflow)
    row = Submission(
        lesson_id=lesson.id, activity_id=activity.id, activity_version=activity.version, user_id=user.id,
        workflow=workflow, status="queued", queue_seq=_next_seq(db),
        structure_pct=grading_runner.structure_now(activity, workflow),
    )
    db.add(row)
    db.flush()
    _add_audit(
        db, actor_id=user.id, action="submission.create", target_type="submission", target_id=row.id,
        request=request, details={"lesson_id": lesson.id, "version": activity.version},
        status_code=status.HTTP_201_CREATED,
    )
    db.commit()
    grading_runner.submit()
    db.refresh(row)
    return _learner_view(db, row)


@router.get("/lessons/{lesson_id}/submissions/mine", response_model=MySubmissions)
def my_submissions(
    lesson_id: int,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    lesson, course = _get_visible_lesson(db, lesson_id, user)
    activity = _live_activity(db, lesson.id)
    if activity is None or _active_enrollment(db, course.id, user) is None:
        raise _activity_not_found()
    rows = list(db.scalars(
        select(Submission)
        .where(Submission.activity_id == activity.id, Submission.user_id == user.id, Submission.deleted_at.is_(None))
        .order_by(Submission.id.desc())
    ))
    # Of equal marks the first one reached keeps the badge.
    scored = [row for row in rows if row.score is not None]
    best = max(scored, key=lambda row: (row.score, -row.id), default=None)
    return MySubmissions(
        best_submission_id=best.id if best else None,
        submissions=[_learner_view(db, row) for row in rows],
    )


@router.get("/submissions/{submission_id}", response_model=None)
def get_submission(
    submission_id: int,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
) -> SubmissionDetail | SubmissionView:
    row, course = _visible_submission(db, submission_id, user)
    return _detail_view(db, row) if _can_manage(user, course) else _learner_view(db, row)


@router.get("/lessons/{lesson_id}/submissions", response_model=SubmissionList)
def list_submissions(
    lesson_id: int,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    lesson, course = _get_visible_lesson(db, lesson_id, user)
    _require_managed_course(db, course.id, user)
    activity = _live_activity(db, lesson.id)
    if activity is None:
        raise _activity_not_found()
    rows = db.execute(
        select(Submission, User.display_name).join(User, User.id == Submission.user_id)
        .where(Submission.activity_id == activity.id, Submission.deleted_at.is_(None))
        .order_by(Submission.id)
    ).all()
    learners: dict[int, dict] = {}
    for row, name in rows:
        learner = learners.setdefault(row.user_id, {"user_id": row.user_id, "user_name": name, "submissions": []})
        learner["submissions"].append(SubmissionBrief(
            id=row.id, status=row.status, score=row.score,
            activity_version=row.activity_version, created_at=row.created_at,
        ))
    return SubmissionList(
        max_score=_effective_bands(activity.score_bands, activity.max_score)[1],
        learners=[SubmissionLearner(**learner, **_tally(learner["submissions"])) for learner in learners.values()],
    )


@router.get("/submissions", response_model=SubmissionOverview, response_model_exclude_unset=True)
def submission_overview(
    side: Literal["mine", "teaching"] = "mine",
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Every Lab with work handed in, across courses: one row per learner and Lab.

    mine: the caller's own, in courses they are enrolled in (as the lesson's own list asks).
    teaching: the learners of the courses the caller manages (_can_manage as a query), each
    with their group. A group is told only here, so a teacher learns none beyond these rows.
    Only the columns named here are read: no workflow, answer or feedback.
    """
    # shortcut: every attempt in scope is read and nothing is paged; page it when courses grow.
    query = (
        select(
            Submission.id, Submission.status, Submission.score, Submission.created_at,
            Submission.activity_id, Submission.user_id, User.display_name,
            Course.id.label("course_id"), Course.title.label("course_title"),
            Lesson.id.label("lesson_id"), Lesson.title.label("lesson_title"),
            LessonActivity.score_bands, LessonActivity.max_score,
        )
        .join(User, User.id == Submission.user_id)
        .join(LessonActivity, LessonActivity.id == Submission.activity_id)
        .join(Lesson, Lesson.id == LessonActivity.lesson_id)
        .join(Course, Course.id == Lesson.course_id)
        .where(
            Submission.deleted_at.is_(None), LessonActivity.deleted_at.is_(None),
            Lesson.deleted_at.is_(None), Course.deleted_at.is_(None),
        )
        .order_by(Submission.id)
    )
    if side == "mine":
        query = query.join(Enrollment, and_(
            Enrollment.course_id == Course.id, Enrollment.user_id == user.id, Enrollment.status == "active",
        )).where(Submission.user_id == user.id)
    elif user.role != "admin":
        if not user.can_teach:
            return SubmissionOverview(rows=[])
        query = query.where(Course.owner_id == user.id)
    if side == "teaching":
        query = query.outerjoin(UserGroup, UserGroup.id == User.group_id).add_columns(
            UserGroup.id.label("group_id"), UserGroup.name.label("group_name"),
        )
    groups: dict[tuple[int, int], list] = {}
    for row in db.execute(query):
        groups.setdefault((row.activity_id, row.user_id), []).append(row)
    rows = [
        SubmissionSummary(
            course_id=last.course_id, course_title=last.course_title,
            lesson_id=last.lesson_id, lesson_title=last.lesson_title,
            user_id=last.user_id, user_name=last.display_name,
            max_score=_effective_bands(last.score_bands, last.max_score)[1],
            status=last.status, **_tally(attempts),
            # Not passed at all on side=mine: see SubmissionSummary.group.
            **({"group": None if last.group_id is None else SubmissionGroup(id=last.group_id, name=last.group_name)}
               if side == "teaching" else {}),
        )
        for attempts in groups.values() for last in attempts[-1:]
    ]
    rows.sort(key=lambda r: r.last_submitted_at, reverse=True)
    return SubmissionOverview(rows=rows)


@router.patch("/submissions/{submission_id}/score", response_model=SubmissionDetail)
def override_score(
    submission_id: int,
    payload: ScoreOverride,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    row, course = _visible_submission(db, submission_id, user, lock=True)
    if not _can_manage(user, course):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="เฉพาะผู้สอนของคอร์สแก้คะแนนได้")
    maximum = _max_score(db.get(LessonActivity, row.activity_id), row)
    if payload.score > maximum:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"คะแนนเต็ม {maximum}")
    before = row.score
    row.override_score = row.score = payload.score
    row.override_reason = payload.reason
    row.updated_at = utc_now()
    _add_audit(
        db, actor_id=user.id, action="submission.score_override", target_type="submission", target_id=row.id,
        request=request, details={"before": before, "after": payload.score, "reason": payload.reason},
    )
    db.commit()
    db.refresh(row)
    return _detail_view(db, row)


@router.post("/lessons/{lesson_id}/submissions/regrade", response_model=RegradeResult)
def regrade(
    lesson_id: int,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Queue every submission of the Lab again, against the answer and criteria as they are
    now. Scores stay until the new ones arrive; an override stays for good."""
    lesson, _, _ = _lock_managed_lesson(db, lesson_id, user)
    activity = _live_activity(db, lesson.id)
    if activity is None:
        raise _activity_not_found()
    _require_reference(activity)
    rows = list(db.scalars(
        select(Submission)
        .where(Submission.activity_id == activity.id, Submission.deleted_at.is_(None))
        .order_by(Submission.id)
        .with_for_update()
    ))
    for seq, row in enumerate(rows, start=_next_seq(db)):
        row.status, row.queue_seq, row.failure_reason = "queued", seq, None
        row.structure_pct = grading_runner.structure_now(activity, row.workflow)
        row.updated_at = utc_now()
    _add_audit(
        db, actor_id=user.id, action="activity.regrade", target_type="lesson_activity", target_id=activity.id,
        request=request, details={"lesson_id": lesson.id, "version": activity.version, "count": len(rows)},
    )
    db.commit()
    for _ in rows:
        grading_runner.submit()
    return RegradeResult(queued=len(rows))
