"""Trash and permanent purge (todo T12)."""
import os
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from server import trash, utils_io
from server.auth import utc_now
from server.database import Base
from server.main import app
from server.models import (
    AuditLog, Comment, Course, Enrollment, Lesson, LessonActivity, LessonAsset, PlatformSetting, Submission,
    Template,
)
from test_templates_api import add_user, authenticate, make_client, make_engine

WORKFLOW = {"version": 1, "nodes": [], "edges": []}


@pytest.fixture
def env():
    engine = make_engine()
    Base.metadata.create_all(engine)
    users = {
        "admin": add_user(engine, "t-admin", "admin@example.com", role="admin"),
        "teacher": add_user(engine, "t-teacher", "teacher@example.com"),
        "learner": add_user(engine, "t-learner", "learner@example.com"),
    }
    with Session(engine) as db:
        db.get(type(users["teacher"]), users["teacher"].id).can_teach = True
        db.commit()
    try:
        with make_client(engine) as client:

            def login(key: str):
                client.cookies.clear()
                authenticate(client, users[key].id)
                assert client.get("/api/auth/me").json()["id"] == users[key].id
                return client

            yield engine, users, login
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


@pytest.fixture
def purging(monkeypatch):
    monkeypatch.setattr(trash, "TRASH_PURGE_ENABLED", True)


def add(engine, row) -> int:
    with Session(engine) as db:
        db.add(row)
        db.commit()
        return getattr(row, "id", None)


def make_course(engine, users, code="IMG-1", **values) -> int:
    return add(engine, Course(owner_id=users["teacher"].id, code=code, title=code, description="d", **values))


def make_lesson(engine, course_id, position=1, **values) -> int:
    return add(engine, Lesson(course_id=course_id, position=position, title=f"L{position}", **values))


def make_lab(engine, lesson_id, **values) -> int:
    return add(engine, LessonActivity(
        lesson_id=lesson_id, answer_workflow=WORKFLOW, input_refs=[], node_states={}, allowed_node_types=[],
        hints=[], weights={"structure": 50, "result": 50}, tolerances={}, **values))


def make_submission(engine, users, lesson_id, activity_id, **values) -> int:
    return add(engine, Submission(
        lesson_id=lesson_id, activity_id=activity_id, activity_version=1, user_id=users["learner"].id,
        workflow=WORKFLOW, status="done", queue_seq=1, score=8, auto_score=8, **values))


def make_asset(engine, lesson_id, **values) -> tuple[int, str]:
    key = utils_io.store_bytes("lessons", b"data", ".png")
    return add(engine, LessonAsset(lesson_id=lesson_id, kind="image", name="a.png", storage_key=key, **values)), key


def exists(engine, model, row_id) -> bool:
    with Session(engine) as db:
        return db.get(model, row_id) is not None


def listed(client) -> dict:
    response = client.get("/api/admin/trash")
    assert response.status_code == 200
    return {(item["kind"], item["id"]): item for item in response.json()}


def restore(client, kind, row_id):
    return client.post(f"/api/admin/trash/{kind}/{row_id}/restore")


def run_purge(engine, now=None) -> int:
    with Session(engine) as db:
        return trash.purge(db, now)


def test_only_an_admin_may_list_or_restore(env):
    engine, users, login = env
    course = make_course(engine, users, deleted_at=utc_now())
    for who in ("teacher", "learner"):  # the teacher owns the course and still may not
        client = login(who)
        assert client.get("/api/admin/trash").status_code == 403
        assert restore(client, "course", course).status_code == 403
    with Session(engine) as db:
        assert db.get(Course, course).deleted_at is not None


def test_the_list_has_who_why_and_days_left(env):
    engine, users, login = env
    course = make_course(engine, users, status="published")
    lesson = make_lesson(engine, course)
    old_course = make_course(engine, users, code="OLD-1", deleted_at=utc_now() - timedelta(days=45))
    other = make_course(engine, users, code="IMG-2")
    alone = make_lesson(engine, other)
    lab_lesson = make_lesson(engine, other, position=2)
    lab = make_lab(engine, lab_lesson)

    admin = login("admin")
    assert admin.request("DELETE", f"/api/courses/{course}", json={"reason": "ซ้ำ"}).status_code == 204
    teacher = login("teacher")
    assert teacher.delete(f"/api/lessons/{alone}").status_code == 204
    assert teacher.delete(f"/api/lessons/{lab_lesson}/activity").status_code == 200

    items = listed(login("admin"))
    # the lesson that went with its course is not a row of its own
    assert set(items) == {("course", course), ("course", old_course), ("lesson", alone), ("lab", lab)}
    assert ("lesson", lesson) not in items
    assert (items["course", course]["deleted_by"], items["course", course]["reason"]) == ("admin", "ซ้ำ")
    assert items["course", course]["days_left"] == 30
    assert (items["lesson", alone]["deleted_by"], items["lesson", alone]["reason"]) == ("teacher", None)
    assert items["lab", lab]["deleted_by"] == "teacher"
    old = items["course", old_course]  # deleted without an audit row
    assert (old["deleted_by"], old["reason"], old["days_left"]) == (None, None, 0)


def test_restoring_a_course_gives_the_learner_the_course_and_score_back(env):
    engine, users, login = env
    course = make_course(engine, users, status="published")
    earlier = utc_now() - timedelta(days=2)
    gone = make_lesson(engine, course, position=1, deleted_at=earlier)
    lesson = make_lesson(engine, course, position=1)
    lab = make_lab(engine, lesson)
    make_submission(engine, users, lesson, lab)
    add(engine, Enrollment(course_id=course, user_id=users["learner"].id, status="active"))

    url = f"/api/lessons/{lesson}/submissions/mine"
    before = login("learner").get(url).json()
    assert [item["score"] for item in before["submissions"]] == [8]
    assert login("admin").request("DELETE", f"/api/courses/{course}", json={"reason": "x"}).status_code == 204
    assert login("learner").get(f"/api/courses/{course}").status_code == 404

    admin = login("admin")
    assert restore(admin, "course", course).status_code == 204
    assert restore(admin, "course", course).status_code == 404  # no longer in the trash
    assert set(listed(admin)) == {("lesson", gone)}  # deleted on its own: stays
    learner = login("learner")
    assert learner.get(f"/api/courses/{course}").status_code == 200
    assert [row["id"] for row in learner.get(f"/api/courses/{course}/lessons").json()] == [lesson]
    assert learner.get(url).json() == before
    with Session(engine) as db:
        log = db.scalar(select(AuditLog).where(AuditLog.action == "trash.restore"))
        assert (log.actor_id, log.target_type, log.target_id) == (users["admin"].id, "course", str(course))


def test_restore_refusals_and_a_restored_lesson_goes_last(env):
    engine, users, login = env
    dead = make_course(engine, users, code="DUP-1", deleted_at=utc_now())
    dead_lesson = make_lesson(engine, dead, deleted_at=utc_now() - timedelta(days=1))
    make_course(engine, users, code="DUP-1")
    live = make_course(engine, users, code="IMG-9")
    first = make_lesson(engine, live, position=1, deleted_at=utc_now())
    make_lesson(engine, live, position=1)
    lab_under_dead_lesson = make_lab(engine, first, deleted_at=utc_now())
    admin = login("admin")

    taken = restore(admin, "course", dead)
    assert taken.status_code == 409 and "รหัสคอร์ส" in taken.json()["detail"]
    blocked = restore(admin, "lesson", dead_lesson)
    assert (blocked.status_code, blocked.json()["detail"]) == (409, "กู้คอร์สก่อน")
    blocked = restore(admin, "lab", lab_under_dead_lesson)
    assert (blocked.status_code, blocked.json()["detail"]) == (409, "กู้บทก่อน")

    assert restore(admin, "lesson", first).status_code == 204
    with Session(engine) as db:
        assert (db.get(Lesson, first).position, db.get(Course, dead).deleted_at is None) == (2, False)
    newer = make_lab(engine, first)
    assert restore(admin, "lab", lab_under_dead_lesson).status_code == 409  # the lesson has a new Lab
    with Session(engine) as db:
        db.get(LessonActivity, newer).deleted_at = utc_now()
        db.commit()
    assert restore(admin, "lab", lab_under_dead_lesson).status_code == 204


def test_nothing_is_purged_while_the_switch_is_off(env):
    engine, users, _ = env
    assert trash.TRASH_PURGE_ENABLED is False
    course = make_course(engine, users, deleted_at=utc_now() - timedelta(days=400))
    _, key = make_asset(engine, make_lesson(engine, course))
    assert run_purge(engine) == 0
    trash.run_once()  # would fail on the empty default database if it went that far
    assert exists(engine, Course, course) and os.path.isfile(utils_io.storage_path(key))


def test_the_edge_of_the_retention_time(env, purging):
    engine, users, _ = env
    now = utc_now()
    young = make_course(engine, users, code="Y", deleted_at=now - timedelta(days=29, hours=23))
    old = make_course(engine, users, code="O", deleted_at=now - timedelta(days=30, minutes=1))
    assert run_purge(engine, now) == 1
    assert exists(engine, Course, young) and not exists(engine, Course, old)
    add(engine, PlatformSetting(key="trash_retention_days", value=7))  # read on every run
    assert run_purge(engine, now) == 1
    assert not exists(engine, Course, young)


def test_a_purge_removes_rows_files_and_orphan_covers_and_can_run_again(env, purging):
    engine, users, _ = env
    old = utc_now() - timedelta(days=31)
    course = make_course(engine, users, deleted_at=old)
    lesson = make_lesson(engine, course, deleted_at=old)
    lab = make_lab(engine, lesson)
    submission = make_submission(engine, users, lesson, lab)
    asset, key = make_asset(engine, lesson)
    cached = utils_io.materialize(key)
    enrollment = add(engine, Enrollment(course_id=course, user_id=users["learner"].id, status="active"))

    live = make_course(engine, users, code="LIVE")
    live_lesson = make_lesson(engine, live)
    _, live_key = make_asset(engine, live_lesson)
    lone_asset, lone_key = make_asset(engine, live_lesson, deleted_at=old)

    def cover() -> str:
        return utils_io.store_bytes("template_covers", b"img", ".png")

    def age(cover_key: str) -> None:
        os.utime(utils_io.storage_path(cover_key), (old.timestamp(), old.timestamp()))

    def template(**values) -> int:
        return add(engine, Template(owner_id=users["teacher"].id, name="t", workflow=WORKFLOW, **values))

    used, orphan, fresh, of_dead, of_official = cover(), cover(), cover(), cover(), cover()
    for cover_key in (used, orphan, of_dead, of_official):
        age(cover_key)
    kept = template(cover_key=used)
    dead = template(cover_key=of_dead, deleted_at=old)
    add(engine, Comment(template_id=dead, author_id=users["learner"].id, body="c"))
    official = template(cover_key=of_official, deleted_at=old, is_official=True, official_key="k")

    assert run_purge(engine) == 8  # course, lesson, lab, submission, 2 assets, template, orphan cover
    for model, row_id in ((Course, course), (Lesson, lesson), (LessonActivity, lab), (Submission, submission),
                          (LessonAsset, asset), (LessonAsset, lone_asset), (Enrollment, enrollment),
                          (Template, dead)):
        assert not exists(engine, model, row_id), model.__name__
    for gone in (key, lone_key, orphan, of_dead):
        assert not os.path.exists(utils_io.storage_path(gone))
    assert not os.path.exists(cached)
    for stays in (live_key, used, fresh, of_official):
        assert os.path.isfile(utils_io.storage_path(stays))
    assert exists(engine, Template, kept) and exists(engine, Template, official)
    with Session(engine) as db:
        kinds = sorted(db.scalars(select(AuditLog.target_type).where(AuditLog.action == "trash.purge")))
    assert kinds == ["course", "lesson", "lesson_activity", "lesson_asset", "lesson_asset", "submission",
                     "template", "template_cover"]
    assert run_purge(engine) == 0
