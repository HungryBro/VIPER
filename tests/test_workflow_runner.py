"""server/workflow_runner.py (todo T7a): running a Lab graph on the server."""
import copy
import json
import os
from pathlib import Path

os.environ["AUTO_CREATE_TABLES"] = "false"

import cv2
import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from server import utils_io
from server import workflow_runner as runner
from server.models import LessonAsset, User
from server.node_catalog import LESSON_NODE_TYPES
from server.routers.lesson_assets import can_read_asset
from test_lesson_assets import env, upload  # noqa: F401  (env is a fixture)
from test_node_catalog import block

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "outputs" / "samples"
TEMPLATES = {
    entry["official_key"]: entry["workflow"]
    for entry in (
        lambda data: data if isinstance(data, list) else data["templates"]
    )(json.loads((ROOT / "server" / "official_templates.json").read_text(encoding="utf-8")))
}
# What T7b adds; the runner must refuse these until then.
T7B_TYPES = {
    "multi-image-input", "yolo-dataset", "yolo-train", "yolo-detect", "yolo-gradcam",
    "detection-evaluation", "classification-evaluation",
}


@pytest.fixture
def lab(env, tmp_path, monkeypatch):  # noqa: F811
    """env plus an OUT of its own, so nothing is written under the project's outputs/."""
    out = os.path.realpath(tmp_path / "outputs")
    monkeypatch.setattr(utils_io, "OUT", out)
    monkeypatch.setattr(utils_io, "PRIVATE_CACHE_DIR", os.path.join(out, "private"))
    return env


def asset(lab, data, name="a.png", hidden=False, lesson=None) -> str:
    response = lab["login"]("a").post(
        f"/api/lessons/{lesson or lab['lesson']}/assets",
        files={"file": (name, data, "application/octet-stream")},
        data={"hidden_from_learners": "true" if hidden else "false"},
    )
    assert response.status_code == 201, response.text
    return response.json()["file_url"]


def sample(name: str) -> bytes:
    return (SAMPLES / name).read_bytes()


def run(lab, workflow, who="learner", timeout_s=120, out_root=None):
    with Session(lab["engine"]) as db:
        owner = db.get(User, lab["users"][who].id)
        return runner.run_graph(
            workflow,
            out_root=out_root or runner.new_run_dir(),
            resolve_input=runner.lesson_input_resolver(db, lab["lesson"], owner),
            timeout_s=timeout_s,
        )


def node(node_id, kind, **payload) -> dict:
    return {"id": node_id, "type": kind, "data": {"payload": payload}}


def image(node_id, url) -> dict:
    return node(node_id, "image-input", url=url, path=url, result={"image": url, "preview": url})


def edge(source, target, handle=None) -> dict:
    return {"source": source, "target": target, **({"targetHandle": handle} if handle else {})}


def graph(nodes, edges=()) -> dict:
    return {"version": 1, "nodes": list(nodes), "edges": list(edges)}


def homography_template(lab) -> dict:
    """The Official Template, its two pictures taken from the lesson's own files."""
    workflow = copy.deepcopy(TEMPLATES["Homography Estimation"])
    urls = {"n1-ref": asset(lab, sample("1.png")), "n2-target": asset(lab, sample("2.png"))}
    for item in workflow["nodes"]:
        if item["id"] in urls:
            item["data"]["payload"] = {"url": urls[item["id"]]}
    return workflow


# ---- same numbers as the T0 spike ----

def test_homography_template_matches_the_t0_numbers(lab):
    out_root = runner.new_run_dir()
    results = run(lab, homography_template(lab), out_root=out_root)

    assert results["n3-sift-ref"].metrics["num_keypoints"] == 500
    assert results["n4-sift-target"].metrics["num_keypoints"] == 89
    flann = results["n5-flann"].metrics
    assert (flann["num_raw_matches"], flann["num_good_matches"], flann["num_inliers"]) == (500, 30, 30)
    homography = results["n6-homo"]
    assert homography.metrics["num_inliers"] == 30
    assert (homography.metrics["width"], homography.metrics["height"]) == (512, 288)
    assert (homography.metrics["source_width"], homography.metrics["source_height"]) == (310, 240)
    assert np.array(homography.metrics["homography_matrix"]).shape == (3, 3)
    for output in results.values():
        for path in (output.image_path, output.preview_path, output.json_path):
            assert path is None or os.path.isfile(path)
    for node_id in ("n3-sift-ref", "n5-flann", "n6-homo"):
        assert results[node_id].image_path.startswith(out_root + os.sep)


def test_orb_bfmatcher_homography_matches_the_t0_numbers(lab):
    workflow = homography_template(lab)
    for item in workflow["nodes"]:
        if item["type"] in ("sift", "flannmatcher"):
            item["type"] = {"sift": "orb", "flannmatcher": "bfmatcher"}[item["type"]]
            item["data"] = {"payload": {"params": {}}}
    results = run(lab, workflow)

    assert results["n5-flann"].metrics["num_good_matches"] == 106
    assert results["n5-flann"].metrics["num_inliers"] == 42
    assert results["n6-homo"].metrics["num_inliers"] == 42


def test_affine_segmentation_and_quality_nodes(lab):
    workflow = homography_template(lab)
    workflow["nodes"] += [
        node("affine", "affine-align", params={"ransac_thresh": "", "refine_iters": ""}),
        node("otsu", "otsu"), node("snake", "snake"), node("brisque", "brisque"),
        node("psnr", "psnr"), node("ssim", "ssim"), node("saved", "save-image"),
    ]
    workflow["edges"] += [
        edge("n5-flann", "affine"), edge("n1-ref", "otsu"), edge("n1-ref", "snake"), edge("n1-ref", "brisque"),
        edge("n1-ref", "psnr", "input1"), edge("n1-ref", "psnr", "input2"),
        edge("n1-ref", "ssim", "input1"), edge("n6-homo", "ssim", "input2"), edge("affine", "saved"),
    ]
    results = run(lab, workflow)

    assert np.array(results["affine"].metrics["affine_matrix"]).shape == (2, 3)
    assert results["otsu"].mask_path.endswith("_binary.png") and os.path.isfile(results["otsu"].mask_path)
    assert results["snake"].mask_path.endswith("_mask.png") and os.path.isfile(results["snake"].mask_path)
    assert results["snake"].image_path.endswith("_overlay.png")
    assert isinstance(results["brisque"].metrics["brisque"], float)
    assert results["psnr"].metrics["psnr"] == float("inf")
    assert 0 < results["ssim"].metrics["ssim"] < 1
    assert "saved" not in results


def test_order_follows_the_edges_not_the_node_types(lab):
    workflow = homography_template(lab)
    workflow["nodes"].append(node("after", "sift"))
    workflow["edges"].append(edge("n6-homo", "after"))
    workflow["nodes"].reverse()

    assert run(lab, workflow)["after"].metrics["num_keypoints"] > 0


def test_a_saved_out_dir_does_not_choose_where_files_go(lab, tmp_path):
    url = asset(lab, sample("1.png"))
    out_root = runner.new_run_dir()
    workflow = graph(
        [image("in", url), node("sift", "sift", params={"out_dir": str(tmp_path / "elsewhere")})],
        [edge("in", "sift")],
    )

    assert run(lab, workflow, out_root=out_root)["sift"].json_path.startswith(out_root + os.sep)
    assert not (tmp_path / "elsewhere").exists()


def test_same_display_name_gives_each_file_its_own_result(lab):
    first, second = asset(lab, sample("1.png"), "same.png"), asset(lab, sample("2.png"), "same.png")
    workflow = graph(
        [image("a", first), image("b", second), node("sa", "sift"), node("sb", "sift")],
        [edge("a", "sa"), edge("b", "sb")],
    )
    results = run(lab, workflow)

    assert results["sa"].metrics["num_keypoints"] != results["sb"].metrics["num_keypoints"]
    assert results["sa"].json_path != results["sb"].json_path
    assert run(lab, workflow)["sa"].json_path != results["sa"].json_path  # a run never reuses another's files


@pytest.mark.parametrize("where", ["outside", "used"])
def test_out_root_must_be_a_fresh_folder_under_private(lab, tmp_path, where):
    out_root = str(tmp_path / "public") if where == "outside" else runner.new_run_dir()
    if where == "used":
        os.makedirs(os.path.join(out_root, "features"))

    with pytest.raises(ValueError, match="out_root"):
        run(lab, graph([]), out_root=out_root)


# ---- errors ----

def test_cycle_is_an_error_naming_the_nodes(lab):
    workflow = graph([node("a", "otsu"), node("b", "sift")], [edge("a", "b"), edge("b", "a")])

    with pytest.raises(runner.WorkflowError, match="วงวน.*otsu") as raised:
        run(lab, workflow)
    assert "(b)" in str(raised.value)


def test_a_failing_node_is_named_and_server_paths_are_left_out(lab):
    pdf = asset(lab, b"%PDF-1.7\n%test\n", "x.pdf")
    workflow = graph([{"id": "in", "type": "image-input", "data": {"label": "ภาพต้นฉบับ", "payload": {"url": pdf}}}])

    with pytest.raises(runner.WorkflowError, match=r"โหนด ภาพต้นฉบับ \(in\): อ่านไฟล์ภาพไม่ได้") as raised:
        run(lab, workflow)
    assert utils_io.OUT not in str(raised.value)
    assert runner._without_server_paths(f"Cannot read image: {utils_io.PRIVATE_CACHE_DIR}/x/y.png") == (
        "Cannot read image: x/y.png"
    )


@pytest.mark.parametrize(
    "kind, source, message",
    [
        ("sift", "otsu", "input ต้องเป็นภาพ"),
        ("homography-align", "otsu", "BFMatcher หรือ FLANN"),
        ("flannmatcher", "otsu", "file1 และ file2"),
        ("psnr", "otsu", "input1 และ input2"),
    ],
)
def test_wrong_inputs_are_refused(lab, kind, source, message):
    url = asset(lab, sample("1.png"))
    workflow = graph([image("in", url), node("up", source), node("down", kind)], [edge("in", "up"), edge("up", "down")])

    with pytest.raises(runner.WorkflowError, match=rf"{kind} \(down\).*{message}"):
        run(lab, workflow)


def test_matcher_refuses_mixed_features_and_psnr_refuses_a_mask(lab):
    url = asset(lab, sample("1.png"))
    mixed = graph(
        [image("in", url), node("s", "sift"), node("o", "orb"), node("m", "bfmatcher")],
        [edge("in", "s"), edge("in", "o"), edge("s", "m", "file1"), edge("o", "m", "file2")],
    )
    with pytest.raises(runner.WorkflowError, match="feature ชนิดเดียวกัน"):
        run(lab, mixed)
    masked = graph(
        [image("in", url), node("t", "otsu"), node("p", "psnr")],
        [edge("in", "t"), edge("in", "p", "input1"), edge("t", "p", "input2")],
    )
    with pytest.raises(runner.WorkflowError, match="input ต้องเป็นภาพ"):
        run(lab, masked)


@pytest.mark.parametrize("kind", sorted(T7B_TYPES | {"clahe"}))
def test_unsupported_types_are_an_error_not_skipped(lab, kind):
    with pytest.raises(runner.WorkflowError, match=rf"\(n1\): ตัวรันบน server ยังไม่รองรับชนิด {kind}"):
        run(lab, graph([node("n1", kind)]))


def test_surf_says_why(lab):
    url = asset(lab, sample("1.png"))

    with pytest.raises(runner.WorkflowError, match=r"surf \(s\): SURF ใช้บน server นี้ไม่ได้"):
        run(lab, graph([image("in", url), node("s", "surf")], [edge("in", "s")]))


def test_running_out_of_time_stops_between_nodes(lab):
    with pytest.raises(runner.WorkflowTimeout, match="เกินเวลา"):
        run(lab, homography_template(lab), timeout_s=0.001)


# ---- nothing leaks ----

def materialized(lab, url) -> str:
    with Session(lab["engine"]) as db:
        key = db.get(LessonAsset, int(url.split("/")[-2])).storage_key
    return os.path.join(utils_io.PRIVATE_CACHE_DIR, key)


@pytest.mark.parametrize("case", ["hidden", "other-lesson", "static", "disk-path", "storage-path", "deleted", "huge-id"])
def test_a_learner_cannot_read_what_is_not_theirs(lab, case):
    secret = None
    if case == "hidden":
        secret = reference = asset(lab, sample("1.png"), hidden=True)
    elif case == "other-lesson":
        other = lab["login"]("a").post(f"/api/courses/{lab['course']}/lessons").json()["id"]
        lab["login"]("a").patch(f"/api/lessons/{other}", json={"content_md": "content"})
        secret = reference = asset(lab, sample("1.png"), lesson=other)
        with Session(lab["engine"]) as db:  # the learner may open it, just not in this lesson's Lab
            learner = db.get(User, lab["users"]["learner"].id)
            assert can_read_asset(db, db.get(LessonAsset, int(reference.split("/")[-2])), learner)
    elif case == "static":
        reference = "/static/samples/1.png"
    elif case == "disk-path":
        reference = str(SAMPLES / "1.png")
    elif case == "storage-path":
        secret = asset(lab, sample("1.png"), hidden=True)
        reference = materialized(lab, secret)
    elif case == "deleted":
        secret = reference = asset(lab, sample("1.png"))
        assert lab["login"]("a").delete(f"/api/lesson-assets/{reference.split('/')[-2]}").status_code == 204
    else:
        reference = f"/api/lesson-assets/{10 ** 30}/file"

    with pytest.raises(runner.WorkflowError, match=runner.INPUT_REFUSED):
        run(lab, graph([image("in", reference)]))
    assert not os.path.exists(os.path.join(utils_io.PRIVATE_CACHE_DIR, "lesson_assets"))
    assert secret is None or not os.path.exists(materialized(lab, secret))


def test_a_hidden_file_cannot_come_in_through_the_preview(lab):
    """PSNR reads the preview: an allowed image with the target as its preview would score 100%."""
    allowed, target = asset(lab, sample("2.png")), asset(lab, sample("1.png"), hidden=True)
    workflow = graph([node("in", "image-input", result={"image": allowed, "preview": target})])

    with pytest.raises(runner.WorkflowError, match=runner.INPUT_REFUSED):
        run(lab, workflow)
    assert not os.path.exists(materialized(lab, target))


def test_the_instructor_may_use_a_hidden_file(lab):
    url = asset(lab, sample("1.png"), hidden=True)

    assert run(lab, graph([image("in", url)]), who="a")["in"].metrics == {"width": 512, "height": 288}
    with Session(lab["engine"]) as db:
        assert db.scalar(select(LessonAsset.hidden_from_learners)) is True


# ---- rules copied from the web ----

def test_flann_settings_are_converted_like_the_web():
    convert = runner.flann_request_fields
    assert convert({"index_params": "AUTO", "search_params": "AUTO", "lowe_ratio": 0.4}) == {
        "lowe_ratio": 0.4, "index_mode": "AUTO",
    }
    assert convert({"index_params": {"algorithm": "kdtree", "trees": 7}, "search_params": {"checks": 9}}) == {
        "index_mode": "KD_TREE", "kd_trees": 7, "search_checks": 9,
    }
    assert convert({"index_params": {"algorithm": "lsh", "table_number": 1, "key_size": 2, "multi_probe_level": 0}}) == {
        "index_mode": "LSH", "lsh_table_number": 1, "lsh_key_size": 2, "lsh_multi_probe_level": 0,
    }


def test_affine_settings_get_the_web_defaults():
    convert = runner.affine_request_fields
    assert convert({}) == {"ransac_thresh": 3.0, "confidence": 0.99, "refine_iters": 10}
    assert convert({"ransac_thresh": "", "confidence": 0, "refine_iters": ""}) == {
        "ransac_thresh": 3.0, "confidence": 0.99, "refine_iters": 0,
    }
    assert convert({"ransac_thresh": "2.5", "confidence": 0.9, "refine_iters": 4}) == {
        "ransac_thresh": 2.5, "confidence": 0.9, "refine_iters": 4,
    }


def test_every_enabled_node_type_is_accounted_for():
    assert runner.SUPPORTED_TYPES | runner.SKIPPED_TYPES | T7B_TYPES == set(LESSON_NODE_TYPES)
    assert not (runner.SUPPORTED_TYPES | runner.SKIPPED_TYPES) & T7B_TYPES


def test_no_image_types_match_the_web_catalog():
    import re

    outputs = dict(re.findall(r"\{\s*type: '([^']+)'[^{}]*?output: '([^']+)'", block("NODE_CATALOG")))
    assert runner.NO_IMAGE_TYPES == {t for t in LESSON_NODE_TYPES if outputs[t] != "image"}
