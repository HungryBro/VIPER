"""server/workflow_runner.py (todo T7a): running a Lab graph on the server."""
import copy
import json
import os
import shutil
from pathlib import Path

os.environ["AUTO_CREATE_TABLES"] = "false"

import cv2
import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from server import utils_io
from server import workflow_runner as runner
from server.algos.detection import yolo_adapter
from server.models import LessonAsset, TrainingJob, User
from server.node_catalog import LESSON_NODE_TYPES
from server.routers.lesson_assets import can_read_asset
from test_lesson_assets import env, make_zip, upload  # noqa: F401  (env is a fixture)
from test_node_catalog import block

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "outputs" / "samples"
TEMPLATES = {
    entry["official_key"]: entry["workflow"]
    for entry in (
        lambda data: data if isinstance(data, list) else data["templates"]
    )(json.loads((ROOT / "server" / "official_templates.json").read_text(encoding="utf-8")))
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
            resolve_model=runner.training_job_resolver(db, lab["lesson"], owner),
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


@pytest.mark.parametrize("kind", ["clahe", "deeplab", "unet", "nothing-like-this"])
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
    assert runner.SUPPORTED_TYPES | runner.SKIPPED_TYPES == set(LESSON_NODE_TYPES)
    assert not runner.SUPPORTED_TYPES & runner.SKIPPED_TYPES


def test_no_image_types_match_the_web_catalog():
    import re

    outputs = dict(re.findall(r"\{\s*type: '([^']+)'[^{}]*?output: '([^']+)'", block("NODE_CATALOG")))
    assert runner.NO_IMAGE_TYPES == {t for t in LESSON_NODE_TYPES if outputs[t] != "image"}


# ---- YOLO, evaluation and datasets (T7b); nothing here trains ----

SHAPES = SAMPLES / "shapes-yolo"
BUNDLED = ROOT / "models" / "shapes-best.pt"


def shapes_template(key: str) -> dict:
    return copy.deepcopy(TEMPLATES[key])


def xai_template(lab) -> dict:
    workflow = shapes_template("Shapes — Detection & XAI")
    url = asset(lab, (SHAPES / "multi_003.jpg").read_bytes(), "multi_003.jpg")
    workflow["nodes"][0]["data"]["payload"] = {"url": url}
    return workflow


def test_detect_and_gradcam_match_the_t0_numbers(lab):
    results = run(lab, xai_template(lab))

    detected = results["shapes-xai-detect"]
    assert detected.metrics["detection_count"] == 3
    assert sorted(box["class_name"] for box in detected.metrics["boxes"]) == ["circle", "square", "triangle"]
    assert max(box["confidence"] for box in detected.metrics["boxes"]) == pytest.approx(0.990598, abs=1e-5)
    assert all(len(box["box_xyxy"]) == 4 and "class_id" in box for box in detected.metrics["boxes"])
    assert detected.model_path == str(BUNDLED.resolve())
    cam = results["shapes-xai-gradcam"]
    assert cam.metrics["detection_count"] == 3
    assert cam.metrics["heatmap_compactness"] == pytest.approx(0.984115, abs=1e-3)
    assert os.path.isfile(cam.image_path) and os.path.isfile(detected.image_path)


def training_run(name="run1", csv_text="epoch, metrics/mAP50(B), metrics/mAP50-95(B)\n1,0.5,0.25\n2,0.75,0.5\n"):
    """A finished training run on disk, as yolo_adapter.train leaves it (bundled weights copied)."""
    run_dir = Path(utils_io.OUT) / "detection" / "train" / name
    (run_dir / "weights").mkdir(parents=True)
    shutil.copy(BUNDLED, run_dir / "weights" / "best.pt")
    if csv_text is not None:
        (run_dir / "results.csv").write_text(csv_text, encoding="utf-8")
    return {"run_dir": str(run_dir), "best_model_path": str(run_dir / "weights" / "best.pt")}


def add_job(lab, job_id="job-1", who="learner", lesson=None, status="success", result=None) -> None:
    with Session(lab["engine"]) as db:
        db.add(TrainingJob(
            job_id=job_id, user_id=lab["users"][who].id, lesson_id=lesson or lab["lesson"], status=status,
            result=result if result is not None else training_run(job_id),
        ))
        db.commit()


def train_node(job_id="job-1", **payload) -> dict:
    return node("train", "yolo-train", training_progress={"job_id": job_id}, **payload)


def e2e_template(lab) -> dict:
    """The end-to-end Template with its pictures taken from the lesson's own files."""
    workflow = shapes_template("Shapes — End-to-End Training & Evaluation")
    urls = {name: asset(lab, (SHAPES / name).read_bytes(), name) for name in sorted(
        path.name for path in SHAPES.glob("*.jpg")
    )}
    by_old = {f"/static/samples/shapes-yolo/{name}": url for name, url in urls.items()}
    for item in workflow["nodes"]:
        payload = item["data"]["payload"]
        if item["type"] == "multi-image-input":
            for picture in payload["dataset_images"]:
                picture["path"] = picture["url"] = by_old[picture["path"]]
        elif item["type"] == "yolo-dataset":
            payload["annotations_by_image"] = {
                by_old[key]: value for key, value in payload["annotations_by_image"].items()
            }
        elif item["type"] == "image-input":
            item["data"]["payload"] = {"url": by_old[payload["url"]]}
        elif item["type"] == "yolo-train":
            payload["training_progress"] = {"job_id": "job-1"}
            payload["best_model_path"] = "/etc/passwd"  # never believed
        elif item["type"] == "yolo-detect":
            payload["params"]["class_ids"] = ""
    return workflow


def test_the_end_to_end_template_uses_the_trained_model_from_the_database(lab):
    add_job(lab)
    out_root = runner.new_run_dir()
    results = run(lab, e2e_template(lab), out_root=out_root)

    trained = results["shapes-e2e-train"]
    assert trained.metrics == {"map": 0.5}
    assert trained.model_path.endswith(os.path.join("job-1", "weights", "best.pt"))
    dataset = results["shapes-e2e-dataset"]
    assert dataset.dataset_yaml.startswith(out_root + os.sep)
    assert dataset.metrics["train_image_count"] + dataset.metrics["val_image_count"] == dataset.metrics["image_count"]
    for node_id in ("shapes-e2e-detect", "shapes-e2e-gradcam", "shapes-e2e-evaluation",
                    "shapes-e2e-classification-evaluation"):
        assert results[node_id].model_path == trained.model_path
        assert results[node_id].json_path.startswith(out_root + os.sep)
    assert results["shapes-e2e-detect"].metrics["detection_count"] == 3
    assert results["shapes-e2e-evaluation"].metrics["detection_rate"] > 0.5
    assert results["shapes-e2e-classification-evaluation"].metrics["accuracy"] > 0.5


@pytest.mark.parametrize(
    "job",
    ["someone-else", "other-lesson", "fault", "running", "canceled", "missing", "no-job-id", "outside", "no-resolver"],
)
def test_a_training_job_that_is_not_the_owners_finished_one_is_refused(lab, tmp_path, job):
    workflow = graph([train_node("job-1", best_model_path=str(BUNDLED), model_path="models/yolo11n.pt")])
    if job == "someone-else":
        add_job(lab, who="a")
    elif job == "other-lesson":
        add_job(lab, lesson=lab["login"]("a").post(f"/api/courses/{lab['course']}/lessons").json()["id"])
    elif job in ("fault", "running", "canceled"):
        add_job(lab, status=job)
    elif job == "outside":  # even the database may not point outside the training folder
        add_job(lab, result={"best_model_path": str(BUNDLED)})
    elif job == "no-job-id":
        add_job(lab)
        workflow = graph([node("train", "yolo-train", best_model_path=str(BUNDLED))])
    elif job == "no-resolver":
        add_job(lab)

    with pytest.raises(runner.WorkflowError, match=runner.NO_MODEL):
        if job == "no-resolver":
            runner.run_graph(workflow, out_root=runner.new_run_dir(), resolve_input=lambda url: url, timeout_s=60)
        else:
            run(lab, workflow)


def test_the_caller_may_supply_the_model_of_a_train_node(lab, tmp_path):
    """T8 trains the answer itself: it gets the node and the dataset built in this run."""
    seen = []

    def resolve_model(item, dataset_yaml):
        seen.append((item["id"], dataset_yaml))
        return str(BUNDLED), {"map": 1.0}

    results = runner.run_graph(
        graph([train_node()]), out_root=runner.new_run_dir(), resolve_input=lambda url: url,
        resolve_model=resolve_model, timeout_s=60,
    )

    assert seen == [("train", None)]
    assert results["train"].model_path == str(BUNDLED)


@pytest.mark.parametrize(
    "csv_text, expected",
    [
        ("epoch,metrics/mAP50(B)\n1,0.25\n2,0.75\n", {"map": 0.75}),
        ("   epoch,   metrics/mAP50-95(B)\n 1,  0.125\n", {"map": 0.125}),
        (None, {}),
        ("", {}),
        ("epoch,loss\n1,2\n", {}),
        ("epoch,metrics/mAP50(B)\n1,not-a-number\n", {}),
        ("epoch,metrics/mAP50(B)\n1,nan\n", {}),
        ("epoch,metrics/mAP50(B)\n1\n", {}),
    ],
)
def test_training_map_comes_from_results_csv_and_never_fails(lab, csv_text, expected):
    assert runner._training_map(training_run(csv_text=csv_text)["run_dir"]) == expected


def test_training_map_reads_only_inside_the_training_folder(lab, tmp_path):
    (tmp_path / "results.csv").write_text("metrics/mAP50(B)\n0.9\n", encoding="utf-8")

    assert runner._training_map(str(tmp_path)) == {}
    linked = Path(training_run(csv_text=None)["run_dir"])
    os.symlink(tmp_path / "results.csv", linked / "results.csv")
    assert runner._training_map(str(linked)) == {}


def model_asset(lab, hidden=False) -> str:
    """A model file as T8 will keep one from the answer run: only the server can store a .pt."""
    key = utils_io.store_bytes(f"lesson_assets/{lab['lesson']}", BUNDLED.read_bytes(), ".pt")
    with Session(lab["engine"]) as db:
        row = LessonAsset(
            lesson_id=lab["lesson"], kind="model", name="best.pt", storage_key=key, size=BUNDLED.stat().st_size,
            content_type="application/octet-stream", hidden_from_learners=hidden,
        )
        db.add(row)
        db.commit()
        return f"/api/lesson-assets/{row.id}/file"


def detect_graph(url, params=None, **payload) -> dict:
    return graph(
        [image("in", url), node("det", "yolo-detect", params=params or {}, **payload)], [edge("in", "det")]
    )


def test_a_lessons_model_file_may_be_used_and_the_http_rule_stays(lab):
    url = asset(lab, (SHAPES / "multi_003.jpg").read_bytes())
    model = model_asset(lab)
    results = run(lab, detect_graph(url, {"model_path": model}))

    assert results["det"].metrics["detection_count"] == 3
    assert results["det"].model_path.startswith(utils_io.PRIVATE_CACHE_DIR)
    with pytest.raises(ValueError, match="must be under models/"):  # outside the run, as an HTTP request is
        yolo_adapter._resolve_model(results["det"].model_path)


def test_a_chained_detect_uses_the_model_of_its_parent(lab):
    url = asset(lab, (SHAPES / "multi_003.jpg").read_bytes())
    workflow = detect_graph(url, {"model_path": "models/shapes-best.pt"})
    workflow["nodes"].append(node("next", "yolo-detect", params={"model_path": "models/yolo11n.pt"}))
    workflow["edges"].append(edge("det", "next"))

    assert run(lab, workflow)["next"].model_path == str(BUNDLED.resolve())


@pytest.mark.parametrize(
    "case", ["training-run", "absolute", "traversal", "alias", "hidden-model", "image-asset", "static", "parent-payload"]
)
def test_other_model_paths_from_a_payload_are_refused(lab, tmp_path, case):
    url = asset(lab, (SHAPES / "multi_003.jpg").read_bytes())
    outside = tmp_path / "evil.pt"
    outside.write_bytes(BUNDLED.read_bytes())
    values = {
        "training-run": lambda: training_run()["best_model_path"],  # someone's run: only through a job
        "absolute": lambda: str(outside),
        "traversal": lambda: "models/../" + os.path.relpath(outside, ROOT),
        "alias": lambda: "yolov8x.pt",  # Ultralytics would download it
        "hidden-model": lambda: model_asset(lab, hidden=True),
        "image-asset": lambda: url,
        "static": lambda: "/static/detection/train/run1/weights/best.pt",
        "parent-payload": lambda: str(outside),
    }
    value = values[case]()
    workflow = detect_graph(url, {} if case == "parent-payload" else {"model_path": value})
    if case == "parent-payload":
        workflow["nodes"][0]["data"]["payload"]["best_model_path"] = value

    with pytest.raises(runner.WorkflowError, match=f"{runner.MODEL_REFUSED}|{runner.INPUT_REFUSED}"):
        run(lab, workflow)


@pytest.mark.parametrize("case", ["hidden", "static", "path-before-url"])
def test_every_dataset_picture_goes_through_the_resolver(lab, case):
    allowed = asset(lab, sample("1.png"))
    secret = asset(lab, sample("2.png"), hidden=True)
    bad = {
        "hidden": {"path": secret, "url": secret},
        "static": {"path": "/static/samples/2.png"},
        "path-before-url": {"path": str(SAMPLES / "2.png"), "url": allowed},
    }[case]
    workflow = graph([node("in", "multi-image-input", dataset_images=[{"path": allowed}, bad])])

    with pytest.raises(runner.WorkflowError, match=runner.INPUT_REFUSED):
        run(lab, workflow)
    assert not os.path.exists(materialized(lab, secret))


@pytest.mark.parametrize("kind", ["image-input", "multi-image-input"])
def test_a_dataset_zip_is_not_a_picture(lab, kind):
    url = asset(lab, make_zip({"images/a.png": sample("1.png")}), "set.zip")
    payload = {"url": url} if kind == "image-input" else {"dataset_images": [{"path": url}]}

    with pytest.raises(runner.WorkflowError, match=runner.INPUT_REFUSED):
        run(lab, graph([node("in", kind, **payload)]), who="a")
    assert not os.path.exists(materialized(lab, url))


def test_classification_evaluation_from_a_file(lab):
    workflow = graph([node(
        "ev", "classification-evaluation", evaluation_input_mode="file",
        evaluation_input={"y_true": [0, 1, 1, 0], "y_pred": [0, 1, 0, 0]},
    )])

    assert run(lab, workflow)["ev"].metrics["accuracy"] == 0.75


def test_a_test_picture_outside_the_dataset_gets_no_one_elses_labels(lab):
    first, other = asset(lab, sample("1.png")), asset(lab, sample("2.png"))

    assert runner._labels_of({first: ["box"]}, f"http://host{first}") == ["box"]
    assert runner._labels_of({first: ["box"]}, other) is None


def test_yolo_settings_are_converted_like_the_web():
    assert runner.detection_params({"confidence": "", "iou": 0.5, "image_size": "", "device": "cuda:9"}) == {
        "confidence": 0, "iou": 0.5, "image_size": 0,
    }
    assert runner.csv_numbers("") is None and runner.csv_numbers(None) is None
    assert runner.csv_numbers("2, 0,x") == [2, 0]
    assert runner.csv_numbers("1,,2") == [1, 0, 2]
    assert runner.csv_numbers([1, "3"]) == [1, 3]


# ---- a tolerant run: a learner's work (Q177) ----

def tolerant(lab, workflow, timeout_s=120) -> tuple[dict, dict]:
    failures: dict = {}
    with Session(lab["engine"]) as db:
        results = runner.run_graph(
            workflow,
            out_root=runner.new_run_dir(),
            resolve_input=runner.lesson_input_resolver(db, lab["lesson"], db.get(User, lab["users"]["learner"].id)),
            timeout_s=timeout_s,
            failures=failures,
        )
    return results, failures


def test_a_tolerant_run_skips_what_needs_a_failed_node_and_runs_the_rest(lab):
    url = asset(lab, sample("1.png"))
    workflow = graph(
        [image("img", url), node("loose", "sift"), node("fed", "sift"), node("match", "bfmatcher"),
         node("align", "homography-align"), node("bin", "otsu")],
        [edge("img", "fed"), edge("loose", "match", "file1"), edge("fed", "match", "file2"),
         edge("match", "align"), edge("img", "bin")],
    )

    results, failures = tolerant(lab, workflow)

    assert set(results) == {"img", "fed", "bin"}
    assert failures["loose"] == runner.NodeFailure("sift (loose)", "ยังไม่ได้ต่อ input", True, unconnected=True, kind="SIFT")
    # skipped, not run and failed on their own: they carry the cause they lost, and are connected (Q184)
    lost = runner.NodeFailure("sift (loose)", "ยังไม่ได้ต่อ input", True, kind="SIFT")
    assert failures["match"] == lost and failures["align"] == lost
    with pytest.raises(runner.WorkflowError, match="ยังไม่ได้ต่อ input"):
        run(lab, workflow)


def test_a_tolerant_run_still_stops_for_time_and_for_a_workflow_it_cannot_run(lab):
    loop = graph([node("a", "sift"), node("b", "sift")], [edge("a", "b"), edge("b", "a")])
    with pytest.raises(runner.WorkflowTimeout):
        tolerant(lab, graph([node("loose", "sift")]), timeout_s=-1)
    for workflow in (loop, graph([node("x", "unknown-kind")])):
        with pytest.raises(runner.WorkflowError):
            tolerant(lab, workflow)


def test_a_failed_dataset_does_not_lose_the_learners_trained_model(lab):
    add_job(lab)
    failures: dict = {}
    with Session(lab["engine"]) as db:
        results = runner.run_graph(
            graph([node("data", "yolo-dataset"), train_node()], [edge("data", "train")]),
            out_root=runner.new_run_dir(),
            resolve_input=lambda value: value,
            resolve_model=runner.training_job_resolver(db, lab["lesson"], db.get(User, lab["users"]["learner"].id)),
            timeout_s=60,
            failures=failures,
        )

    assert set(failures) == {"data"} and results["train"].model_path


@pytest.mark.parametrize(("kind", "handles", "reason"), [
    ("bfmatcher", ["file1"], "ต้องต่อ input ให้ครบทั้ง file1 และ file2"),
    ("flannmatcher", ["file2"], "ต้องต่อ input ให้ครบทั้ง file1 และ file2"),
    ("psnr", ["input1", "input1"], "ต้องต่อ input ให้ครบทั้ง input1 และ input2"),
    ("otsu", [], "ยังไม่ได้ต่อ input"),
    ("detection-evaluation", [], "ยังไม่ได้ต่อ input"),
    ("classification-evaluation", [], "ยังไม่ได้ต่อ input"),
])
def test_a_node_not_fully_connected_is_not_run(kind, handles, reason):
    item = node("n", kind)
    edges = [{"source": "s", "target": "n", "targetHandle": handle} for handle in handles]
    assert runner.unconnected_reason(item, edges) == reason


@pytest.mark.parametrize("item", [
    node("n", "image-input"), node("n", "multi-image-input"), node("n", "yolo-train"),
    node("n", "save-image"), node("n", "save-json"),
    node("n", "classification-evaluation", evaluation_input_mode="file"),
], ids=lambda item: item["type"] + ("-file" if item["data"]["payload"] else ""))
def test_nodes_that_need_no_edge_are_connected(item):
    assert runner.unconnected_reason(item, []) is None


def test_a_matcher_on_both_handles_and_a_detector_on_one_edge_are_connected():
    both = [edge("a", "n", "file1"), edge("b", "n", "file2")]
    assert runner.unconnected_reason(node("n", "flannmatcher"), both) is None
    assert runner.unconnected_reason(node("n", "yolo-detect"), [edge("train", "n")]) is None


# ---- Q202–Q216: the Model Input node ----

class _Evil:
    """A pickle that would create `marker` when unpickled in full."""

    def __init__(self, marker):
        self.marker = marker

    def __reduce__(self):
        return os.makedirs, (self.marker,)


@pytest.fixture
def uploads(lab, tmp_path, monkeypatch):
    folder = os.path.realpath(tmp_path / "outputs" / "uploads")
    os.makedirs(folder)
    monkeypatch.setattr(utils_io, "UPLOAD_DIR", folder)
    return folder


def uploaded(folder, data: bytes, name="0" * 32 + ".pt") -> str:
    Path(folder, name).write_bytes(data)
    return f"/static/uploads/{name}"


def evil_model(path: Path) -> bytes:
    import torch

    marker = path.parent / "pwned"
    torch.save({"model": _Evil(str(marker))}, path)
    return path.read_bytes()


def model_input_graph(url, model, consumer="yolo-detect") -> dict:
    return graph(
        [image("in", url), node("model", "model-input", model_path=model), node("det", consumer, params={})],
        [edge("in", "det"), edge("model", "det")],
    )


@pytest.mark.parametrize("source", ["bundled", "upload", "lesson-file"])
def test_a_model_input_feeds_detect_and_gradcam(lab, uploads, source):
    url = asset(lab, (SHAPES / "multi_003.jpg").read_bytes())
    model = {
        "bundled": lambda: "models/shapes-best.pt",
        "upload": lambda: uploaded(uploads, BUNDLED.read_bytes()),
        "lesson-file": lambda: model_asset(lab),
    }[source]()
    workflow = model_input_graph(url, model)
    workflow["nodes"].append(node("cam", "yolo-gradcam", params={}))
    workflow["edges"] += [edge("in", "cam"), edge("model", "cam")]

    results = run(lab, workflow)

    assert results["det"].metrics["detection_count"] == 3
    assert results["cam"].metrics["detection_count"] == 3
    assert results["det"].model_path == results["model"].model_path


def test_a_model_input_feeds_detection_evaluation(lab):  # Q205
    workflow = e2e_template(lab)
    train = next(item for item in workflow["nodes"] if item["type"] == "yolo-train")
    train["type"] = "model-input"
    train["data"]["payload"] = {"model_path": "models/shapes-best.pt"}

    results = run(lab, workflow)

    evaluated = [results[item["id"]] for item in workflow["nodes"] if item["type"].endswith("-evaluation")]
    assert evaluated and all(output.model_path == str(BUNDLED.resolve()) for output in evaluated)


@pytest.mark.parametrize(
    "case",
    ["pickle-code", "not-hex", "pth", "missing", "traversal", "training-run", "alias", "hidden-model",
     "other-lesson", "empty"],
)
def test_a_model_input_takes_only_safe_models_the_owner_may_use(lab, uploads, tmp_path, case):  # Q216
    url = asset(lab, (SHAPES / "multi_003.jpg").read_bytes())

    def other_lesson():
        other = lab["login"]("a").post(f"/api/courses/{lab['course']}/lessons").json()["id"]
        lab["login"]("a").patch(f"/api/lessons/{other}", json={"content_md": "content"})
        key = utils_io.store_bytes(f"lesson_assets/{other}", BUNDLED.read_bytes(), ".pt")
        with Session(lab["engine"]) as db:
            row = LessonAsset(lesson_id=other, kind="model", name="best.pt", storage_key=key,
                              size=1, content_type="application/octet-stream")
            db.add(row)
            db.commit()
            return f"/api/lesson-assets/{row.id}/file"

    value = {
        "pickle-code": lambda: uploaded(uploads, evil_model(tmp_path / "evil.pt")),
        "not-hex": lambda: uploaded(uploads, BUNDLED.read_bytes(), "best.pt"),
        "pth": lambda: uploaded(uploads, BUNDLED.read_bytes(), "0" * 32 + ".pth"),
        "missing": lambda: "/static/uploads/" + "1" * 32 + ".pt",
        "traversal": lambda: "/static/uploads/../detection/train/run1/weights/best.pt",
        "training-run": lambda: training_run()["best_model_path"],
        "alias": lambda: "yolov8x.pt",
        "hidden-model": lambda: model_asset(lab, hidden=True),
        "other-lesson": other_lesson,
        "empty": lambda: "",
    }[case]()

    with pytest.raises(
        runner.WorkflowError, match=f"{runner.MODEL_REFUSED}|{runner.INPUT_REFUSED}|{yolo_adapter.MODEL_UNSAFE}"
    ):
        run(lab, model_input_graph(url, value))
    assert not (tmp_path / "pwned").exists()


def test_an_uploaded_model_is_opened_safely_by_the_http_routes_too(uploads, tmp_path):  # Q211/Q212
    good = uploaded(uploads, BUNDLED.read_bytes())
    bad = uploaded(uploads, evil_model(tmp_path / "evil.pt"), "f" * 32 + ".pt")

    assert yolo_adapter._resolve_model(good) == os.path.join(uploads, "0" * 32 + ".pt")
    with pytest.raises(ValueError, match=yolo_adapter.MODEL_UNSAFE):
        yolo_adapter._resolve_model(bad)
    assert not (tmp_path / "pwned").exists()
