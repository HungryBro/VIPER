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


# ---- B2: delete several accounts at once ----------------------------------

BULK = "/api/admin/users/bulk-delete"


@pytest.fixture
def mixed(env, lab, monkeypatch):  # noqa: F811
    """Two deletable learners with work, and one of every account that must stay."""
    import dataclasses

    from server import user_delete
    engine, users, _ = env
    course, lesson, activity = lab
    ids = {key: user.id for key, user in users.items()}
    for name in ("second", "official", "running", "system", "boss"):
        ids[name] = add_user(engine, f"t-{name}", f"{name}@example.com").id
    with Session(engine) as db:
        db.get(User, ids["system"]).provider = "system"
        db.commit()
    monkeypatch.setattr(user_delete, "settings", dataclasses.replace(
        user_delete.settings, admin_emails=frozenset({"boss@example.com"})))

    covers = {name: utils_io.store_bytes("template_covers", name.encode(), ".png") for name in ("learner", "second")}
    for name, cover in covers.items():
        add(engine, template(users["learner"] if name == "learner" else User(id=ids[name]), cover_key=cover))
        add(engine, Enrollment(course_id=course, user_id=ids[name]))
    add(engine, LessonDraft(lesson_id=lesson, user_id=ids["learner"], workflow=WORKFLOW))
    make_submission(engine, users, lesson, activity)
    shown = add(engine, template(users["learner"], visibility="public"))
    add(engine, Comment(template_id=shown, author_id=ids["second"], body="x"))
    add(engine, template(User(id=ids["official"]), is_official=True, visibility="public"))
    add(engine, TrainingJob(job_id="run", user_id=ids["running"], status="queued"))
    return ids, {name: utils_io.storage_path(cover) for name, cover in covers.items()}


def untouched(engine, ids, files) -> bool:
    with Session(engine) as db:
        return (set(ids.values()) <= set(db.scalars(select(User.id)))
                and db.scalars(select(AuditLog).where(AuditLog.action == "user.delete")).all() == []
                and all(utils_io.os.path.exists(path) for path in files.values()))


TOTAL = {"submissions": 1, "templates": 3, "comments": 1, "enrollments": 2, "drafts": 1}


def test_bulk_preview_and_delete_with_a_mixed_selection(env, mixed):  # noqa: F811
    engine, users, login = env
    ids, files = mixed
    picked = [*ids.values(), 9999]
    client = login("admin")

    preview = client.post(BULK, json={"user_ids": picked, "dry_run": True})
    assert preview.status_code == 200
    body = preview.json()
    assert body["deleted"] == [
        {"id": ids["learner"], "display_name": "learner", "email": "learner@example.com"},
        {"id": ids["second"], "display_name": "second", "email": "second@example.com"},
    ]
    assert body["counts"] == TOTAL
    reasons = {row["id"]: row["reason"] for row in body["skipped"]}
    assert set(reasons) == {ids["admin"], ids["teacher"], ids["official"], ids["running"], ids["system"],
                            ids["boss"], 9999}
    for name, part in (("admin", "ตัวเอง"), ("teacher", "คอร์ส 1 คอร์ส"), ("official", "Official"),
                       ("running", "กำลังตรวจหรือเทรน"), ("system", "บัญชีระบบ"), ("boss", "ผู้ดูแลหลัก")):
        assert part in reasons[ids[name]], name
    assert reasons[9999] == "ไม่มีบัญชีนี้แล้ว"
    nobody = client.post(BULK, json={"user_ids": [ids["admin"]], "dry_run": True}).json()
    assert nobody["deleted"] == [] and nobody["counts"] == dict.fromkeys(TOTAL, 0)
    assert untouched(engine, ids, files)

    assert client.post(BULK, json={"user_ids": picked}).status_code == 422  # expected missing
    for wrong in (0, 1, 3):
        refused = client.post(BULK, json={"user_ids": picked, "expected": wrong})
        assert refused.status_code == 409 and "ยังไม่ได้ลบใคร" in refused.json()["detail"]
    assert untouched(engine, ids, files)

    done = client.post(BULK, json={"user_ids": picked, "expected": 2})
    assert done.status_code == 200 and done.json() == body
    with Session(engine) as db:
        left = set(db.scalars(select(User.id)))
        assert left == set(ids.values()) - {ids["learner"], ids["second"]}
        entries = db.scalars(select(AuditLog).where(AuditLog.action == "user.delete").order_by(AuditLog.id)).all()
        assert [(e.actor_id, e.target_type, e.target_id) for e in entries] == [
            (ids["admin"], "user", str(ids["learner"])), (ids["admin"], "user", str(ids["second"]))]
        # the comment went with the first person's template, and is still in the second person's record
        assert entries[1].details == {"name": "second", "email": "second@example.com", "submissions": 0,
                                      "templates": 1, "comments": 1, "enrollments": 1, "drafts": 0}
        assert entries[0].details["templates"] == 2 and entries[0].details["submissions"] == 1
    assert not any(utils_io.os.path.exists(path) for path in files.values())


def test_bulk_delete_gives_someone_elses_lesson_answer_to_the_course_owner(env, lab):  # noqa: F811
    engine, users, login = env
    helper = add_user(engine, "t-helper", "helper@example.com", role="admin")
    answer = add(engine, template(helper, kind="lesson_answer", lesson_id=lab[1]))
    client = login("admin")
    assert client.post(BULK, json={"user_ids": [helper.id], "expected": 1}).status_code == 200
    with Session(engine) as db:
        assert db.get(Template, answer).owner_id == users["teacher"].id


def test_bulk_delete_error_part_way_deletes_nobody_and_removes_no_file(env, mixed, monkeypatch):  # noqa: F811
    from server import user_delete
    engine, _, login = env
    ids, files = mixed
    real, seen = user_delete.delete_user, []

    def fail_on_second(db, target):
        seen.append(target.id)
        keys = real(db, target)
        if len(seen) == 2:
            raise RuntimeError("boom")
        return keys

    monkeypatch.setattr(user_delete, "delete_user", fail_on_second)
    client = login("admin")
    with pytest.raises(RuntimeError):
        client.post(BULK, json={"user_ids": [ids["learner"], ids["second"]], "expected": 2})
    assert seen == [ids["learner"], ids["second"]] and untouched(engine, ids, files)


def test_bulk_delete_of_the_listed_people_is_refused_when_one_becomes_blocked(env, lab):  # noqa: F811
    engine, users, login = env
    first, second = (add_user(engine, f"t-{name}", f"{name}@example.com") for name in ("first", "second"))
    client = login("admin")
    seen = client.post(BULK, json={"user_ids": [first.id, second.id, users["teacher"].id], "dry_run": True}).json()
    listed = [row["id"] for row in seen["deleted"]]
    assert listed == [first.id, second.id]  # the teacher owns a course

    # After the admin looked: one listed person is blocked, and the skipped one is not any more.
    add(engine, TrainingJob(job_id="late", user_id=second.id, status="queued"))
    with Session(engine) as db:
        db.get(Course, lab[0]).owner_id = users["admin"].id
        db.commit()

    # The page sends only the listed people, so the same number cannot mean somebody else.
    assert client.post(BULK, json={"user_ids": listed, "expected": len(listed)}).status_code == 409
    for user in (first, second, users["teacher"]):
        assert exists(engine, User, user.id)


@pytest.mark.parametrize("body", [
    {"user_ids": [], "dry_run": True},
    {"user_ids": [1, 1], "dry_run": True},
    {"user_ids": list(range(1, 502)), "dry_run": True},
    {"user_ids": [1], "dry_run": False},
    {"user_ids": [1], "expected": "1"},
    {"user_ids": [1], "dry_run": True, "extra": 1},
])
def test_bulk_delete_bad_requests_are_422(env, body):  # noqa: F811
    _, _, login = env
    assert login("admin").post(BULK, json=body).status_code == 422


def test_only_an_admin_may_delete_in_bulk(env):  # noqa: F811
    engine, users, login = env
    victim = add_user(engine, "t-victim", "victim@example.com")
    for key in ("learner", "teacher"):
        client = login(key)
        for body in ({"dry_run": True}, {"expected": 1}):
            assert client.post(BULK, json={"user_ids": [victim.id], **body}).status_code == 403
    client.cookies.clear()
    assert client.post(BULK, json={"user_ids": [victim.id], "expected": 1}).status_code == 401
    assert exists(engine, User, victim.id)
