"""B1: one order for several accounts, POST /api/admin/users/bulk."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import os

os.environ["AUTO_CREATE_TABLES"] = "false"

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from server.auth import utc_now
from server.database import Base
from server.main import app
from server.models import AuditLog, User
from server.routers import admin as admin_router
from test_admin_users import add_user, authenticate, make_client, make_engine

URL = "/api/admin/users/bulk"


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(admin_router, "settings", replace(
        admin_router.settings, admin_emails=frozenset({"boss@example.com"})))
    engine = make_engine()
    Base.metadata.create_all(engine)
    ids = {
        name: add_user(engine, f"{name}-subject", f"{name}@example.com", role=role).id
        for name, role in (("me", "admin"), ("boss", "admin"), ("other", "admin"),
                           ("ann", "user"), ("bob", "user"), ("system", "user"))
    }
    with Session(engine) as db:
        db.get(User, ids["system"]).provider = "system"
        db.commit()
    with make_client(engine) as client:
        authenticate(client, ids["me"])
        yield client, engine, ids
    app.dependency_overrides.clear()


def later(hours=24):
    return (utc_now() + timedelta(hours=hours)).isoformat()


def state(engine):
    with Session(engine) as db:
        return {
            user.id: (user.role, user.status, user.banned_until, user.can_teach)
            for user in db.scalars(select(User))
        }


def logs(engine):
    with Session(engine) as db:
        return [
            (log.action, int(log.target_id), log.details, log.actor_id)
            for log in db.scalars(select(AuditLog).order_by(AuditLog.id))
        ]


def reasons(response):
    return {item["id"]: item["reason"] for item in response.json()["skipped"]}


def updated(response):
    return [item["id"] for item in response.json()["updated"]]


def test_ban_changes_everyone_allowed_and_lists_the_rest(env):
    client, engine, ids = env
    until = later()
    response = client.post(URL, json={"user_ids": [*ids.values(), 9999], "status": "banned", "banned_until": until})

    assert response.status_code == 200
    assert updated(response) == [ids["other"], ids["ann"], ids["bob"]]
    assert reasons(response) == {
        ids["me"]: "บัญชีของคุณเอง",
        ids["boss"]: "ผู้ดูแลหลักแบนไม่ได้",
        ids["system"]: "บัญชีระบบแก้ไขไม่ได้",
        9999: "ไม่มีบัญชีนี้แล้ว",
    }
    assert {item["status"] for item in response.json()["updated"]} == {"banned"}
    now = state(engine)
    assert [now[ids[name]][1] for name in ("me", "boss", "system", "ann")] == ["active", "active", "active", "banned"]
    assert [(action, target) for action, target, _, _ in logs(engine)] == [
        ("ban.apply", ids["other"]), ("ban.apply", ids["ann"]), ("ban.apply", ids["bob"])]
    assert all(actor == ids["me"] for *_, actor in logs(engine))
    assert logs(engine)[1][2]["status"] == {"from": "active", "to": "banned"}


def test_new_ban_changes_the_end_time_and_lift_skips_who_is_not_banned(env):
    client, engine, ids = env
    client.post(URL, json={"user_ids": [ids["ann"]], "status": "banned", "banned_until": later(1)})
    until = utc_now() + timedelta(days=7)
    again = client.post(URL, json={"user_ids": [ids["ann"]], "status": "banned", "banned_until": until.isoformat()})
    saved = datetime.fromisoformat(again.json()["updated"][0]["banned_until"]).replace(tzinfo=timezone.utc)
    assert saved == until

    lifted = client.post(URL, json={"user_ids": [ids["ann"], ids["bob"]], "status": "active"})
    assert updated(lifted) == [ids["ann"]]
    assert reasons(lifted) == {ids["bob"]: "ไม่ได้ถูกแบนอยู่"}
    assert state(engine)[ids["ann"]][1:3] == ("active", None)
    assert [action for action, *_ in logs(engine)] == ["ban.apply", "ban.apply", "ban.remove"]


def test_teaching_right_on_and_off(env):
    client, engine, ids = env
    people = [ids[name] for name in ("me", "boss", "other", "ann", "bob", "system")]
    on = client.post(URL, json={"user_ids": people, "can_teach": True})
    assert updated(on) == [ids["ann"], ids["bob"]]
    assert reasons(on) == {
        ids["me"]: "บัญชีของคุณเอง",
        ids["boss"]: "ผู้ดูแลสอนได้เสมอ",
        ids["other"]: "ผู้ดูแลสอนได้เสมอ",
        ids["system"]: "บัญชีระบบแก้ไขไม่ได้",
    }
    again = client.post(URL, json={"user_ids": [ids["ann"]], "can_teach": True})
    assert reasons(again) == {ids["ann"]: "มีสิทธิ์ผู้สอนอยู่แล้ว"}

    off = client.post(URL, json={"user_ids": [ids["ann"]], "can_teach": False})
    assert updated(off) == [ids["ann"]]
    assert [state(engine)[ids[name]][3] for name in ("ann", "bob")] == [False, True]
    assert [(action, target) for action, target, *_ in logs(engine)] == [
        ("permission.can_teach_update", ids["ann"]),
        ("permission.can_teach_update", ids["bob"]),
        ("permission.can_teach_update", ids["ann"]),
    ]


def test_role_change_both_ways(env):
    client, engine, ids = env
    promoted = client.post(URL, json={"user_ids": [ids["ann"], ids["other"]], "role": "admin"})
    assert updated(promoted) == [ids["ann"]]
    assert reasons(promoted) == {ids["other"]: "เป็นผู้ดูแลอยู่แล้ว"}

    demoted = client.post(URL, json={"user_ids": [ids[n] for n in ("me", "boss", "ann", "bob")], "role": "user"})
    assert updated(demoted) == [ids["ann"]]
    assert reasons(demoted) == {
        ids["me"]: "บัญชีของคุณเอง",
        ids["boss"]: "ผู้ดูแลหลักลดสิทธิ์ไม่ได้",
        ids["bob"]: "เป็นผู้ใช้อยู่แล้ว",
    }
    assert [(action, details["role"]["to"]) for action, _, details, _ in logs(engine)] == [
        ("permission.role_update", "admin"), ("permission.role_update", "user")]


def test_dry_run_answers_the_same_and_writes_nothing(env):
    client, engine, ids = env
    order = {"user_ids": [ids["ann"], ids["boss"]], "status": "banned", "banned_until": later()}
    before = state(engine)
    preview = client.post(URL, json={**order, "dry_run": True})
    assert preview.status_code == 200
    assert state(engine) == before and logs(engine) == []

    real = client.post(URL, json=order)
    assert preview.json()["skipped"] == real.json()["skipped"]
    assert updated(preview) == updated(real) == [ids["ann"]]
    assert preview.json()["updated"][0]["status"] == "banned"


@pytest.mark.parametrize("order", [
    {},
    {"can_teach": True, "role": "admin"},
    {"can_teach": None},
    {"role": "owner"},
    {"can_teach": "yes"},
    {"status": "banned"},
    {"status": "banned", "banned_until": "2030-01-01T00:00:00"},
    {"status": "banned", "banned_until": "2000-01-01T00:00:00+00:00"},
    {"status": "active", "banned_until": "2030-01-01T00:00:00+00:00"},
    {"can_teach": True, "extra": 1},
])
def test_invalid_order_is_422(env, order):
    client, engine, ids = env
    before = state(engine)
    # "system" alone: a bad order is refused even when nobody could be changed anyway
    for user_id in (ids["ann"], ids["system"]):
        assert client.post(URL, json={"user_ids": [user_id], **order}).status_code == 422
    assert state(engine) == before and logs(engine) == []


@pytest.mark.parametrize("user_ids", [[], [1, 1], list(range(1, 502)), "1"])
def test_invalid_user_ids_is_422(env, user_ids):
    client, _, _ = env
    assert client.post(URL, json={"user_ids": user_ids, "can_teach": True}).status_code == 422


def test_an_unexpected_error_changes_nobody(env, monkeypatch):
    client, engine, ids = env
    real = admin_router._apply_access
    seen = []

    def fail_on_second(db, target, *args):
        seen.append(target.id)
        real(db, target, *args)
        if len(seen) == 2:
            db.flush()  # both changes reached the database before the failure
            raise RuntimeError("boom")

    monkeypatch.setattr(admin_router, "_apply_access", fail_on_second)
    before = state(engine)
    with pytest.raises(RuntimeError):
        client.post(URL, json={"user_ids": [ids["ann"], ids["bob"]], "can_teach": True})
    assert state(engine) == before and logs(engine) == []


def test_only_an_admin_may_use_it(env):
    client, engine, ids = env
    with Session(engine) as db:
        db.get(User, ids["bob"]).can_teach = True
        db.commit()
    before = state(engine)
    order = {"user_ids": [ids["ann"]], "can_teach": True}
    client.cookies.clear()
    assert client.post(URL, json=order).status_code == 401
    for name in ("ann", "bob"):  # a learner, then a teacher
        authenticate(client, ids[name])
        for dry_run in (False, True):
            assert client.post(URL, json={**order, "dry_run": dry_run}).status_code == 403
    assert state(engine) == before and logs(engine) == []


def ban(engine, user_id, until):
    with Session(engine) as db:
        user = db.get(User, user_id)
        user.status, user.banned_until = "banned", until
        db.commit()


def test_a_passed_ban_is_ended_once_when_the_list_is_loaded(env):
    client, engine, ids = env
    ban(engine, ids["ann"], utc_now() - timedelta(minutes=1))
    ban(engine, ids["bob"], utc_now() + timedelta(hours=1))
    ban(engine, ids["other"], None)

    listed = {user["id"]: (user["status"], user["banned_until"] is None) for user in client.get("/api/admin/users").json()}

    assert listed[ids["ann"]] == ("active", True)
    assert (listed[ids["bob"]], listed[ids["other"]]) == (("banned", False), ("banned", True))
    now = state(engine)
    assert now[ids["ann"]][1:3] == ("active", None)
    assert [now[ids[name]][1] for name in ("bob", "other")] == ["banned", "banned"]
    assert logs(engine) == [("ban.expire", ids["ann"], {}, ids["ann"])]  # nobody else is named as lifting it

    writes = []

    def capture(conn, cursor, statement, *args):
        if statement.split(None, 1)[0].upper() in {"INSERT", "UPDATE", "DELETE"}:
            writes.append(statement)

    event.listen(engine, "before_cursor_execute", capture)
    client.get("/api/admin/users")
    event.remove(engine, "before_cursor_execute", capture)
    assert writes == [] and len(logs(engine)) == 1


def test_lifting_skips_someone_whose_ban_has_passed_even_in_a_dry_run(env):
    client, engine, ids = env
    ban(engine, ids["ann"], utc_now() - timedelta(minutes=1))
    order = {"user_ids": [ids["ann"]], "status": "active"}

    preview = client.post(URL, json={**order, "dry_run": True})

    assert reasons(preview) == {ids["ann"]: "ไม่ได้ถูกแบนอยู่"}
    # ending an old ban is not part of the order, so the dry_run rollback does not undo it
    assert state(engine)[ids["ann"]][1:3] == ("active", None)
    assert reasons(client.post(URL, json=order)) == {ids["ann"]: "ไม่ได้ถูกแบนอยู่"}
    assert [action for action, *_ in logs(engine)] == ["ban.expire"]


def test_a_passed_ban_the_sweep_could_not_take_is_still_not_lifted(env, monkeypatch):
    client, engine, ids = env
    # as on PostgreSQL when another request holds the row and the sweep skips it
    monkeypatch.setattr(admin_router, "end_passed_bans", lambda db, request: None)
    ban(engine, ids["ann"], utc_now() - timedelta(minutes=1))

    lifted = client.post(URL, json={"user_ids": [ids["ann"]], "status": "active"})

    assert reasons(lifted) == {ids["ann"]: "ไม่ได้ถูกแบนอยู่"} and logs(engine) == []
