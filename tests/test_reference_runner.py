"""server/reference_runner.py (todo T8): running a lesson's answer and keeping the results.

Saving an answer only queues the run (conftest.queued_reference_runs holds the ids), so each
test runs it here. Nothing is trained: yolo_adapter.train is replaced.
"""
import io
import json
import os
import pickle
import shutil
import time
from pathlib import Path

os.environ["AUTO_CREATE_TABLES"] = "false"

import numpy as np
import pytest
import torch
from sqlalchemy import select
from sqlalchemy.orm import Session

from server import reference_runner, utils_io
from server import workflow_runner as runner
from server.algos.detection import yolo_adapter
from server.models import AuditLog, LessonActivity, LessonAsset, PlatformSetting, TrainingJob
from test_courses_api import set_course  # noqa: F401
from test_lesson_assets import env  # noqa: F401  (a fixture)
from test_templates_api import make_client
from test_workflow_runner import (  # noqa: F401  (lab is a fixture)
    BUNDLED,
    asset,
    e2e_template,
    graph,
    homography_template,
    lab,
    node,
    sample,
    edge,
)


def base(lab) -> str:
    return f"/api/lessons/{lab['lesson']}/activity"


def set_answer(lab, workflow) -> dict:
    client = lab["login"]("a")
    saved = client.put(f"/api/lessons/{lab['lesson']}/answer-template", json={"workflow": workflow})
    assert saved.status_code == 200, saved.text
    response = client.post(f"{base(lab)}/answer", json={"template_id": saved.json()["template"]["id"]})
    assert response.status_code == 200, response.text
    return response.json()


def manager_view(lab) -> dict:
    return lab["login"]("a").get(base(lab)).json()


def run_queued(queued) -> None:
    ids, queued[:] = list(queued), []
    for activity_id in ids:
        reference_runner.run_reference(activity_id)


def row(lab) -> LessonActivity:
    with Session(lab["engine"]) as db:
        found = db.scalar(select(LessonActivity).where(LessonActivity.deleted_at.is_(None)))
        db.expunge_all()
        return found


def reference_files(lab) -> list[str]:
    root = Path(lab["storage"]) / "reference"
    return sorted(path.relative_to(lab["storage"]).as_posix() for path in root.rglob("*") if path.is_file())


def named_files(results: dict) -> list[str]:
    return sorted({key for item in results["nodes"].values() for key in item["files"].values()})


def small_answer(lab, name="1.png") -> dict:
    """image -> otsu: one picture to score, and quick to run."""
    url = asset(lab, sample(name), name)
    return graph([node("img", "image-input", url=url), node("bin", "otsu")], [edge("img", "bin")])


def done_homography(lab, queued) -> LessonActivity:
    set_answer(lab, homography_template(lab))
    run_queued(queued)
    found = row(lab)
    assert found.reference_status == "done", found.reference_results
    return found


# ---- the run ----

@pytest.mark.parametrize("own, minutes", [(None, 9), (3, 3)])
def test_the_admins_timeout_is_for_a_lab_that_sets_none(lab, queued_reference_runs, own, minutes):
    """Q228."""
    set_answer(lab, small_answer(lab))
    with Session(lab["engine"]) as db:
        db.scalar(select(LessonActivity)).timeout_minutes = own
        db.add(PlatformSetting(key="grading_timeout_minutes", value=9))
        db.commit()
    assert reference_runner._claim(queued_reference_runs[0]).timeout_s == minutes * 60


def test_a_homography_answer_gives_the_t0_results_in_storage(lab, queued_reference_runs):
    body = set_answer(lab, homography_template(lab))
    assert (body["reference_status"], body["reference_needed"]) == ("pending", True)
    assert queued_reference_runs == [row(lab).id]

    run_queued(queued_reference_runs)

    found = row(lab)
    assert found.reference_status == "done", found.reference_results
    nodes = found.reference_results["nodes"]
    assert found.reference_results["fingerprint"]
    assert nodes["n3-sift-ref"]["metrics"]["num_keypoints"] == 500
    assert nodes["n4-sift-target"]["metrics"]["num_keypoints"] == 89
    assert nodes["n5-flann"]["metrics"]["num_inliers"] == 30
    homography = nodes["n6-homo"]
    assert np.array(homography["metrics"]["homography_matrix"]).shape == (3, 3)
    assert (homography["metrics"]["source_width"], homography["metrics"]["source_height"]) == (310, 240)
    assert "n1-ref" not in nodes
    assert reference_files(lab) == named_files(found.reference_results)
    assert all(key.startswith(f"reference/{lab['lesson']}/") for key in named_files(found.reference_results))
    runs = Path(utils_io.PRIVATE_CACHE_DIR) / "runs"
    assert not runs.exists() or not any(runs.iterdir())
    body = manager_view(lab)
    assert (body["reference_status"], body["reference_error"]) == ("done", None)
    assert {"node_id": "n6-homo", "node_type": "homography-align", "outputs": ["image"]}.items() <= next(
        item for item in body["reference_outputs"] if item["node_id"] == "n6-homo"
    ).items()
    assert "reference/" not in json.dumps(body)


def test_a_criteria_edit_does_not_run_the_answer_again(lab, queued_reference_runs):
    before = done_homography(lab, queued_reference_runs)
    criteria = manager_view(lab)["criteria"]
    criteria[0]["strictness"] = "strict"

    response = lab["login"]("a").put(base(lab), json={"criteria": criteria})

    assert response.status_code == 200, response.text
    assert (response.json()["version"], response.json()["reference_status"]) == (before.version + 1, "done")
    assert queued_reference_runs == []
    assert row(lab).reference_results == before.reference_results


def test_the_same_answer_keeps_its_results_and_a_new_one_runs_again(lab, queued_reference_runs):
    workflow = small_answer(lab)
    set_answer(lab, workflow)
    run_queued(queued_reference_runs)
    first = row(lab)
    assert first.reference_status == "done", first.reference_results

    assert set_answer(lab, workflow)["reference_status"] == "done"
    assert queued_reference_runs == []

    body = set_answer(lab, small_answer(lab, "2.png"))

    assert (body["reference_status"], body["reference_outputs"]) == ("pending", [])
    assert reference_files(lab) == []  # the old answer's files are gone
    assert queued_reference_runs == [first.id]
    run_queued(queued_reference_runs)
    assert row(lab).reference_status == "done"
    assert row(lab).reference_results["fingerprint"] != first.reference_results["fingerprint"]


def test_nothing_runs_until_a_criterion_compares_with_the_answer(lab, queued_reference_runs):
    created = lab["login"]("a").post(base(lab))
    assert created.status_code == 201, created.text
    assert created.json()["reference_needed"] is False
    assert queued_reference_runs == []

    url = asset(lab, sample("1.png"))
    # Only a YOLO Detect: no result criterion is made from it, only structure (Q133).
    body = set_answer(lab, graph([node("img", "image-input", url=url), node("det", "yolo-detect")],
                                 [edge("img", "det")]))

    assert [(item["kind"], item["weight"]) for item in body["criteria"]] == [("structure", 100)]
    assert (body["reference_needed"], queued_reference_runs) == (False, [])
    reference_runner.run_reference(row(lab).id)
    assert row(lab).reference_status == "pending"


def test_adding_the_first_answer_criterion_runs_the_answer(lab, queued_reference_runs):
    set_answer(lab, small_answer(lab))
    queued_reference_runs.clear()
    structure_only = [{"id": "s", "kind": "structure", "metric": "structure", "weight": 100}]
    assert lab["login"]("a").put(base(lab), json={"criteria": structure_only}).json()["reference_needed"] is False
    assert queued_reference_runs == []

    mask = {"id": "m", "kind": "mask", "metric": "iou", "node_type": "otsu", "weight": 100}
    response = lab["login"]("a").put(base(lab), json={"criteria": [mask]})

    assert response.json()["reference_needed"] is True
    assert queued_reference_runs == [row(lab).id]


def test_a_deleted_input_fails_with_a_reason(lab, queued_reference_runs):
    set_answer(lab, small_answer(lab))
    with Session(lab["engine"]) as db:
        file_id = db.scalar(select(LessonAsset.id))
    assert lab["login"]("a").delete(f"/api/lesson-assets/{file_id}").status_code == 204

    run_queued(queued_reference_runs)

    body = manager_view(lab)
    assert body["reference_status"] == "failed"
    assert body["reference_error"] == f"{reference_runner.INPUT_GONE} (โหนด img)"
    assert body["reference_outputs"] == [] and reference_files(lab) == []


def test_a_node_that_fails_gives_one_line_without_server_paths(lab, queued_reference_runs, monkeypatch):
    set_answer(lab, small_answer(lab))

    def broken(*args, **kwargs):
        raise RuntimeError(f"cannot write {utils_io.OUT}/private/x.png or /var/tmp/secret/y.bin\nTraceback line")

    monkeypatch.setattr(runner.otsu_adapter, "run", broken)
    run_queued(queued_reference_runs)

    error = manager_view(lab)["reference_error"]
    assert error.startswith("โหนด otsu (bin): cannot write")
    assert "\n" not in error and "/var" not in error and utils_io.OUT not in error


def test_surf_in_an_answer_says_why(lab, queued_reference_runs):
    url = asset(lab, sample("1.png"))
    set_answer(lab, graph([node("img", "image-input", url=url), node("f", "surf")], [edge("img", "f")]))

    run_queued(queued_reference_runs)

    assert runner.SURF_UNAVAILABLE in manager_view(lab)["reference_error"]


def test_results_of_an_answer_that_changed_while_running_are_dropped(lab, queued_reference_runs, monkeypatch):
    set_answer(lab, small_answer(lab))
    changed = small_answer(lab, "2.png")
    real = runner.run_graph

    def change_midway(*args, **kwargs):
        results = real(*args, **kwargs)
        assert row(lab).reference_status == "running"
        set_answer(lab, changed)
        return results

    monkeypatch.setattr(runner, "run_graph", change_midway)
    first, queued_reference_runs[:] = list(queued_reference_runs), []
    reference_runner.run_reference(first[0])

    assert (row(lab).reference_status, row(lab).reference_results) == ("pending", None)
    assert reference_files(lab) == []
    assert queued_reference_runs == first  # the new answer is waiting


def test_a_server_restart_queues_the_unfinished_runs_again(lab, queued_reference_runs):
    set_answer(lab, small_answer(lab))
    queued_reference_runs.clear()
    with Session(lab["engine"]) as db:
        db.scalar(select(LessonActivity)).reference_status = "running"
        db.commit()

    with make_client(lab["engine"]):  # the app starting
        pass

    assert row(lab).reference_status == "pending"
    assert queued_reference_runs == [row(lab).id]


# ---- answers saved before the server ran them ----

def old_answer(lab, queued, status="pending") -> None:
    """An answer as a database from before T8 holds it: nobody recorded as its setter."""
    set_answer(lab, small_answer(lab))
    queued.clear()
    with Session(lab["engine"]) as db:
        found = db.scalar(select(LessonActivity))
        found.answer_set_by, found.reference_status = None, status
        db.commit()


def run_now(lab, who="a", force=False):
    return lab["login"](who).post(f"{base(lab)}/reference/run", params={"force": "true"} if force else None)


def done_answer(lab, queued) -> None:
    set_answer(lab, small_answer(lab))
    run_queued(queued)
    assert row(lab).reference_status == "done", row(lab).reference_results


def test_only_force_runs_a_finished_answer_again(lab, queued_reference_runs):
    done_answer(lab, queued_reference_runs)

    assert run_now(lab).json()["reference_status"] == "done"
    assert queued_reference_runs == []
    again = run_now(lab, "admin", force=True)

    assert (again.status_code, again.json()["reference_status"]) == (200, "pending"), again.text
    assert queued_reference_runs == [row(lab).id]
    assert row(lab).reference_results is None and row(lab).answer_set_by == lab["users"]["admin"].id
    with Session(lab["engine"]) as db:
        logged = list(db.scalars(select(AuditLog).where(AuditLog.action == "activity.reference_run")))
        assert [(item.actor_id, item.details["force"]) for item in logged] == [(lab["users"]["admin"].id, True)]
    run_queued(queued_reference_runs)
    assert row(lab).reference_status == "done", row(lab).reference_results


@pytest.mark.parametrize("status", ["pending", "running"])
def test_force_does_not_stack_on_a_queued_or_running_answer(lab, queued_reference_runs, status):
    set_answer(lab, small_answer(lab))
    queued_reference_runs.clear()
    with Session(lab["engine"]) as db:
        db.scalar(select(LessonActivity)).reference_status = status
        db.commit()

    assert run_now(lab, force=True).json()["reference_status"] == status

    assert queued_reference_runs == []


@pytest.mark.parametrize("who,expected", [("learner", 403), ("outsider", 403), ("b", 403), (None, 401)])
def test_only_course_managers_force_a_run(lab, queued_reference_runs, who, expected):
    done_answer(lab, queued_reference_runs)
    before = row(lab).reference_results

    response = run_now(lab, who, force=True)

    assert response.status_code == expected, response.text
    assert queued_reference_runs == []
    assert (row(lab).reference_status, row(lab).reference_results) == ("done", before)


@pytest.mark.parametrize("status", ["pending", "running"])
def test_an_old_answer_is_not_run_by_a_server_start(lab, queued_reference_runs, status):
    old_answer(lab, queued_reference_runs, status)

    with make_client(lab["engine"]):
        pass

    assert queued_reference_runs == []
    assert row(lab).reference_status == "pending"
    reference_runner.run_reference(row(lab).id)  # even if something queued it
    assert row(lab).reference_status == "pending"
    body = manager_view(lab)
    assert (body["reference_needed"], body["reference_idle"]) == (True, True)


def test_the_run_button_queues_once_as_the_caller(lab, queued_reference_runs):
    old_answer(lab, queued_reference_runs)

    first = run_now(lab, "admin")
    again = run_now(lab)

    assert (first.status_code, again.status_code) == (200, 200), (first.text, again.text)
    assert (again.json()["reference_status"], again.json()["reference_idle"]) == ("pending", False)
    assert queued_reference_runs == [row(lab).id]
    assert row(lab).answer_set_by == lab["users"]["admin"].id  # the second press changed nothing
    with Session(lab["engine"]) as db:
        logged = list(db.scalars(select(AuditLog).where(AuditLog.action == "activity.reference_run")))
        assert [(item.actor_id, item.target_type) for item in logged] == [
            (lab["users"]["admin"].id, "lesson_activity")
        ]
    run_queued(queued_reference_runs)
    assert row(lab).reference_status == "done", row(lab).reference_results

    assert run_now(lab).json()["reference_status"] == "done"
    assert queued_reference_runs == []


def test_the_run_button_does_not_resubmit_a_running_answer_and_retries_a_failed_one(lab, queued_reference_runs):
    set_answer(lab, small_answer(lab))
    queued_reference_runs.clear()
    for status in ("running", "pending"):
        with Session(lab["engine"]) as db:
            db.scalar(select(LessonActivity)).reference_status = status
            db.commit()
        assert run_now(lab).json()["reference_status"] == status
    assert queued_reference_runs == []
    with Session(lab["engine"]) as db:
        found = db.scalar(select(LessonActivity))
        found.reference_status, found.reference_results = "failed", {"error": "x"}
        db.commit()

    body = run_now(lab).json()

    assert (body["reference_status"], body["reference_error"]) == ("pending", None)
    assert queued_reference_runs == [row(lab).id]


def test_the_run_button_does_nothing_when_no_criterion_needs_the_answer(lab, queued_reference_runs):
    assert lab["login"]("a").post(base(lab)).status_code == 201

    assert run_now(lab).status_code == 200
    assert run_now(lab, force=True).status_code == 200

    assert queued_reference_runs == [] and row(lab).answer_set_by is None


def test_a_criteria_edit_that_queues_an_old_answer_records_who(lab, queued_reference_runs):
    old_answer(lab, queued_reference_runs)
    structure_only = [{"id": "s", "kind": "structure", "metric": "structure", "weight": 100}]
    mask = {"id": "m", "kind": "mask", "metric": "iou", "node_type": "otsu", "weight": 100}
    lab["login"]("a").put(base(lab), json={"criteria": structure_only})
    assert queued_reference_runs == []

    lab["login"]("a").put(base(lab), json={"criteria": [mask]})

    assert queued_reference_runs == [row(lab).id]
    assert row(lab).answer_set_by == lab["users"]["a"].id


@pytest.mark.parametrize("who,expected", [("learner", 403), ("outsider", 403), ("b", 403), (None, 401)])
def test_only_course_managers_run_the_answer(lab, queued_reference_runs, who, expected):
    old_answer(lab, queued_reference_runs)

    response = run_now(lab, who)

    assert response.status_code == expected, response.text
    assert queued_reference_runs == [] and row(lab).answer_set_by is None


# ---- YOLO ----

@pytest.fixture
def fake_training(monkeypatch):
    calls = []

    def train(dataset_yaml, out_root, *, model_path, epochs, image_size, batch, **_):
        calls.append({"epochs": epochs, "model": yolo_adapter._resolve_model(model_path), "out_root": out_root})
        assert os.path.isfile(dataset_yaml)
        run_dir = Path(out_root) / "detection" / "train" / "train_fake"
        (run_dir / "weights").mkdir(parents=True)
        shutil.copy(BUNDLED, run_dir / "weights" / "best.pt")
        (run_dir / "results.csv").write_text("epoch,metrics/mAP50-95(B)\n1,0.5\n", encoding="utf-8")
        return {"status": "success", "run_dir": str(run_dir), "best_model_path": str(run_dir / "weights" / "best.pt")}

    monkeypatch.setattr(yolo_adapter, "train", train)
    return calls


def yolo_answer(lab, **train_params) -> dict:
    workflow = e2e_template(lab)
    for item in workflow["nodes"]:
        if item["type"] == "yolo-train":
            item["data"]["payload"] = {"params": {"epochs": 3, **train_params}}
    return workflow


def done_yolo(lab, queued) -> LessonActivity:
    set_answer(lab, yolo_answer(lab))
    run_queued(queued)
    found = row(lab)
    assert found.reference_status == "done", found.reference_results
    return found


def test_a_yolo_answer_trains_once_as_the_instructor_and_stays_private(lab, queued_reference_runs, fake_training):
    found = done_yolo(lab, queued_reference_runs)

    assert [call["epochs"] for call in fake_training] == [3]
    assert fake_training[0]["out_root"].startswith(utils_io.PRIVATE_CACHE_DIR)
    with Session(lab["engine"]) as db:
        job = db.scalar(select(TrainingJob))
        assert (job.user_id, job.lesson_id, job.status, job.epochs) == (
            lab["users"]["a"].id, lab["lesson"], "success", 3
        )
    nodes = found.reference_results["nodes"]
    assert nodes["shapes-e2e-train"]["metrics"] == {"map": 0.5}
    assert nodes["shapes-e2e-train"]["files"]["model"].endswith(".pt")
    assert "model" not in nodes["shapes-e2e-detect"]["files"]
    assert len(nodes["shapes-e2e-detect"]["metrics"]["boxes"]) == 3
    # Nothing of the run is left where /static serves from: only copies of the lesson's own files.
    public = [path.relative_to(utils_io.OUT).as_posix() for path in Path(utils_io.OUT).rglob("*") if path.is_file()]
    assert public and all(name.startswith("private/lesson_assets/") for name in public), public


def test_a_failed_training_fails_the_answer_run(lab, queued_reference_runs, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError(f"no space left in {utils_io.OUT}/detection")

    monkeypatch.setattr(yolo_adapter, "train", broken)
    set_answer(lab, yolo_answer(lab))
    run_queued(queued_reference_runs)

    error = manager_view(lab)["reference_error"]
    assert "เทรนไม่สำเร็จ: no space left in" in error and utils_io.OUT not in error


def test_an_answer_cannot_train_from_a_model_outside_the_lesson(lab, queued_reference_runs, fake_training, tmp_path):
    outside = tmp_path / "other.pt"
    outside.write_bytes(BUNDLED.read_bytes())
    set_answer(lab, yolo_answer(lab, model_path=str(outside)))

    run_queued(queued_reference_runs)

    assert runner.MODEL_REFUSED in manager_view(lab)["reference_error"]
    assert fake_training == []


def test_training_time_is_not_counted_in_the_timeout(lab):
    def slow_model(train_node, dataset_yaml):
        time.sleep(0.3)
        return str(BUNDLED), {}

    results = runner.run_graph(
        graph([node("t", "yolo-train")]),
        out_root=runner.new_run_dir(),
        resolve_input=lambda value: value,
        resolve_model=slow_model,
        timeout_s=0.2,
    )

    assert results["t"].model_path == str(BUNDLED)


# ---- keeping a result as a lesson file ----

def keep(lab, node_id, output, who="a"):
    return lab["login"](who).post(f"{base(lab)}/reference/files", json={"node_id": node_id, "output": output})


def assets(lab, source="answer_run") -> list[LessonAsset]:
    with Session(lab["engine"]) as db:
        found = list(db.scalars(select(LessonAsset).where(LessonAsset.source == source)))
        db.expunge_all()
        return found


def test_a_picture_and_a_model_can_be_kept_as_lesson_files(lab, queued_reference_runs, fake_training):
    done_yolo(lab, queued_reference_runs)

    picture = keep(lab, "shapes-e2e-detect", "image")
    model = keep(lab, "shapes-e2e-train", "model", who="admin")

    assert (picture.status_code, model.status_code) == (201, 201), (picture.text, model.text)
    assert (picture.json()["kind"], model.json()["kind"]) == ("image", "model")
    for body in (picture.json(), model.json()):
        assert (body["source"], body["hidden_from_learners"]) == ("answer_run", False)
        assert lab["login"]("learner").get(body["file_url"]).status_code == 200
    assert not {item.storage_key for item in assets(lab)} & set(reference_files(lab))

    # A kept model is a lesson file: the next answer may train from it, and the copy outlives the run.
    set_answer(lab, yolo_answer(lab, model_path=model.json()["file_url"]))
    run_queued(queued_reference_runs)
    assert row(lab).reference_status == "done", row(lab).reference_results
    assert fake_training[-1]["model"].endswith(".pt")
    assert lab["login"]("a").get(model.json()["file_url"]).status_code == 200


def test_the_list_tells_managers_the_answer_version_and_which_files_the_answer_uses(lab, queued_reference_runs):
    unused = asset(lab, sample("2.png"), "2.png")
    set_answer(lab, small_answer(lab))
    run_queued(queued_reference_runs)
    version = row(lab).version
    kept = keep(lab, "bin", "image")
    assert kept.status_code == 201, kept.text
    assert [item.answer_version for item in assets(lab)] == [version]

    url = f"/api/lessons/{lab['lesson']}/assets"
    for who in ("a", "admin"):
        listed = {item["file_url"]: item for item in lab["login"](who).get(url).json()}
        used = {file_url for file_url, item in listed.items() if item["used_in_answer"]}
        assert used == set(listed) - {unused, kept.json()["file_url"]} and len(used) == 1
        assert listed[kept.json()["file_url"]]["answer_version"] == version
        assert listed[unused]["answer_version"] is None

    # A model named by a node's settings counts too, not only pictures of an input node.
    answer = small_answer(lab)
    answer["nodes"][1]["data"]["payload"]["params"] = {"model_path": unused}
    set_answer(lab, answer)
    assert {i["file_url"]: i for i in lab["login"]("a").get(url).json()}[unused]["used_in_answer"] is True

    # Data leak check: a learner learns nothing about the answer from the file list.
    learner = lab["login"]("learner").get(url).json()
    assert len(learner) == 2  # the first answer's picture and its kept result left the list
    for item in learner:
        assert not {"answer_version", "used_in_answer"} & set(item), item


def test_a_model_with_pickled_code_is_not_kept(lab, queued_reference_runs, fake_training, tmp_path):
    found = done_yolo(lab, queued_reference_runs)
    marker = tmp_path / "pwned"

    class RunsCode:
        def __reduce__(self):
            return (open, (str(marker), "w"))

    buffer = io.BytesIO()
    torch.save({"model": RunsCode()}, buffer)
    key = found.reference_results["nodes"]["shapes-e2e-train"]["files"]["model"]
    Path(utils_io.storage_path(key)).write_bytes(buffer.getvalue())

    response = keep(lab, "shapes-e2e-train", "model")

    assert response.status_code == 422 and response.json()["detail"] == reference_runner.MODEL_UNSAFE
    assert assets(lab) == [] and not marker.exists()


def test_there_is_nothing_to_keep_before_the_run_or_for_an_unknown_node(lab, queued_reference_runs):
    set_answer(lab, small_answer(lab))
    assert keep(lab, "bin", "image").status_code == 409
    run_queued(queued_reference_runs)

    assert keep(lab, "bin", "model").status_code == 404
    assert keep(lab, "img", "image").status_code == 404
    assert keep(lab, "../x", "image").status_code == 404
    assert keep(lab, "bin", "preview").status_code == 422
    assert assets(lab) == []


@pytest.mark.parametrize("who,expected", [("learner", 403), ("outsider", 403), ("b", 403), (None, 401)])
def test_only_course_managers_keep_files(lab, queued_reference_runs, who, expected):
    set_answer(lab, small_answer(lab))
    run_queued(queued_reference_runs)

    response = keep(lab, "bin", "image", who=who)

    assert response.status_code == expected, response.text
    assert assets(lab) == []


@pytest.mark.parametrize("outcome", ["done", "failed"])
def test_learners_never_see_reference_results(lab, queued_reference_runs, monkeypatch, outcome):
    set_answer(lab, homography_template(lab))
    if outcome == "failed":
        def broken(*args, **kwargs):
            raise RuntimeError("secret-reason")

        monkeypatch.setattr(runner.homography_alignment_adapter, "run", broken)
    run_queued(queued_reference_runs)
    found = row(lab)
    assert found.reference_status == outcome
    secrets = ["reference/", "reference_results", "reference_error", "reference_outputs", "reference_idle", "homography_matrix",
               "num_inliers", "secret-reason", found.reference_results["fingerprint"]]
    secrets += named_files(found.reference_results) if outcome == "done" else []

    client = lab["login"]("learner")
    seen = []
    for path in (
        base(lab), f"/api/lessons/{lab['lesson']}", f"/api/courses/{lab['course']}/lessons",
        f"/api/lessons/{lab['lesson']}/draft", f"/api/lessons/{lab['lesson']}/assets",
    ):
        response = client.get(path)
        assert response.status_code == 200, (path, response.text)
        seen.append(response.text)

    assert not [secret for secret in secrets if secret in "".join(seen)]
    for key in named_files(found.reference_results) if outcome == "done" else []:
        assert client.get(f"/static/{key}").status_code == 404
        assert not (Path(utils_io.OUT) / key).exists()
