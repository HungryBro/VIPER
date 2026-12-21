"""Q287/Q288: sign up and sign in with an email and a password, for a site without a domain."""
import dataclasses

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from server import auth as auth_module
from server.auth import sync_google_user
from server.config import settings
from server.database import Base, get_db
from server.main import app
from server.models import AuditLog, User
from server.passwords import MAX_FAILURES, failure_limit, hash_password, verify_password
from server.routers import auth as auth_router
from server.set_password import set_password

SIGN_UP = {"email": " Learner@Example.com ", "password": "correct horse", "display_name": "ผู้เรียน"}
SIGN_IN = {"email": "learner@example.com", "password": "correct horse"}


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


def use_settings(monkeypatch, **changes):
    current = dataclasses.replace(settings, **changes)
    monkeypatch.setattr(auth_router, "settings", current)
    monkeypatch.setattr(auth_module, "settings", current)


@pytest.fixture
def client(engine, monkeypatch):
    use_settings(monkeypatch, password_login=True, google_login=False, admin_emails=frozenset({"boss@example.com"}))
    with TestClient(app) as client:
        yield client


def test_off_by_default(engine):
    assert settings.password_login is False
    with TestClient(app) as client:
        assert client.get("/api/auth/providers").json() == {"google": True, "password": False}
        assert client.post("/api/auth/password/register", json=SIGN_UP).status_code == 404
        assert client.post("/api/auth/password/login", json=SIGN_IN).status_code == 404


def test_sign_up_then_sign_in(client, engine):
    assert client.get("/api/auth/providers").json() == {"google": False, "password": True}
    assert client.post("/api/auth/password/register", json=SIGN_UP).status_code == 200
    me = client.get("/api/auth/me").json()
    assert (me["email"], me["role"], me["can_teach"], me["status"]) == ("learner@example.com", "user", False, "active")
    assert "password" not in str(me)

    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/password/login", json=SIGN_IN).status_code == 200
    assert client.get("/api/auth/me").json()["id"] == me["id"]
    with Session(engine) as db:
        assert db.scalars(select(AuditLog.action).order_by(AuditLog.id)).all() == ["auth.register", "auth.logout", "auth.login"]
        assert "correct horse" not in db.scalar(select(User.password_hash))


@pytest.mark.parametrize("extra", [{"role": "admin"}, {"can_teach": True}, {"provider": "google"}])
def test_sign_up_cannot_ask_for_rights(client, engine, extra):
    assert client.post("/api/auth/password/register", json={**SIGN_UP, **extra}).status_code == 422
    with Session(engine) as db:
        assert db.scalar(select(User)) is None


@pytest.mark.parametrize("change", [{"password": "short"}, {"email": "not-an-email"}, {"display_name": "  "}])
def test_sign_up_checks_the_values(client, change):
    assert client.post("/api/auth/password/register", json={**SIGN_UP, **change}).status_code == 422


def test_sign_up_refuses_an_admin_email_and_a_used_email(client, engine):
    assert client.post("/api/auth/password/register", json={**SIGN_UP, "email": "BOSS@example.com"}).status_code == 409
    with Session(engine) as db:
        db.add(User(provider_subject="g-1", email="learner@example.com", display_name="Google user"))
        db.commit()
    assert client.post("/api/auth/password/register", json=SIGN_UP).status_code == 409
    with Session(engine) as db:
        assert [u.password_hash for u in db.scalars(select(User))] == [None]


def test_wrong_password_unknown_email_and_google_account_look_the_same(client, engine):
    client.post("/api/auth/password/register", json=SIGN_UP)
    client.post("/api/auth/logout")
    with Session(engine) as db:
        db.add(User(provider_subject="g-1", email="google@example.com", display_name="Google user"))
        db.commit()
    answers = [
        client.post("/api/auth/password/login", json={"email": email, "password": "wrong"})
        for email in ("learner@example.com", "nobody@example.com", "google@example.com")
    ]
    assert {a.status_code for a in answers} == {401}
    assert len({a.text for a in answers}) == 1
    assert client.get("/api/auth/me").status_code == 401


def test_too_many_wrong_passwords_stop_that_email_only(client):
    client.post("/api/auth/password/register", json=SIGN_UP)
    client.post("/api/auth/password/register", json={**SIGN_UP, "email": "other@example.com"})
    client.post("/api/auth/logout")
    wrong = {**SIGN_IN, "password": "wrong"}
    codes = [client.post("/api/auth/password/login", json=wrong).status_code for _ in range(MAX_FAILURES)]
    assert codes == [401] * MAX_FAILURES
    assert client.post("/api/auth/password/login", json=SIGN_IN).status_code == 429
    assert client.post("/api/auth/password/login", json={**SIGN_IN, "email": "other@example.com"}).status_code == 200


def test_a_correct_password_clears_the_count(client):
    client.post("/api/auth/password/register", json=SIGN_UP)
    for _ in range(2):
        for _ in range(MAX_FAILURES - 1):
            client.post("/api/auth/password/login", json={**SIGN_IN, "password": "wrong"})
        assert client.post("/api/auth/password/login", json=SIGN_IN).status_code == 200


def test_google_takes_over_a_password_account_and_its_password(client, engine):
    client.post("/api/auth/password/register", json=SIGN_UP)
    with Session(engine) as db:
        before = db.scalar(select(User)).id
        user = sync_google_user(db, {"sub": "g-9", "email": "learner@example.com", "email_verified": True, "name": "N"})
        db.commit()
        assert (user.id, user.provider, user.provider_subject, user.password_hash) == (before, "google", "g-9", None)
    client.post("/api/auth/logout")
    assert client.post("/api/auth/password/login", json=SIGN_IN).status_code == 401


def test_set_password_creates_an_admin_and_resets_an_existing_account(client, engine):
    with Session(engine) as db:
        db.add(User(provider_subject="g-1", email="teacher@example.com", display_name="T", can_teach=True))
        db.add(User(provider="system", provider_subject="s", email="official@viper.local", display_name="O"))
        db.flush()
        admin, created = set_password(db, "Admin@viper.local", "admin password", admin=True)
        assert (created, admin.role, admin.email) == (True, "admin", "admin@viper.local")
        teacher, created = set_password(db, "teacher@example.com", "teacher password")
        assert (created, teacher.role, teacher.can_teach, teacher.provider) == (False, "user", True, "google")
        with pytest.raises(ValueError):
            set_password(db, "official@viper.local", "some password")
        db.commit()
    for email, password in (("admin@viper.local", "admin password"), ("teacher@example.com", "teacher password")):
        assert client.post("/api/auth/password/login", json={"email": email, "password": password}).status_code == 200


def test_hash_is_salted():
    first, second = hash_password("same password"), hash_password("same password")
    assert first != second
    assert verify_password("same password", first) and not verify_password("other", first)
    assert not verify_password("anything", None)
