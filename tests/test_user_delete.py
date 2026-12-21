"""Q293: an admin deletes a user account for good, and other people's work survives it."""
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from server import utils_io
from server.models import (
    AuditLog, Comment, Course, Enrollment, LessonActivity, LessonDraft, Submission, Template, TrainingJob, User,
)
from test_templates_api import add_user
from test_trash import WORKFLOW, add, env, exists, make_asset, make_course, make_lab, make_lesson, make_submission  # noqa: F401


def url(user) -> str:
    return f"/api/admin/users/{getattr(user, 'id', user)}"


def template(owner, **values) -> Template:
    return Template(owner_id=owner.id, name="T", description="", workflow=WORKFLOW, **values)


@pytest.fixture
def lab(env):  # noqa: F811
    engine, users, _ = env
    course = make_course(engine, users)
    lesson = make_lesson(engine, course)
    return course, lesson, make_lab(engine, lesson)


def test_only_an_admin_may_look_or_delete(env):  # noqa: F811
    engine, users, login = env
    for key in ("learner", "teacher"):
        client = login(key)
        assert client.get(url(users["learner"]) + "/deletion").status_code == 403
        assert client.delete(url(users["learner"])).status_code == 403
    client.cookies.clear()
    assert client.delete(url(users["learner"])).status_code == 401
    assert exists(engine, User, users["learner"].id)


def test_deleting_a_learner_removes_their_work_only(env, lab):  # noqa: F811
    engine, users, login = env
    course, lesson, activity = lab
    learner, teacher = users["learner"], users["teacher"]
    other = add_user(engine, "t-other", "other@example.com")
    mine = make_submission(engine, users, lesson, activity)
    theirs = make_submission(engine, {"learner": other}, lesson, activity)
    for user in (learner, other):
        add(engine, Enrollment(course_id=course, user_id=user.id))
        add(engine, LessonDraft(lesson_id=lesson, user_id=user.id, workflow=WORKFLOW))
    cover = utils_io.store_bytes("template_covers", b"cover", ".png")
    own = add(engine, template(learner, cover_key=cover))
    kept = add(engine, template(teacher, visibility="public"))
    on_own = add(engine, Comment(template_id=own, author_id=other.id, body="x"))
    on_kept = add(engine, Comment(template_id=kept, author_id=learner.id, body="x"))
    job = add(engine, TrainingJob(job_id="j", user_id=learner.id, status="success"))
    log = add(engine, AuditLog(actor_id=learner.id, action="auth.login", details={}))

    client = login("admin")
    seen = client.get(url(learner) + "/deletion").json()
    assert seen == {"blockers": [], "counts": {
        "submissions": 1, "templates": 1, "comments": 1, "enrollments": 1, "drafts": 1}}
    assert exists(engine, User, learner.id)
    assert client.delete(url(learner)).status_code == 204

    for model, row in ((User, learner.id), (Submission, mine), (Template, own), (Comment, on_own), (Comment, on_kept)):
        assert not exists(engine, model, row), model
    for model, row in ((User, other.id), (Submission, theirs), (Template, kept), (Course, course)):
        assert exists(engine, model, row), model
    assert not utils_io.os.path.exists(utils_io.storage_path(cover))
    with Session(engine) as db:
        assert db.scalars(select(Enrollment.user_id)).all() == [other.id]
        assert db.scalars(select(LessonDraft.user_id)).all() == [other.id]
        assert db.get(TrainingJob, job).user_id is None and db.get(AuditLog, log).actor_id is None
        entry = db.scalar(select(AuditLog).where(AuditLog.action == "user.delete"))
        assert (entry.actor_id, entry.target_id) == (users["admin"].id, str(learner.id))
        assert entry.details["email"] == "learner@example.com" and entry.details["submissions"] == 1
    assert client.delete(url(learner)).status_code == 404


def test_a_course_owner_is_refused_and_nothing_is_lost(env, lab):  # noqa: F811
    engine, users, login = env
    submission = make_submission(engine, users, lab[1], lab[2])
    client = login("admin")
    assert "คอร์ส 1 คอร์ส" in client.get(url(users["teacher"]) + "/deletion").json()["blockers"][0]
    assert client.delete(url(users["teacher"])).status_code == 409
    with Session(engine) as db:
        db.get(Course, lab[0]).deleted_at = db.get(Course, lab[0]).created_at  # in the Bin: still restorable
        db.commit()
    assert client.delete(url(users["teacher"])).status_code == 409
    for model, row in ((User, users["teacher"].id), (Course, lab[0]), (Submission, submission)):
        assert exists(engine, model, row)


def test_the_answer_of_someone_elses_lesson_goes_to_the_course_owner(env, lab):  # noqa: F811
    engine, users, login = env
    helper = add_user(engine, "t-helper", "helper@example.com", role="admin")
    answer = add(engine, template(helper, kind="lesson_answer", lesson_id=lab[1]))
    asset, _ = make_asset(engine, lab[1], created_by=helper.id)
    with Session(engine) as db:
        activity = db.get(LessonActivity, lab[2])
        activity.source_template_id, activity.answer_set_by, activity.created_by = answer, helper.id, helper.id
        db.commit()
    client = login("admin")
    assert client.get(url(helper) + "/deletion").json()["counts"]["templates"] == 0
    assert client.delete(url(helper)).status_code == 204
    with Session(engine) as db:
        activity = db.get(LessonActivity, lab[2])
        assert (activity.source_template_id, activity.answer_set_by, activity.created_by) == (answer, None, None)
        assert db.get(Template, answer).owner_id == users["teacher"].id


def test_accounts_that_can_never_be_deleted(env, monkeypatch):  # noqa: F811
    import dataclasses

    from server import user_delete
    engine, users, login = env
    system = add_user(engine, "sys", "sys@example.com")
    with Session(engine) as db:
        db.get(User, system.id).provider = "system"
        db.commit()
    monkeypatch.setattr(user_delete, "settings", dataclasses.replace(
        user_delete.settings, admin_emails=frozenset({"teacher@example.com"})))
    client = login("admin")
    for user in (users["admin"], system, users["teacher"]):
        assert client.delete(url(user)).status_code == 409
        assert exists(engine, User, user.id)


@pytest.mark.parametrize("make", [
    lambda users, lab: Submission(lesson_id=lab[1], activity_id=lab[2], activity_version=1, status="running",
                                  user_id=users["learner"].id, workflow=WORKFLOW, queue_seq=1),
    lambda users, lab: TrainingJob(job_id="j", user_id=users["learner"].id, status="queued"),
    lambda users, lab: template(users["learner"], is_official=True, visibility="public"),
])
def test_running_work_and_official_templates_stop_the_deletion(env, lab, make):  # noqa: F811
    engine, users, login = env
    row = make(users, lab)
    kept = type(row), add(engine, row)
    assert login("admin").delete(url(users["learner"])).status_code == 409
    assert exists(engine, User, users["learner"].id) and exists(engine, *kept)
