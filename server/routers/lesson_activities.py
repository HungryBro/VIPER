"""The Lab of a lesson (todo T3): a private answer workflow and what learners get from it.

A learner must never receive anything about a hidden node of the answer, so the learner
view is built field by field (_learner_view) and never by removing fields from the
manager view.
"""
import copy
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import optional_active_user, require_active_user, utc_now
from ..database import get_db
from ..models import Course, Lesson, LessonActivity, LessonAsset, LessonDraft, Template, User
from ..node_catalog import LESSON_NODE_TYPES, TRAINING_NODE_TYPES
from ..schemas import (
    ActivityAnswerUpdate,
    ActivityDeleted,
    ActivityHint,
    ActivityHintRequest,
    ActivityLearnerView,
    ActivityManagerView,
    ActivityUpdate,
    AnswerTemplateSaveResult,
    AnswerTemplateUpdate,
    AnswerTemplateView,
    DraftUpdate,
    DraftView,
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


def _warnings(activity: LessonActivity) -> list[str]:
    """Types of hidden answer nodes that learners cannot add, so cannot rebuild the answer."""
    allowed = set(_allowed_types(activity))
    return sorted(
        {
            node["type"]
            for node in activity.answer_workflow["nodes"]
            if activity.node_states.get(node["id"], HIDDEN) == HIDDEN and node["type"] not in allowed
        }
    )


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
    return ActivityLearnerView(
        lesson_id=activity.lesson_id,
        version=activity.version,
        instructions_md=activity.instructions_md,
        instructions_html=activity.instructions_html,
        hint_count=len(activity.hints),
        allowed_node_types=_allowed_types(activity),
        starter_workflow=_starter_workflow(activity),
        epoch_limit=_epoch_limit(activity.answer_workflow),
        max_score=max_score,
        score_bands=bands,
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
        warnings=_warnings(activity),
        created_at=activity.created_at,
        updated_at=activity.updated_at,
    )


def _activity_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")


def _live_activity(db: Session, lesson_id: int) -> LessonActivity | None:
    return db.scalar(
        select(LessonActivity).where(LessonActivity.lesson_id == lesson_id, LessonActivity.deleted_at.is_(None))
    )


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

    activity = _live_activity(db, lesson.id)
    if activity is None:
        activity = LessonActivity(
            lesson_id=lesson.id,
            node_states={node["id"]: HIDDEN for node in answer["nodes"]},
            allowed_node_types=[],
            instructions_md="",
            instructions_html="",
            hints=[],
            weights=dict(DEFAULT_WEIGHTS),
            tolerances={},
            version=1,
            created_by=user.id,
        )
        db.add(activity)
    else:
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
    activity.input_refs = input_refs_of(answer)
    activity.reference_status = "pending"  # todo T8 runs the answer
    activity.reference_results = None
    db.flush()
    _touch(course)
    _audit(db, user, request, "activity.answer_update", activity,
           {"template_id": template.id, "version": activity.version})
    db.commit()
    db.refresh(activity)
    return _manager_view(activity)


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

    changes = {field: value for field, value in sent.items() if value != getattr(activity, field)}
    if changes:
        for field, value in changes.items():
            setattr(activity, field, value)
        activity.updated_at = utc_now()  # the version moves only with the answer
        _touch(course)
        _audit(db, user, request, "activity.update", activity, {"fields": list(changes)})
        db.commit()
        db.refresh(activity)
    return _manager_view(activity)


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
    # There is no submissions table yet: todo T9 counts the real submissions here.
    submission_count = 0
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
            workflow=activity.answer_workflow, kind="lesson_answer", lesson_id=lesson.id,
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
    # There is no submissions table yet: todo T9 counts the real submissions here.
    return AnswerTemplateSaveResult(template=view, in_use_version=view.in_use_version, submission_count=0)
