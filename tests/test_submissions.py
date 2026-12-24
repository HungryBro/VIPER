"""Handing work in, the grading queue and who sees what (todo T9a).

Submitting only asks a slot to look at the queue (conftest.queued_gradings holds the asks), so
each test runs grading_runner.work_once itself. The grading process is replaced by a plain
call, except in the tests about the process itself: a real child cannot see an in-memory
database or a monkeypatch.
"""
import json
import multiprocessing
import os
import threading
import time

os.environ["AUTO_CREATE_TABLES"] = "false"

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import Session

import test_lesson_assets
from server import grading, grading_runner, utils_io
from server import workflow_runner as runner
from server.auth import utc_now
from server.models import AuditLog, Enrollment, LessonActivity, LessonDraft, PlatformSetting, Submission, TrainingJob, User
from server.routers import submissions as submission_routes
from test_courses_api import set_course, set_user
from test_lesson_assets import env  # noqa: F401  (a fixture)
from test_reference_runner import base, run_queued, set_answer, small_answer
from test_workflow_runner import add_job, edge, graph, lab, node  # noqa: F401  (lab is a fixture)

STRUCTURE_ONLY = [{"id": "s", "kind": "structure", "metric": "structure", "weight": 100}]


class _Box:
    def send(self, value):
        self.value = value

    def close(self):
        pass


@pytest.fixture
def inline(monkeypatch):
    """Run the grading process's function here."""
    def call(target, args, timeout_s):
        box = _Box()
        target(box, *args)
        return box.value

    monkeypatch.setattr(grading_runner, "_run_process", call)


def put_activity(lab, **changes) -> None:
    response = lab["login"]("a").put(base(lab), json=changes)
    assert response.status_code == 200, response.text


def setup(lab, queued, *, answer=None, states=None, criteria=None) -> None:
    """A Lab: image (locked) -> otsu (hidden), its answer already run."""
    set_answer(lab, answer or small_answer(lab))
    if criteria:
        put_activity(lab, criteria=criteria)
    run_queued(queued)
    put_activity(lab, node_states=states or {"img": "locked"})


def draft_url(lab) -> str:
    return f"/api/lessons/{lab['lesson']}/draft"


def save_draft(lab, nodes=(), edges=(), who="learner"):
    """The starter plus the learner's own nodes, saved the way the Lab saves it."""
    client = lab["login"](who)
    workflow = client.get(draft_url(lab)).json()["workflow"]
    ids = {n["id"] for n in nodes}
    workflow["nodes"] = [n for n in workflow["nodes"] if n["id"] not in ids] + list(nodes)
    workflow["edges"] += list(edges)
    response = client.put(draft_url(lab), json={"workflow": workflow})
    assert response.status_code == 200, response.text
    return response.json()["workflow"]


def submit(lab, who="learner"):
    return lab["login"](who).post(f"/api/lessons/{lab['lesson']}/submissions")


def hand_in(lab, who="learner") -> int:
    """A right answer of the default Lab: its own otsu on the locked picture."""
    save_draft(lab, [node("mine", "otsu")], [edge("img", "mine")], who=who)
    response = submit(lab, who)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def grade_all() -> None:
    while grading_runner.work_once():
        pass


def view(lab, submission_id, who="learner"):
    return lab["login"](who).get(f"/api/submissions/{submission_id}")


def listing(lab, who="a"):
    return lab["login"](who).get(f"/api/lessons/{lab['lesson']}/submissions")


def override(lab, submission_id, score, who="a", reason="ดูงานแล้ว"):
    return lab["login"](who).patch(f"/api/submissions/{submission_id}/score", json={"score": score, "reason": reason})


def regrade(lab, who="a"):
    return lab["login"](who).post(f"/api/lessons/{lab['lesson']}/submissions/regrade")


def stored(lab, submission_id) -> Submission:
    with Session(lab["engine"]) as db:
        row = db.get(Submission, submission_id)
        db.expunge_all()
        return row


def set_row(lab, submission_id, **values) -> None:
    with Session(lab["engine"]) as db:
        row = db.get(Submission, submission_id)
        for key, value in values.items():
            setattr(row, key, value)
        db.commit()


def audit_actions(lab) -> list[str]:
    with Session(lab["engine"]) as db:
        return list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))


def enroll_second(lab) -> None:
    assert lab["login"]("outsider").post(f"/api/courses/{lab['course']}/enroll").status_code == 200


# ---- handing in and grading ----

def test_a_right_answer_is_queued_then_graded_full_marks(lab, queued_reference_runs, queued_gradings, inline):
    setup(lab, queued_reference_runs)
    submission_id = hand_in(lab)

    waiting = view(lab, submission_id).json()
    assert (waiting["status"], waiting["queue_ahead_rounds"], waiting["score"]) == ("queued", 1, None)
    assert waiting["structure_pct"] is None  # structure weighs nothing here
    assert len(queued_gradings) == 1

    grade_all()

    done = view(lab, submission_id).json()
    assert done["status"] == "done", done
    assert (done["total_pct"], done["score"], done["best_score"], done["max_score"]) == (100, 10, 10, 10)
    assert done["queue_ahead_rounds"] is None
    assert stored(lab, submission_id).auto_score == 10
    runs = os.path.join(utils_io.PRIVATE_CACHE_DIR, "runs")
    assert not os.path.exists(runs) or not os.listdir(runs)
    assert "submission.create" in audit_actions(lab)


def test_structure_is_shown_at_once_when_it_weighs_something(lab, queued_reference_runs):
    setup(lab, queued_reference_runs, criteria=STRUCTURE_ONLY)
    save_draft(lab)

    body = submit(lab).json()

    assert (body["status"], body["total_pct"]) == ("queued", None)
    assert body["structure_pct"] == 25  # one node of two, no edge of one


# ---- who may hand in ----

def test_who_may_not_hand_in(lab, queued_reference_runs):
    setup(lab, queued_reference_runs)
    assert submit(lab).status_code == 409  # nothing saved yet
    assert submit(lab, "outsider").status_code == 404
    assert submit(lab, "a").status_code == 403  # manages the course, is not enrolled
    assert submit(lab, None).status_code == 401

    save_draft(lab)
    set_course(lab["engine"], lab["course"], status="archived")
    refused = submit(lab)
    assert refused.status_code == 409, refused.text


def test_not_before_the_answer_has_run(lab, queued_reference_runs):
    set_answer(lab, small_answer(lab))  # never run
    put_activity(lab, node_states={"img": "locked"})
    save_draft(lab)

    refused = submit(lab)

    assert (refused.status_code, refused.json()["detail"]) == (409, submission_routes.REFERENCE_NOT_READY)


# ---- what is really graded ----

def test_locked_nodes_are_the_answers_and_hidden_ones_are_gone(lab, queued_reference_runs):
    answer = small_answer(lab)
    answer["nodes"][0]["data"]["payload"]["name"] = "answer.png"
    setup(lab, queued_reference_runs, answer=answer)
    save_draft(lab)
    # A draft the server did not clean (an old one, or a changed browser): written straight in.
    with Session(lab["engine"]) as db:
        draft = db.scalar(select(LessonDraft))
        workflow = json.loads(json.dumps(draft.workflow))
        workflow["nodes"][0]["data"]["payload"] = {"url": "/api/lesson-assets/999/file", "name": "mine.png"}
        workflow["nodes"].append(node("bin", "otsu", params={"smuggled": True}))  # "bin" is hidden
        draft.workflow = workflow
        db.commit()
    body = submit(lab).json()

    graded = {n["id"]: n for n in stored(lab, body["id"]).workflow["nodes"]}
    assert set(graded) == {"img"}
    assert graded["img"]["data"]["payload"] == answer["nodes"][0]["data"]["payload"]


# ---- YOLO Train: the learner's own job ----

def train_lab(lab, queued) -> None:
    answer = graph([node("train", "yolo-train", params={"epochs": 2})])
    setup(lab, queued, answer=answer, states={"train": "locked"}, criteria=STRUCTURE_ONLY)


def train_with(job_id, **progress) -> dict:
    return node("train", "yolo-train", params={"epochs": 99}, training_progress={"job_id": job_id, **progress})


def test_the_job_id_survives_saving_a_draft_and_nothing_else_of_the_progress(lab, queued_reference_runs):
    set_answer(lab, graph([node("train", "yolo-train", params={"epochs": 2}, training_progress={"job_id": "key"})]))
    run_queued(queued_reference_runs)
    put_activity(lab, node_states={"train": "editable"}, criteria=STRUCTURE_ONLY)
    own = [
        node("own", "yolo-train", training_progress={"job_id": "j" * 65}),
        node("other", "otsu", training_progress={"job_id": "job-9"}),
    ]

    saved = save_draft(lab, [train_with("job-1", progress=50, message="x"), *own])

    payloads = {n["id"]: n["data"]["payload"] for n in saved["nodes"]}
    assert payloads["train"]["training_progress"] == {"job_id": "job-1"}
    assert "training_progress" not in payloads["own"] and "training_progress" not in payloads["other"]
    again = lab["login"]("learner").get(draft_url(lab)).json()
    assert again["workflow"] == saved and again["adjusted"] is False
    # Never in the answer, nor in the answer's Template.
    manager = lab["login"]("a")
    assert "training_progress" not in manager.get(base(lab)).text
    assert "training_progress" not in manager.get(f"/api/lessons/{lab['lesson']}/answer-template").text


def test_a_locked_train_node_keeps_the_learners_job_and_the_answers_settings(lab, queued_reference_runs):
    train_lab(lab, queued_reference_runs)
    add_job(lab, job_id="job-1")
    saved = save_draft(lab, [train_with("job-1")])
    assert saved["nodes"][0]["data"]["payload"] == {"params": {"epochs": 2}, "training_progress": {"job_id": "job-1"}}

    body = submit(lab).json()

    assert stored(lab, body["id"]).workflow["nodes"][0]["data"]["payload"] == saved["nodes"][0]["data"]["payload"]


def test_someone_elses_job_id_fails_with_no_model(lab, queued_reference_runs, inline):
    train_lab(lab, queued_reference_runs)
    add_job(lab, job_id="theirs", who="a")
    save_draft(lab, [train_with("theirs")])

    response = submit(lab)  # Q178: refused when handed in, no longer by grading

    assert (response.status_code, response.json()["detail"]) == (409, submission_routes.NO_TRAINED_MODEL)


def test_the_learners_own_job_is_used(lab, queued_reference_runs, inline):
    train_lab(lab, queued_reference_runs)
    add_job(lab, job_id="mine")
    save_draft(lab, [train_with("mine")])
    submission_id = submit(lab).json()["id"]

    grade_all()

    assert view(lab, submission_id).json()["status"] == "done"


# ---- what a learner is told ----

def test_a_learner_is_told_no_reference_value_or_hidden_node(lab, queued_reference_runs, inline):
    criteria = [
        {"id": "m", "kind": "mask", "metric": "iou", "node_type": "otsu", "weight": 50},
        {"id": "s", "kind": "structure", "metric": "structure", "weight": 50},
    ]
    setup(lab, queued_reference_runs, criteria=criteria)
    save_draft(lab)  # no otsu of their own
    submission_id = submit(lab).json()["id"]
    grade_all()

    response = view(lab, submission_id)

    body = response.json()
    assert body["status"] == "done", body
    assert "otsu" not in response.text  # the hidden node's type, which grading.py names
    mask = body["criteria"][0]
    assert set(mask) == {"id", "kind", "weight", "pct", "raw", "reason", "warning"}
    assert mask["reason"] == submission_routes.MISSING_NODE
    assert not {"workflow", "feedback", "auto_score", "override_reason", "override_score"} & set(body)
    manager = view(lab, submission_id, "a").json()
    assert manager["feedback"]["criteria"][0]["reason"] == "ไม่พบโหนด otsu ในงาน"


def test_a_learner_gets_nothing_of_a_criterion_of_weight_0(lab, queued_reference_runs, inline):
    setup(lab, queued_reference_runs)
    submission_id = hand_in(lab)
    grade_all()
    feedback = stored(lab, submission_id).feedback
    unusable = [
        {"id": item_id, "kind": "mask", "metric": "iou", "weight": 0, "pct": 0.0, "raw": None,
         "reason": reason, "warning": None}
        for item_id, reason in (("no-reference", grading.NO_REFERENCE), ("bad-target", grading.BAD_TARGET))
    ]
    set_row(lab, submission_id, feedback={**feedback, "criteria": feedback["criteria"] + unusable})
    weighed = [item["id"] for item in feedback["criteria"] if item["weight"]]
    assert weighed

    mine_url = f"/api/lessons/{lab['lesson']}/submissions/mine"
    one = view(lab, submission_id)
    mine = lab["login"]("learner").get(mine_url)
    everyone = listing(lab, "learner")
    assert (one.status_code, mine.status_code, everyone.status_code) == (200, 200, 403)
    assert [item["id"] for item in one.json()["criteria"]] == weighed
    assert [item["id"] for item in mine.json()["submissions"][0]["criteria"]] == weighed
    for response in (one, mine, everyone):
        for secret in ("no-reference", "bad-target", grading.NO_REFERENCE, grading.BAD_TARGET):
            assert secret not in response.text, secret

    for response in (view(lab, submission_id, "a"), override(lab, submission_id, 5)):
        shown = {item["id"]: item["reason"] for item in response.json()["criteria"]}
        assert (shown["no-reference"], shown["bad-target"]) == (grading.NO_REFERENCE, grading.BAD_TARGET)


def test_a_warning_about_the_reference_value_is_not_passed_on():
    item = {"id": "c", "kind": "count", "weight": 100, "pct": 0.0, "raw": 3.0, "reason": None,
            "metric": "count_pct", "warning": grading.ZERO_COUNT, "reference": 0}

    shown = submission_routes._learner_criterion(item).model_dump()

    assert shown["warning"] is None and "reference" not in shown and "metric" not in shown
    item["warning"] = grading.RESIZED_MASK
    assert submission_routes._learner_criterion(item).warning == grading.RESIZED_MASK


def test_nobody_else_can_read_or_change_a_submission(lab, queued_reference_runs):
    setup(lab, queued_reference_runs)
    submission_id = hand_in(lab)
    enroll_second(lab)  # a classmate

    for who in ("outsider", "b"):  # classmate, another teacher
        assert view(lab, submission_id, who).status_code == 404
        assert override(lab, submission_id, 10, who).status_code == 404
        assert listing(lab, who).status_code == 403
        assert regrade(lab, who).status_code == 403
    assert override(lab, submission_id, 10, "learner").status_code == 403
    assert listing(lab, "learner").status_code == 403
    assert regrade(lab, "learner").status_code == 403
    assert view(lab, submission_id, None).status_code == 401
    assert view(lab, submission_id + 1).status_code == 404
    assert stored(lab, submission_id).override_score is None
    for who in ("a", "admin"):
        assert view(lab, submission_id, who).json()["user_name"] == "learner"


# ---- a learner's own history ----

def mine(lab, who="learner"):
    return lab["login"](who).get(f"/api/lessons/{lab['lesson']}/submissions/mine")


def test_my_history_is_only_mine_newest_first_and_marks_the_best(lab, queued_reference_runs, inline):
    setup(lab, queued_reference_runs)
    enroll_second(lab)
    theirs = hand_in(lab, who="outsider")
    assert mine(lab).json() == {"best_submission_id": None, "submissions": []}
    save_draft(lab)
    first = submit(lab).json()["id"]  # no otsu: 0
    second = hand_in(lab)  # 10
    third = hand_in(lab)  # 10 again: the badge stays on the second
    grade_all()

    body = mine(lab).json()

    assert [item["id"] for item in body["submissions"]] == [third, second, first]
    assert theirs not in [item["id"] for item in body["submissions"]]
    assert body["best_submission_id"] == second
    assert [item["id"] for item in mine(lab, "outsider").json()["submissions"]] == [theirs]


def test_my_history_is_404_without_an_enrollment(lab, queued_reference_runs):
    setup(lab, queued_reference_runs)
    hand_in(lab)

    for who in ("outsider", "b", "a"):
        assert mine(lab, who).status_code == 404
    assert mine(lab, None).status_code == 401


def test_my_history_tells_no_reference_value_or_hidden_node(lab, queued_reference_runs, inline):
    criteria = [{"id": "m", "kind": "mask", "metric": "iou", "node_type": "otsu", "weight": 100}]
    setup(lab, queued_reference_runs, criteria=criteria)
    save_draft(lab)
    submit(lab)
    grade_all()

    response = mine(lab)

    item = response.json()["submissions"][0]
    assert item["criteria"][0]["reason"] == submission_routes.MISSING_NODE
    assert "otsu" not in response.text
    assert not {"workflow", "feedback", "auto_score", "override_reason", "override_score", "user_id"} & set(item)


# ---- scores ----

def test_the_best_attempt_counts_and_an_override_replaces_its_own_attempt(lab, queued_reference_runs, inline):
    setup(lab, queued_reference_runs)
    save_draft(lab)
    first = submit(lab).json()["id"]  # no otsu: 0
    second = hand_in(lab)  # 10
    grade_all()

    assert view(lab, first).json()["best_score"] == 10
    assert override(lab, second, 4).status_code == 200
    assert view(lab, first).json()["best_score"] == 4
    assert override(lab, first, 7).status_code == 200
    body = view(lab, second).json()
    assert (body["score"], body["best_score"], body["overridden"]) == (4, 7, True)

    learner = listing(lab).json()["learners"][0]
    assert (learner["best_score"], learner["attempts"]) == (7, 2)
    assert [item["score"] for item in learner["submissions"]] == [7, 4]
    detail = view(lab, second, "a").json()
    assert (detail["auto_score"], detail["override_score"], detail["override_reason"]) == (10, 4, "ดูงานแล้ว")
    assert "submission.score_override" in audit_actions(lab)


@pytest.mark.parametrize("payload", [
    {"score": 11, "reason": "x"}, {"score": -1, "reason": "x"}, {"score": 5, "reason": "   "}, {"score": 5},
])
def test_an_override_needs_a_score_in_range_and_a_reason(lab, queued_reference_runs, payload):
    setup(lab, queued_reference_runs)
    submission_id = hand_in(lab)

    response = lab["login"]("a").patch(f"/api/submissions/{submission_id}/score", json=payload)

    assert response.status_code == 422, response.text


def test_regrade_queues_every_submission_again_and_keeps_the_override(lab, queued_reference_runs, queued_gradings,
                                                                      inline):
    setup(lab, queued_reference_runs)
    first, second = hand_in(lab), hand_in(lab)
    grade_all()
    override(lab, first, 3)
    put_activity(lab, score_bands=[[50, 8]])
    queued_gradings.clear()

    assert regrade(lab).json() == {"queued": 2}

    assert [stored(lab, i).status for i in (first, second)] == ["queued", "queued"]
    assert len(queued_gradings) == 2
    assert view(lab, second).json()["score"] == 10  # the old mark stays until the new one
    grade_all()
    a, b = view(lab, first).json(), view(lab, second).json()
    assert (a["score"], b["score"]) == (3, 8)
    version = lab["login"]("a").get(base(lab)).json()["version"]
    assert a["activity_version"] == b["activity_version"] == version
    assert "activity.regrade" in audit_actions(lab)


def test_deleting_the_lab_and_saving_the_answer_template_count_submissions(lab, queued_reference_runs):
    setup(lab, queued_reference_runs)
    hand_in(lab)
    manager = lab["login"]("a")
    saved = manager.put(f"/api/lessons/{lab['lesson']}/answer-template", json={"workflow": small_answer(lab)})

    assert saved.json()["submission_count"] == 1
    assert manager.delete(base(lab)).json() == {"submission_count": 1}


# ---- failures, restarts, the queue ----

def test_over_time_is_failed_and_says_the_minutes(lab, queued_reference_runs, monkeypatch):
    setup(lab, queued_reference_runs, criteria=STRUCTURE_ONLY)
    put_activity(lab, timeout_minutes=2)
    save_draft(lab)
    submission_id = submit(lab).json()["id"]
    monkeypatch.setattr(grading_runner, "_run_process", lambda target, args, timeout_s: ("timeout", None))

    grade_all()

    row = stored(lab, submission_id)
    assert (row.status, row.failure_reason) == ("failed", "ใช้เวลาตรวจเกิน 2 นาที")
    assert row.structure_pct == 25


def set_setting(lab, name: str, value: int) -> None:
    with Session(lab["engine"]) as db:
        db.merge(PlatformSetting(key=name, value=value))
        db.commit()


@pytest.mark.parametrize("own, minutes", [(None, 7), (2, 2), (30, 30)])
def test_the_admins_timeout_is_for_a_lab_that_sets_none(lab, queued_reference_runs, monkeypatch, own, minutes):
    """Q228: a default, not a ceiling."""
    setup(lab, queued_reference_runs, criteria=STRUCTURE_ONLY)
    save_draft(lab)
    put_activity(lab, timeout_minutes=own)
    submission_id = submit(lab).json()["id"]
    set_setting(lab, "grading_timeout_minutes", 7)  # read when grading starts, not when handed in
    given = []
    monkeypatch.setattr(
        grading_runner, "_run_process", lambda target, args, timeout_s: given.append(timeout_s) or ("timeout", None)
    )

    grade_all()

    assert given == [minutes * 60]
    assert stored(lab, submission_id).failure_reason == f"ใช้เวลาตรวจเกิน {minutes} นาที"


def test_a_node_that_fails_is_named_and_a_broken_reference_is_the_criterions_fault(lab, queued_reference_runs, inline):
    setup(lab, queued_reference_runs)
    save_draft(lab, [node("mine", "sift")])  # sift with no picture
    broken = submit(lab).json()["id"]
    grade_all()
    body = view(lab, broken).json()  # Q177: the work is graded; that node alone gives nothing
    assert (body["status"], body["failure_reason"], body["total_pct"]) == ("done", None, 0), body

    good = hand_in(lab)
    with Session(lab["engine"]) as db:
        db.scalar(select(LessonActivity)).reference_results = None
        db.commit()
    grade_all()
    assert view(lab, good).json()["failure_reason"] == submission_routes.CRITERIA_FAILURE_FOR_LEARNER


def forget_reference(lab, **changes) -> None:
    with Session(lab["engine"]) as db:
        activity = db.scalar(select(LessonActivity))
        activity.reference_results = None
        for key, value in changes.items():
            setattr(activity, key, value)
        db.commit()


def test_only_the_manager_is_told_which_criterion_could_not_be_graded(lab, queued_reference_runs, inline):
    setup(lab, queued_reference_runs)
    submission_id = hand_in(lab)
    [item_id] = [item["id"] for item in lab["login"]("a").get(base(lab)).json()["criteria"] if item["weight"]]
    forget_reference(lab)
    grade_all()

    reason = view(lab, submission_id, "a").json()["failure_reason"]
    assert reason == f"{grading_runner.CRITERIA_FAILURE} เกณฑ์ {item_id}: {grading.NO_REFERENCE}"

    mine_url = f"/api/lessons/{lab['lesson']}/submissions/mine"
    for stored_reason in (reason, f"{grading_runner.CRITERIA_FAILURE} เกณฑ์ {item_id}: {grading.BAD_TARGET}"):
        set_row(lab, submission_id, failure_reason=stored_reason)
        one = view(lab, submission_id)
        mine = lab["login"]("learner").get(mine_url)
        everyone = listing(lab, "learner")
        assert (one.status_code, mine.status_code, everyone.status_code) == (200, 200, 403)
        told = (one.json()["failure_reason"], mine.json()["submissions"][0]["failure_reason"])
        assert told == (submission_routes.CRITERIA_FAILURE_FOR_LEARNER,) * 2
        for response in (one, mine, everyone):
            for secret in (item_id, grading.NO_REFERENCE, grading.BAD_TARGET, grading_runner.CRITERIA_FAILURE):
                assert secret not in response.text, secret


@pytest.mark.parametrize("cause", ["crash", "answer still running"])
def test_any_other_failure_is_still_the_systems_fault(lab, queued_reference_runs, inline, monkeypatch, cause):
    setup(lab, queued_reference_runs)
    submission_id = hand_in(lab)
    if cause == "crash":
        def crash(**kwargs):
            raise RuntimeError("boom")

        monkeypatch.setattr(grading, "grade", crash)
    else:
        forget_reference(lab, reference_status="pending")
    grade_all()

    assert view(lab, submission_id, "a").json()["failure_reason"] == grading_runner.SYSTEM_FAILURE
    assert view(lab, submission_id).json()["failure_reason"] == "ระบบตรวจขัดข้อง กรุณาส่งใหม่อีกครั้ง"


def test_a_restart_puts_running_work_back_in_the_queue(lab, queued_reference_runs, queued_gradings, inline):
    setup(lab, queued_reference_runs)
    first, second = hand_in(lab), hand_in(lab)
    set_row(lab, first, status="running")
    queued_gradings.clear()

    assert grading_runner.requeue_interrupted() == 2

    assert [stored(lab, i).status for i in (first, second)] == ["queued", "queued"]
    assert len(queued_gradings) == 2
    grade_all()
    assert [stored(lab, i).status for i in (first, second)] == ["done", "done"]


def test_an_answer_that_arrives_after_a_regrade_is_dropped(lab, queued_reference_runs):
    setup(lab, queued_reference_runs)
    submission_id = hand_in(lab)
    job = grading_runner._claim()
    regrade(lab)

    grading_runner._finish(job, "failed", "เก่า")

    row = stored(lab, submission_id)
    assert (row.status, row.failure_reason) == ("queued", None)


@pytest.fixture
def file_lab(tmp_path, monkeypatch, request):
    """lab on a database file: other threads and a real grading process can read it."""
    url = f"sqlite:///{tmp_path / 'viper.db'}"
    monkeypatch.setattr(
        test_lesson_assets, "make_engine",
        lambda: create_engine(url, connect_args={"check_same_thread": False, "timeout": 30}),
    )
    found = request.getfixturevalue("lab")
    # what the child reads at import
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("N2N_OUT", utils_io.OUT)
    monkeypatch.setenv("VIPER_STORAGE_DIR", utils_io.STORAGE_DIR)
    return found


def test_ten_submissions_never_run_more_than_the_slots(file_lab, queued_reference_runs, monkeypatch):
    setup(file_lab, queued_reference_runs, criteria=STRUCTURE_ONLY)
    save_draft(file_lab)
    ids = [submit(file_lab).json()["id"] for _ in range(10)]
    rounds = [view(file_lab, i).json()["queue_ahead_rounds"] for i in ids]
    assert rounds == [1, 1, 1, 1, 2, 2, 2, 2, 3, 3]

    lock, running, seen = threading.Lock(), [], []

    def slow(target, args, timeout_s):
        with lock:
            running.append(args[0])
            seen.append(len(running))
        time.sleep(0.3)
        with lock:
            running.remove(args[0])
        return "failed", "x"

    monkeypatch.setattr(grading_runner, "_run_process", slow)
    futures = [grading_runner._executor.submit(grading_runner.work_once) for _ in ids]

    assert all(future.result(timeout=60) for future in futures)
    assert max(seen) == grading_runner.GRADING_SLOTS == 4
    assert len(seen) == 10 and {stored(file_lab, i).status for i in ids} == {"failed"}


def test_concurrency_follows_the_setting_without_a_new_pool(file_lab, queued_reference_runs, monkeypatch):
    """Q229: the next gradings obey the saved value; waiting ones start as soon as it is raised."""
    setup(file_lab, queued_reference_runs, criteria=STRUCTURE_ONLY)
    save_draft(file_lab)
    ids = [submit(file_lab).json()["id"] for _ in range(8)]
    set_setting(file_lab, "grading_concurrency", 2)
    assert [view(file_lab, i).json()["queue_ahead_rounds"] for i in ids] == [1, 1, 2, 2, 3, 3, 4, 4]

    started, release = [], threading.Event()

    def held(target, args, timeout_s):
        started.append(args[0])
        release.wait(30)
        return "failed", "x"

    def reaches(count: int) -> int:
        deadline = time.time() + 30
        while len(started) < count and time.time() < deadline:
            time.sleep(0.05)
        time.sleep(0.3)  # room for one too many
        return len(started)

    monkeypatch.setattr(grading_runner, "_run_process", held)
    pool = grading_runner._executor
    futures = [pool.submit(grading_runner.work_once) for _ in ids]
    try:
        assert reaches(2) == 2
        set_setting(file_lab, "grading_concurrency", 6)
        grading_runner.slots_changed()
        assert reaches(6) == 6
        # Lowered: the six running finish, nothing new starts beside them.
        set_setting(file_lab, "grading_concurrency", 1)
        grading_runner.slots_changed()
        time.sleep(1)
        assert len(started) == 6
    finally:
        release.set()
    assert all(future.result(timeout=60) for future in futures)
    assert grading_runner._executor is pool and grading_runner._running == 0
    assert {stored(file_lab, i).status for i in ids} == {"failed"}


@pytest.mark.parametrize("step", ["slot", "claim", "finish"])
def test_a_database_that_fails_for_a_moment_loses_no_work_and_grades_it_once(
    file_lab, queued_reference_runs, monkeypatch, step
):
    """Each row is asked for once: a worker that failed left it queued (or running) until a restart."""
    setup(file_lab, queued_reference_runs, criteria=STRUCTURE_ONLY)
    save_draft(file_lab)
    ids = [submit(file_lab).json()["id"] for _ in range(2)]
    failures, graded_ids = [], []

    def flaky(real):
        def call(*args, **kwargs):
            if len(failures) < 3:
                failures.append(step)
                raise PoolTimeout("QueuePool limit reached")
            return real(*args, **kwargs)
        return call

    if step == "slot":
        monkeypatch.setattr(grading_runner, "_has_free_slot", flaky(grading_runner._has_free_slot))
    elif step == "claim":  # after the row was marked running, inside the claim
        monkeypatch.setattr(grading_runner, "_with_current_locked", lambda activity, workflow: workflow)
        monkeypatch.setattr(grading_runner, "_has_free_slot", lambda: True)
        monkeypatch.setattr(grading_runner.platform_settings, "read", flaky(grading_runner.platform_settings.read))
    else:
        monkeypatch.setattr(grading_runner, "_locked_row", flaky(grading_runner._locked_row))
    monkeypatch.setattr(
        grading_runner, "_run_process", lambda target, args, timeout_s: graded_ids.append(args[0]) or ("failed", "x")
    )
    monkeypatch.setattr(grading_runner, "RETRY_S", 0.05, raising=False)
    monkeypatch.setattr(grading_runner, "submit", lambda: grading_runner._executor.submit(grading_runner._work_logged))
    for _ in ids:
        grading_runner.submit()

    deadline = time.time() + 5
    while {stored(file_lab, i).status for i in ids} != {"failed"} and time.time() < deadline:
        time.sleep(0.05)
    assert [(row.status, row.failure_reason) for row in (stored(file_lab, i) for i in ids)] == [("failed", "x")] * 2
    assert len(failures) == 3 and sorted(graded_ids) == ids


def test_work_that_cannot_be_read_fails_instead_of_blocking_the_queue(lab, queued_reference_runs, inline):
    setup(lab, queued_reference_runs)
    broken, good = hand_in(lab), hand_in(lab)
    set_row(lab, broken, workflow={"version": 1})

    assert grading_runner.work_once()

    assert (stored(lab, broken).status, stored(lab, broken).failure_reason) == ("failed", grading_runner.SYSTEM_FAILURE)
    assert stored(lab, good).status == "done"


def test_a_real_grading_process_grades_a_submission(file_lab, queued_reference_runs):
    setup(file_lab, queued_reference_runs)
    submission_id = hand_in(file_lab)

    grade_all()

    row = stored(file_lab, submission_id)
    assert (row.status, row.score) == ("done", 10), row.failure_reason


def _sleep_forever(connection):
    time.sleep(120)


def _die(connection):
    os._exit(3)


def test_a_process_over_its_time_is_terminated():
    started = time.monotonic()

    assert grading_runner._run_process(_sleep_forever, (), 3) == ("timeout", None)

    assert time.monotonic() - started < 60
    assert multiprocessing.active_children() == []


def test_a_process_that_dies_is_the_systems_fault():
    assert grading_runner._run_process(_die, (), 60) == ("failed", grading_runner.SYSTEM_FAILURE)


# ---- a node that fails (Q177) ----

OTSU_AND_SIFT = [
    {"id": "m", "kind": "mask", "metric": "iou", "node_type": "otsu", "weight": 50},
    {"id": "k", "kind": "count", "metric": "count_pct", "node_type": "sift", "weight": 50},
]


def two_result_lab(lab, queued) -> None:
    answer = small_answer(lab)
    answer["nodes"].append(node("points", "sift"))
    answer["edges"].append(edge("img", "points"))
    setup(lab, queued, answer=answer, criteria=OTSU_AND_SIFT)


def graded(lab, nodes, edges=()) -> dict:
    save_draft(lab, nodes, edges)
    response = submit(lab)
    assert response.status_code == 201, response.text
    grade_all()
    return view(lab, response.json()["id"]).json()


def test_a_node_left_unconnected_does_not_fail_the_work(lab, queued_reference_runs, inline):
    two_result_lab(lab, queued_reference_runs)

    body = graded(
        lab, [node("mine", "otsu"), node("good", "sift"), node("spare", "sift")],
        [edge("img", "mine"), edge("img", "good")],
    )

    assert body["status"] == "done", body
    assert [(item["pct"], item["reason"]) for item in body["criteria"]] == [(100, None), (100, None)]


def test_a_criterion_whose_node_failed_is_0_and_says_which_and_why(lab, queued_reference_runs, inline):
    two_result_lab(lab, queued_reference_runs)

    body = graded(lab, [node("mine", "otsu"), node("spare", "sift")], [edge("img", "mine")])

    assert (body["status"], body["total_pct"]) == ("done", 50), body
    mask, count = body["criteria"]
    assert (mask["pct"], count["pct"]) == (100, 0)
    assert count["reason"] == "โหนด SIFT: ยังไม่ได้ต่อ input"  # Q194: no id for the learner
    manager = view(lab, body["id"], "a").json()["criteria"][1]["reason"]
    assert manager == "โหนด sift (spare): ยังไม่ได้ต่อ input"


def test_a_learner_is_told_no_server_path_or_hidden_node_of_a_failed_node(
    lab, queued_reference_runs, inline, monkeypatch
):
    answer = small_answer(lab)
    answer["nodes"][1]["data"]["label"] = "SECRET-HIDDEN"
    answer["nodes"].append(node("points", "sift"))
    answer["edges"].append(edge("img", "points"))
    setup(lab, queued_reference_runs, answer=answer, criteria=OTSU_AND_SIFT)

    def broken(*args, **kwargs):
        raise RuntimeError(f"cannot read {utils_io.PROJECT_ROOT}/secret/x.bin or /usr/local/lib/secret.so")

    monkeypatch.setattr(runner.sift_adapter, "run", broken)
    # the registry keeps the adapter module, so patching its run() is enough
    save_draft(lab, [node("own", "sift")], [edge("img", "own")])
    submission_id = submit(lab).json()["id"]
    grade_all()

    one = view(lab, submission_id)
    mine = lab["login"]("learner").get(f"/api/lessons/{lab['lesson']}/submissions/mine")
    assert one.json()["status"] == "done", one.json()
    mask, count = one.json()["criteria"]
    assert mask["reason"] == submission_routes.MISSING_NODE
    assert count["reason"] == f"โหนด SIFT: {grading.NODE_FAILED}"
    for response in (one, mine):
        for secret in ("SECRET-HIDDEN", "secret", "x.bin", "/usr/", "otsu", "(bin)", "(own)"):
            assert secret not in response.text, secret
    told = view(lab, submission_id, "a").json()["criteria"][1]["reason"]
    assert told.startswith("โหนด sift (own): cannot read "), told
    assert str(utils_io.PROJECT_ROOT) not in told


# ---- no trained model (Q178) ----

@pytest.mark.parametrize("job", ["none", "someone else's", "another lesson's", "not finished"])
def test_work_without_a_trained_model_is_not_taken(lab, queued_reference_runs, queued_gradings, job):
    train_lab(lab, queued_reference_runs)
    if job == "someone else's":
        add_job(lab, who="a")
    elif job == "another lesson's":
        add_job(lab, lesson=lab["login"]("a").post(f"/api/courses/{lab['course']}/lessons").json()["id"])
    elif job == "not finished":
        add_job(lab, status="running")
    save_draft(lab, [train_with("job-1")])

    response = submit(lab)

    assert (response.status_code, response.json()["detail"]) == (409, submission_routes.NO_TRAINED_MODEL)
    with Session(lab["engine"]) as db:
        assert db.scalar(select(Submission)) is None
    assert queued_gradings == []


def test_work_whose_model_is_gone_by_grading_time_still_gets_graded(lab, queued_reference_runs, inline):
    train_lab(lab, queued_reference_runs)
    add_job(lab, job_id="mine")
    save_draft(lab, [train_with("mine")])
    response = submit(lab)
    assert response.status_code == 201, response.text
    with Session(lab["engine"]) as db:
        db.scalar(select(TrainingJob)).status = "fault"
        db.commit()
    grade_all()

    assert view(lab, response.json()["id"]).json()["status"] == "done"


# ---- the server's trouble inside a node is no mark (Q180) ----

@pytest.mark.parametrize("error", [
    OSError(28, f"No space left on device: {utils_io.PROJECT_ROOT}/x"), MemoryError("cannot allocate"),
], ids=["disk", "memory"])
def test_the_servers_trouble_inside_a_node_fails_the_work_instead_of_marking_it(
    lab, queued_reference_runs, inline, monkeypatch, error
):
    two_result_lab(lab, queued_reference_runs)

    def broken(*args, **kwargs):
        raise error

    monkeypatch.setattr(runner.sift_adapter, "run", broken)
    body = graded(lab, [node("mine", "otsu"), node("own", "sift")], [edge("img", "mine"), edge("img", "own")])

    assert (body["status"], body["total_pct"]) == ("failed", None), body
    assert body["failure_reason"] == f"{grading_runner.SYSTEM_FAILURE} กรุณาส่งใหม่อีกครั้ง"
    assert view(lab, body["id"], "a").json()["failure_reason"] == grading_runner.SYSTEM_FAILURE


@pytest.mark.parametrize("name", [
    "models/" + "a" * 300 + ".pt", "models/" + "a" * 300 + "/x.pt",
], ids=["long file name", "long folder name"])
def test_a_model_name_too_long_for_a_file_is_the_learners_and_scores_0(lab, queued_reference_runs, inline, name):
    two_result_lab(lab, queued_reference_runs)
    criteria = [{"id": "d", "kind": "count", "metric": "count_pct", "node_type": "sift", "weight": 100}]
    put_activity(lab, criteria=criteria)
    detect = node("det", "yolo-detect", params={"model_path": name})

    # the sift under it gives nothing either, and says which node is at fault
    body = graded(lab, [detect, node("own", "sift")], [edge("img", "det"), edge("det", "own")])

    assert (body["status"], body["total_pct"]) == ("done", 0), body
    assert body["criteria"][0]["reason"] == f"โหนด YOLO Detect / Test: {runner.MODEL_REFUSED}"


# ---- an archived course (T6) ----

def test_an_archived_course_keeps_its_lab_open_but_takes_no_work(lab, queued_reference_runs, queued_gradings):
    setup(lab, queued_reference_runs)
    set_course(lab["engine"], lab["course"], status="archived")
    learner = lab["login"]("learner")
    assert learner.get("/api/auth/me").json()["id"] == lab["users"]["learner"].id

    assert learner.get(base(lab)).status_code == 200
    saved = save_draft(lab, [node("mine", "otsu")], [edge("img", "mine")])
    picture = next(n for n in saved["nodes"] if n["id"] == "img")["data"]["payload"]["url"]
    ran = learner.post("/api/classify/otsu", json={"image_path": picture})
    assert ran.status_code == 200, ran.text

    response = submit(lab)
    assert (response.status_code, response.json()["detail"]) == (409, "คอร์สนี้เก็บถาวรแล้ว ส่งงานไม่ได้")
    with Session(lab["engine"]) as db:
        assert db.scalar(select(Submission)) is None
    assert queued_gradings == []


# ---- nodes not fully connected, and which node a criterion scores (Q184, Q185) ----

def two_sift_lab(lab, queued, ids=("ref", "target")) -> None:
    answer = small_answer(lab)
    for node_id in ids:
        answer["nodes"].append(node(node_id, "sift"))
        answer["edges"].append(edge("img", node_id))
    criteria = [
        {"id": f"k-{node_id}", "kind": "count", "metric": "count_pct", "node_type": "sift", "node_id": node_id,
         "weight": 100 // len(ids)}
        for node_id in ids
    ]
    setup(lab, queued, answer=answer, criteria=criteria)


def test_a_spare_node_left_unconnected_takes_no_criterion_from_one_that_ran(lab, queued_reference_runs, inline):
    """Lesson 103: the answer's SIFT nodes are hidden, so the learner's have ids of their own."""
    two_sift_lab(lab, queued_reference_runs)

    body = graded(
        lab, [node("extra-unconnected", "sift"), node("mine-1", "sift"), node("mine-2", "sift")],
        [edge("img", "mine-1"), edge("img", "mine-2")],
    )

    assert body["status"] == "done", body
    assert [(item["pct"], item["reason"]) for item in body["criteria"]] == [(100, None), (100, None)]


def test_a_node_that_failed_takes_no_criterion_from_one_that_ran(lab, queued_reference_runs, inline):
    two_sift_lab(lab, queued_reference_runs, ids=("ref",))
    # ids that put the loose node first and the failed one before the good one (node_order)
    fed_a_mask = [node("mask", "otsu"), node("bad", "sift"), node("aaa-loose", "sift")]

    alone = graded(lab, fed_a_mask, [edge("img", "mask"), edge("mask", "bad")])
    assert alone["criteria"][0]["pct"] == 0
    assert alone["criteria"][0]["reason"] == "โหนด SIFT: input ต้องเป็นภาพ ไม่ใช่ผลของโหนด Otsu's Threshold"

    body = graded(lab, [node("zgood", "sift")], [edge("img", "zgood")])  # added to the draft above
    assert [(item["pct"], item["reason"]) for item in body["criteria"]] == [(100, None)]


def test_a_matcher_on_one_handle_is_not_run_and_says_why(lab, queued_reference_runs, inline):
    setup(lab, queued_reference_runs, criteria=[
        {"id": "m", "kind": "count", "metric": "count_pct", "node_type": "bfmatcher", "weight": 100},
    ])

    body = graded(lab, [node("a", "sift"), node("match", "bfmatcher")], [edge("img", "a"), edge("a", "match", "file1")])

    assert (body["status"], body["total_pct"]) == ("done", 0), body
    assert body["criteria"][0]["reason"] == "โหนด BFMatcher: ต้องต่อ input ให้ครบทั้ง file1 และ file2"
    manager = view(lab, body["id"], "a").json()["criteria"][0]["reason"]
    assert manager == "โหนด bfmatcher (match): ต้องต่อ input ให้ครบทั้ง file1 และ file2"


# ---- the list across courses (T10b, Q225) ----

SECRET = "SECRET-ANSWER"
OVERVIEW_KEYS = {
    "course_id", "course_title", "lesson_id", "lesson_title", "user_id", "user_name",
    "best_score", "max_score", "attempts", "last_submitted_at", "status",
}


def add_attempts(env, lesson_id: int, who: str, *scores) -> None:
    """Rows as they stand after grading, with a secret in every payload column."""
    payload = {"nodes": [{"id": SECRET, "type": SECRET}], "edges": []}
    with Session(env["engine"]) as db:
        activity = db.scalar(select(LessonActivity).where(LessonActivity.lesson_id == lesson_id))
        if activity is None:
            activity = LessonActivity(
                lesson_id=lesson_id, answer_workflow=payload, input_refs=[], node_states={SECRET: "hidden"},
                allowed_node_types=[], hints=[SECRET], weights={}, tolerances={}, reference_results=payload,
            )
            db.add(activity)
            db.flush()
        for seq, score in enumerate(scores):
            db.add(Submission(
                lesson_id=lesson_id, activity_id=activity.id, activity_version=1, user_id=env["users"][who].id,
                workflow=payload, status="failed" if score is None else "done", queue_seq=seq, score=score,
                feedback=payload, failure_reason=SECRET, override_reason=SECRET,
            ))
        db.commit()


@pytest.fixture
def two_courses(env):  # noqa: F811
    """Course A of teacher a (env's) and course B of teacher b; learner is in both."""
    course_b = env["login"]("b").post("/api/courses", json={"title": "Course B", "description": "d"}).json()["id"]
    lesson_b = env["login"]("b").post(f"/api/courses/{course_b}/lessons").json()["id"]
    client = env["login"]("b")
    client.patch(f"/api/lessons/{lesson_b}", json={"content_md": "content"})
    assert client.post(f"/api/courses/{course_b}/status", json={"status": "published"}).status_code == 200
    for who, course in (("learner", course_b), ("outsider", env["course"])):
        assert env["login"](who).post(f"/api/courses/{course}/enroll").status_code == 200
    add_attempts(env, env["lesson"], "learner", 8, 5, None)
    add_attempts(env, env["lesson"], "outsider", 2)
    add_attempts(env, lesson_b, "learner", 9)
    return {**env, "course_b": course_b, "lesson_b": lesson_b}


def overview(env, who, side):
    return env["login"](who).get("/api/submissions", params={"side": side})


def seen(env, who, side) -> set:
    response = overview(env, who, side)
    assert response.status_code == 200, response.text
    return {(row["course_id"], row["user_id"]) for row in response.json()["rows"]}


def test_overview_teaching_side_stops_at_the_courses_one_manages(two_courses):
    env = two_courses
    ids = {key: user.id for key, user in env["users"].items()}
    in_a = {(env["course"], ids["learner"]), (env["course"], ids["outsider"])}
    in_b = {(env["course_b"], ids["learner"])}

    assert seen(env, "a", "teaching") == in_a
    assert seen(env, "b", "teaching") == in_b
    assert seen(env, "admin", "teaching") == in_a | in_b
    assert seen(env, "learner", "teaching") == set()
    set_user(env["engine"], ids["a"], can_teach=False)  # still the owner, no longer a teacher
    assert seen(env, "a", "teaching") == set()
    assert overview(env, None, "teaching").status_code == 401


def test_overview_mine_is_only_the_callers_own(two_courses):
    env = two_courses
    ids = {key: user.id for key, user in env["users"].items()}

    assert seen(env, "learner", "mine") == {(env["course"], ids["learner"]), (env["course_b"], ids["learner"])}
    assert seen(env, "outsider", "mine") == {(env["course"], ids["outsider"])}
    assert seen(env, "a", "mine") == set()
    assert env["login"]("learner").get("/api/submissions").json() == overview(env, "learner", "mine").json()
    assert env["login"]("learner").post(f"/api/courses/{env['course_b']}/unenroll").status_code == 200
    assert seen(env, "learner", "mine") == {(env["course"], ids["learner"])}


def test_overview_gives_numbers_and_names_only(two_courses):
    env = two_courses
    for who, side in (("learner", "mine"), ("a", "teaching"), ("admin", "teaching")):
        response = overview(env, who, side)
        assert SECRET not in response.text
        keys = OVERVIEW_KEYS | ({"group"} if side == "teaching" else set())  # B5: teaching also names the group
        assert all(set(row) == keys for row in response.json()["rows"])
    mine = {row["course_id"]: row for row in overview(env, "learner", "mine").json()["rows"]}
    row = mine[env["course"]]
    assert (row["best_score"], row["attempts"], row["status"]) == (8, 3, "failed")
    with Session(env["engine"]) as db:
        for item in db.scalars(select(Submission).where(Submission.score == 8)):
            item.deleted_at = utc_now()
        db.commit()
    after = {row["course_id"]: row for row in overview(env, "learner", "mine").json()["rows"]}
    assert (after[env["course"]]["best_score"], after[env["course"]]["attempts"]) == (5, 2)


# ---- B5 (Q307): the learner's group on the teaching side only ----

def put_in_group(env, name, *who) -> int:
    made = env["login"]("admin").post("/api/admin/groups", json={"name": name})
    assert made.status_code == 201, made.text
    with Session(env["engine"]) as db:
        for key in who:
            db.get(User, env["users"][key].id).group_id = made.json()["id"]
        db.commit()
    return made.json()["id"]


def groups_seen(env, who) -> dict:
    """{(course, learner): the group in that row} of the caller's teaching side."""
    response = overview(env, who, "teaching")
    assert response.status_code == 200, response.text
    return {(row["course_id"], row["user_id"]): row["group"] for row in response.json()["rows"]}


def test_overview_teaching_side_names_the_group_of_its_own_learners_only(two_courses):
    env = two_courses
    ids = {key: user.id for key, user in env["users"].items()}
    a, b = env["course"], env["course_b"]
    ours = put_in_group(env, "SECRET-OURS", "learner")
    assert env["login"]("outsider").get("/api/auth/me").status_code == 200

    assert groups_seen(env, "a") == {
        (a, ids["learner"]): {"id": ours, "name": "SECRET-OURS"}, (a, ids["outsider"]): None}
    # outsider handed in work in course A only, so teacher b learns nothing of their group
    theirs = put_in_group(env, "SECRET-ELSEWHERE", "outsider")
    response = overview(env, "b", "teaching")
    assert "SECRET-ELSEWHERE" not in response.text
    assert [row["group"] for row in response.json()["rows"]] == [{"id": ours, "name": "SECRET-OURS"}]
    assert theirs not in {row["group"]["id"] for row in response.json()["rows"]}
    assert groups_seen(env, "admin")[(a, ids["outsider"])] == {"id": theirs, "name": "SECRET-ELSEWHERE"}
    assert groups_seen(env, "admin")[(b, ids["learner"])] == {"id": ours, "name": "SECRET-OURS"}


def test_overview_tells_a_learner_and_the_mine_side_no_group(two_courses):
    env = two_courses
    add_attempts(env, env["lesson"], "a", 7)       # a teacher's and an admin's own work
    add_attempts(env, env["lesson"], "admin", 6)
    put_in_group(env, "SECRET-OURS", "learner", "outsider", "a", "admin")
    with Session(env["engine"]) as db:  # side=mine asks for an enrollment
        db.add_all(Enrollment(course_id=env["course"], user_id=env["users"][who].id) for who in ("a", "admin"))
        db.commit()

    for who, side in (("learner", "mine"), ("learner", "teaching"), ("a", "mine"), ("admin", "mine")):
        response = overview(env, who, side)
        assert response.status_code == 200, response.text
        assert "SECRET-OURS" not in response.text and '"group' not in response.text, (who, side)
        assert bool(response.json()["rows"]) == (side == "mine"), (who, side)  # the loop looked at real rows


def test_overview_follows_a_renamed_and_a_deleted_group(two_courses):
    env = two_courses
    ids = {key: user.id for key, user in env["users"].items()}
    key = (env["course_b"], ids["learner"])
    group = put_in_group(env, "Before", "learner")

    assert env["login"]("admin").patch(f"/api/admin/groups/{group}", json={"name": "After"}).status_code == 200
    assert groups_seen(env, "b")[key] == {"id": group, "name": "After"}
    assert env["login"]("admin").delete(f"/api/admin/groups/{group}").status_code == 204
    assert groups_seen(env, "b")[key] is None
