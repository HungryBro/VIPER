import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from ..auth import optional_active_user, require_active_user, utc_now
from ..database import get_db
from ..models import AuditLog, Course, Enrollment, Lesson, LessonActivity, User
from ..schemas import (
    CourseCreate,
    CourseDelete,
    CoursePage,
    CoursePublic,
    CourseStatusUpdate,
    CourseUpdate,
    EnrollmentPublic,
    LessonLookupPublic,
    LessonMove,
    LessonPreviewPublic,
    LessonPublic,
    LessonUpdate,
)


router = APIRouter(prefix="/api/courses", tags=["courses"])
lessons_router = APIRouter(prefix="/api/lessons", tags=["lessons"])

# No 0/O/1/I/L, so a code can be read aloud and typed back.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_ATTEMPTS = 10
LIST_LIMIT = 100
# True (Q237, T13): publishing also needs at least one lesson with a complete Lab (platform.mjs
# publishBlockers). False: one lesson with content is enough.
PUBLISH_REQUIRES_LAB = True


def _can_create(user: User) -> bool:
    return user.role == "admin" or bool(user.can_teach)


def _can_manage(user: User | None, course: Course) -> bool:
    # `user` is loaded on every request, so a revoked can_teach takes effect immediately.
    if user is None:
        return False
    return user.role == "admin" or (course.owner_id == user.id and bool(user.can_teach))


def _course_query():
    # Every lookup and list goes through here, so a soft-deleted course is hidden everywhere.
    return select(Course).options(joinedload(Course.owner)).where(Course.deleted_at.is_(None))


def _enrollment_row(db: Session, course_id: int, user_id: int) -> Enrollment | None:
    # Locked so two requests cannot both flip the same row (PostgreSQL; SQLite ignores it).
    return db.scalar(
        select(Enrollment)
        .where(Enrollment.course_id == course_id, Enrollment.user_id == user_id)
        .with_for_update()
    )


def _active_enrollment(db: Session, course_id: int, user: User | None) -> Enrollment | None:
    if user is None:
        return None
    return db.scalar(
        select(Enrollment).where(
            Enrollment.course_id == course_id,
            Enrollment.user_id == user.id,
            Enrollment.status == "active",
        )
    )


def _is_enrolled(db: Session, course: Course, user: User | None) -> bool:
    return _active_enrollment(db, course.id, user) is not None


def _can_read(db: Session, course: Course, user: User | None) -> bool:
    # Who may read the lesson content.
    return _can_manage(user, course) or _is_enrolled(db, course, user)


def _is_open_to(course: Course, user: User | None) -> bool:
    # Visible without an enrollment.
    return course.status == "published" or _can_manage(user, course)


def _get_visible_course(db: Session, course_id: int, user: User | None) -> Course:
    course = db.scalar(_course_query().where(Course.id == course_id))
    if course is None or not (_is_open_to(course, user) or _is_enrolled(db, course, user)):
        # Hide a draft or archived course from anyone who neither manages it nor is enrolled.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found")
    return course


def _require_managed_course(db: Session, course_id: int, user: User) -> Course:
    # 404 when the course is hidden from this user, 403 when it is visible but not theirs to edit.
    course = _get_visible_course(db, course_id, user)
    if not _can_manage(user, course):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the course owner or an admin can edit this course",
        )
    return course


def _lesson_query():
    # Hides soft-deleted lessons and every lesson of a soft-deleted course.
    return (
        select(Lesson)
        .join(Lesson.course)
        .where(Lesson.deleted_at.is_(None), Course.deleted_at.is_(None))
    )


def _course_lessons(db: Session, course_id: int) -> list[Lesson]:
    return list(
        db.scalars(
            _lesson_query().where(Lesson.course_id == course_id).order_by(Lesson.position, Lesson.id)
        )
    )


def _get_visible_lesson(db: Session, lesson_id: int, user: User | None) -> tuple[Lesson, Course]:
    lesson = db.scalar(_lesson_query().where(Lesson.id == lesson_id))
    if lesson is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lesson not found")
    return lesson, _get_visible_course(db, lesson.course_id, user)


def _lock_lessons(db: Session, course_id: int) -> list[Lesson]:
    # Positions are read then written: lock the course row so two edits cannot interleave
    # (PostgreSQL; SQLite ignores FOR UPDATE).
    db.execute(select(Course.id).where(Course.id == course_id).with_for_update())
    return _course_lessons(db, course_id)


def _lock_managed_lesson(db: Session, lesson_id: int, user: User) -> tuple[Lesson, Course, list[Lesson]]:
    lesson, course = _get_visible_lesson(db, lesson_id, user)
    _require_managed_course(db, course.id, user)
    lessons = _lock_lessons(db, course.id)
    if lesson not in lessons:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lesson not found")
    return lesson, course, lessons


def _touch(course: Course) -> None:
    course.updated_at = utc_now()


def _lesson_view(lesson: Lesson, *, full: bool) -> LessonPublic:
    view = LessonPublic.model_validate(lesson)
    return view if full else view.model_copy(update={"content_md": "", "content_html": "", "activity": None})


def _lesson_counts(db: Session, course_ids: list[int]) -> dict[int, int]:
    rows = db.execute(
        select(Lesson.course_id, func.count(Lesson.id))
        .where(Lesson.course_id.in_(course_ids), Lesson.deleted_at.is_(None))
        .group_by(Lesson.course_id)
    )
    return dict(rows.all())


def _has_content(content_md: str, content_html: str) -> bool:
    # HTML counts only when something is left once the tags and spaces are gone.
    text = re.sub(r"<[^>]*>", "", content_html).replace("&nbsp;", " ").strip()
    return bool(text or content_md.strip())


ANSWER_MISSING_BLOCKER = "มี Lab ที่ใช้เกณฑ์เทียบเฉลยแต่ยังไม่มีเฉลย"


def _courses_missing_answers(db: Session, course_ids: list[int]) -> set[int]:
    """Courses with a lesson whose Lab compares against an answer it does not have."""
    rows = db.execute(
        select(Lesson.course_id, LessonActivity.answer_workflow, LessonActivity.criteria)
        .join(LessonActivity, LessonActivity.lesson_id == Lesson.id)
        .where(Lesson.course_id.in_(course_ids), Lesson.deleted_at.is_(None), LessonActivity.deleted_at.is_(None))
    )
    # "no_answer" and criteria None: see routers/lesson_activities.py (an older activity has an answer).
    return {
        course_id
        for course_id, workflow, criteria in rows
        if workflow.get("no_answer") and any(item["source"] == "answer" for item in criteria or [])
    }


ZERO_REFERENCE_BLOCKER = "มี Lab ที่เกณฑ์ใช้ค่าอ้างอิงเป็น 0 หรือเฉลยไม่มีค่าหรือโหนดของเกณฑ์ คะแนนข้อนั้นเชื่อถือไม่ได้หรือตรวจงานไม่สำเร็จ"


def _courses_zero_references(db: Session, course_ids: list[int]) -> set[int]:
    """Courses with a Lab whose weighted criterion has lost its node from the answer, or has a 0 or
    missing value from the answer run."""
    from .. import grading  # late: both import this router
    from .lesson_activities import _criteria, _lost_node_criteria

    rows = db.execute(
        select(Lesson.course_id, LessonActivity)
        .join(LessonActivity, LessonActivity.lesson_id == Lesson.id)
        .where(Lesson.course_id.in_(course_ids), Lesson.deleted_at.is_(None), LessonActivity.deleted_at.is_(None))
    )
    return {
        course_id
        for course_id, activity in rows
        if _lost_node_criteria(activity)
        or activity.reference_status == "done" and any(
            item["weight"] > 0 and item["source"] == "answer"
            and grading.reference_problem(item, activity.answer_workflow, activity.reference_results)
            for item in _criteria(activity)
        )
    }


NO_COMPLETE_LAB_BLOCKER = "ต้องมีอย่างน้อย 1 บทที่มีงาน Lab ครบ"


def _lab_gaps(activity: LessonActivity, lesson_has_content: bool) -> list[str]:
    """What this Lab still lacks to count as complete (Q237). Score bands have a default."""
    from .lesson_activities import HIDDEN, _allowed_types, _has_answer, needs_reference  # late: it imports this router

    gaps = []
    if not _has_answer(activity):
        gaps.append("ยังไม่มีเฉลย")
    # A Lab with nothing to run (structure only) stays "pending" for ever: that is not unfinished.
    elif needs_reference(activity) and activity.reference_status != "done":
        gaps.append("เฉลยยังรันไม่เสร็จ")
    # Q242: the lesson's own text can be the question ; missing only when both are empty.
    if not (lesson_has_content or _has_content(activity.instructions_md, activity.instructions_html)):
        gaps.append("ยังไม่มีโจทย์")
    hidden = {
        node["type"]
        for node in activity.answer_workflow["nodes"]
        if activity.node_states.get(node["id"], HIDDEN) == HIDDEN
    }
    # _allowed_types is every type unless LESSON_LIBRARY_RESTRICTED.
    if _has_answer(activity) and hidden - set(_allowed_types(activity)):
        gaps.append("โหนดที่ซ่อนในเฉลยไม่อยู่ในคลังของผู้เรียน")
    return gaps


def _lab_blockers(db: Session, course_ids: list[int]) -> dict[int, list[str]]:
    """{course_id: blockers} for the courses with no complete Lab, naming what each Lab lacks."""
    if not PUBLISH_REQUIRES_LAB:
        return {}
    rows = db.execute(
        select(Lesson.course_id, Lesson.title, Lesson.content_md, Lesson.content_html, LessonActivity)
        .join(LessonActivity, LessonActivity.lesson_id == Lesson.id)
        .where(Lesson.course_id.in_(course_ids), Lesson.deleted_at.is_(None), LessonActivity.deleted_at.is_(None))
        .order_by(Lesson.position, Lesson.id)
    )
    complete: set[int] = set()
    lacking: dict[int, list[str]] = {}
    for course_id, title, content_md, content_html, activity in rows:
        gaps = _lab_gaps(activity, _has_content(content_md, content_html))
        if not gaps:
            complete.add(course_id)
        lacking.setdefault(course_id, []).extend(f'บท "{title}": {gap}' for gap in gaps)
    # dict.fromkeys: two lessons may share a title, and the page keys its list by the text.
    return {
        course_id: list(dict.fromkeys([NO_COMPLETE_LAB_BLOCKER, *lacking.get(course_id, [])]))
        for course_id in course_ids
        if course_id not in complete
    }


def _blockers_for(contents: list[tuple[str, str]]) -> list[str]:
    if not contents:
        return ["ต้องมีบทเรียนอย่างน้อย 1 บท"]
    if not any(_has_content(md, html) for md, html in contents):
        return ["ต้องมีบทที่มีเนื้อหาอย่างน้อย 1 บท"]
    return []


def _publish_blockers(db: Session, course: Course) -> list[str]:
    blockers = _blockers_for([(lesson.content_md, lesson.content_html) for lesson in _course_lessons(db, course.id)])
    if _courses_missing_answers(db, [course.id]):
        blockers.append(ANSWER_MISSING_BLOCKER)
    if _courses_zero_references(db, [course.id]):
        blockers.append(ZERO_REFERENCE_BLOCKER)
    return blockers + _lab_blockers(db, [course.id]).get(course.id, [])


def _enrollment_stats(db: Session, course_ids: list[int], user: User | None) -> dict[int, tuple[int, bool]]:
    # {course_id: (active enrollments, is this user one of them)} in a single query.
    user_id = user.id if user is not None else None
    rows = db.execute(
        select(
            Enrollment.course_id,
            func.count(Enrollment.id),
            func.count(case((Enrollment.user_id == user_id, 1))),
        )
        .where(Enrollment.course_id.in_(course_ids), Enrollment.status == "active")
        .group_by(Enrollment.course_id)
    )
    return {course_id: (total, mine > 0) for course_id, total, mine in rows}


def _public(
    course: Course,
    user: User | None,
    lesson_count: int,
    publish_blockers: list[str] | None,
    enrollment: tuple[int, bool],
) -> CoursePublic:
    enrolled_count, enrolled = enrollment
    return CoursePublic(
        id=course.id,
        owner_id=course.owner_id,
        owner_name=course.owner.display_name,
        code=course.code,
        title=course.title,
        description=course.description,
        status=course.status,
        created_at=course.created_at,
        updated_at=course.updated_at,
        lesson_count=lesson_count,
        enrolled_count=enrolled_count,
        enrolled=enrolled,
        can_manage=_can_manage(user, course),
        publish_blockers=publish_blockers,
    )


def _public_one(db: Session, course: Course, user: User | None) -> CoursePublic:
    blockers = _publish_blockers(db, course) if _can_manage(user, course) else None
    return _public(
        course,
        user,
        _lesson_counts(db, [course.id]).get(course.id, 0),
        blockers,
        _enrollment_stats(db, [course.id], user).get(course.id, (0, False)),
    )


def _page(db: Session, query, user: User | None) -> CoursePage:
    courses = db.scalars(query.order_by(Course.updated_at.desc(), Course.id.desc())).all()
    counts = _lesson_counts(db, [course.id for course in courses])
    enrollments = _enrollment_stats(db, [course.id for course in courses], user)
    # One query for the lesson contents of every course this user manages (publish blockers).
    contents: dict[int, list[tuple[str, str]]] = {course.id: [] for course in courses if _can_manage(user, course)}
    for course_id, content_md, content_html in db.execute(
        select(Lesson.course_id, Lesson.content_md, Lesson.content_html).where(
            Lesson.course_id.in_(list(contents)), Lesson.deleted_at.is_(None)
        )
    ):
        contents[course_id].append((content_md, content_html))
    unanswered = _courses_missing_answers(db, list(contents))
    unreferenced = _courses_zero_references(db, list(contents))
    labs = _lab_blockers(db, list(contents))
    return CoursePage(
        items=[
            _public(
                course,
                user,
                counts.get(course.id, 0),
                _blockers_for(contents[course.id]) + ([ANSWER_MISSING_BLOCKER] if course.id in unanswered else [])
                + ([ZERO_REFERENCE_BLOCKER] if course.id in unreferenced else [])
                + labs.get(course.id, [])
                if course.id in contents else None,
                enrollments.get(course.id, (0, False)),
            )
            for course in courses
        ],
        next=None,
    )


def _code_in_use(db: Session, code: str, *, exclude_id: int | None = None) -> bool:
    query = select(Course.id).where(Course.code == code, Course.deleted_at.is_(None))
    if exclude_id is not None:
        query = query.where(Course.id != exclude_id)
    return db.scalar(query.limit(1)) is not None


def _code_conflict() -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Course code already in use")


def _generate_code(db: Session) -> str:
    for _ in range(CODE_ATTEMPTS):
        code = "VP-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not _code_in_use(db, code):
            return code
    # 31^6 codes: ten collisions in a row is practically impossible.
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Could not generate a course code",
    )


def _flush_course(db: Session) -> None:
    # Two requests can pass _code_in_use together; the unique index stops the second one.
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise _code_conflict() from exc


def _add_audit(
    db: Session,
    *,
    actor_id: int,
    action: str,
    target_id: int,
    request: Request,
    details: dict,
    target_type: str = "course",
    status_code: int = status.HTTP_200_OK,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            details=details,
            request_path=str(request.url.path),
            status_code=status_code,
        )
    )


@router.get("", response_model=CoursePage)
def list_courses(
    user: User | None = Depends(optional_active_user),
    db: Session = Depends(get_db),
):
    # shortcut: หน้าเดียว ไม่มี cursor, ทำ cursor เมื่อคอร์สเกิน 100
    visible = Course.status == "published"
    if user is not None:
        # Learners keep draft and archived courses they are enrolled in.
        visible = or_(
            visible,
            Course.id.in_(
                select(Enrollment.course_id).where(
                    Enrollment.user_id == user.id, Enrollment.status == "active"
                )
            ),
        )
    return _page(db, _course_query().where(visible).limit(LIST_LIMIT), user)


@router.get("/managed", response_model=CoursePage)
def list_managed_courses(
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    if not _can_create(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an admin or instructor can manage courses",
        )
    query = _course_query()
    if user.role != "admin":
        query = query.where(Course.owner_id == user.id)
    return _page(db, query, user)


@router.post("", response_model=CoursePublic, status_code=status.HTTP_201_CREATED)
def create_course(
    payload: CourseCreate,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    if not _can_create(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an admin or instructor can create a course",
        )
    if payload.code is not None and _code_in_use(db, payload.code):
        raise _code_conflict()

    course = Course(
        owner_id=user.id,
        code=payload.code or _generate_code(db),
        title=payload.title,
        description=payload.description,
        status="draft",
    )
    db.add(course)
    _flush_course(db)
    _add_audit(
        db,
        actor_id=user.id,
        action="course.create",
        target_id=course.id,
        request=request,
        details={"code": course.code, "status": course.status},
        status_code=status.HTTP_201_CREATED,
    )
    db.commit()
    return _public_one(db, db.scalar(_course_query().where(Course.id == course.id)), user)


@router.get("/{course_id}", response_model=CoursePublic)
def get_course(
    course_id: int,
    user: User | None = Depends(optional_active_user),
    db: Session = Depends(get_db),
):
    return _public_one(db, _get_visible_course(db, course_id, user), user)


@router.patch("/{course_id}", response_model=CoursePublic)
def update_course(
    course_id: int,
    payload: CourseUpdate,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    course = _require_managed_course(db, course_id, user)
    changes = {
        field: value
        for field, value in payload.model_dump(exclude_unset=True).items()
        if value is not None and value != getattr(course, field)
    }
    if changes:
        if "code" in changes and _code_in_use(db, changes["code"], exclude_id=course.id):
            raise _code_conflict()
        for field, value in changes.items():
            setattr(course, field, value)
        _flush_course(db)
        _add_audit(
            db,
            actor_id=user.id,
            action="course.update",
            target_id=course.id,
            request=request,
            details={"fields": list(changes)},
        )
        db.commit()
    return _public_one(db, db.scalar(_course_query().where(Course.id == course_id)), user)


@router.post("/{course_id}/status", response_model=CoursePublic)
def set_course_status(
    course_id: int,
    payload: CourseStatusUpdate,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    course = _require_managed_course(db, course_id, user)
    # Same lock as lesson edits, so the blockers cannot change while publishing.
    _lock_lessons(db, course.id)
    db.refresh(course, attribute_names=["status"])
    previous = course.status
    if payload.status != previous:
        if payload.status == "published":
            blockers = _publish_blockers(db, course)
            if blockers:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={"code": "publish_blocked", "blockers": blockers},
                )
        course.status = payload.status
        _add_audit(
            db,
            actor_id=user.id,
            action="course.status",
            target_id=course.id,
            request=request,
            details={"from": previous, "to": payload.status},
        )
        db.commit()
    return _public_one(db, db.scalar(_course_query().where(Course.id == course_id)), user)


def _delete_refused(code: str, status_code: int = status.HTTP_409_CONFLICT) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code})


@router.delete("/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(
    course_id: int,
    request: Request,
    payload: CourseDelete | None = None,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    course = _require_managed_course(db, course_id, user)
    # Same lock as status changes and lesson edits: neither can interleave with the checks below.
    lessons = _lock_lessons(db, course.id)
    db.refresh(course, attribute_names=["status"])
    enrolled_count = _enrollment_stats(db, [course.id], user).get(course.id, (0, False))[0]
    reason = payload.reason if payload else None
    by_admin = user.role == "admin"
    if by_admin:
        if (course.status != "draft" or enrolled_count) and reason is None:
            raise _delete_refused("reason_required", status.HTTP_422_UNPROCESSABLE_CONTENT)
    elif course.status != "draft":
        raise _delete_refused("delete_not_draft")
    elif enrolled_count:
        raise _delete_refused("delete_has_learners")

    # Soft delete. Enrollment rows stay untouched: _course_query already hides a deleted
    # course (and _lesson_query its lessons) from everyone.
    deleted_at = utc_now()
    course.deleted_at = deleted_at
    for lesson in lessons:
        lesson.deleted_at = deleted_at
    _add_audit(
        db,
        actor_id=user.id,
        action="course.delete",
        target_id=course.id,
        request=request,
        details={
            "status": course.status,
            "enrolled_count": enrolled_count,
            "reason": reason,
            "by_admin": by_admin,
        },
        status_code=status.HTTP_204_NO_CONTENT,
    )
    db.commit()


def _enrollment_conflict(code: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": code})


@router.post("/{course_id}/enroll", response_model=CoursePublic)
def enroll(
    course_id: int,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    course = _get_visible_course(db, course_id, user)
    if _can_manage(user, course):
        raise _enrollment_conflict("manager_cannot_enroll")
    if course.status != "published":
        raise _enrollment_conflict("course_closed")

    row = _enrollment_row(db, course_id, user.id)
    if row is None or row.status != "active":
        if row is None:
            db.add(Enrollment(course_id=course_id, user_id=user.id, status="active"))
        else:
            row.status = "active"
        try:
            db.flush()
        except IntegrityError:
            # A parallel request inserted the row first (and wrote the audit entry).
            db.rollback()
            row = _enrollment_row(db, course_id, user.id)
            if row is None or row.status != "active":
                raise
        else:
            _add_audit(
                db,
                actor_id=user.id,
                action="enrollment.create",
                target_id=course_id,
                request=request,
                details={},
            )
            db.commit()
    return _public_one(db, db.scalar(_course_query().where(Course.id == course_id)), user)


@router.post("/{course_id}/unenroll", response_model=CoursePublic)
def unenroll(
    course_id: int,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    course = db.scalar(_course_query().where(Course.id == course_id))
    row = _enrollment_row(db, course_id, user.id) if course is not None else None
    if row is None or row.status != "active":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Enrollment not found")
    row.status = "cancelled"
    still_visible = _is_open_to(course, user)
    _add_audit(
        db,
        actor_id=user.id,
        action="enrollment.cancel",
        target_id=course_id,
        request=request,
        details={"course_status": course.status},
        status_code=status.HTTP_200_OK if still_visible else status.HTTP_204_NO_CONTENT,
    )
    db.commit()
    if not still_visible:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    return _public_one(db, db.scalar(_course_query().where(Course.id == course_id)), user)


@router.get("/{course_id}/enrollments", response_model=list[EnrollmentPublic])
def list_enrollments(
    course_id: int,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    course = _require_managed_course(db, course_id, user)
    rows = db.execute(
        select(User.id, User.display_name, User.email, Enrollment.updated_at)
        .join(Enrollment, Enrollment.user_id == User.id)
        .where(Enrollment.course_id == course.id, Enrollment.status == "active")
        # updated_at is when the learner last joined: re-enrolling moves it.
        .order_by(Enrollment.updated_at, Enrollment.id)
    )
    return [
        EnrollmentPublic(user_id=uid, name=name, email=email, enrolled_at=joined)
        for uid, name, email, joined in rows
    ]


@router.get("/{course_id}/lessons", response_model=list[LessonPublic])
def list_lessons(
    course_id: int,
    user: User | None = Depends(optional_active_user),
    db: Session = Depends(get_db),
):
    course = _get_visible_course(db, course_id, user)
    full = _can_read(db, course, user)
    return [_lesson_view(lesson, full=full) for lesson in _course_lessons(db, course.id)]


@router.post("/{course_id}/lessons", response_model=LessonPublic, status_code=status.HTTP_201_CREATED)
def create_lesson(
    course_id: int,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    course = _require_managed_course(db, course_id, user)
    position = len(_lock_lessons(db, course.id)) + 1
    lesson = Lesson(course_id=course.id, position=position, title=f"บทเรียนที่ {position}")
    db.add(lesson)
    db.flush()
    _touch(course)
    _add_audit(
        db,
        actor_id=user.id,
        action="lesson.create",
        target_type="lesson",
        target_id=lesson.id,
        request=request,
        details={"course_id": course.id},
        status_code=status.HTTP_201_CREATED,
    )
    db.commit()
    db.refresh(lesson)
    return _lesson_view(lesson, full=True)


@lessons_router.get("/{lesson_id}", response_model=LessonLookupPublic)
def get_lesson(
    lesson_id: int,
    user: User | None = Depends(optional_active_user),
    db: Session = Depends(get_db),
):
    lesson, course = _get_visible_lesson(db, lesson_id, user)
    if _can_read(db, course, user):
        return LessonLookupPublic(locked=False, lesson=_lesson_view(lesson, full=True))
    return LessonLookupPublic(locked=True, lesson=LessonPreviewPublic.model_validate(lesson))


@lessons_router.patch("/{lesson_id}", response_model=LessonPublic)
def update_lesson(
    lesson_id: int,
    payload: LessonUpdate,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    lesson, course, _ = _lock_managed_lesson(db, lesson_id, user)
    changes = {
        field: value
        for field, value in payload.model_dump(exclude_unset=True).items()
        if value != getattr(lesson, field)
    }
    if changes:
        for field, value in changes.items():
            setattr(lesson, field, value)
        _touch(course)
        _add_audit(
            db,
            actor_id=user.id,
            action="lesson.update",
            target_type="lesson",
            target_id=lesson.id,
            request=request,
            details={"fields": list(changes)},
        )
        db.commit()
        db.refresh(lesson)
    return _lesson_view(lesson, full=True)


@lessons_router.delete("/{lesson_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_lesson(
    lesson_id: int,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    lesson, course, lessons = _lock_managed_lesson(db, lesson_id, user)
    lesson.deleted_at = utc_now()
    for position, other in enumerate((item for item in lessons if item is not lesson), start=1):
        other.position = position
    _touch(course)
    _add_audit(
        db,
        actor_id=user.id,
        action="lesson.delete",
        target_type="lesson",
        target_id=lesson.id,
        request=request,
        details={"course_id": course.id},
        status_code=status.HTTP_204_NO_CONTENT,
    )
    db.commit()


@lessons_router.post("/{lesson_id}/move", response_model=list[LessonPublic])
def move_lesson(
    lesson_id: int,
    payload: LessonMove,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    lesson, course, lessons = _lock_managed_lesson(db, lesson_id, user)
    index = lessons.index(lesson)
    swap = index + payload.direction
    if 0 <= swap < len(lessons):
        lessons[index], lessons[swap] = lessons[swap], lessons[index]
        for position, item in enumerate(lessons, start=1):
            item.position = position
        _touch(course)
        db.commit()
    return [_lesson_view(item, full=True) for item in _course_lessons(db, course.id)]
