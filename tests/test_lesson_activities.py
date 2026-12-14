"""The Lab of a lesson (todo T3). The tests that matter most prove the answer does not leak."""
import copy
import json
import os

os.environ["AUTO_CREATE_TABLES"] = "false"

import pytest
from sqlalchemy import select, text
from sqlalchemy import update as sa_update
from sqlalchemy.orm import Session

from server.database import Base
from server.main import app
from server.models import AuditLog, LessonActivity, Template
from server.routers import courses as courses_router
from server.routers import lesson_activities as activities
from test_courses_api import set_course, set_user
from test_templates_api import add_user, authenticate, make_client, make_engine


def node(node_id: str, node_type: str, label: str | None = None, **payload) -> dict:
    return {"id": node_id, "type": node_type, "position": {"x": 1, "y": 2},
            "data": {"label": label or node_type, "payload": payload}}


def edge(source: str, target: str, **extra) -> dict:
    return {"id": f"e-{source}-{target}", "source": source, "target": target, **extra}


def answer_workflow() -> dict:
    return {
        "version": 1,
        "nodes": [
            node("img", "image-input", "Reference", name="1.png", url="/static/samples/1.png", width=512, height=288),
            node("feat", "sift", "SIFT", params={"nfeatures": 500}),
            node("match", "flannmatcher", "FLANN", params={"lowe_ratio": 0.4}),
        ],
        "edges": [edge("img", "feat"), edge("feat", "match", targetHandle="file1")],
    }


@pytest.fixture(autouse=True)
def library_restricted(monkeypatch):
    # ผู้ใช้ให้ผู้เรียนใช้ได้ทุกโหนด (LESSON_LIBRARY_RESTRICTED เป็น False โดยค่าเริ่มต้น) ; ไฟล์นี้ทดสอบพฤติกรรมของคลังที่ผู้สอนเลือก
    # จึงเปิดกลับเป็น True ทุกเทสต์ ค่าเริ่มต้นทดสอบใน test_lesson_drafts.py
    monkeypatch.setattr(activities, "LESSON_LIBRARY_RESTRICTED", True)


@pytest.fixture
def env(monkeypatch):
    # Q237: ไฟล์นี้ Publish คอร์สตั้งแต่ยังไม่มี Lab ; กติกา "Lab ครบ" ทดสอบใน test_publish_lab.py
    monkeypatch.setattr(courses_router, "PUBLISH_REQUIRES_LAB", False)
    engine = make_engine()
    Base.metadata.create_all(engine)
    users = {
        "admin": add_user(engine, "a-admin", "admin@example.com", role="admin"),
        "a": add_user(engine, "a-a", "teacher-a@example.com"),
        "b": add_user(engine, "a-b", "teacher-b@example.com"),
        "learner": add_user(engine, "a-learner", "learner@example.com"),
        "outsider": add_user(engine, "a-outsider", "outsider@example.com"),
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


def make_template(
    env, who: str = "a", workflow: dict | None = None, visibility: str = "private",
    kind: str = "lesson_answer", lesson_id: int | None = "self",
) -> int:
    """A Template; by default the one lesson_answer Template of env['lesson'] (T3b), replacing
    (not deleting) any earlier one this test made, so only one is ever live per lesson."""
    response = env["login"](who).post(
        "/api/templates",
        json={"name": "Answer", "visibility": visibility, "workflow": workflow or answer_workflow()},
    )
    assert response.status_code == 201, response.text
    template_id = response.json()["id"]
    if kind == "lesson_answer":
        target_lesson = env["lesson"] if lesson_id == "self" else lesson_id
        with Session(env["engine"]) as db:
            db.execute(
                sa_update(Template)
                .where(Template.kind == "lesson_answer", Template.lesson_id == target_lesson)
                .values(kind="regular", lesson_id=None)
            )
            row = db.get(Template, template_id)
            row.kind, row.lesson_id = kind, target_lesson
            db.commit()
    return template_id


def base(env) -> str:
    return f"/api/lessons/{env['lesson']}/activity"


def set_answer(env, template_id: int, who: str | None = "a"):
    return env["login"](who).post(f"{base(env)}/answer", json={"template_id": template_id})


def with_answer(env, workflow: dict | None = None) -> dict:
    response = set_answer(env, make_template(env, workflow=workflow))
    assert response.status_code == 200, response.text
    return response.json()


def update(env, who: str | None = "a", **fields):
    return env["login"](who).put(base(env), json=fields)


def view(env, who: str | None = "a"):
    return env["login"](who).get(base(env))


def stored(env) -> list[LessonActivity]:
    with Session(env["engine"]) as db:
        rows = list(db.scalars(select(LessonActivity).order_by(LessonActivity.id)))
        db.expunge_all()
        return rows


# ---- who may set an answer ----

def test_a_teacher_uses_their_own_private_template(env):
    response = set_answer(env, make_template(env))

    assert response.status_code == 200
    body = response.json()
    assert (body["role"], body["version"], body["reference_status"]) == ("manager", 1, "pending")
    assert body["node_states"] == {"img": "hidden", "feat": "hidden", "match": "hidden"}
    assert body["allowed_node_types"] == [] and body["hints"] == [] and body["instructions_md"] == ""
    assert body["weights"] == {"structure": 40, "result": 60}
    assert "reference_results" not in body


@pytest.mark.parametrize("kind", ["other teacher", "public", "official", "deleted", "missing"])
def test_other_templates_cannot_be_an_answer(env, kind):
    if kind == "missing":
        template = 9999
    else:
        template = make_template(env, "b" if kind == "other teacher" else "a",
                                 visibility="public" if kind == "public" else "private")
    if kind == "official":
        with Session(env["engine"]) as db:
            db.get(Template, template).is_official = True
            db.commit()
    if kind == "deleted":
        assert env["login"]("a").delete(f"/api/templates/{template}").status_code == 204

    response = set_answer(env, template)

    assert response.status_code == 404 and response.json() == {"detail": "Template not found"}
    assert stored(env) == []


def test_admin_may_use_the_teachers_private_template(env):
    assert set_answer(env, make_template(env, "a"), "admin").status_code == 200


def test_another_teacher_cannot_put_their_template_on_this_lesson(env):
    assert set_answer(env, make_template(env, "b"), "b").status_code == 403


@pytest.mark.parametrize("who, expected", [("learner", 403), ("outsider", 403), ("b", 403), (None, 401)])
def test_manager_endpoints_refuse_everyone_else(env, who, expected):
    with_answer(env)
    template = make_template(env)

    assert set_answer(env, template, who).status_code == expected
    assert update(env, who, instructions_md="x").status_code == expected
    assert env["login"](who).delete(base(env)).status_code == expected
    assert stored(env)[0].version == 1 and stored(env)[0].deleted_at is None


def test_manager_endpoints_hide_a_draft_course(env):
    with_answer(env)
    set_course(env["engine"], env["course"], status="draft")

    assert update(env, "b", instructions_md="x").status_code == 404
    assert env["login"]("outsider").delete(base(env)).status_code == 404


@pytest.mark.parametrize("who", ["outsider", "b", None])
def test_only_managers_and_enrolled_learners_read(env, who):
    with_answer(env)

    assert view(env, who).status_code == 404


def test_a_cancelled_enrollment_reads_nothing(env):
    with_answer(env)
    update(env, hints=["h1"])
    env["login"]("learner").post(f"/api/courses/{env['course']}/unenroll")

    assert view(env, "learner").status_code == 404
    assert env["login"]("learner").post(f"{base(env)}/hints/next", json={}).status_code == 404


def test_an_archived_course_still_opens_for_its_learner(env):
    with_answer(env)
    set_course(env["engine"], env["course"], status="archived")

    assert view(env, "learner").status_code == 200


def test_without_an_activity_everything_but_the_answer_is_404(env):
    assert view(env).status_code == 404
    assert view(env, "learner").status_code == 404
    assert update(env, instructions_md="x").status_code == 404
    assert env["login"]("a").delete(base(env)).status_code == 404


# ---- the copy ----

def test_the_answer_survives_changes_to_and_deletion_of_the_template(env):
    template = make_template(env)
    first = set_answer(env, template).json()["answer_workflow"]
    changed = answer_workflow()
    changed["nodes"][1]["data"]["payload"]["params"]["nfeatures"] = 1
    assert env["login"]("a").patch(f"/api/templates/{template}", json={"workflow": changed}).status_code == 200
    assert view(env).json()["answer_workflow"] == first

    assert env["login"]("a").delete(f"/api/templates/{template}").status_code == 204

    assert view(env).json()["answer_workflow"] == first
    assert [item["id"] for item in first["nodes"]] == ["img", "feat", "match"]


def run_results() -> dict:
    """Keys a run leaves in a node's payload."""
    return {"json": {"keypoints": [1]}, "json_path": "/srv/outputs/RUNJSON.json", "result": {"image": "/static/RUN.jpg"},
            "result_image_url": "/static/RUNPREVIEW.jpg", "vis_url": "/static/RUNVIS.jpg", "num_keypoints": 500,
            "output": {"x": 1}, "training_progress": {"job_id": "JOB123"}, "best_model_path": "/srv/RUNBEST.pt"}


def test_only_settings_and_inputs_are_copied_and_the_template_is_untouched(env):
    source = {
        "version": 1,
        "nodes": [
            node("img", "image-input", name="a.png", url="/static/uploads/a.png", path="/static/uploads/a.png",
                 width=4, height=5, **{k: v for k, v in run_results().items()}),
            node("multi", "multi-image-input",
                 dataset_images=[{"name": "m0", "path": "/static/uploads/m0.png", "url": "/static/uploads/m0.png"}],
                 **run_results()),
            node("data", "yolo-dataset", class_names="cat, dog",
                 annotations_by_image={"/static/uploads/m0.png": [{"class_id": 0, "x": 0.1}]},
                 dataset_yaml="/srv/RUNDATA.yaml", **run_results()),
            node("train", "yolo-train", params={"epochs": 20}, **run_results()),
            node("cls", "classification-evaluation", params={"image_size": 640}, evaluation_input_mode="file",
                 evaluation_input={"y_true": [1], "y_pred": [1]}, evaluation_input_name="y.json",
                 evaluation_result={"accuracy": 1}, **run_results()),
        ],
        "edges": [dict(edge("img", "train"), animated=True, data={"x": 1}), edge("img", "ghost")],
    }
    source["nodes"][3]["data"].update(status="success", description="RUNDESCRIPTION", jobId="JOB456")
    source["nodes"][3].update(selected=True, width=200)
    template = make_template(env, workflow=source)

    body = set_answer(env, template).json()

    payloads = {item["id"]: item["data"]["payload"] for item in body["answer_workflow"]["nodes"]}
    assert {node_id: sorted(payload) for node_id, payload in payloads.items()} == {
        "img": ["height", "name", "path", "url", "width"],
        "multi": ["dataset_images"],
        "data": ["annotations_by_image", "class_names"],
        "train": ["params"],
        "cls": ["evaluation_input", "evaluation_input_mode", "evaluation_input_name", "params"],
    }
    assert payloads["train"]["params"] == {"epochs": 20}
    dumped = json.dumps(body["answer_workflow"])
    for leftover in ("RUN", "JOB123", "JOB456", "status", "selected", "animated", "ghost"):
        assert leftover not in dumped, leftover
    assert all(set(item) == {"id", "type", "data", "position"} for item in body["answer_workflow"]["nodes"])
    with Session(env["engine"]) as db:
        assert db.get(Template, template).workflow == source


@pytest.mark.parametrize("data_params, payload_params, expected", [
    ({"nfeatures": 7}, None, {"nfeatures": 7}),  # only the old place: moved
    ({"nfeatures": 7}, {"nfeatures": 9}, {"nfeatures": 9}),  # the runners read payload.params first
])
def test_parameters_end_up_in_payload_params(env, data_params, payload_params, expected):
    workflow = {"version": 1, "nodes": [node("feat", "sift")], "edges": []}
    workflow["nodes"][0]["data"]["params"] = data_params
    if payload_params:
        workflow["nodes"][0]["data"]["payload"]["params"] = payload_params

    [copied] = with_answer(env, workflow)["answer_workflow"]["nodes"]

    assert copied["data"]["payload"] == {"params": expected}
    assert "params" not in copied["data"]


def test_input_refs_list_every_input_file(env):
    workflow = {
        "version": 1,
        "nodes": [
            node("one", "image-input", url="/static/samples/1.png"),
            node("two", "image-input", url="http://localhost:8000/static/uploads/b.png", path="/static/uploads/b.png"),
            node("same", "image-input", url="/static/uploads/c.png", path="/static/uploads/c.png"),
            node("multi", "multi-image-input", dataset_images=[{"url": "/static/uploads/m0.png"},
                                                               {"path": "/static/uploads/m1.png"}]),
            node("cls", "classification-evaluation", evaluation_input={"y_true": [1], "y_pred": [0]}),
            node("cls-yolo", "classification-evaluation", evaluation_input_mode="yolo"),
        ],
        "edges": [],
    }

    refs = with_answer(env, workflow)["input_refs"]

    assert [(ref["node_id"], ref["key"], ref["url"]) for ref in refs] == [
        ("one", "url", "/static/samples/1.png"),
        ("two", "url", "http://localhost:8000/static/uploads/b.png"),
        ("two", "path", "/static/uploads/b.png"),
        ("same", "url", "/static/uploads/c.png"),
        ("multi", "dataset_images[0]", "/static/uploads/m0.png"),
        ("multi", "dataset_images[1]", "/static/uploads/m1.png"),
        ("cls", "evaluation_input", None),
    ]


@pytest.mark.parametrize("nodes, unsupported", [
    ([], None),
    ([node("a", "clahe"), node("b", "sift"), node("c", "unet"), node("d", "made-up")], ["clahe", "made-up", "unet"]),
    ([node("a", "sift"), node("a", "orb")], None),
    ([{"type": "sift", "data": {}}], None),
])
def test_an_unusable_workflow_is_422(env, nodes, unsupported):
    template = make_template(env, workflow={"version": 1, "nodes": nodes, "edges": []})

    response = set_answer(env, template)

    assert response.status_code == 422, response.text
    assert response.json()["detail"].get("unsupported_types") == unsupported
    assert stored(env) == []


# ---- updating the answer ----

def test_a_new_answer_keeps_settings_of_the_same_nodes_and_hides_the_rest(env):
    with_answer(env)
    update(env, node_states={"img": "locked", "feat": "editable", "match": "locked"},
           tolerances={"feat": 5, "match": 40}, allowed_node_types=["orb"], instructions_md="Do it")
    with Session(env["engine"]) as db:
        row = db.scalar(select(LessonActivity))
        row.reference_status, row.reference_results = "done", {"feat": {"num_keypoints": 500}}
        db.commit()
    changed = answer_workflow()
    del changed["nodes"][2]  # "match" is gone
    changed["nodes"].append(node("new", "orb"))
    changed["edges"] = [edge("img", "feat")]

    body = set_answer(env, make_template(env, workflow=changed)).json()

    assert (body["version"], body["reference_status"]) == (2, "pending")
    assert body["node_states"] == {"img": "locked", "feat": "editable", "new": "hidden"}
    assert body["tolerances"] == {"feat": 5}
    assert body["allowed_node_types"] == ["orb"] and body["instructions_md"] == "Do it"
    assert len(stored(env)) == 1
    with env["engine"].connect() as connection:  # SQL NULL, not the JSON text "null"
        assert connection.execute(text("SELECT count(*) FROM lesson_activities WHERE reference_results IS NULL")).scalar() == 1


def test_a_reused_id_with_another_type_goes_back_to_hidden(env):
    with_answer(env)
    update(env, node_states={"img": "locked", "feat": "locked"}, tolerances={"feat": 5})
    changed = answer_workflow()
    changed["nodes"][1] = node("feat", "flannmatcher", "SECRET")

    body = set_answer(env, make_template(env, workflow=changed)).json()

    assert body["node_states"]["feat"] == "hidden" and body["node_states"]["img"] == "locked"
    assert body["tolerances"] == {}
    assert "SECRET" not in view(env, "learner").text


# ---- settings ----

def test_every_setting_can_be_changed_without_a_new_version(env):
    with_answer(env)
    fields = {
        "node_states": {"img": "locked"}, "allowed_node_types": ["sift", "flannmatcher"], "instructions_md": "# โจทย์",
        "hints": ["  หนึ่ง  ", "สอง"], "weights": {"structure": 30, "result": 70}, "tolerances": {"feat": 0, "match": 100},
        "score_bands": [[90, 20], [50.5, 7.5], [0, 0]], "max_score": 20, "timeout_minutes": 30,
    }

    body = update(env, **fields).json()

    assert body["version"] == 1
    assert body["node_states"] == {"img": "locked", "feat": "hidden", "match": "hidden"}
    assert body["hints"] == ["หนึ่ง", "สอง"]
    for field in ("allowed_node_types", "instructions_md", "weights", "tolerances", "score_bands", "max_score",
                  "timeout_minutes"):
        assert body[field] == fields[field], field


def test_a_node_left_out_of_node_states_goes_back_to_hidden(env):
    with_answer(env)
    update(env, node_states={"img": "locked", "feat": "locked"})

    assert update(env, node_states={"feat": "editable"}).json()["node_states"] == {
        "img": "hidden", "feat": "editable", "match": "hidden"}


def test_null_resets_score_bands_max_score_and_timeout(env):
    with_answer(env)
    update(env, score_bands=[[50, 3]], max_score=5, timeout_minutes=9)

    body = update(env, score_bands=None, max_score=None, timeout_minutes=None).json()

    assert (body["score_bands"], body["max_score"], body["timeout_minutes"]) == (None, None, None)
    assert (body["effective_score_bands"], body["effective_max_score"]) == ([[85, 10], [70, 8], [50, 5]], 10)
    with env["engine"].connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM lesson_activities WHERE score_bands IS NULL")).scalar() == 1


@pytest.mark.parametrize("fields", [
    {"node_states": {"nope": "locked"}}, {"node_states": {"img": "visible"}}, {"node_states": None},
    {"node_states": ["img"]},
    {"allowed_node_types": ["clahe"]}, {"allowed_node_types": ["sift", "sift"]}, {"allowed_node_types": "sift"},
    {"allowed_node_types": None},
    {"instructions_md": "x" * 20001}, {"instructions_md": None},
    {"hints": ["ok", "   "]}, {"hints": ["x" * 1001]}, {"hints": ["h"] * 11}, {"hints": [1]}, {"hints": None},
    {"weights": {"structure": 50, "result": 60}}, {"weights": {"structure": -10, "result": 110}},
    {"weights": {"structure": 100}}, {"weights": {"structure": "40", "result": 60}},
    {"weights": {"structure": 40, "result": 60, "other": 0}}, {"weights": None},
    {"tolerances": {"nope": 5}}, {"tolerances": {"img": -1}}, {"tolerances": {"img": 101}},
    {"tolerances": {"img": True}}, {"tolerances": None},
    {"score_bands": []}, {"score_bands": [[50, 5], [70, 8]]}, {"score_bands": [[70, 8], [70, 5]]},
    {"score_bands": [[101, 5]]}, {"score_bands": [[-1, 5]]}, {"score_bands": [[50, -1]]}, {"score_bands": [[50, 11]]},
    {"score_bands": [[50]]}, {"score_bands": [[50, 1, 2]]}, {"score_bands": [[p, 1] for p in range(99, 88, -1)]},
    {"max_score": 0}, {"max_score": 101}, {"max_score": 1.5}, {"max_score": "10"},
    {"max_score": 5},  # the default bands go up to 10
    {"score_bands": [[50, 30]], "max_score": 20},
    {"timeout_minutes": 0}, {"timeout_minutes": 31}, {"timeout_minutes": True},
    {"version": 5}, {"reference_status": "done"}, {"answer_workflow": {}},
], ids=lambda value: json.dumps(value)[:50])
def test_invalid_settings_are_422_and_change_nothing(env, fields):
    with_answer(env)
    before = view(env).json()

    response = update(env, **fields)

    assert response.status_code == 422, response.text
    assert view(env).json() == before


def test_lowering_max_score_below_stored_bands_is_422(env):
    with_answer(env)
    update(env, score_bands=[[50, 20]], max_score=20)

    assert update(env, max_score=15).status_code == 422


def test_effective_tolerances_follow_the_node_type_unless_set(env):
    workflow = {"version": 1, "edges": [], "nodes": [
        node("s", "sift"), node("f", "flannmatcher"), node("b", "bfmatcher"), node("t", "yolo-train")]}
    body = with_answer(env, workflow)
    assert body["effective_tolerances"] == {"s": 10, "f": 25, "b": 10, "t": 15}

    assert update(env, tolerances={"f": 3}).json()["effective_tolerances"] == {"s": 10, "f": 3, "b": 10, "t": 15}


@pytest.mark.parametrize("epochs, limit", [(20, 23), (10, 12), (100, 115), (1, 2), ("40", 46), (None, 12), ("", 12),
                                           ("many", None)])
def test_epoch_limit(env, epochs, limit):
    params = {} if epochs is None else {"epochs": epochs}
    workflow = {"version": 1, "edges": [], "nodes": [node("t", "yolo-train", params=params),
                                                    node("t2", "yolo-train", params={"epochs": 900})]}
    assert with_answer(env, workflow)["epoch_limit"] == limit
    assert view(env, "learner").json()["epoch_limit"] == limit


def test_no_yolo_train_means_no_epoch_limit(env):
    with_answer(env)

    assert view(env, "learner").json()["epoch_limit"] is None


def test_warnings_list_hidden_types_missing_from_the_library(env):
    with_answer(env)
    assert update(env, node_states={"img": "locked"}).json()["warnings"] == ["flannmatcher", "sift"]
    assert update(env, allowed_node_types=["sift"]).json()["warnings"] == ["flannmatcher"]
    assert update(env, allowed_node_types=["sift", "flannmatcher"]).json()["warnings"] == []


# ---- the learner view must not leak the answer ----

SECRETS = [
    "secret-matcher-id", "flannmatcher", "SECRET-MATCHER-LABEL", "0.123456",
    "secret-img-id", "SECRET-photo.png", "SECRET-photo-url", "secret-multi-id", "multi-image-input",
    "SECRET-dataset-image", "secret-data-id", "yolo-dataset", "SECRET-class", "0.777777", "SECRET-annotated",
    "secret-cls-id", "classification-evaluation", "987654321", "SECRET-ytrue.json", "secret-train-id", "yolo-train",
    "SECRET-edge", "SECRET-handle", "SECRET-HINT", "SECRET-REFERENCE", "33.333",
]


def secret_workflow() -> dict:
    return {
        "version": 1,
        "nodes": [
            node("shown-feat", "sift", "Shown SIFT", params={"nfeatures": 11}),
            node("shown-orb", "orb", "Shown ORB", params={"nfeatures": 22}),
            node("secret-matcher-id", "flannmatcher", "SECRET-MATCHER-LABEL", params={"lowe_ratio": 0.123456}),
            node("secret-img-id", "image-input", name="SECRET-photo.png", url="/static/uploads/SECRET-photo-url.png"),
            node("secret-multi-id", "multi-image-input",
                 dataset_images=[{"url": "/static/uploads/SECRET-dataset-image.png"}]),
            node("secret-data-id", "yolo-dataset", class_names="SECRET-class",
                 annotations_by_image={"/static/uploads/SECRET-annotated.png": [{"class_id": 0, "x": 0.777777}]}),
            node("secret-cls-id", "classification-evaluation", evaluation_input={"y_true": [987654321], "y_pred": [0]},
                 evaluation_input_name="SECRET-ytrue.json"),
            node("secret-train-id", "yolo-train", params={"epochs": 20}),
        ],
        "edges": [
            {"id": "SECRET-edge-visible", "source": "shown-feat", "target": "shown-orb"},
            {"id": "SECRET-edge-1", "source": "shown-feat", "target": "secret-matcher-id", "targetHandle": "SECRET-handle"},
            {"id": "SECRET-edge-2", "source": "secret-img-id", "target": "shown-feat", "sourceHandle": "SECRET-handle"},
            {"id": "SECRET-edge-3", "source": "secret-multi-id", "target": "secret-data-id"},
        ],
    }


def all_keys(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | set().union(*map(all_keys, value.values()))
    if isinstance(value, list):
        return set().union(set(), *map(all_keys, value))
    return set()


def test_the_learner_view_says_nothing_about_hidden_nodes(env):
    with_answer(env, secret_workflow())
    assert update(env, node_states={"shown-feat": "locked", "shown-orb": "editable"}, allowed_node_types=["bfmatcher"],
                  instructions_md="Find the features", hints=["SECRET-HINT"], weights={"structure": 33, "result": 67},
                  tolerances={"secret-matcher-id": 33.333}).status_code == 200
    with Session(env["engine"]) as db:
        row = db.scalar(select(LessonActivity))
        row.reference_results = {"secret-matcher-id": "SECRET-REFERENCE"}
        db.commit()
    manager = view(env).text
    assert all(secret in manager for secret in SECRETS if secret != "SECRET-REFERENCE")  # the sentinels are real

    response = view(env, "learner")

    assert response.status_code == 200
    body = response.json()
    dumped = json.dumps(body, ensure_ascii=False)
    for secret in SECRETS:
        assert secret not in dumped and secret not in response.text, secret
    assert not all_keys(body) & {"weights", "tolerances", "reference_results", "hints", "answer_workflow", "input_refs",
                                 "node_states", "source_template_id", "warnings"}
    assert set(body) == {"role", "lesson_id", "version", "instructions_md", "instructions_html", "hint_count", "allowed_node_types",
                         "starter_workflow", "epoch_limit", "max_score", "score_bands", "criteria"}
    assert (body["role"], body["hint_count"], body["epoch_limit"], body["max_score"]) == ("learner", 1, 23, 10)
    starter = body["starter_workflow"]
    assert [(item["id"], item["data"]["lesson_state"]) for item in starter["nodes"]] == [
        ("shown-feat", "locked"), ("shown-orb", "editable")]
    assert starter["nodes"][0]["data"]["payload"] == {"params": {"nfeatures": 11}}
    assert starter["edges"] == [{"id": "lesson-edge-1", "source": "shown-feat", "target": "shown-orb"}]


def test_with_every_node_hidden_the_learner_starts_empty(env):
    with_answer(env, secret_workflow())

    body = view(env, "learner").json()

    assert body["starter_workflow"] == {"version": 1, "nodes": [], "edges": []}
    assert body["allowed_node_types"] == []


def test_an_unknown_stored_state_stays_hidden(env):
    with_answer(env)
    with Session(env["engine"]) as db:
        db.scalar(select(LessonActivity)).node_states = {"img": "shown?", "feat": None}
        db.commit()

    assert view(env, "learner").json()["starter_workflow"]["nodes"] == []


def test_building_the_starter_does_not_change_the_stored_answer(env):
    with_answer(env)
    update(env, node_states={"img": "locked"})
    view(env, "learner")

    assert "lesson_state" not in json.dumps(stored(env)[0].answer_workflow)


# ---- hints ----

def next_hint(env, opened: int, who: str | None = "learner"):
    return env["login"](who).post(f"{base(env)}/hints/next", json={"opened": opened})


def test_hints_open_one_at_a_time_and_asking_past_the_end_is_not_an_error(env):
    with_answer(env)
    update(env, hints=["one", "two", "three"])
    opened, seen = 0, []
    for _ in range(5):
        body = next_hint(env, opened).json()
        opened = body["opened"]
        seen.append((body["index"], body["hint"], body["opened"], body["total"]))

    assert seen == [(0, "one", 1, 3), (1, "two", 2, 3), (2, "three", 3, 3), (2, "three", 3, 3), (2, "three", 3, 3)]
    assert next_hint(env, 99).json()["opened"] == 3
    # T5: the server counts in the learner's draft, so a client that claims fewer gets nothing back
    assert next_hint(env, 0).json() == {"index": 2, "hint": "three", "opened": 3, "total": 3}
    assert next_hint(env, -1).status_code == 422


@pytest.mark.parametrize("who, expected", [("a", 404), ("admin", 404), ("outsider", 404), (None, 401)])
def test_only_an_enrolled_learner_opens_hints(env, who, expected):
    with_answer(env)
    update(env, hints=["one"])

    assert next_hint(env, 0, who).status_code == expected


def test_no_hints_is_404(env):
    with_answer(env)

    assert next_hint(env, 0).status_code == 404


# ---- delete ----

def test_delete_is_soft_and_a_new_activity_starts_clean(env):
    with_answer(env)
    update(env, instructions_md="old", node_states={"img": "locked"})

    response = env["login"]("a").delete(base(env))

    assert response.status_code == 200 and response.json() == {"submission_count": 0}
    assert view(env).status_code == 404 and view(env, "learner").status_code == 404
    again = with_answer(env)
    assert (again["version"], again["instructions_md"], again["node_states"]["img"]) == (1, "", "hidden")
    old, new = stored(env)  # the deleted one is kept for the trash
    assert old.deleted_at is not None and old.instructions_md == "old" and new.deleted_at is None


@pytest.mark.parametrize("what", ["lesson", "course"])
def test_every_endpoint_is_404_after_the_lesson_or_course_is_deleted(env, what):
    template = with_answer(env)["source_template_id"]
    update(env, hints=["one"])
    admin = env["login"]("admin")
    if what == "lesson":
        assert admin.delete(f"/api/lessons/{env['lesson']}").status_code == 204
    else:
        assert admin.request("DELETE", f"/api/courses/{env['course']}", json={"reason": "x"}).status_code == 204

    for who in ("admin", "a", "learner"):
        assert view(env, who).status_code == 404
    assert set_answer(env, template).status_code == 404
    assert update(env, instructions_md="x").status_code == 404
    assert env["login"]("a").delete(base(env)).status_code == 404
    assert next_hint(env, 0).status_code == 404
    assert stored(env)[0].deleted_at is None  # the activity itself is not touched


# ---- lesson responses and audit ----

def lesson_activity_in_responses(env, who: str) -> list:
    client = env["login"](who)
    single = client.get(f"/api/lessons/{env['lesson']}").json()
    return [client.get(f"/api/courses/{env['course']}/lessons").json()[0].get("activity"),
            single["lesson"].get("activity")]


def test_lesson_responses_carry_only_a_summary(env):
    assert lesson_activity_in_responses(env, "a") == [None, None]
    with_answer(env)

    summary = {"exists": True, "version": 1, "reference_status": "pending"}
    for who in ("a", "admin", "learner"):
        assert lesson_activity_in_responses(env, who) == [summary, summary], who
    # someone who cannot read the lesson learns nothing about its Lab
    assert lesson_activity_in_responses(env, "outsider") == [None, None]

    set_answer(env, make_template(env))  # the same answer: no new version (Q137)
    assert lesson_activity_in_responses(env, "learner")[0]["version"] == 1
    patched = env["login"]("a").patch(f"/api/lessons/{env['lesson']}", json={"title": "New"})
    assert patched.json()["activity"]["version"] == 1
    env["login"]("a").delete(base(env))
    assert lesson_activity_in_responses(env, "learner") == [None, None]


def test_the_three_actions_are_audited(env):
    template = make_template(env)
    set_answer(env, template)
    update(env, instructions_md="x", timeout_minutes=3)
    update(env, instructions_md="x")  # nothing changed: nothing logged
    env["login"]("a").delete(base(env))

    with Session(env["engine"]) as db:
        logs = db.scalars(select(AuditLog).where(AuditLog.action.like("activity.%")).order_by(AuditLog.id)).all()
        found = [(log.action, log.target_type, log.actor_id, log.details) for log in logs]
    teacher = env["users"]["a"].id
    assert found == [
        ("activity.answer_update", "lesson_activity", teacher, {"template_id": template, "version": 1}),
        ("activity.update", "lesson_activity", teacher, {"fields": ["instructions_md", "timeout_minutes"]}),
        ("activity.delete", "lesson_activity", teacher, {"version": 1}),
    ]


def test_system_defaults():
    assert (activities.DEFAULT_SCORE_BANDS, activities.DEFAULT_MAX_SCORE) == ([[85, 10], [70, 8], [50, 5]], 10)
    assert (activities.DEFAULT_TOLERANCE, activities.TRAINING_TOLERANCE, activities.EPOCH_ALLOWANCE) == (10, 15, 1.15)
    assert activities.MATCHER_TOLERANCE == {"flannmatcher": 25}


def test_the_copy_never_shares_objects_with_the_source():
    source = answer_workflow()
    original = copy.deepcopy(source)
    answer = activities.answer_from_workflow(source)
    answer["nodes"][1]["data"]["payload"]["params"]["nfeatures"] = -1
    answer["nodes"][0]["position"]["x"] = -1

    assert source == original


def test_a_regular_template_cannot_be_an_answer(env):
    template = make_template(env, kind="regular")

    response = set_answer(env, template)

    assert response.status_code == 422
    assert response.json()["detail"]["message"] == "ใช้ได้เฉพาะเฉลยที่สร้างจากบทนี้"
    assert stored(env) == []


def test_a_lesson_answer_template_of_another_lesson_cannot_be_used_here(env):
    other_lesson = env["login"]("a").post(f"/api/courses/{env['course']}/lessons").json()["id"]
    template = make_template(env, lesson_id=other_lesson)

    response = set_answer(env, template)

    assert response.status_code == 422
    assert response.json()["detail"]["message"] == "ใช้ได้เฉพาะเฉลยที่สร้างจากบทนี้"


def test_activity_html_is_sanitized_on_write(env):
    from test_courses_api import DIRTY_HTML, assert_clean

    with_answer(env)
    body = update(env, instructions_html=DIRTY_HTML).json()
    assert_clean(body["instructions_html"])
    assert_clean(view(env).json()["instructions_html"])
    assert update(env, instructions_html="x" * 100001).status_code == 422


def test_activity_html_instructions_reach_enrolled_learner_only(env):
    with_answer(env)
    update(env, instructions_html="<p>secret</p>")
    assert view(env, "learner").json()["instructions_html"] == "<p>secret</p>"
    for who in ("outsider", "b", None):
        response = view(env, who)
        assert response.status_code in (401, 403, 404) and "secret" not in response.text
