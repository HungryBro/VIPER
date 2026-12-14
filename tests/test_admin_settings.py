"""Admin settings (todo T11). What the grading queue does with them is in test_submissions.py."""
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.database import Base, get_db
from server.main import app
from server.models import AuditLog, PlatformSetting, User

from test_admin_users import add_user, authenticate, make_client, make_engine

DEFAULTS = {"trash_retention_days": 30, "grading_timeout_minutes": 5, "grading_concurrency": 4}
URL = "/api/admin/settings"


@pytest.fixture
def site():
    engine = make_engine()
    Base.metadata.create_all(engine)
    client = make_client(engine)
    admin = add_user(engine, "s-admin", "admin@example.com", "admin")
    authenticate(client, admin.id)
    yield engine, client, admin
    client.close()
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()


def audits(engine) -> list:
    with Session(engine) as db:
        return [(a.actor_id, a.details) for a in db.scalars(
            select(AuditLog).where(AuditLog.action == "settings.update").order_by(AuditLog.id)
        )]


def test_defaults_without_a_row_then_a_change_is_kept_and_audited(site):
    engine, client, admin = site
    assert client.get(URL).json() == DEFAULTS

    changed = client.patch(URL, json={"grading_timeout_minutes": 12, "grading_concurrency": 4})
    assert changed.status_code == 200
    assert changed.json() == {**DEFAULTS, "grading_timeout_minutes": 12} == client.get(URL).json()
    client.patch(URL, json={"grading_timeout_minutes": 1, "trash_retention_days": 7})
    client.patch(URL, json={"grading_timeout_minutes": 1})  # nothing changes: nothing to record

    assert audits(engine) == [
        (admin.id, {"grading_timeout_minutes": {"from": 5, "to": 12}}),
        (admin.id, {"grading_timeout_minutes": {"from": 12, "to": 1}, "trash_retention_days": {"from": 30, "to": 7}}),
    ]


@pytest.mark.parametrize("payload", [
    {"trash_retention_days": 6}, {"trash_retention_days": 31},
    {"grading_timeout_minutes": 0}, {"grading_timeout_minutes": 31},
    {"grading_concurrency": 0}, {"grading_concurrency": 9},
    {"grading_concurrency": 2.5}, {"grading_concurrency": "2"}, {"grading_concurrency": True},
    {"grading_concurrency": None}, {"other": 1},
    {"grading_timeout_minutes": 10, "grading_concurrency": 9},
])
def test_a_value_out_of_range_is_422_and_changes_nothing(site, payload):
    engine, client, _ = site
    assert client.patch(URL, json=payload).status_code == 422
    assert client.get(URL).json() == DEFAULTS
    assert audits(engine) == []


@pytest.mark.parametrize("can_teach", [False, True])
def test_only_an_admin_may_read_or_change(site, can_teach):
    engine, client, _ = site
    other = add_user(engine, "s-other", "other@example.com")
    with Session(engine) as db:
        db.get(User, other.id).can_teach = can_teach
        db.commit()
    authenticate(client, other.id)

    assert client.get(URL).status_code == 403
    assert client.patch(URL, json={"grading_concurrency": 8}).status_code == 403
    with Session(engine) as db:
        assert db.scalar(select(PlatformSetting)) is None
    assert audits(engine) == []
