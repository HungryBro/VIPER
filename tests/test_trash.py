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
    AuditLog, Comment, Course, Enrollment, Lesson, LessonActivity, LessonAnswerVersion,
    LessonAsset, PlatformSetting, Submission, Template,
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


def test_nothing_is_purged_while_the_switch_is_off(env, monkeypatch):
    engine, users, _ = env
    assert trash.TRASH_PURGE_ENABLED is True  # Q247
    monkeypatch.setattr(trash, "TRASH_PURGE_ENABLED", False)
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


def test_a_purge_removes_rows_files_and_orphan_covers_and_can_run_again(env, purging, monkeypatch):
    engine, users, _ = env
    monkeypatch.setattr(trash, "PURGE_ORPHAN_COVERS", True)  # off by default (Q248)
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


def test_by_default_a_cover_no_template_names_is_kept(env, purging):
    engine, users, _ = env
    assert trash.PURGE_ORPHAN_COVERS is False  # Q248
    old = utc_now() - timedelta(days=31)
    orphan = utils_io.store_bytes("template_covers", b"img", ".png")
    of_dead = utils_io.store_bytes("template_covers", b"img", ".png")
    for key in (orphan, of_dead):
        os.utime(utils_io.storage_path(key), (old.timestamp(), old.timestamp()))
    add(engine, Template(owner_id=users["teacher"].id, name="t", workflow=WORKFLOW, cover_key=of_dead,
                         deleted_at=old))
    assert run_purge(engine) == 1  # the template; its cover went through the trash with it
    assert os.path.isfile(utils_io.storage_path(orphan))
    assert not os.path.exists(utils_io.storage_path(of_dead))


def picked(*refs) -> dict:
    return {"items": [{"kind": kind, "id": row_id} for kind, row_id in refs]}


def preview(client, *refs):
    return client.post("/api/admin/trash/preview", json=picked(*refs))


def purge_now(client, *refs):
    return client.post("/api/admin/trash/purge", json=picked(*refs))


def counts(courses=0, lessons=0, labs=0, files=0, submissions=0, enrollments=0) -> dict:
    return dict(courses=courses, lessons=lessons, labs=labs, files=files,
                submissions=submissions, enrollments=enrollments)


@pytest.fixture
def full_course(env):
    """A deleted course: a live-at-delete lesson with a Lab, file, work and history, one lesson deleted
    earlier on its own, and one enrollment."""
    engine, users, _ = env
    now = utc_now()
    course = make_course(engine, users, deleted_at=now)
    lesson = make_lesson(engine, course, deleted_at=now)
    lab = make_lab(engine, lesson, deleted_at=now)
    version = add(engine, LessonAnswerVersion(activity_id=lab, version=1, answer_workflow=WORKFLOW,
                                              asset_ids=[]))
    submission = make_submission(engine, users, lesson, lab, deleted_at=now)
    asset, key = make_asset(engine, lesson, deleted_at=now)
    earlier = make_lesson(engine, course, position=2, deleted_at=now - timedelta(days=2))
    enrollment = add(engine, Enrollment(course_id=course, user_id=users["learner"].id, status="active"))
    rows = [(Course, course), (Lesson, lesson), (Lesson, earlier), (LessonActivity, lab),
            (LessonAnswerVersion, version), (Submission, submission), (LessonAsset, asset),
            (Enrollment, enrollment)]
    return {"course": course, "lesson": lesson, "earlier": earlier, "lab": lab, "key": key, "rows": rows}


def assert_all(engine, made, there: bool):
    for model, row_id in made["rows"]:
        assert exists(engine, model, row_id) is there, model.__name__
    assert os.path.isfile(utils_io.storage_path(made["key"])) is there


def test_only_an_admin_may_preview_or_delete_for_good(env, full_course):
    engine, _, login = env
    for who in ("teacher", "learner"):  # the teacher owns the course and still may not
        client = login(who)
        assert preview(client, ("course", full_course["course"])).status_code == 403
        assert purge_now(client, ("course", full_course["course"])).status_code == 403
    assert_all(engine, full_course, True)


def test_a_preview_counts_each_row_once_and_deletes_nothing(env, full_course):
    engine, _, login = env
    course, lesson, lab = full_course["course"], full_course["lesson"], full_course["lab"]
    body = preview(login("admin"), ("course", course), ("lesson", full_course["earlier"]), ("lab", lab),
                   ("lab", lab)).json()
    assert body["total"] == counts(courses=1, lessons=2, labs=1, files=1, submissions=1, enrollments=1)
    assert [(i["kind"], i["included_in"], i["counts"]) for i in body["items"]] == [
        ("course", None, counts(lessons=2, labs=1, files=1, submissions=1, enrollments=1)),
        ("lesson", 'คอร์ส "IMG-1"', counts()),
        ("lab", 'คอร์ส "IMG-1"', counts(submissions=1)),
    ]
    alone = preview(login("admin"), ("lesson", lesson), ("lab", lab)).json()
    assert alone["total"] == counts(lessons=1, labs=1, files=1, submissions=1)
    assert [i["included_in"] for i in alone["items"]] == [None, 'บท "L1"']
    assert_all(engine, full_course, True)


def test_deleting_a_course_for_good_with_the_automatic_purge_off(env, full_course, monkeypatch):
    engine, users, login = env
    monkeypatch.setattr(trash, "TRASH_PURGE_ENABLED", False)
    admin = login("admin")
    course = full_course["course"]
    assert purge_now(admin, ("course", course), ("lab", full_course["lab"])).status_code == 204
    assert_all(engine, full_course, False)
    assert listed(admin) == {}
    with Session(engine) as db:
        logs = list(db.scalars(select(AuditLog).where(AuditLog.action == "trash.purge")))
    assert sorted(log.target_type for log in logs) == [
        "course", "lesson", "lesson", "lesson_activity", "lesson_asset", "submission"]
    assert {log.actor_id for log in logs} == {users["admin"].id}


def test_deleting_a_lesson_or_a_lab_for_good_keeps_the_rest(env):
    engine, users, login = env
    now = utc_now()
    course = make_course(engine, users)
    lesson = make_lesson(engine, course, position=1, deleted_at=now)
    lab = make_lab(engine, lesson, deleted_at=now)
    work = make_submission(engine, users, lesson, lab, deleted_at=now)
    asset, key = make_asset(engine, lesson, deleted_at=now)
    kept_lesson = make_lesson(engine, course, position=1)
    old_lab = make_lab(engine, kept_lesson, deleted_at=now)
    old_work = make_submission(engine, users, kept_lesson, old_lab, deleted_at=now)
    new_lab = make_lab(engine, kept_lesson)
    new_work = make_submission(engine, users, kept_lesson, new_lab)
    _, kept_key = make_asset(engine, kept_lesson)
    shared = add(engine, LessonAsset(lesson_id=kept_lesson, kind="image", name="s.png",
                                     storage_key=make_asset(engine, lesson)[1]))
    admin = login("admin")

    assert purge_now(admin, ("lab", old_lab)).status_code == 204
    assert not exists(engine, LessonActivity, old_lab) and not exists(engine, Submission, old_work)
    assert exists(engine, LessonActivity, new_lab) and exists(engine, Submission, new_work)
    assert exists(engine, Lesson, lesson)

    assert purge_now(admin, ("lesson", lesson)).status_code == 204
    for model, row_id in ((Lesson, lesson), (LessonActivity, lab), (Submission, work), (LessonAsset, asset)):
        assert not exists(engine, model, row_id), model.__name__
    assert not os.path.exists(utils_io.storage_path(key))
    assert exists(engine, Course, course) and exists(engine, Lesson, kept_lesson)
    assert os.path.isfile(utils_io.storage_path(kept_key))
    with Session(engine) as db:  # the file another lesson still names is kept
        assert os.path.isfile(utils_io.storage_path(db.get(LessonAsset, shared).storage_key))


def test_one_bad_pick_deletes_nothing(env, full_course):
    engine, users, login = env
    live = make_course(engine, users, code="LIVE")
    admin = login("admin")
    for bad in (("course", live), ("lesson", 999999), ("lab", 999999)):
        assert preview(admin, bad).status_code == 404
        assert purge_now(admin, ("course", full_course["course"]), bad).status_code == 404
    assert exists(engine, Course, live)
    assert_all(engine, full_course, True)
    assert admin.post("/api/admin/trash/purge", json={"items": []}).status_code == 422
    assert purge_now(admin, *[("lab", n) for n in range(201)]).status_code == 422
