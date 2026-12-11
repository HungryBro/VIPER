"""Grading criteria of a Lab (todo T6b). The leak tests matter most: a learner learns no
target, threshold or answer value, and cannot open a target file."""
import json
import os

os.environ["AUTO_CREATE_TABLES"] = "false"

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from server import grading, schemas, utils_io
from server.models import LessonActivity, LessonAsset
from server.routers import courses
from server.routers import lesson_activities as activities
from server.workflow_runner import NodeOutput
from test_answer_templates import env, png_bytes, sift_with, upload_asset  # noqa: F401 (env is a fixture)
from test_lesson_activities import base, edge, node, set_answer, make_template, update, view, with_answer


def pipeline(*extra_nodes, extra_edges=()) -> dict:
    """image → sift → flann → homography: the one final result is the alignment."""
    return {
        "version": 1,
        "nodes": [
            node("img", "image-input", name="a.png", url="/static/samples/a.png"),
            node("feat", "sift"),
            node("match", "flannmatcher"),
            node("align", "homography-align"),
            *extra_nodes,
        ],
        "edges": [edge("img", "feat"), edge("feat", "match"), edge("match", "align"), *extra_edges],
    }


def criterion(**fields) -> dict:
    return {"id": "k1", "kind": "count", "metric": "count_pct", "node_type": "sift", "source": "answer",
            "weight": 100, **fields}


def create_empty(env, who: str = "a"):
    return env["login"](who).post(base(env))


def brief(criteria: list[dict]) -> list[tuple]:
    return [(item["kind"], item["metric"], item["node_type"], item["weight"]) for item in criteria]


def row(env) -> LessonActivity:
    with Session(env["engine"]) as db:
        found = db.scalar(select(LessonActivity).where(LessonActivity.deleted_at.is_(None)))
        db.expunge_all()
        return found


# ---- leaks ----

def test_a_learner_sees_only_id_kind_metric_and_weight_of_a_criterion(env):
    target = upload_asset(env, png_bytes(), "SECRET-target.png")
    with_answer(env, pipeline())
    sent = [
        criterion(id="t", kind="align", metric="psnr", node_type="homography-align", source="target_file",
                  target_asset_id=target["id"], strictness="custom", zero_at=12.125, full_at=41.375, weight=60),
        criterion(id="n", source="number", target_value=987654.5, strictness="strict", weight=40),
    ]
    assert update(env, criteria=sent, tolerances={"match": 33.333}).status_code == 200

    response = view(env, "learner")

    assert response.status_code == 200
    assert response.json()["criteria"] == [
        {"id": "t", "kind": "align", "metric": "psnr", "weight": 60, "node_type": "homography-align"},
        {"id": "n", "kind": "count", "metric": "count_pct", "weight": 40, "node_type": "sift"},
    ]
    for secret in ("target_asset_id", "target_value", "zero_at", "full_at", "strictness", "SECRET",
                   "12.125", "41.375", "987654.5", "33.333", f"lesson-assets/{target['id']}"):
        assert secret not in response.text, secret


@pytest.mark.parametrize("on", [False, True])
def test_a_learner_gets_neither_the_percent_table_nor_a_criterions_own_percents(env, monkeypatch, on):
    monkeypatch.setattr(schemas, "PERCENT_CRITERIA", on)
    with_answer(env, pipeline())
    sent = [criterion(id="a", kind="align", metric="corner_px", node_type="homography-align",
                      full_pct=7.125, zero_pct=13.875)]
    assert update(env, criteria=sent).status_code == 200
    manager = view(env).json()
    assert manager["percent_criteria"] is on
    assert manager["percent_groups"]["flannmatcher"] == "random"
    assert manager["percent_bands"]["training"]["normal"] == [15, 30]
    assert (manager["criteria"][0]["full_pct"], manager["criteria"][0]["zero_pct"]) == (7.125, 13.875)

    response = view(env, "learner")

    assert response.status_code == 200
    for secret in ("full_pct", "zero_pct", "percent_criteria", "percent_bands", "percent_groups", "7.125", "13.875",
                   '"random"', '"training"', "13.8"):
        assert secret not in response.text, secret


def test_a_criterion_names_a_node_type_only_when_the_learner_already_knows_it(env, monkeypatch):
    monkeypatch.setattr(activities, "LESSON_LIBRARY_RESTRICTED", True)
    with_answer(env, pipeline())
    sent = [
        criterion(id="added", source="number", target_value=1, weight=40),  # hidden node, learner may add it
        criterion(id="shown", node_type="flannmatcher", source="number", target_value=1, weight=30),  # locked
        criterion(id="secret", kind="align", metric="corner_px", node_type="homography-align", weight=30),
    ]
    assert update(env, criteria=sent, node_states={"match": "locked"}, allowed_node_types=["sift"]).status_code == 200
    before = view(env).json()["criteria"]

    response = view(env, "learner")

    assert response.status_code == 200
    assert {item["id"]: item["node_type"] for item in response.json()["criteria"]} == {
        "added": "sift", "shown": "flannmatcher", "secret": None}
    assert "homography-align" not in response.text
    assert view(env).json()["criteria"] == before  # the manager still sees every node type
    assert [item["node_type"] for item in before] == ["sift", "flannmatcher", "homography-align"]


def test_a_learner_gets_no_criterion_of_weight_0(env):
    with_answer(env, pipeline())
    sent = [
        criterion(id="weighed", weight=100),
        criterion(id="zz-unweighted-count", node_type="flannmatcher", weight=0),
        criterion(id="zz-unweighted-shape", kind="structure", metric="structure", node_type=None, weight=0),
    ]
    assert update(env, criteria=sent).status_code == 200

    response = view(env, "learner")

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["criteria"]] == ["weighed"]
    assert "zz-unweighted" not in response.text
    assert [item["id"] for item in view(env).json()["criteria"]] == [item["id"] for item in sent]


def test_a_target_file_is_hidden_from_learners_everywhere(env):
    other = upload_asset(env, png_bytes(), "open.png")
    target = upload_asset(env, png_bytes(), "target.png")
    assert sift_with(env, target["file_url"], "learner").status_code == 200  # an ordinary file until chosen
    with Session(env["engine"]) as db:
        key = db.get(LessonAsset, target["id"]).storage_key
    cached = utils_io.materialize(key)
    assert create_empty(env).status_code == 201

    assert update(env, criteria=[criterion(
        kind="mask", metric="iou", node_type="otsu", source="target_file", target_asset_id=target["id"],
    )]).status_code == 200

    listing = f"/api/lessons/{env['lesson']}/assets"
    assert [item["id"] for item in env["login"]("learner").get(listing).json()] == [other["id"]]
    assert env["login"]("learner").get(target["file_url"]).status_code == 404
    for reference in (target["file_url"], f"/static/private/{key}", cached):
        assert sift_with(env, reference, "learner").status_code == 404, reference
    for who in ("a", "admin"):
        assert [item["id"] for item in env["login"](who).get(listing).json()] == [other["id"], target["id"]]
        assert env["login"](who).get(target["file_url"]).status_code == 200
        assert sift_with(env, target["file_url"], who).status_code == 200


def test_a_manager_hides_and_shows_a_file_but_never_shows_a_target(env):
    asset = upload_asset(env, png_bytes())
    url = f"/api/lesson-assets/{asset['id']}"
    assert asset["hidden_from_learners"] is False
    assert env["login"]("learner").patch(url, json={"hidden_from_learners": True}).status_code == 403
    assert env["login"]("a").patch(url, json={"hidden_from_learners": True}).json()["hidden_from_learners"] is True
    assert env["login"]("learner").get(asset["file_url"]).status_code == 404
    assert env["login"]("a").patch(url, json={"hidden_from_learners": False}).status_code == 200
    assert env["login"]("learner").get(asset["file_url"]).status_code == 200

    create_empty(env)
    update(env, criteria=[criterion(kind="mask", metric="iou", node_type="otsu", source="target_file",
                                    target_asset_id=asset["id"])])

    assert env["login"]("a").patch(url, json={"hidden_from_learners": False}).status_code == 409
    assert env["login"]("learner").get(asset["file_url"]).status_code == 404


def test_a_file_can_be_uploaded_already_hidden(env):
    response = env["login"]("a").post(
        f"/api/lessons/{env['lesson']}/assets", files={"file": ("t.png", png_bytes(), "image/png")},
        data={"hidden_from_learners": "true"},
    )

    assert response.json()["hidden_from_learners"] is True
    assert env["login"]("learner").get(response.json()["file_url"]).status_code == 404


# ---- criteria from the answer ----

# image → sift → flann → homography: the nodes along the way get a criterion of weight 0 (Q150)
STEPS = [("count", "count_pct", "sift", 0), ("count", "count_pct", "flannmatcher", 0)]


def test_an_answer_creates_criteria_per_node_and_weighs_its_final_result(env):
    created = with_answer(env, pipeline())

    assert brief(created["criteria"]) == [*STEPS, ("align", "corner_px", "homography-align", 100),
                                          ("structure", "structure", None, 0)]
    assert [item.get("node_id") for item in created["criteria"]] == ["feat", "match", "align", None]
    assert {item["strictness"] for item in created["criteria"]} == {"normal"}
    assert created["has_answer"] is True and row(env).criteria == created["criteria"]


def test_two_final_results_share_the_weight_and_unscored_nodes_are_skipped(env):
    workflow = pipeline(node("ots", "otsu"), node("save", "save-image"), node("det", "yolo-detect"),
                        extra_edges=[edge("img", "ots"), edge("align", "save"), edge("img", "det")])

    # node order: after what feeds them, then by id at one position, so otsu comes before sift's chain
    assert sorted(brief(with_answer(env, workflow)["criteria"]), key=str) == sorted([
        *STEPS, ("align", "corner_px", "homography-align", 50), ("mask", "iou", "otsu", 50),
        ("structure", "structure", None, 0)], key=str)


def test_a_new_answer_drops_the_criteria_it_cannot_be_scored_by(env):
    with_answer(env, pipeline())
    mine = [criterion(id="mine", kind="align", metric="corner_px", node_type="homography-align",
                      strictness="strict", weight=100)]
    assert update(env, criteria=mine).status_code == 200

    replaced = with_answer(env, {"version": 1, "nodes": [node("img", "image-input"), node("ots", "otsu")],
                                 "edges": [edge("img", "ots")]})

    assert brief(replaced["criteria"]) == [("mask", "iou", "otsu", 100), ("structure", "structure", None, 0)]
    assert replaced["warnings"] == []


def otsu_only() -> dict:
    return {"version": 1, "nodes": [node("img", "image-input"), node("ots", "otsu")], "edges": [edge("img", "ots")]}


def test_otsu_criteria_make_way_for_the_alignment(env):
    assert brief(with_answer(env, otsu_only())["criteria"])[0] == ("mask", "iou", "otsu", 100)

    replaced = with_answer(env, pipeline())

    assert brief(replaced["criteria"]) == [("structure", "structure", None, 0), *STEPS,
                                           ("align", "corner_px", "homography-align", 100)]


def test_a_criterion_the_answer_still_has_keeps_its_values_and_shares_the_freed_weight(env):
    with_answer(env, pipeline(node("ots", "otsu"), extra_edges=[edge("img", "ots")]))
    mine = [criterion(id="mine", kind="align", metric="corner_px", node_type="homography-align",
                      strictness="custom", zero_at=30.0, full_at=3.0, weight=20),
            criterion(id="step", weight=15),  # sift: not a final result, still in the answer
            criterion(id="gone", kind="mask", metric="iou", node_type="otsu", weight=55),
            criterion(id="shape", kind="structure", metric="structure", node_type=None, weight=10)]
    assert update(env, criteria=mine).status_code == 200
    before = {item["id"]: item for item in row(env).criteria}

    after = {item["id"]: item for item in with_answer(env, pipeline())["criteria"]}

    added = after.pop("c-count")  # flann had no criterion of its own: it gets one, weighing nothing
    assert (added["node_id"], added["weight"]) == ("match", 0)
    assert after == {"mine": {**before["mine"], "weight": 48}, "step": {**before["step"], "weight": 42},
                     "shape": before["shape"]}


def test_an_answer_with_nothing_to_score_is_graded_on_structure_and_says_so(env):
    detect = {"version": 1, "nodes": [node("img", "image-input"), node("det", "yolo-detect")],
              "edges": [edge("img", "det")]}
    for before in (None, otsu_only()):  # a first answer, and one that replaces a scored answer
        if before:
            with_answer(env, before)
        answered = with_answer(env, detect)
        assert brief(answered["criteria"]) == [("structure", "structure", None, 100)]
        assert f"เกณฑ์ c-structure: {activities.NO_RESULT_WARNING}" in answered["warnings"]


def yolo_pipeline() -> dict:
    return {"version": 1,
            "nodes": [node("data", "yolo-dataset"), node("train", "yolo-train"),
                      node("eval", "detection-evaluation")],
            "edges": [edge("data", "train"), edge("train", "eval")]}


def test_training_map_is_a_criterion_of_its_own_beside_the_evaluation(env):
    criteria = with_answer(env, yolo_pipeline())["criteria"]

    assert brief(criteria) == [("higher", "ratio", "yolo-train", 50), ("higher", "ratio", "detection-evaluation", 50),
                               ("structure", "structure", None, 0)]
    assert [item["id"] for item in criteria] == ["c-higher", "c-higher-2", "c-structure"]
    again = with_answer(env, yolo_pipeline())["criteria"]
    assert again == criteria  # saving the same answer adds nothing


def test_every_node_of_a_kind_has_its_own_criterion(env):
    workflow = pipeline(node("ots", "otsu"), node("snake", "snake"),
                        extra_edges=[edge("img", "ots"), edge("img", "snake")])

    assert sorted(brief(with_answer(env, workflow)["criteria"]), key=str) == sorted([
        *STEPS, ("align", "corner_px", "homography-align", 34), ("mask", "iou", "otsu", 33),
        ("mask", "iou", "snake", 33), ("structure", "structure", None, 0)], key=str)


@pytest.mark.parametrize("results, expected", [
    ({"train": {"map": 0.5}, "eval": {"tp": 3, "fp": 1, "fn": 0}}, []),
    ({"train": {"map": 0.0}, "eval": {"tp": 0, "fp": 0, "fn": 4}},
     [("c-higher", "เป็น 0"), ("c-higher-2", "เป็น 0")]),
    ({"train": {}, "eval": {"tp": 3, "fp": 1, "fn": 0}}, [("c-higher", "ไม่มีค่าอ้างอิง")]),
])
def test_a_zero_or_missing_reference_value_warns_the_manager_only(env, results, expected):
    with_answer(env, yolo_pipeline())
    assert not any(text.startswith("เกณฑ์") for text in view(env).json()["warnings"])  # not run yet
    with Session(env["engine"]) as db:
        activity = db.scalar(select(LessonActivity))
        activity.reference_status = "done"
        activity.reference_results = {"nodes": {
            node_id: {"type": kind, "metrics": results[node_id], "files": {}}
            for node_id, kind in (("train", "yolo-train"), ("eval", "detection-evaluation"))}}
        db.commit()

    warned = [text for text in view(env).json()["warnings"] if text.startswith("เกณฑ์")]

    assert len(warned) == len(expected)
    for text, (item_id, words) in zip(warned, expected):
        assert text.startswith(f"เกณฑ์ {item_id}:") and words in text
    learner = view(env, "learner")
    assert "warnings" not in learner.json() and "ค่าอ้างอิง" not in learner.text


def make_legacy(env, **fields) -> None:
    with Session(env["engine"]) as db:
        activity = db.scalar(select(LessonActivity))
        activity.criteria = None
        for name, value in fields.items():
            setattr(activity, name, value)
        db.commit()


def test_an_older_activity_reads_its_weights_and_tolerances_as_criteria(env):
    workflow = {"version": 1, "nodes": [node("img", "image-input"), node("feat", "sift")],
                "edges": [edge("img", "feat")]}
    with_answer(env, workflow)
    make_legacy(env, weights={"structure": 30, "result": 70}, tolerances={"feat": 8.0})

    body = view(env).json()

    assert brief(body["criteria"]) == [("count", "count_pct", "sift", 70), ("structure", "structure", None, 30)]
    count = body["criteria"][0]
    assert (count["strictness"], count["full_at"], count["zero_at"]) == ("custom", 8.0, 16.0)
    assert [item["weight"] for item in view(env, "learner").json()["criteria"]] == [70, 30]
    stored = row(env)  # reading writes nothing, and the old columns stay
    assert (stored.criteria, stored.weights, stored.tolerances) == (
        None, {"structure": 30, "result": 70}, {"feat": 8.0})


def test_a_new_answer_keeps_an_older_activitys_converted_criteria(env):
    with_answer(env, pipeline())
    make_legacy(env, weights={"structure": 40, "result": 60})

    again = with_answer(env, pipeline(node("ots", "otsu"), extra_edges=[edge("img", "ots")]))

    assert brief(again["criteria"])[:2] == [("align", "corner_px", "homography-align", 60),
                                            ("structure", "structure", None, 40)]
    assert sorted(brief(again["criteria"])[2:], key=str) == sorted([*STEPS, ("mask", "iou", "otsu", 0)], key=str)


# ---- PUT criteria ----

def test_changing_any_value_of_a_criterion_raises_the_version(env):
    current = with_answer(env, pipeline())
    same = update(env, criteria=current["criteria"]).json()
    assert same["version"] == 1

    for number, change in enumerate(({"strictness": "strict"},
                                     {"strictness": "custom", "zero_at": 30.0, "full_at": 3.0}), start=2):
        sent = [{**item, **change} if item.get("node_id") == "align" else item for item in current["criteria"][:3]]
        sent.append(current["criteria"][3])
        assert update(env, criteria=sent).json()["version"] == number
        assert update(env, criteria=sent).json()["version"] == number


@pytest.mark.parametrize("criteria", [
    [],
    [criterion(weight=99)],
    [criterion(weight=50), criterion(weight=50)],  # the same id twice
    [criterion(metric="psnr")],
    [criterion(node_type="otsu")],
    [criterion(source="number")],
    [criterion(source="target_file", kind="mask", metric="iou", node_type="otsu")],
    [criterion(strictness="custom", zero_at=1.0)],
    [criterion(strictness="custom", zero_at=1.0, full_at=1.0)],
    [criterion(kind="align", metric="psnr", node_type="affine-align")],
    [criterion(kind="structure", metric="structure")],
    [criterion(zero_pct=100.5)],
    [criterion(full_pct=-1.0)],
    None,
])
def test_wrong_criteria_are_422_and_change_nothing(env, criteria):
    before = with_answer(env, pipeline())["criteria"]

    assert update(env, criteria=criteria).status_code == 422
    assert (row(env).criteria, row(env).version) == (before, 1)


@pytest.mark.usefixtures("percent")
@pytest.mark.parametrize("fields", [
    {"full_pct": 10.0, "zero_pct": 10.0},
    {"full_pct": 20.0},  # the level's zero is 20
    {"zero_pct": 5.0},  # the level's full is 10
])
def test_a_percent_pair_out_of_order_is_422_when_on(env, fields):
    before = with_answer(env, pipeline())["criteria"]

    assert update(env, criteria=[criterion(**fields)]).status_code == 422
    assert (row(env).criteria, row(env).version) == (before, 1)


def test_percent_numbers_are_kept_unused_while_off(env):
    with_answer(env, pipeline())
    sent = [criterion(full_pct=20.0, zero_pct=5.0),  # not checked against anything while off
            criterion(id="k2", weight=0, strictness="custom", zero_at=30.0, full_at=3.0, full_pct=7.0)]

    assert update(env, criteria=sent).status_code == 200

    first, second = view(env).json()["criteria"]
    assert (first["full_pct"], first["zero_pct"], second["full_pct"]) == (20.0, 5.0, 7.0)
    assert (second["strictness"], second["full_at"]) == ("custom", 3.0)  # as stored, not read as percent
    assert view(env).json()["percent_criteria"] is False
    assert row(env).criteria[0]["full_pct"] == 20.0


@pytest.mark.parametrize("what", ["another lesson", "deleted", "link", "unknown"])
def test_a_target_must_be_a_live_file_of_this_lesson(env, what):
    asset = upload_asset(env, png_bytes())["id"]
    if what == "another lesson":
        lesson = env["login"]("a").post(f"/api/courses/{env['course']}/lessons").json()["id"]
        asset = env["login"]("a").post(
            f"/api/lessons/{lesson}/assets", files={"file": ("x.png", png_bytes(), "image/png")}).json()["id"]
    elif what == "deleted":
        assert env["login"]("a").delete(f"/api/lesson-assets/{asset}").status_code == 204
    elif what == "link":
        asset = env["login"]("a").post(
            f"/api/lessons/{env['lesson']}/assets/link", json={"name": "L", "url": "https://example.com"}).json()["id"]
    else:
        asset = 999
    create_empty(env)

    response = update(env, criteria=[criterion(
        kind="mask", metric="iou", node_type="otsu", source="target_file", target_asset_id=asset)])

    assert response.status_code == 422, response.text
    assert row(env).criteria == []


# ---- a Lab with no answer, and publishing ----

def test_a_lab_without_an_answer_starts_from_one_empty_input(env):
    created = create_empty(env)

    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["has_answer"], body["criteria"], body["input_refs"], body["warnings"]) == (False, [], [], [])
    starter = view(env, "learner").json()["starter_workflow"]
    assert [(n["type"], n["data"]["payload"], n["data"]["lesson_state"]) for n in starter["nodes"]] == [
        ("image-input", {}, "editable")]
    assert create_empty(env).status_code == 409
    template = env["login"]("a").get(f"/api/lessons/{env['lesson']}/answer-template").json()
    assert "no_answer" not in template["workflow"]

    answered = set_answer(env, make_template(env, workflow=pipeline())).json()
    assert (answered["has_answer"], answered["version"]) == (True, 2)
    assert ("align", "corner_px", "homography-align", 100) in brief(answered["criteria"])


@pytest.mark.parametrize("who, expected", [("learner", 403), ("b", 403), ("outsider", 403), (None, 401)])
def test_only_a_manager_creates_a_lab(env, who, expected):
    assert env["login"](who).post(base(env)).status_code == expected


def blockers(env) -> list[list[str]]:
    client = env["login"]("a")
    one = client.get(f"/api/courses/{env['course']}").json()["publish_blockers"]
    listed = client.get("/api/courses/managed").json()["items"][0]["publish_blockers"]
    return [one, listed]


def test_publishing_is_blocked_while_a_criterion_needs_a_missing_answer(env):
    status_url = f"/api/courses/{env['course']}/status"
    assert env["login"]("a").post(status_url, json={"status": "draft"}).status_code == 200
    create_empty(env)
    update(env, criteria=[criterion(source="number", target_value=30.0)])
    assert blockers(env) == [[], []]

    update(env, criteria=[criterion()])

    assert blockers(env) == [[courses.ANSWER_MISSING_BLOCKER]] * 2
    assert env["login"]("a").post(status_url, json={"status": "published"}).status_code == 409
    with_answer(env, pipeline())
    assert blockers(env) == [[], []]
    assert env["login"]("a").post(status_url, json={"status": "published"}).status_code == 200


# ---- a reference value of 0, or none ----

def zero_case(kind: str, metric: str, node_type: str, reference: dict, **fields):
    """(criterion, its warning, mark(learner metrics) -> pct) against this answer result."""
    item = {"id": "k1", "kind": kind, "metric": metric, "node_type": node_type, "source": "answer",
            "weight": 100, "strictness": "normal", **fields}
    answer = {"nodes": [node("n", node_type)], "edges": []}
    kept = {"nodes": {"n": {"type": node_type, "metrics": reference, "files": {}}}}

    def mark(metrics: dict) -> float:
        return grading.grade(
            criteria=[item], score_bands=None, max_score=10, answer_workflow=answer, learner_workflow=answer,
            outputs={"n": NodeOutput(node_type, metrics=metrics)}, reference=kept, open_target=None,
        )["criteria"][0]["pct"]

    return grading.reference_problem(item, answer, kept), mark


@pytest.mark.parametrize("strictness", ["lenient", "normal", "strict"])
@pytest.mark.parametrize("kind, metric, node_type, key, words, pct_of_half", [
    ("higher", "ratio", "yolo-train", "map", "งานที่ได้ 0 ก็ได้คะแนนเต็มข้อนี้", 100),
    ("lower", "ratio", "brisque", "brisque", "งานที่ได้ 0 ก็ได้คะแนนเต็มข้อนี้", 0),
    ("count", "count_pct", "sift", "num_keypoints", "เฉพาะงานที่ได้ 0 เท่านั้นที่ได้คะแนนเต็มข้อนี้", 0),
])
def test_the_zero_reference_warning_matches_the_marks(strictness, kind, metric, node_type, key, words, pct_of_half):
    warning, mark = zero_case(kind, metric, node_type, {key: 0}, strictness=strictness)

    assert words in warning
    assert (mark({key: 0}), mark({key: 0.5})) == (100, pct_of_half)


def test_the_zero_reference_warning_gives_the_real_mark_of_a_custom_strictness():
    warning, mark = zero_case("higher", "ratio", "yolo-train", {"map": 0}, strictness="custom",
                              zero_at=1.0, full_at=1.5)

    assert mark({"map": 0}) == 0
    assert "งานที่ได้ 0 ก็ได้ 0% ของข้อนี้" in warning


def test_the_missing_reference_warning_matches_what_grading_does():
    warning, mark = zero_case("higher", "ratio", "yolo-train", {})

    assert "ตรวจไม่สำเร็จ" in warning and "น้ำหนัก" not in warning
    with pytest.raises(grading.GradingError):
        mark({"map": 0.5})
    warning, mark = zero_case("higher", "ratio", "yolo-train", {}, weight=0)
    assert warning is None  # weight 0 changes no mark
    assert mark({"map": 0.5}) == 0
    assert zero_case("higher", "ratio", "yolo-train", {"map": 0}, weight=0)[0] is None


def finish_reference(env, train: dict, evaluation: dict) -> None:
    with Session(env["engine"]) as db:
        activity = db.scalar(select(LessonActivity).where(LessonActivity.deleted_at.is_(None)))
        activity.reference_status = "done"
        activity.reference_results = {"fingerprint": activities.answer_fingerprint(activity), "nodes": {
            "train": {"type": "yolo-train", "metrics": train, "files": {}},
            "eval": {"type": "detection-evaluation", "metrics": evaluation, "files": {}}}}
        db.commit()


def weighted(train: int) -> list[dict]:
    return [criterion(id=item_id, kind="higher", metric="ratio", node_type=kind, weight=weight)
            for item_id, kind, weight in (("c-higher", "yolo-train", train),
                                          ("c-higher-2", "detection-evaluation", 100 - train))]


GOOD_EVAL = {"tp": 3, "fp": 1, "fn": 0}


@pytest.mark.parametrize("train", [{"map": 0.0}, {}])
def test_publishing_is_blocked_by_a_zero_or_missing_reference_that_weighs(env, train):
    status_url = f"/api/courses/{env['course']}/status"
    assert env["login"]("a").post(status_url, json={"status": "draft"}).status_code == 200
    with_answer(env, yolo_pipeline())
    finish_reference(env, train, GOOD_EVAL)

    assert blockers(env) == [[courses.ZERO_REFERENCE_BLOCKER]] * 2
    refused = env["login"]("a").post(status_url, json={"status": "published"})
    assert refused.status_code == 409
    assert refused.json()["detail"]["blockers"] == [courses.ZERO_REFERENCE_BLOCKER]

    assert update(env, criteria=weighted(0)).status_code == 200  # weight 0 does not count
    assert blockers(env) == [[], []]
    assert update(env, criteria=weighted(50)).status_code == 200
    assert blockers(env) == [[courses.ZERO_REFERENCE_BLOCKER]] * 2

    assert update(env, criteria=weighted(0)[1:]).status_code == 200  # criterion removed
    assert blockers(env) == [[], []]
    assert update(env, criteria=weighted(50)).status_code == 200
    finish_reference(env, {"map": 0.4}, GOOD_EVAL)  # the answer now reaches a value
    assert blockers(env) == [[], []]
    assert env["login"]("a").post(status_url, json={"status": "published"}).status_code == 200


@pytest.mark.parametrize("kind, metric, node_type", [
    ("mask", "iou", "otsu"), ("align", "corner_px", "affine-align"),  # image nodes cannot be in a Lab answer
    ("count", "count_pct", "orb"), ("higher", "ratio", "ssim"),
])
def test_a_weighted_criterion_whose_node_left_the_answer_blocks_publishing(env, kind, metric, node_type):
    status_url = f"/api/courses/{env['course']}/status"
    assert env["login"]("a").post(status_url, json={"status": "draft"}).status_code == 200
    with_answer(env, pipeline(node("gone", node_type), extra_edges=[edge("img", "gone")]))
    lost = criterion(id="lost", kind=kind, metric=metric, node_type=node_type, weight=70)
    kept = criterion(id="shape", kind="structure", metric="structure", node_type=None, weight=30)
    assert update(env, criteria=[lost, kept]).status_code == 200
    assert blockers(env) == [[], []]

    with_answer(env, pipeline())  # the answer has not been run
    # A new answer drops or moves such a criterion itself (Q133): an instructor can still send one.
    assert update(env, criteria=[lost, kept]).status_code == 200

    assert row(env).reference_status != "done"
    assert blockers(env) == [[courses.ZERO_REFERENCE_BLOCKER]] * 2
    assert env["login"]("a").post(status_url, json={"status": "published"}).status_code == 409
    assert any(text.startswith("เกณฑ์ lost:") for text in view(env).json()["warnings"])

    assert update(env, criteria=[{**lost, "weight": 0}, {**kept, "weight": 100}]).status_code == 200
    assert blockers(env) == [[], []]
    assert not any(text.startswith("เกณฑ์") for text in view(env).json()["warnings"])


def test_a_learner_never_sees_the_zero_reference_blocker_or_warning(env):
    with_answer(env, yolo_pipeline())
    finish_reference(env, {"map": 0.0}, GOOD_EVAL)  # published already: it stays published
    assert blockers(env) == [[courses.ZERO_REFERENCE_BLOCKER]] * 2

    course = f"/api/courses/{env['course']}"
    for url in ("/api/courses", course, f"{course}/lessons", base(env)):
        response = env["login"]("learner").get(url)
        assert response.status_code == 200, url
        assert "ค่าอ้างอิง" not in response.text, url
    assert env["login"]("learner").get(course).json()["publish_blockers"] is None


def test_strictness_presets_follow_the_spec_table():
    assert activities.STRICTNESS_POINTS["psnr"]["normal"] == (20, 40)
    assert activities.STRICTNESS_POINTS["corner_px"] == {"lenient": (40, 10), "normal": (20, 5), "strict": (10, 2)}
    assert activities.STRICTNESS_POINTS["iou"]["strict"] == (0.6, 0.95)
    assert activities.STRICTNESS_COUNT_PCT == {"lenient": 20, "strict": 5}
    assert activities.STRICTNESS_RATIO["lower"] == {"lenient": 1.2, "normal": 1.1, "strict": 1.05}
    json.dumps(activities.STRICTNESS_RATIO)


# ---- criteria per node (Q146, Q149-Q151) ----


def two_sifts() -> dict:
    """Two inputs, two SIFTs: the lower one is saved first, so only the position numbers them."""
    nodes = [node("img", "image-input"), node("low", "sift"), node("high", "sift"),
             node("match", "flannmatcher"), node("align", "homography-align")]
    for item, y in zip(nodes, (0, 300, 0, 100, 100)):
        item["position"] = {"x": 0, "y": y}
    return {"version": 1, "nodes": nodes, "edges": [edge("img", "high"), edge("img", "low"),
            edge("high", "match"), edge("low", "match"), edge("match", "align")]}


def by_node(criteria: list[dict]) -> dict:
    return {item["node_id"]: item["weight"] for item in criteria if item.get("node_id")}


def test_two_nodes_of_a_type_get_a_criterion_each_in_canvas_order(env):
    created = with_answer(env, two_sifts())

    assert created["node_order"] == ["img", "high", "low", "match", "align"]
    assert [item.get("node_id") for item in created["criteria"]] == ["high", "low", "match", "align", None]
    assert by_node(created["criteria"]) == {"high": 0, "low": 0, "match": 0, "align": 100}


def test_a_criterion_with_a_node_stays_only_with_that_node(env):
    current = with_answer(env, two_sifts())["criteria"]
    weights = {"high": 30, "low": 20, "match": 0, "align": 50, None: 0}
    sent = [{**item, "weight": weights[item.get("node_id")]} for item in current]
    assert update(env, criteria=sent).status_code == 200
    changed = two_sifts()
    changed["nodes"][1] = {**node("low", "orb"), "position": {"x": 0, "y": 300}}  # same id, another type

    after = with_answer(env, changed)["criteria"]

    kept_ids = {item["id"] for item in after}
    assert [(item["node_id"], item["node_type"], item["weight"]) for item in after if item.get("node_id")] == [
        ("high", "sift", 40), ("match", "flannmatcher", 0), ("align", "homography-align", 60), ("low", "orb", 0)]
    assert len(kept_ids) == len(after)


@pytest.mark.parametrize("fields", [
    {"node_id": "nobody"},
    {"node_id": "match"},  # a flannmatcher, not a sift
    {"node_id": "../x"},
])
def test_a_node_id_must_name_an_answer_node_of_the_type(env, fields):
    before = with_answer(env, pipeline())["criteria"]

    assert update(env, criteria=[criterion(**fields)]).status_code == 422
    assert row(env).criteria == before


def test_a_new_answer_gives_the_results_back_their_weight_when_none_had_any(env):
    detect = {"version": 1, "nodes": [node("img", "image-input"), node("det", "yolo-detect")],
              "edges": [edge("img", "det")]}
    assert brief(with_answer(env, detect)["criteria"]) == [("structure", "structure", None, 100)]

    replaced = with_answer(env, pipeline())

    assert brief(replaced["criteria"]) == [("structure", "structure", None, 0), *STEPS,
                                           ("align", "corner_px", "homography-align", 100)]
    mine = [{**item, "weight": 100 if item["kind"] == "structure" else 0} for item in replaced["criteria"]]
    assert update(env, criteria=mine).status_code == 200
    assert with_answer(env, pipeline())["criteria"] == row(env).criteria
    assert brief(row(env).criteria) == brief(mine)  # the same answer again: the instructor's choice stays


def test_a_learner_learns_no_node_id_and_no_number_of_a_node(env, monkeypatch):
    monkeypatch.setattr(activities, "LESSON_LIBRARY_RESTRICTED", True)
    workflow = two_sifts()
    renamed = {"img": "img", "low": "ZZlow", "high": "ZZhigh", "match": "ZZmatch", "align": "ZZalign"}
    for item in workflow["nodes"]:
        item["id"] = renamed[item["id"]]
    for item in workflow["edges"]:
        item["source"], item["target"] = renamed[item["source"]], renamed[item["target"]]
    current = with_answer(env, workflow)["criteria"]
    sent = [{**item, "weight": 25 if item.get("node_id") else 0} for item in current]
    assert update(env, criteria=sent, allowed_node_types=["sift"]).status_code == 200

    response = view(env, "learner")

    assert response.status_code == 200
    assert [set(item) for item in response.json()["criteria"]] == [{"id", "kind", "metric", "weight", "node_type"}] * 4
    assert [item["node_type"] for item in response.json()["criteria"]] == ["sift", "sift", None, None]
    for secret in ("node_id", "node_order", "ZZ", "#"):
        assert secret not in response.text, secret


def sift_run(counts: dict, learner: dict, criteria: list[dict] | None = None) -> list[float]:
    """Percent of each criterion: counts are the learner's keypoints per node, the answer's SIFTs have
    100 ("high", number 1) and 50 ("low", number 2)."""
    answer = two_sifts()
    sift = {"kind": "count", "metric": "count_pct", "node_type": "sift", "source": "answer",
            "strictness": "normal", "target_asset_id": None, "target_value": None,
            "zero_at": None, "full_at": None, "weight": 50}
    criteria = criteria or [{**sift, "id": "one", "node_id": "high"}, {**sift, "id": "two", "node_id": "low"}]
    result = grading.grade(
        criteria=[{**sift, **item} for item in criteria], score_bands=None, max_score=None,
        answer_workflow=answer, learner_workflow=learner,
        outputs={key: NodeOutput("sift", metrics={"num_keypoints": value}) for key, value in counts.items()},
        reference={"nodes": {key: {"type": "sift", "metrics": {"num_keypoints": value}, "files": {}}
                             for key, value in (("high", 100), ("low", 50))}},
        open_target=lambda asset_id: None,
    )
    return [item["pct"] for item in result["criteria"]]


def learner_of(**positions) -> dict:
    return {"nodes": [{"id": key, "type": "sift", "position": {"x": 0, "y": y}} for key, y in positions.items()],
            "edges": []}


def test_a_learner_node_is_paired_by_id_then_by_its_place_among_the_type():
    # the same ids: positions do not matter
    assert sift_run({"high": 100, "low": 50}, learner_of(high=900, low=0)) == [100.0, 100.0]
    assert sift_run({"high": 50, "low": 100}, learner_of(high=0, low=900)) == [0.0, 0.0]
    # nodes of their own: the k-th of the learner's against the k-th of the answer's
    assert sift_run({"x": 50, "y": 100}, learner_of(x=300, y=0)) == [100.0, 100.0]
    assert sift_run({"x": 100, "y": 50}, learner_of(x=300, y=0)) == [0.0, 0.0]
    # one kept, one rebuilt: the kept one is not counted twice
    assert sift_run({"low": 50, "x": 100}, learner_of(low=0, x=300)) == [100.0, 100.0]
    # one node only scores one criterion
    assert sift_run({"x": 100}, learner_of(x=0)) == [100.0, 0.0]


def test_work_graded_by_type_scores_the_same_as_before():
    """Criteria without node_id: the best node of the type, against the answer's final one of the
    type, else the first saved ("low", 50), never the canvas order."""
    old = [{"id": "c-count", "weight": 100}]

    assert sift_run({"x": 10, "y": 50}, learner_of(x=0, y=300), criteria=old) == [100.0]
    assert sift_run({"high": 100, "low": 10}, learner_of(high=0, low=300), criteria=old) == [0.0]
