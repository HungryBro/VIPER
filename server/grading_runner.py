"""Grade submitted work (todo T9a).

The queue is the submissions table: up to grading_concurrency (admin setting, todo T11)
threads at once each take the oldest queued row, grade it in a process of its own (so that a run over its time can really be stopped), and
record the outcome. The child only reads the database; the thread that started it writes.
"""
import copy
import logging
import multiprocessing
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import Session

from . import grading, platform_settings, utils_io
from . import workflow_runner as runner
from .auth import utc_now
from .models import LessonActivity, LessonAsset, Submission, User
from .reference_runner import _json_safe, _one_line
from .routers import detection
from .routers.lesson_activities import LOCKED, _carry_job_id, _criteria, _has_answer, _starter_workflow, needs_reference

logger = logging.getLogger(__name__)

# Not used since todo T11: the admin setting grading_concurrency has this default.
GRADING_SLOTS = 4
# The pool's size; how many of its threads grade at once is the setting.
MAX_GRADING_SLOTS = platform_settings.SETTINGS["grading_concurrency"][1]
SYSTEM_FAILURE = "ระบบตรวจขัดข้อง"
# A reason that starts with this names a criterion: it is the manager's (submissions.py hides it).
CRITERIA_FAILURE = "ตรวจไม่ได้เพราะเกณฑ์ของบท"
# How long a child that has answered, or was told to stop, gets before it is forced.
_EXIT_GRACE_S = 5
# The database could not be reached: the same step is tried again after this long.
_DB_DOWN = (OperationalError, InterfaceError, PoolTimeout)
RETRY_S = 5

_executor = ThreadPoolExecutor(max_workers=MAX_GRADING_SLOTS, thread_name_prefix="viper-grading")
_slots = threading.Condition()
_running = 0


@dataclass
class _Job:
    submission_id: int
    queue_seq: int
    timeout_minutes: int


def submit() -> None:
    """Ask one slot to take the oldest queued row. Call once per row put in the queue."""
    _executor.submit(_work_logged)


def slots_changed() -> None:
    """The admin saved another grading_concurrency: waiting threads look at it again."""
    with _slots:
        _slots.notify_all()


def _has_free_slot() -> bool:
    with detection._job_db() as db:
        return _running < platform_settings.read(db)["grading_concurrency"]


@contextmanager
def _slot():
    """Wait until fewer than grading_concurrency gradings run. One already running finishes."""
    global _running
    with _slots:
        _slots.wait_for(_has_free_slot)
        _running += 1
    try:
        yield
    finally:
        with _slots:
            _running -= 1
            _slots.notify_all()


def _later(task, *args) -> None:
    timer = threading.Timer(RETRY_S, task, args)
    timer.daemon = True  # a database that stays down must not keep the server from stopping
    timer.start()


def _work_logged() -> None:
    try:
        work_once()
    except _DB_DOWN:  # nothing was claimed: the row still waits, and nobody else will ask for it
        logger.exception("grading worker: trying again in %s s", RETRY_S)
        _later(submit)
    except Exception:  # nobody reads the future: without this the error would vanish
        logger.exception("grading worker")


def requeue_interrupted() -> int:
    """At startup: work the last process was grading goes back to the queue (it keeps its
    place), and every queued row is asked for again."""
    with detection._job_db() as db:
        db.execute(update(Submission).where(Submission.status == "running").values(status="queued"))
        db.commit()
        waiting = len(list(db.scalars(select(Submission.id).where(
            Submission.status == "queued", Submission.deleted_at.is_(None)
        ))))
    for _ in range(waiting):
        submit()
    return waiting


def structure_now(activity: LessonActivity, workflow: dict) -> Optional[float]:
    """The structure percentage shown as soon as work is handed in: only when structure
    weighs something (plan 10)."""
    weighs = any(item["kind"] == "structure" and item["weight"] > 0 for item in _criteria(activity))
    if not (weighs and _has_answer(activity)):
        return None
    return grading.structure_pct(activity.answer_workflow, workflow)


def _with_current_locked(activity: LessonActivity, workflow: dict) -> dict:
    """The locked nodes as the answer has them NOW (it may have changed since the work was
    handed in, then regraded). Nothing of the learner's own is dropped here."""
    locked = {n["id"]: n for n in _starter_workflow(activity)["nodes"] if n["data"]["lesson_state"] == LOCKED}

    def fresh(node: dict) -> dict:
        new = copy.deepcopy(locked[node["id"]])
        if "position" in node:
            new["position"] = node["position"]
        _carry_job_id(node, new)
        return new

    nodes = [fresh(node) if node["id"] in locked else node for node in workflow["nodes"]]
    have = {node["id"] for node in workflow["nodes"]}
    nodes += [copy.deepcopy(node) for node_id, node in locked.items() if node_id not in have]
    return {**workflow, "nodes": nodes}


def _claim() -> Optional[_Job]:
    with detection._job_db() as db:
        while True:
            row = db.scalar(
                select(Submission)
                .where(Submission.status == "queued", Submission.deleted_at.is_(None))
                .order_by(Submission.queue_seq, Submission.id)
                .limit(1)
            )
            if row is None:
                return None
            taken = db.execute(
                update(Submission).where(Submission.id == row.id, Submission.status == "queued")
                .values(status="running")
            ).rowcount
            if not taken:
                db.commit()
                continue  # another slot got it first
            # One commit for the whole claim: if the database fails in here, the row is still queued.
            db.refresh(row)
            activity = db.get(LessonActivity, row.activity_id)
            if activity is None or activity.deleted_at is not None:
                row.status, row.failure_reason = "failed", SYSTEM_FAILURE
                db.commit()
                continue
            try:
                row.workflow = _with_current_locked(activity, row.workflow)
            except Exception:  # left in the queue, it would be first in line for ever
                logger.exception("workflow of submission %s", row.id)
                row.status, row.failure_reason = "failed", SYSTEM_FAILURE
                db.commit()
                continue
            row.activity_version = activity.version
            minutes = activity.timeout_minutes or platform_settings.read(db)["grading_timeout_minutes"]
            job = _Job(row.id, row.queue_seq, minutes)
            db.commit()
            return job


def work_once() -> bool:
    """Grade the oldest queued submission, if there is one, once a slot is free."""
    with _slot():
        return _grade_next()


def _grade_next() -> bool:
    job = _claim()
    if job is None:
        return False
    out_root = runner.new_run_dir()
    try:
        try:
            outcome, value = _run_process(
                _child, (job.submission_id, out_root, job.timeout_minutes * 60), job.timeout_minutes * 60
            )
        except Exception:
            logger.exception("grading process of submission %s", job.submission_id)
            outcome, value = "failed", SYSTEM_FAILURE
        if outcome == "timeout":
            outcome, value = "failed", f"ใช้เวลาตรวจเกิน {job.timeout_minutes} นาที"
        _record(job, outcome, value)
    finally:
        shutil.rmtree(out_root, ignore_errors=True)
    return True


def _run_process(target, args: tuple, timeout_s: float) -> tuple[str, object]:
    """target(connection, *args) in a new process, which sends back one (outcome, value).
    ("timeout", None) when it sends nothing in time; the process never outlives this call."""
    context = multiprocessing.get_context("spawn")  # no threads or connections copied over
    receive, send = context.Pipe(duplex=False)
    process = context.Process(target=target, args=(send, *args))
    process.start()
    send.close()  # so that a child that dies reads as end-of-file here
    answered = False
    try:
        if not receive.poll(timeout_s):
            return "timeout", None
        try:
            result = receive.recv()
        except EOFError:
            logger.error("grading process ended without an answer (exit code %s)", process.exitcode)
            return "failed", SYSTEM_FAILURE
        answered = True
        return result
    finally:
        receive.close()
        if answered:
            process.join(_EXIT_GRACE_S)
        if process.is_alive():
            process.terminate()
            process.join(_EXIT_GRACE_S)
        if process.is_alive():
            process.kill()
            process.join()


def _child(connection, submission_id: int, out_root: str, timeout_s: float) -> None:
    """The grading process."""
    try:
        outcome = "done", grade_submission(submission_id, out_root, timeout_s)
    except runner.WorkflowTimeout:
        outcome = "timeout", None
    except runner.WorkflowError as exc:
        outcome = "failed", _failure_reason(exc)
    except grading.GradingError as exc:  # not the learner's fault, and handing in again will not help
        logger.exception("grading submission %s", submission_id)
        outcome = "failed", f"{CRITERIA_FAILURE} {exc}"
    except Exception:
        logger.exception("grading submission %s", submission_id)
        outcome = "failed", SYSTEM_FAILURE
    connection.send(outcome)
    connection.close()


def _failure_reason(exc: Exception) -> str:
    if str(exc.__cause__) == runner.NO_MODEL:
        return runner.NO_MODEL
    node = getattr(exc, "node", None)
    return _one_line(f"โหนด {node} รันไม่สำเร็จ: {exc.__cause__}" if node else str(exc))


def grade_submission(submission_id: int, out_root: str, timeout_s: float) -> dict:
    """Run the submitted graph as the learner, then grade it. Reads only."""
    with detection._job_db() as db:
        row = db.get(Submission, submission_id)
        activity = db.get(LessonActivity, row.activity_id)
        lesson_id, user_id, workflow = row.lesson_id, row.user_id, row.workflow
        settings = {
            "criteria": _criteria(activity),
            "score_bands": activity.score_bands,
            "max_score": activity.max_score,
            "answer_workflow": activity.answer_workflow,
            "reference": activity.reference_results,
        }
        # The answer was saved again while this waited: no result of it is not the criteria's fault.
        rerunning = needs_reference(activity) and activity.reference_status != "done"

    # A session per lookup: a long run must not hold a transaction open.
    def resolve_input(reference: str) -> str:
        with detection._job_db() as db:
            return runner.lesson_input_resolver(db, lesson_id, db.get(User, user_id))(reference)

    def resolve_model(node: dict, dataset_yaml: Optional[str]) -> tuple[str, dict]:
        with detection._job_db() as db:
            return runner.training_job_resolver(db, lesson_id, db.get(User, user_id))(node, dataset_yaml)

    def open_target(asset_id: int) -> str:
        # The grader's own file: a target is usually hidden from the learner.
        with detection._job_db() as db:
            asset = db.get(LessonAsset, asset_id)
            if asset is None or asset.deleted_at is not None or asset.lesson_id != lesson_id or not asset.storage_key:
                raise ValueError("target file is gone")
            return utils_io.materialize(asset.storage_key)

    failures: dict[str, runner.NodeFailure] = {}  # Q177: a node of the learner's may fail alone
    outputs = runner.run_graph(
        workflow, out_root=out_root, resolve_input=resolve_input, resolve_model=resolve_model, timeout_s=timeout_s,
        failures=failures,
    )
    failures = {key: replace(lost, cause=_one_line(lost.cause)) for key, lost in failures.items()}
    try:
        result = grading.grade(
            **settings, learner_workflow=workflow, outputs=outputs, failures=failures, open_target=open_target,
        )
    except grading.GradingError as exc:
        if rerunning:
            raise RuntimeError("the answer is still being run") from exc
        raise
    return _json_safe(result)


def _record(job: _Job, outcome: str, value) -> None:
    """_finish, until the database takes it: the work is not graded a second time for that."""
    try:
        _finish(job, outcome, value)
    except _DB_DOWN:
        logger.exception("outcome of submission %s: trying again in %s s", job.submission_id, RETRY_S)
        _later(_record, job, outcome, value)


def _finish(job: _Job, outcome: str, value) -> None:
    with detection._job_db() as db:
        row = _locked_row(db, job.submission_id)
        # Regraded while it ran: it has a new place in the queue, and this answer is stale.
        if row is None or row.status != "running" or row.queue_seq != job.queue_seq:
            return
        row.status = outcome
        row.updated_at = row.graded_at = utc_now()
        if outcome == "done":
            row.failure_reason = None
            row.feedback = value
            row.structure_pct = value["structure_pct"]
            row.result_pct = value["result_pct"]
            row.total_pct = value["total_pct"]
            row.auto_score = value["score"]
            row.score = row.override_score if row.override_score is not None else row.auto_score
        else:
            # What an earlier grading gave stays: a failed regrade takes no mark away.
            row.failure_reason = value
        db.commit()


def _locked_row(db: Session, submission_id: int) -> Optional[Submission]:
    return db.scalar(select(Submission).where(Submission.id == submission_id).with_for_update())
