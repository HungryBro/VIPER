from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import time

import cv2
import numpy as np
import pytest

from server.algos.detection import yolo_adapter


class FakeTensor:
    def __init__(self, values):
        self.values = np.asarray(values)

    def detach(self):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self.values


class FakeBoxes:
    xyxy = FakeTensor([[5, 6, 30, 35]])
    conf = FakeTensor([0.91])
    cls = FakeTensor([0])


class FakeResult:
    boxes = FakeBoxes()
    names = {0: "shape"}

    @staticmethod
    def plot():
        return np.zeros((40, 50, 3), dtype=np.uint8)


class FakeModel:
    names = {0: "shape"}

    def predict(self, **kwargs):
        self.predict_kwargs = kwargs
        return [FakeResult()]


class FakeTrainResult:
    def __init__(self, save_dir: Path):
        self.save_dir = save_dir


class FakeTrainModel:
    def __init__(self, save_dir: Path):
        self.save_dir = save_dir
        self.callbacks = {}

    def add_callback(self, event, callback):
        self.callbacks[event] = callback

    def train(self, **kwargs):
        self.train_kwargs = kwargs
        if callback := self.callbacks.get("on_train_epoch_end"):
            callback(type("Trainer", (), {"epoch": 1, "epochs": kwargs["epochs"]})())
        weights = self.save_dir / "weights"
        weights.mkdir(parents=True)
        (weights / "best.pt").write_bytes(b"best")
        (weights / "last.pt").write_bytes(b"last")
        return FakeTrainResult(self.save_dir)


def test_heatmap_metrics_reward_compact_activation_inside_box():
    heatmap = np.zeros((100, 100), dtype=np.float32)
    heatmap[30:50, 30:50] = 1.0

    metrics = yolo_adapter.heatmap_metrics(heatmap, [[25, 25, 55, 55]])

    assert metrics["largest_component_ratio"] == pytest.approx(1.0)
    assert metrics["energy_in_boxes"] == pytest.approx(1.0)
    assert metrics["heatmap_compactness"] == pytest.approx((1.0 + 1.0 + 0.96) / 3)
    assert metrics["active_area_ratio"] == pytest.approx(0.04)


def test_heatmap_metrics_reports_zero_for_empty_cam():
    metrics = yolo_adapter.heatmap_metrics(np.zeros((8, 8), dtype=np.float32))
    assert metrics["heatmap_compactness"] == 0.0
    assert metrics["energy_in_boxes"] == 0.0


def test_detect_writes_viper_image_and_json(tmp_path: Path, monkeypatch):
    image = tmp_path / "input.jpg"
    model = tmp_path / "best.pt"
    cv2.imwrite(str(image), np.zeros((40, 50, 3), dtype=np.uint8))
    model.write_bytes(b"fake")
    # F1: weights load only from allowed folders; this test keeps its model in tmp_path
    monkeypatch.setattr(yolo_adapter, "allowed_model_roots", lambda: (tmp_path.resolve(),))
    fake_model = FakeModel()
    monkeypatch.setattr(yolo_adapter, "_load_yolo", lambda _: fake_model)

    result = yolo_adapter.detect(
        str(image), str(tmp_path / "outputs"), str(model), confidence=0.4, iou=0.6, class_ids=[0, 2]
    )

    assert result["status"] == "success"
    assert result["detection_count"] == 1
    assert result["detections"][0]["class_name"] == "shape"
    assert result["detections"][0]["confidence"] == pytest.approx(0.91)
    assert Path(result["output_image_path"]).is_file()
    assert Path(result["json_path"]).is_file()
    assert fake_model.predict_kwargs["conf"] == 0.4
    assert fake_model.predict_kwargs["iou"] == 0.6
    assert fake_model.predict_kwargs["classes"] == [0, 2]
    assert result["parameters"]["class_ids"] == [0, 2]


def test_detect_rejects_missing_model(tmp_path: Path, monkeypatch):
    # F1: weights load only from allowed folders; this test keeps its model in tmp_path
    monkeypatch.setattr(yolo_adapter, "allowed_model_roots", lambda: (tmp_path.resolve(),))
    image = tmp_path / "input.jpg"
    cv2.imwrite(str(image), np.zeros((10, 10, 3), dtype=np.uint8))

    with pytest.raises(FileNotFoundError, match="YOLO model not found"):
        yolo_adapter.detect(str(image), str(tmp_path), str(tmp_path / "missing.pt"))


def test_bundled_model_resolves_from_the_project_models_directory():
    assert yolo_adapter.DEFAULT_MODEL == "models/yolo11n.pt"
    assert yolo_adapter._resolve_model(yolo_adapter.DEFAULT_MODEL) == str(
        (Path(__file__).resolve().parents[1] / yolo_adapter.DEFAULT_MODEL).resolve()
    )


def test_viper_runtime_has_no_sida_dependency():
    project_root = Path(__file__).resolve().parents[1]
    runtime_paths = [
        project_root / "server" / "algos" / "detection",
        project_root / "server" / "routers" / "detection.py",
        project_root / "my-react-flow-app" / "src" / "components" / "nodes" / "YoloNodes.tsx",
        project_root / "my-react-flow-app" / "src" / "lib" / "runners" / "detection.tsx",
    ]
    offenders = []
    for runtime_path in runtime_paths:
        files = runtime_path.rglob("*") if runtime_path.is_dir() else [runtime_path]
        for file_path in files:
            if file_path.is_file() and file_path.suffix in {".py", ".ts", ".tsx"}:
                if "SIDA" in file_path.read_text(encoding="utf-8"):
                    offenders.append(str(file_path.relative_to(project_root)))
    assert offenders == []


@pytest.mark.parametrize('base_model', [yolo_adapter.DEFAULT_MODEL, 'models/shapes-best.pt'])
def test_train_returns_best_model_for_downstream_nodes(tmp_path: Path, monkeypatch, base_model):
    dataset = tmp_path / "data.yaml"
    dataset.write_text("path: .\ntrain: images\nval: images\nnames: [shape]\n")
    save_dir = tmp_path / "runs" / "unit"
    fake_model = FakeTrainModel(save_dir)
    loaded_models = []
    monkeypatch.setattr(yolo_adapter, "_load_yolo", lambda model: loaded_models.append(model) or fake_model)

    result = yolo_adapter.train(
        str(dataset), str(tmp_path / "outputs"), model_path=base_model, epochs=2, batch=1
    )

    assert result["best_model_path"] == str(save_dir / "weights" / "best.pt")
    assert Path(result["json_path"]).is_file()
    assert fake_model.train_kwargs["epochs"] == 2
    assert fake_model.train_kwargs["batch"] == 1
    assert loaded_models == [
        str((Path(__file__).resolve().parents[1] / base_model).resolve())
    ]
    assert result['base_model'] == loaded_models[0]


def test_train_reports_completed_epochs_to_progress_callback(tmp_path: Path, monkeypatch):
    dataset = tmp_path / "data.yaml"
    dataset.write_text("path: .\ntrain: images\nval: images\nnames: [shape]\n")
    progress = []
    monkeypatch.setattr(yolo_adapter, "_load_yolo", lambda _: FakeTrainModel(tmp_path / "runs" / "unit"))

    yolo_adapter.train(str(dataset), str(tmp_path / "outputs"), epochs=3, batch=1, on_progress=lambda epoch, total: progress.append((epoch, total)))

    assert progress == [(2, 3)]


def test_train_stops_before_start_when_cancellation_is_requested(tmp_path: Path, monkeypatch):
    dataset = tmp_path / "data.yaml"
    dataset.write_text("path: .\ntrain: images\nval: images\nnames: [shape]\n")
    model = FakeTrainModel(tmp_path / "runs" / "unit")
    monkeypatch.setattr(yolo_adapter, "_load_yolo", lambda _: model)

    with pytest.raises(yolo_adapter.TrainingCanceled):
        yolo_adapter.train(str(dataset), str(tmp_path / "outputs"), should_cancel=lambda: True)
    assert not hasattr(model, "train_kwargs")


def test_train_seeds_again_before_the_routine_starts(tmp_path: Path, monkeypatch):
    pytest.importorskip("ultralytics")
    from ultralytics.utils import RANK, torch_utils

    dataset = tmp_path / "data.yaml"
    dataset.write_text("path: .\ntrain: images\nval: images\nnames: [shape]\n")
    model = FakeTrainModel(tmp_path / "runs" / "unit")
    monkeypatch.setattr(yolo_adapter, "_load_yolo", lambda _: model)
    seeded = []
    monkeypatch.setattr(torch_utils, "init_seeds", lambda seed, deterministic: seeded.append((seed, deterministic)))

    yolo_adapter.train(str(dataset), str(tmp_path / "outputs"))  # no progress, no cancel
    args = type("Args", (), {"seed": 5, "deterministic": False})
    model.callbacks["on_pretrain_routine_start"](type("Trainer", (), {"args": args})())

    assert seeded == [(5 + 1 + RANK, False)]


# A fresh process: the difference only shows in the first training after ultralytics is imported.
_TRAIN_TWICE = """
import hashlib, sys, torch
from pathlib import Path
from server.algos.detection import dataset_builder, yolo_adapter

out, shapes = Path(sys.argv[1]), Path("outputs/samples/shapes-yolo")
images = []
for index in range(6):
    labels = (shapes / "labels" / f"multi_{index:03d}.txt").read_text().split("\\n")
    boxes = [[float(v) for v in line.split()] for line in labels if line]
    images.append({"image_path": str(shapes / f"multi_{index:03d}.jpg"), "annotations": [
        {"class_id": int(c), "x": x - w / 2, "y": y - h / 2, "width": w, "height": h} for c, x, y, w, h in boxes]})
for run in ("first", "second"):
    data = dataset_builder.build_dataset(images, ["circle", "triangle", "square"], out, name=run)
    done = yolo_adapter.train(data["dataset_yaml"], str(out), epochs=3, image_size=160, batch=2, run_name=run)
    saved = torch.load(done["run_dir"] + "/weights/last.pt", weights_only=False, map_location="cpu")
    weights = (saved.get("ema") or saved["model"]).state_dict()
    print("WEIGHTS", hashlib.sha256(b"".join(v.numpy().tobytes() for v in weights.values())).hexdigest())
"""


@pytest.mark.skipif(
    importlib.util.find_spec("ultralytics") is None
    or not (Path(__file__).resolve().parents[1] / yolo_adapter.DEFAULT_MODEL).is_file(),
    reason="real training needs ultralytics and models/yolo11n.pt",
)
def test_two_real_trainings_in_one_process_give_the_same_weights(tmp_path: Path):
    done = subprocess.run(
        [sys.executable, "-c", _TRAIN_TWICE, str(tmp_path)], cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "YOLO_OFFLINE": "true"}, capture_output=True, text=True, timeout=600,
    )
    weights = [line.split()[1] for line in done.stdout.splitlines() if line.startswith("WEIGHTS ")]

    assert done.returncode == 0 and len(weights) == 2, done.stderr[-2000:]
    assert weights[0] == weights[1]


def _job_user():
    """Training jobs now live in the database (todo T5): a throwaway SQLite one with a user.

    The direct calls below pass that user the way Depends(require_active_user) would.
    """
    from sqlalchemy.orm import Session
    from test_templates_api import add_user, make_client, make_engine

    from server.database import Base
    from server.main import app

    engine = make_engine()
    Base.metadata.create_all(engine)
    make_client(engine)  # puts the test engine behind get_db
    return add_user(engine, "yolo-unit", "yolo-unit@example.com"), app


def test_cancel_training_job_marks_a_running_job_for_cancellation():
    from server.routers import detection

    user, app = _job_user()
    try:
        job_id = "unit-cancel-job"
        detection._update_training_job(job_id, job_id=job_id, user_id=user.id, status="running", progress=20.0)
        job = detection.cancel_yolo_training_job(job_id, user)
    finally:
        app.dependency_overrides.clear()

    assert job["cancel_requested"] is True
    assert job["status"] == "running"


def test_train_api_forwards_selected_base_model(monkeypatch):
    from server.routers import detection

    received = {}

    def fake_train(**kwargs):
        received.update(kwargs)
        return {'status': 'success'}

    monkeypatch.setattr(yolo_adapter, 'train', fake_train)
    # dataset_yaml is only forwarded here, never read: it stays outside OUT and that is not
    # what this test is about (tests/test_path_containment.py covers that check).
    monkeypatch.setattr(detection, 'require_dataset_yaml', lambda value: value)
    user, app = _job_user()  # the admin ceilings (todo D2) are read from a database
    try:
        detection.train_yolo(detection.YOLOTrainReq(dataset_yaml='data.yaml', model_path='models/shapes-best.pt'))
    finally:
        app.dependency_overrides.clear()
    assert received['model_path'] == 'models/shapes-best.pt'


def test_background_train_job_exposes_progress_and_result(monkeypatch):
    from server.routers import detection

    def fake_train(**kwargs):
        kwargs["on_progress"](1, kwargs["epochs"])
        return {"status": "success", "tool": "YOLOTrain", "best_model_path": "/tmp/best.pt"}

    monkeypatch.setattr(detection.yolo_adapter, "train", fake_train)
    # Same placeholder dataset_yaml as above: its path is never read here.
    monkeypatch.setattr(detection, "require_dataset_yaml", lambda value: value)
    user, app = _job_user()
    try:
        started = detection.start_yolo_train(detection.YOLOTrainReq(dataset_yaml="data.yaml", epochs=2), user, None)
        job_id = started["job_id"]
        job = started
        deadline = time.monotonic() + 1
        while job["status"] in {"queued", "running"} and time.monotonic() < deadline:
            time.sleep(0.01)
            job = detection.get_yolo_training_job(job_id, user)
    finally:
        app.dependency_overrides.clear()

    assert job["status"] == "success"
    assert job["progress"] == 100.0
    assert job["result"]["best_model_path"] == "/tmp/best.pt"


def test_model_catalog_lists_project_relative_pt_files_only(tmp_path: Path, monkeypatch):
    from server.routers import detection

    models = tmp_path / "models"
    (models / "nested").mkdir(parents=True)
    (models / "shapes-best.pt").write_bytes(b"model")
    (models / "nested" / "custom.pt").write_bytes(b"model")
    (models / "readme.txt").write_text("not a model")
    monkeypatch.setattr(yolo_adapter, "PROJECT_ROOT", tmp_path)

    assert detection.list_yolo_models() == {
        "models": [
            {"path": "models/nested/custom.pt", "name": "custom.pt"},
            {"path": "models/shapes-best.pt", "name": "shapes-best.pt"},
        ]
    }
