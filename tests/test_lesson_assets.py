"""Lesson files and links (todo T1)."""
import asyncio
import io
import json
import os
import pickle
import stat
import tempfile
import zipfile
from urllib.parse import quote

os.environ["AUTO_CREATE_TABLES"] = "false"

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.formparsers import MultiPartParser

from server import platform_settings, utils_io
from server.config import settings
from server.database import Base, get_db
from server.main import app
from server.models import AuditLog, LessonAsset, PlatformSetting
from server.routers import courses as courses_router
from server.routers import lesson_assets as assets_router
from test_courses_api import set_course, set_user
from test_templates_api import add_user, authenticate, image_bytes, make_client, make_engine, png_bytes

PDF = b"%PDF-1.7\n%test\n"


def make_zip(entries: dict, symlink: str | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, "/etc/passwd")
    return buffer.getvalue()


DOCX = make_zip({"[Content_Types].xml": "<Types/>", "word/document.xml": "<w/>"})
PPTX = make_zip({"[Content_Types].xml": "<Types/>", "ppt/presentation.xml": "<p/>"})
DATASET = make_zip({"images/a.png": png_bytes(), "labels/a.txt": "0 .5 .5 .1 .1"})


@pytest.fixture
def env(tmp_path, monkeypatch):
    # Q237: ไฟล์นี้ Publish คอร์สตั้งแต่ยังไม่มี Lab ; กติกา "Lab ครบ" ทดสอบใน test_publish_lab.py
    monkeypatch.setattr(courses_router, "PUBLISH_REQUIRES_LAB", False)
    storage = os.path.realpath(tmp_path / "storage")
    monkeypatch.setattr(utils_io, "STORAGE_DIR", storage)
    engine = make_engine()
    Base.metadata.create_all(engine)
    users = {
        "admin": add_user(engine, "f-admin", "admin@example.com", role="admin"),
        "a": add_user(engine, "f-a", "teacher-a@example.com"),
        "b": add_user(engine, "f-b", "teacher-b@example.com"),
        "learner": add_user(engine, "f-learner", "learner@example.com"),
        "outsider": add_user(engine, "f-outsider", "outsider@example.com"),
    }
    for key in ("a", "b"):
        set_user(engine, users[key].id, can_teach=True)
    try:
        with make_client(engine) as client:

            def login(key: str | None):
                client.cookies.clear()
                if key is not None:
                    authenticate(client, users[key].id)
                    assert client.get("/api/auth/me").json()["id"] == users[key].id
                return client

            course = login("a").post("/api/courses", json={"title": "Course", "description": "d"}).json()["id"]
            lesson = client.post(f"/api/courses/{course}/lessons").json()["id"]
            client.patch(f"/api/lessons/{lesson}", json={"content_md": "content"})
            assert client.post(f"/api/courses/{course}/status", json={"status": "published"}).status_code == 200
            assert login("learner").post(f"/api/courses/{course}/enroll").status_code == 200
            yield {"engine": engine, "users": users, "login": login, "course": course, "lesson": lesson,
                   "storage": storage}
    finally:
        app.dependency_overrides.clear()


def upload(env, data: bytes, name: str = "file.bin", who: str | None = "a"):
    return env["login"](who).post(
        f"/api/lessons/{env['lesson']}/assets", files={"file": (name, data, "application/octet-stream")}
    )


def add_link(env, url: str, name: str = "Reading", who: str | None = "a"):
    return env["login"](who).post(f"/api/lessons/{env['lesson']}/assets/link", json={"name": name, "url": url})


def listing(env, who: str | None = "a"):
    return env["login"](who).get(f"/api/lessons/{env['lesson']}/assets")


def stored_files(env) -> list[str]:
    return [os.path.join(root, name) for root, _, names in os.walk(env["storage"]) for name in names]


def row_count(env) -> int:
    with Session(env["engine"]) as db:
        return len(db.scalars(select(LessonAsset)).all())


# ---- who may write ----

@pytest.mark.parametrize("who", ["a", "admin"])
def test_owner_and_admin_upload_and_add_links(env, who):
    response = upload(env, PDF, "notes.pdf", who)
    link = add_link(env, "https://example.com/page?q=1", who=who)

    assert response.status_code == 201 and link.status_code == 201
    body = response.json()
    assert (body["kind"], body["name"], body["size"], body["source"]) == ("document", "notes.pdf", len(PDF), "upload")
    assert body["file_url"] == f"/api/lesson-assets/{body['id']}/file" and body["url"] is None
    assert link.json()["kind"] == "link" and link.json()["file_url"] is None
    assert link.json()["url"] == "https://example.com/page?q=1"


@pytest.mark.parametrize("who, expected", [("b", 403), ("learner", 403), ("outsider", 403), (None, 401)])
def test_only_managers_upload_add_links_and_delete(env, who, expected):
    asset = upload(env, PDF).json()["id"]

    assert upload(env, PDF, who=who).status_code == expected
    assert add_link(env, "https://example.com", who=who).status_code == expected
    assert env["login"](who).delete(f"/api/lesson-assets/{asset}").status_code == expected
    assert row_count(env) == 1 and len(stored_files(env)) == 1


def test_a_hidden_course_answers_404_to_writers_who_cannot_see_it(env):
    set_course(env["engine"], env["course"], status="draft")

    assert upload(env, PDF, who="b").status_code == 404
    assert add_link(env, "https://example.com", who="outsider").status_code == 404
    assert upload(env, PDF, who="a").status_code == 201


# ---- file types ----

@pytest.mark.parametrize(
    "data, kind, ext, content_type",
    [
        (image_bytes("JPEG"), "image", ".jpg", "image/jpeg"),
        (png_bytes(), "image", ".png", "image/png"),
        (image_bytes("WEBP"), "image", ".webp", "image/webp"),
        (PDF, "document", ".pdf", "application/pdf"),
        (DOCX, "document", ".docx",
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        (PPTX, "document", ".pptx",
         "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
        (DATASET, "dataset", ".zip", "application/zip"),
    ],
)
def test_the_type_comes_from_the_bytes(env, data, kind, ext, content_type):
    response = upload(env, data, "anything.exe")

    assert response.status_code == 201, response.text
    assert (response.json()["kind"], response.json()["content_type"]) == (kind, content_type)
    [path] = stored_files(env)
    assert path.endswith(ext) and os.sep + os.path.join("lesson_assets", str(env["lesson"])) + os.sep in path
    with open(path, "rb") as handle:
        assert handle.read() == data


def torch_checkpoint(legacy: bool) -> bytes:
    import torch

    buffer = io.BytesIO()
    torch.save({"weight": torch.zeros(2)}, buffer, _use_new_zipfile_serialization=not legacy)
    return buffer.getvalue()


@pytest.mark.parametrize("name", ["model.pt", "model.pth", "model.zip", "photo.png"])
@pytest.mark.parametrize("legacy", [False, True], ids=["zip-format", "pickle-format"])
def test_model_files_are_refused_whatever_their_name(env, name, legacy):
    response = upload(env, torch_checkpoint(legacy), name)

    assert response.status_code == 422, response.text
    assert row_count(env) == 0 and stored_files(env) == []


@pytest.mark.parametrize(
    "name, data",
    [
        ("fake.png", b"just text"),
        ("fake.pdf", b"<html><script>alert(1)</script></html>"),
        ("model.pkl", pickle.dumps({"a": 1})),
        ("weights.bin", pickle.dumps({"a": 1})),
        ("real.pt", png_bytes()),
        ("photo.gif", image_bytes("GIF")),
        ("photo.bmp", image_bytes("BMP")),
        ("empty.png", b""),
        ("broken.zip", b"PK\x03\x04 not really a zip"),
        ("nothing.zip", make_zip({})),
        ("wrapped.zip", make_zip({"a.png": png_bytes(), "weights/best.PT": b"x"})),
        ("up.zip", make_zip({"../x": "x"})),
        ("deep.zip", make_zip({"a/../../x": "x"})),
        ("windows.zip", make_zip({"a\\..\\..\\x": "x"})),
        ("root.zip", make_zip({"/etc/x": "x"})),
        ("drive.zip", make_zip({"C:/x": "x"})),
        ("link.zip", make_zip({"a.txt": "a"}, symlink="link")),
        ("evil.docx", make_zip({"[Content_Types].xml": "<T/>", "word/../../x": "x"})),
    ],
)
def test_refused_files_leave_nothing_behind(env, name, data):
    response = upload(env, data, name)

    assert response.status_code == 422, response.text
    assert row_count(env) == 0 and stored_files(env) == []


def test_zip_bomb_and_too_many_entries_are_refused(env, monkeypatch):
    monkeypatch.setattr(utils_io, "MAX_ZIP_UNPACKED_BYTES", 1000)
    bomb = make_zip({"zeros": b"\0" * 600, "more": b"\0" * 600})
    assert len(bomb) < 1000
    assert upload(env, bomb).status_code == 422

    monkeypatch.setattr(utils_io, "MAX_ZIP_ENTRIES", 2)
    assert upload(env, make_zip({"1": "", "2": "", "3": ""})).status_code == 422
    assert stored_files(env) == []


def test_the_real_limits():
    assert (utils_io.MAX_LESSON_FILE_BYTES, utils_io.MAX_LESSON_DATASET_BYTES) == (20 * 1024**2, 200 * 1024**2)
    assert (utils_io.MAX_ZIP_ENTRIES, utils_io.MAX_ZIP_UNPACKED_BYTES) == (20_000, 2 * 1024**3)
    # Since todo D2 the two limits are admin settings (in MB); these are the defaults.
    assert (platform_settings.SETTINGS["lesson_file_mb"][2], platform_settings.SETTINGS["lesson_dataset_mb"][2]) == (20, 200)


def set_limits(engine, **mb: int) -> None:
    """Admin settings (todo D2) written straight to the table: the lowest a limit can be is 1 MB."""
    with Session(engine) as db:
        for name, value in mb.items():
            db.merge(PlatformSetting(key=name, value=value))
        db.commit()


MB = 1024 * 1024


BIG_DOCX = make_zip({"[Content_Types].xml": "<Types/>", "word/document.xml": os.urandom(MB + 1000)})  # does not compress


@pytest.mark.parametrize("data", [PDF + b"x" * MB, BIG_DOCX, DATASET + b"x" * 2 * MB],
                         ids=["pdf", "docx", "dataset"])
def test_a_file_over_its_limit_is_413_and_leaves_nothing(env, monkeypatch, tmp_path, data):
    set_limits(env["engine"], lesson_file_mb=1, lesson_dataset_mb=2)
    parts = tmp_path / "parts"
    parts.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(parts))

    response = upload(env, data)

    assert response.status_code == 413, response.text
    assert row_count(env) == 0 and stored_files(env) == []
    assert list(parts.glob("*.part")) == []


def test_reading_stops_at_the_limit(monkeypatch):
    monkeypatch.setattr(assets_router, "UPLOAD_CHUNK_BYTES", 4)

    source = io.BytesIO(b"%PDF-" + b"x" * 1000)
    with pytest.raises(assets_router.HTTPException) as caught:
        assets_router._read_upload(type("Upload", (), {"file": source})(), 10, 10_000)

    assert caught.value.status_code == 413
    assert source.tell() == 12  # stopped at the first chunk past the limit


def test_a_dataset_may_be_larger_than_a_document(env, monkeypatch):
    set_limits(env["engine"], lesson_file_mb=1, lesson_dataset_mb=3)
    big = make_zip({"images/a.png": png_bytes(), "labels/a.txt": "0 .5 .5 .1 .1", "labels/b.txt": os.urandom(MB + 1000).hex()})

    assert len(big) > MB
    assert upload(env, big).status_code == 201


def test_a_raised_limit_lets_a_bigger_file_in_and_the_message_names_the_limit(env):
    big = PDF + b"x" * 2 * MB

    assert upload(env, big).status_code == 201  # within the default 20 MB
    set_limits(env["engine"], lesson_file_mb=1)
    refused = upload(env, big)
    assert refused.status_code == 413 and refused.json() == {"detail": "ไฟล์ใหญ่เกินไป ขนาดสูงสุด 1 MB"}
    set_limits(env["engine"], lesson_file_mb=3)
    assert upload(env, big).status_code == 201


def test_the_declared_size_check_follows_the_larger_setting(env):
    set_limits(env["engine"], lesson_file_mb=10, lesson_dataset_mb=30)
    limit = 30 * MB + MB

    assert send_headers_only("/api/lessons/1/assets", str(limit + 1))[0] == 413
    assert json.loads(send_headers_only("/api/lessons/1/assets", str(limit + 1))[2]) == {
        "detail": "ไฟล์ใหญ่เกินไป ขนาดสูงสุด 30 MB"
    }
    assert send_headers_only("/api/lessons/1/assets", str(limit))[3] > 0


def test_a_failed_save_removes_the_stored_file(env, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("database down")

    monkeypatch.setattr(assets_router, "_add_audit", fail)
    with pytest.raises(RuntimeError):
        upload(env, PDF)

    assert stored_files(env) == [] and row_count(env) == 0


def test_a_failed_write_leaves_no_part_file(env, monkeypatch):
    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(utils_io.os, "replace", fail)
    with pytest.raises(OSError):
        utils_io.store_bytes("lesson_assets/1", b"x", ".pdf")

    assert stored_files(env) == []


# ---- links ----

@pytest.mark.parametrize(
    "url",
    ["javascript:alert(1)", " JavaScript:alert(1)", "data:text/html,<b>", "file:///etc/passwd", "ftp://example.com/x",
     "//example.com", "https:alert(1)", "http://", "https://exa mple.com", "https://example.com/\nx",
     "https://example.com/" + "a" * 1000, ""],
)
def test_only_web_links_are_accepted(env, url):
    assert add_link(env, url).status_code == 422
    assert row_count(env) == 0


@pytest.mark.parametrize("name", ["", "   ", "n" * 201])
def test_a_link_needs_a_name_of_1_to_200_characters(env, name):
    assert add_link(env, "https://example.com", name=name).status_code == 422


def test_link_text_is_stripped(env):
    body = add_link(env, "  https://example.com  ", name="  Docs  ").json()

    assert (body["name"], body["url"]) == ("Docs", "https://example.com")


# ---- opening ----

def test_enrolled_learner_opens_the_file_with_safe_headers(env):
    pdf = upload(env, PDF, "notes.pdf").json()
    data = upload(env, DATASET, "set.zip").json()
    client = env["login"]("learner")

    inline = client.get(pdf["file_url"])
    attached = client.get(data["file_url"])

    assert inline.status_code == 200 and inline.content == PDF
    assert inline.headers["content-type"] == "application/pdf"
    assert inline.headers["content-disposition"] == 'inline; filename="notes.pdf"'
    assert attached.headers["content-disposition"] == 'attachment; filename="set.zip"'
    for response in (inline, attached):
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "private, no-store"


def test_thai_names_and_misleading_extensions_in_the_download_name(env):
    thai = upload(env, DOCX, "ใบงาน บทที่ 1.docx").json()
    disguised = upload(env, PDF, 'C:\\tmp\\evil";.html').json()
    client = env["login"]("learner")

    assert disguised["name"] == "evil%22;.html"  # the client sends a quote as %22; the folders are dropped
    assert client.get(thai["file_url"]).headers["content-disposition"] == (
        "attachment; filename*=utf-8''" + quote("ใบงาน บทที่ 1.docx")
    )
    assert client.get(disguised["file_url"]).headers["content-disposition"] == (
        "inline; filename*=utf-8''" + quote("evil%22;.pdf")
    )
    # A name that did reach the database with quotes or line breaks cannot add header fields.
    with Session(env["engine"]) as db:
        db.get(LessonAsset, disguised["id"]).name = 'a"; x=y\r\nSet-Cookie: z=1'
        db.commit()
    response = env["login"]("learner").get(disguised["file_url"])
    assert response.headers["content-disposition"] == (
        "inline; filename*=utf-8''" + quote('a"; x=y\r\nSet-Cookie: z=1.pdf')
    )
    assert "z" not in response.cookies


@pytest.mark.parametrize("who, expected", [("a", 200), ("admin", 200), ("learner", 200),
                                           ("outsider", 404), ("b", 404), (None, 404)])
def test_reading_is_for_managers_and_active_learners(env, who, expected):
    file_url = upload(env, PDF).json()["file_url"]

    assert env["login"](who).get(file_url).status_code == expected
    assert listing(env, who).status_code == expected


def test_a_cancelled_enrollment_loses_access(env):
    file_url = upload(env, PDF).json()["file_url"]
    assert env["login"]("learner").post(f"/api/courses/{env['course']}/unenroll").status_code == 200

    assert env["login"]("learner").get(file_url).status_code == 404
    assert listing(env, "learner").status_code == 404


def test_an_unpublished_course_still_opens_for_its_learner(env):
    file_url = upload(env, PDF).json()["file_url"]
    set_course(env["engine"], env["course"], status="draft")

    assert env["login"]("learner").get(file_url).status_code == 200
    assert env["login"]("outsider").get(file_url).status_code == 404


def test_files_live_in_storage_and_static_does_not_serve_them(env):
    asset = upload(env, PDF).json()
    [path] = stored_files(env)
    out = os.path.realpath(utils_io.OUT)

    assert os.path.commonpath([path, out]) != out
    with Session(env["engine"]) as db:
        key = db.get(LessonAsset, asset["id"]).storage_key
    for url in (f"/static/{key}", f"/static/storage/{key}", f"/static/../storage/{key}"):
        assert env["login"]("a").get(url).status_code == 404, url


# ---- list and delete ----

def test_the_list_is_in_creation_order_without_storage_keys(env):
    first = upload(env, PDF).json()["id"]
    second = add_link(env, "https://example.com").json()["id"]

    response = listing(env, "learner")

    assert [item["id"] for item in response.json()] == [first, second]
    assert set(response.json()[0]) == {"id", "kind", "name", "size", "content_type", "url", "file_url", "source",
                                       "hidden_from_learners", "created_at"}
    assert "storage_key" not in response.text and "lesson_assets/" not in response.text


def test_a_link_has_no_file(env):
    link = add_link(env, "https://example.com").json()["id"]

    assert env["login"]("a").get(f"/api/lesson-assets/{link}/file").status_code == 404


def test_delete_hides_the_asset_and_keeps_the_file(env):
    asset = upload(env, PDF).json()

    assert env["login"]("a").delete(f"/api/lesson-assets/{asset['id']}").status_code == 204
    assert listing(env).json() == []
    assert env["login"]("a").get(asset["file_url"]).status_code == 404
    assert env["login"]("a").delete(f"/api/lesson-assets/{asset['id']}").status_code == 404
    assert len(stored_files(env)) == 1


@pytest.mark.parametrize("what", ["lesson", "course"])
def test_assets_of_a_deleted_lesson_or_course_are_404_everywhere(env, what):
    asset = upload(env, PDF).json()
    client = env["login"]("admin")
    if what == "lesson":
        assert client.delete(f"/api/lessons/{env['lesson']}").status_code == 204
    else:
        response = client.request("DELETE", f"/api/courses/{env['course']}", json={"reason": "cleanup"})
        assert response.status_code == 204

    for who in ("admin", "a", "learner"):
        assert env["login"](who).get(asset["file_url"]).status_code == 404
        assert listing(env, who).status_code == 404
    assert upload(env, PDF).status_code == 404
    assert add_link(env, "https://example.com").status_code == 404
    assert env["login"]("admin").delete(f"/api/lesson-assets/{asset['id']}").status_code == 404


def test_create_and_delete_are_audited(env):
    asset = upload(env, PDF).json()["id"]
    link = add_link(env, "https://example.com").json()["id"]
    env["login"]("a").delete(f"/api/lesson-assets/{asset}")

    with Session(env["engine"]) as db:
        logs = db.scalars(select(AuditLog).where(AuditLog.action.like("lesson_asset.%")).order_by(AuditLog.id)).all()
        found = [(log.action, log.target_type, log.target_id, log.details, log.status_code) for log in logs]
    assert found == [
        ("lesson_asset.create", "lesson_asset", str(asset), {"kind": "document", "size": len(PDF)}, 201),
        ("lesson_asset.create", "lesson_asset", str(link), {"kind": "link", "size": None}, 201),
        ("lesson_asset.delete", "lesson_asset", str(asset), {"kind": "document", "size": len(PDF)}, 204),
    ]


# ---- refused from Content-Length, before the body is read (T2) ----

def send_headers_only(path: str, content_length: str | None, method: str = "POST"):
    """Call the app with headers but never a body; returns (status, headers, JSON, times the body was asked for)."""
    headers = [(b"host", b"testserver"), (b"content-type", b"multipart/form-data; boundary=x"),
               (b"origin", settings.frontend_url.encode())]
    if content_length is not None:
        headers.append((b"content-length", content_length.encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "", "headers": headers,
             "client": ("127.0.0.1", 1), "server": ("testserver", 80)}
    sent, asked = [], []

    async def receive():
        asked.append(1)
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    async def run():
        try:
            await app(scope, receive, send)
        except Exception:  # a request let through finds no body to parse
            pass

    # The limit is read from the admin settings (todo D2): an empty database has the defaults.
    own_db = get_db not in app.dependency_overrides
    if own_db:
        engine = make_engine()
        Base.metadata.create_all(engine)
        make_client(engine)
    try:
        asyncio.run(run())
    finally:
        if own_db:
            app.dependency_overrides.pop(get_db, None)
    start = next((m for m in sent if m["type"] == "http.response.start"), None)
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return (start and start["status"],
            dict((k.decode(), v.decode()) for k, v in start["headers"]) if start else {},
            body, len(asked))


TOO_BIG = str(300 * 1024 * 1024)


@pytest.mark.parametrize("path", ["/api/lessons/1/assets", "/api//lessons/1/assets", "//api/lessons/1//assets",
                                  "/api/lessons/./1/assets/", "/api/x/../lessons/1/assets", "/api/lessons/+1/assets"])
def test_an_oversized_declared_upload_is_413_without_reading_the_body(path):
    status_code, headers, body, asked = send_headers_only(path, TOO_BIG)

    assert status_code == 413
    assert json.loads(body) == {"detail": "ไฟล์ใหญ่เกินไป ขนาดสูงสุด 200 MB"}
    assert asked == 0  # nothing was read, so nothing was spooled to a temporary file
    assert headers["access-control-allow-origin"] == settings.frontend_url


def test_the_limit_leaves_room_for_the_multipart_headers():
    limit = utils_io.MAX_LESSON_DATASET_BYTES + 1024 * 1024

    assert send_headers_only("/api/lessons/1/assets", str(limit + 1))[0] == 413
    assert send_headers_only("/api/lessons/1/assets", str(limit))[3] > 0  # passed on: the body is read


@pytest.mark.parametrize("path, method", [("/api/upload", "POST"), ("/api/lessons/1/assets/link", "POST"),
                                          ("/api/lessons/1/assets", "GET"), ("/api/courses", "POST")])
def test_other_requests_are_not_limited_here(path, method):
    assert send_headers_only(path, TOO_BIG, method)[0] != 413


def test_a_request_without_content_length_is_not_refused_here():
    assert send_headers_only("/api/lessons/1/assets", None)[0] != 413


def test_an_oversized_upload_never_reaches_the_handler(env, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("the body was parsed or the handler ran")

    monkeypatch.setattr(MultiPartParser, "parse", fail)
    monkeypatch.setattr(assets_router, "_read_upload", fail)

    response = env["login"]("a").post(
        f"/api/lessons/{env['lesson']}/assets",
        files={"file": ("a.pdf", PDF, "application/pdf")},
        headers={"content-length": TOO_BIG},
    )

    assert response.status_code == 413
    assert stored_files(env) == [] and row_count(env) == 0


def test_a_safe_yolo_model_may_be_a_lesson_file(env):  # Q214
    data = open(os.path.join(os.path.dirname(__file__), "..", "models", "shapes-best.pt"), "rb").read()
    response = upload(env, data, "best.pt")

    assert response.status_code == 201, response.text
    assert response.json()["kind"] == "model"
    [path] = stored_files(env)
    assert path.endswith(".pt")


def test_a_model_that_would_run_code_is_refused(env, tmp_path):  # Q214
    from test_workflow_runner import evil_model

    response = upload(env, evil_model(tmp_path / "evil.pt"), "best.pt")

    assert response.status_code == 422, response.text
    assert row_count(env) == 0 and stored_files(env) == []
    assert not (tmp_path / "pwned").exists()
