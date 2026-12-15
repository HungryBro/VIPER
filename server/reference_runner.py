"""Run a lesson's answer once and keep what grading compares against (todo T8).

One background thread, one answer at a time (the real grading queue is todo T9). The database
row is the record: submit() only says "look at this activity", and a run starts only when the
row is still pending, so queueing the same one twice does no harm.

Reference results are never sent to anyone: they sit in lesson_activities.reference_results
and their files in storage/reference/, which no endpoint serves. A manager may copy a
picture or a model out as a lesson file (keep_file).
"""
import logging
import math
import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Optional
from uuid import uuid4

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import platform_settings, utils_io
from .slots import FifoSlots
from . import workflow_runner as runner
from .algos.detection import yolo_adapter
from .models import Lesson, LessonActivity, LessonAsset, User
from .routers import detection
from .routers.courses import _lock_lessons
from .routers.lesson_activities import _check_asset_refs, answer_fingerprint, needs_reference
from .routers.lesson_assets import _asset_name, _save

logger = logging.getLogger(__name__)

# Not used since todo T11: the admin setting grading_timeout_minutes has this default.
DEFAULT_TIMEOUT_MINUTES = 5
SYSTEM_FAILURE = "ระบบรันเฉลยไม่สำเร็จ ลองบันทึกเฉลยอีกครั้ง"
INPUT_GONE = "ไฟล์ input ของเฉลยถูกลบหรือไม่ใช่ไฟล์ของบทนี้"
MODEL_UNSAFE = "ไฟล์ model นี้เปิดแบบปลอดภัยไม่ได้ จึงเก็บเป็นไฟล์ของบทไม่ได้"

# A pool as big as the largest reference_concurrency the admin may set (todo D2); the setting
# says how many answers run at once.
_executor = ThreadPoolExecutor(
    max_workers=platform_settings.SETTINGS["reference_concurrency"][1], thread_name_prefix="viper-reference"
)
slots = FifoSlots(_executor, lambda: platform_settings.read_now()["reference_concurrency"])
# What is left of an absolute path once the known server folders are gone: drop its folders.
_ABSOLUTE_FOLDERS = re.compile(r"(?<![\w.-])/(?:[^/\s'\":]+/)+")


@dataclass
class _Job:
    activity_id: int
    lesson_id: int
    owner_id: int
    answer: dict
    fingerprint: str
    timeout_s: float


def submit(activity_id: int) -> None:
    slots.submit(_run_logged, activity_id)


def _run_logged(activity_id: int) -> None:
    try:
        run_reference(activity_id)
    except Exception:  # nobody reads the future: without this the error would vanish
        logger.exception("answer run of activity %s", activity_id)


def requeue_interrupted() -> int:
    """At startup: a run the last process left running or still waiting is queued again.
    Only rows with answer_set_by were ever queued: older answers stay idle until a manager
    runs them, so starting the server never trains anything nobody asked for."""
    with detection._job_db() as db:
        rows = list(db.scalars(select(LessonActivity).where(
            LessonActivity.deleted_at.is_(None), LessonActivity.reference_status.in_(("pending", "running"))
        )))
        for row in rows:
            row.reference_status = "pending"
        db.commit()
        waiting = [row.id for row in rows if row.answer_set_by is not None and needs_reference(row)]
    for activity_id in waiting:
        submit(activity_id)
    return len(waiting)


def _locked(db: Session, activity_id: int) -> Optional[LessonActivity]:
    """The live activity, behind the same course lock its editing endpoints take."""
    activity = db.get(LessonActivity, activity_id)
    if activity is None:
        return None
    _lock_lessons(db, db.get(Lesson, activity.lesson_id).course_id)
    db.refresh(activity)
    return None if activity.deleted_at is not None else activity


def _claim(activity_id: int) -> Optional[_Job]:
    with detection._job_db() as db:
        activity = _locked(db, activity_id)
        if (
            activity is None
            or activity.reference_status != "pending"
            or activity.answer_set_by is None  # nobody to read files and train as
            or not needs_reference(activity)
        ):
            return None
        job = _Job(
            activity.id,
            activity.lesson_id,
            activity.answer_set_by,
            activity.answer_workflow,
            answer_fingerprint(activity),
            (activity.timeout_minutes or platform_settings.read(db)["grading_timeout_minutes"]) * 60,
        )
        activity.reference_status = "running"
        db.commit()
        return job


def run_reference(activity_id: int) -> None:
    """Take a pending activity to done or failed. Does nothing for any other row."""
    job = _claim(activity_id)
    if job is None:
        return
    out_root = runner.new_run_dir()
    stored: list[str] = []
    try:
        try:
            outcome, results = "done", {"nodes": _run(job, out_root, stored)}
        except runner.WorkflowError as exc:
            outcome, results = "failed", {"error": _one_line(str(exc))}
        except Exception:
            logger.exception("answer run of activity %s", job.activity_id)
            outcome, results = "failed", {"error": SYSTEM_FAILURE}
        kept = _finish(job, outcome, {"fingerprint": job.fingerprint, **results})
        if outcome == "failed" or not kept:
            _delete_keys(stored)
    finally:
        shutil.rmtree(out_root, ignore_errors=True)


def _finish(job: _Job, outcome: str, results: dict) -> bool:
    """Record the outcome, unless the answer changed (or the Lab went) while it ran."""
    with detection._job_db() as db:
        activity = _locked(db, job.activity_id)
        if activity is None or answer_fingerprint(activity) != job.fingerprint:
            return False
        replaced = activity.reference_results
        activity.reference_status, activity.reference_results = outcome, results
        db.commit()
    delete_reference_files(replaced)
    return True


def _one_line(message: str) -> str:
    lines = runner._without_server_paths(message).strip().splitlines()
    return (_ABSOLUTE_FOLDERS.sub("", lines[0])[:300] if lines else "") or SYSTEM_FAILURE


def _run(job: _Job, out_root: str, stored: list) -> dict:
    with detection._job_db() as db:
        gone = _check_asset_refs(db, job.lesson_id, job.answer)
    if gone:
        names = ", ".join(sorted({item["node_id"] for item in gone}))
        raise runner.WorkflowError(f"{INPUT_GONE} (โหนด {names})")

    def resolve_input(reference: str) -> str:
        # A session per file: training can take hours and must not hold a transaction open.
        with detection._job_db() as db:
            owner = db.get(User, job.owner_id)
            return runner.lesson_input_resolver(db, job.lesson_id, owner)(reference)

    results = runner.run_graph(
        job.answer,
        out_root=out_root,
        resolve_input=resolve_input,
        resolve_model=lambda node, dataset_yaml: _train(job, resolve_input, node, dataset_yaml, out_root),
        timeout_s=job.timeout_s,
    )
    return _keep(job, results, stored)


def _train(job: _Job, resolve_input, node: dict, dataset_yaml: Optional[str], out_root: str) -> tuple[str, dict]:
    """resolve_model of the answer: train it for real, as a training_jobs row of the setter,
    on the one training worker everybody shares. The model lands inside out_root (private)."""
    if dataset_yaml is None:
        raise ValueError("ต้องต่อโหนด YOLO Dataset Builder ก่อนเทรน")
    params = runner.detection_params(runner._params(node))
    base = runner._allowed_model(resolve_input, runner._text(params.get("model_path")) or yolo_adapter.DEFAULT_MODEL)
    settings = {key: params[key] for key in ("epochs", "image_size", "batch") if params.get(key) is not None}
    request = detection.YOLOTrainReq(
        dataset_yaml=dataset_yaml, model_path=base, lesson_id=job.lesson_id, **settings
    )
    detection._check_train_caps(request)  # a ceiling the admin lowered holds for an answer too
    job_id = uuid4().hex
    detection._update_training_job(
        job_id, job_id=job_id, status="queued", current_epoch=0, total_epochs=request.epochs, progress=0.0,
        message="Waiting to start…", user_id=job.owner_id, lesson_id=job.lesson_id, epochs=request.epochs,
    )

    def train() -> None:
        with yolo_adapter.allow_model(base):  # set on the training thread: it does not inherit ours
            detection._run_training_job(job_id, request, out_root=out_root)

    detection.train_slots.submit(train).result()
    done = detection._training_job_snapshot(job_id)
    if done["status"] != "success":
        raise ValueError(f"เทรนไม่สำเร็จ: {done.get('error') or done['status']}")
    model = done["result"].get("best_model_path")
    if not model or not os.path.isfile(model):
        raise ValueError("เทรนไม่สำเร็จ: ไม่มีไฟล์ model")
    return model, runner._training_map(done["result"].get("run_dir"), root=out_root)


def _json_safe(value):
    """Metrics as the database accepts them: plain types, and no bare Infinity or NaN."""
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "tolist"):  # numpy
        return _json_safe(value.tolist())
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)  # float() reads "inf" back (PSNR of identical pictures)
    return value


def _keep(job: _Job, results: dict, stored: list) -> dict:
    """{node_id: {type, metrics, files: {image|preview|mask|model: storage key}}}.
    Input nodes are left out: their pictures are the lesson files themselves."""
    kept, keys = {}, {}
    for node_id, output in results.items():
        if output.node_type in ("image-input", "multi-image-input"):
            continue
        paths = {
            "image": output.image_path,
            "preview": output.preview_path,
            "mask": output.mask_path,
            # Only the model this run trained: detect and evaluation just used one.
            "model": output.model_path if output.node_type == "yolo-train" else None,
        }
        files = {}
        for name, path in paths.items():
            if not path:
                continue
            if path not in keys:
                ext = os.path.splitext(path)[1].lower() or ".bin"
                with open(path, "rb") as handle:
                    keys[path] = utils_io.store_bytes(f"reference/{job.lesson_id}", handle.read(), ext)
                stored.append(keys[path])
            files[name] = keys[path]
        kept[node_id] = {"type": output.node_type, "metrics": _json_safe(output.metrics), "files": files}
    return kept


def _delete_keys(keys) -> None:
    for key in keys:
        try:
            os.remove(utils_io.storage_path(key))
        except (OSError, ValueError):
            pass


def delete_reference_files(results: Optional[dict]) -> None:
    """Remove the files of reference results that no row names any more."""
    nodes = (results or {}).get("nodes") or {}
    _delete_keys({key for node in nodes.values() for key in node.get("files", {}).values()})


def _load_safely(path: str) -> None:
    """torch.load(weights_only=True) with Ultralytics' list of its own model classes: a plain
    weights_only load refuses every YOLO checkpoint, and this one still runs no pickled code."""
    from ultralytics.nn.tasks import torch_safe_load  # late: heavy

    torch_safe_load(path, safe_only=True)


def keep_file(db: Session, activity: LessonActivity, node_id: str, output: str, user: User, request: Request):
    """A new lesson file (source=answer_run, open to learners) copied from the reference
    results. The caller has checked that `user` manages the course."""
    if activity.reference_status != "done":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="ยังไม่มีผลของเฉลย")
    node = (activity.reference_results or {}).get("nodes", {}).get(node_id)
    key = node["files"].get(output) if node else None
    path = utils_io.storage_path(key) if key else None
    if path is None or not os.path.isfile(path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ไม่พบผลของโหนดนี้")
    with open(path, "rb") as handle:
        data = handle.read()
    if output == "model":
        try:
            _load_safely(path)
        except Exception as exc:
            logger.warning("answer model of activity %s refused: %s", activity.id, exc)
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=MODEL_UNSAFE) from exc
        kind, ext, content_type = "model", ".pt", "application/octet-stream"
    else:
        kind, ext, content_type = utils_io.checked_lesson_asset(None, data)
    label = next(
        (item["data"].get("label") for item in activity.answer_workflow["nodes"] if item["id"] == node_id), None
    )
    name = _asset_name(f"{label or node['type']} {output} (เฉลย v{activity.version}){ext}", ext)
    new_key = utils_io.store_bytes(f"lesson_assets/{activity.lesson_id}", data, ext)
    asset = LessonAsset(
        lesson_id=activity.lesson_id, kind=kind, name=name, storage_key=new_key, size=len(data),
        content_type=content_type, created_by=user.id, source="answer_run", hidden_from_learners=False,
        answer_version=activity.version,
    )
    try:
        return _save(db, asset, user, request)
    except BaseException:
        _delete_keys([new_key])
        raise
