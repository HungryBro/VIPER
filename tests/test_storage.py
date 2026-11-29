"""storage/: permanent files outside outputs/, the private cache, and template covers."""
import os
import re
import shutil
import sys
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from server import utils_io
from server.main import app
from server.models import Base, Template
from test_templates_api import add_user, authenticate, make_client, make_engine, png_bytes, workflow


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """A storage folder and a private cache folder of this test's own."""
    root = os.path.realpath(tmp_path / "storage")
    cache = os.path.join(utils_io.PRIVATE_CACHE_DIR, f"test-{uuid.uuid4().hex}")
    monkeypatch.setattr(utils_io, "STORAGE_DIR", root)
    monkeypatch.setattr(utils_io, "PRIVATE_CACHE_DIR", cache)
    yield root
    shutil.rmtree(cache, ignore_errors=True)


def test_tests_never_use_the_real_storage_folder():
    assert utils_io.STORAGE_DIR != os.path.realpath(os.path.join(utils_io.PROJECT_ROOT, "storage"))


def test_store_bytes_returns_a_relative_key(storage):
    key = utils_io.store_bytes("template_covers", b"abc", ".webp")

    assert key.startswith("template_covers/") and key.endswith(".webp") and not os.path.isabs(key)
    path = utils_io.storage_path(key)
    assert path == os.path.join(storage, key)
    with open(path, "rb") as handle:
        assert handle.read() == b"abc"
    assert os.listdir(os.path.dirname(path)) == [os.path.basename(path)]  # no .part left


@pytest.mark.parametrize("key", ["", ".", "../x", "a/../../x", "a/../b", "..\\x", "/etc/passwd"])
def test_keys_that_could_leave_storage_are_rejected(storage, key):
    with pytest.raises(ValueError):
        utils_io.storage_path(key)
    with pytest.raises(ValueError):
        utils_io.materialize(key)


def test_a_link_out_of_storage_is_rejected(storage, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.png").write_bytes(b"secret")
    os.makedirs(storage)
    os.symlink(outside, os.path.join(storage, "linked"))

    with pytest.raises(ValueError):
        utils_io.storage_path("linked/secret.png")
    with pytest.raises(ValueError):
        utils_io.materialize("linked/secret.png")
    with pytest.raises(ValueError):
        utils_io.store_bytes("linked", b"x", ".png")
    assert os.listdir(outside) == ["secret.png"]


@pytest.mark.parametrize("subdir, ext", [("../up", ".png"), ("a", "/../../x"), ("a", "png")])
def test_store_bytes_rejects_a_bad_folder_or_extension(storage, subdir, ext):
    with pytest.raises(ValueError):
        utils_io.store_bytes(subdir, b"x", ext)


def test_materialize_copies_under_out_and_repairs_a_wrong_size(storage):
    key = utils_io.store_bytes("lesson_assets/1", b"original", ".png")

    cached = utils_io.materialize(key)
    assert cached == os.path.realpath(os.path.join(utils_io.PRIVATE_CACHE_DIR, key))
    assert utils_io.resolve_image_path(cached) == cached  # the processing handlers accept it
    with open(cached, "wb") as handle:
        handle.write(b"cut")
    assert utils_io.materialize(key) == cached
    with open(cached, "rb") as handle:
        assert handle.read() == b"original"


def test_materialize_of_a_missing_file_fails(storage):
    with pytest.raises(FileNotFoundError):
        utils_io.materialize("template_covers/missing.png")


def test_static_never_serves_the_private_cache():
    name = f"test-{uuid.uuid4().hex}"
    folder = os.path.join(utils_io.OUT, "private", name)
    os.makedirs(folder)
    with open(os.path.join(folder, "x.png"), "wb") as handle:
        handle.write(png_bytes())
    try:
        with TestClient(app) as client:
            for url in (
                f"/static/private/{name}/x.png",
                f"/static//private/{name}/x.png",
                f"/static/%70rivate/{name}/x.png",
                f"/static/%2e/private/{name}/x.png",
                f"/static/a%2F..%2Fprivate/{name}/x.png",
                f"/static/a%3F/../private/{name}/x.png",
                f"/static/a%3F%2F..%2F..%2Fprivate/{name}/x.png",
                f"/static/Private/{name}/x.png",
                f"/static/PRIVATE/{name}/x.png",
            ):
                response = client.get(url)
                assert response.status_code == 404, url
                assert response.content != png_bytes(), url
            exact = client.get(f"/static/private/{name}/x.png")
        assert exact.json() == {"detail": "Not Found"}
    finally:
        shutil.rmtree(folder)


def test_static_never_serves_a_backups_folder():
    folder = os.path.join(utils_io.OUT, "backups")
    created_folder = not os.path.isdir(folder)
    os.makedirs(folder, exist_ok=True)
    name = f"test-{uuid.uuid4().hex}.sql"
    path = os.path.join(folder, name)
    with open(path, "w") as handle:
        handle.write("-- dump")
    try:
        with TestClient(app) as client:
            for url in (f"/static/backups/{name}", f"/static//Backups/{name}", "/static/backups"):
                response = client.get(url, follow_redirects=False)
                assert response.status_code == 404, url
                assert response.json() == {"detail": "Not Found"}, url
    finally:
        os.remove(path)
        if created_folder:
            os.rmdir(folder)


# ---- template covers ----

@pytest.fixture
def people():
    engine = make_engine()
    Base.metadata.create_all(engine)
    users = {
        "owner": add_user(engine, "owner", "owner@example.com").id,
        "other": add_user(engine, "other", "other@example.com").id,
        "admin": add_user(engine, "admin", "admin@example.com", role="admin").id,
    }
    yield engine, users
    app.dependency_overrides.clear()


def _template_with_cover(client, owner_id, visibility):
    authenticate(client, owner_id)
    template_id = client.post(
        "/api/templates", json={"name": visibility, "visibility": visibility, "workflow": workflow()}
    ).json()["id"]
    uploaded = client.post(
        f"/api/templates/{template_id}/cover", files={"file": ("cover.png", png_bytes(), "image/png")}
    )
    assert uploaded.status_code == 200
    return template_id, uploaded.json()


def _cover_statuses(client, users, url):
    statuses = {}
    for name, user_id in users.items():
        authenticate(client, user_id)
        statuses[name] = client.get(url).status_code
    client.cookies.clear()
    statuses["visitor"] = client.get(url).status_code
    return statuses


def test_uploaded_cover_is_kept_in_storage_and_served_by_the_endpoint(storage, people):
    engine, users = people
    with make_client(engine) as client:
        template_id, body = _template_with_cover(client, users["owner"], "private")
        served = client.get(body["cover_url"])

    assert re.fullmatch(rf"/api/templates/{template_id}/cover\?v=\w+", body["cover_url"])
    assert "cover_key" not in body
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/png"
    assert served.headers["x-content-type-options"] == "nosniff"
    assert served.headers["cache-control"] == "private, max-age=300"
    with Session(engine) as db:
        key = db.get(Template, template_id).cover_key
    assert key.startswith("template_covers/")
    path = utils_io.storage_path(key)
    assert os.path.isfile(path)
    assert os.path.commonpath([path, os.path.realpath(utils_io.OUT)]) != os.path.realpath(utils_io.OUT)


def test_private_cover_opens_only_for_owner_and_admin(storage, people):
    engine, users = people
    with make_client(engine) as client:
        _, body = _template_with_cover(client, users["owner"], "private")
        statuses = _cover_statuses(client, users, body["cover_url"])

    assert statuses == {"owner": 200, "other": 404, "admin": 200, "visitor": 404}


def test_public_cover_opens_for_everyone_and_a_deleted_one_for_nobody(storage, people):
    engine, users = people
    with make_client(engine) as client:
        template_id, body = _template_with_cover(client, users["owner"], "public")
        before = _cover_statuses(client, users, body["cover_url"])
        authenticate(client, users["owner"])
        assert client.delete(f"/api/templates/{template_id}").status_code == 204
        after = _cover_statuses(client, users, body["cover_url"])

    assert set(before.values()) == {200}
    assert set(after.values()) == {404}


def test_replacing_a_cover_keeps_the_old_file_and_a_rejected_one_stores_nothing(storage, people):
    engine, users = people
    with make_client(engine) as client:
        _, body = _template_with_cover(client, users["owner"], "private")
        url = body["cover_url"]
        replaced = client.post(url, files={"file": ("cover.png", png_bytes(), "image/png")})
        rejected = client.post(url, files={"file": ("cover.png", b"not an image", "image/png")})

    assert replaced.status_code == 200 and rejected.status_code == 422
    assert replaced.json()["cover_url"] != url  # a new picture gets a new address
    assert len(os.listdir(os.path.join(storage, "template_covers"))) == 2


def test_template_without_an_uploaded_cover_or_with_a_lost_file_is_404(storage, people):
    engine, users = people
    with make_client(engine) as client:
        template_id, body = _template_with_cover(client, users["owner"], "private")
        with Session(engine) as db:
            row = db.get(Template, template_id)
            os.remove(utils_io.storage_path(row.cover_key))  # a file of this test's tmp folder
        lost = client.get(body["cover_url"])
        with Session(engine) as db:
            db.get(Template, template_id).cover_key = None
            db.commit()
        none = client.get(body["cover_url"])

    assert (lost.status_code, none.status_code) == (404, 404)


def test_cover_migration_copies_old_covers_once_and_keeps_the_originals(storage, people, monkeypatch, tmp_path):
    from sqlalchemy import select

    sys.path.insert(0, os.path.join(utils_io.PROJECT_ROOT, "scripts"))
    from migrate_covers_to_storage import migrate

    engine, users = people
    monkeypatch.setattr(utils_io, "OUT", str(tmp_path / "out"))
    covers = tmp_path / "out" / "template_covers"
    covers.mkdir(parents=True)
    (covers / "good.png").write_bytes(png_bytes())
    official = "/static/samples/covers/sift.jpg"
    with Session(engine) as db:
        for name, url in (("old", "/static/template_covers/good.png"),
                          ("lost", "/static/template_covers/gone.png"), ("official", official)):
            db.add(Template(owner_id=users["owner"], name=name, workflow=workflow(), cover_url=url))
        db.commit()

    def rows():
        with Session(engine) as db:
            return db.execute(select(Template.cover_url, Template.cover_key, Template.updated_at)
                              .order_by(Template.id)).all()

    before = rows()
    assert migrate(engine, dry_run=True) == (1, 1)
    assert rows() == before and not os.path.exists(storage)

    assert migrate(engine, dry_run=False) == (1, 1)
    after = rows()
    url, key, updated_at = after[0]
    assert re.fullmatch(r"/api/templates/\d+/cover\?v=\w+", url)
    with open(utils_io.storage_path(key), "rb") as handle:
        assert handle.read() == png_bytes()
    assert updated_at == before[0][2]
    assert after[1:] == before[1:]
    assert (covers / "good.png").exists()

    assert migrate(engine, dry_run=False) == (0, 1)
    assert rows() == after
    assert len(os.listdir(os.path.join(storage, "template_covers"))) == 1
