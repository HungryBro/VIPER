from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from typing import Literal, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import select

from .. import platform_settings
from ..auth import require_active_user
from ..database import get_db
from ..models import TrainingJob, User

from ..schemas import YOLOAnnotation
from ..slots import FifoSlots
from ..utils_io import OUT, require_dataset_yaml, resolve_image_path, static_url
from ..algos.detection import dataset_builder, yolo_adapter
from .courses import _active_enrollment, _can_manage, _get_visible_lesson
from .lesson_activities import _epoch_limit, _live_activity


router = APIRouter()

SAFE_FOLDER_NAME = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$"

# Training can take minutes on a CPU.  Keep it off the request thread and let
# the canvas poll a small status object for real epoch progress.
# A pool as big as the largest yolo_train_concurrency the admin may set (todo D2); the setting
# says how many of its threads train at once (server/slots.py).
_training_executor = ThreadPoolExecutor(
    max_workers=platform_settings.SETTINGS["yolo_train_concurrency"][1], thread_name_prefix="viper-yolo-train"
)
train_slots = FifoSlots(_training_executor, lambda: platform_settings.read_now()["yolo_train_concurrency"])
# The record of a job is the training_jobs table (todo T5), so it survives a restart. Only the
# cancel flag of a job that is running now also lives here: the training loop asks for it
# every batch and must not open a database session each time.
_cancel_flags: dict[str, bool] = {}
_cancel_flags_lock = Lock()
TERMINAL_STATUSES = {"success", "fault", "canceled"}
RESTART_MESSAGE = "server เริ่มใหม่ระหว่างเทรน กรุณาเทรนใหม่"


@contextmanager
def _job_db():
    """A short session of its own, for the worker thread and the helpers below.

    Goes through app.dependency_overrides for get_db the way main._lesson_asset_storage_key
    does, so a test that overrides get_db is read from its own database here too.
    """
    from .. import main  # late: main imports this module

    generator = main.app.dependency_overrides.get(get_db, get_db)()
    db = next(generator)
    try:
        yield db
    finally:
        generator.close()


_JOB_COLUMNS = (
    "job_id", "user_id", "lesson_id", "status", "epochs", "current_epoch", "total_epochs",
    "progress", "message", "error", "cancel_requested", "result",
)


def _update_training_job(training_job_id: str, **changes: object) -> None:
    if changes.get("cancel_requested") is True:
        with _cancel_flags_lock:
            _cancel_flags[training_job_id] = True
    with _job_db() as db:
        job = db.scalar(select(TrainingJob).where(TrainingJob.job_id == training_job_id))
        if job is None:
            job = TrainingJob(job_id=training_job_id)
            db.add(job)
        for key, value in changes.items():
            if key in _JOB_COLUMNS:
                setattr(job, key, value)
        db.commit()
    if changes.get("status") in TERMINAL_STATUSES:
        with _cancel_flags_lock:
            _cancel_flags.pop(training_job_id, None)


def _snapshot_of(job: TrainingJob) -> dict:
    # The keys the web app has always received: error, result and cancel_requested appear
    # only once they have a value, user_id and lesson_id never.
    snapshot = {
        "job_id": job.job_id, "status": job.status, "current_epoch": job.current_epoch,
        "total_epochs": job.total_epochs, "progress": job.progress, "message": job.message,
    }
    if job.error is not None:
        snapshot["error"] = job.error
    if job.result is not None:
        snapshot["result"] = job.result
    if job.cancel_requested:
        snapshot["cancel_requested"] = True
    return snapshot


def _training_job_snapshot(job_id: str, user: User | None = None) -> dict | None:
    """The job as a dict; None when missing or (given `user`) not theirs and they are no admin."""
    with _job_db() as db:
        job = db.scalar(select(TrainingJob).where(TrainingJob.job_id == job_id))
        if job is None or (user is not None and user.role != "admin" and job.user_id != user.id):
            return None
        return _snapshot_of(job)


def fail_interrupted_jobs() -> int:
    """Jobs left queued or running by a server that stopped: they will never finish.

    The status is `fault`, not `failed`: it is the name the web app reads.
    """
    with _job_db() as db:
        jobs = list(db.scalars(select(TrainingJob).where(TrainingJob.status.in_(("queued", "running")))))
        for job in jobs:
            job.status, job.message, job.error = "fault", RESTART_MESSAGE, RESTART_MESSAGE
        db.commit()
        return len(jobs)


def _run_training_job(job_id: str, request: "YOLOTrainReq", out_root: Optional[str] = None) -> None:
    def is_cancel_requested() -> bool:
        with _cancel_flags_lock:
            return _cancel_flags.get(job_id, False)

    def report_progress(current_epoch: int, total_epochs: int) -> None:
        completed = min(max(current_epoch, 0), total_epochs)
        canceling = is_cancel_requested()
        _update_training_job(
            job_id,
            status="running",
            current_epoch=completed,
            total_epochs=total_epochs,
            progress=round((completed / total_epochs) * 100, 1) if total_epochs else 0.0,
            message="Canceling after the current batch…" if canceling else f"Training epoch {completed} of {total_epochs}",
        )

    _update_training_job(job_id, status="running", message="Preparing the training run…")
    try:
        result = yolo_adapter.train(
            dataset_yaml=request.dataset_yaml,
            out_root=out_root or OUT,  # the answer run (T8) keeps its model out of /static
            model_path=request.model_path,
            epochs=request.epochs,
            image_size=request.image_size,
            batch=request.batch,
            device=request.device,
            run_name=request.run_name,
            on_progress=report_progress,
            should_cancel=is_cancel_requested,
        )
    except yolo_adapter.TrainingCanceled:
        _update_training_job(job_id, status="canceled", message="Training canceled")
        return
    except Exception as exc:
        _update_training_job(job_id, status="fault", message=str(exc), error=str(exc))
        return

    _update_training_job(
        job_id,
        status="success",
        current_epoch=request.epochs,
        total_epochs=request.epochs,
        progress=100.0,
        message="Training completed",
        result=_urls(result, {}),
    )


@router.get("/models")
def list_yolo_models() -> dict[str, list[dict[str, str]]]:
    """List bundled YOLO weights as project-relative paths for the UI."""
    models_dir = (yolo_adapter.PROJECT_ROOT / "models").resolve()
    models: list[dict[str, str]] = []
    if models_dir.is_dir():
        for path in sorted(models_dir.rglob("*.pt")):
            resolved = path.resolve()
            if resolved.is_file() and resolved.is_relative_to(models_dir):
                models.append({"path": resolved.relative_to(yolo_adapter.PROJECT_ROOT).as_posix(), "name": path.name})
    return {"models": models}


class YOLOTrainReq(BaseModel):
    dataset_yaml: str
    model_path: str = yolo_adapter.DEFAULT_MODEL
    # Upper limits: the shared workers train for everyone, so a typo like epochs=1000
    # must not hold one for hours (only the starter knows the job id to cancel it).
    # le is the most the admin may allow (todo D2); the ceiling in force is the setting
    # train_epochs_max etc. (default 300, 1280, 128, the old le), checked by _check_train_caps.
    epochs: int = Field(default=10, ge=1, le=platform_settings.SETTINGS["train_epochs_max"][1])
    image_size: int = Field(default=640, ge=32, le=platform_settings.SETTINGS["train_image_size_max"][1])
    batch: int = Field(default=16, ge=1, le=platform_settings.SETTINGS["train_batch_max"][1])
    device: Optional[str] = None
    # A folder name under outputs/detection/train: no "/" or "..", so it cannot leave that folder.
    run_name: Optional[str] = Field(default=None, pattern=SAFE_FOLDER_NAME)
    # A learner training inside a lesson (todo T5): /train/start then holds epochs to the
    # lesson's own ceiling. Leave it out for the free Lab (its 1-300 range stays as it is).
    lesson_id: Optional[int] = None


_TRAIN_CAPS = (
    ("epochs", "train_epochs_max", "epoch"),
    ("image_size", "train_image_size_max", "image size"),
    ("batch", "train_batch_max", "batch"),
)


def _check_train_caps(req: YOLOTrainReq) -> None:
    """ValueError when a number is above what the admin allows now (read at each request)."""
    caps = platform_settings.read_now()
    for field, key, label in _TRAIN_CAPS:
        if getattr(req, field) > caps[key]:
            raise ValueError(f"{label} เกินเพดานของระบบ (สูงสุด {caps[key]})")


def _check_lesson_epochs(db: Session, req: YOLOTrainReq, user: User) -> None:
    lesson, course = _get_visible_lesson(db, req.lesson_id, user)
    activity = _live_activity(db, lesson.id)
    if activity is None or not (_can_manage(user, course) or _active_enrollment(db, course.id, user) is not None):
        raise HTTPException(status_code=404, detail="Activity not found")
    limit = _epoch_limit(activity.answer_workflow)
    if limit is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="บทนี้ไม่มีการเทรน")
    if req.epochs > limit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"message": "epoch เกินเพดานของบทนี้", "limit": limit},
        )


@router.post("/train/start")
def start_yolo_train(
    req: YOLOTrainReq,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    if req.lesson_id is not None:
        _check_lesson_epochs(db, req, user)
    try:
        _check_train_caps(req)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    # F1: reject a model outside the allowed folders now, not later as a failed job.
    try:
        yolo_adapter._resolve_model(req.model_path)
        require_dataset_yaml(req.dataset_yaml)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    job_id = uuid4().hex
    _update_training_job(
        job_id,
        job_id=job_id,
        status="queued",
        current_epoch=0,
        total_epochs=req.epochs,
        progress=0.0,
        message="Waiting to start…",
        user_id=user.id,
        lesson_id=req.lesson_id,
        epochs=req.epochs,
    )
    train_slots.submit(_run_training_job, job_id, req)
    return _training_job_snapshot(job_id)


@router.get("/train/jobs/{job_id}")
def get_yolo_training_job(job_id: str, user: User = Depends(require_active_user)):
    # Only the owner (or an admin) sees a job; anyone else gets the same 404 as for no job.
    job = _training_job_snapshot(job_id, user)
    if job is None:
        raise HTTPException(status_code=404, detail="Training job not found")
    return job


@router.post("/train/jobs/{job_id}/cancel")
def cancel_yolo_training_job(job_id: str, user: User = Depends(require_active_user)):
    job = _training_job_snapshot(job_id, user)
    if job is None:
        raise HTTPException(status_code=404, detail="Training job not found")
    if job.get("status") in {"success", "fault", "canceled"}:
        return job
    _update_training_job(job_id, cancel_requested=True, message="Canceling after the current batch…")
    return _training_job_snapshot(job_id)


class YOLODatasetImage(BaseModel):
    image_path: str
    annotations: list[YOLOAnnotation] = Field(default_factory=list)


class YOLODatasetReq(BaseModel):
    images: list[YOLODatasetImage] = Field(min_length=2)
    class_names: list[str] = Field(min_length=1)
    # A folder name under outputs/detection/datasets (see YOLOTrainReq.run_name).
    name: Optional[str] = Field(default=None, pattern=SAFE_FOLDER_NAME)
    validation_split: float = Field(default=0.2, gt=0.0, lt=1.0)


class YOLODetectReq(BaseModel):
    image_path: str
    # Only populated when a trained model is connected from YOLO Train.
    model_path: Optional[str] = None
    confidence: float = Field(default=0.25, ge=0.0, le=1.0)
    iou: float = Field(default=0.7, ge=0.0, le=1.0)
    image_size: int = Field(default=640, ge=32)
    class_ids: Optional[list[int]] = None
    device: Optional[str] = None


class YOLOGradCAMReq(BaseModel):
    image_path: str
    # Only populated when a trained model is connected from YOLO Train.
    model_path: Optional[str] = None
    method: Literal["GradCAM", "GradCAMPlusPlus", "EigenCAM", "LayerCAM"] = "GradCAM"
    target_layers: Optional[list[int]] = None
    confidence: float = Field(default=0.2, ge=0.0, le=1.0)
    target_class_ids: Optional[list[int]] = None
    device: Optional[str] = None


def _urls(payload: dict, fields: dict[str, str]) -> dict:
    result = dict(payload)
    for path_field, url_field in fields.items():
        result[url_field] = static_url(payload.get(path_field))
    if payload.get("json_path"):
        result["json_url"] = static_url(payload["json_path"])
    return result


@router.post("/dataset")
def create_yolo_dataset(req: YOLODatasetReq):
    try:
        images = [
            {
                "image_path": resolve_image_path(image.image_path),
                "annotations": [box.model_dump() for box in image.annotations],
            }
            for image in req.images
        ]
        return _urls(
            dataset_builder.build_dataset(
                images=images,
                class_names=req.class_names,
                out_root=OUT,
                name=req.name,
                validation_split=req.validation_split,
            ),
            {"dataset_yaml": "dataset_yaml_url"},
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/train")
def train_yolo(req: YOLOTrainReq):
    # No lesson ceiling here, and nobody to charge a job to: a learner inside a lesson must
    # use /train/start with lesson_id.
    if req.lesson_id is not None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="ใช้ /train/start เมื่อเทรนในบทเรียน")
    try:
        _check_train_caps(req)
        require_dataset_yaml(req.dataset_yaml)
        return _urls(
            yolo_adapter.train(
                dataset_yaml=req.dataset_yaml,
                out_root=OUT,
                model_path=req.model_path,
                epochs=req.epochs,
                image_size=req.image_size,
                batch=req.batch,
                device=req.device,
                run_name=req.run_name,
            ),
            {},
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/detect")
def detect_yolo(req: YOLODetectReq):
    try:
        return _urls(
            yolo_adapter.detect(
                image_path=resolve_image_path(req.image_path),
                out_root=OUT,
                model_path=req.model_path or yolo_adapter.DEFAULT_MODEL,
                confidence=req.confidence,
                iou=req.iou,
                image_size=req.image_size,
                class_ids=req.class_ids,
                device=req.device,
            ),
            {"output_image_path": "output_image_url"},
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/gradcam")
def gradcam_yolo(req: YOLOGradCAMReq):
    try:
        return _urls(
            yolo_adapter.gradcam(
                image_path=resolve_image_path(req.image_path),
                out_root=OUT,
                model_path=req.model_path or yolo_adapter.DEFAULT_MODEL,
                method=req.method,
                target_layers=req.target_layers,
                confidence=req.confidence,
                target_class_ids=req.target_class_ids,
                device=req.device,
            ),
            {"overlay_path": "overlay_url", "heatmap_path": "heatmap_url"},
        )
    except (FileNotFoundError, ValueError, RuntimeError, IndexError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
