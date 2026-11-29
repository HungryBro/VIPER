"""Files and links attached to a lesson (todo T1).

The files live in storage/ and are opened only through GET /api/lesson-assets/{id}/file.
Who may see them follows the lesson itself (routers/courses.py): the course managers and
learners with an active enrollment. An asset of a deleted lesson or course is gone.
"""
import os
import tempfile

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import utils_io
from ..auth import optional_active_user, require_active_user, utc_now
from ..database import get_db
from ..models import Course, Lesson, LessonAsset, User
from ..schemas import LessonAssetLinkCreate, LessonAssetPublic
from ..utils_io import (
    UploadRejected,
    checked_lesson_asset,
    lesson_asset_limit,
    storage_path,
    store_bytes,
)
from .courses import _add_audit, _can_read, _get_visible_lesson, _lock_managed_lesson, _require_managed_course


router = APIRouter(prefix="/api", tags=["lesson-assets"])

UPLOAD_CHUNK_BYTES = 1024 * 1024


def _view(asset: LessonAsset) -> LessonAssetPublic:
    view = LessonAssetPublic.model_validate(asset)
    if asset.storage_key:
        view.file_url = f"/api/lesson-assets/{asset.id}/file"
    return view


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")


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


def _read_upload(file: UploadFile) -> bytes:
    """The uploaded bytes, read in chunks that stop as soon as the size limit is passed.

    They pass through a temporary .part file outside outputs/ and storage/, removed on
    every way out, so memory only ever holds a file that is within its limit.
    """
    with tempfile.NamedTemporaryFile(suffix=".part") as part:
        size, limit = 0, None
        while chunk := file.file.read(UPLOAD_CHUNK_BYTES):
            if limit is None:
                limit = lesson_asset_limit(chunk)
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
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    # A plain def: reading and checking up to 200 MB must not block the event loop.
    _require_lesson_manager(db, lesson_id, user)
    contents = _read_upload(file)
    try:
        kind, ext, content_type = checked_lesson_asset(file.filename, contents)
    except UploadRejected as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    # lesson_asset_limit let any zip through to the dataset limit; documents have the lower one.
    if kind != "dataset" and len(contents) > utils_io.MAX_LESSON_FILE_BYTES:
        raise _too_large(utils_io.MAX_LESSON_FILE_BYTES)

    # Locked and checked again: the lesson may have been deleted while the file was read.
    _lock_managed_lesson(db, lesson_id, user)
    key = store_bytes(f"lesson_assets/{lesson_id}", contents, ext)
    try:
        return _save(
            db,
            LessonAsset(
                lesson_id=lesson_id, kind=kind, name=_asset_name(file.filename, ext), storage_key=key,
                size=len(contents), content_type=content_type, created_by=user.id,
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


@router.get("/lessons/{lesson_id}/assets", response_model=list[LessonAssetPublic])
def list_lesson_assets(
    lesson_id: int,
    user: User | None = Depends(optional_active_user),
    db: Session = Depends(get_db),
):
    _readable_lesson(db, lesson_id, user)
    assets = db.scalars(
        select(LessonAsset)
        .where(LessonAsset.lesson_id == lesson_id, LessonAsset.deleted_at.is_(None))
        .order_by(LessonAsset.created_at, LessonAsset.id)
    )
    return [_view(asset) for asset in assets]


@router.get("/lesson-assets/{asset_id}/file")
def get_lesson_asset_file(
    asset_id: int,
    user: User | None = Depends(optional_active_user),
    db: Session = Depends(get_db),
):
    asset = _live_asset(db, asset_id)
    _readable_lesson(db, asset.lesson_id, user)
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
