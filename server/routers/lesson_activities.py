"""The Lab of a lesson (todo T3): a private answer workflow and what learners get from it.

A learner must never receive anything about a hidden node of the answer, so the learner
view is built field by field (_learner_view) and never by removing fields from the
manager view.
"""
import copy
import hashlib
import heapq
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from ..auth import optional_active_user, require_active_user, utc_now
from ..database import get_db
from ..models import (
    Course,
    Lesson,
    LessonActivity,
    LessonAnswerVersion,
    LessonAsset,
    LessonDraft,
    Submission,
    Template,
    User,
)
from ..node_catalog import LESSON_NODE_TYPES, TRAINING_NODE_TYPES
from .. import schemas
from ..schemas import (
    KIND_METRICS,
    NODE_RESULT_KIND,
    PCT_BANDS,
    PCT_GROUP,
    ActivityAnswerUpdate,
    ActivityDeleted,
    ActivityHint,
    ActivityHintRequest,
    ActivityLearnerView,
    ActivityManagerView,
    ActivityUpdate,
    AnswerHistoryView,
    AnswerTemplateSaveResult,
    AnswerTemplateUpdate,
    AnswerTemplateView,
    AnswerVersionView,
    Criterion,
    DraftUpdate,
    DraftView,
    LearnerCriterion,
    LessonAssetPublic,
    ReferenceFileKeep,
    ReferenceOutput,
    percent_form,
)
from .courses import (
    _active_enrollment,
    _add_audit,
    _can_manage,
    _get_visible_lesson,
    _lock_managed_lesson,
    _require_managed_course,
    _touch,
)
from .templates import _template_query


router = APIRouter(prefix="/api/lessons/{lesson_id}/activity", tags=["lesson-activities"])
# A sibling of the router above: the Template that is a lesson's answer (todo T3b), not the
# activity record itself. Kept in this file because it shares answer_from_workflow and the
# same manager-only access rule.
answer_template_router = APIRouter(prefix="/api/lessons/{lesson_id}/answer-template", tags=["lesson-activities"])
# The learner's own working copy of the Lab (todo T5), keyed by the signed-in user: there is
# no user id in the URL, so nobody can ask for another person's draft.
draft_router = APIRouter(prefix="/api/lessons/{lesson_id}/draft", tags=["lesson-activities"])

MAX_DRAFT_BYTES = 1024 * 1024

# An input file of a lesson answer must be one of that lesson's own files, never a path the
# client can point anywhere: only this shape is accepted.
_ASSET_FILE_URL = re.compile(r"^/api/lesson-assets/(\d+)/file$")

# Used while the instructor has set nothing (plan items 7, 9 and 26).
DEFAULT_SCORE_BANDS = [[85, 10], [70, 8], [50, 5]]
DEFAULT_MAX_SCORE = 10
DEFAULT_WEIGHTS = {"structure": 40, "result": 60}
DEFAULT_TOLERANCE = 10
TRAINING_TOLERANCE = 15
MATCHER_TOLERANCE = {"flannmatcher": 25}

# Strictness presets of a criterion (spec table "ความเข้มงวด"); grading (T9) reads them.
# With schemas.PERCENT_CRITERIA on (off since Q170), PCT_BANDS replaces these against the answer; a target
# file, a typed number and the image kind keep using them.
# Trial values: they need testing on sample work before real marks depend on them.
# (value that scores 0%, value that scores 100%)
STRICTNESS_POINTS = {
    "psnr": {"lenient": (15, 30), "normal": (20, 40), "strict": (25, 45)},
    "corner_px": {"lenient": (40, 10), "normal": (20, 5), "strict": (10, 2)},
    "iou": {"lenient": (0.3, 0.7), "normal": (0.5, 0.85), "strict": (0.6, 0.95)},
}
# count_pct: allowed difference in percent. Normal is _tolerance(node_type): 10, FLANN 25, training 15.
STRICTNESS_COUNT_PCT = {"lenient": 20, "strict": 5}
# Q171: FLANN is normally 25%, so its lenient level cannot be the 20 of the others.
MATCHER_LENIENT = {"flannmatcher": 40}
# ratio: factor of the reference value, "at least" for higher-is-better, "at most" for lower.
STRICTNESS_RATIO = {
    "higher": {"lenient": 0.8, "normal": 0.9, "strict": 0.95},
    "lower": {"lenient": 1.2, "normal": 1.1, "strict": 1.05},
}
SECOND_ROUND_KINDS = {"bbox"}  # spec "ลำดับการทำ": never created from an answer yet
# answer_workflow of a Lab that has no answer: one empty input, and this mark.
NO_ANSWER = "no_answer"
MAX_CRITERIA = 20  # ActivityUpdate.criteria
NO_RESULT_WARNING = "เฉลยนี้ไม่มีโหนดผลลัพธ์ที่ระบบตั้งเกณฑ์ให้ได้ ตอนนี้ตรวจจากโครงสร้างอย่างเดียว กรุณาเพิ่มเกณฑ์เอง"
EPOCH_ALLOWANCE = 1.15
# What /api/detection/train/start uses when a YOLO Train node carries no epochs of its own.
SERVER_DEFAULT_EPOCHS = 10

HIDDEN, LOCKED, EDITABLE = "hidden", "locked", "editable"

# ผู้ใช้ตัดสินใจเมื่อ 1 ธ.ค. 2569 ว่าผู้เรียนใช้ได้ทุกโหนดใน Lab ของบท (ไม่ให้ผู้สอนเลือกคลัง) ตั้งเป็น True เพื่อเปิดกลับ:
# ผู้เรียนจะเพิ่มได้เฉพาะชนิดใน allowed_node_types ของ activity ซึ่งยังเก็บและรับผ่าน PUT ไว้ตามเดิม
LESSON_LIBRARY_RESTRICTED: bool = False


def _allowed_types(activity: LessonActivity) -> list[str]:
    """ชนิดโหนดที่ผู้เรียนเพิ่มเองได้: ทุกชนิดของ Lab ของบท หรือเฉพาะที่ผู้สอนเลือกเมื่อเปิดจำกัดคลัง"""
    if not LESSON_LIBRARY_RESTRICTED:
        return sorted(LESSON_NODE_TYPES)
    return activity.allowed_node_types

# data.payload of a node mixes what the user set with what a run produced. Only these keys
# are copied into an answer: the settings, and the inputs a node cannot run without.
SETTING_KEYS = ("params",)
INPUT_KEYS = {
    "image-input": ("name", "url", "path", "width", "height"),
    "multi-image-input": ("dataset_images",),
    "model-input": ("name", "model_path"),
    "yolo-dataset": ("annotations_by_image", "class_names"),
    "classification-evaluation": ("evaluation_input_mode", "evaluation_input", "evaluation_input_name"),
}


def _unsupported(message: str, types: list[str] | None = None) -> HTTPException:
    detail: dict = {"message": message}
    if types is not None:
        detail["unsupported_types"] = types
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


def _invalid_input_refs(message: str, refs: list[dict]) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={"message": message, "invalid_refs": refs},
    )


MAX_JOB_ID = 64


def _carry_job_id(source: dict, target: dict) -> None:
    """A learner's YOLO Train node keeps the id of its training job, nothing else of the progress:
    grading finds their model by it (training_job_resolver checks owner, lesson and status).
    Only drafts: an answer is trimmed by _answer_node and never has one."""
    data = source.get("data")
    payload = data.get("payload") if isinstance(data, dict) else None
    progress = payload.get("training_progress") if isinstance(payload, dict) else None
    job_id = progress.get("job_id") if isinstance(progress, dict) else None
    if source["type"] == target["type"] == "yolo-train" and isinstance(job_id, str) and 0 < len(job_id) <= MAX_JOB_ID:
        target["data"].setdefault("payload", {})["training_progress"] = {"job_id": job_id}


def _answer_node(node: dict) -> dict:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
    kept = {key: payload[key] for key in INPUT_KEYS.get(node["type"], ()) if key in payload}
    # The Lab reads and writes payload.params; data.params is the older place some nodes
    # still fall back to, and the runners that do read payload.params first.
    params = payload.get("params") if isinstance(payload.get("params"), dict) else data.get("params")
    if isinstance(params, dict):
        kept["params"] = params
    new_data: dict = {"payload": kept}
    if isinstance(data.get("label"), str):
        new_data["label"] = data["label"]
    result = {"id": node["id"], "type": node["type"], "data": new_data}
    if isinstance(node.get("position"), dict):
        result["position"] = node["position"]
    return copy.deepcopy(result)  # the template's own workflow is never shared or changed


def answer_from_workflow(workflow: dict) -> dict:
    """A clean copy of a template workflow: settings and inputs, nothing a run produced."""
    nodes = workflow.get("nodes") if isinstance(workflow, dict) else None
    if not isinstance(nodes, list) or not nodes:
        raise _unsupported("Template นี้ไม่มีโหนด ใช้เป็นเฉลยไม่ได้")
    if not all(
        isinstance(node, dict) and isinstance(node.get("id"), str) and node["id"] and isinstance(node.get("type"), str)
        for node in nodes
    ) or len({node["id"] for node in nodes}) != len(nodes):
        raise _unsupported("Template นี้มีโหนดที่ข้อมูลไม่ครบหรือ id ซ้ำกัน")
    unknown = sorted({node["type"] for node in nodes} - set(LESSON_NODE_TYPES))
    if unknown:
        raise _unsupported(f"Template นี้มีชนิดโหนดที่ใช้ใน Lab ของบทไม่ได้: {', '.join(unknown)}", unknown)
    ids = {node["id"] for node in nodes}
    edges = [
        copy.deepcopy({key: edge[key] for key in ("id", "source", "target", "sourceHandle", "targetHandle") if key in edge})
        for edge in workflow.get("edges") or []
        if isinstance(edge, dict) and edge.get("source") in ids and edge.get("target") in ids
    ]
    return {"version": 1, "nodes": [_answer_node(node) for node in nodes], "edges": edges}


def input_refs_of(answer: dict) -> list[dict]:
    """Every input file an answer points at (todo T8 copies them into the lesson's own files).

    url is None for the Classification Evaluation file: its content sits in the workflow.
    """
    refs = []
    for node in answer["nodes"]:
        payload = node["data"]["payload"]

        def add(key: str, url: str | None) -> None:
            refs.append({"node_id": node["id"], "key": key, "url": url})

        if node["type"] == "image-input":
            for key in ("url", "path"):
                value = payload.get(key)
                if isinstance(value, str) and value and not any(
                    ref["node_id"] == node["id"] and ref["url"] == value for ref in refs
                ):
                    add(key, value)
        elif node["type"] == "multi-image-input":
            images = payload.get("dataset_images")
            for index, image in enumerate(images if isinstance(images, list) else []):
                value = (image.get("url") or image.get("path")) if isinstance(image, dict) else None
                if isinstance(value, str) and value:
                    add(f"dataset_images[{index}]", value)
        elif node["type"] == "classification-evaluation" and payload.get("evaluation_input") is not None:
            add("evaluation_input", None)
    return refs


def _check_asset_refs(db: Session, lesson_id: int, answer: dict) -> list[dict]:
    """[{node_id, key}] of every input reference that is not a live file of this lesson (T3b)."""
    live_ids = set(
        db.scalars(select(LessonAsset.id).where(LessonAsset.lesson_id == lesson_id, LessonAsset.deleted_at.is_(None)))
    )

    def is_live(url: str | None) -> bool:
        match = _ASSET_FILE_URL.fullmatch(url or "")
        return bool(match) and int(match.group(1)) in live_ids

    invalid = [
        {"node_id": ref["node_id"], "key": ref["key"]}
        for ref in input_refs_of(answer)
        if ref["url"] is not None and not is_live(ref["url"])  # classification-evaluation: data is inline
    ]
    for node in answer["nodes"]:
        if node["type"] != "yolo-dataset":
            continue
        for key in node["data"]["payload"].get("annotations_by_image") or {}:
            if not is_live(key):
                invalid.append({"node_id": node["id"], "key": f"annotations_by_image[{key}]"})
    return invalid


def _tolerance(node_type: str) -> float:
    if node_type in TRAINING_NODE_TYPES:
        return TRAINING_TOLERANCE
    return MATCHER_TOLERANCE.get(node_type, DEFAULT_TOLERANCE)


def _epoch_limit(answer: dict) -> int | None:
    for node in answer["nodes"]:
        if node["type"] != "yolo-train":
            continue
        epochs = node["data"]["payload"].get("params", {}).get("epochs")
        if epochs in (None, ""):
            epochs = SERVER_DEFAULT_EPOCHS
        try:
            epochs = int(epochs)
        except (TypeError, ValueError):
            return None
        percent = round(EPOCH_ALLOWANCE * 100)
        return -(-epochs * percent // 100)  # ceil in whole numbers: no float rounding
    return None


def _has_answer(activity: LessonActivity) -> bool:
    return not activity.answer_workflow.get(NO_ANSWER)


def _final_results(answer: dict) -> list[dict]:
    """The scored nodes of an answer with no other scored node downstream: its final results.
    yolo-train is always one: what it passes on is the model, never its mAP."""
    scored = {
        node["id"] for node in answer["nodes"]
        if NODE_RESULT_KIND.get(node["type"]) not in (None, *SECOND_ROUND_KINDS)
    }
    targets: dict[str, list[str]] = {}
    for edge in answer["edges"]:
        targets.setdefault(edge["source"], []).append(edge["target"])

    def leads_to_scored(start: str) -> bool:
        seen, todo = {start}, [start]
        while todo:
            for target in targets.get(todo.pop(), []):
                if target in seen:
                    continue
                if target in scored:
                    return True
                seen.add(target)
                todo.append(target)
        return False

    return [
        node for node in answer["nodes"]
        if node["id"] in scored and (node["type"] == "yolo-train" or not leads_to_scored(node["id"]))
    ]


def _share(total: int, count: int) -> list[int]:
    return [total // count + (1 if index < total % count else 0) for index in range(count)]


def node_order(workflow: dict) -> list[str]:
    """Node ids in the one order that numbers nodes of a type (Q152) and pairs a learner's with
    the answer's (Q149): after what feeds them, then top to bottom, left to right."""
    def number(value) -> float:
        return value if isinstance(value, (int, float)) else 0

    keys = {}
    for node in workflow.get("nodes") or []:
        position = node.get("position") if isinstance(node.get("position"), dict) else {}
        keys[node["id"]] = (number(position.get("y")), number(position.get("x")), node["id"])
    targets: dict[str, list[str]] = {}
    waiting = dict.fromkeys(keys, 0)
    for edge in workflow.get("edges") or []:
        if edge.get("source") in keys and edge.get("target") in keys:
            targets.setdefault(edge["source"], []).append(edge["target"])
            waiting[edge["target"]] += 1
    ready = [keys[node_id] for node_id, count in waiting.items() if not count]
    heapq.heapify(ready)
    order = []
    while ready:
        node_id = heapq.heappop(ready)[2]
        order.append(node_id)
        for target in targets.get(node_id, []):
            waiting[target] -= 1
            if not waiting[target]:
                heapq.heappush(ready, keys[target])
    return order + [key[2] for key in sorted(keys.values()) if key[2] not in order]  # a loop


def _criteria_from_answer(
    answer: dict, existing: list[dict], structure_weight: int = 0, *, per_node: bool = True, changed: bool = True,
) -> list[dict]:
    """The criteria of this answer: existing ones it can still be scored by, plus one for each
    node they lack (Q133, Q150).

    A criterion with node_id stays while that node is in the answer with the same type; one without
    stays while its slot does: its kind, and for "higher" its node type too, as mAP, accuracy, F1,
    PSNR and SSIM are different quantities. The weight of a dropped one is shared among the result
    criteria on final nodes or already weighted (to structure when there is none). The others keep
    their id, weight and strictness.
    New ones name their node; those on nodes along the way weigh 0. Starting from nothing, the final
    nodes share what structure_weight leaves of 100. So do they when the answer changed and no result
    criterion weighed anything (Q146), structure then weighing 0.
    per_node=False is how an older activity without stored criteria is still read: one per slot.
    """
    def slot(kind: str, node_type: str | None) -> tuple:
        return kind, node_type if kind == "higher" else None

    types = {node["id"]: node["type"] for node in answer["nodes"]}
    finals = _final_results(answer)
    final_ids = {node["id"] for node in finals}
    final_types = {node["type"] for node in finals}
    # Every scored node, not only the final ones: a criterion the instructor put on a step stays.
    ordered = [node["type"] for node in [*finals, *answer["nodes"]] if node["type"] in NODE_RESULT_KIND]
    present = {slot(NODE_RESULT_KIND[node_type], node_type) for node_type in ordered}
    kept, freed = [], 0
    for item in existing:
        if item["kind"] != "structure":
            if item.get("node_id"):
                gone = types.get(item["node_id"]) != item["node_type"]
            else:
                gone = slot(item["kind"], item["node_type"]) not in present
            if gone:
                freed += item["weight"]
                continue
            if item["node_type"] not in types.values():  # the same kind of result from another node
                other = next(node_type for node_type in ordered if NODE_RESULT_KIND[node_type] == item["kind"])
                item = {**item, "node_type": other}
        kept.append(dict(item))

    def new_criterion(node: dict) -> dict:
        kind = NODE_RESULT_KIND[node["type"]]
        metric = "corner_px" if kind == "align" else next(iter(KIND_METRICS[kind]))
        return {"kind": kind, "metric": metric, "node_type": node["type"], "weight": 0}

    has_structure = any(item["kind"] == "structure" for item in kept)
    if per_node:
        named = {item.get("node_id") for item in kept}
        by_type = {item["node_type"] for item in kept if not item.get("node_id")}  # covers all of its type
        order = node_order(answer)
        lacking = [
            node for node in answer["nodes"]
            if NODE_RESULT_KIND.get(node["type"]) not in (None, *SECOND_ROUND_KINDS)
            and node["id"] not in named and node["type"] not in by_type
        ]
        lacking.sort(key=lambda node: (node["id"] not in final_ids, order.index(node["id"])))
        lacking = lacking[:max(0, MAX_CRITERIA - len(kept) - (not has_structure))]  # finals first
        lacking.sort(key=lambda node: order.index(node["id"]))
        added = []
        for node in lacking:
            item = new_criterion(node)
            if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", node["id"]):  # else it can only be scored by type
                item["node_id"] = node["id"]
            added.append(item)
    else:
        taken = {slot(item["kind"], item["node_type"]) for item in kept}
        slots: dict[tuple, dict] = {}
        for node in finals:
            key = slot(NODE_RESULT_KIND[node["type"]], node["type"])
            if key not in taken and key not in slots:
                slots[key] = new_criterion(node)
        added = list(slots.values())

    structure = None
    if not has_structure:
        structure = {"kind": "structure", "metric": "structure", "node_type": None, "weight": 0}
        added.append(structure)
    everything = [*kept, *added]
    results = [item for item in everything if item["kind"] not in ("structure", *SECOND_ROUND_KINDS)]

    def on_final(item: dict) -> bool:
        return item["node_id"] in final_ids if item.get("node_id") else item["node_type"] in final_types

    reshare = not existing or (changed and finals and not any(item["weight"] for item in results))
    if reshare:
        if existing:
            structure_weight = 0
        receivers = [item for item in results if on_final(item)]
        # Nothing to score (such as only YOLO Detect): structure takes all, and _warnings says so.
        structure_weight = structure_weight if receivers else 100
        for item, weight in zip(receivers, _share(100 - structure_weight, len(receivers)) if receivers else []):
            item["weight"] = weight
        next(item for item in everything if item["kind"] == "structure")["weight"] = structure_weight
    elif freed:
        receivers = [item for item in results if item["weight"] or on_final(item)]
        receivers = receivers or [item for item in everything if item["kind"] == "structure"]
        for item, extra in zip(receivers, _share(freed, len(receivers))):
            item["weight"] += extra

    used = {item["id"] for item in kept}
    result = kept
    for item in added:
        base = f"c-{item['kind']}"
        item_id, number = base, 2
        while item_id in used:
            item_id, number = f"{base}-{number}", number + 1
        used.add(item_id)
        result.append(Criterion(id=item_id, **item).model_dump())
    return result


def _criteria(activity: LessonActivity) -> list[dict]:
    """The stored criteria, or an older activity's weights and tolerances read as criteria."""
    if activity.criteria is not None:
        return activity.criteria
    answer = activity.answer_workflow
    criteria = _criteria_from_answer(answer, [], activity.weights.get("structure", 0), per_node=False)
    for item in criteria:
        if item["kind"] != "count":
            continue
        node = next(n for n in _final_results(answer) if n["type"] == item["node_type"])
        percent = activity.tolerances.get(node["id"])
        if percent is not None:  # the old "±percent" kept as this criterion's own numbers
            item.update(strictness="custom", full_at=float(percent), zero_at=float(percent) * 2 or 1.0)
    return criteria


# ---- the reference results of the answer (todo T8; server/reference_runner.py runs it) ----


def answer_fingerprint(activity: LessonActivity) -> str:
    """Reference results belong to the answer, not to the version (a criteria edit adds one)."""
    text = json.dumps([activity.answer_workflow, activity.input_refs], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def needs_reference(activity: LessonActivity) -> bool:
    # A structure criterion compares the graphs themselves: nothing has to run for it.
    return _has_answer(activity) and any(
        item["source"] == "answer" and item["kind"] != "structure" for item in _criteria(activity)
    )


def _forget_reference(activity: LessonActivity) -> dict | None:
    """Back to pending unless the stored results are this very answer's. Returns what was
    forgotten, so its files can be removed after the commit."""
    stored = activity.reference_results
    if activity.reference_status == "done" and (stored or {}).get("fingerprint") == answer_fingerprint(activity):
        return None
    activity.reference_status = "pending"
    activity.reference_results = None
    return stored


def _after_reference_change(activity: LessonActivity, forgotten: dict | None) -> None:
    """Call after the commit: remove the old files and queue the run when criteria need it."""
    from .. import reference_runner  # late: it imports this router

    reference_runner.delete_reference_files(forgotten)
    if activity.reference_status == "pending" and needs_reference(activity):
        reference_runner.submit(activity.id)


def _reference_outputs(activity: LessonActivity) -> list[ReferenceOutput]:
    """What a manager may keep as a lesson file. Never the storage keys or the values."""
    if activity.reference_status != "done":
        return []
    labels = {node["id"]: node["data"].get("label") or node["type"] for node in activity.answer_workflow["nodes"]}
    outputs = []
    for node_id, result in (activity.reference_results or {}).get("nodes", {}).items():
        files = result["files"]
        names = [name for name in ("image", "mask", "model") if name in files]
        if "mask" in names and files["mask"] == files.get("image"):
            names.remove("mask")  # otsu: its picture is the mask
        if names:
            outputs.append(ReferenceOutput(
                node_id=node_id, node_type=result["type"], label=labels.get(node_id, node_id), outputs=names,
            ))
    return outputs


def _wrong_node_refs(answer: dict, criteria: list[dict]) -> list[dict]:
    """Criteria whose node_id is not a node of the answer of their node_type."""
    types = {node["id"]: node["type"] for node in answer["nodes"]}
    return [item for item in criteria if item.get("node_id") and types.get(item["node_id"]) != item["node_type"]]


def _lost_node_criteria(activity: LessonActivity) -> list[dict]:
    """Weighted answer criteria whose node type the answer no longer has. Known from the answer
    itself, run or not. The warnings and the publish blocker both read this."""
    if not _has_answer(activity):
        return []  # courses.ANSWER_MISSING_BLOCKER speaks for these
    types = {node["type"] for node in activity.answer_workflow["nodes"]}
    lost_ids = {item["id"] for item in _wrong_node_refs(activity.answer_workflow, _criteria(activity))}
    return [
        item for item in _criteria(activity)
        if item["weight"] > 0 and item["source"] == "answer" and item["kind"] != "structure"
        and (item["node_type"] not in types or item["id"] in lost_ids)
    ]


def _warnings(activity: LessonActivity) -> list[str]:
    """Types of hidden answer nodes that learners cannot add, so cannot rebuild the answer,
    then one message for each weighted criterion whose node is gone from the answer, or whose
    reference value from the answer run is 0 or missing."""
    allowed = set(_allowed_types(activity))
    hidden = sorted(
        {
            node["type"]
            for node in activity.answer_workflow["nodes"]
            if activity.node_states.get(node["id"], HIDDEN) == HIDDEN and node["type"] not in allowed
        }
    )
    if not _has_answer(activity):
        return hidden
    from .. import grading  # late: it imports this router

    types = {node["type"] for node in activity.answer_workflow["nodes"]}
    lost = {item["id"] for item in _lost_node_criteria(activity)}
    messages = []
    criteria = _criteria(activity)
    if criteria and not _final_results(activity.answer_workflow) and not any(
        item["weight"] > 0 and item["kind"] not in ("structure", *SECOND_ROUND_KINDS) for item in criteria
    ):
        # The editor shows a warning under the criterion it names: structure, which now takes the weight.
        shown_at = next((item for item in criteria if item["kind"] == "structure"), criteria[0])
        messages.append(f"เกณฑ์ {shown_at['id']}: {NO_RESULT_WARNING}")
    for item in _criteria(activity):
        if item["source"] != "answer" or item["node_type"] is None:
            continue
        if item["id"] in lost:
            # bbox is not graded yet (it scores 0), so it makes no run fail.
            effect = "" if item["kind"] in SECOND_ROUND_KINDS else " งานที่มีโหนดชนิดนี้จะตรวจไม่สำเร็จ"
            messages.append(f"เกณฑ์ {item['id']}: เฉลยไม่มีโหนด {item['node_type']} แล้ว{effect}")
        elif item["node_type"] in types and activity.reference_status == "done":
            problem = grading.reference_problem(item, activity.answer_workflow, activity.reference_results)
            if problem:
                messages.append(f"เกณฑ์ {item['id']}: {problem}")
    return hidden + messages


def _effective_bands(score_bands: list | None, max_score: int | None) -> tuple[list, int]:
    return (
        score_bands if score_bands is not None else DEFAULT_SCORE_BANDS,
        max_score if max_score is not None else DEFAULT_MAX_SCORE,
    )


def _starter_workflow(activity: LessonActivity) -> dict:
    """Only the nodes the instructor shows, and the edges with both ends shown."""
    shown = {}
    for node in activity.answer_workflow["nodes"]:
        state = activity.node_states.get(node["id"], HIDDEN)
        if state in (LOCKED, EDITABLE):  # anything else, known or not, stays hidden
            node = copy.deepcopy(node)
            node["data"]["lesson_state"] = state
            shown[node["id"]] = node
    edges = []
    for edge in activity.answer_workflow["edges"]:
        if edge["source"] in shown and edge["target"] in shown:
            clean = {key: edge[key] for key in ("source", "target", "sourceHandle", "targetHandle") if key in edge}
            # A new id: one saved in a template could spell out other nodes.
            clean["id"] = f"lesson-edge-{len(edges) + 1}"
            edges.append(clean)
    return {"version": 1, "nodes": list(shown.values()), "edges": edges}


def _learner_view(activity: LessonActivity) -> ActivityLearnerView:
    bands, max_score = _effective_bands(activity.score_bands, activity.max_score)
    allowed, starter = _allowed_types(activity), _starter_workflow(activity)
    # A criterion names its node only when the learner already knows that kind of node.
    known_types = set(allowed) | {node["type"] for node in starter["nodes"]}
    return ActivityLearnerView(
        lesson_id=activity.lesson_id,
        version=activity.version,
        instructions_md=activity.instructions_md,
        instructions_html=activity.instructions_html,
        hint_count=len(activity.hints),
        allowed_node_types=allowed,
        starter_workflow=starter,
        epoch_limit=_epoch_limit(activity.answer_workflow),
        max_score=max_score,
        score_bands=bands,
        # Built field by field, like the rest of this view.
        criteria=[
            LearnerCriterion(
                id=item["id"], kind=item["kind"], metric=item["metric"], weight=item["weight"],
                node_type=item.get("node_type") if item.get("node_type") in known_types else None,
            )
            for item in _criteria(activity)
            if item["weight"] > 0  # one that marks nothing is none of the learner's business
        ],
    )


def _manager_view(activity: LessonActivity) -> ActivityManagerView:
    bands, max_score = _effective_bands(activity.score_bands, activity.max_score)
    return ActivityManagerView(
        lesson_id=activity.lesson_id,
        version=activity.version,
        source_template_id=activity.source_template_id,
        answer_copied_at=activity.answer_copied_at,
        answer_workflow=activity.answer_workflow,
        input_refs=activity.input_refs,
        node_states=activity.node_states,
        allowed_node_types=_allowed_types(activity),
        instructions_md=activity.instructions_md,
        instructions_html=activity.instructions_html,
        hints=activity.hints,
        weights=activity.weights,
        tolerances=activity.tolerances,
        effective_tolerances={
            node["id"]: activity.tolerances.get(node["id"], _tolerance(node["type"]))
            for node in activity.answer_workflow["nodes"]
        },
        score_bands=activity.score_bands,
        max_score=activity.max_score,
        effective_score_bands=bands,
        effective_max_score=max_score,
        timeout_minutes=activity.timeout_minutes,
        epoch_limit=_epoch_limit(activity.answer_workflow),
        reference_status=activity.reference_status,  # never the raw reference_results
        reference_needed=needs_reference(activity),
        # An answer saved before the server ran answers: nothing is queued until a manager asks.
        reference_idle=activity.reference_status == "pending" and activity.answer_set_by is None,
        reference_error=(activity.reference_results or {}).get("error") if activity.reference_status == "failed" else None,
        reference_outputs=_reference_outputs(activity),
        warnings=_warnings(activity),
        criteria=[percent_form(item) for item in _criteria(activity)] if schemas.PERCENT_CRITERIA else _criteria(activity),
        node_order=node_order(activity.answer_workflow),
        percent_criteria=schemas.PERCENT_CRITERIA,
        percent_bands=PCT_BANDS,
        percent_groups=PCT_GROUP,
        has_answer=_has_answer(activity),
        created_at=activity.created_at,
        updated_at=activity.updated_at,
    )


def _activity_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")


def _live_activity(db: Session, lesson_id: int) -> LessonActivity | None:
    return db.scalar(
        select(LessonActivity).where(LessonActivity.lesson_id == lesson_id, LessonActivity.deleted_at.is_(None))
    )


def _submission_count(db: Session, activity: LessonActivity | None) -> int:
    if activity is None:
        return 0
    return db.scalar(select(func.count(Submission.id)).where(
        Submission.activity_id == activity.id, Submission.deleted_at.is_(None)
    ))


def _managed(db: Session, lesson_id: int, user: User) -> tuple[Lesson, Course, LessonActivity]:
    # Also locks the course, so two edits of one activity cannot interleave.
    lesson, course, _ = _lock_managed_lesson(db, lesson_id, user)
    activity = _live_activity(db, lesson.id)
    if activity is None:
        raise _activity_not_found()
    return lesson, course, activity


def _audit(db: Session, user: User, request: Request, action: str, activity: LessonActivity, details: dict) -> None:
    _add_audit(
        db,
        actor_id=user.id,
        action=action,
        target_type="lesson_activity",
        target_id=activity.id,
        request=request,
        details=details,
    )


@router.get("", response_model=None)
def get_activity(
    lesson_id: int,
    user: User | None = Depends(optional_active_user),
    db: Session = Depends(get_db),
) -> ActivityManagerView | ActivityLearnerView:
    lesson, course = _get_visible_lesson(db, lesson_id, user)
    activity = _live_activity(db, lesson.id)
    if activity is not None:
        if _can_manage(user, course):
            return _manager_view(activity)
        if _active_enrollment(db, course.id, user) is not None:
            return _learner_view(activity)
    raise _activity_not_found()


def _new_activity(lesson_id: int, user: User, node_states: dict) -> LessonActivity:
    return LessonActivity(
        lesson_id=lesson_id,
        node_states=node_states,
        allowed_node_types=[],
        instructions_md="",
        instructions_html="",
        hints=[],
        weights=dict(DEFAULT_WEIGHTS),
        tolerances={},
        version=1,
        created_by=user.id,
    )


@router.post("", response_model=ActivityManagerView, status_code=status.HTTP_201_CREATED)
def create_activity_without_answer(
    lesson_id: int,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """A Lab with no answer: learners start from one empty input; criteria come through PUT."""
    lesson, course, _ = _lock_managed_lesson(db, lesson_id, user)
    if _live_activity(db, lesson.id) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This lesson already has an activity")
    start = {"id": "input-1", "type": "image-input", "position": {"x": 0, "y": 0},
             "data": {"label": "Image Input", "payload": {}}}
    activity = _new_activity(lesson.id, user, {start["id"]: EDITABLE})  # editable: the learner picks the file
    activity.answer_workflow = {"version": 1, "nodes": [start], "edges": [], NO_ANSWER: True}
    activity.input_refs = []
    activity.criteria = []
    db.add(activity)
    db.flush()
    _touch(course)
    _audit(db, user, request, "activity.create", activity, {"version": activity.version})
    db.commit()
    db.refresh(activity)
    return _manager_view(activity)


@router.post("/answer", response_model=ActivityManagerView)
def set_answer(
    lesson_id: int,
    payload: ActivityAnswerUpdate,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    lesson, course, _ = _lock_managed_lesson(db, lesson_id, user)
    template = db.scalar(_template_query().where(Template.id == payload.template_id))
    if (
        template is None
        or template.visibility != "private"
        or template.is_official
        or (template.owner_id != user.id and user.role != "admin")
    ):
        # One answer for every reason, so nothing is learned about other people's templates.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    if template.kind != "lesson_answer" or template.lesson_id != lesson.id:
        raise _unsupported("ใช้ได้เฉพาะเฉลยที่สร้างจากบทนี้")
    answer = answer_from_workflow(template.workflow)
    return _manager_view(_use_as_answer(db, lesson, course, template, answer, user, request))


def _use_as_answer(
    db: Session, lesson: Lesson, course: Course, template: Template, answer: dict, user: User, request: Request,
    criteria: list[dict] | None = None, **audit,
) -> LessonActivity:
    """Make answer (a copy of template) the Lab's answer. Saving and going back to an older one share this."""
    from .lesson_assets import answer_asset_ids  # late: it imports this router

    activity = _live_activity(db, lesson.id)
    changed = (
        activity is None or not _has_answer(activity)
        or _answer_content(activity.answer_workflow) != _answer_content(answer)
    )
    if not changed and (
        criteria or _criteria_from_answer(answer, _criteria(activity), changed=False)
    ) == _criteria(activity):
        # Q137: nothing to grade differently, so no new version and no new run. Only the layout can
        # differ: it is kept, and the results of the run move to the answer's new fingerprint.
        # A queued run is the exception when the layout moved: it would drop its own results.
        queued = needs_reference(activity) and activity.reference_status in ("pending", "running")
        if answer == activity.answer_workflow or not (queued and activity.answer_set_by is not None):
            stored = activity.reference_results
            ran = bool(stored) and stored.get("fingerprint") == answer_fingerprint(activity)
            activity.source_template_id = template.id
            activity.answer_copied_at = utc_now()
            if answer != activity.answer_workflow:
                activity.answer_workflow = answer
                activity.input_refs = input_refs_of(answer)
                if ran:
                    activity.reference_results = {**stored, "fingerprint": answer_fingerprint(activity)}
                _touch(course)
            else:  # only the copy stamp moves: without this, onupdate would move the Lab's own time
                flag_modified(activity, "updated_at")
            db.commit()
            db.refresh(activity)
            return activity
    if activity is None:
        activity = _new_activity(lesson.id, user, {node["id"]: HIDDEN for node in answer["nodes"]})
        criteria = _criteria_from_answer(answer, [])
        db.add(activity)
    else:
        history = _answer_history(db, activity)
        if history:  # the outgoing answer keeps the criteria as the instructor last had them (Q134)
            history[0].criteria = _criteria(activity)
        # Read before the answer changes: an older activity converts from the answer it had.
        if criteria is None:
            criteria = _criteria_from_answer(answer, _criteria(activity), changed=changed)
        # A setting carries over only to the same node: same id and same type. Template ids
        # such as "n3-sift" can name another kind of node in another template, and a
        # "locked" carried across would show learners a node the instructor never opened.
        before = {node["id"]: node["type"] for node in activity.answer_workflow["nodes"]}
        same = {node["id"] for node in answer["nodes"] if before.get(node["id"]) == node["type"]}
        activity.node_states = {
            node["id"]: activity.node_states.get(node["id"], HIDDEN) if node["id"] in same else HIDDEN
            for node in answer["nodes"]
        }
        activity.tolerances = {key: value for key, value in activity.tolerances.items() if key in same}
        activity.version += 1
        activity.updated_at = utc_now()
    activity.source_template_id = template.id
    activity.answer_copied_at = utc_now()
    activity.answer_workflow = answer
    activity.criteria = criteria
    activity.input_refs = input_refs_of(answer)
    activity.answer_set_by = user.id
    forgotten = _forget_reference(activity)
    db.flush()
    if changed:
        db.add(LessonAnswerVersion(
            activity_id=activity.id, version=activity.version, answer_workflow=answer,
            asset_ids=sorted(answer_asset_ids(answer)), criteria=criteria, created_by=user.id,
        ))
    _touch(course)
    _audit(db, user, request, "activity.answer_update", activity,
           {"template_id": template.id, "version": activity.version, **audit})
    db.commit()
    db.refresh(activity)
    _after_reference_change(activity, forgotten)
    return activity


# ---- ประวัติเฉลย (Q127-Q132) ----


def _answer_content(answer: dict) -> tuple:
    """What makes two answers the same one: not where the nodes sit, nor what the edges are called."""
    nodes = [{key: value for key, value in node.items() if key != "position"} for node in answer["nodes"]]
    edges = [{key: value for key, value in edge.items() if key != "id"} for edge in answer["edges"]]
    return sorted(nodes, key=lambda node: node["id"]), sorted(json.dumps(edge, sort_keys=True) for edge in edges)


def _answer_history(db: Session, activity: LessonActivity) -> list[LessonAnswerVersion]:
    """Newest first: the first row is the current answer. Empty for an answer saved before history."""
    return list(db.scalars(
        select(LessonAnswerVersion).where(LessonAnswerVersion.activity_id == activity.id)
        .order_by(LessonAnswerVersion.version.desc())
    ))


def answer_file_groups(db: Session, activity: LessonActivity, assets: list[LessonAsset]):
    """(ids the current answer uses, [(older row, its ids the current one does not use)],
    ids known to belong to older answers only). assets: the lesson's live files."""
    from .lesson_assets import answer_asset_ids  # late: it imports this router

    rows = _answer_history(db, activity)
    live = {asset.id for asset in assets}
    runs = [(a.id, a.answer_version) for a in assets if a.source == "answer_run" and a.answer_version is not None]
    since = rows[0].version if rows else activity.version
    used = answer_asset_ids(activity.answer_workflow)
    used |= {item["target_asset_id"] for item in activity.criteria or []}
    current = (used | {asset_id for asset_id, version in runs if version >= since}) & live
    older = []
    for newer, row in zip(rows, rows[1:]):
        # A criteria edit moves the version too: a kept file belongs to the answer saved at or before it.
        ids = set(row.asset_ids) | {asset_id for asset_id, version in runs if row.version <= version < newer.version}
        ids |= {item["target_asset_id"] for item in row.criteria or []}
        older.append((row, (ids & live) - current))
    stale = set().union(*(ids for _, ids in older))
    if rows:
        stale |= {asset_id for asset_id, version in runs if version < since} - current
    return current, older, stale


@router.get("/answer-versions", response_model=AnswerHistoryView)
def get_answer_versions(
    lesson_id: int,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    lesson, _ = _managed_lesson(db, lesson_id, user)
    activity = _live_activity(db, lesson.id)
    if activity is None:
        raise _activity_not_found()
    assets = list(db.scalars(
        select(LessonAsset).where(LessonAsset.lesson_id == lesson.id, LessonAsset.deleted_at.is_(None))
    ))
    current, older, _ = answer_file_groups(db, activity, assets)
    content = _answer_content(activity.answer_workflow)
    return AnswerHistoryView(
        current_asset_ids=sorted(current),
        versions=[
            AnswerVersionView(
                version=row.version, created_at=row.created_at, asset_ids=sorted(ids),
                same_as_current=_answer_content(row.answer_workflow) == content,
            )
            for row, ids in older
        ],
    )


@router.post("/answer-versions/{version}/restore", response_model=ActivityManagerView)
def restore_answer_version(
    lesson_id: int,
    version: int,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Use an older answer again, as a new version (course managers)."""
    lesson, course, activity = _managed(db, lesson_id, user)
    row = db.scalar(select(LessonAnswerVersion).where(
        LessonAnswerVersion.activity_id == activity.id, LessonAnswerVersion.version == version
    ))
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Answer version not found")
    if _answer_content(row.answer_workflow) == _answer_content(activity.answer_workflow):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="เฉลยรุ่นนี้เหมือนเฉลยที่ใช้อยู่แล้ว")
    found = {
        asset.id: asset for asset in db.scalars(
            select(LessonAsset).where(LessonAsset.id.in_(row.asset_ids), LessonAsset.lesson_id == lesson.id)
        )
    }
    gone = [
        found[asset_id].name if asset_id in found else f"#{asset_id}"
        for asset_id in row.asset_ids if asset_id not in found or found[asset_id].deleted_at is not None
    ]
    if gone:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"ใช้เฉลยรุ่นนี้ไม่ได้ เพราะไฟล์ถูกลบไปแล้ว: {', '.join(gone)}",
        )
    answer = answer_from_workflow(row.answer_workflow)  # a node type may have been closed since

    # The Lab opens the lesson's answer Template, so it has to hold the restored answer too.
    template = _answer_template_of(db, lesson.id)
    if template is None:
        template = Template(
            owner_id=user.id, name=f"เฉลย: {lesson.title}", description="", visibility="private",
            kind="lesson_answer", lesson_id=lesson.id,
        )
        db.add(template)
    template.workflow = answer
    template.updated_at = utc_now()
    db.flush()
    audit = {"restored_from": version}
    try:
        criteria = [item.model_dump() for item in ActivityUpdate(criteria=row.criteria).criteria]
        for asset in _target_assets(db, lesson.id, criteria):
            asset.hidden_from_learners = True  # it may have been shown while it was nobody's target
    except (ValidationError, HTTPException):
        criteria = None  # no longer valid (such as a deleted target file): Q133 on the current ones
        audit["criteria_source"] = "current"
    return _manager_view(
        _use_as_answer(db, lesson, course, template, answer, user, request, criteria=criteria, **audit)
    )


def _target_assets(db: Session, lesson_id: int, criteria: list[dict]) -> list[LessonAsset]:
    """The target files the criteria name: each a live file (not a link) of this lesson."""
    wanted = {item["target_asset_id"] for item in criteria if item["target_asset_id"] is not None}
    if not wanted:
        return []
    assets = list(db.scalars(select(LessonAsset).where(
        LessonAsset.id.in_(wanted), LessonAsset.lesson_id == lesson_id,
        LessonAsset.deleted_at.is_(None), LessonAsset.storage_key.is_not(None),
    )))
    missing = sorted(wanted - {asset.id for asset in assets})
    if missing:
        raise _unsupported(f"ไฟล์เป้าหมายต้องเป็นไฟล์ของบทนี้ที่ยังไม่ถูกลบ: {', '.join(map(str, missing))}")
    return assets


def is_grading_target(db: Session, lesson_id: int, asset_id: int) -> bool:
    activity = _live_activity(db, lesson_id)
    return activity is not None and any(item["target_asset_id"] == asset_id for item in activity.criteria or [])


@router.put("", response_model=ActivityManagerView)
def update_activity(
    lesson_id: int,
    payload: ActivityUpdate,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    _, course, activity = _managed(db, lesson_id, user)
    sent = payload.model_dump(mode="json", exclude_unset=True)  # score band tuples become lists
    if payload.criteria is not None:
        sent["criteria"] = [item.model_dump() for item in payload.criteria]  # stored with every key
    node_ids = [node["id"] for node in activity.answer_workflow["nodes"]]
    for field in ("node_states", "tolerances"):
        unknown = sorted(set(sent.get(field) or {}) - set(node_ids))
        if unknown:
            raise _unsupported(f"{field} อ้างโหนดที่ไม่มีในเฉลย: {', '.join(unknown)}")
    if "node_states" in sent:
        # The whole map: a node left out goes back to hidden.
        sent["node_states"] = {node_id: sent["node_states"].get(node_id, HIDDEN) for node_id in node_ids}
    if "score_bands" in sent or "max_score" in sent:
        bands, max_score = _effective_bands(
            sent.get("score_bands", activity.score_bands), sent.get("max_score", activity.max_score)
        )
        if any(score > max_score for _, score in bands):
            raise _unsupported(f"คะแนนในช่วงคะแนนต้องไม่เกินคะแนนเต็ม {max_score}")

    wrong = _wrong_node_refs(activity.answer_workflow, sent.get("criteria") or [])
    if wrong:
        raise _unsupported(
            f"node_id ของเกณฑ์ต้องเป็นโหนดชนิดเดียวกันในเฉลย: {', '.join(item['id'] for item in wrong)}"
        )
    targets = _target_assets(db, activity.lesson_id, sent.get("criteria") or [])

    current = {"criteria": _criteria(activity)} if "criteria" in sent else {}
    changes = {
        field: value for field, value in sent.items()
        if value != (current[field] if field in current else getattr(activity, field))
    }
    if changes:
        needed_before = needs_reference(activity)
        for field, value in changes.items():
            setattr(activity, field, value)
        for asset in targets:
            asset.hidden_from_learners = True
        if "criteria" in changes:
            activity.version += 1  # like a new answer: older submissions keep their score
        activity.updated_at = utc_now()  # otherwise the version moves only with the answer
        _touch(course)
        _audit(db, user, request, "activity.update", activity, {"fields": list(changes)})
        # Only criteria that start to need the answer's results run it: other edits never do.
        starts_needing = "criteria" in changes and not needed_before and needs_reference(activity)
        forgotten = None
        if starts_needing:
            activity.answer_set_by = activity.answer_set_by or user.id  # a queued run always has one
            forgotten = _forget_reference(activity)
        db.commit()
        db.refresh(activity)
        if starts_needing:
            _after_reference_change(activity, forgotten)
    return _manager_view(activity)


@router.post("/reference/run", response_model=ActivityManagerView)
def run_reference_now(
    lesson_id: int,
    request: Request,
    force: bool = False,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Queue the answer run as the caller (course managers). Nothing happens when no criterion
    needs it, when this answer's results are already there (unless force), or when it is queued or
    running. force is for results an older version of the code produced."""
    _, _, activity = _managed(db, lesson_id, user)
    done = activity.reference_status == "done" and (
        (activity.reference_results or {}).get("fingerprint") == answer_fingerprint(activity)
    )
    queued = activity.reference_status in ("pending", "running") and activity.answer_set_by is not None
    if needs_reference(activity) and (force or not done) and not queued:
        activity.answer_set_by = user.id
        if force:
            activity.reference_status = "pending"  # so that this very answer's results are forgotten too
        forgotten = _forget_reference(activity)
        _audit(db, user, request, "activity.reference_run", activity, {"version": activity.version, "force": force})
        db.commit()
        db.refresh(activity)
        _after_reference_change(activity, forgotten)
    return _manager_view(activity)


@router.post("/reference/files", response_model=LessonAssetPublic, status_code=status.HTTP_201_CREATED)
def keep_reference_file(
    lesson_id: int,
    payload: ReferenceFileKeep,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Copy a picture or model of the answer run into the lesson's files (course managers)."""
    from .. import reference_runner  # late: it imports this router

    _, _, activity = _managed(db, lesson_id, user)
    return reference_runner.keep_file(db, activity, payload.node_id, payload.output, user, request)


@router.delete("", response_model=ActivityDeleted)
def delete_activity(
    lesson_id: int,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    _, course, activity = _managed(db, lesson_id, user)
    activity.deleted_at = utc_now()
    _touch(course)
    submission_count = _submission_count(db, activity)
    _audit(db, user, request, "activity.delete", activity, {"version": activity.version})
    db.commit()
    return ActivityDeleted(submission_count=submission_count)


@router.post("/hints/next", response_model=ActivityHint)
def next_hint(
    lesson_id: int,
    payload: ActivityHintRequest,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    lesson, course = _get_visible_lesson(db, lesson_id, user)
    activity = _live_activity(db, lesson.id)
    if activity is None or _active_enrollment(db, course.id, user) is None:
        raise _activity_not_found()
    total = len(activity.hints)
    if not total:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This activity has no hints")
    # The count lives in the learner's draft (todo T5), read and raised in one transaction:
    # payload.opened is ignored. A hint costs no points. Past the end the last hint repeats.
    draft = _locked_draft(db, activity, user)
    index = min(draft.hints_opened, total - 1)
    draft.hints_opened = min(draft.hints_opened + 1, total)
    result = ActivityHint(index=index, hint=activity.hints[index], opened=draft.hints_opened, total=total)
    db.commit()
    return result


# ---- Draft ของผู้เรียน (T5) ----

def _draft_access(db: Session, lesson_id: int, user: User) -> tuple[Lesson, Course, LessonActivity]:
    lesson, course = _get_visible_lesson(db, lesson_id, user)
    activity = _live_activity(db, lesson.id)
    if activity is None or not (_can_manage(user, course) or _active_enrollment(db, course.id, user) is not None):
        raise _activity_not_found()
    return lesson, course, activity


def _draft_row(db: Session, lesson_id: int, user: User) -> LessonDraft | None:
    return db.scalar(
        select(LessonDraft).where(LessonDraft.lesson_id == lesson_id, LessonDraft.user_id == user.id).with_for_update()
    )


def _locked_draft(db: Session, activity: LessonActivity, user: User) -> LessonDraft:
    """The user's draft row, locked; made from the starter when there is none yet."""
    draft = _draft_row(db, activity.lesson_id, user)
    if draft is None:
        try:
            with db.begin_nested():
                draft = LessonDraft(
                    lesson_id=activity.lesson_id, user_id=user.id, workflow=_stored_starter(activity),
                    hints_opened=0, activity_version=activity.version,
                )
                db.add(draft)
                db.flush()
        except IntegrityError:  # another request of the same user made it first
            draft = _draft_row(db, activity.lesson_id, user)
    return draft


SHOWN_IDS = "shown_ids"  # server-only note inside a stored draft: which answer nodes were shown when it was last saved


def _stored_starter(activity: LessonActivity) -> dict:
    starter = _starter_workflow(activity)
    return {**starter, SHOWN_IDS: sorted(node["id"] for node in starter["nodes"])}


def _node_sig(node: dict) -> tuple:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
    return (node["id"], node["type"], data.get("lesson_state"), data.get("label"), json.dumps(payload, sort_keys=True))


def _workflow_sig(workflow: dict) -> tuple:
    edges = {(e["source"], e["target"], e.get("sourceHandle"), e.get("targetHandle")) for e in workflow.get("edges") or []}
    return (sorted(_node_sig(n) for n in workflow.get("nodes") or []), sorted(edges, key=repr))


def _reconcile_draft(activity: LessonActivity, workflow: dict, prev_shown: set[str] | None) -> dict:
    """The draft as the answer's CURRENT node states say it must be (todo T6, instructor changes states).

    - an answer node now hidden: gone, with its edges (nothing of it may stay in a learner's draft)
    - locked: the answer's own copy, the learner's position kept; put back if missing
    - editable: the learner's node and settings, lesson_state set here; a node that has just become
      shown (not in prev_shown) is added from the starter. One the learner deleted stays deleted.
    - a node of the learner's own (id not in the answer): kept
    prev_shown None (an older draft that never recorded it): nothing counts as newly shown.
    """
    starter_full = _starter_workflow(activity)
    starter = {node["id"]: node for node in starter_full["nodes"]}
    answer_types = {node["id"]: node["type"] for node in activity.answer_workflow["nodes"]}
    nodes, seen = [], set()
    for node in workflow.get("nodes") or []:
        node_id = node["id"]
        if node_id in answer_types and node_id not in starter:
            continue  # hidden now
        if node_id in starter:
            seen.add(node_id)
            if starter[node_id]["data"]["lesson_state"] == LOCKED or node["type"] != answer_types[node_id]:
                fresh = copy.deepcopy(starter[node_id])
                if isinstance(node.get("position"), dict):
                    fresh["position"] = node["position"]
                _carry_job_id(node, fresh)  # the learner's own job, never the answer's
                nodes.append(fresh)
            else:
                mine = copy.deepcopy(node)
                mine.setdefault("data", {})["lesson_state"] = EDITABLE
                nodes.append(mine)
        else:
            mine = copy.deepcopy(node)
            if isinstance(mine.get("data"), dict):
                mine["data"].pop("lesson_state", None)
            nodes.append(mine)
    added = set()
    for node_id, node in starter.items():
        if node_id in seen:
            continue
        if node["data"]["lesson_state"] == LOCKED or (prev_shown is not None and node_id not in prev_shown):
            nodes.append(copy.deepcopy(node))
            added.add(node_id)
    ids = {node["id"] for node in nodes}
    edges = [copy.deepcopy(e) for e in workflow.get("edges") or [] if e.get("source") in ids and e.get("target") in ids]
    have = {(e["source"], e["target"], e.get("sourceHandle"), e.get("targetHandle")) for e in edges}
    used = {e.get("id") for e in edges}
    for edge in starter_full["edges"]:
        key = (edge["source"], edge["target"], edge.get("sourceHandle"), edge.get("targetHandle"))
        if (edge["source"] in added or edge["target"] in added) and key not in have:
            new = copy.deepcopy(edge)
            while new["id"] in used:
                new["id"] += "-r"
            used.add(new["id"])
            edges.append(new)
    return {"version": 1, "nodes": nodes, "edges": edges, SHOWN_IDS: sorted(starter)}


def _public_workflow(workflow: dict) -> dict:
    return {key: value for key, value in workflow.items() if key != SHOWN_IDS}


def _draft_view(activity: LessonActivity, draft: LessonDraft | None, adjusted: bool | None = None) -> DraftView:
    # saved: a row exists (a first hint also makes one, from the starter).
    if draft is None:
        return DraftView(
            workflow=_starter_workflow(activity), hints_opened=0, opened_hints=[],
            activity_version=activity.version, saved=False, updated_at=None, adjusted=False,
        )
    stored = draft.workflow
    prev = set(stored[SHOWN_IDS]) if isinstance(stored.get(SHOWN_IDS), list) else None
    current = _reconcile_draft(activity, stored, prev)  # only the response: a GET never writes
    if adjusted is None:
        adjusted = _workflow_sig(_public_workflow(stored)) != _workflow_sig(current)
    return DraftView(
        workflow=_public_workflow(current), hints_opened=draft.hints_opened,
        opened_hints=activity.hints[: draft.hints_opened], activity_version=draft.activity_version,
        saved=True, updated_at=draft.updated_at, adjusted=adjusted,
    )


def _clean_draft_workflow(
    db: Session, activity: LessonActivity, workflow: dict, prev_shown: set[str] | None
) -> tuple[dict, bool]:
    """What a learner may keep: locked nodes as the answer has them, editable nodes of the
    answer's own type, other nodes only of an allowed type; no run results. Returns the draft to store
    and whether the server changed anything the client sent (adjusted)."""
    nodes = workflow.get("nodes")
    if not isinstance(nodes, list) or not all(
        isinstance(node, dict) and isinstance(node.get("id"), str) and node["id"] and isinstance(node.get("type"), str)
        for node in nodes
    ) or len({node["id"] for node in nodes}) != len(nodes):
        raise _unsupported("Draft มีโหนดที่ข้อมูลไม่ครบหรือ id ซ้ำกัน")

    starter = {node["id"]: node for node in _starter_workflow(activity)["nodes"]}
    states = {node_id: starter[node_id]["data"]["lesson_state"] for node_id in starter}
    allowed = set(_allowed_types(activity))
    answer_types = {node["id"]: node["type"] for node in activity.answer_workflow["nodes"]}

    # a node of the answer that is hidden now is dropped below, not judged as a learner's own node
    dropped = any(n["id"] in answer_types and n["id"] not in states for n in nodes)
    nodes = [n for n in nodes if n["id"] not in answer_types or n["id"] in states]
    workflow = {**workflow, "nodes": nodes}
    wrong_editable = [n["id"] for n in nodes if states.get(n["id"]) == EDITABLE and n["type"] != answer_types[n["id"]]]
    if wrong_editable:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"message": "เปลี่ยนชนิดของโหนดที่แก้ได้ไม่ได้", "node_ids": wrong_editable},
        )
    not_allowed = [n["id"] for n in nodes if n["id"] not in states and n["type"] not in allowed]
    if not_allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"message": "ใช้โหนดนี้ในบทนี้ไม่ได้", "node_ids": not_allowed},
        )

    cleaned = answer_from_workflow(workflow) if nodes else {"version": 1, "nodes": [], "edges": []}
    for sent, node in zip(nodes, cleaned["nodes"]):
        _carry_job_id(sent, node)
    kept = [n for n in cleaned["nodes"] if states.get(n["id"]) != LOCKED]
    invalid = _check_asset_refs(db, activity.lesson_id, {"nodes": kept, "edges": []})
    if invalid:
        raise _invalid_input_refs("ไฟล์ input ต้องเป็นไฟล์ของบทนี้เท่านั้น", invalid)

    sent_states = {n["id"]: (n.get("data") or {}).get("lesson_state") for n in workflow["nodes"]}
    before = {**cleaned, "nodes": [
        {**n, "data": {**n["data"], **({"lesson_state": sent_states[n["id"]]} if sent_states.get(n["id"]) else {})}}
        for n in cleaned["nodes"]
    ]}
    final = _reconcile_draft(activity, cleaned, prev_shown)
    return final, dropped or _workflow_sig(before) != _workflow_sig(_public_workflow(final))


@draft_router.get("", response_model=DraftView)
def get_draft(
    lesson_id: int,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    _, _, activity = _draft_access(db, lesson_id, user)
    return _draft_view(activity, _draft_row(db, activity.lesson_id, user))


@draft_router.put("", response_model=DraftView)
def put_draft(
    lesson_id: int,
    payload: DraftUpdate,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    _, _, activity = _draft_access(db, lesson_id, user)
    if len(json.dumps(payload.workflow, ensure_ascii=False).encode("utf-8")) > MAX_DRAFT_BYTES:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Draft ใหญ่เกิน 1 MB")
    previous = _draft_row(db, activity.lesson_id, user)
    prev_shown = None
    if previous is not None and isinstance(previous.workflow.get(SHOWN_IDS), list):
        prev_shown = set(previous.workflow[SHOWN_IDS])
    elif previous is None:
        prev_shown = {n["id"] for n in _starter_workflow(activity)["nodes"]}  # no draft yet: nothing is "new"
    cleaned, adjusted = _clean_draft_workflow(db, activity, payload.workflow, prev_shown)
    draft = _locked_draft(db, activity, user)
    draft.workflow = cleaned
    draft.activity_version = activity.version
    draft.updated_at = utc_now()
    _add_audit(
        db, actor_id=user.id, action="draft.save", target_type="lesson_draft", target_id=draft.id,
        request=request, details={"lesson_id": activity.lesson_id, "nodes": len(cleaned["nodes"])},
    )
    db.commit()
    db.refresh(draft)
    return _draft_view(activity, draft, adjusted=adjusted)


# ---- Template เฉลยของบท (T3b): the one Template a lesson owns, with its own files as input ----

def _managed_lesson(db: Session, lesson_id: int, user: User) -> tuple[Lesson, Course]:
    lesson, course = _get_visible_lesson(db, lesson_id, user)
    _require_managed_course(db, course.id, user)
    return lesson, course


def _answer_template_of(db: Session, lesson_id: int) -> Template | None:
    return db.scalar(
        _template_query().where(Template.kind == "lesson_answer", Template.lesson_id == lesson_id)
    )


def _answer_template_view(db: Session, lesson_id: int, template: Template) -> AnswerTemplateView:
    activity = _live_activity(db, lesson_id)
    in_use_version = activity.version if activity and activity.source_template_id == template.id else None
    return AnswerTemplateView(
        id=template.id, name=template.name, workflow=template.workflow,
        updated_at=template.updated_at, in_use_version=in_use_version,
    )


@answer_template_router.get("", response_model=AnswerTemplateView)
def get_answer_template(
    lesson_id: int,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    lesson, _ = _managed_lesson(db, lesson_id, user)
    template = _answer_template_of(db, lesson.id)
    if template is None:
        # No Template yet: rebuild one from the activity's own copy of the answer, if any.
        activity = _live_activity(db, lesson.id)
        if activity is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Answer template not found")
        template = Template(
            owner_id=user.id, name=f"เฉลย: {lesson.title}", description="", visibility="private",
            workflow={key: value for key, value in activity.answer_workflow.items() if key != NO_ANSWER},
            kind="lesson_answer", lesson_id=lesson.id,
        )
        db.add(template)
        db.commit()
        db.refresh(template)
    return _answer_template_view(db, lesson.id, template)


@answer_template_router.put("", response_model=AnswerTemplateSaveResult)
def put_answer_template(
    lesson_id: int,
    payload: AnswerTemplateUpdate,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    lesson, course = _managed_lesson(db, lesson_id, user)
    cleaned = answer_from_workflow(payload.workflow)  # same trim and node-type check as T3's answer copy
    invalid = _check_asset_refs(db, lesson.id, cleaned)
    if invalid:
        raise _invalid_input_refs("ไฟล์ input ต้องเป็นไฟล์ของบทนี้เท่านั้น", invalid)

    template = _answer_template_of(db, lesson.id)
    created = template is None
    name = payload.name or (template.name if template else f"เฉลย: {lesson.title}")
    if template is None:
        template = Template(
            owner_id=user.id, name=name, description="", visibility="private",
            workflow=cleaned, kind="lesson_answer", lesson_id=lesson.id,
        )
        db.add(template)
    else:
        template.name = name
        template.workflow = cleaned
        template.updated_at = utc_now()
    db.flush()
    _touch(course)
    _add_audit(
        db, actor_id=user.id, action="answer_template.save", target_type="template", target_id=template.id,
        request=request, details={"template_id": template.id, "created": created},
    )
    db.commit()
    db.refresh(template)
    view = _answer_template_view(db, lesson.id, template)
    count = _submission_count(db, _live_activity(db, lesson.id))
    return AnswerTemplateSaveResult(template=view, in_use_version=view.in_use_version, submission_count=count)
