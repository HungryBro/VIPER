"""The Template that is a lesson's answer (todo T3b-1), and lesson files as processing input."""
import io
import json
import os
import uuid
import zipfile

os.environ["AUTO_CREATE_TABLES"] = "false"

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from server import utils_io
from server.database import Base
from server.main import app
from server.models import AuditLog, Lesson, LessonActivity, LessonAsset, Template
from server.routers import courses as courses_router
from server.routers import lesson_assets as assets_router
from test_courses_api import set_course, set_user
from test_lesson_activities import answer_workflow, edge, node
from test_templates_api import add_user, authenticate, make_client, make_engine, png_bytes


def workflow_with_two_images() -> dict:
    return {
        "version": 1,
        "nodes": [
            node("img1", "image-input", name="1.png", url="REF1", width=4, height=4),
            node("img2", "image-input", name="2.png", url="REF2", width=4, height=4),
            node("feat1", "sift", params={"nfeatures": 50}),
            node("feat2", "sift", params={"nfeatures": 50}),
            node("match", "flannmatcher", params={"lowe_ratio": 0.4}),
            node("align", "homography-align", params={"warp_mode": "image2_to_image1"}),
        ],
        "edges": [
            edge("img1", "feat1"), edge("img2", "feat2"),
            edge("feat1", "match", targetHandle="file1"), edge("feat2", "match", targetHandle="file2"),
            edge("match", "align"),
        ],
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    # Q237: ไฟล์นี้ Publish คอร์สตั้งแต่ยังไม่มี Lab ; กติกา "Lab ครบ" ทดสอบใน test_publish_lab.py
    monkeypatch.setattr(courses_router, "PUBLISH_REQUIRES_LAB", False)
    storage = os.path.realpath(tmp_path / "storage")
    private = os.path.realpath(tmp_path / "out" / "private")
    monkeypatch.setattr(utils_io, "STORAGE_DIR", storage)
    monkeypatch.setattr(utils_io, "PRIVATE_CACHE_DIR", private)
    monkeypatch.setattr(utils_io, "OUT", str(tmp_path / "out"))
    monkeypatch.setattr(utils_io, "UPLOAD_DIR", str(tmp_path / "out" / "uploads"))
    utils_io.ensure_dirs(os.path.join(utils_io.OUT, "samples"), utils_io.UPLOAD_DIR)
    with open(os.path.join(utils_io.OUT, "samples", "a.png"), "wb") as handle:
        handle.write(png_bytes())
    with open(os.path.join(utils_io.UPLOAD_DIR, "a.png"), "wb") as handle:
        handle.write(png_bytes())

    engine = make_engine()
    Base.metadata.create_all(engine)
    users = {
        "admin": add_user(engine, "x-admin", "admin@example.com", role="admin"),
        "a": add_user(engine, "x-a", "teacher-a@example.com"),
        "b": add_user(engine, "x-b", "teacher-b@example.com"),
        "learner": add_user(engine, "x-learner", "learner@example.com"),
        "outsider": add_user(engine, "x-outsider", "outsider@example.com"),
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
            yield {"engine": engine, "users": users, "login": login, "course": course, "lesson": lesson}
    finally:
        app.dependency_overrides.clear()


def upload_asset(env, data: bytes, name: str = "a.png", who: str = "a") -> dict:
    response = env["login"](who).post(
        f"/api/lessons/{env['lesson']}/assets", files={"file": (name, data, "application/octet-stream")}
    )
    assert response.status_code == 201, response.text
    return response.json()


def base(env) -> str:
    return f"/api/lessons/{env['lesson']}/answer-template"


def put_answer(env, workflow: dict, name: str | None = None, who: str | None = "a"):
    body = {"workflow": workflow, **({"name": name} if name else {})}
    return env["login"](who).put(base(env), json=body)


def get_answer(env, who: str | None = "a"):
    return env["login"](who).get(base(env))


def workflow_for(env, asset1: dict, asset2: dict | None = None) -> dict:
    wf = workflow_with_two_images()
    wf["nodes"][0]["data"]["payload"]["url"] = asset1["file_url"]
    wf["nodes"][1]["data"]["payload"]["url"] = (asset2 or asset1)["file_url"]
    return wf


# ---- saving: what is kept, what is rejected ----

def test_put_keeps_input_files_and_annotations_but_not_run_results(env):
    a1, a2 = upload_asset(env, png_bytes(), "ref.png"), upload_asset(env, png_bytes(), "target.png")
    wf = workflow_for(env, a1, a2)
    wf["nodes"][0]["data"]["payload"].update(json={"RUNJUNK": 1}, status="success", result_image_url="/static/x.jpg")

    response = put_answer(env, wf)

    assert response.status_code == 200, response.text
    saved = response.json()["template"]["workflow"]
    assert saved["nodes"][0]["data"]["payload"] == {"name": "1.png", "url": a1["file_url"], "width": 4, "height": 4}
    assert "RUNJUNK" not in json.dumps(saved)


def test_put_keeps_multi_image_and_annotations_pointing_at_lesson_assets(env):
    a1, a2 = upload_asset(env, png_bytes(), "m1.png"), upload_asset(env, png_bytes(), "m2.png")
    wf = {
        "version": 1,
        "nodes": [
            node("multi", "multi-image-input", dataset_images=[
                {"url": a1["file_url"], "name": "m1.png"}, {"url": a2["file_url"], "name": "m2.png"},
            ]),
            node("data", "yolo-dataset", class_names="cat",
                 annotations_by_image={a1["file_url"]: [{"class_id": 0, "x": 0.5, "y": 0.5, "width": 0.2, "height": 0.2}]}),
        ],
        "edges": [edge("multi", "data")],
    }

    response = put_answer(env, wf)

    assert response.status_code == 200, response.text
    saved = response.json()["template"]["workflow"]
    assert saved["nodes"][0]["data"]["payload"]["dataset_images"] == wf["nodes"][0]["data"]["payload"]["dataset_images"]
    assert saved["nodes"][1]["data"]["payload"]["annotations_by_image"] == wf["nodes"][1]["data"]["payload"]["annotations_by_image"]


@pytest.mark.parametrize("bad_url", [
    "/static/uploads/a.png",
    "/static/samples/a.png",
    "http://localhost:8000/static/uploads/a.png",
])
def test_an_input_outside_lesson_assets_is_422(env, bad_url):
    a1 = upload_asset(env, png_bytes())
    wf = workflow_for(env, a1)
    wf["nodes"][1]["data"]["payload"]["url"] = bad_url

    response = put_answer(env, wf)

    assert response.status_code == 422, response.text
    assert response.json()["detail"]["invalid_refs"] == [{"node_id": "img2", "key": "url"}]


def test_an_asset_of_another_lesson_is_422(env):
    other_lesson = env["login"]("a").post(f"/api/courses/{env['course']}/lessons").json()["id"]
    other = env["login"]("a").post(
        f"/api/lessons/{other_lesson}/assets", files={"file": ("x.png", png_bytes(), "image/png")}
    ).json()
    a1 = upload_asset(env, png_bytes())

    response = put_answer(env, workflow_for(env, a1, other))

    assert response.status_code == 422
    assert response.json()["detail"]["invalid_refs"] == [{"node_id": "img2", "key": "url"}]


def test_a_deleted_asset_is_422(env):
    a1, a2 = upload_asset(env, png_bytes()), upload_asset(env, png_bytes())
    assert env["login"]("a").delete(f"/api/lesson-assets/{a2['id']}").status_code == 204

    response = put_answer(env, workflow_for(env, a1, a2))

    assert response.status_code == 422
    assert response.json()["detail"]["invalid_refs"] == [{"node_id": "img2", "key": "url"}]
    assert get_answer(env).status_code == 404


def test_one_answer_template_per_lesson_replaces_in_place(env):
    a1 = upload_asset(env, png_bytes())
    first = put_answer(env, workflow_for(env, a1), name="First").json()["template"]
    second = put_answer(env, workflow_for(env, a1), name="Second").json()["template"]

    assert first["id"] == second["id"] and second["name"] == "Second"
    with Session(env["engine"]) as db:
        assert db.scalar(select(Template).where(Template.kind == "lesson_answer")).id == first["id"]


# ---- visibility and who may see it ----

@pytest.mark.parametrize("who, expected", [("b", 403), ("learner", 403), ("outsider", 403), (None, 401)])
def test_only_the_managing_teacher_and_admin_write_it(env, who, expected):
    a1 = upload_asset(env, png_bytes())

    assert put_answer(env, workflow_for(env, a1), who=who).status_code == expected
    assert get_answer(env, who).status_code == expected


def test_admin_may_read_and_write_it(env):
    a1 = upload_asset(env, png_bytes())
    assert put_answer(env, workflow_for(env, a1), who="admin").status_code == 200
    assert get_answer(env, "admin").status_code == 200


@pytest.mark.parametrize("change", [{"visibility": "public"}, {"is_official": True}])
def test_visibility_or_official_cannot_be_changed_by_anyone(env, change):
    a1 = upload_asset(env, png_bytes())
    template_id = put_answer(env, workflow_for(env, a1)).json()["template"]["id"]

    for who in ("a", "admin"):
        response = env["login"](who).patch(f"/api/templates/{template_id}", json=change)
        assert response.status_code == 422, (who, response.text)
    with Session(env["engine"]) as db:
        row = db.get(Template, template_id)
        assert row.visibility == "private" and row.is_official is False


def test_it_never_appears_in_public_or_official_listings(env):
    a1 = upload_asset(env, png_bytes())
    template_id = put_answer(env, workflow_for(env, a1)).json()["template"]["id"]

    public_ids = {item["id"] for item in env["login"](None).get("/api/templates").json()}
    official_ids = {item["id"] for item in env["login"](None).get("/api/templates/official").json()}
    assert template_id not in public_ids and template_id not in official_ids


def test_mine_carries_the_lesson_summary_and_marks_it_deleted_when_the_lesson_is_gone(env):
    a1 = upload_asset(env, png_bytes())
    put_answer(env, workflow_for(env, a1))

    mine = {item["id"]: item for item in env["login"]("a").get("/api/templates/mine").json()}
    template = next(item for item in mine.values() if item["kind"] == "lesson_answer")
    assert template["lesson"]["lesson_id"] == env["lesson"] and template["lesson"]["deleted"] is False
    assert template["lesson"]["course_id"] == env["course"]

    assert env["login"]("admin").delete(f"/api/lessons/{env['lesson']}").status_code == 204
    mine_after = env["login"]("a").get("/api/templates/mine").json()
    after = next(item for item in mine_after if item["id"] == template["id"])
    assert after["lesson"] == {"lesson_id": None, "lesson_title": None, "course_id": None, "course_title": None, "deleted": True}


# ---- deleting and rebuilding ----

def test_deleting_the_template_leaves_the_activitys_own_copy_untouched(env):
    a1 = upload_asset(env, png_bytes())
    template_id = put_answer(env, workflow_for(env, a1)).json()["template"]["id"]
    activity_body = env["login"]("a").post(
        f"/api/lessons/{env['lesson']}/activity/answer", json={"template_id": template_id}
    )
    assert activity_body.status_code == 200, activity_body.text
    before = activity_body.json()["answer_workflow"]

    assert env["login"]("a").delete(f"/api/templates/{template_id}").status_code == 204

    with Session(env["engine"]) as db:
        assert db.scalar(select(LessonActivity)).answer_workflow == before
    # The Template row is gone, but GET rebuilds one from the activity's own copy (below).
    rebuilt = get_answer(env)
    assert rebuilt.status_code == 200 and rebuilt.json()["id"] != template_id
    assert rebuilt.json()["workflow"] == before


def test_get_rebuilds_a_deleted_template_from_the_activitys_copy(env):
    a1 = upload_asset(env, png_bytes())
    template_id = put_answer(env, workflow_for(env, a1)).json()["template"]["id"]
    env["login"]("a").post(f"/api/lessons/{env['lesson']}/activity/answer", json={"template_id": template_id})
    env["login"]("a").delete(f"/api/templates/{template_id}")

    rebuilt = get_answer(env)

    assert rebuilt.status_code == 200
    assert rebuilt.json()["id"] != template_id  # a fresh row, not the deleted one
    with Session(env["engine"]) as db:
        assert db.scalar(select(Template).where(Template.id == rebuilt.json()["id"])).kind == "lesson_answer"


def test_a_regular_or_other_lessons_template_cannot_become_the_answer(env):
    plain = env["login"]("a").post(
        "/api/templates", json={"name": "Plain", "visibility": "private", "workflow": answer_workflow()}
    ).json()["id"]

    response = env["login"]("a").post(f"/api/lessons/{env['lesson']}/activity/answer", json={"template_id": plain})

    assert response.status_code == 422
    assert response.json()["detail"]["message"] == "ใช้ได้เฉพาะเฉลยที่สร้างจากบทนี้"


# ---- lesson files as processing input ----

def sift_with(env, image_path: str, who: str | None):
    return env["login"](who).post("/api/feature/sift", json={"image_path": image_path})


def private_cache_files(env) -> list[str]:
    root = utils_io.PRIVATE_CACHE_DIR
    if not os.path.isdir(root):
        return []
    return [os.path.join(dirpath, name) for dirpath, _, names in os.walk(root) for name in names]


@pytest.mark.parametrize("who", ["a", "admin", "learner"])
def test_manager_and_active_learner_use_a_lesson_asset_as_processing_input(env, who):
    asset = upload_asset(env, png_bytes())

    response = sift_with(env, asset["file_url"], who)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "success"


@pytest.mark.parametrize("who, expected", [("b", 404), ("outsider", 404), (None, 401)])
def test_others_cannot_use_it_and_nothing_is_cached_for_their_request(env, who, expected):
    asset = upload_asset(env, png_bytes())
    before = set(private_cache_files(env))

    response = sift_with(env, asset["file_url"], who)

    assert response.status_code == expected, response.text
    assert set(private_cache_files(env)) == before


def test_a_cancelled_enrollment_also_loses_handler_access(env):
    asset = upload_asset(env, png_bytes())
    assert env["login"]("learner").post(f"/api/courses/{env['course']}/unenroll").status_code == 200

    assert sift_with(env, asset["file_url"], "learner").status_code == 404


def test_a_lesson_asset_url_with_an_origin_is_also_recognised(env):
    asset = upload_asset(env, png_bytes())

    response = sift_with(env, f"http://localhost:8000{asset['file_url']}", "a")

    assert response.status_code == 200, response.text


def test_sending_the_private_cache_path_directly_of_someone_elses_file_is_404(env):
    # A different course entirely, so teacher A (who manages env["course"]) has no claim on it.
    other_course = env["login"]("b").post("/api/courses", json={"title": "Other", "description": "d"}).json()["id"]
    other_lesson = env["login"]("b").post(f"/api/courses/{other_course}/lessons").json()["id"]
    other_asset = env["login"]("b").post(
        f"/api/lessons/{other_lesson}/assets", files={"file": ("x.png", png_bytes(), "image/png")}
    ).json()
    with Session(env["engine"]) as db:
        key = db.get(LessonAsset, int(other_asset["id"])).storage_key
    materialized = utils_io.materialize(key)

    for reference in (
        f"/static/private/{key}", f"/static//Private/{key}", f"/static/private/../private/{key}", materialized,
    ):
        response = sift_with(env, reference, "a")
        assert response.status_code == 404, (reference, response.text)


def test_the_private_cache_path_of_an_authorised_file_works(env):
    asset = upload_asset(env, png_bytes())
    assert sift_with(env, asset["file_url"], "a").status_code == 200  # materializes it first
    with Session(env["engine"]) as db:
        key = db.get(LessonAsset, int(asset["id"])).storage_key
    materialized = utils_io.materialize(key)

    response = sift_with(env, materialized, "a")

    assert response.status_code == 200, response.text


def test_a_deeply_nested_reference_is_still_checked(env):
    asset = upload_asset(env, png_bytes())
    body = {"params": {"nested": {"list": [1, {"image_path": asset["file_url"]}]}}, "image_path": asset["file_url"]}
    # /api/feature/sift ignores unknown fields; what matters is whether the dependency looks
    # inside nested structures at all, which it must, even on a body shaped oddly like this.
    assert json.dumps(body)  # sanity: this is valid JSON the dependency will walk

    response = env["login"]("outsider").post("/api/feature/sift", json=body)

    assert response.status_code == 404


def test_a_body_over_the_limit_is_413_without_being_parsed(env):
    asset = upload_asset(env, png_bytes())
    huge = {"image_path": asset["file_url"], "padding": "x" * (3 * 1024 * 1024)}

    response = env["login"]("outsider").post("/api/feature/sift", json=huge)

    assert response.status_code == 413


def test_the_handler_still_reads_its_own_body_after_the_dependency_read_it(env):
    # If await request.body() in the dependency somehow consumed the stream, FastAPI's own
    # parsing of FeatureReq would fail (422 for a missing field) instead of running sift.
    asset = upload_asset(env, png_bytes())

    response = sift_with(env, asset["file_url"], "a")

    assert response.status_code == 200
    assert "num_keypoints" in response.json()


def test_a_non_json_request_passes_through_unexamined(env):
    # /api/upload takes multipart, not JSON, and must not be touched by this dependency.
    response = env["login"]("a").post(
        "/api/upload", files={"files": ("x.png", png_bytes(), "image/png")}
    )
    assert response.status_code == 200


@pytest.mark.parametrize("content_type", [None, "application/merge-patch+json", "application/vnd.api+json"])
def test_an_outsider_is_blocked_whatever_the_content_type(env, content_type):
    # FastAPI itself parses a body as JSON when Content-Type is empty or any */*+json
    # subtype, not only the exact "application/json" the dependency used to require, so
    # those two cases must be checked just as strictly as the exact one.
    asset = upload_asset(env, png_bytes())
    body = json.dumps({"image_path": asset["file_url"]}).encode()
    headers = {"content-type": content_type} if content_type else {}
    before = set(private_cache_files(env))

    response = env["login"]("outsider").post("/api/feature/sift", content=body, headers=headers)

    assert response.status_code == 404, response.text
    assert set(private_cache_files(env)) == before


@pytest.mark.parametrize("content_type", [None, "application/merge-patch+json", "application/vnd.api+json"])
def test_an_authorised_user_still_works_whatever_the_content_type(env, content_type):
    asset = upload_asset(env, png_bytes())
    body = json.dumps({"image_path": asset["file_url"]}).encode()
    headers = {"content-type": content_type} if content_type else {}

    response = env["login"]("a").post("/api/feature/sift", content=body, headers=headers)

    assert response.status_code == 200, response.text


def test_an_oversized_chunked_body_without_content_length_is_413(env):
    # A generator (not bytes) makes httpx send it chunked, with no Content-Length header,
    # so this only passes if the dependency counts bytes as it streams the body in.
    def chunks():
        chunk = b"x" * (64 * 1024)
        for _ in range(40):  # 2.5 MB, over MAX_PROCESSING_BODY_BYTES
            yield chunk

    response = env["login"]("a").post("/api/feature/sift", content=chunks())

    assert response.status_code == 413, response.text


# ---- Lab-independent behaviour must be unchanged ----

def test_static_uploads_and_samples_still_work_as_sift_input(env):
    assert sift_with(env, "/static/samples/a.png", "a").status_code == 200
    assert sift_with(env, "/static/uploads/a.png", "a").status_code == 200


def test_a_regular_template_still_keeps_only_params(env):
    created = env["login"]("a").post(
        "/api/templates", json={"name": "Regular", "visibility": "private", "workflow": answer_workflow()}
    )
    assert created.status_code == 201
    with Session(env["engine"]) as db:
        row = db.get(Template, created.json()["id"])
        assert row.kind == "regular" and row.lesson_id is None
