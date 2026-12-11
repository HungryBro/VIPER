# project_n2n/tests/conftest.py
import os

# F2 (final checkpoint): server.config reads these once, at its first import, and the app
# lifespan (create_all, ALTER, Official seed) runs on that engine. Set them here, before any
# test module imports server.*, so no import order can reach the real PostgreSQL in .env.
# load_dotenv() does not override variables that are already set.
os.environ["AUTO_CREATE_TABLES"] = "false"
os.environ["DATABASE_URL"] = "sqlite://"
# Ultralytics patches PIL.Image.open and pip-installs pi-heif into the venv when a file is not
# a known image (e.g. the .pt checks in test_upload_api / test_model_load_security). Tests must
# never change the environment.
os.environ["YOLO_AUTOINSTALL"] = "false"
# server.utils_io reads this once: no test may write into the real storage/.
import tempfile

os.environ["VIPER_STORAGE_DIR"] = tempfile.mkdtemp(prefix="viper-test-storage-")

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # = project root
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest


@pytest.fixture(autouse=True)
def queued_reference_runs(monkeypatch):
    """Saving an answer queues a run on a background thread (todo T8). Tests collect the
    activity ids here instead and call reference_runner.run_reference themselves."""
    from server import reference_runner

    queued: list[int] = []
    monkeypatch.setattr(reference_runner, "submit", queued.append)
    return queued


@pytest.fixture(autouse=True)
def queued_gradings(monkeypatch):
    """Submitting asks a grading thread to look at the queue (todo T9a). Tests count the
    asks here and call grading_runner.work_once themselves."""
    from server import grading_runner

    asked: list[None] = []
    monkeypatch.setattr(grading_runner, "submit", lambda: asked.append(None))
    return asked


@pytest.fixture
def percent(monkeypatch):
    """Q170: the percent system is off; its tests turn it on."""
    from server import schemas

    monkeypatch.setattr(schemas, "PERCENT_CRITERIA", True)
