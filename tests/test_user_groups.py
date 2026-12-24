"""B3: user groups (Q303, Q306). Only admins ever see or change them."""
from dataclasses import replace
from datetime import timedelta
import os
import re

os.environ["AUTO_CREATE_TABLES"] = "false"

from fastapi.routing import APIRoute
import pytest
from sqlalchemy import event, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from server.auth import utc_now
from server.main import app
from server.models import AuditLog, Comment, Enrollment, User, UserGroup
from server.routers import admin as admin_router
from test_templates_api import add_user
from test_trash import add, env, make_asset, make_course, make_lab, make_lesson, make_submission  # noqa: F401
from test_user_delete import template

GROUPS = "/api/admin/groups"
BULK = "/api/admin/users/bulk"


@pytest.fixture
def world(env, monkeypatch):  # noqa: F811
    """env plus a main admin, another admin and the system account, signed in as `admin`."""
    engine, users, login = env
    monkeypatch.setattr(admin_router, "settings", replace(
        admin_router.settings, admin_emails=frozenset({"boss@example.com"})))
    for key, role in (("boss", "admin"), ("other", "admin"), ("system", "user")):
        users[key] = add_user(engine, f"t-{key}", f"{key}@example.com", role=role)
    with Session(engine) as db:
        db.get(User, users["system"].id).provider = "system"
        db.commit()
    ids = {key: user.id for key, user in users.items()}
    return engine, ids, login


def new_group(client, name) -> int:
    response = client.post(GROUPS, json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def move(client, user_ids, group_id, **extra):
    return client.post(BULK, json={"user_ids": user_ids, "group_id": group_id, **extra})


def groups_of(engine) -> dict[int, int | None]:
    with Session(engine) as db:
        return dict(db.execute(select(User.id, User.group_id)).tuples().all())


def listing(client) -> list[tuple[str, int]]:
    return [(group["name"], group["members"]) for group in client.get(GROUPS).json()]


def logs(engine, prefix=("group.", "user.group_update")) -> list[tuple[str, str, int, dict]]:
    with Session(engine) as db:
        return [
            (log.action, log.target_type, int(log.target_id), log.details)
            for log in db.scalars(select(AuditLog).order_by(AuditLog.id))
            if log.action.startswith(prefix)
        ]


def test_create_list_and_rename(world):
    engine, ids, login = world
    client = login("admin")
    assert client.get(GROUPS).json() == []

    second = client.post(GROUPS, json={"name": "  นักศึกษาปี   69 "})
    assert second.status_code == 201
    assert second.json() == {"id": second.json()["id"], "name": "นักศึกษาปี 69", "members": 0}
    first = new_group(client, "นักศึกษาปี 68")
    assert listing(client) == [("นักศึกษาปี 68", 0), ("นักศึกษาปี 69", 0)]

    renamed = client.patch(f"{GROUPS}/{first}", json={"name": "รุ่น 68"})
    assert renamed.status_code == 200 and renamed.json() == {"id": first, "name": "รุ่น 68", "members": 0}
    assert client.patch(f"{GROUPS}/{first}", json={"name": " รุ่น  68"}).status_code == 200  # the same name
    assert logs(engine) == [
        ("group.create", "user_group", second.json()["id"], {"name": "นักศึกษาปี 69"}),
        ("group.create", "user_group", first, {"name": "นักศึกษาปี 68"}),
        ("group.rename", "user_group", first, {"name": {"from": "นักศึกษาปี 68", "to": "รุ่น 68"}}),
    ]


@pytest.mark.parametrize("taken, again", [
    ("ปี 68", " ปี  68 "),
    ("Year A", "year a"),
    ("Year A", "Ｙｅａｒ　Ａ"),
])
def test_a_name_already_used_is_409(world, taken, again):
    engine, _, login = world
    client = login("admin")
    new_group(client, taken)
    other = new_group(client, "อื่น")

    for response in (client.post(GROUPS, json={"name": again}),
                     client.patch(f"{GROUPS}/{other}", json={"name": again})):
        assert (response.status_code, response.json()["detail"]) == (409, "มีกลุ่มชื่อนี้อยู่แล้ว")
    assert sorted(name for name, _ in listing(client)) == sorted([taken, "อื่น"])
    assert [row[0] for row in logs(engine)] == ["group.create", "group.create"]


@pytest.mark.parametrize("body", [
    {}, {"name": ""}, {"name": "   "}, {"name": None}, {"name": 68}, {"name": "ก" * 81},
    {"name": "a\u200bb"},
    {"name": "\ufdfa" * 80},  # 80 characters that NFKC turns into a key too long for its column
    {"name": "A", "id": 9},
])
def test_an_unusable_name_is_422(world, body):
    engine, _, login = world
    client = login("admin")
    kept = new_group(client, "คงไว้")
    assert client.post(GROUPS, json=body).status_code == 422
    assert client.patch(f"{GROUPS}/{kept}", json=body).status_code == 422
    assert listing(client) == [("คงไว้", 0)]


def test_a_name_of_80_characters_after_trimming_is_accepted(world):
    client = world[2]("admin")
    assert new_group(client, "  " + "ก" * 80 + "  ")


def test_a_missing_group_is_404(world):
    engine, _, login = world
    client = login("admin")
    assert client.patch(f"{GROUPS}/999", json={"name": "ใหม่"}).status_code == 404
    assert client.delete(f"{GROUPS}/999").status_code == 404
    assert logs(engine) == []


def test_moving_new_changed_and_removed(world):
    engine, ids, login = world
    client = login("admin")
    a, b = new_group(client, "A"), new_group(client, "B")

    first = move(client, [ids["learner"], ids["teacher"]], a)
    assert first.status_code == 200
    assert [(user["id"], user["group_id"]) for user in first.json()["updated"]] == sorted(
        [(ids["learner"], a), (ids["teacher"], a)])
    assert first.json()["skipped"] == [] and first.json()["leaving"] == {}
    assert listing(client) == [("A", 2), ("B", 0)]

    changed = move(client, [ids["learner"]], b)
    assert changed.json()["leaving"] == {str(ids["learner"]): "A"}
    assert listing(client) == [("A", 1), ("B", 1)]

    removed = move(client, [ids["learner"]], None)
    assert removed.json()["updated"][0]["group_id"] is None
    assert removed.json()["leaving"] == {str(ids["learner"]): "B"}
    assert listing(client) == [("A", 1), ("B", 0)]
    assert {user["id"]: user["group_id"] for user in client.get("/api/admin/users").json()}[ids["teacher"]] == a

    moved = [row for row in logs(engine) if row[0] == "user.group_update" and row[2] == ids["learner"]]
    assert moved == [
        ("user.group_update", "user", ids["learner"], {"group": {"from": None, "to": "A"}}),
        ("user.group_update", "user", ids["learner"], {"group": {"from": "A", "to": "B"}}),
        ("user.group_update", "user", ids["learner"], {"group": {"from": "B", "to": None}}),
    ]


def test_moving_skips_only_the_system_account_a_gone_id_and_who_is_already_there(world):
    engine, ids, login = world
    client = login("admin")
    a = new_group(client, "A")
    move(client, [ids["learner"]], a)
    before = len(logs(engine))

    response = move(client, [*ids.values(), 9999], a)

    assert response.status_code == 200
    assert {item["id"]: item["reason"] for item in response.json()["skipped"]} == {
        ids["system"]: "บัญชีระบบแก้ไขไม่ได้",
        ids["learner"]: "อยู่กลุ่มนี้อยู่แล้ว",
        9999: "ไม่มีบัญชีนี้แล้ว",
    }
    # the admin's own account, the main admin and another admin are moved like anyone else
    expected = sorted(ids[key] for key in ("admin", "boss", "other", "teacher"))
    assert [user["id"] for user in response.json()["updated"]] == expected
    assert [row[2] for row in logs(engine)[before:]] == expected
    assert groups_of(engine)[ids["system"]] is None

    nobody = move(client, [ids["system"]], None)
    assert nobody.json()["skipped"][0]["reason"] == "บัญชีระบบแก้ไขไม่ได้"
    out = move(client, [ids["boss"]], None)
    again = move(client, [ids["boss"]], None)
    assert [user["id"] for user in out.json()["updated"]] == [ids["boss"]]
    assert again.json()["skipped"][0]["reason"] == "ไม่มีกลุ่มอยู่แล้ว" and again.json()["updated"] == []


def test_a_dry_run_move_answers_the_same_and_writes_nothing(world):
    engine, ids, login = world
    client = login("admin")
    a, b = new_group(client, "A"), new_group(client, "B")
    move(client, [ids["learner"]], a)
    before = groups_of(engine), logs(engine)

    order = [ids["admin"], ids["learner"], ids["teacher"], ids["system"]]
    preview = move(client, order, b, dry_run=True)

    assert preview.status_code == 200
    assert (groups_of(engine), logs(engine)) == before
    assert preview.json()["leaving"] == {str(ids["learner"]): "A"}
    real = move(client, order, b).json()
    for key in ("skipped", "leaving"):
        assert preview.json()[key] == real[key]
    assert [user["id"] for user in preview.json()["updated"]] == [user["id"] for user in real["updated"]]


def test_a_group_that_is_gone_is_409_and_nobody_moves(world):
    engine, ids, login = world
    client = login("admin")
    a, gone = new_group(client, "A"), new_group(client, "B")
    move(client, [ids["learner"]], a)
    assert client.delete(f"{GROUPS}/{gone}").status_code == 204
    before = groups_of(engine), logs(engine)

    for dry_run in (True, False):
        response = move(client, [ids["learner"], ids["teacher"]], gone, dry_run=dry_run)
        assert (response.status_code, response.json()["detail"]) == (409, "กลุ่มนี้ถูกลบไปแล้ว จึงยังไม่ได้ย้ายใคร")
    assert (groups_of(engine), logs(engine)) == before


def test_an_unexpected_error_part_way_moves_nobody(world, monkeypatch):
    engine, ids, login = world
    client = login("admin")
    a = new_group(client, "A")
    real = admin_router._add_admin_audit
    seen = []

    def fail_on_second(db, **kwargs):
        seen.append(kwargs["target_id"])
        real(db, **kwargs)
        if len(seen) == 2:
            db.flush()  # both changes reached the database before the failure
            raise RuntimeError("boom")

    monkeypatch.setattr(admin_router, "_add_admin_audit", fail_on_second)
    with pytest.raises(RuntimeError):
        move(client, [ids["learner"], ids["teacher"]], a)
    assert set(groups_of(engine).values()) == {None}
    assert logs(engine, "user.group_update") == []


@pytest.mark.parametrize("extra", [
    {"can_teach": True}, {"role": "admin"}, {"status": "active"},
])
def test_a_group_together_with_another_order_is_422(world, extra):
    engine, ids, login = world
    client = login("admin")
    a = new_group(client, "A")
    for group_id in (a, None):
        assert move(client, [ids["learner"]], group_id, **extra).status_code == 422
    assert set(groups_of(engine).values()) == {None}


@pytest.mark.parametrize("group_id", ["1", True, 1.5])
def test_a_group_id_that_is_not_a_number_is_422(world, group_id):
    _, ids, login = world
    client = login("admin")
    new_group(client, "A")
    assert move(client, [ids["learner"]], group_id).status_code == 422


def test_patch_cannot_move_one_person(world):
    engine, ids, login = world
    client = login("admin")
    a = new_group(client, "A")
    for group_id in (a, None):
        assert client.patch(f"/api/admin/users/{ids['learner']}", json={"group_id": group_id}).status_code == 422
    assert groups_of(engine)[ids["learner"]] is None


def test_deleting_a_group_deletes_no_account(world):
    engine, ids, login = world
    client = login("admin")
    a, b = new_group(client, "A"), new_group(client, "B")
    move(client, [ids["learner"], ids["teacher"], ids["admin"]], a)
    move(client, [ids["boss"]], b)

    assert client.delete(f"{GROUPS}/{a}").status_code == 204

    assert listing(client) == [("B", 1)]
    assert groups_of(engine) == {user_id: b if user_id == ids["boss"] else None for user_id in ids.values()}
    assert logs(engine, "group.delete") == [("group.delete", "user_group", a, {"name": "A", "members": 3})]
    with Session(engine) as db:
        assert db.get(UserGroup, a) is None
    assert client.delete(f"{GROUPS}/{b}").status_code == 204
    assert client.get(GROUPS).json() == []


def test_deleting_accounts_that_are_in_a_group(world):
    engine, ids, login = world
    client = login("admin")
    a = new_group(client, "A")
    move(client, [ids["learner"], ids["other"]], a)

    assert client.delete(f"/api/admin/users/{ids['learner']}").status_code == 204
    assert listing(client) == [("A", 1)]
    gone = client.post("/api/admin/users/bulk-delete", json={"user_ids": [ids["other"]], "expected": 1})
    assert gone.status_code == 200
    assert listing(client) == [("A", 0)]


def user_locks(send) -> list[str]:
    """The row lock PostgreSQL would take for each locking SELECT of users in one request.

    SQLite ignores row locks, so the statements are compiled for PostgreSQL.
    """
    seen = []

    def capture(state):
        if state.is_select:
            sql = str(state.statement.compile(dialect=postgresql.dialect()))
            lock = re.search(r"FROM users\b.*\b(FOR [A-Z ]+?)\s*$", sql, re.DOTALL)
            if lock:
                seen.append(lock[1])

    event.listen(Session, "do_orm_execute", capture)
    try:
        assert send().status_code < 300
    finally:
        event.remove(Session, "do_orm_execute", capture)
    return seen


def test_changes_leave_the_audit_key_share_free_and_only_deletion_takes_the_full_lock(world):
    _, ids, login = world
    client = login("admin")
    a = new_group(client, "A")
    everyone = list(ids.values())
    until = (utc_now() + timedelta(hours=1)).isoformat()

    for order in ({"can_teach": True}, {"role": "admin"}, {"status": "banned", "banned_until": until},
                  {"status": "active"}, {"group_id": a}, {"group_id": None}):
        # first the sweep of passed bans (it never waits), then the accounts of the order
        assert user_locks(lambda: client.post(BULK, json={"user_ids": everyone, **order})) == [
            "FOR NO KEY UPDATE SKIP LOCKED", "FOR NO KEY UPDATE"], order
    assert move(client, everyone, a).status_code == 200
    assert user_locks(lambda: client.delete(f"{GROUPS}/{a}")) == ["FOR NO KEY UPDATE"]

    deletion = {"user_ids": [ids["learner"]], "expected": 1}
    assert user_locks(lambda: client.post("/api/admin/users/bulk-delete", json=deletion)) == ["FOR UPDATE"]


def test_only_an_admin_may_see_or_change_groups(world):
    engine, ids, login = world
    client = login("admin")
    a = new_group(client, "A")
    move(client, [ids["boss"]], a)
    before = groups_of(engine), logs(engine), listing(client)

    def attempts(client):
        return [
            client.get(GROUPS),
            client.post(GROUPS, json={"name": "B"}),
            client.patch(f"{GROUPS}/{a}", json={"name": "C"}),
            client.delete(f"{GROUPS}/{a}"),
            move(client, [ids["learner"]], a),
            move(client, [ids["boss"]], None, dry_run=True),
        ]

    client.cookies.clear()
    assert [response.status_code for response in attempts(client)] == [401] * 6
    for who in ("learner", "teacher"):
        assert [response.status_code for response in attempts(login(who))] == [403] * 6
    assert (groups_of(engine), logs(engine), listing(login("admin"))) == before


def test_no_group_id_or_name_reaches_anyone_but_an_admin(world):
    # One answer is allowed to name a group (B5, Q307): the teaching side of the submissions
    # overview, for the teacher of the course. Everything else stays as in B3, for every role.
    engine, ids, login = world
    users = {key: type("U", (), {"id": user_id}) for key, user_id in ids.items()}
    course = make_course(engine, users, status="published")
    lesson = make_lesson(engine, course)
    lab = make_lab(engine, lesson)
    add(engine, Enrollment(course_id=course, user_id=ids["learner"]))
    submission = make_submission(engine, users, lesson, lab)
    asset, _ = make_asset(engine, lesson, content_type="image/png", size=4)
    shared = add(engine, template(users["teacher"], visibility="public"))
    add(engine, Comment(template_id=shared, author_id=ids["learner"], body="x"))

    client = login("admin")
    secret = new_group(client, "SECRET-GROUP-68")
    assert move(client, list(ids.values()), secret).status_code == 200
    # the check below can see a leak: the admin's own list does carry both
    assert '"group_id"' in client.get("/api/admin/users").text
    assert "SECRET-GROUP-68" in client.get(GROUPS).text

    values = {
        "course_id": course, "lesson_id": lesson, "submission_id": submission, "asset_id": asset,
        "template_id": shared, "user_id": ids["learner"], "job_id": "none",
    }
    paths = sorted(
        re.sub(r"\{(\w+)\}", lambda match: str(values[match[1]]), route.path)
        for route in app.routes
        if isinstance(route, APIRoute) and "GET" in route.methods
        # Google sign-in answers with redirects, and the health check opens the real database.
        and not route.path.startswith(("/api/auth/google", "/api/health"))
    )
    teaching = "/api/submissions?side=teaching"
    paths += ["/api/submissions?side=mine", teaching]
    for who in ("learner", "teacher", None):
        if who:
            login(who)
        else:
            client.cookies.clear()
        answered = set()
        for path in paths:
            response = client.get(path)
            if (who, path) == ("teacher", teaching):
                assert [row["group"] for row in response.json()["rows"]] == [{"id": secret, "name": "SECRET-GROUP-68"}]
                continue
            assert "SECRET-GROUP" not in response.text, (who, path)
            assert not re.search(r'"group(_id|s)?"\s*:', response.text), (who, path)
            if response.status_code == 200:
                answered.add(path)
        # The routes that describe a user really answered, so the loop above looked at them.
        if who:
            assert {"/api/auth/me", "/api/me/activity", f"/api/templates/{shared}/comments"} <= answered, who
        if who == "teacher":
            assert {f"/api/courses/{course}/enrollments", f"/api/submissions/{submission}",
                    f"/api/lessons/{lesson}/submissions"} <= answered


def test_a_demoted_admin_does_not_keep_group_names_in_their_own_activity(world):
    engine, ids, login = world
    client = login("admin")
    a = new_group(client, "SECRET-GROUP-68")
    move(client, [ids["learner"]], a)
    client.delete(f"{GROUPS}/{a}")
    assert client.patch(f"/api/admin/users/{ids['other']}", json={"role": "user"}).status_code == 200
    with Session(engine) as db:
        for log in db.scalars(select(AuditLog).where(AuditLog.action.like("%group%"))):
            log.actor_id = ids["other"]
        db.commit()

    mine = login("other").get("/api/me/activity")

    assert mine.status_code == 200 and "user.group_update" in mine.text
    assert "SECRET-GROUP" not in mine.text
