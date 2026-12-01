"""A learner's draft of a lesson's Lab, and the hints they have opened (todo T5)."""
import json
import os

os.environ["AUTO_CREATE_TABLES"] = "false"

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.models import AuditLog, LessonDraft
from server.node_catalog import LESSON_NODE_TYPES
from server.routers import lesson_activities as activities
from test_answer_templates import env, png_bytes, put_answer, upload_asset, workflow_for  # noqa: F401 (env is a fixture)


def draft_url(env) -> str:
    return f"/api/lessons/{env['lesson']}/draft"


def setup_lab(env, hints=None) -> dict:
    """img1 locked, feat1 editable, everything else hidden; learners may add sift and flannmatcher."""
    a1, a2 = upload_asset(env, png_bytes(), "ref.png"), upload_asset(env, png_bytes(), "target.png")
    wf = workflow_for(env, a1, a2)
    wf["nodes"][3]["data"]["payload"]["params"] = {"nfeatures": 777}  # hidden feat2
    assert put_answer(env, wf).status_code == 200
    template = env["login"]("a").get(f"/api/lessons/{env['lesson']}/answer-template").json()["id"]
    base = f"/api/lessons/{env['lesson']}/activity"
    assert env["login"]("a").post(f"{base}/answer", json={"template_id": template}).status_code == 200
    changes = {
        "node_states": {"img1": "locked", "feat1": "editable"},
        "allowed_node_types": ["sift", "flannmatcher"],
    }
    if hints is not None:
        changes["hints"] = hints
    response = env["login"]("a").put(base, json=changes)
    assert response.status_code == 200, response.text
    return {"a1": a1, "a2": a2}


def get_draft(env, who="learner"):
    return env["login"](who).get(draft_url(env))


def put_draft(env, workflow, who="learner"):
    return env["login"](who).put(draft_url(env), json={"workflow": workflow})


def by_id(workflow: dict) -> dict:
    return {n["id"]: n for n in workflow["nodes"]}


def test_get_before_saving_gives_the_starter_and_makes_no_row(env):
    setup_lab(env)
    body = get_draft(env).json()

    assert body["saved"] is False and body["hints_opened"] == 0 and body["updated_at"] is None
    assert set(by_id(body["workflow"])) == {"img1", "feat1"}
    assert by_id(body["workflow"])["img1"]["data"]["lesson_state"] == "locked"
    with Session(env["engine"]) as db:
        assert db.scalar(select(LessonDraft)) is None


@pytest.mark.parametrize("who", ["outsider", None])
def test_someone_not_enrolled_gets_404_or_401(env, who):
    setup_lab(env)
    assert get_draft(env, who).status_code == (404 if who else 401)
    assert put_draft(env, {"nodes": [], "edges": []}, who).status_code == (404 if who else 401)


def test_a_learner_who_unenrolled_gets_404(env):
    setup_lab(env)
    assert get_draft(env).status_code == 200
    env["login"]("learner").post(f"/api/courses/{env['course']}/unenroll")
    assert get_draft(env).status_code == 404
    assert put_draft(env, {"nodes": [], "edges": []}).status_code == 404


def test_a_lesson_without_a_lab_gives_404(env):
    assert get_draft(env).status_code == 404


def test_each_person_sees_only_their_own_draft(env):
    setup_lab(env)
    wf = get_draft(env).json()["workflow"]
    by_id(wf)["img1"]["position"] = {"x": 999, "y": 999}
    assert put_draft(env, wf).status_code == 200

    # The manager is not a learner but may use a draft of their own: theirs starts from the starter.
    mine = get_draft(env, "a").json()
    assert mine["saved"] is False
    assert by_id(mine["workflow"])["img1"]["position"] != {"x": 999, "y": 999}
    assert by_id(get_draft(env).json()["workflow"])["img1"]["position"] == {"x": 999, "y": 999}
    with Session(env["engine"]) as db:
        assert [row.user_id for row in db.scalars(select(LessonDraft))] == [env["users"]["learner"].id]


def test_a_changed_locked_node_is_put_back_but_its_position_stays(env):
    setup_lab(env)
    wf = get_draft(env).json()["workflow"]
    img = by_id(wf)["img1"]
    img["type"] = "sift"
    img["data"] = {"payload": {"url": "/static/uploads/evil.png"}, "lesson_state": "editable"}
    img["position"] = {"x": 321, "y": 654}

    body = put_draft(env, wf)

    assert body.status_code == 200, body.text
    saved = by_id(body.json()["workflow"])["img1"]
    assert saved["type"] == "image-input"
    assert saved["data"]["lesson_state"] == "locked"
    assert "evil" not in json.dumps(saved)
    assert saved["position"] == {"x": 321, "y": 654}


def test_a_deleted_locked_node_comes_back(env):
    setup_lab(env)
    wf = get_draft(env).json()["workflow"]
    wf["nodes"] = [n for n in wf["nodes"] if n["id"] != "img1"]

    body = put_draft(env, wf).json()

    assert by_id(body["workflow"])["img1"]["data"]["lesson_state"] == "locked"
    assert set(by_id(get_draft(env).json()["workflow"])) == {"img1", "feat1"}


def test_the_state_of_an_editable_node_comes_from_the_server(env):
    setup_lab(env)
    wf = get_draft(env).json()["workflow"]
    del by_id(wf)["feat1"]["data"]["lesson_state"]
    by_id(wf)["feat1"]["data"]["payload"]["params"] = {"nfeatures": 5}

    saved = by_id(put_draft(env, wf).json()["workflow"])["feat1"]

    assert saved["data"]["lesson_state"] == "editable"
    assert saved["data"]["payload"]["params"] == {"nfeatures": 5}


def test_changing_the_type_of_an_editable_node_is_422(env):
    setup_lab(env)
    wf = get_draft(env).json()["workflow"]
    by_id(wf)["feat1"]["type"] = "flannmatcher"

    response = put_draft(env, wf)

    assert response.status_code == 422
    assert response.json()["detail"]["node_ids"] == ["feat1"]


def test_a_node_type_outside_the_library_is_422_and_an_allowed_one_is_kept(env, monkeypatch):
    monkeypatch.setattr(activities, "LESSON_LIBRARY_RESTRICTED", True)  # คลังที่ผู้สอนเลือก (ปิดอยู่โดยค่าเริ่มต้น)
    setup_lab(env)
    wf = get_draft(env).json()["workflow"]
    wf["nodes"].append({"id": "mine", "type": "flannmatcher", "position": {"x": 1, "y": 1}, "data": {"payload": {}}})
    assert put_draft(env, wf).status_code == 200

    wf["nodes"].append({"id": "bad", "type": "homography-align", "position": {"x": 2, "y": 2}, "data": {"payload": {}}})
    response = put_draft(env, wf)

    assert response.status_code == 422
    assert response.json()["detail"] == {"message": "ใช้โหนดนี้ในบทนี้ไม่ได้", "node_ids": ["bad"]}
    assert "mine" in by_id(get_draft(env).json()["workflow"])  # the failed save changed nothing


@pytest.mark.parametrize("url", ["/static/uploads/a.png", "/static/samples/a.png"])
def test_an_input_that_is_not_a_file_of_this_lesson_is_422(env, url):
    setup_lab(env)
    # image-input is allowed here so that the file check, not the type check, is what answers
    env["login"]("a").put(f"/api/lessons/{env['lesson']}/activity", json={"allowed_node_types": ["sift", "image-input"]})
    wf = get_draft(env).json()["workflow"]
    wf["nodes"].append({"id": "i", "type": "image-input", "data": {"payload": {"url": url}}})

    response = put_draft(env, wf)

    assert response.status_code == 422
    assert response.json()["detail"]["invalid_refs"] == [{"node_id": "i", "key": "url"}]


def test_a_file_of_another_lesson_is_422(env):
    setup_lab(env)
    other = env["login"]("a").post(f"/api/courses/{env['course']}/lessons").json()["id"]
    foreign = env["login"]("a").post(
        f"/api/lessons/{other}/assets", files={"file": ("x.png", png_bytes(), "application/octet-stream")}
    ).json()
    env["login"]("a").put(f"/api/lessons/{env['lesson']}/activity", json={"allowed_node_types": ["sift", "image-input"]})
    wf = get_draft(env).json()["workflow"]
    wf["nodes"].append({"id": "i", "type": "image-input", "data": {"payload": {"url": foreign["file_url"]}}})

    assert put_draft(env, wf).status_code == 422


def test_a_file_of_this_lesson_is_kept(env):
    files = setup_lab(env)
    env["login"]("a").put(f"/api/lessons/{env['lesson']}/activity", json={"allowed_node_types": ["sift", "image-input"]})
    wf = get_draft(env).json()["workflow"]
    wf["nodes"].append({"id": "i", "type": "image-input", "data": {"payload": {"url": files["a2"]["file_url"]}}})

    assert put_draft(env, wf).status_code == 200


def test_over_one_megabyte_is_413(env):
    setup_lab(env)
    wf = get_draft(env).json()["workflow"]
    by_id(wf)["feat1"]["data"]["payload"]["params"] = {"blob": "x" * (1024 * 1024)}

    assert put_draft(env, wf).status_code == 413


def test_run_results_are_stripped_and_hidden_nodes_never_appear(env):
    setup_lab(env)
    wf = get_draft(env).json()["workflow"]
    node = by_id(wf)["feat1"]
    node["data"]["payload"].update(json={"RUNJUNK": 1}, status="success", result_image_url="/static/x.jpg")
    node["data"].update(status="success", result={"RUNJUNK": 2})

    text = json.dumps([put_draft(env, wf).json(), get_draft(env).json()])

    assert "RUNJUNK" not in text and "result_image_url" not in text
    # the hidden answer nodes: their ids and their settings (feat2 has nfeatures 777)
    for hidden in ("img2", "feat2", "match", "align", "777"):
        assert hidden not in text
    with Session(env["engine"]) as db:
        stored = json.dumps(db.scalar(select(LessonDraft)).workflow)
    assert "feat2" not in stored and "777" not in stored


def test_saving_records_the_answer_version_and_audits_without_the_workflow(env):
    setup_lab(env)
    body = put_draft(env, get_draft(env).json()["workflow"]).json()

    assert body["saved"] is True and body["activity_version"] == 1 and body["updated_at"]
    with Session(env["engine"]) as db:
        log = db.scalar(select(AuditLog).where(AuditLog.action == "draft.save"))
        assert log is not None and "workflow" not in json.dumps(log.details) and "img1" not in json.dumps(log.details)


# ---- hints ----

def next_hint(env, body=None, who="learner"):
    return env["login"](who).post(f"/api/lessons/{env['lesson']}/activity/hints/next", json=body or {})


def test_the_client_cannot_choose_which_hint_it_gets(env):
    setup_lab(env, hints=["one", "two"])
    first = next_hint(env, {"opened": 99}).json()

    assert (first["index"], first["hint"], first["opened"]) == (0, "one", 1)


def test_three_calls_with_two_hints_give_0_1_1_and_the_count_survives(env):
    setup_lab(env, hints=["one", "two"])
    seen = [(b["index"], b["opened"]) for b in (next_hint(env, {"opened": 50}).json() for _ in range(3))]

    assert seen == [(0, 1), (1, 2), (1, 2)]
    assert get_draft(env).json()["hints_opened"] == 2
    # a draft saved afterwards does not reset the count
    put_draft(env, get_draft(env).json()["workflow"])
    assert get_draft(env).json()["hints_opened"] == 2


def test_each_learner_counts_their_own_hints(env):
    setup_lab(env, hints=["one", "two"])
    next_hint(env)
    assert get_draft(env).json()["hints_opened"] == 1
    assert get_draft(env, "a").json()["hints_opened"] == 0
    assert next_hint(env, who="a").status_code == 404  # a manager is no learner


def test_a_draft_returns_only_the_hints_already_opened(env):
    setup_lab(env, hints=["first-secret", "second-secret", "third-secret"])
    assert get_draft(env).json()["opened_hints"] == []
    next_hint(env)

    got = get_draft(env)
    saved = put_draft(env, got.json()["workflow"])

    for body in (got.json(), saved.json()):
        assert body["opened_hints"] == ["first-secret"] and body["hints_opened"] == 1
    assert "second-secret" not in got.text + saved.text and "third-secret" not in got.text + saved.text


def test_by_default_every_node_type_is_open_to_the_learner(env):
    """ผู้ใช้ตัดสิน 1 ธ.ค. 2569: คลังของผู้เรียนครบทุกโหนดแม้ผู้สอนไม่ได้เลือกอะไร (LESSON_LIBRARY_RESTRICTED เป็น False)"""
    assert activities.LESSON_LIBRARY_RESTRICTED is False
    setup_lab(env)
    env["login"]("a").put(f"/api/lessons/{env['lesson']}/activity", json={"allowed_node_types": []})
    everything = sorted(LESSON_NODE_TYPES)

    learner = env["login"]("learner").get(f"/api/lessons/{env['lesson']}/activity").json()
    manager = env["login"]("a").get(f"/api/lessons/{env['lesson']}/activity").json()
    assert learner["allowed_node_types"] == everything and manager["allowed_node_types"] == everything
    assert manager["warnings"] == []  # ไม่มีโหนดซ่อนที่ผู้เรียนเพิ่มเองไม่ได้
    wf = get_draft(env).json()["workflow"]
    wf["nodes"].append({"id": "mine", "type": "yolo-detect", "position": {"x": 1, "y": 1}, "data": {"payload": {}}})

    assert put_draft(env, wf).status_code == 200
    with Session(env["engine"]) as db:  # ที่เก็บยังเป็นค่าที่ผู้สอนตั้ง (เผื่อเปิดจำกัดกลับ)
        from server.models import LessonActivity
        assert db.scalar(select(LessonActivity)).allowed_node_types == []


# ---- the instructor changes node states after the learner has a draft (T6 fix) ----

def set_states(env, **states):
    """Instructor: states of answer nodes (the others stay as setup_lab made them)."""
    base = {"img1": "locked", "feat1": "editable"}
    merged = {**base, **{k: v for k, v in states.items()}}
    response = env["login"]("a").put(
        f"/api/lessons/{env['lesson']}/activity", json={"node_states": {k: v for k, v in merged.items() if v != "hidden"}}
    )
    assert response.status_code == 200, response.text


def learner_with_draft(env):
    """A learner who saved a draft that also holds a node of their own."""
    files = setup_lab(env)
    wf = get_draft(env).json()["workflow"]
    wf["nodes"].append({"id": "mine", "type": "flannmatcher", "position": {"x": 5, "y": 5}, "data": {"payload": {"params": {"lowe_ratio": 0.3}}}})
    assert put_draft(env, wf).status_code == 200
    return files


def stored_row(env):
    with Session(env["engine"]) as db:
        row = db.scalar(select(LessonDraft))
        return row.updated_at, json.dumps(row.workflow, sort_keys=True)


def test_locked_to_hidden_removes_the_node_and_its_edges_and_leaks_nothing(env):
    files = learner_with_draft(env)
    assert any(e["source"] == "img1" for e in get_draft(env).json()["workflow"]["edges"])
    set_states(env, img1="hidden")

    got = get_draft(env)
    body = got.json()

    assert "img1" not in by_id(body["workflow"]) and "mine" in by_id(body["workflow"])
    assert all("img1" not in (e["source"], e["target"]) for e in body["workflow"]["edges"])
    assert body["adjusted"] is True
    assert files["a1"]["file_url"] not in got.text and "ref.png" not in got.text  # the hidden node's settings and input
    assert "shown_ids" not in got.text


def test_locked_to_editable_keeps_the_learners_settings_after_saving(env):
    learner_with_draft(env)
    set_states(env, img1="editable")

    body = get_draft(env).json()
    assert by_id(body["workflow"])["img1"]["data"]["lesson_state"] == "editable" and body["adjusted"] is True
    wf = body["workflow"]
    by_id(wf)["img1"]["data"]["payload"]["name"] = "mine.png"

    saved = put_draft(env, wf).json()

    assert by_id(saved["workflow"])["img1"]["data"]["payload"]["name"] == "mine.png"
    assert by_id(saved["workflow"])["img1"]["data"]["lesson_state"] == "editable" and "mine" in by_id(saved["workflow"])
    assert get_draft(env).json()["adjusted"] is False  # nothing left to adjust


def test_hidden_to_locked_adds_the_new_node_with_its_edge(env):
    learner_with_draft(env)
    set_states(env, match="locked")

    body = get_draft(env).json()

    node = by_id(body["workflow"])["match"]
    assert node["data"]["lesson_state"] == "locked" and node["type"] == "flannmatcher" and "mine" in by_id(body["workflow"])
    assert any(e["target"] == "match" and e["source"] == "feat1" for e in body["workflow"]["edges"])
    assert body["adjusted"] is True


def test_hidden_to_editable_appears_but_an_editable_node_the_learner_deleted_stays_deleted(env):
    learner_with_draft(env)
    wf = get_draft(env).json()["workflow"]
    wf["nodes"] = [n for n in wf["nodes"] if n["id"] != "feat1"]
    wf["edges"] = [e for e in wf["edges"] if "feat1" not in (e["source"], e["target"])]
    assert "feat1" not in by_id(put_draft(env, wf).json()["workflow"])
    set_states(env, feat2="editable")

    body = get_draft(env).json()

    assert by_id(body["workflow"])["feat2"]["data"]["lesson_state"] == "editable"
    assert "feat1" not in by_id(body["workflow"]) and "mine" in by_id(body["workflow"])


def test_a_get_never_writes_the_draft(env):
    learner_with_draft(env)
    set_states(env, img1="hidden", match="locked")
    before = stored_row(env)

    assert get_draft(env).json()["adjusted"] is True
    assert get_draft(env).status_code == 200

    assert stored_row(env) == before


def test_putting_an_old_locked_node_that_is_hidden_now_is_not_an_error(env):
    learner_with_draft(env)
    old = get_draft(env).json()["workflow"]  # still holds img1
    set_states(env, img1="hidden")

    response = put_draft(env, old)

    assert response.status_code == 200
    assert "img1" not in by_id(response.json()["workflow"]) and response.json()["adjusted"] is True
