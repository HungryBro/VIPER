"""ประวัติเฉลยของบท (Q127-Q132): rows, going back to an older answer, file groups, and what learners see."""
import os
from datetime import datetime

os.environ["AUTO_CREATE_TABLES"] = "false"

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.models import AuditLog, LessonActivity, LessonAnswerVersion
from server.routers.lesson_activities import answer_fingerprint
from test_courses_api import set_course  # noqa: F401
from test_lesson_assets import env  # noqa: F401  (a fixture)
from test_reference_runner import base, keep, row, run_queued, set_answer
from test_workflow_runner import asset, edge, graph, lab, node, sample  # noqa: F401  (lab is a fixture)


def answer_of(url) -> dict:
    return graph([node("img", "image-input", url=url), node("bin", "otsu")], [edge("img", "bin")])


def asset_id(url) -> int:
    return int(url.split("/")[-2])


def history_rows(lab) -> list[LessonAnswerVersion]:
    with Session(lab["engine"]) as db:
        found = list(db.scalars(select(LessonAnswerVersion).order_by(LessonAnswerVersion.version)))
        db.expunge_all()
        return found


def history(lab, who="a"):
    return lab["login"](who).get(f"{base(lab)}/answer-versions")


def restore(lab, version, who="a"):
    return lab["login"](who).post(f"{base(lab)}/answer-versions/{version}/restore")


def listed(lab, who) -> set[int]:
    return {item["id"] for item in lab["login"](who).get(f"/api/lessons/{lab['lesson']}/assets").json()}


@pytest.fixture
def two_answers(lab, queued_reference_runs):
    """v1 uses picture A (its result kept as a file); v2 uses picture B."""
    a = asset(lab, sample("1.png"), "a.png")
    b = asset(lab, sample("2.png"), "b.png")
    set_answer(lab, answer_of(a))
    run_queued(queued_reference_runs)
    kept = keep(lab, "bin", "image").json()["id"]
    set_answer(lab, answer_of(b))
    run_queued(queued_reference_runs)
    return {"a": asset_id(a), "b": asset_id(b), "kept": kept, "a_url": a, "b_url": b}


def test_only_a_changed_answer_adds_a_row(lab, two_answers):
    assert [(r.version, r.asset_ids) for r in history_rows(lab)] == [(1, [two_answers["a"]]), (2, [two_answers["b"]])]

    criteria = lab["login"]("a").get(base(lab)).json()["criteria"]
    criteria[0]["strictness"] = "strict"
    assert lab["login"]("a").put(base(lab), json={"criteria": criteria}).json()["version"] == 3
    moved = answer_of(two_answers["b_url"])
    moved["nodes"][0]["position"] = {"x": 99, "y": 99}
    assert set_answer(lab, moved)["version"] == 3  # only the layout moved (Q137)

    assert [r.version for r in history_rows(lab)] == [1, 2]


def test_going_back_makes_a_new_version_and_runs_the_answer_again(lab, queued_reference_runs, two_answers):
    assert row(lab).reference_status == "done"
    queued_reference_runs.clear()

    response = restore(lab, 1)

    assert response.status_code == 200, response.text
    view = response.json()
    assert (view["version"], view["reference_status"]) == (3, "pending")
    assert view["answer_workflow"]["nodes"][0]["data"]["payload"]["url"] == two_answers["a_url"]
    assert queued_reference_runs == [row(lab).id]
    assert [r.version for r in history_rows(lab)] == [1, 2, 3]
    # The Lab opens the lesson's Template: it holds the restored answer, marked as the one in use.
    template = lab["login"]("a").get(f"/api/lessons/{lab['lesson']}/answer-template").json()
    assert template["workflow"]["nodes"][0]["data"]["payload"]["url"] == two_answers["a_url"]
    assert template["in_use_version"] == 3
    with Session(lab["engine"]) as db:
        audit = db.scalars(select(AuditLog).where(AuditLog.action == "activity.answer_update")).all()[-1]
        assert audit.details["restored_from"] == 1
    # The same answer as the current one: nothing to go back to.
    assert restore(lab, 1).status_code == 409
    assert restore(lab, 99).status_code == 404
    assert row(lab).version == 3


def test_a_version_with_a_deleted_file_cannot_come_back(lab, two_answers):
    assert lab["login"]("a").delete(f"/api/lesson-assets/{two_answers['a']}").status_code == 204

    response = restore(lab, 1)

    assert response.status_code == 409 and "a.png" in response.json()["detail"], response.text
    assert row(lab).version == 2


def test_files_are_grouped_by_answer_and_a_grading_target_stays_current(lab, two_answers):
    target = asset_id(asset(lab, sample("ori.png"), "target.png", hidden=True))
    spare = asset_id(asset(lab, sample("64x64.png"), "spare.png"))
    criteria = lab["login"]("a").get(base(lab)).json()["criteria"]
    structure = next(c for c in criteria if c["kind"] == "structure")
    compared = next(c for c in criteria if c["kind"] != "structure")
    compared.update(source="target_file", target_asset_id=target)
    saved = lab["login"]("a").put(base(lab), json={"criteria": [compared, structure]})
    assert saved.status_code == 200, saved.text

    body = history(lab).json()

    assert body["current_asset_ids"] == sorted([two_answers["b"], target])
    assert [(v["version"], v["asset_ids"], v["same_as_current"]) for v in body["versions"]] == [
        (1, sorted([two_answers["a"], two_answers["kept"]]), False)
    ]
    assert spare not in body["current_asset_ids"]


def test_learners_do_not_see_older_answers(lab, two_answers):
    spare = asset_id(asset(lab, sample("64x64.png"), "spare.png"))

    assert listed(lab, "learner") == {two_answers["b"], spare}
    assert listed(lab, "a") == {two_answers["a"], two_answers["b"], two_answers["kept"], spare}
    # Submitted work still shows the older pictures: the URLs open as before.
    assert lab["login"]("learner").get(two_answers["a_url"]).status_code == 200
    learner = lab["login"]("learner")
    for path in (base(lab), f"/api/lessons/{lab['lesson']}", f"/api/lessons/{lab['lesson']}/assets",
                 f"/api/lessons/{lab['lesson']}/draft"):
        text = learner.get(path).text
        assert not [word for word in ("current_asset_ids", "same_as_current", "answer_version", "used_in_answer",
                                      "restored_from", two_answers["a_url"]) if word in text], path


def set_criteria(lab, **changes) -> list[dict]:
    criteria = lab["login"]("a").get(base(lab)).json()["criteria"]
    compared = next(c for c in criteria if c["kind"] != "structure")
    compared.update(changes)
    saved = lab["login"]("a").put(base(lab), json={"criteria": criteria})
    assert saved.status_code == 200, saved.text
    return saved.json()["criteria"]


def sift_of(url) -> dict:
    return graph([node("img", "image-input", url=url), node("feat", "sift")], [edge("img", "feat")])


def test_going_back_brings_the_criteria_of_that_answer(lab, queued_reference_runs):
    a = asset(lab, sample("1.png"), "a.png")
    set_answer(lab, answer_of(a))
    mine = set_criteria(lab, strictness="strict")  # edited after the answer was saved
    other = set_answer(lab, sift_of(a))["criteria"]
    assert [c["kind"] for c in other] == ["structure", "count"]

    assert restore(lab, 1).json()["criteria"] == mine


def test_going_back_hides_the_target_again_and_keeps_current_criteria_if_it_is_gone(lab, queued_reference_runs):
    a = asset(lab, sample("1.png"), "a.png")
    target = asset_id(asset(lab, sample("2.png"), "target.png"))
    set_answer(lab, answer_of(a))
    set_criteria(lab, source="target_file", target_asset_id=target)
    set_answer(lab, sift_of(a))  # the mask criterion goes, and its target is no longer one
    shown = lab["login"]("a").patch(f"/api/lesson-assets/{target}", json={"hidden_from_learners": False})
    assert shown.status_code == 200, shown.text

    assert restore(lab, 1).json()["criteria"][0]["target_asset_id"] == target
    # Data leak check: a grading target is never open to learners.
    assert target not in listed(lab, "learner")
    assert lab["login"]("learner").get(f"/api/lesson-assets/{target}/file").status_code == 404

    set_answer(lab, sift_of(a))
    assert lab["login"]("a").delete(f"/api/lesson-assets/{target}").status_code == 204
    response = restore(lab, 4)  # v4: the restored otsu answer, whose criteria name the deleted file

    assert response.status_code == 200, response.text
    assert [(c["kind"], c["target_asset_id"]) for c in response.json()["criteria"]] == [
        ("structure", None), ("mask", None)]


def test_saving_the_same_answer_again_changes_nothing(lab, queued_reference_runs, two_answers):
    with Session(lab["engine"]) as db:  # long ago: a save that touches it shows, within the same second too
        db.scalar(select(LessonActivity)).updated_at = datetime(2020, 1, 1)
        db.commit()
    before = row(lab)
    queued_reference_runs.clear()

    again = set_answer(lab, answer_of(two_answers["b_url"]))

    after = row(lab)
    assert (again["version"], after.reference_status, after.reference_results) == (2, "done", before.reference_results)
    assert queued_reference_runs == [] and after.updated_at == before.updated_at

    # Moved nodes only: the layout is kept, and the run results still count for the answer.
    moved = answer_of(two_answers["b_url"])
    moved["nodes"][0]["position"] = {"x": 99, "y": 99}
    assert set_answer(lab, moved)["version"] == 2
    after = row(lab)
    assert after.answer_workflow["nodes"][0]["position"] == {"x": 99, "y": 99}
    assert after.reference_status == "done" and queued_reference_runs == []
    assert after.reference_results["fingerprint"] == answer_fingerprint(after)
    assert after.reference_results["nodes"] == before.reference_results["nodes"]


def test_saving_the_same_answer_clears_a_leftover_criterion(lab, two_answers):
    criteria = lab["login"]("a").get(base(lab)).json()["criteria"]
    leftover = {"id": "old", "kind": "count", "metric": "count_pct", "node_type": "sift", "weight": 100}
    mine = [{**item, "weight": 0} for item in criteria] + [leftover]
    assert lab["login"]("a").put(base(lab), json={"criteria": mine}).json()["version"] == 3

    again = set_answer(lab, answer_of(two_answers["b_url"]))

    assert again["version"] == 4
    assert [(c["kind"], c["weight"]) for c in again["criteria"]] == [("mask", 100), ("structure", 0)]


@pytest.mark.parametrize("who,expected", [("learner", 403), ("outsider", 403), ("b", 403), (None, 401)])
def test_only_course_managers_reach_the_history(lab, two_answers, who, expected):
    assert history(lab, who).status_code == expected
    assert restore(lab, 1, who).status_code == expected
    assert row(lab).version == 2


@pytest.mark.usefixtures("percent")
def test_going_back_to_older_custom_numbers_reads_them_as_percent(lab, two_answers):
    old = {"id": "m", "kind": "mask", "metric": "iou", "node_type": "otsu", "source": "answer",
           "strictness": "custom", "zero_at": 0.5, "full_at": 0.9, "weight": 100}
    with Session(lab["engine"]) as db:
        db.scalar(select(LessonAnswerVersion).where(LessonAnswerVersion.version == 1)).criteria = [old]
        db.commit()

    restored = restore(lab, 1)

    assert restored.status_code == 200, restored.text
    read = restored.json()["criteria"][0]
    assert (read["strictness"], read["full_pct"], read["zero_pct"]) == ("normal", 10, 50)
    stored = row(lab).criteria[0]
    assert (stored["strictness"], stored["zero_at"], stored["full_at"]) == ("custom", 0.5, 0.9)
