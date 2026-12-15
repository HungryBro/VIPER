"""Files and links attached to a lesson (todo T1).

The files live in storage/ and are opened only through GET /api/lesson-assets/{id}/file.
Who may see them follows the lesson itself (routers/courses.py): the course managers and
learners with an active enrollment (a file hidden_from_learners: the managers only). An asset of a deleted lesson or course is gone.
"""
import json
import os
import posixpath
import re
import tempfile
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import platform_settings, utils_io
from ..auth import optional_active_user, require_active_user, utc_now
from ..database import get_db
from ..models import Course, Lesson, LessonAsset, User
from ..schemas import LessonAssetLinkCreate, LessonAssetManagerPublic, LessonAssetPublic, LessonAssetUpdate
from ..utils_io import (
    UploadRejected,
    checked_lesson_asset,
    lesson_asset_limit,
    storage_path,
    store_bytes,
)
from .courses import (
    _add_audit,
    _can_manage,
    _can_read,
    _get_visible_lesson,
    _lock_managed_lesson,
    _require_managed_course,
)
from .lesson_activities import _live_activity, answer_file_groups, is_grading_target


router = APIRouter(prefix="/api", tags=["lesson-assets"])

UPLOAD_CHUNK_BYTES = 1024 * 1024


def _view(asset: LessonAsset) -> LessonAssetPublic:
    view = LessonAssetPublic.model_validate(asset)
    if asset.storage_key:
        view.file_url = f"/api/lesson-assets/{asset.id}/file"
    return view


def answer_asset_ids(answer: dict) -> set[int]:
    """Ids of the lesson files an answer points at, in any node (input or model)."""
    # The boxes of a YOLO Dataset Builder name their picture in the key, not the value.
    boxed = [key for node in answer["nodes"] for key in node["data"]["payload"].get("annotations_by_image") or {}]
    return {_asset_id_in(value) for value in _strings_in([answer, boxed])} - {None}


def _checked_lesson_model(contents: bytes) -> tuple[str, str, str]:
    """Q214: a lesson's own YOLO model (.pt), kept only when it opens without running pickled code."""
    from ..algos.detection import yolo_adapter  # late: ultralytics is heavy

    if not contents.startswith(utils_io._ZIP_MAGIC):  # a current torch checkpoint is a zip
        raise UploadRejected(yolo_adapter.MODEL_UNSAFE)
    with tempfile.NamedTemporaryFile(suffix=".pt") as part:
        part.write(contents)
        part.flush()
        yolo_adapter.check_safe_checkpoint(part.name)  # ValueError(MODEL_UNSAFE)
    return "model", ".pt", "application/octet-stream"


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")


def can_read_asset(db: Session, asset: LessonAsset, user: User | None) -> bool:
    """Whoever may open a lesson's own files: its course managers and its active learners.
    A file hidden_from_learners (such as a grading target) opens for the managers only.

    Shared by GET /api/lesson-assets/{id}/file and require_lesson_asset_access (T3b-1), so
    there is exactly one place this rule is written.
    """
    try:
        _, course = _get_visible_lesson(db, asset.lesson_id, user)
    except HTTPException:
        return False
    if asset.hidden_from_learners:
        return _can_manage(user, course)
    return _can_read(db, course, user)


def _readable_lesson(db: Session, lesson_id: int, user: User | None) -> tuple[Lesson, Course]:
    lesson, course = _get_visible_lesson(db, lesson_id, user)
    if not _can_read(db, course, user):
        raise _not_found()
    return lesson, course


def _require_lesson_manager(db: Session, lesson_id: int, user: User) -> None:
    # 404 for a hidden lesson, 403 for a visible one the user does not manage.
    _, course = _get_visible_lesson(db, lesson_id, user)
    _require_managed_course(db, course.id, user)


def _live_asset(db: Session, asset_id: int) -> LessonAsset:
    asset = db.scalar(select(LessonAsset).where(LessonAsset.id == asset_id, LessonAsset.deleted_at.is_(None)))
    if asset is None:
        raise _not_found()
    return asset


def _read_upload(file: UploadFile, file_bytes: int, dataset_bytes: int) -> bytes:
    """The uploaded bytes, read in chunks that stop as soon as the size limit is passed.

    They pass through a temporary .part file outside outputs/ and storage/, removed on
    every way out, so memory only ever holds a file that is within its limit.
    """
    with tempfile.NamedTemporaryFile(suffix=".part") as part:
        size, limit = 0, None
        while chunk := file.file.read(UPLOAD_CHUNK_BYTES):
            if limit is None:
                limit = lesson_asset_limit(chunk, file_bytes, dataset_bytes)
            size += len(chunk)
            if size > limit:
                raise _too_large(limit)
            part.write(chunk)
        part.seek(0)
        return part.read()


def _too_large(limit: int) -> HTTPException:
    return HTTPException(status_code=413, detail=f"ไฟล์ใหญ่เกินไป ขนาดสูงสุด {limit // (1024 * 1024)} MB")


def _asset_name(filename: str | None, ext: str) -> str:
    # Display name only: the stored file has its own name.
    name = "".join(c for c in (filename or "").replace("\\", "/").split("/")[-1] if c.isprintable()).strip()
    return name[:200] or f"file{ext}"


def _save(db: Session, asset: LessonAsset, user: User, request: Request) -> LessonAssetPublic:
    db.add(asset)
    db.flush()
    _add_audit(
        db,
        actor_id=user.id,
        action="lesson_asset.create",
        target_type="lesson_asset",
        target_id=asset.id,
        request=request,
        details={"kind": asset.kind, "size": asset.size},
        status_code=status.HTTP_201_CREATED,
    )
    db.commit()
    db.refresh(asset)
    return _view(asset)


@router.post("/lessons/{lesson_id}/assets", response_model=LessonAssetPublic, status_code=status.HTTP_201_CREATED)
def upload_lesson_asset(
    lesson_id: int,
    request: Request,
    file: UploadFile = File(...),
    hidden_from_learners: bool = Form(False),
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    # A plain def: reading and checking up to 200 MB must not block the event loop.
    _require_lesson_manager(db, lesson_id, user)
    limits = platform_settings.read(db)  # admin settings (todo D2), read for each upload
    file_bytes, dataset_bytes = limits["lesson_file_mb"] * 1024 * 1024, limits["lesson_dataset_mb"] * 1024 * 1024
    contents = _read_upload(file, file_bytes, dataset_bytes)
    try:
        if os.path.splitext(file.filename or "")[1].lower() == ".pt":
            kind, ext, content_type = _checked_lesson_model(contents)
        else:
            kind, ext, content_type = checked_lesson_asset(file.filename, contents)
    except (UploadRejected, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    # lesson_asset_limit let any zip through to the dataset limit; documents have the lower one.
    if kind not in ("dataset", "model") and len(contents) > file_bytes:
        raise _too_large(file_bytes)

    # Locked and checked again: the lesson may have been deleted while the file was read.
    _lock_managed_lesson(db, lesson_id, user)
    key = store_bytes(f"lesson_assets/{lesson_id}", contents, ext)
    try:
        return _save(
            db,
            LessonAsset(
                lesson_id=lesson_id, kind=kind, name=_asset_name(file.filename, ext), storage_key=key,
                size=len(contents), content_type=content_type, created_by=user.id,
                hidden_from_learners=hidden_from_learners,
            ),
            user,
            request,
        )
    except BaseException:
        os.remove(storage_path(key))  # written by this request: no row will ever name it
        raise


@router.post(
    "/lessons/{lesson_id}/assets/link", response_model=LessonAssetPublic, status_code=status.HTTP_201_CREATED
)
def add_lesson_link(
    lesson_id: int,
    payload: LessonAssetLinkCreate,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    _lock_managed_lesson(db, lesson_id, user)
    return _save(
        db,
        LessonAsset(lesson_id=lesson_id, kind="link", name=payload.name, url=payload.url, created_by=user.id),
        user,
        request,
    )


@router.get("/lessons/{lesson_id}/assets", response_model=None)  # the fields depend on who asks
def list_lesson_assets(
    lesson_id: int,
    user: User | None = Depends(optional_active_user),
    db: Session = Depends(get_db),
):
    _, course = _readable_lesson(db, lesson_id, user)
    query = select(LessonAsset).where(LessonAsset.lesson_id == lesson_id, LessonAsset.deleted_at.is_(None))
    manager = _can_manage(user, course)
    if not manager:
        query = query.where(LessonAsset.hidden_from_learners.is_(False))
    assets = list(db.scalars(query.order_by(LessonAsset.created_at, LessonAsset.id)))
    activity = _live_activity(db, lesson_id)
    if not manager:
        # Files only an older answer used leave the list; their URLs still open (submitted work shows them).
        stale = answer_file_groups(db, activity, assets)[2] if activity else set()
        return [_view(asset) for asset in assets if asset.id not in stale]
    used = answer_asset_ids(activity.answer_workflow) if activity else set()
    return [
        LessonAssetManagerPublic(
            **_view(asset).model_dump(), answer_version=asset.answer_version, used_in_answer=asset.id in used
        )
        for asset in assets
    ]


@router.get("/lesson-assets/{asset_id}/file")
def get_lesson_asset_file(
    asset_id: int,
    user: User | None = Depends(optional_active_user),
    db: Session = Depends(get_db),
):
    asset = _live_asset(db, asset_id)
    if not can_read_asset(db, asset, user):
        raise _not_found()
    if not asset.storage_key:
        raise _not_found()
    try:
        path = storage_path(asset.storage_key)
    except ValueError:
        raise _not_found()
    if not os.path.isfile(path):
        raise _not_found()
    # The download name ends with the extension the server picked from the bytes, so a
    # PDF uploaded as "x.html" is not saved as a web page.
    ext = os.path.splitext(path)[1]
    stem, given = os.path.splitext(asset.name)
    filename = asset.name if given.lower() == ext else (stem if given else asset.name) + ext
    inline = asset.content_type == "application/pdf" or asset.content_type.startswith("image/")
    return FileResponse(
        path,
        media_type=asset.content_type,
        filename=filename,  # Starlette escapes it, as filename*=utf-8'' (RFC 5987) when needed
        content_disposition_type="inline" if inline else "attachment",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@router.patch("/lesson-assets/{asset_id}", response_model=LessonAssetPublic)
def update_lesson_asset(
    asset_id: int,
    payload: LessonAssetUpdate,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    asset = _live_asset(db, asset_id)
    _lock_managed_lesson(db, asset.lesson_id, user)  # the same lock as a criteria change
    db.refresh(asset)
    if asset.deleted_at is not None:
        raise _not_found()
    if not payload.hidden_from_learners and is_grading_target(db, asset.lesson_id, asset.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="ไฟล์นี้เป็นไฟล์เป้าหมายของเกณฑ์ ต้องซ่อนจากผู้เรียนเสมอ"
        )
    if asset.hidden_from_learners != payload.hidden_from_learners:
        asset.hidden_from_learners = payload.hidden_from_learners
        _add_audit(
            db,
            actor_id=user.id,
            action="lesson_asset.update",
            target_type="lesson_asset",
            target_id=asset.id,
            request=request,
            details={"hidden_from_learners": asset.hidden_from_learners},
        )
        db.commit()
        db.refresh(asset)
    return _view(asset)


@router.delete("/lesson-assets/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_lesson_asset(
    asset_id: int,
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    asset = _live_asset(db, asset_id)
    _lock_managed_lesson(db, asset.lesson_id, user)
    db.refresh(asset, attribute_names=["deleted_at"])  # a parallel delete may have won
    if asset.deleted_at is not None:
        raise _not_found()
    # Soft delete: the file stays in storage until the purge (todo T12).
    asset.deleted_at = utc_now()
    _add_audit(
        db,
        actor_id=user.id,
        action="lesson_asset.delete",
        target_type="lesson_asset",
        target_id=asset.id,
        request=request,
        details={"kind": asset.kind, "size": asset.size},
        status_code=status.HTTP_204_NO_CONTENT,
    )
    db.commit()


# ---- ไฟล์ของบทเป็น input ของ handler ประมวลผล (T3b-1) ----

MAX_PROCESSING_BODY_BYTES = 2 * 1024 * 1024  # a processing request is JSON paths, never a file

# Matches server/main.py's limit_lesson_upload / hide_private_cache style: the path part of
# either a bare path or a full URL, so "/api/lesson-assets/5/file" and
# "http://localhost:8000/api/lesson-assets/5/file" are both recognised.
_ASSET_FILE_PATH = re.compile(r"^/api/lesson-assets/(\d+)/file$")


def _strings_in(value: object):
    """Every string leaf of a parsed JSON body, however deeply nested."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings_in(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings_in(item)


def _asset_id_in(value: str) -> int | None:
    try:
        path = urlsplit(value).path
    except ValueError:
        return None
    match = _ASSET_FILE_PATH.fullmatch(path)
    return int(match.group(1)) if match else None


def _private_cache_key(value: str) -> str | None:
    """The storage/ key a /static/private/... URL or an outputs/private/... path names.

    None for anything else. Normalised the same way main.py's hide_private_cache middleware
    is, so a client cannot dodge this with "//", ".", ".." or a different letter case.
    """
    try:
        candidate = urlsplit(value).path or value
    except ValueError:
        return None

    normalized = posixpath.normpath("/" + candidate.lstrip("/"))
    if normalized.casefold() in ("/static/private", "/static/private/") or normalized.casefold().startswith(
        "/static/private/"
    ):
        key = normalized[len("/static/private/"):]
        return key or None

    if os.path.isabs(candidate):
        private_root = os.path.realpath(utils_io.PRIVATE_CACHE_DIR)
        real = os.path.realpath(candidate)
        if real != private_root and os.path.commonpath([real, private_root]) == private_root:
            return os.path.relpath(real, private_root).replace(os.sep, "/")
    return None


async def require_lesson_asset_access(
    request: Request,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
) -> None:
    """Lets a lesson's own files (its /api/lesson-assets/{id}/file URL, or the
    outputs/private/ cache copy a handler's own response named) be used as input to the
    processing endpoints (features, matching, alignment, quality, classification, detection,
    evaluation) — but only by someone who may read that lesson: its managers, its active
    learners. Raises 404 otherwise, so a path's mere existence is never confirmed to anyone
    else, the same as every other lesson-asset lookup in this file.

    This is async, not a plain (sync) dependency, on purpose: FastAPI runs a sync
    dependency's call and the sync endpoint's call as two separate threadpool hops, each
    over its own copy of the current contextvars context (confirmed directly: a ContextVar
    set inside the dependency's call is not visible inside the endpoint's, even run on the
    same request). A value cannot be smuggled to the handler that way. This dependency does
    not try to: it resolves and checks every lesson-asset reference in the body itself,
    before the handler runs, and utils_io.resolve_image_path (which the handler calls,
    unmodified) only turns an id it is given into a file — it does not check who is asking.

    An async dependency itself runs on the event loop, not a worker thread, so reading the
    body here is ordinary async I/O, not a second copied context.

    Every body is read and probed, whatever its Content-Type: FastAPI itself parses a
    body as JSON whenever the Content-Type is empty or any */*+json subtype, not only
    the exact "application/json" this dependency used to require, so gating on that
    header left those two cases unchecked. json.loads() below is what actually decides
    whether there was JSON to look at; a body that is not valid JSON (an /api/upload
    multipart body, say) is simply let through here, unexamined.

    The 2 MB cap (MAX_PROCESSING_BODY_BYTES) is not enforced here: FastAPI reads and
    JSON-decodes the whole body itself, inside routing.py, before any Depends — this one
    included — ever runs, so a dependency can reject an oversized body only after it has
    already been read in full. main.py's limit_processing_body middleware enforces the cap
    earlier than that, by streaming and counting the body itself, the same way
    limit_lesson_upload already does for lesson-asset uploads.
    """
    body = await request.body()  # already read, size-capped and cached by that middleware
    if not body:
        return

    try:
        payload = json.loads(body)
    except ValueError:
        return  # not valid JSON: the endpoint's own body parsing answers for that, not this

    asset_ids: set[int] = set()
    storage_keys: set[str] = set()
    for value in _strings_in(payload):
        asset_id = _asset_id_in(value)
        if asset_id is not None:
            asset_ids.add(asset_id)
            continue
        key = _private_cache_key(value)
        if key is not None:
            storage_keys.add(key)
    if not asset_ids and not storage_keys:
        return

    for asset_id in asset_ids:
        asset = db.scalar(select(LessonAsset).where(LessonAsset.id == asset_id, LessonAsset.deleted_at.is_(None)))
        if asset is None or not can_read_asset(db, asset, user):
            raise _not_found()
    for key in storage_keys:
        asset = db.scalar(
            select(LessonAsset).where(LessonAsset.storage_key == key, LessonAsset.deleted_at.is_(None))
        )
        if asset is None or not can_read_asset(db, asset, user):
            raise _not_found()
