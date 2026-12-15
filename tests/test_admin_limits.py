"""The admin settings added in todo D2: concurrency, training ceilings, template cover size.

Upload limits of files and lessons are in test_upload_api.py and test_lesson_assets.py; the
ranges and 403 are in test_admin_settings.py.
"""
import os
import threading
import time

os.environ["AUTO_CREATE_TABLES"] = "false"

import pytest
from sqlalchemy.orm import Session

from server import reference_runner
from server.algos.detection import yolo_adapter
from server.database import Base
from server.main import app
from server.models import PlatformSetting
from server.routers import detection
from server.routers import templates as templates_router
from server.slots import FifoSlots
from test_lesson_activities import env  # noqa: F401 (a fixture)
from test_templates_api import add_user, authenticate, make_client, make_engine, png_bytes
from test_training_jobs import fake_dataset, start, wait_for  # noqa: F401 (fake_dataset is a fixture)


def set_settings(engine, **values: int) -> None:
    with Session(engine) as db:
        for name, value in values.items():
            db.merge(PlatformSetting(key=name, value=value))
        db.commit()


def waits_for(count, started, seconds=5.0):
    deadline = time.monotonic() + seconds
    while len(started) < count and time.monotonic() < deadline:
        time.sleep(0.02)
    time.sleep(0.2)  # room for one too many
    return len(started)


# ---- FifoSlots


def test_slots_run_in_order_at_most_limit_at_a_time_and_follow_a_new_limit():
    from concurrent.futures import ThreadPoolExecutor

    limit, started, release = [1], [], threading.Event()
    pool = ThreadPoolExecutor(max_workers=4)
    slots = FifoSlots(pool, lambda: limit[0])
    futures = [slots.submit(lambda n=n: (started.append(n), release.wait(5))) for n in range(6)]
    try:
        assert waits_for(1, started) == 1 and started == [0]
        limit[0] = 3
        slots.changed()
        assert waits_for(3, started) == 3 and started == [0, 1, 2]
        limit[0] = 1  # lowered: the three running finish, nothing starts beside them
        slots.changed()
        assert waits_for(4, started, 0.5) == 3
    finally:
        release.set()
    for future in futures:
        future.result(timeout=10)
    assert started == [0, 1, 2, 3, 4, 5]  # the submit order, also after the pool was full
    pool.shutdown()


def test_a_job_that_raises_gives_its_slot_back():
    from concurrent.futures import ThreadPoolExecutor

    pool = ThreadPoolExecutor(max_workers=2)
    slots = FifoSlots(pool, lambda: 1)

    def boom():
        raise RuntimeError("x")

    with pytest.raises(RuntimeError):
        slots.submit(boom).result(timeout=5)
    assert slots.submit(lambda: "next").result(timeout=5) == "next"
    pool.shutdown()


# ---- YOLO training: concurrency and the ceilings of a free Lab


def gated_training(monkeypatch):
    """A fake training with one gate per job (named by its epochs). Jobs are let go one after
    another: the test database is one shared connection, and writes that meet on it get lost."""
    started, gates = [], {n: threading.Event() for n in (1, 2, 3)}

    def fake_train(**kwargs):
        started.append(kwargs["epochs"])
        gates[kwargs["epochs"]].wait(10)
        return {"status": "success", "best_model_path": "/tmp/best.pt"}

    monkeypatch.setattr(yolo_adapter, "train", fake_train)
    return started, gates


def test_one_training_runs_at_a_time_until_the_admin_allows_more(env, monkeypatch):
    started, gates = gated_training(monkeypatch)
    ids = [start(env, epochs=n).json()["job_id"] for n in (1, 2, 3)]
    try:
        assert waits_for(1, started) == 1  # the default: one at a time
        set_settings(env["engine"], yolo_train_concurrency=2)
        detection.train_slots.changed()
        assert waits_for(2, started) == 2
        set_settings(env["engine"], yolo_train_concurrency=4)
        detection.train_slots.changed()
        assert waits_for(3, started) == 3
    finally:
        for gate, job_id in zip(gates.values(), ids):
            gate.set()
            wait_for(env, job_id)
    assert started == [1, 2, 3]


def test_a_lowered_limit_does_not_cut_the_job_that_runs(env, monkeypatch):
    started, gates = gated_training(monkeypatch)
    set_settings(env["engine"], yolo_train_concurrency=2)
    first, second = (start(env, epochs=n).json()["job_id"] for n in (1, 2))
    try:
        assert waits_for(2, started) == 2
        set_settings(env["engine"], yolo_train_concurrency=1)
        detection.train_slots.changed()
        third = start(env, epochs=3).json()["job_id"]
        assert waits_for(3, started, 0.5) == 2  # waits for both
        gates[1].set()
        assert wait_for(env, first)["status"] == "success"
        assert waits_for(3, started, 0.5) == 2  # one is still running: the limit is now 1
        gates[2].set()
        assert wait_for(env, second)["status"] == "success"
        assert waits_for(3, started) == 3
    finally:
        for gate in gates.values():
            gate.set()
    assert wait_for(env, third)["status"] == "success"


@pytest.mark.parametrize("field, name, value", [("epochs", "train_epochs_max", 20),
                                                ("image_size", "train_image_size_max", 320),
                                                ("batch", "train_batch_max", 4)])
def test_a_lowered_ceiling_refuses_a_free_lab_request_above_it(env, monkeypatch, field, name, value):
    monkeypatch.setattr(yolo_adapter, "train", lambda **kwargs: {"status": "success", "best_model_path": "/tmp/b.pt"})
    set_settings(env["engine"], **{name: value})

    refused = start(env, **{field: value + 1})
    assert refused.status_code == 422 and str(value) in refused.json()["detail"]
    assert start(env, **{field: value}).status_code == 200
    assert env["login"]("a").post(  # the synchronous route has the same ceilings
        "/api/detection/train", json={"dataset_yaml": "data.yaml", field: value + 1}
    ).status_code in (400, 422)


def test_the_ceilings_are_the_old_ones_until_changed(env, monkeypatch):
    monkeypatch.setattr(yolo_adapter, "train", lambda **kwargs: {"status": "success", "best_model_path": "/tmp/b.pt"})
    assert start(env, epochs=300, image_size=1280, batch=128).status_code == 200
    for body in ({"epochs": 301}, {"image_size": 1281}, {"batch": 129}):
        assert start(env, **body).status_code == 422
    set_settings(env["engine"], train_epochs_max=1000, train_image_size_max=2560, train_batch_max=512)
    assert start(env, epochs=1000, image_size=2560, batch=512).status_code == 200
    assert start(env, epochs=1001).status_code == 422  # the most the admin may allow


def test_a_lowered_ceiling_stops_an_answer_run_that_trains_above_it(env):
    set_settings(env["engine"], train_epochs_max=5)
    request = detection.YOLOTrainReq(dataset_yaml="data.yaml", epochs=6)
    with pytest.raises(ValueError, match="epoch"):
        detection._check_train_caps(request)
    detection._check_train_caps(detection.YOLOTrainReq(dataset_yaml="data.yaml", epochs=5))


# ---- reference runs: concurrency


def test_reference_runs_follow_their_setting(env):
    started, release = [], threading.Event()
    set_settings(env["engine"], reference_concurrency=1)
    futures = [reference_runner.slots.submit(lambda n=n: (started.append(n), release.wait(10))) for n in range(3)]
    try:
        assert waits_for(1, started) == 1
        set_settings(env["engine"], reference_concurrency=3)
        reference_runner.slots.changed()
        assert waits_for(3, started) == 3
    finally:
        release.set()
    for future in futures:
        future.result(timeout=10)


# ---- template cover


def test_the_template_cover_limit_is_the_setting():
    engine = make_engine()
    Base.metadata.create_all(engine)
    owner = add_user(engine, "cover-owner", "cover-owner@example.com")
    cover_dir = os.path.join(templates_router.OUT, "test-d2-covers")
    original = templates_router.TEMPLATE_COVERS_DIR
    templates_router.TEMPLATE_COVERS_DIR = cover_dir
    big = png_bytes() + b"\0" * (1024 * 1024)  # over 1 MB, under the default 5 MB
    try:
        with make_client(engine) as client:
            authenticate(client, owner.id)
            template = client.post("/api/templates", json={"name": "T", "visibility": "private", "workflow": {"nodes": [], "edges": []}})
            url = f"/api/templates/{template.json()['id']}/cover"
            assert client.post(url, files={"file": ("c.png", big, "image/png")}).status_code == 200

            set_settings(engine, template_cover_mb=1)
            refused = client.post(url, files={"file": ("c.png", big, "image/png")})
            assert refused.status_code == 422 and refused.json()["detail"] == "Cover image must be 1 MB or smaller"
            set_settings(engine, template_cover_mb=2)
            assert client.post(url, files={"file": ("c.png", big, "image/png")}).status_code == 200
    finally:
        templates_router.TEMPLATE_COVERS_DIR = original
        import shutil
        shutil.rmtree(cover_dir, ignore_errors=True)
        app.dependency_overrides.clear()
