"""server/grading.py (todo T9b): scoring one run against the criteria."""
import json
import os

os.environ["AUTO_CREATE_TABLES"] = "false"

import cv2
import numpy as np
import pytest

from server import grading, utils_io
from server.grading import GradingError, grade, structure_pct
from server.routers.submissions import _learner_criterion
from server.schemas import percent_band, percent_form
from server.workflow_runner import NodeOutput

H = [[1.0, 0.0, 5.0], [0.0, 1.0, -3.0], [0.0, 0.0, 1.0]]


@pytest.fixture(autouse=True)
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(utils_io, "STORAGE_DIR", os.path.realpath(tmp_path))
    return tmp_path


def picture(tmp_path, name, array):
    cv2.imwrite(str(tmp_path / name), array)
    return str(tmp_path / name)


def gray(value=100, size=(20, 30)):
    return np.full(size, value, np.uint8)


def half_mask(columns=15):
    mask = gray(0)
    mask[:, :columns] = 255
    return mask


def criterion(kind, metric, node_type, *, weight=100, source="answer", strictness="normal", **extra):
    return {
        "id": f"c-{kind}", "kind": kind, "metric": metric, "node_type": node_type, "source": source,
        "target_asset_id": None, "target_value": None, "strictness": strictness,
        "zero_at": None, "full_at": None, "weight": weight, **extra,
    }


def graph(*types, edges=()):
    return {
        "nodes": [{"id": f"n{index}", "type": kind} for index, kind in enumerate(types)],
        "edges": [{"source": f"n{a}", "target": f"n{b}"} for a, b in edges],
    }


def kept(node_type, metrics=None, files=None, node_id="n0"):
    return {"nodes": {node_id: {"type": node_type, "metrics": metrics or {}, "files": files or {}}}}


def run(criteria, outputs, *, answer=None, learner=None, reference=None, target=None, bands=None, max_score=None):
    node_type = criteria[0]["node_type"] or "otsu"
    answer = graph(node_type) if answer is None else answer
    return grade(
        criteria=criteria, score_bands=bands, max_score=max_score, answer_workflow=answer,
        learner_workflow=answer if learner is None else learner,
        outputs={str(index): output for index, output in enumerate(outputs)},
        reference=reference, open_target=lambda asset_id: target,
    )


def only(result):
    return result["criteria"][0]


def count_run(value, target=100, **extra):
    item = criterion("count", "count_pct", extra.pop("node_type", "bfmatcher"), **extra)
    return only(run(
        [item], [NodeOutput(item["node_type"], metrics={"num_inliers": value, "num_keypoints": value})],
        reference=kept(item["node_type"], {"num_inliers": target, "num_keypoints": target}),
    ))["pct"]


def ratio_run(value, target, node_type="ssim", kind="higher", **extra):
    key = grading.VALUE_KEYS[node_type]
    return only(run(
        [criterion(kind, "ratio", node_type, **extra)], [NodeOutput(node_type, metrics={key: value})],
        reference=kept(node_type, {key: target}),
    ))


# ---- the answer against itself ----


@pytest.mark.parametrize("kind,metric,node_type,metrics", [
    ("count", "count_pct", "sift", {"num_keypoints": 40}),
    ("count", "count_pct", "flannmatcher", {"num_inliers": 0}),
    ("higher", "ratio", "yolo-train", {"map": 0.8}),
    ("higher", "ratio", "classification-evaluation", {"accuracy": 0.75}),
    ("higher", "ratio", "detection-evaluation", {"tp": 3, "fp": 1, "fn": 1}),
    ("higher", "ratio", "psnr", {"psnr": "inf"}),
    ("higher", "ratio", "ssim", {"ssim": 0.9}),
    ("lower", "ratio", "brisque", {"brisque": 20.0}),
    ("align", "corner_px", "homography-align", {"homography_matrix": H, "source_width": 30, "source_height": 20}),
    ("align", "corner_px", "affine-align", {"affine_matrix": H[:2], "source_width": 30, "source_height": 20}),
])
def test_the_answer_against_itself_scores_100_on_values(kind, metric, node_type, metrics):
    result = run(
        [criterion(kind, metric, node_type)], [NodeOutput(node_type, metrics=metrics)],
        reference=kept(node_type, metrics),
    )
    assert (result["total_pct"], result["score"], only(result)["reason"]) == (100.0, 10.0, None)
    json.dumps(result, allow_nan=False)  # goes into a JSON column


def test_the_same_picture_and_mask_score_100(storage):
    image = picture(storage, "image.png", gray())
    mask = picture(storage, "mask.png", half_mask())
    result = run(
        [criterion("image", "psnr", "clahe", weight=50), criterion("mask", "iou", "otsu", weight=50)],
        [NodeOutput("clahe", image, image), NodeOutput("otsu", mask_path=mask)],
        answer=graph("clahe", "otsu"),
        reference={"nodes": {
            "n0": {"type": "clahe", "files": {"preview": "image.png"}},
            "n1": {"type": "otsu", "files": {"mask": "mask.png"}},
        }},
    )
    assert result["total_pct"] == 100.0
    assert [item["raw"] for item in result["criteria"]] == ["inf", 1.0]
    json.dumps(result, allow_nan=False)


# ---- pictures, masks, matrices ----


def test_psnr_and_iou_follow_the_two_points_and_resizing_warns(storage):
    target = picture(storage, "target.png", gray(100))
    # 30 dB is half way between 20 and 40: mse = 255^2 / 1000, a step of about 8 grey levels
    near = picture(storage, "near.png", gray(108))
    item = criterion("image", "psnr", "clahe", source="target_file", target_asset_id=7)
    scored = only(run([item], [NodeOutput("clahe", near, near)], target=target))
    assert scored["pct"] == pytest.approx((scored["raw"] - 20) / 20 * 100, abs=1e-4)
    assert scored["warning"] is None

    big = picture(storage, "big.png", gray(100, (40, 60)))
    scored = only(run([item], [NodeOutput("clahe", big, big)], target=target))
    assert (scored["pct"], scored["warning"]) == (100.0, grading.RESIZED_PICTURE)

    wanted = picture(storage, "wanted.png", half_mask(20))
    got = picture(storage, "got.png", cv2.resize(half_mask(10), (60, 40), interpolation=cv2.INTER_NEAREST))
    item = criterion("mask", "iou", "snake", source="target_file", target_asset_id=7, strictness="custom",
                     zero_at=0.0, full_at=1.0)
    scored = only(run([item], [NodeOutput("snake", mask_path=got)], target=wanted))
    assert (scored["raw"], scored["pct"], scored["warning"]) == (0.5, 50.0, grading.RESIZED_MASK)


def test_corner_distance():
    reference = kept("homography-align", {"homography_matrix": H, "source_width": 30, "source_height": 20})
    moved = [[1.0, 0.0, 15.0], [0.0, 1.0, -3.0], [0.0, 0.0, 1.0]]  # 10 px: a third of 20 -> 5 left
    scored = only(run(
        [criterion("align", "corner_px", "homography-align")],
        [NodeOutput("homography-align", metrics={"homography_matrix": moved})], reference=reference,
    ))
    assert scored["raw"] == pytest.approx(10)
    assert scored["pct"] == pytest.approx(200 / 3, abs=1e-4)


@pytest.mark.parametrize("matrix", [
    None, [[0.0] * 3] * 3, [[1, 0, 0], [1, 0, 0], [0, 0, 1]],
    [["nan", 0, 0], [0, 1, 0], [0, 0, 1]], [[1, 0, 0], [0, 1, 0], [1, 0, 0]], [[1, 2], [3, 4]],
])
def test_a_matrix_that_cannot_be_used_scores_0(matrix):
    scored = only(run(
        [criterion("align", "corner_px", "homography-align")],
        [NodeOutput("homography-align", metrics={"homography_matrix": matrix})],
        reference=kept("homography-align", {"homography_matrix": H, "source_width": 30, "source_height": 20}),
    ))
    assert (scored["pct"], scored["reason"]) == (0.0, grading.BAD_MATRIX)


# ---- missing things ----


def test_no_node_of_the_type_scores_0_with_a_reason_and_an_empty_graph_scores_0():
    items = [
        criterion("count", "count_pct", "sift", weight=60),
        criterion("structure", "structure", None, weight=40),
    ]
    result = run(items, [], answer=graph("image-input", "sift", edges=[(0, 1)]), learner=graph())
    assert (result["total_pct"], result["score"], result["structure_pct"], result["result_pct"]) == (0, 0, 0, 0)
    assert "sift" in only(result)["reason"]


@pytest.mark.parametrize("node_type,reason", [
    ("yolo-train", grading.NO_MAP),
    ("detection-evaluation", grading.NO_BOX_COUNTS),
    ("classification-evaluation", grading.NO_VALUE),
])
def test_a_node_without_its_value_scores_0(node_type, reason):
    scored = only(run(
        [criterion("higher", "ratio", node_type)], [NodeOutput(node_type)],
        reference=kept(node_type, {"map": 0.5, "accuracy": 0.5, "tp": 1, "fp": 0, "fn": 0}),
    ))
    assert (scored["pct"], scored["reason"]) == (0.0, reason)


def test_bbox_is_not_supported_yet_and_is_no_error():
    scored = only(run([criterion("bbox", "f1", "yolo-detect")], [NodeOutput("yolo-detect")]))
    assert (scored["pct"], scored["reason"]) == (0.0, grading.NOT_SUPPORTED)


def test_a_reference_or_target_that_cannot_be_used_is_an_error_without_a_path(storage):
    image = picture(storage, "image.png", gray())
    learner = [NodeOutput("clahe", image, image)]
    for reference in (None, kept("clahe", files={"preview": "gone.png"})):
        with pytest.raises(GradingError) as error:
            run([criterion("image", "psnr", "clahe")], learner, reference=reference)
        assert str(storage) not in str(error.value)
    item = criterion("image", "psnr", "clahe", source="target_file", target_asset_id=7)
    with pytest.raises(GradingError) as error:
        run([item], learner, target=str(storage / "gone.png"))
    assert str(storage) not in str(error.value)


def broken_beside_a_good_one(weight):
    """A mAP criterion the answer has no value for, beside a keypoint count that is right."""
    return run(
        [criterion("higher", "ratio", "yolo-train", weight=weight),
         criterion("count", "count_pct", "sift", weight=100 - weight)],
        [NodeOutput("yolo-train", metrics={"map": 0.5}), NodeOutput("sift", metrics={"num_keypoints": 40})],
        answer=graph("yolo-train", "sift"),
        reference={"nodes": {**kept("yolo-train")["nodes"],
                             **kept("sift", {"num_keypoints": 40}, node_id="n1")["nodes"]}},
    )


def test_a_criterion_of_weight_0_without_a_reference_does_not_stop_the_grading():
    result = broken_beside_a_good_one(0)

    assert (result["total_pct"], result["result_pct"]) == (100, 100)
    assert (only(result)["pct"], only(result)["reason"]) == (0, grading.NO_REFERENCE)
    # the learner mapping adds nothing to it (_learner_view then drops a weight of 0 altogether)
    assert _learner_criterion(only(result)).model_dump() == {
        "id": "c-higher", "kind": "higher", "weight": 0, "pct": 0.0, "raw": None,
        "reason": grading.NO_REFERENCE, "warning": None,
    }


def test_a_criterion_that_weighs_without_a_reference_is_still_an_error():
    with pytest.raises(GradingError):
        broken_beside_a_good_one(1)


def test_a_target_of_weight_0_that_cannot_be_opened_gives_the_reason(storage):
    image = picture(storage, "image.png", gray())
    item = criterion("image", "psnr", "clahe", weight=0, source="target_file", target_asset_id=7)

    result = only(run([item], [NodeOutput("clahe", image, image)], target=str(storage / "gone.png")))

    assert (result["pct"], result["reason"]) == (0, grading.BAD_TARGET)


def test_a_learner_file_that_cannot_be_read_gives_no_path(storage):
    picture(storage, "image.png", gray())
    scored = only(run(
        [criterion("image", "psnr", "clahe")], [NodeOutput("clahe", preview_path=str(storage / "gone.png"))],
        reference=kept("clahe", files={"preview": "image.png"}),
    ))
    assert (scored["pct"], scored["reason"]) == (0.0, grading.NO_PICTURE)


# ---- counts (Q79, Q80) ----


def test_count_against_the_answer():
    assert [count_run(value) for value in (100, 90, 110, 85, 80, 70)] == [100, 100, 100, 50, 0, 0]
    assert count_run(75, node_type="flannmatcher") == 100  # FLANN normal is 25%
    assert count_run(90, strictness="strict") == 0
    custom = {"strictness": "custom", "full_at": 5.0}
    assert count_run(92.5, zero_at=10.0, **custom) == 50
    assert count_run(92.5, **custom) == 50  # zero_at defaults to twice full_at
    assert count_run(1, target=0) == 0


def test_count_against_a_number_only_marks_down_a_shortfall():
    number = {"source": "number", "target_value": 30.0, "node_type": "sift"}
    assert [count_run(value, **number) for value in (500, 30, 27, 24, 10)] == [100, 100, 50, 0, 0]


# ---- ratios (Q81, Q82) ----


def test_ratio_presets_and_custom_factors():
    assert [ratio_run(v, 100.0)["pct"] for v in (150, 90, 85, 80)] == [100, 100, 50, 0]
    assert [ratio_run(v, 100.0, strictness="lenient")["pct"] for v in (80, 70, 60)] == [100, 50, 0]
    lower = {"node_type": "brisque", "kind": "lower"}
    assert [ratio_run(v, 100.0, **lower)["pct"] for v in (50, 110, 115, 120)] == [100, 100, 50, 0]
    custom = {"strictness": "custom", "zero_at": 0.7, "full_at": 0.9}
    assert [ratio_run(v, 100.0, **custom)["pct"] for v in (90, 80, 70)] == [100, 50, 0]


def test_ratio_against_a_number_is_full_from_the_number_itself():
    number = {"source": "number", "target_value": 100.0}
    assert [ratio_run(v, 1.0, **number)["pct"] for v in (100, 90, 80)] == [100, 50, 0]


def test_a_reference_of_zero_or_less_uses_differences_and_warns():
    scored = ratio_run(-0.15, 0.0)
    assert (scored["pct"], scored["warning"]) == (50, grading.ZERO_REFERENCE)
    assert ratio_run(0.0, 0.0, node_type="brisque", kind="lower")["pct"] == 100


# ---- choosing nodes ----


def test_the_best_of_several_learner_nodes_counts():
    scored = only(run(
        [criterion("count", "count_pct", "sift")],
        [NodeOutput("sift", metrics={"num_keypoints": value}) for value in (10, 85, 40)],
        reference=kept("sift", {"num_keypoints": 100}),
    ))
    assert (scored["pct"], scored["raw"]) == (50, 85)


def test_the_answers_final_node_is_the_reference():
    answer = graph("clahe", "brisque", "clahe", "brisque", edges=[(0, 1), (2, 3), (1, 2)])
    reference = {"nodes": {
        "n1": {"type": "brisque", "metrics": {"brisque": 50.0}},
        "n3": {"type": "brisque", "metrics": {"brisque": 10.0}},
    }}
    scored = only(run(
        [criterion("lower", "ratio", "brisque")], [NodeOutput("brisque", metrics={"brisque": 50.0})],
        answer=answer, reference=reference,
    ))
    assert scored["pct"] == 0


# ---- totals and bands ----


def test_the_spec_example_is_79_percent_and_8_of_10(storage, monkeypatch):
    monkeypatch.setattr(grading, "_psnr_value", lambda *_: 34.0)  # (34 - 20) / (40 - 20) = 70%
    image = picture(storage, "image.png", gray())
    result = run(
        [criterion("image", "psnr", "clahe", weight=70),
         criterion("count", "count_pct", "bfmatcher", weight=30)],
        [NodeOutput("clahe", image, image), NodeOutput("bfmatcher", metrics={"num_inliers": 95})],
        answer=graph("clahe", "bfmatcher"),
        reference={"nodes": {
            "n0": {"type": "clahe", "files": {"preview": "image.png"}},
            "n1": {"type": "bfmatcher", "metrics": {"num_inliers": 100}},
        }},
    )
    assert [item["pct"] for item in result["criteria"]] == [70, 100]
    assert (result["total_pct"], result["score"], result["max_score"]) == (79, 8, 10)
    assert (result["structure_pct"], result["result_pct"]) == (None, 79)


@pytest.mark.parametrize("value,score", [(85.0, 10), (84.9, 8), (70.0, 8), (50.0, 5), (49.9, 0)])
def test_the_edges_of_the_score_bands(value, score):
    item = criterion("higher", "ratio", "ssim", strictness="custom", zero_at=0.0, full_at=1.0)
    result = run([item], [NodeOutput("ssim", metrics={"ssim": value})], reference=kept("ssim", {"ssim": 100.0}))
    assert (result["total_pct"], result["score"]) == (value, score)


def test_the_instructors_bands_and_max_score():
    item = criterion("count", "count_pct", "sift", source="number", target_value=10.0)
    result = run([item], [NodeOutput("sift", metrics={"num_keypoints": 10})], bands=[[100, 20]], max_score=20)
    assert (result["score"], result["max_score"]) == (20, 20)


# ---- structure (plan 28) ----


def test_structure_is_the_mean_of_node_types_and_edge_type_pairs():
    answer = graph("image-input", "image-input", "sift", "sift", edges=[(0, 2), (1, 3)])
    assert structure_pct(answer, answer) == 100
    assert structure_pct(answer, graph()) == 0
    # 2 of 4 nodes, 1 of 2 edges
    assert structure_pct(answer, graph("image-input", "sift", edges=[(0, 1)])) == 50
    # extra nodes are not free: 4 of 8 nodes, edges all there
    more = graph(*["image-input", "image-input", "sift", "sift"], *["orb"] * 4, edges=[(0, 2), (1, 3)])
    assert structure_pct(answer, more) == 75
    assert structure_pct(graph("sift"), graph("sift")) == 100  # no edges to compare
    assert structure_pct({**answer, "no_answer": True}, answer) == 0


def test_structure_weighs_in_only_when_it_has_weight():
    answer = graph("image-input", "sift", edges=[(0, 1)])
    output = [NodeOutput("sift", metrics={"num_keypoints": 10})]
    for weight, shown in ((0, None), (40, 100.0)):
        result = run(
            [criterion("count", "count_pct", "sift", weight=100 - weight),
             criterion("structure", "structure", None, weight=weight)],
            output, answer=answer, reference=kept("sift", {"num_keypoints": 10}, node_id="n1"),
        )
        assert (result["structure_pct"], result["result_pct"], result["total_pct"]) == (shown, 100, 100)


# ---- percent off the answer, by group (Q164–Q168) ----


@pytest.mark.usefixtures("percent")
@pytest.mark.parametrize("node_type,values,marks", [
    ("sift", (90, 110, 85, 115, 80), [100, 100, 50, 50, 0]),  # base 10/20, more and fewer alike
    ("flannmatcher", (75, 62.5, 50), [100, 50, 0]),  # random 25/50
])
def test_a_count_is_marked_by_how_far_off_it_is(node_type, values, marks):
    assert [count_run(value, node_type=node_type) for value in values] == marks


@pytest.mark.usefixtures("percent")
@pytest.mark.parametrize("node_type,kind,values,marks", [
    ("yolo-train", "higher", (140, 85, 77.5, 70), [100, 100, 50, 0]),  # training 15/30, above is full
    ("ssim", "higher", (101, 90, 85, 80), [100, 100, 50, 0]),  # base 10/20
    ("brisque", "lower", (40, 110, 115, 120), [100, 100, 50, 0]),
])
def test_a_value_is_only_marked_down_on_the_worse_side(node_type, kind, values, marks):
    assert [ratio_run(value, 100.0, node_type=node_type, kind=kind)["pct"] for value in values] == marks


@pytest.mark.usefixtures("percent")
def test_a_mask_is_100_less_its_iou_off(storage):
    picture(storage, "wanted.png", np.full((2, 200), 255, np.uint8))
    marks = []
    for columns in (170, 145, 120):  # 15%, 27.5% and 40% off: mask 15/40
        got = np.zeros((2, 200), np.uint8)
        got[:, :columns] = 255
        marks.append(only(run(
            [criterion("mask", "iou", "otsu")], [NodeOutput("otsu", mask_path=picture(storage, "got.png", got))],
            reference=kept("otsu", files={"mask": "wanted.png"}),
        ))["pct"])
    assert marks == [100, 50, 0]


@pytest.mark.usefixtures("percent")
def test_corners_are_percent_of_the_longer_side():
    reference = kept("affine-align", {"affine_matrix": H[:2], "source_width": 400, "source_height": 600})
    marks = []
    for shift in (6.0, 12.0, 18.0):  # 1%, 2% and 3% of 600: align 1/3
        moved = [[H[0][0], H[0][1], H[0][2] + shift], H[1]]
        marks.append(only(run(
            [criterion("align", "corner_px", "affine-align")],
            [NodeOutput("affine-align", metrics={"affine_matrix": moved})], reference=reference,
        ))["pct"])
    assert marks == pytest.approx([100, 50, 0], abs=1e-4)


@pytest.mark.usefixtures("percent")
def test_the_level_picks_the_pair_and_each_number_of_its_own_replaces_one():
    assert [count_run(85, strictness=level) for level in ("strict", "normal", "lenient")] == [0, 50, 100]
    assert count_run(75, full_pct=0.0, zero_pct=50.0) == 50
    assert count_run(85, full_pct=15.0) == 100  # zero stays the level's 20
    assert count_run(70, zero_pct=50.0) == 50  # full stays the level's 10


@pytest.mark.parametrize("metric,node_type,old,read", [
    ("count_pct", "sift", (None, 5.0), (5, 10)),  # (zero_at, full_at) -> (full, zero) percent
    ("count_pct", "sift", (160.0, 80.0), (80, 100)),
    ("ratio", "ssim", (0.7, 0.9), (10, 30)),
    ("ratio", "brisque", (1.2, 1.1), (10, 20)),
    ("iou", "otsu", (0.5, 0.85), (15, 50)),
    ("corner_px", "homography-align", (30.0, 3.0), (1, 3)),  # pixels cannot be converted: normal
    ("ratio", "ssim", (1.0, 1.5), (10, 20)),  # asks for more than the answer: normal
])
def test_an_older_custom_pair_is_read_as_percent(metric, node_type, old, read):
    item = {**criterion("count", metric, node_type, strictness="custom"), "zero_at": old[0], "full_at": old[1]}
    stored = dict(item)

    assert percent_band(item) == pytest.approx(read)
    form = percent_form(item)
    assert (form["strictness"], form["zero_at"], form["full_at"], item) == ("normal", None, None, stored)


def test_a_target_or_a_number_is_read_as_before():
    item = criterion("count", "count_pct", "sift", source="number", target_value=10.0, strictness="custom",
                     zero_at=40.0, full_at=0.0)
    assert percent_form(item) is item


# ---- the percent system off (Q170, Q171) ----


def test_lenient_flann_is_40_percent_and_the_others_stay():
    flann = {"node_type": "flannmatcher", "strictness": "lenient"}
    assert [count_run(value, **flann) for value in (60, 140, 40, 20)] == [100, 100, 50, 0]
    assert count_run(75, node_type="flannmatcher") == 100  # normal 25 as before
    assert count_run(90, node_type="flannmatcher", strictness="strict") == 0
    assert [count_run(value, strictness="lenient") for value in (80, 70)] == [100, 50]  # bfmatcher: still 20
    assert count_run(60, source="number", target_value=100.0, **flann) == 50  # one-sided: 0 at 80 below


def test_percent_numbers_left_on_a_criterion_change_nothing_while_off():
    assert count_run(85, full_pct=0.0, zero_pct=100.0) == count_run(85) == 50


# ---- which picture went in (Frequency Domain labs) ----


def fed(*nodes, edges=()):
    """nodes: (id, type) or (id, "image-input", asset id); edges: (source, target[, handle])."""
    made = []
    for node in nodes:
        data = {}
        if len(node) == 3:
            url = f"/api/lesson-assets/{node[2]}/file"
            data = {"payload": {"url": url, "path": url}}
        made.append({"id": node[0], "type": node[1], "data": data})
    return {"nodes": made, "edges": [
        {"source": e[0], "target": e[1], **({"targetHandle": e[2]} if len(e) == 3 else {})} for e in edges
    ]}


INPUTS = (("noisy", "image-input", 1), ("clean", "image-input", 2))


def measured(learner_nodes, learner_edges, scored="p", chain="notch-filter"):
    """One PSNR criterion of the answer clean + notch(noisy) -> PSNR, against the learner's graph."""
    answer = fed(*INPUTS, ("f", chain), ("p", "psnr"),
                 edges=[("noisy", "f"), ("clean", "p", "input1"), ("f", "p", "input2")])
    result = grade(
        criteria=[criterion("higher", "ratio", "psnr")], score_bands=None, max_score=None,
        answer_workflow=answer, learner_workflow=fed(*INPUTS, *learner_nodes, edges=learner_edges),
        outputs={scored: NodeOutput("psnr", metrics={"psnr": 40.0})},
        reference=kept("psnr", {"psnr": 40.0}, node_id="p"), open_target=lambda asset_id: None,
    )
    return only(result)["pct"], only(result)["reason"]


def test_the_pictures_must_go_in_as_the_answer_has_them():
    one = [("f", "notch-filter"), ("p", "psnr")]
    right = [("noisy", "f"), ("clean", "p", "input1"), ("f", "p", "input2")]
    wrong = (0, grading.WRONG_SOURCE)
    assert measured(one, right) == (100, None)
    # the handles of PSNR may be swapped
    assert measured(one, [("noisy", "f"), ("f", "p", "input1"), ("clean", "p", "input2")]) == (100, None)
    # a second notch after the first is the same work
    assert measured([*one, ("g", "notch-filter")], [("noisy", "f"), ("f", "g"), ("clean", "p", "input1"), ("g", "p", "input2")]) == (100, None)
    # the clean picture into the filter, or twice into PSNR
    assert measured(one, [("clean", "f"), ("clean", "p", "input1"), ("f", "p", "input2")]) == wrong
    assert measured(one, [("clean", "p", "input1"), ("clean", "p", "input2")]) == wrong
    # the clean picture through two notches is still the clean picture
    assert measured([*one, ("g", "notch-filter")], [("clean", "f"), ("f", "g"), ("clean", "p", "input1"), ("g", "p", "input2")]) == wrong
    # another kind of step before the filter
    assert measured([*one, ("g", "gaussian-convolution")],
                    [("noisy", "g"), ("g", "f"), ("clean", "p", "input1"), ("f", "p", "input2")]) == wrong
    # of two wires into one input the runner takes the first, so does this
    assert measured(one, [*right, ("clean", "f")]) == (100, None)
    assert measured(one, [("clean", "f"), *right]) == wrong
    # an Image Input whose url and path name different files
    mixed = fed(*INPUTS)["nodes"][0]
    mixed["data"]["payload"]["url"] = "/api/lesson-assets/2/file"
    assert grading._files(mixed) == {1, 2}
    # the runner reads result.image before path and url
    hidden = fed(*INPUTS)["nodes"][0]
    hidden["data"]["payload"]["result"] = {"image": "/api/lesson-assets/2/file"}
    assert grading._files(hidden) == {1, 2}


def test_a_lab_without_frequency_nodes_does_not_care_which_picture_went_in():
    swapped = [("clean", "f"), ("clean", "p", "input1"), ("f", "p", "input2")]
    assert measured([("f", "clahe"), ("p", "psnr")], swapped, chain="clahe") == (100, None)
