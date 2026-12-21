"""Q287/Q288: sign in by account name, for a site without a domain. Only admin has a password."""
import dataclasses

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from server.config import settings
from server.database import Base, get_db
from server.main import app
from server.models import AuditLog, User
from server.name_login import MAX_FAILURES, OWNED_COOKIE, failure_limit
from server.routers import auth as auth_router
from server.set_password import set_password

URL = "/api/auth/name/login"
PASSWORD = "correct horse"


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    failure_limit.clear()
    yield engine
    app.dependency_overrides.clear()
    failure_limit.clear()


@pytest.fixture
def on(engine, monkeypatch):
    monkeypatch.setattr(auth_router, "settings", dataclasses.replace(
        settings, name_login=True, google_login=False, admin_emails=frozenset({"boss@viper.local"})))
    return engine


def browser() -> TestClient:
    """Each one has its own cookies, like a separate browser."""
    return TestClient(app)


def add_admin(engine):
    with Session(engine) as db:
        set_password(db, "admin", PASSWORD)
        db.commit()


def test_off_by_default(engine):
    client = browser()
    assert client.get("/api/auth/providers").json() == {"google": True, "name": False}
    assert client.post(URL, json={"name": "Somchai"}).status_code == 404


def test_a_new_name_enters_without_a_password_as_an_ordinary_user(on):
    client = browser()
    assert client.get("/api/auth/providers").json() == {"google": False, "name": True}
    assert client.post(URL, json={"name": "  สมชาย   ใจดี "}).json() == {"status": "ok"}
    me = client.get("/api/auth/me").json()
    assert (me["display_name"], me["role"], me["can_teach"], me["status"]) == ("สมชาย ใจดี", "user", False, "active")
    assert "password" not in str(me)


@pytest.mark.parametrize("same", ["Somchai", "somchai", " SOMCHAI ", "Ｓomchai"])
def test_a_used_name_is_refused_in_another_browser(on, same):
    browser().post(URL, json={"name": "Somchai"})
    other = browser()
    response = other.post(URL, json={"name": same})
    assert response.status_code == 409
    assert response.json()["detail"].startswith("ชื่อนี้มีคนใช้แล้ว")
    assert other.get("/api/auth/me").status_code == 401
    with Session(on) as db:
        assert len(db.scalars(select(User)).all()) == 1


def test_the_same_browser_comes_back_to_its_account_after_signing_out(on):
    client = browser()
    client.post(URL, json={"name": "Somchai"})
    first = client.get("/api/auth/me").json()["id"]
    client.post("/api/auth/logout")
    client.post(URL, json={"name": "Malee"})  # a shared computer: the first name is still remembered
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401
    assert client.post(URL, json={"name": "somchai"}).status_code == 200
    assert client.get("/api/auth/me").json()["id"] == first
    with Session(on) as db:
        assert db.scalars(select(AuditLog.action).order_by(AuditLog.id)).all() == [
            "auth.register", "auth.logout", "auth.register", "auth.logout", "auth.login"]


def test_a_made_up_browser_cookie_does_not_open_an_account(on):
    browser().post(URL, json={"name": "Somchai"})
    other = browser()
    other.cookies.set(OWNED_COOKIE, "WzFd.aaaaaa.bbbbbbbbbbbbbbbbbbbbbbbbbbb", path="/api/auth")
    assert other.post(URL, json={"name": "Somchai"}).status_code == 409


def test_names_of_google_accounts_and_admin_addresses_are_taken(on):
    with Session(on) as db:
        db.add(User(provider_subject="g-1", email="t@example.com", display_name="Teacher One"))
        db.commit()
    assert browser().post(URL, json={"name": "teacher one"}).status_code == 409
    assert browser().post(URL, json={"name": "boss"}).status_code == 409


@pytest.mark.parametrize("extra", [{"role": "admin"}, {"can_teach": True}, {"provider": "google"}])
def test_a_new_name_cannot_ask_for_rights(on, extra):
    assert browser().post(URL, json={"name": "Somchai", **extra}).status_code == 422
    with Session(on) as db:
        assert db.scalar(select(User)) is None


@pytest.mark.parametrize("name", ["", "   ", "x" * 61, "adm\u200bin", "a\nb"])
def test_names_that_cannot_be_used(on, name):
    assert browser().post(URL, json={"name": name}).status_code == 422


@pytest.mark.parametrize("name", ["admin", "Admin", " ADMIN "])
def test_admin_needs_the_password(on, name):
    assert browser().post(URL, json={"name": name}).status_code == 409  # not created yet: nobody can claim it
    add_admin(on)
    client = browser()
    assert client.post(URL, json={"name": name}).json() == {"status": "password_required"}
    assert client.get("/api/auth/me").status_code == 401
    assert client.post(URL, json={"name": name, "password": "wrong"}).status_code == 401
    assert client.get("/api/auth/me").status_code == 401
    assert client.post(URL, json={"name": name, "password": PASSWORD}).json() == {"status": "ok"}
    assert client.get("/api/auth/me").json()["role"] == "admin"
    client.post("/api/auth/logout")
    assert client.post(URL, json={"name": name}).json() == {"status": "password_required"}


def test_too_many_wrong_passwords_stop_the_account(on):
    add_admin(on)
    client = browser()
    wrong = {"name": "admin", "password": "wrong"}
    assert [client.post(URL, json=wrong).status_code for _ in range(MAX_FAILURES)] == [401] * MAX_FAILURES
    assert client.post(URL, json={"name": "admin", "password": PASSWORD}).status_code == 429
    assert client.post(URL, json={"name": "Somchai"}).status_code == 200


def test_an_account_made_admin_needs_a_password_first(on):
    client = browser()
    client.post(URL, json={"name": "Somchai"})
    with Session(on) as db:
        db.scalar(select(User)).role = "admin"
        db.commit()
    client.post("/api/auth/logout")
    assert client.post(URL, json={"name": "Somchai"}).status_code == 403
    with Session(on) as db:
        assert set_password(db, "Somchai", PASSWORD)[1] is False
        db.commit()
    other = browser()
    assert other.post(URL, json={"name": "Somchai", "password": PASSWORD}).status_code == 200


def test_set_password_creates_only_admin(on):
    with Session(on) as db:
        user, created = set_password(db, "admin", PASSWORD)
        assert (created, user.role, user.email) == (True, "admin", "admin@viper.local")
        assert PASSWORD not in user.password_hash
        old = user.password_hash
        assert set_password(db, "admin", PASSWORD)[1] is False and user.password_hash != old
        for name, password in (("nobody", PASSWORD), ("admin", "short")):
            with pytest.raises(ValueError):
                set_password(db, name, password)
