"""YOLO training jobs kept in the database, who may see them, and the epoch ceiling of a lesson (todo T5)."""
import os
import threading
import time

os.environ["AUTO_CREATE_TABLES"] = "false"

import pytest
from sqlalchemy.orm import Session

from server.algos.detection import yolo_adapter
from server.main import app
from server.models import TrainingJob
from server.routers import detection
from test_lesson_activities import env, make_template, node, set_answer, update  # noqa: F401 (env is a fixture)
from test_templates_api import add_user, authenticate, make_client

# The keys of each snapshot before T5 (when jobs lived in a dict), written down from that code:
# the web app reads these, so they must not change.
QUEUED_KEYS = {"job_id", "status", "current_epoch", "total_epochs", "progress", "message"}
OLD_SHAPES = {
    "queued": QUEUED_KEYS,
    "running+cancel": QUEUED_KEYS | {"cancel_requested"},
    "success": QUEUED_KEYS | {"result"},
    "fault": QUEUED_KEYS | {"error"},
}


@pytest.fixture(autouse=True)
def fake_dataset(monkeypatch):
    monkeypatch.setattr(detection, "require_dataset_yaml", lambda value: value)
    monkeypatch.setattr(yolo_adapter, "_resolve_model", lambda value: value)


def start(env, who="a", **body):
    return env["login"](who).post("/api/detection/train/start", json={"dataset_yaml": "data.yaml", **body})


def job_of(env, job_id, who="a"):
    return env["login"](who).get(f"/api/detection/train/jobs/{job_id}")


def wait_for(env, job_id, who="a", done=("success", "fault", "canceled")):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        body = job_of(env, job_id, who).json()
        if body["status"] in done:
            return body
        time.sleep(0.02)
    raise AssertionError(f"job still {body['status']}")


def train_lab(env, epochs=10):
    """A lesson whose answer trains for `epochs`: learners may train up to ceil(epochs * 1.15)."""
    set_answer(env, make_template(env, workflow={
        "version": 1,
        "nodes": [node("t", "yolo-train", params={"epochs": epochs})],
        "edges": [],
    })).json()


def test_a_free_lab_job_runs_to_success_with_the_same_response_keys(env, monkeypatch):
    release = threading.Event()

    def fake_train(**kwargs):
        kwargs["on_progress"](1, kwargs["epochs"])
        release.wait(5)
        return {"status": "success", "best_model_path": "/tmp/best.pt"}

    monkeypatch.setattr(yolo_adapter, "train", fake_train)
    started = start(env, epochs=250)  # the free Lab keeps its 1-300 range
    assert started.status_code == 200, started.text
    job_id = started.json()["job_id"]
    try:
        assert set(started.json()) == QUEUED_KEYS
        running = wait_for(env, job_id, done=("running",))
        while running["current_epoch"] < 1:
            running = job_of(env, job_id).json()
        assert set(running) == QUEUED_KEYS and running["progress"] == round(1 / 250 * 100, 1)
    finally:
        release.set()
    done = wait_for(env, job_id)
    assert done["status"] == "success" and set(done) == OLD_SHAPES["success"]
    assert done["result"]["best_model_path"] == "/tmp/best.pt" and done["progress"] == 100.0
    assert start(env, epochs=301).status_code == 422


def test_a_failed_job_is_fault_with_the_reason(env, monkeypatch):
    def broken(**kwargs):
        raise RuntimeError("no GPU")

    monkeypatch.setattr(yolo_adapter, "train", broken)
    done = wait_for(env, start(env).json()["job_id"])

    assert done["status"] == "fault" and set(done) == OLD_SHAPES["fault"]
    assert done["error"] == "no GPU" == done["message"]


def test_cancel_still_works(env, monkeypatch):
    def slow(**kwargs):
        while not kwargs["should_cancel"]():
            time.sleep(0.01)
        raise yolo_adapter.TrainingCanceled()

    monkeypatch.setattr(yolo_adapter, "train", slow)
    job_id = start(env).json()["job_id"]
    wait_for(env, job_id, done=("running",))

    cancelled = env["login"]("a").post(f"/api/detection/train/jobs/{job_id}/cancel").json()
    assert set(cancelled) <= OLD_SHAPES["running+cancel"] | {"status"} and cancelled["cancel_requested"] is True

    done = wait_for(env, job_id)
    assert done["status"] == "canceled" and done["cancel_requested"] is True
    assert env["login"]("a").post(f"/api/detection/train/jobs/{job_id}/cancel").json()["status"] == "canceled"


def test_only_the_owner_or_an_admin_sees_or_cancels_a_job(env, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(yolo_adapter, "train", lambda **kwargs: release.wait(5) and {"status": "success"})
    job_id = start(env, who="learner").json()["job_id"]
    try:
        for who in ("a", "outsider", "b"):
            assert job_of(env, job_id, who).status_code == 404
            assert env["login"](who).post(f"/api/detection/train/jobs/{job_id}/cancel").status_code == 404
        assert job_of(env, "nothing").status_code == 404
        assert job_of(env, "nothing").json() == job_of(env, job_id, "a").json()  # the same 404 text
        assert job_of(env, job_id, "learner").status_code == 200
        assert job_of(env, job_id, "admin").status_code == 200
        assert job_of(env, job_id, None).status_code == 401
    finally:
        release.set()
    wait_for(env, job_id, "learner")


def test_the_job_is_in_the_database_and_outlives_the_app(env, monkeypatch):
    monkeypatch.setattr(yolo_adapter, "train", lambda **kwargs: {"status": "success", "n": 1})
    job_id = start(env, who="learner", epochs=3).json()["job_id"]
    wait_for(env, job_id, "learner")

    with Session(env["engine"]) as db:
        row = db.query(TrainingJob).one()
        assert (row.job_id, row.user_id, row.epochs, row.lesson_id) == (job_id, env["users"]["learner"].id, 3, None)

    with make_client(env["engine"]) as fresh:  # a new app on the same database
        authenticate(fresh, env["users"]["learner"].id)
        again = fresh.get(f"/api/detection/train/jobs/{job_id}").json()
    assert again["status"] == "success" and again["result"]["n"] == 1


def test_a_job_left_running_becomes_fault_when_the_server_starts(env):
    with Session(env["engine"]) as db:
        db.add_all([
            TrainingJob(job_id="stuck-running", user_id=env["users"]["a"].id, status="running", epochs=3),
            TrainingJob(job_id="stuck-queued", user_id=env["users"]["a"].id, status="queued", epochs=3),
            TrainingJob(job_id="finished", user_id=env["users"]["a"].id, status="success", epochs=3),
        ])
        db.commit()

    with make_client(env["engine"]) as fresh:
        authenticate(fresh, env["users"]["a"].id)
        stuck = fresh.get("/api/detection/train/jobs/stuck-running").json()
        queued = fresh.get("/api/detection/train/jobs/stuck-queued").json()
        finished = fresh.get("/api/detection/train/jobs/finished").json()

    for job in (stuck, queued):
        assert job["status"] == "fault"  # not "failed": the web app does not know that name
        assert job["message"] == job["error"] == "server เริ่มใหม่ระหว่างเทรน กรุณาเทรนใหม่"
        assert set(job) == OLD_SHAPES["fault"]
    assert finished["status"] == "success"


# ---- the epoch ceiling of a lesson ----

def test_epochs_over_the_ceiling_are_422_with_the_limit(env, monkeypatch):
    monkeypatch.setattr(yolo_adapter, "train", lambda **kwargs: {"status": "success"})
    train_lab(env, epochs=10)  # ceiling 12

    over = start(env, who="learner", epochs=13, lesson_id=env["lesson"])
    assert over.status_code == 422
    assert over.json()["detail"] == {"message": "epoch เกินเพดานของบทนี้", "limit": 12}

    ok = start(env, who="learner", epochs=12, lesson_id=env["lesson"])
    assert ok.status_code == 200
    wait_for(env, ok.json()["job_id"], "learner")
    with Session(env["engine"]) as db:
        assert db.query(TrainingJob).one().lesson_id == env["lesson"]


def test_a_lesson_without_yolo_train_cannot_train(env):
    set_answer(env, make_template(env))  # SIFT and FLANN only

    response = start(env, who="learner", epochs=1, lesson_id=env["lesson"])

    assert response.status_code == 422 and response.json()["detail"] == "บทนี้ไม่มีการเทรน"


def test_someone_not_enrolled_gets_404_before_any_ceiling_is_mentioned(env):
    train_lab(env)

    for who in ("outsider", "b"):
        response = start(env, who=who, epochs=50, lesson_id=env["lesson"])
        assert response.status_code == 404 and "limit" not in response.text
    assert start(env, who="learner", epochs=50, lesson_id=987654).status_code == 404


def test_a_lesson_with_no_lab_is_404(env):
    assert start(env, who="learner", epochs=1, lesson_id=env["lesson"]).status_code == 404


def test_the_wait_for_result_route_does_not_take_a_lesson(env, monkeypatch):
    monkeypatch.setattr(yolo_adapter, "train", lambda **kwargs: {"status": "success"})
    train_lab(env)

    blocked = env["login"]("learner").post("/api/detection/train", json={"dataset_yaml": "data.yaml", "lesson_id": env["lesson"]})
    free = env["login"]("learner").post("/api/detection/train", json={"dataset_yaml": "data.yaml", "epochs": 200})

    assert blocked.status_code == 422
    assert free.status_code == 200 and free.json()["status"] == "success"
