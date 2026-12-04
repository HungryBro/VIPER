"""Run a whole Lab workflow on the server (todo T7a), for the answer run (T8) and grading (T9).

Calls the algorithm adapters, not the router handlers: nothing is written to the results
table, and every output lands under the caller's own out_root. The rules the web runners
keep in TypeScript (my-react-flow-app/src/lib/runners/) are repeated here.

The only files a workflow may read are the ones resolve_input returns; build it with
lesson_input_resolver so the check is made for the person the workflow belongs to.
"""
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from typing import Callable, Optional

import cv2
from sqlalchemy.orm import Session

from . import utils_io
from .algos.Classification import otsu_adapter, snake_adapter
from .algos.feature import orb_adapter, sift_adapter
from .algos.ObjectAlignment import AffineTransformEstimation, homography_alignment_adapter
from .algos.quality import brisque_adapter, psnr_adapter, ssim_adapter
from .models import LessonAsset, User
from .routers import alignment, classification, matching, quality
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


class WorkflowError(ValueError):
    """The graph cannot be run; the message names the node at fault."""


class WorkflowTimeout(WorkflowError):
    pass


class InputRefused(ValueError):
    def __init__(self):
        super().__init__(INPUT_REFUSED)


@dataclass
class NodeOutput:
    """What one node produced. Paths are real files on disk, never /static URLs."""

    node_type: str
    image_path: Optional[str] = None  # the picture the next node processes
    preview_path: Optional[str] = None  # the picture PSNR and SSIM read
    json_path: Optional[str] = None  # features for a matcher, matches for an aligner
    mask_path: Optional[str] = None  # otsu binary_mask_path, snake mask_path
    metrics: dict = field(default_factory=dict)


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
            or not asset.storage_key
            or not can_read_asset(db, asset, owner)
        ):
            raise InputRefused()
        return utils_io.materialize(asset.storage_key)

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
    results: dict = field(default_factory=dict)

    def incoming(self, node_id: str) -> list:
        return [edge for edge in self.edges if edge["target"] == node_id]

    def by_handle(self, node_id: str, first: str, second: str) -> tuple:
        found = []
        for handle in (first, second):
            edge = next((e for e in self.incoming(node_id) if e.get("targetHandle") == handle), None)
            if edge is None:
                raise ValueError(f"ต้องต่อ input ให้ครบทั้ง {first} และ {second}")
            found.append(self.nodes[edge["source"]])
        return tuple(found)

    def input_image(self, node_id: str) -> str:
        """findInputImage (runners/utils.tsx): the first parent, in edge order, that has an image."""
        incoming = self.incoming(node_id)
        if not incoming:
            raise ValueError("ยังไม่ได้ต่อ input")
        _require_image_source(self.nodes[incoming[0]["source"]])
        for edge in incoming:
            output = self.results.get(edge["source"])
            if output and output.image_path:
                return output.image_path
        raise ValueError("ไม่มีภาพจากโหนดก่อนหน้า")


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
        raise ValueError(f"input ต้องเป็นภาพ ไม่ใช่ผลของโหนด {_node_name(parent)}")


def _image_input(run: _Run, node: dict) -> NodeOutput:
    payload = _payload(node)
    result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
    reference = result.get("image") or payload.get("path") or payload.get("url")
    if not reference:
        raise ValueError("ยังไม่ได้เลือกภาพ")
    preview = result.get("preview") or payload.get("result_image_url") or payload.get("url") or reference
    path = run.resolve_input(reference)
    preview_path = run.resolve_input(preview)
    image = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if image is None:
        raise ValueError("อ่านไฟล์ภาพไม่ได้")
    height, width = image.shape[:2]
    return NodeOutput(node["type"], path, preview_path, metrics={"width": width, "height": height})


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
        raise ValueError("input ต้องมาจากโหนด SIFT, SURF หรือ ORB")
    if first["type"] != second["type"]:
        raise ValueError("input ทั้งสองต้องเป็น feature ชนิดเดียวกัน")
    if first["type"] == "orb":
        wta = [_saved_params(parent).get("WTA_K") for parent in (first, second)]
        if len({float(2 if value is None else value) for value in wta}) > 1:
            raise ValueError("ORB ทั้งสองฝั่งต้องใช้ WTA_K เท่ากัน")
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
        raise ValueError("input ต้องมาจากโหนด BFMatcher หรือ FLANN Matcher")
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
            raise ValueError("ไม่มีภาพจากโหนดก่อนหน้า")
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
    raise ValueError(SURF_UNAVAILABLE)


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
    "otsu": _otsu,
    "snake": _snake,
    "brisque": _brisque,
    "psnr": _psnr,
    "ssim": _ssim,
}
SUPPORTED_TYPES = frozenset(_ADAPTERS)
SKIPPED_TYPES = frozenset({"save-image", "save-json"})  # downloads: nothing to compute
# nodeCatalog.ts: the nodes whose output is not an image (producesNoImage).
NO_IMAGE_TYPES = frozenset(
    FEATURE_TYPES
    | MATCHER_TYPES
    | SKIPPED_TYPES
    | {
        "multi-image-input", "otsu", "snake", "brisque", "psnr", "ssim",
        "yolo-dataset", "yolo-train", "detection-evaluation", "classification-evaluation",
    }
)


def _node_name(node: dict) -> str:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    label = data.get("label")
    return f"{label if isinstance(label, str) and label else node['type']} ({node['id']})"


def _without_server_paths(message: str) -> str:
    """A learner reads this message: keep the file name, drop where the server keeps it."""
    for root in (utils_io.PRIVATE_CACHE_DIR, utils_io.STORAGE_DIR, utils_io.OUT, utils_io.PROJECT_ROOT):
        for form in (os.path.realpath(root), root):
            message = message.replace(form + os.sep, "")
    return message


def run_graph(
    workflow: dict, *, out_root: str, resolve_input: Callable[[str], str], timeout_s: float
) -> dict[str, NodeOutput]:
    """Run every node in the order of the edges. Raises WorkflowError (WorkflowTimeout when
    out of time, checked between nodes: a node that is running is not interrupted)."""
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

    run = _Run(nodes, edges, out_root, resolve_input)

    def check_time() -> None:
        if time.monotonic() > deadline:
            raise WorkflowTimeout("เกินเวลา")

    for node_id in order:
        node = nodes[node_id]
        if node["type"] in SKIPPED_TYPES:
            continue
        check_time()
        try:
            output = _ADAPTERS[node["type"]](run, node)
        except Exception as exc:
            raise WorkflowError(f"โหนด {_node_name(node)}: {_without_server_paths(str(exc))}") from exc
        produced = [output.json_path, output.mask_path]
        if node["type"] != "image-input":  # its pictures are the lesson files themselves
            produced += [output.image_path, output.preview_path]
        if not all(_is_inside(path, out_root) for path in produced if path):
            raise WorkflowError(f"โหนด {_node_name(node)}: ผลลัพธ์อยู่นอกโฟลเดอร์ของการรัน")
        run.results[node_id] = output
    check_time()
    return run.results
