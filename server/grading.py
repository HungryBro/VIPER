"""Score one learner run against a Lab's criteria (todo T9b; tasks/lab-grading-spec.md).

Pure: no endpoint, no database, nothing written. A learner whose work cannot be scored gets 0
with a reason; a reference or target that cannot be used raises GradingError, because that is
not the learner's fault and must not turn into a mark (a criterion of weight 0 marks nothing, so
it only gets the reason). No message carries a server path.
"""
import math
from collections import Counter
from itertools import permutations
from typing import Callable, Optional

import cv2
import numpy as np

from . import schemas, utils_io
from .algos.quality import psnr_adapter
from .routers.lesson_assets import _asset_id_in
from .routers.lesson_activities import (
    MATCHER_LENIENT,
    NO_ANSWER,
    STRICTNESS_COUNT_PCT,
    STRICTNESS_POINTS,
    STRICTNESS_RATIO,
    _effective_bands,
    _final_results,
    _tolerance,
    node_order,
)
from .schemas import percent_band
from .workflow_runner import NodeFailure, NodeOutput

# Q82: a preset ratio scores 0% twice as far from 1.0 as it scores 100% (higher 0.9 -> 0.8,
# lower 1.1 -> 1.2). Against a typed number (one-sided, like Q80) 100% is the number itself.
RATIO_ZERO_SPAN = 2
# Q82: the value a "higher"/"lower" criterion reads from each node type. detection-evaluation
# is not listed: it has no single number, so its F1 is made from tp/fp/fn.
VALUE_KEYS = {
    "yolo-train": "map",
    "classification-evaluation": "accuracy",
    "psnr": "psnr",
    "ssim": "ssim",
    "brisque": "brisque",
}
MATRIX_KEYS = {"homography-align": "homography_matrix", "affine-align": "affine_matrix"}

NOT_SUPPORTED = "ยังไม่รองรับ"
NODE_FAILED = "รันไม่สำเร็จ ตรวจการต่อสายและค่าของโหนด แล้วส่งใหม่"  # all a learner is told of a cause the runner did not word itself
NO_PICTURE = "ไม่มีภาพผลลัพธ์ที่อ่านได้"
NO_MASK = "ไม่มี mask ที่อ่านได้"
BAD_MATRIX = "matrix จัดตำแหน่งใช้ไม่ได้"
NO_COUNT = "โหนดไม่ได้ให้จำนวน"
NO_VALUE = "โหนดไม่ได้ให้ค่าที่ใช้ตรวจ"
NO_MAP = "ไม่มี mAP จากการเทรน"
NO_BOX_COUNTS = "ไม่มีจำนวน tp/fp/fn ของการตรวจจับ"
NO_ANSWER_STRUCTURE = "ไม่มีเฉลยให้เทียบโครงสร้าง"
RESIZED_PICTURE = "ปรับขนาดภาพให้เท่าภาพอ้างอิง"
RESIZED_MASK = "ปรับขนาด mask ให้เท่า mask อ้างอิง"
ZERO_REFERENCE = "ค่าอ้างอิงไม่เกิน 0 จึงเทียบด้วยส่วนต่างสัมบูรณ์"
ZERO_COUNT = "จำนวนของเฉลยเป็น 0 จึงต้องได้ 0 เท่านั้น"
NO_REFERENCE = "ไม่มีผลของเฉลยสำหรับเกณฑ์นี้"
WRONG_SOURCE = "ภาพที่ป้อนเข้าโหนดนี้ไม่ใช่ภาพที่โจทย์กำหนด"
BAD_TARGET = "เปิดไฟล์เป้าหมายไม่ได้"
_FIX_REFERENCE = "ลองเพิ่ม epoch หรือข้อมูลของเฉลย หรือลบเกณฑ์นี้"


class GradingError(ValueError):
    """The reference or target of a criterion cannot be used: the run could not be graded."""


class _Unscored(Exception):
    """The learner's node gives nothing to score; the message is the reason."""


def _clamp(value: float) -> float:
    return round(min(100.0, max(0.0, value)), 6)


def _ramp(value: float, zero: float, full: float) -> float:
    """Straight line from zero (0%) to full (100%), in whichever direction they lie."""
    return _clamp((value - zero) / (full - zero) * 100)


def _points(criterion: dict) -> tuple[float, float]:
    """(value that scores 0%, value that scores 100%) of psnr, corner_px and iou."""
    if criterion["strictness"] == "custom":
        return criterion["zero_at"], criterion["full_at"]
    return STRICTNESS_POINTS[criterion["metric"]][criterion["strictness"]]


def _off_pct(criterion: dict, off: float) -> float:
    """Q164, Q168: full marks up to full% off the answer, 0 from zero% off, a straight line between."""
    full, zero = percent_band(criterion)
    return _ramp(off, zero, full)


def _json_number(value: float):
    return value if math.isfinite(value) else str(value)


def _number(value) -> Optional[float]:
    """A stored metric (reference results keep infinity as "inf"); None when there is none."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


# ---- structure (plan 28) ----


# Which input a wire goes into changes what these make, so there it is part of the edge.
_ORDERED_INPUTS = frozenset({"fourier-combine"})


def _shape(workflow: Optional[dict]) -> tuple[Counter, Counter]:
    workflow = workflow or {}
    types = {node["id"]: node["type"] for node in workflow.get("nodes") or []}
    edges = Counter(
        (
            types[edge["source"]], types[edge["target"]],
            edge.get("targetHandle") if types[edge["target"]] in _ORDERED_INPUTS else None,
        )
        for edge in workflow.get("edges") or []
        if edge.get("source") in types and edge.get("target") in types
    )
    return Counter(types.values()), edges


def structure_pct(answer_workflow: dict, learner_workflow: dict) -> float:
    """Mean of the matching node types (counted per type) and the matching "type -> type" edges.
    Each share is of the larger graph, so adding nodes of every type does not earn 100."""
    answer, learner = _shape(answer_workflow), _shape(learner_workflow)
    if not answer[0] or answer_workflow.get(NO_ANSWER):
        return 0.0
    shares = [
        sum((want & got).values()) / max(sum(want.values()), sum(got.values()))
        for want, got in zip(answer, learner)
        if want or got
    ]
    return _clamp(sum(shares) / len(shares) * 100)


# ---- which picture went in ----


# Labs on these ask which picture goes into a node, not only what comes out: otherwise the clean
# original through a Notch Filter, or an already blurred picture through a filter that removes
# nothing, scores like the real work. A criterion is under this rule when the answer feeds its node
# through one of them (or it is one of them).
_FED_AS_ANSWERED = frozenset({
    "fourier-spectrum", "frequency-filter", "notch-filter", "fourier-combine", "gaussian-convolution",
})


def _wiring(workflow: Optional[dict]) -> tuple[dict, dict]:
    """({id: node}, {id: the ids feeding it}), of two wires into one input the first, as the runner takes it."""
    nodes = {node["id"]: node for node in (workflow or {}).get("nodes") or []}
    inputs: dict = {}
    for edge in (workflow or {}).get("edges") or []:
        if edge.get("source") in nodes and edge.get("target") in nodes:
            inputs.setdefault(edge["target"], {}).setdefault(edge.get("targetHandle"), edge["source"])
    return nodes, {key: list(by_handle.values()) for key, by_handle in inputs.items()}


def _files(node: dict) -> set:
    """The lesson files an Image Input reads, in the order workflow_runner._image_input takes them:
    one for the nodes, one for PSNR and SSIM."""
    payload = (node.get("data") or {}).get("payload") or {}
    result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
    reference = result.get("image") or payload.get("path") or payload.get("url")
    preview = result.get("preview") or payload.get("result_image_url") or payload.get("url") or reference
    return {_asset_id_in(value) for value in (reference, preview) if isinstance(value, str)}


def _types_through(node_id: str, wiring: tuple) -> set:
    nodes, inputs = wiring
    types = {nodes[node_id]["type"]}
    for source in inputs.get(node_id, []):
        types |= _types_through(source, wiring)
    return types


def _fed_like(mine: str, theirs: str, learner: tuple, answer: tuple) -> bool:
    """Whether the learner's node gets its pictures the way the answer's node does, in any order of
    its inputs. One more step of the same type (a second Notch Filter after the first) is allowed."""
    node, wanted = learner[0][mine], answer[0][theirs]
    if node["type"] != wanted["type"]:
        return False
    if node["type"] == "image-input":
        return _files(node) == _files(wanted)
    got, want = learner[1].get(mine, []), answer[1].get(theirs, [])
    if len(got) == 1 and learner[0][got[0]]["type"] == node["type"] and _fed_like(got[0], theirs, learner, answer):
        return True
    return len(got) == len(want) and any(
        all(_fed_like(a, b, learner, answer) for a, b in zip(got, order)) for order in permutations(want)
    )


def _wrongly_fed(criterion: dict, answer_workflow, learner_workflow, outputs) -> set:
    """Ids of the learner's results this criterion may not score. outputs holds only nodes that
    ran, so their wires have no loop."""
    node_type, answer = criterion["node_type"], _wiring(answer_workflow)
    wanted = [
        key for key, node in answer[0].items()
        if node["type"] == node_type and criterion.get("node_id") in (None, key)
    ]
    if not any(_types_through(key, answer) & _FED_AS_ANSWERED for key in wanted):
        return set()
    learner = _wiring(learner_workflow)
    return {
        key for key, output in outputs.items()
        if output.node_type == node_type and key in learner[0]
        and not any(_fed_like(key, theirs, learner, answer) for theirs in wanted)
    }


# ---- pictures, masks, matrices ----


def _read(path: Optional[str]):
    image = cv2.imread(path, cv2.IMREAD_UNCHANGED) if path else None
    return None if image is None else psnr_adapter._drop_alpha(image)


def _luma(path: Optional[str]):
    image = _read(path)
    try:
        return None if image is None else psnr_adapter._to_luma(image)
    except (ValueError, cv2.error):
        return None


def _mask(path: Optional[str]):
    image = _read(path)
    if image is None:
        return None
    return ((image if image.ndim == 2 else image.max(axis=2)) > 0).astype(np.uint8)


def _same_size(image, reference, interpolation, warning: str):
    if image.shape == reference.shape:
        return image, None
    size = (reference.shape[1], reference.shape[0])
    return cv2.resize(image, size, interpolation=interpolation), warning


def _psnr_value(image, reference) -> float:
    image, reference = psnr_adapter._to_same_dtype(image, reference)
    mse = psnr_adapter._compute_mse(image, reference)
    if mse == 0:
        return math.inf
    peak = psnr_adapter._pick_R_strict(image)
    return float(10 * np.log10(peak * peak / mse))


def _corners(metrics: dict, node_type: str, width: float, height: float):
    """Where the node's matrix puts the 4 corners; None when the matrix cannot be used."""
    try:
        matrix = np.array(metrics.get(MATRIX_KEYS[node_type]), dtype=float)
    except (KeyError, TypeError, ValueError):
        return None
    if matrix.shape == (2, 3):
        matrix = np.vstack([matrix, [0.0, 0.0, 1.0]])
    if matrix.shape != (3, 3) or not np.isfinite(matrix).all() or np.linalg.matrix_rank(matrix) < 3:
        return None
    points = np.array([[0, 0, 1], [width, 0, 1], [width, height, 1], [0, height, 1]], dtype=float) @ matrix.T
    with np.errstate(divide="ignore", invalid="ignore"):
        moved = points[:, :2] / points[:, 2:]
    return moved if np.isfinite(moved).all() else None


# ---- values ----


def _value(metrics: dict, node_type: str) -> float:
    if node_type == "detection-evaluation":
        tp, fp, fn = (_number(metrics.get(key)) for key in ("tp", "fp", "fn"))
        if None in (tp, fp, fn):
            raise _Unscored(NO_BOX_COUNTS)
        total = 2 * tp + fp + fn
        return 2 * tp / total if total else 0.0
    value = _number(metrics.get(VALUE_KEYS.get(node_type)))
    if value is None:
        raise _Unscored(NO_MAP if node_type == "yolo-train" else NO_VALUE)
    return value


def _count(metrics: dict, node_type: str) -> float:
    key = "num_inliers" if node_type.endswith("matcher") else "num_keypoints"
    value = _number(metrics.get(key))
    if value is None or not math.isfinite(value):
        raise _Unscored(NO_COUNT)
    return value


def _count_pct(criterion: dict, value: float, target: float, one_sided: bool) -> tuple[float, Optional[str]]:
    """Q79: full_at/zero_at are differences in percent. Q80: against a number only a shortfall counts.
    Q164 (PERCENT_CRITERIA): against the answer, the group's numbers; more and fewer both count."""
    if one_sided and (value >= target or target <= 0):
        return (100.0 if value >= target else 0.0), None
    if target == 0:
        return (100.0 if value == 0 else 0.0), ZERO_COUNT
    if schemas.PERCENT_CRITERIA and not one_sided:
        return _off_pct(criterion, abs(value - target) / abs(target) * 100), None
    difference = (target - value if one_sided else abs(value - target)) / abs(target) * 100
    if criterion["strictness"] == "custom":
        full, zero = criterion["full_at"], criterion.get("zero_at")
    else:
        level = criterion["strictness"]
        full = _tolerance(criterion["node_type"]) if level == "normal" else STRICTNESS_COUNT_PCT[level]
        if level == "lenient":
            full = MATCHER_LENIENT.get(criterion["node_type"], full)
        zero = None
        if one_sided:  # Q80: 100% only from the number itself, 0% at twice the tolerance below it
            full, zero = 0, 2 * full
    return _ramp(difference, 2 * full if zero is None else zero, full), None


def _ratio_pct(criterion: dict, value: float, target: float, one_sided: bool) -> tuple[float, Optional[str]]:
    """Q81: full_at/zero_at are times the reference. Better than the reference is never marked down.
    Q164 (PERCENT_CRITERIA): against the answer, percent short of it."""
    higher = criterion["kind"] == "higher"
    if math.isinf(value) or math.isinf(target):  # PSNR of identical pictures
        good = value >= target if higher else value <= target
        return (100.0 if good else 0.0), None
    if schemas.PERCENT_CRITERIA and not one_sided:
        # A percent of a reference <= 0 means nothing: the same numbers as absolute differences.
        short = max(0.0, target - value if higher else value - target)
        off = short / (target if target > 0 else 1) * 100
        return _off_pct(criterion, off), None if target > 0 else ZERO_REFERENCE
    if criterion["strictness"] == "custom":
        zero, full = criterion["zero_at"], criterion["full_at"]
    else:
        factor = STRICTNESS_RATIO[criterion["kind"]][criterion["strictness"]]
        zero = 1 + RATIO_ZERO_SPAN * (factor - 1)
        full = 1.0 if one_sided else factor
    if target > 0:
        return _ramp(value, target * zero, target * full), None
    # A factor of a reference <= 0 means nothing: the same gaps as absolute differences.
    return _ramp(value, target + zero - 1, target + full - 1), ZERO_REFERENCE


# ---- one criterion ----


def _reference_node(criterion: dict, answer_workflow: Optional[dict], reference: Optional[dict]) -> dict:
    """The answer's result of the criterion's node (Q149). Without node_id: of its node type, a
    final one (as _final_results sees it) first."""
    nodes = (answer_workflow or {}).get("nodes") or []
    if criterion.get("node_id"):
        nodes = [node for node in nodes if node["id"] == criterion["node_id"]]
    finals = _final_results(answer_workflow) if nodes else []
    kept = (reference or {}).get("nodes") or {}
    for group in (finals, nodes):
        for node in group:
            if node["type"] == criterion["node_type"] and node["id"] in kept:
                return kept[node["id"]]
    raise GradingError(NO_REFERENCE)


def _reference_file(node: dict, *names: str) -> str:
    for name in names:
        key = (node.get("files") or {}).get(name)
        if key:
            try:
                return utils_io.storage_path(key)
            except ValueError:
                break
    raise GradingError(NO_REFERENCE)


def reference_problem(criterion: dict, answer_workflow, reference) -> Optional[str]:
    """What a 0 or missing answer number does to the marks, for the instructor only; None
    when the number is usable, when the criterion compares pictures, masks or matrices, or
    when it weighs 0 and so changes no mark."""
    if criterion["metric"] not in ("count_pct", "ratio") or not criterion["weight"]:
        return None
    read = _count if criterion["metric"] == "count_pct" else _value
    try:
        node = _reference_node(criterion, answer_workflow, reference)
        value = read(node.get("metrics") or {}, criterion["node_type"])
    except (GradingError, _Unscored):
        # grade() raises GradingError for any learner who has this node type.
        return f"เฉลยไม่มีค่าอ้างอิงของเกณฑ์นี้ งานที่มีโหนดชนิดนี้จะตรวจไม่สำเร็จ {_FIX_REFERENCE}"
    if value != 0:
        return None
    if criterion["metric"] == "count_pct":
        effect = "เฉพาะงานที่ได้ 0 เท่านั้นที่ได้คะแนนเต็มข้อนี้"
    else:  # asked of the scorer itself: a custom strictness need not give full marks
        pct = _ratio_pct(criterion, 0.0, 0.0, False)[0]
        effect = f"งานที่ได้ 0 ก็ได้{'คะแนนเต็ม' if pct == 100 else f' {pct:g}% ของ'}ข้อนี้"
    return f"ค่าอ้างอิงของเกณฑ์นี้เป็น 0 {effect} {_FIX_REFERENCE}"


def _scorer(criterion: dict, answer_workflow, reference, open_target) -> Callable[[NodeOutput], tuple]:
    """Load what the criterion compares with, once; return (learner node) -> (pct, raw, warning)."""
    metric, source, node_type = criterion["metric"], criterion["source"], criterion["node_type"]
    node = _reference_node(criterion, answer_workflow, reference) if source == "answer" else None

    if metric in ("psnr", "iou"):
        load, missing = (_luma, NO_PICTURE) if metric == "psnr" else (_mask, NO_MASK)
        if source == "target_file":
            try:
                path = open_target(criterion["target_asset_id"])
            except Exception as exc:
                raise GradingError(BAD_TARGET) from exc
        else:
            path = _reference_file(node, *(("preview", "image") if metric == "psnr" else ("mask",)))
        wanted = load(path)
        if wanted is None:
            raise GradingError(BAD_TARGET if source == "target_file" else NO_REFERENCE)

        def compare(output: NodeOutput):
            got = load((output.preview_path or output.image_path) if metric == "psnr" else output.mask_path)
            if got is None:
                raise _Unscored(missing)
            if metric == "psnr":
                got, warning = _same_size(got, wanted, cv2.INTER_AREA, RESIZED_PICTURE)
                raw = _psnr_value(got, wanted)
                pct = 100.0 if math.isinf(raw) else _ramp(raw, *_points(criterion))
            else:
                got, warning = _same_size(got, wanted, cv2.INTER_NEAREST, RESIZED_MASK)
                union = int(np.logical_or(got, wanted).sum())
                raw = float(np.logical_and(got, wanted).sum() / union) if union else 1.0
                if schemas.PERCENT_CRITERIA and source == "answer":
                    pct = _off_pct(criterion, 100 - raw * 100)
                else:
                    pct = _ramp(raw, *_points(criterion))
            return pct, _json_number(raw), warning

        return compare

    if metric == "corner_px":
        metrics = node.get("metrics") or {}
        width, height = _number(metrics.get("source_width")), _number(metrics.get("source_height"))
        wanted = _corners(metrics, node_type, width, height) if width and height else None
        if wanted is None:
            raise GradingError(NO_REFERENCE)

        def distance(output: NodeOutput):
            got = _corners(output.metrics, node_type, width, height)
            if got is None:
                raise _Unscored(BAD_MATRIX)
            raw = float(np.linalg.norm(got - wanted, axis=1).mean())
            if schemas.PERCENT_CRITERIA:
                return _off_pct(criterion, raw / max(width, height) * 100), _json_number(raw), None
            return _ramp(raw, *_points(criterion)), _json_number(raw), None

        return distance

    read = _count if metric == "count_pct" else _value
    rate = _count_pct if metric == "count_pct" else _ratio_pct
    one_sided = source == "number"
    if one_sided:
        target = float(criterion["target_value"])
    else:
        try:
            target = read(node.get("metrics") or {}, node_type)
        except _Unscored as exc:
            raise GradingError(NO_REFERENCE) from exc

    def measure(output: NodeOutput):
        value = read(output.metrics, node_type)
        pct, warning = rate(criterion, value, target, one_sided)
        return pct, _json_number(value), warning

    return measure


def _learner_nodes(criterion: dict, answer_workflow, learner_workflow: dict, outputs, failures) -> tuple:
    """(ids of the learner's nodes a criterion may score, ids of its type left unconnected).

    Every connected node of its type; with node_id (Q149) only that node's counterpart: the same
    id, else the k-th of the type to the answer's k-th, among those no id pairs off, one that ran
    first (Q185). A node not fully connected (Q184) is never scored: it is only named in a reason."""
    node_type, node_id = criterion["node_type"], criterion.get("node_id")

    def ids(workflow) -> list[str]:
        types = {node["id"]: node["type"] for node in (workflow or {}).get("nodes") or []}
        return [key for key in node_order(workflow or {}) if types[key] == node_type]

    every = ids(learner_workflow)
    loose = [key for key in every if key in failures and failures[key].unconnected]
    mine = [key for key in every if key not in loose]
    if not node_id:
        return mine, loose
    wanted = ids(answer_workflow)
    if node_id not in wanted:
        return mine, loose  # the answer lost the node: _reference_node says so
    if node_id not in mine:
        left = [key for key in wanted if key not in mine]
        spare = sorted((key for key in mine if key not in wanted), key=lambda key: key not in outputs)
        index = left.index(node_id)
        return spare[index:index + 1], loose
    return [node_id], loose


def _learner_outputs(criterion: dict, nodes: list[str], outputs) -> list[NodeOutput]:
    """The results of those nodes, the best one counting; without node_id every result of the type."""
    if not criterion.get("node_id"):
        return [output for output in outputs.values() if output.node_type == criterion["node_type"]]
    return [outputs[key] for key in nodes if key in outputs]


def _grade_one(
    criterion: dict, structure, answer_workflow, learner_workflow, outputs, failures, reference, open_target,
) -> dict:
    result = {key: criterion[key] for key in ("id", "kind", "metric", "weight")}
    result.update(pct=0.0, raw=None, reason=None, warning=None)
    if criterion["kind"] == "structure":
        if structure is None:
            result["reason"] = NO_ANSWER_STRUCTURE
        else:
            result.update(pct=structure, raw=structure)
        return result
    if criterion["kind"] == "bbox":
        result["reason"] = NOT_SUPPORTED
        return result
    wrong = _wrongly_fed(criterion, answer_workflow, learner_workflow, outputs)
    outputs = {key: output for key, output in outputs.items() if key not in wrong}
    nodes, loose = _learner_nodes(criterion, answer_workflow, learner_workflow, outputs, failures)
    found = _learner_outputs(criterion, nodes, outputs)
    if not found:
        lost = next((failures[key] for key in nodes + loose if key in failures), None)
        if wrong:
            result["reason"] = WRONG_SOURCE
        elif lost is None:
            result["reason"] = f"ไม่พบโหนด {criterion['node_type']} ในงาน"
        else:  # Q177: "reason" is the instructor's; the learner gets the second one
            result["reason"] = f"โหนด {lost.name}: {lost.cause}"
            result["learner_reason"] = f"โหนด {lost.kind}: {lost.cause if lost.safe else NODE_FAILED}"
        return result
    best, reason = None, None
    try:
        score = _scorer(criterion, answer_workflow, reference, open_target)
        for output in found:
            try:
                scored = score(output)
            except _Unscored as exc:
                reason = str(exc)
                continue
            if best is None or scored[0] > best[0]:
                best = scored
    except GradingError as exc:
        if criterion["weight"]:  # the manager has to know which one (grading_runner.CRITERIA_FAILURE)
            raise GradingError(f"เกณฑ์ {criterion['id']}: {exc}") from exc
        result["reason"] = str(exc)
        return result
    if best is None:
        result["reason"] = reason
    else:
        result.update(pct=best[0], raw=best[1], warning=best[2])
    return result


def _weighted(items: list[dict]) -> Optional[float]:
    total = sum(item["weight"] for item in items)
    return _clamp(sum(item["weight"] * item["pct"] for item in items) / total) if total else None


def grade(
    *,
    criteria: list[dict],
    score_bands,
    max_score,
    answer_workflow: Optional[dict],
    learner_workflow: dict,
    outputs: dict[str, NodeOutput],
    reference: Optional[dict],
    open_target: Callable[[int], str],
    failures: Optional[dict[str, NodeFailure]] = None,
) -> dict:
    """criteria as lesson_activities._criteria gives them; reference is activity.reference_results;
    open_target(asset_id) gives the path of a target file. Raises GradingError."""
    has_answer = bool((answer_workflow or {}).get("nodes")) and not answer_workflow.get(NO_ANSWER)
    structure = structure_pct(answer_workflow, learner_workflow) if has_answer else None
    results = [
        _grade_one(item, structure, answer_workflow, learner_workflow, outputs, failures or {}, reference, open_target)
        for item in criteria
    ]
    shape = [item for item in results if item["kind"] == "structure"]
    total = _weighted(results) or 0.0
    bands, maximum = _effective_bands(score_bands, max_score)
    score = next((points for low, points in sorted(bands, reverse=True) if total >= low), 0)
    return {
        "structure_pct": _weighted(shape),
        "result_pct": _weighted([item for item in results if item["kind"] != "structure"]),
        "total_pct": total,
        "score": float(score),
        "max_score": maximum,
        "criteria": results,
    }
