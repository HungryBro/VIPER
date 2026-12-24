"""Run a whole Lab workflow on the server (todo T7a), for the answer run (T8) and grading (T9).

Calls the algorithm adapters, not the router handlers: nothing is written to the results
table, and every output lands under the caller's own out_root. The rules the web runners
keep in TypeScript (my-react-flow-app/src/lib/runners/) are repeated here.

The only files a workflow may read are the ones resolve_input returns; build it with
lesson_input_resolver so the check is made for the person the workflow belongs to.
Nothing is trained here: a YOLO Train node takes its model from resolve_model
(training_job_resolver reads the owner's finished job).
"""
import csv
import errno
import json
import math
import os
import time
import uuid
from dataclasses import dataclass, field, replace
from graphlib import CycleError, TopologicalSorter
from typing import Callable, Optional

import cv2
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import utils_io
from .algos.Classification import otsu_adapter, snake_adapter
from .algos.detection import dataset_builder, yolo_adapter
from .algos.evaluation import detection_evaluator, evaluate_classification, yolo_classification_evaluator
from .algos.feature import orb_adapter, sift_adapter
from .algos.frequency import (
    combine_adapter, convolution_adapter, filter_adapter, notch_adapter, spectrum_adapter,
)
from .algos.ObjectAlignment import AffineTransformEstimation, homography_alignment_adapter
from .algos.quality import brisque_adapter, psnr_adapter, ssim_adapter
from .models import LessonAsset, TrainingJob, User
from .node_catalog import MAY_RUN_UNCONNECTED, NODE_LABELS, REQUIRED_HANDLES
from .routers import alignment, classification, detection, evaluation, frequency, matching, quality
from .routers.lesson_assets import _asset_id_in, can_read_asset

# The web fills a node's missing settings from this file before it runs (FlowCanvas.tsx).
with open(
    os.path.join(utils_io.PROJECT_ROOT, "my-react-flow-app", "src", "lib", "nodeDefaults.json"), encoding="utf-8"
) as _handle:
    NODE_DEFAULTS: dict = json.load(_handle)

INPUT_REFUSED = "ใช้ไฟล์นี้ไม่ได้"
SURF_UNAVAILABLE = "SURF ใช้บน server นี้ไม่ได้ ให้ใช้ SIFT หรือ ORB แทน"
# FLANN builds random trees and hash tables; a fixed seed gives the same graph the same matches.
FLANN_SEED = 0
NO_MODEL = "ไม่พบ model ที่เทรนในบทนี้ กรุณาเทรนใหม่"
MODEL_REFUSED = "ใช้ model นี้ไม่ได้"


class WorkflowError(ValueError):
    """The graph cannot be run; the message names the node at fault."""


class WorkflowTimeout(WorkflowError):
    pass


class NodeError(ValueError):
    """Why a node cannot run, in this runner's own words: safe to show a learner."""


class InputRefused(NodeError):
    def __init__(self):
        super().__init__(INPUT_REFUSED)


@dataclass
class NodeFailure:
    """A node a tolerant run could not run (Q177); the nodes that needed it carry the same one."""

    name: str
    cause: str
    safe: bool  # a NodeError: any other cause is a library's, and may say anything
    unconnected: bool = False  # Q184: not fully connected, so not run and never scored
    kind: str = ""  # Q194: the node's label in the catalog, all a learner is told of which node


@dataclass
class NodeOutput:
    """What one node produced. Paths are real files on disk, never /static URLs."""

    node_type: str
    image_path: Optional[str] = None  # the picture the next node processes
    preview_path: Optional[str] = None  # the picture PSNR and SSIM read
    json_path: Optional[str] = None  # features for a matcher, matches for an aligner
    mask_path: Optional[str] = None  # otsu binary_mask_path, snake mask_path
    metrics: dict = field(default_factory=dict)
    model_path: Optional[str] = None  # the weights a YOLO node trained or used
    dataset_yaml: Optional[str] = None
    images: list = field(default_factory=list)  # input nodes: (reference in the workflow, file)


def lesson_input_resolver(db: Session, lesson_id: int, owner: Optional[User]) -> Callable[[str], str]:
    """resolve_input for a workflow of `owner` in a lesson: only that lesson's own file URLs,
    and only those `owner` may open (so a learner cannot hand in the hidden target file)."""

    def resolve(reference: str) -> str:
        asset_id = _asset_id_in(reference) if isinstance(reference, str) else None
        if asset_id is None or asset_id >= 2**31:
            raise InputRefused()
        asset = db.get(LessonAsset, asset_id)
        if (
            asset is None
            or asset.deleted_at is not None
            or asset.lesson_id != lesson_id
            or asset.kind == "dataset"  # no node reads a zip yet
            or not asset.storage_key
            or not can_read_asset(db, asset, owner)
        ):
            raise InputRefused()
        return utils_io.materialize(asset.storage_key)

    return resolve


def _training_map(run_dir, root: Optional[str] = None) -> dict:
    """{"map": mAP50-95 (else mAP50) of the last epoch}, from a training run of this app;
    empty when it cannot be read (grading then scores it 0 with its own reason)."""
    root = root or str(yolo_adapter.allowed_model_roots()[1])
    if not isinstance(run_dir, str):
        return {}
    results = os.path.join(run_dir, "results.csv")
    if not (_is_inside(run_dir, root) and _is_inside(results, root)):
        return {}
    try:
        with open(results, newline="", encoding="utf-8") as handle:
            last = [{key.strip(): value for key, value in row.items()} for row in csv.DictReader(handle)][-1]
        column = next(name for name in ("metrics/mAP50-95(B)", "metrics/mAP50(B)") if name in last)
        value = float(last[column])
    except (OSError, ValueError, TypeError, AttributeError, IndexError, StopIteration, csv.Error):
        return {}
    return {"map": value} if math.isfinite(value) else {}


def trained_model(db: Session, lesson_id: int, owner: Optional[User], node: dict) -> tuple[str, TrainingJob]:
    """(weights, job) of the finished training job a YOLO Train node names, only when that job
    is the owner's, of this lesson. NodeError(NO_MODEL) otherwise. Grading and handing in
    (Q178) ask the same."""
    progress = _payload(node).get("training_progress")
    job_id = progress.get("job_id") if isinstance(progress, dict) else None
    job = (
        db.scalar(select(TrainingJob).where(TrainingJob.job_id == job_id))
        if isinstance(job_id, str) else None
    )
    if (
        job is None
        or owner is None
        or job.user_id != owner.id
        or job.lesson_id != lesson_id
        or job.status != "success"
        or not isinstance(job.result, dict)
    ):
        raise NodeError(NO_MODEL)
    model = job.result.get("best_model_path")
    if not (
        isinstance(model, str)
        and _is_inside(model, str(yolo_adapter.allowed_model_roots()[1]))
        and os.path.isfile(model)
    ):
        raise NodeError(NO_MODEL)
    return model, job


def training_job_resolver(db: Session, lesson_id: int, owner: Optional[User]):
    """resolve_model for a workflow of `owner` in a lesson: the model of the finished training
    job its YOLO Train node names, only when that job is the owner's, of this lesson. The path
    comes from the database; whatever the payload says about the model is ignored."""

    def resolve(node: dict, dataset_yaml: Optional[str]) -> tuple[str, dict]:
        model, job = trained_model(db, lesson_id, owner, node)
        return model, _training_map(job.result.get("run_dir"))

    return resolve


def new_run_dir() -> str:
    """A fresh out_root for one run. The caller removes it once it has kept what it needs."""
    return os.path.join(utils_io.PRIVATE_CACHE_DIR, "runs", uuid.uuid4().hex)


def _is_inside(path: str, root: str) -> bool:
    real, root = os.path.realpath(path), os.path.realpath(root)
    return real != root and os.path.commonpath([real, root]) == root


@dataclass
class _Run:
    nodes: dict
    edges: list
    out_root: str
    resolve_input: Callable[[str], str]
    resolve_model: Optional[Callable] = None
    results: dict = field(default_factory=dict)

    def incoming(self, node_id: str) -> list:
        return [edge for edge in self.edges if edge["target"] == node_id]

    def by_handle(self, node_id: str, first: str, second: str) -> tuple:
        found = []
        for handle in (first, second):
            edge = next((e for e in self.incoming(node_id) if e.get("targetHandle") == handle), None)
            if edge is None:
                raise NodeError(f"ต้องต่อ input ให้ครบทั้ง {first} และ {second}")
            found.append(self.nodes[edge["source"]])
        return tuple(found)

    def parents(self, node_id: str) -> list:
        return [self.nodes[edge["source"]] for edge in self.incoming(node_id)]

    def parent_of_type(self, node_id: str, kind: str, message: str) -> dict:
        found = next((parent for parent in self.parents(node_id) if parent["type"] == kind), None)
        if found is None:
            raise NodeError(message)
        return found

    def input_image(self, node_id: str) -> str:
        incoming = self.incoming(node_id)
        if not incoming:
            raise NodeError("ยังไม่ได้ต่อ input")
        _require_image_source(self.nodes[incoming[0]["source"]])
        return self.first_image(node_id)

    def first_image(self, node_id: str) -> str:
        """findInputImage (runners/utils.tsx): the first parent, in edge order, that has an image."""
        for edge in self.incoming(node_id):
            output = self.results.get(edge["source"])
            if output and output.image_path:
                return output.image_path
        raise NodeError("ไม่มีภาพจากโหนดก่อนหน้า")


def _payload(node: dict) -> dict:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    return data.get("payload") if isinstance(data.get("payload"), dict) else {}


def _saved_params(node: dict) -> dict:
    params = _payload(node).get("params")
    if params is None and isinstance(node.get("data"), dict):
        params = node["data"].get("params")
    return params if isinstance(params, dict) else {}


def _params(node: dict) -> dict:
    return {**NODE_DEFAULTS.get(node["type"], {}), **_saved_params(node)}


def _require_image_source(parent: dict) -> None:
    if parent["type"] in NO_IMAGE_TYPES:
        raise NodeError(f"input ต้องเป็นภาพ ไม่ใช่ผลของโหนด {_kind(parent)}")  # Q194: a learner reads it


def _image_input(run: _Run, node: dict) -> NodeOutput:
    payload = _payload(node)
    result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
    reference = result.get("image") or payload.get("path") or payload.get("url")
    if not reference:
        raise NodeError("ยังไม่ได้เลือกภาพ")
    preview = result.get("preview") or payload.get("result_image_url") or payload.get("url") or reference
    path = run.resolve_input(reference)
    preview_path = run.resolve_input(preview)
    height, width = _read_image(path).shape[:2]
    return NodeOutput(
        node["type"], path, preview_path, metrics={"width": width, "height": height}, images=[(reference, path)]
    )


def _read_image(path: str):
    image = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if image is None:
        raise NodeError("อ่านไฟล์ภาพไม่ได้")
    return image


def _feature(adapter) -> Callable[[_Run, dict], NodeOutput]:
    def run_feature(run: _Run, node: dict) -> NodeOutput:
        image = run.input_image(node["id"])
        # Only the algorithm's own settings: a saved "out_dir" must not choose where files go.
        params = {key: value for key, value in _params(node).items() if key in adapter.DEFAULTS}
        json_path, vis_path = adapter.run(image, out_dir=run.out_root, **params)
        data = utils_io.read_json(json_path)
        return NodeOutput(
            node["type"], vis_path, vis_path, json_path, metrics={"num_keypoints": data["num_keypoints"]}
        )

    return run_feature


def flann_request_fields(params: dict) -> dict:
    """runners/matching.tsx: the dialog's index_params / search_params as the matcher request's fields."""
    fields = {key: params.get(key) for key in ("lowe_ratio", "ransac_thresh", "draw_mode", "max_draw")}
    fields["index_mode"] = "AUTO"
    index, search = params.get("index_params"), params.get("search_params")
    if isinstance(index, dict):
        algorithm = str(index.get("algorithm")).upper()
        if "KD" in algorithm:
            fields.update(index_mode="KD_TREE", kd_trees=index.get("trees"))
        elif algorithm == "LSH":
            fields.update(
                index_mode="LSH",
                lsh_table_number=index.get("table_number"),
                lsh_key_size=index.get("key_size"),
                lsh_multi_probe_level=index.get("multi_probe_level"),
            )
    if isinstance(search, dict):
        fields["search_checks"] = search.get("checks")
    # A setting the web has no value for is left out of the request, so its default applies.
    return {key: value for key, value in fields.items() if value is not None}


def _matcher(run: _Run, node: dict) -> NodeOutput:
    first, second = run.by_handle(node["id"], "file1", "file2")
    if first["type"] not in FEATURE_TYPES or second["type"] not in FEATURE_TYPES:
        raise NodeError("input ต้องมาจากโหนด SIFT, SURF หรือ ORB")
    if first["type"] != second["type"]:
        raise NodeError("input ทั้งสองต้องเป็น feature ชนิดเดียวกัน")
    if first["type"] == "orb":
        wta = [_saved_params(parent).get("WTA_K") for parent in (first, second)]
        if len({float(2 if value is None else value) for value in wta}) > 1:
            raise NodeError("ORB ทั้งสองฝั่งต้องใช้ WTA_K เท่ากัน")
    json_a, json_b = (run.results[parent["id"]].json_path for parent in (first, second))
    params = _params(node)
    if node["type"] == "flannmatcher":
        request = matching.MatchReq(**{**flann_request_fields(params), "json_a": json_a, "json_b": json_b})
        cv2.setRNGSeed(FLANN_SEED)
        result = matching.flann_match(request, json_a, json_b, run.out_root)
    else:
        request = matching.MatchReq(**{**params, "json_a": json_a, "json_b": json_b})
        result = matching.bf_match(request, json_a, json_b, run.out_root)
    # The adapters name their picture with a /static URL that assumes out_root is OUT.
    vis_path = os.path.splitext(result["json_path"])[0] + "_vis.jpg"
    if not os.path.isfile(vis_path):
        vis_path = None
    stats = result["matching_statistics"]
    metrics = {key: stats[key] for key in ("num_raw_matches", "num_good_matches", "num_inliers")}
    return NodeOutput(node["type"], vis_path, vis_path, result["json_path"], metrics=metrics)


def affine_request_fields(params: dict) -> dict:
    """runners/alignment.tsx: Number(x) || default, and an emptied refine_iters sends 0."""

    def number(value) -> float:
        try:
            return 0.0 if value in (None, "") else float(value)
        except (TypeError, ValueError):
            return 0.0

    return {
        **params,
        "ransac_thresh": number(params.get("ransac_thresh")) or 3.0,
        "confidence": number(params.get("confidence")) or 0.99,
        "refine_iters": int(number(params["refine_iters"])) if "refine_iters" in params else 10,
    }


def _alignment(run: _Run, node: dict) -> NodeOutput:
    incoming = run.incoming(node["id"])
    parent = run.nodes[incoming[0]["source"]] if incoming else None
    if parent is None or parent["type"] not in MATCHER_TYPES:
        raise NodeError("input ต้องมาจากโหนด BFMatcher หรือ FLANN Matcher")
    match_json = run.results[parent["id"]].json_path
    if node["type"] == "affine-align":
        req = alignment.AffineReq(**{**affine_request_fields(_params(node)), "match_json": match_json})
        result = AffineTransformEstimation.run(
            match_json, run.out_root, **req.model_dump(exclude={"match_json"})
        )
        matrix_key = "affine_matrix"
    else:
        req = alignment.HomographyReq(**{**_params(node), "match_json": match_json})
        result = homography_alignment_adapter.run(match_json, run.out_root, **req.model_dump(exclude={"match_json"}))
        matrix_key = "homography_matrix"
    result = alignment.inject_shape_info(result, run.out_root)
    image = result["output"]["aligned_image"]
    height, width = result["image_shape"][:2]
    # The matrix moves the corners of this image, the one that was warped (corner distance, T9).
    source = "image2" if req.warp_mode == "image2_to_image1" else "image1"
    size = utils_io.read_json(match_json)["inputs"][source]
    metrics = {
        "num_inliers": result["num_inliers"],
        "width": width,
        "height": height,
        "source_width": size["width"],
        "source_height": size["height"],
        matrix_key: result[matrix_key],
    }
    return NodeOutput(node["type"], image, image, result["json_path"], metrics=metrics)


def _frequency(adapter, request) -> Callable[[_Run, dict], NodeOutput]:
    """A Frequency Domain node of one picture: `request` is the route's model of its settings."""

    def run_node(run: _Run, node: dict) -> NodeOutput:
        image = run.input_image(node["id"])
        req = request(**{**_params(node), "image_path": image})
        json_path, picture = adapter.run(image, run.out_root, **req.model_dump(exclude={"image_path"}))
        return NodeOutput(node["type"], picture, picture, json_path)

    return run_node


def _fourier_combine(run: _Run, node: dict) -> NodeOutput:
    """runners/frequency.tsx: the picture of the parent on each handle, not edge order."""
    paths = []
    for parent in run.by_handle(node["id"], "input1", "input2"):
        _require_image_source(parent)
        path = run.results[parent["id"]].image_path
        if not path:
            raise NodeError("ไม่มีภาพจากโหนดก่อนหน้า")
        paths.append(path)
    json_path, picture = combine_adapter.run(*paths, run.out_root)
    return NodeOutput(node["type"], picture, picture, json_path)


def _otsu(run: _Run, node: dict) -> NodeOutput:
    image = run.input_image(node["id"])
    req = classification.OtsuReq(**{**_params(node), "image_path": image})
    json_path, binary = otsu_adapter.run(image, run.out_root, **req.model_dump(exclude={"image_path"}))
    threshold = utils_io.read_json(json_path)["threshold_value"]
    return NodeOutput(node["type"], binary, binary, json_path, binary, {"threshold": threshold})


def _snake(run: _Run, node: dict) -> NodeOutput:
    image = run.input_image(node["id"])
    req = classification.SnakeReq(**{**_params(node), "image_path": image})
    json_path, overlay, mask = snake_adapter.run(image, run.out_root, **req.model_dump(exclude={"image_path"}))
    return NodeOutput(node["type"], overlay, overlay, json_path, mask)


def _brisque(run: _Run, node: dict) -> NodeOutput:
    json_path, data = brisque_adapter.run(run.input_image(node["id"]), out_root=run.out_root)
    return NodeOutput(node["type"], json_path=json_path, metrics={"brisque": data["quality_score"]})


def _image_pair(run: _Run, node: dict) -> tuple[str, str]:
    """runners/quality.tsx: the preview of the parent on each handle, not edge order."""
    paths = []
    for parent in run.by_handle(node["id"], "input1", "input2"):
        _require_image_source(parent)
        path = run.results[parent["id"]].preview_path
        if not path:
            raise NodeError("ไม่มีภาพจากโหนดก่อนหน้า")
        paths.append(path)
    return paths[0], paths[1]


def _psnr(run: _Run, node: dict) -> NodeOutput:
    original, processed = _image_pair(run, node)
    json_path, data = psnr_adapter.run(original, processed, out_root=run.out_root, use_luma=True)
    # identical images are stored as "Infinity"
    return NodeOutput(node["type"], json_path=json_path, metrics={"psnr": float(data["quality_score"])})


def _ssim(run: _Run, node: dict) -> NodeOutput:
    original, processed = _image_pair(run, node)
    settings = {key: value for key, value in _params(node).items() if key in quality.SSIM_DEFAULTS}
    result = ssim_adapter.compute_ssim(
        original, processed, out_root=run.out_root, **{**quality.SSIM_DEFAULTS, **settings}
    )
    return NodeOutput(node["type"], json_path=result["json_path"], metrics={"ssim": float(result["score"])})


def _surf(run: _Run, node: dict) -> NodeOutput:
    raise NodeError(SURF_UNAVAILABLE)


# ---- YOLO and evaluation (T7b) ----

def _multi_image_input(run: _Run, node: dict) -> NodeOutput:
    images = _payload(node).get("dataset_images")
    if not isinstance(images, list) or not images:
        raise NodeError("ยังไม่ได้เลือกภาพ")
    found = []
    for item in images:
        reference = (item.get("path") or item.get("url")) if isinstance(item, dict) else None
        path = run.resolve_input(reference)
        _read_image(path)
        found.append((reference, path))
    return NodeOutput(node["type"], images=found)


def _class_names(value) -> list[str]:
    if isinstance(value, list):
        value = ",".join(str(item) for item in value)
    return [name.strip() for name in str(value or "").split(",") if name.strip()]


def _annotations_by_image(node: dict) -> dict:
    found = _payload(node).get("annotations_by_image")
    return found if isinstance(found, dict) else {}


def _yolo_dataset(run: _Run, node: dict) -> NodeOutput:
    source = run.parent_of_type(node["id"], "multi-image-input", "ต้องต่อโหนด Multi Image Input")
    annotations = _annotations_by_image(node)
    req = detection.YOLODatasetReq(
        images=[
            {"image_path": path, "annotations": annotations.get(reference) or []}
            for reference, path in run.results[source["id"]].images
        ],
        class_names=_class_names(_payload(node).get("class_names")),
    )
    summary = dataset_builder.build_dataset(
        images=[image.model_dump() for image in req.images],
        class_names=req.class_names,
        out_root=run.out_root,
        validation_split=req.validation_split,
    )
    counts = ("image_count", "annotated_image_count", "train_image_count", "val_image_count")
    return NodeOutput(
        node["type"],
        json_path=summary["json_path"],
        dataset_yaml=summary["dataset_yaml"],
        metrics={key: summary[key] for key in counts},
    )


def _yolo_train(run: _Run, node: dict) -> NodeOutput:
    if run.resolve_model is None:
        raise NodeError(NO_MODEL)
    dataset = next(
        (run.results[p["id"]].dataset_yaml for p in run.parents(node["id"]) if p["type"] == "yolo-dataset" and p["id"] in run.results), None
    )
    model, metrics = run.resolve_model(node, dataset)
    return NodeOutput(node["type"], model_path=model, metrics=metrics)


def _allowed_model(resolve_input: Callable[[str], str], value) -> str:
    """A model named in a payload: a model file of the lesson that its owner may open, a model
    uploaded through /api/upload (Q211), or one bundled under models/. Any other path or alias
    (which would be downloaded) is refused. yolo_adapter opens the first two safely before use."""
    if not isinstance(value, str):
        raise NodeError(MODEL_REFUSED)
    value = value.strip()
    uploaded = yolo_adapter.uploaded_model(value)
    if uploaded is not None:
        if not os.path.isfile(uploaded):
            raise NodeError(MODEL_REFUSED)
        return uploaded
    if _asset_id_in(value) is not None:
        path = resolve_input(value)
        if not path.endswith(".pt"):  # uploads never are: only the server stores a model
            raise NodeError(MODEL_REFUSED)
        return path
    bundled = yolo_adapter.allowed_model_roots()[0]
    try:
        candidate = (yolo_adapter.PROJECT_ROOT / value).resolve()
        found = candidate.suffix == ".pt" and candidate.is_relative_to(bundled) and candidate.is_file()
    except OSError as exc:
        if exc.errno != errno.ENAMETOOLONG:  # the name is the learner's; anything else is the server's (Q180)
            raise
        found = False
    if not found:
        raise NodeError(MODEL_REFUSED)
    return str(candidate)


def _text(value) -> Optional[str]:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _yolo_model(run: _Run, node: dict, manual) -> str:
    """resolveYoloModel (yoloModel.ts): the connected YOLO Train, else the first parent that has
    a model, else the node's own setting."""
    parents = run.parents(node["id"])
    train = next((parent for parent in parents if parent["type"] == "yolo-train"), None)
    if train is not None:
        return run.results[train["id"]].model_path
    for parent in parents:
        used = run.results[parent["id"]].model_path if parent["id"] in run.results else None
        if used:
            return used
        named = _text(_payload(parent).get("best_model_path")) or _text(_payload(parent).get("model_path"))
        if named:
            return _allowed_model(run.resolve_input, named)
    return _allowed_model(run.resolve_input, _text(manual) or yolo_adapter.DEFAULT_MODEL)


def _model_input(run: _Run, node: dict) -> NodeOutput:
    """Q203: the model a Model Input node names, from the sources _allowed_model takes."""
    model = _allowed_model(run.resolve_input, _text(_payload(node).get("model_path")))
    with yolo_adapter.allow_model(model):
        yolo_adapter._resolve_model(model)  # a supplied file is opened safely here, once, before any node uses it
    return NodeOutput(node["type"], model_path=model)


def _number(value) -> float:
    """JavaScript's Number() for a stored setting: empty is 0."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return math.nan


def csv_numbers(value) -> Optional[list]:
    """csvNumbers (runners/detection.tsx)."""
    if isinstance(value, list):
        return [number for number in map(_number, value) if math.isfinite(number)]
    if not isinstance(value, str) or not value.strip():
        return None
    return [number for number in map(_number, value.split(",")) if math.isfinite(number)] or None


def detection_params(params: dict) -> dict:
    """runners/detection.tsx: a cleared number field is kept as '' in the node and sent as 0."""
    cleared = ("epochs", "image_size", "batch", "confidence", "iou")
    # The server picks the device, not the workflow.
    return {key: 0 if key in cleared and value == "" else value for key, value in params.items() if key != "device"}


def _yolo_detect(run: _Run, node: dict) -> NodeOutput:
    image = run.first_image(node["id"])
    params = detection_params(_params(node))
    model = _yolo_model(run, node, params.get("model_path"))
    class_ids = csv_numbers(params.get("class_ids"))
    if class_ids is not None:
        class_ids = [number for number in class_ids if number.is_integer() and number >= 0]
    req = detection.YOLODetectReq(**{**params, "image_path": image, "model_path": model, "class_ids": class_ids})
    with yolo_adapter.allow_model(model):
        result = yolo_adapter.detect(
            image, run.out_root, model,
            confidence=req.confidence, iou=req.iou, image_size=req.image_size, class_ids=req.class_ids,
        )
    picture = result["output_image_path"]
    metrics = {"detection_count": result["detection_count"], "boxes": result["detections"]}
    return NodeOutput(node["type"], picture, picture, result["json_path"], metrics=metrics, model_path=model)


def _yolo_gradcam(run: _Run, node: dict) -> NodeOutput:
    image = run.first_image(node["id"])
    params = detection_params(_params(node))
    model = _yolo_model(run, node, params.get("model_path"))
    req = detection.YOLOGradCAMReq(**{
        **params,
        "image_path": image,
        "model_path": model,
        "target_layers": csv_numbers(params.get("target_layers")),
        "target_class_ids": csv_numbers(params.get("target_class_ids")),
    })
    with yolo_adapter.allow_model(model):
        result = yolo_adapter.gradcam(
            image, run.out_root, model,
            method=req.method, target_layers=req.target_layers,
            confidence=req.confidence, target_class_ids=req.target_class_ids,
        )
    picture = result["overlay_path"]
    keys = (
        "detection_count", "heatmap_compactness", "largest_component_ratio", "energy_in_boxes", "active_area_ratio",
    )
    metrics = {key: result[key] for key in keys}
    return NodeOutput(node["type"], picture, picture, result["json_path"], metrics=metrics, model_path=model)


_EVALUATION_SETTINGS = ("confidence_threshold", "iou_threshold", "nms_iou_threshold", "image_size")


def _evaluation_settings(node: dict) -> dict:
    params = _params(node)
    return {key: _number(params[key]) for key in _EVALUATION_SETTINGS if key in params}


def _scores(metrics: dict) -> dict:
    """The headline numbers of an evaluation (per-class tables stay in its JSON)."""
    return {key: value for key, value in metrics.items() if isinstance(value, (int, float))}


def _trained_model(run: _Run, node: dict) -> str:
    """Q205: the model of the connected YOLO Train, else of a connected Model Input."""
    parents = run.parents(node["id"])
    source = next((p for p in parents if p["type"] == "yolo-train"), None) or next(
        (p for p in parents if p["type"] == "model-input"), None
    )
    if source is None:
        raise NodeError("ต้องต่อโหนด YOLO Train หรือ Model Input")
    return run.results[source["id"]].model_path


def _detection_evaluation(run: _Run, node: dict) -> NodeOutput:
    dataset = run.parent_of_type(node["id"], "yolo-dataset", "ต้องต่อโหนด YOLO Dataset Builder")
    model = _trained_model(run, node)
    req = evaluation.DetectionEvaluationReq(
        dataset_yaml=run.results[dataset["id"]].dataset_yaml, model_path=model, **_evaluation_settings(node)
    )
    with yolo_adapter.allow_model(model):
        result = detection_evaluator.evaluate_yolo_dataset(
            req.dataset_yaml, model, run.out_root, **{key: getattr(req, key) for key in _EVALUATION_SETTINGS}
        )
    return NodeOutput(
        node["type"], json_path=result["json_path"], metrics=_scores(result["metrics"]), model_path=model
    )


def _labels_of(annotations: dict, reference: str) -> Optional[list]:
    # Matched by lesson file id: every lesson file URL ends in "/file", so a name says nothing.
    wanted = _asset_id_in(reference)
    for key, value in annotations.items():
        if _asset_id_in(key) == wanted:
            return value
    return None


def _classification_evaluation(run: _Run, node: dict) -> NodeOutput:
    payload = _payload(node)
    if payload.get("evaluation_input_mode") == "file":
        data = payload.get("evaluation_input")
        if not isinstance(data, dict):
            raise NodeError("ยังไม่ได้เลือกไฟล์ y_true / y_pred")
        req = evaluation.ClassificationEvaluationReq(**data)
        result = evaluate_classification(
            req.y_true, req.y_pred, y_scores=req.y_scores, class_names=req.class_names
        )
        return NodeOutput(node["type"], metrics=_scores(result["metrics"]))

    dataset = run.parent_of_type(node["id"], "yolo-dataset", "ต้องต่อโหนด YOLO Dataset Builder")
    model = _trained_model(run, node)
    picture = run.parent_of_type(node["id"], "image-input", "ต้องต่อภาพทดสอบ")
    reference, image = run.results[picture["id"]].images[0]
    names = _class_names(_payload(dataset).get("class_names"))
    labels = _labels_of(_annotations_by_image(dataset), reference)
    if not names or not labels:
        raise NodeError("ภาพทดสอบต้องเป็นภาพที่ตีกรอบไว้ใน YOLO Dataset Builder ที่ต่ออยู่")
    req = evaluation.YOLOClassificationEvaluationReq(
        image_path=image, model_path=model, class_names=names, annotations=labels, **_evaluation_settings(node)
    )
    with yolo_adapter.allow_model(model):
        result = yolo_classification_evaluator.evaluate_yolo_test_image(
            image_path=image,
            model_path=model,
            class_names=req.class_names,
            annotations=[box.model_dump() for box in req.annotations],
            out_root=run.out_root,
            **{key: getattr(req, key) for key in _EVALUATION_SETTINGS},
        )
    return NodeOutput(
        node["type"], json_path=result["json_path"], metrics=_scores(result["metrics"]), model_path=model
    )


FEATURE_TYPES = {"sift", "surf", "orb"}
MATCHER_TYPES = {"bfmatcher", "flannmatcher"}
_ADAPTERS: dict[str, Callable[[_Run, dict], NodeOutput]] = {
    "image-input": _image_input,
    "sift": _feature(sift_adapter),
    "orb": _feature(orb_adapter),
    "surf": _surf,
    "bfmatcher": _matcher,
    "flannmatcher": _matcher,
    "homography-align": _alignment,
    "affine-align": _alignment,
    "fourier-spectrum": _frequency(spectrum_adapter, frequency.SpectrumReq),
    "frequency-filter": _frequency(filter_adapter, frequency.FilterReq),
    "notch-filter": _frequency(notch_adapter, frequency.NotchReq),
    "fourier-combine": _fourier_combine,
    "gaussian-convolution": _frequency(convolution_adapter, frequency.ConvolveReq),
    "otsu": _otsu,
    "snake": _snake,
    "brisque": _brisque,
    "psnr": _psnr,
    "ssim": _ssim,
    "multi-image-input": _multi_image_input,
    "model-input": _model_input,
    "yolo-dataset": _yolo_dataset,
    "yolo-train": _yolo_train,
    "yolo-detect": _yolo_detect,
    "yolo-gradcam": _yolo_gradcam,
    "detection-evaluation": _detection_evaluation,
    "classification-evaluation": _classification_evaluation,
}
SUPPORTED_TYPES = frozenset(_ADAPTERS)
SKIPPED_TYPES = frozenset({"save-image", "save-json"})  # downloads: nothing to compute
# nodeCatalog.ts: the nodes whose output is not an image (producesNoImage).
NO_IMAGE_TYPES = frozenset(
    FEATURE_TYPES
    | MATCHER_TYPES
    | SKIPPED_TYPES
    | {
        "multi-image-input", "model-input", "otsu", "snake", "brisque", "psnr", "ssim",
        "yolo-dataset", "yolo-train", "detection-evaluation", "classification-evaluation",
    }
)


def _node_name(node: dict) -> str:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    label = data.get("label")
    return f"{label if isinstance(label, str) and label else node['type']} ({node['id']})"


def _kind(node: dict) -> str:
    return NODE_LABELS.get(node["type"], node["type"])


def unconnected_reason(node: dict, edges: list) -> Optional[str]:
    """Q184: why a node is not fully connected (nodeCatalog.ts unconnectedReason), else None."""
    kind = node["type"]
    if kind in MAY_RUN_UNCONNECTED or (
        kind == "classification-evaluation" and _payload(node).get("evaluation_input_mode") == "file"
    ):
        return None
    incoming = [edge for edge in edges if edge["target"] == node["id"]]
    handles = REQUIRED_HANDLES.get(kind)
    if handles:
        if all(any(edge.get("targetHandle") == handle for edge in incoming) for handle in handles):
            return None
        return f"ต้องต่อ input ให้ครบทั้ง {' และ '.join(handles)}"
    return None if incoming else "ยังไม่ได้ต่อ input"


def _without_server_paths(message: str) -> str:
    """A learner reads this message: keep the file name, drop where the server keeps it."""
    for root in (utils_io.PRIVATE_CACHE_DIR, utils_io.STORAGE_DIR, utils_io.OUT, utils_io.PROJECT_ROOT):
        for form in (os.path.realpath(root), root):
            message = message.replace(form + os.sep, "")
    return message


def run_graph(
    workflow: dict,
    *,
    out_root: str,
    resolve_input: Callable[[str], str],
    timeout_s: float,
    resolve_model: Optional[Callable[[dict, Optional[str]], tuple[str, dict]]] = None,
    failures: Optional[dict[str, NodeFailure]] = None,
) -> dict[str, NodeOutput]:
    """Run every node in the order of the edges. Raises WorkflowError (WorkflowTimeout when
    out of time, checked between nodes: a node that is running is not interrupted).

    resolve_model(train node, dataset yaml built in this run) -> (weights path, metrics) gives
    the model of each YOLO Train node; without it such a node is an error. Time spent inside
    it (the answer run trains there) does not count towards timeout_s.

    failures (an empty dict, only for a learner's work, Q177) makes the run tolerant: a node
    that fails is recorded there with the nodes that need it, and the others still run; a node
    not fully connected (Q184) is recorded without being run. A
    MemoryError or OSError is not the node's failure and leaves as it is (Q180)."""
    deadline = time.monotonic() + timeout_s
    # A folder of its own: the adapters reuse any result file they find, whoever made it.
    if not _is_inside(out_root, utils_io.PRIVATE_CACHE_DIR):
        raise ValueError("out_root must be under outputs/private/")
    if os.path.isdir(out_root) and os.listdir(out_root):
        raise ValueError("out_root must be empty")

    try:
        nodes = {node["id"]: node for node in workflow["nodes"]}
        if len(nodes) != len(workflow["nodes"]) or not all(isinstance(n["type"], str) for n in nodes.values()):
            raise WorkflowError("workflow ไม่ถูกต้อง: โหนด id ซ้ำหรือไม่มีชนิด")
        edges = [e for e in workflow["edges"] if e.get("source") in nodes and e.get("target") in nodes]
    except (KeyError, TypeError, AttributeError) as exc:
        raise WorkflowError("workflow ไม่ถูกต้อง") from exc

    for node in nodes.values():
        if node["type"] not in SUPPORTED_TYPES | SKIPPED_TYPES:
            raise WorkflowError(f"โหนด {_node_name(node)}: ตัวรันบน server ยังไม่รองรับชนิด {node['type']}")

    graph = {node_id: [e["source"] for e in edges if e["target"] == node_id] for node_id in nodes}
    try:
        order = list(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        names = ", ".join(_node_name(nodes[node_id]) for node_id in dict.fromkeys(exc.args[1]))
        raise WorkflowError(f"กราฟมีวงวน: {names}") from exc

    def untimed_model(node: dict, dataset_yaml: Optional[str]) -> tuple[str, dict]:
        nonlocal deadline
        started = time.monotonic()
        try:
            return resolve_model(node, dataset_yaml)
        finally:
            deadline += time.monotonic() - started

    run = _Run(nodes, edges, out_root, resolve_input, untimed_model if resolve_model else None)

    def check_time() -> None:
        if time.monotonic() > deadline:
            raise WorkflowTimeout("เกินเวลา")

    for node_id in order:
        node = nodes[node_id]
        if node["type"] in SKIPPED_TYPES:
            continue
        loose = unconnected_reason(node, edges) if failures is not None else None
        if loose:
            failures[node_id] = NodeFailure(_node_name(node), loose, True, unconnected=True, kind=_kind(node))
            continue
        lost = next((failures[parent] for parent in graph[node_id] if parent in failures), None) if failures else None
        # YOLO Train takes nothing from its parents here: the model is the finished job's.
        if lost and node["type"] != "yolo-train":
            # What needs a node left unconnected is connected itself: it may be scored (as 0).
            failures[node_id] = replace(lost, unconnected=False) if lost.unconnected else lost
            continue
        check_time()
        try:
            output = _ADAPTERS[node["type"]](run, node)
        except Exception as exc:
            if failures is not None:
                if isinstance(exc, (MemoryError, OSError)):
                    raise  # Q180: the server's trouble, not a mark: the work can be handed in again
                failures[node_id] = NodeFailure(
                    _node_name(node), _without_server_paths(str(exc)), isinstance(exc, NodeError), kind=_kind(node)
                )
                continue
            error = WorkflowError(f"โหนด {_node_name(node)}: {_without_server_paths(str(exc))}")
            error.node = _node_name(node)  # grading words its own message from this and the cause
            raise error from exc
        produced = [output.json_path, output.mask_path, output.dataset_yaml]
        if node["type"] != "image-input":  # its pictures are the lesson files themselves
            produced += [output.image_path, output.preview_path]
        if not all(_is_inside(path, out_root) for path in produced if path):
            raise WorkflowError(f"โหนด {_node_name(node)}: ผลลัพธ์อยู่นอกโฟลเดอร์ของการรัน")
        run.results[node_id] = output
    check_time()
    return run.results
