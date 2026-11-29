"""Client file references stay inside OUT, and the public session secret only runs locally.

A path outside OUT used to be accepted as is, so the Dataset Builder could copy any
server file (such as .env) under /static, where anyone can download it.
"""
from base64 import b64encode
import json
import os
from dataclasses import replace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from server import utils_io
from server.config import DEV_SESSION_SECRET, check_session_secret, settings
from server.database import Base, get_db
from server.main import app
from server.models import User
from server.processing import require_file


@pytest.fixture
def out_dir(tmp_path, monkeypatch):
    out = tmp_path / "outputs"
    (out / "uploads").mkdir(parents=True)
    (out / "samples").mkdir()
    (out / "samples" / "a.png").write_bytes(b"x")
    (tmp_path / "secret.env").write_text("SESSION_SECRET=x")
    monkeypatch.setattr(utils_io, "OUT", str(out))
    monkeypatch.setattr(utils_io, "UPLOAD_DIR", str(out / "uploads"))
    return out


def test_static_and_absolute_paths_inside_out_resolve(out_dir):
    real = os.path.realpath(out_dir / "samples" / "a.png")
    assert utils_io.resolve_image_path("/static/samples/a.png") == real
    assert utils_io.resolve_image_path("http://localhost:8000/static/samples/a.png") == real
    assert utils_io.resolve_image_path(str(out_dir / "samples" / "a.png")) == real


@pytest.mark.parametrize("reference", [
    "/etc/hosts",
    "/static/../secret.env",
    "/static/samples/../../secret.env",
    "http://localhost:8000/static/../secret.env",
    "relative/file.png",
])
def test_paths_outside_out_are_rejected(out_dir, reference):
    with pytest.raises(ValueError):
        utils_io.resolve_image_path(reference)


def test_a_link_inside_out_that_points_outside_is_rejected(out_dir, tmp_path):
    os.symlink(tmp_path / "secret.env", out_dir / "samples" / "link.png")
    with pytest.raises(ValueError):
        utils_io.resolve_image_path("/static/samples/link.png")


def test_require_file_answers_404_for_a_path_outside_out_even_when_it_exists(out_dir):
    with pytest.raises(HTTPException) as caught:
        require_file("/etc/hosts", "Image not found")
    assert caught.value.status_code == 404


def test_locate_file_still_finds_a_recorded_path_by_name(out_dir):
    # Bundled result JSONs record absolute paths from another machine.
    found = utils_io.locate_file("/home/someone/elsewhere/a.png")
    assert found == str(out_dir / "samples" / "a.png")


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        user = User(provider_subject="paths", email="paths@example.com", display_name="paths")
        db.add(user)
        db.commit()
        user_id = user.id

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    payload = b64encode(json.dumps({"user_id": user_id}).encode("utf-8"))
    cookie = TimestampSigner(settings.session_secret).sign(payload).decode("utf-8")
    with TestClient(app) as test_client:
        test_client.cookies.set("viper_session", cookie, domain="testserver.local", path="/")
        yield test_client
    app.dependency_overrides.clear()


def _dataset_request(image_path: str, **extra) -> dict:
    box = {"class_id": 0, "x": 0.5, "y": 0.5, "width": 0.2, "height": 0.2}
    return {
        "images": [
            {"image_path": image_path, "annotations": [box]},
            {"image_path": image_path, "annotations": [box]},
        ],
        "class_names": ["thing"],
        **extra,
    }


def test_dataset_builder_refuses_a_server_file_outside_out(client, out_dir, tmp_path):
    response = client.post("/api/detection/dataset", json=_dataset_request(str(tmp_path / "secret.env")))
    assert response.status_code == 400
    assert not (out_dir / "detection").exists()


@pytest.mark.parametrize("name", ["../escape", "a/b", ".hidden", ""])
def test_dataset_and_run_names_cannot_leave_their_folder(client, out_dir, name):
    response = client.post(
        "/api/detection/dataset",
        json=_dataset_request("/static/samples/a.png", name=name),
    )
    assert response.status_code == 422
    response = client.post("/api/detection/train/start", json={"dataset_yaml": "x.yaml", "run_name": name})
    assert response.status_code == 422


def test_public_session_secret_is_refused_off_localhost():
    deployed = replace(settings, session_secret=DEV_SESSION_SECRET, backend_url="https://viper.example.org")
    with pytest.raises(RuntimeError):
        check_session_secret(deployed)


@pytest.mark.parametrize("backend_url", ["http://localhost:8000", "http://127.0.0.1:8000"])
def test_public_session_secret_is_allowed_on_this_machine(backend_url):
    check_session_secret(replace(settings, session_secret=DEV_SESSION_SECRET, backend_url=backend_url))


def test_a_set_session_secret_is_allowed_anywhere():
    check_session_secret(replace(settings, session_secret="real-secret", backend_url="https://viper.example.org"))


@pytest.mark.parametrize("field, value", [("epochs", 301), ("batch", 129), ("image_size", 1281)])
def test_training_settings_have_upper_limits(client, field, value):
    # One shared worker trains for everyone; an oversized job would block the class.
    response = client.post("/api/detection/train/start", json={"dataset_yaml": "x.yaml", field: value})
    assert response.status_code == 422


# ---- dataset_yaml: a path on this server, and a file that can itself point further ----
# (Security fix, 30 พ.ย. 2569: /api/detection/train, /train/start and /api/evaluation/detection
# read dataset_yaml via yolo_adapter._require_file / detection_evaluator._dataset_config, which
# resolve any absolute path on the server and surface file contents in the error message. This
# existed since the routers were added (84537cb9, 2026-07-31 for training; 86e748df, 2026-08-31
# for evaluation) — before this plan. Checking server logs for "dataset_yaml outside OUT
# rejected" / "dataset_yaml ... outside OUT" since then would show whether it was ever probed.)

import yaml


def _write_yaml(path, data):
    path.write_text(yaml.safe_dump(data), encoding="utf-8")


@pytest.mark.parametrize("dataset_yaml", ["/etc/hosts", "../secret.env", "relative/x.yaml"])
def test_require_dataset_yaml_rejects_paths_outside_out(out_dir, dataset_yaml):
    with pytest.raises(ValueError, match=r"^Dataset YAML ใช้ไม่ได้$"):
        utils_io.require_dataset_yaml(dataset_yaml)


def test_require_dataset_yaml_rejects_a_symlink_that_points_outside(out_dir, tmp_path):
    secret_yaml = tmp_path / "secret.yaml"
    _write_yaml(secret_yaml, {"path": str(tmp_path), "train": "images/train", "val": "images/val", "names": ["a"]})
    os.symlink(secret_yaml, out_dir / "samples" / "link.yaml")

    with pytest.raises(ValueError, match=r"^Dataset YAML ใช้ไม่ได้$"):
        utils_io.require_dataset_yaml("/static/samples/link.yaml")


@pytest.mark.parametrize("escaping_key", ["path", "train", "val", "test"])
def test_require_dataset_yaml_rejects_an_internal_path_that_escapes_out(out_dir, tmp_path, escaping_key):
    yaml_path = out_dir / "samples" / "escape.yaml"
    config = {"path": str(out_dir / "samples"), "train": "images/train", "val": "images/val", "names": ["a"]}
    config[escaping_key] = str(tmp_path / "secret.env") if escaping_key != "train" else "../../../../outside"
    _write_yaml(yaml_path, config)

    with pytest.raises(ValueError, match=r"^Dataset YAML ใช้ไม่ได้$"):
        utils_io.require_dataset_yaml("/static/samples/escape.yaml")


def test_require_dataset_yaml_error_never_carries_the_file_or_a_server_path(out_dir, tmp_path):
    secret_yaml = tmp_path / "secret.yaml"
    _write_yaml(secret_yaml, {"path": str(tmp_path), "train": "SECRET_MARKER_LINE", "val": "x", "names": ["a"]})

    with pytest.raises(ValueError) as caught:
        utils_io.require_dataset_yaml(str(secret_yaml))

    message = str(caught.value)
    assert message == "Dataset YAML ใช้ไม่ได้"
    assert "SECRET_MARKER_LINE" not in message and str(tmp_path) not in message and str(secret_yaml) not in message


def test_require_dataset_yaml_accepts_a_real_dataset_built_by_the_yolo_dataset_node(out_dir):
    # Built the same way POST /api/detection/dataset does, under the (monkeypatched) OUT —
    # not the repo's real outputs/, so this never writes there.
    from server.algos.detection import dataset_builder

    box = {"class_id": 0, "x": 0.5, "y": 0.5, "width": 0.2, "height": 0.2}
    image = {"image_path": str(out_dir / "samples" / "a.png"), "annotations": [box]}
    summary = dataset_builder.build_dataset([image, dict(image)], ["thing"], out_root=str(out_dir))

    assert utils_io.require_dataset_yaml(summary["dataset_yaml"]) == summary["dataset_yaml"]


@pytest.mark.parametrize(
    "endpoint, extra",
    [
        ("/api/detection/train/start", {}),
        ("/api/detection/train", {}),
        ("/api/evaluation/detection", {"model_path": "models/x.pt"}),
    ],
)
@pytest.mark.parametrize("dataset_yaml", ["/etc/hosts", "../secret.env"])
def test_the_open_routers_reject_a_dataset_yaml_outside_out_without_leaking_anything(
    client, out_dir, tmp_path, endpoint, extra, dataset_yaml
):
    (tmp_path / "secret.env").write_text("SESSION_SECRET=do-not-leak-this\n")

    response = client.post(endpoint, json={"dataset_yaml": dataset_yaml, **extra})

    assert response.status_code == 400, (endpoint, response.text)
    assert response.json() == {"detail": "Dataset YAML ใช้ไม่ได้"}
    assert "SESSION_SECRET" not in response.text
    assert str(tmp_path) not in response.text and str(out_dir) not in response.text


def test_the_open_routers_reject_a_dataset_yaml_whose_internal_path_escapes_out(client, out_dir, tmp_path):
    yaml_path = out_dir / "samples" / "escape2.yaml"
    _write_yaml(yaml_path, {"path": str(tmp_path), "train": "x", "val": "x", "names": ["a"]})

    for endpoint, extra in (
        ("/api/detection/train/start", {}),
        ("/api/detection/train", {}),
        ("/api/evaluation/detection", {"model_path": "models/x.pt"}),
    ):
        response = client.post(endpoint, json={"dataset_yaml": "/static/samples/escape2.yaml", **extra})
        assert response.status_code == 400, endpoint
        assert response.json() == {"detail": "Dataset YAML ใช้ไม่ได้"}
