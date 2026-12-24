# server/main.py
from contextlib import asynccontextmanager
import os
import posixpath
import re
import uuid
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from . import platform_settings, utils_io
from .audit import audit_processing_activity
from .config import settings
from .utils_io import checked_upload_extension, UploadRejected, static_url, ensure_dirs, OUT, UPLOAD_DIR
from .routers import (
    admin, auth, courses, me, templates, trash,
    features, matching, alignment, quality, 
    classification, detection, evaluation, frequency, lesson_activities, lesson_assets, submissions,
    # enhancement, restoration, segmentation
)

from .database import SessionLocal, engine, get_db
from . import models
from . import grading_runner
from . import reference_runner
from . import trash as trash_purge
from .official_templates import ensure_official_template_records


def _ensure_user_columns(bind: Engine | None = None) -> None:
    """Add User fields introduced after the first database installation.

    `bind` defaults to the application engine; tests pass an SQLite engine.
    The SQL runs on both SQLite and PostgreSQL.
    """
    bind = engine if bind is None else bind
    inspector = inspect(bind)
    if "users" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("users")}
    with bind.begin() as connection:
        if "can_teach" not in columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN can_teach BOOLEAN NOT NULL DEFAULT FALSE"))
        if "password_hash" not in columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)"))
        if "group_id" not in columns:
            # user_groups itself is a new table: lifespan runs create_all before this helper.
            connection.execute(text(
                "ALTER TABLE users ADD COLUMN group_id INTEGER REFERENCES user_groups (id) ON DELETE SET NULL"
            ))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_users_group_id ON users (group_id)"))


def _ensure_template_columns(bind: Engine | None = None) -> None:
    """Add Template fields introduced after the first database installation.

    `bind` defaults to the application engine; tests pass an SQLite engine.
    """
    bind = engine if bind is None else bind
    inspector = inspect(bind)
    if "templates" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("templates")}
    with bind.begin() as connection:
        if "cover_url" not in columns:
            connection.execute(text("ALTER TABLE templates ADD COLUMN cover_url VARCHAR(500)"))
        if "is_official" not in columns:
            connection.execute(text("ALTER TABLE templates ADD COLUMN is_official BOOLEAN NOT NULL DEFAULT FALSE"))
        if "official_key" not in columns:
            connection.execute(text("ALTER TABLE templates ADD COLUMN official_key VARCHAR(160)"))
        if "deleted_at" not in columns:
            connection.execute(text("ALTER TABLE templates ADD COLUMN deleted_at TIMESTAMP WITH TIME ZONE"))
        if "cover_key" not in columns:
            connection.execute(text("ALTER TABLE templates ADD COLUMN cover_key VARCHAR(200)"))
        if "kind" not in columns:
            connection.execute(text("ALTER TABLE templates ADD COLUMN kind VARCHAR(20) NOT NULL DEFAULT 'regular'"))
        if "lesson_id" not in columns:
            connection.execute(text("ALTER TABLE templates ADD COLUMN lesson_id INTEGER REFERENCES lessons(id) ON DELETE SET NULL"))
        connection.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_templates_official_key "
            "ON templates (official_key)"
        ))
        connection.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_templates_lesson_answer "
            "ON templates (lesson_id) WHERE kind = 'lesson_answer' AND deleted_at IS NULL"
        ))


def _ensure_html_columns(bind: Engine | None = None) -> None:
    """Add the rich-text HTML columns (lessons.content_html, lesson_activities.instructions_html)."""
    bind = engine if bind is None else bind
    inspector = inspect(bind)
    for table, column in (("lessons", "content_html"), ("lesson_activities", "instructions_html")):
        if table not in inspector.get_table_names():
            continue
        if column not in {c["name"] for c in inspector.get_columns(table)}:
            with bind.begin() as connection:
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT ''"))


def _ensure_lesson_activity_columns(bind: Engine | None = None) -> None:
    """Add LessonActivity and LessonAsset fields introduced after a database already has the table.

    lesson_activities itself is created fresh by create_all (todo T3); this only matters for
    a database (such as a test or temporary one) that created the table before a later
    column, such as answer_copied_at (T3b-1), existed.
    """
    bind = engine if bind is None else bind
    inspector = inspect(bind)
    tables = inspector.get_table_names()
    for table, column, ddl in (
        ("lesson_activities", "answer_copied_at", "TIMESTAMP WITH TIME ZONE"),
        ("lesson_activities", "criteria", "JSONB" if bind.dialect.name == "postgresql" else "JSON"),
        ("lesson_assets", "hidden_from_learners", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ("lesson_assets", "answer_version", "INTEGER"),
        ("lesson_activities", "answer_set_by", "INTEGER REFERENCES users(id) ON DELETE SET NULL"),
    ):
        if table in tables and column not in {c["name"] for c in inspector.get_columns(table)}:
            with bind.begin() as connection:
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.auto_create_tables:
        models.Base.metadata.create_all(bind=engine)
        _ensure_user_columns()
        _ensure_template_columns()
        _ensure_lesson_activity_columns()
        _ensure_html_columns()
        with SessionLocal() as db:
            ensure_official_template_records(db)
    try:
        # A job left queued or running by the last process can never finish (todo T5).
        detection.fail_interrupted_jobs()
    except SQLAlchemyError:
        pass  # no training_jobs table yet: nothing was ever running
    try:
        reference_runner.requeue_interrupted()  # answer runs the last process did not finish (T8)
    except SQLAlchemyError:
        pass  # no lesson_activities table yet
    try:
        grading_runner.requeue_interrupted()  # submissions waiting or cut off by the restart (T9a)
    except SQLAlchemyError:
        pass  # no submissions table yet
    stop_purge = trash_purge.start()  # purges expired trash (Q247); unnamed covers stay (Q248)
    yield
    stop_purge.set()


app = FastAPI(title="VIPER Unified API", lifespan=lifespan)


# FastAPI receives a whole multipart body (to a temporary file) before it checks who is
# asking, so a lesson-file upload that already declares too much is refused here, before a
# byte of it is read. Registered before the other middleware, so it runs inside CORS and the
# browser can read the 413.
# shortcut: a chunked request has no Content-Length and passes (routers/lesson_assets.py
# still stops at the limit, after the body is received). In production the reverse proxy
# must cap the request body as well.
LESSON_UPLOAD_PATH = re.compile(r"/api/lessons/[^/]+/assets")  # any id the route may accept
MULTIPART_OVERHEAD_BYTES = 1024 * 1024


@app.middleware("http")
async def limit_lesson_upload(request: Request, call_next):
    if request.method == "POST":
        path = posixpath.normpath("/" + request.scope["path"].lstrip("/"))
        declared = request.headers.get("content-length", "")
        if LESSON_UPLOAD_PATH.fullmatch(path) and declared.isdecimal():
            # The larger of the two admin limits (todo D2); the router applies each one itself.
            current = await run_in_threadpool(platform_settings.read_now)
            limit_mb = max(current["lesson_file_mb"], current["lesson_dataset_mb"])
            if int(declared) > limit_mb * 1024 * 1024 + MULTIPART_OVERHEAD_BYTES:
                return JSONResponse({"detail": f"ไฟล์ใหญ่เกินไป ขนาดสูงสุด {limit_mb} MB"}, status_code=413)
    return await call_next(request)


# FastAPI reads and JSON-decodes a request's whole body itself, inside its own routing
# code, before any Depends (lesson_assets.require_lesson_asset_access included) runs — so a
# dependency can only reject an oversized body after it was already read in full, and a
# chunked body (no Content-Length) would never be capped at all. This middleware streams
# and counts the body itself, before FastAPI gets to it, for exactly the seven processing
# routers that dependency is wired to below.
PROCESSING_INPUT_PREFIXES = (
    "/api/feature/", "/api/match/", "/api/alignment/",
    "/api/quality/", "/api/classify/", "/api/detection/", "/api/evaluation/",
)


@app.middleware("http")
async def limit_processing_body(request: Request, call_next):
    if request.method == "POST" and request.scope["path"].startswith(PROCESSING_INPUT_PREFIXES):
        chunks = bytearray()
        async for chunk in request.stream():
            chunks += chunk
            if len(chunks) > lesson_assets.MAX_PROCESSING_BODY_BYTES:
                return JSONResponse({"detail": "Request body too large"}, status_code=413)
        request._body = bytes(chunks)  # cached the way Starlette's own Request.body() does
    return await call_next(request)


app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    session_cookie="viper_session",
    max_age=8 * 60 * 60,
    same_site="lax",
    # Secure cookie when the backend is served over HTTPS; plain http stays usable on localhost.
    https_only=settings.backend_url.startswith("https://"),
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Total-Count"],
)

ensure_dirs(UPLOAD_DIR)


def _lesson_asset_storage_key(asset_id: int) -> str | None:
    """storage_key of a live lesson asset, for utils_io.resolve_image_path (T3b-1).

    A short-lived session of its own: resolve_image_path is called from inside the
    processing handlers, which already hold their own request-scoped db session, and this
    runs independently of that. Permission was already checked by
    lesson_assets.require_lesson_asset_access before the handler started.

    Goes through app.dependency_overrides for get_db (falling back to get_db itself), the
    same as FastAPI resolving Depends(get_db) would, so a test that overrides get_db with
    its own engine (as every test in this project does) is read from correctly here too,
    not from the real SessionLocal/engine.
    """
    session_dependency = app.dependency_overrides.get(get_db, get_db)
    db_generator = session_dependency()
    db = next(db_generator)
    try:
        asset = db.get(models.LessonAsset, asset_id)
        return asset.storage_key if asset is not None and asset.deleted_at is None else None
    finally:
        db_generator.close()


utils_io.set_lesson_asset_lookup(_lesson_asset_storage_key)

# F3: /api/upload limits. 200 MB per file covers model weights (.pt/.pth) for the U-Net node;
# 200 files and 1 GB per request leave room for a YOLO dataset picked in Multi Image Input.
# Since todo D2 the per-file limit is the admin setting upload_file_mb; this is its default.
MAX_UPLOAD_FILE_BYTES = 200 * 1024 * 1024
MAX_UPLOAD_BATCH_BYTES = 1024 * 1024 * 1024
MAX_UPLOAD_FILES = 200
UPLOAD_CHUNK_BYTES = 1024 * 1024


@app.middleware("http")
async def static_nosniff(request: Request, call_next):
    # Files under /static are served by extension; nosniff stops a browser from
    # guessing another type (such as HTML) from the bytes.
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# /static never answers under these. private/ holds copies of files that need a permission
# check. Dumps of the real database once sat in backups/ and could be downloaded without
# signing in; they are in ~/viper-backups now, and the path stays closed.
BLOCKED_STATIC_PREFIXES = ("/static/private", "/static/backups")


@app.middleware("http")
async def hide_private_cache(request: Request, call_next):
    # The path is
    # compared the way StaticFiles resolves it (scope path with "//", "." and ".."
    # removed; url.path would stop at a decoded "?") and without case, because the
    # macOS disk also opens /static/Private/.
    path = posixpath.normpath("/" + request.scope["path"].lstrip("/")).casefold()
    if any(path == prefix or path.startswith(prefix + "/") for prefix in BLOCKED_STATIC_PREFIXES):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return await call_next(request)


app.mount("/static", StaticFiles(directory=OUT), name="static")
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(trash.router)
app.include_router(me.router)
app.include_router(templates.router)
app.include_router(courses.router)
app.include_router(courses.lessons_router)
app.include_router(lesson_assets.router)
app.include_router(lesson_activities.router)
app.include_router(lesson_activities.answer_template_router)
app.include_router(lesson_activities.draft_router)
app.include_router(submissions.router)
processing_audit_required = [Depends(audit_processing_activity)]
# The lesson-asset check runs first (T3b-1): it must reject before audit_processing_activity
# starts timing the request, and well before the handler itself runs. Not on /api/upload,
# which takes multipart files, never the JSON a lesson-asset reference would appear in.
processing_input_required = [Depends(lesson_assets.require_lesson_asset_access), *processing_audit_required]
app.include_router(features.router,       prefix="/api/feature", dependencies=processing_input_required)
app.include_router(matching.router,       prefix="/api/match", dependencies=processing_input_required)
app.include_router(alignment.router,      prefix="/api/alignment", dependencies=processing_input_required)
app.include_router(quality.router,        prefix="/api/quality", dependencies=processing_input_required)
app.include_router(classification.router, prefix="/api/classify", dependencies=processing_input_required)
app.include_router(detection.router,      prefix="/api/detection", dependencies=processing_input_required)
app.include_router(evaluation.router,     prefix="/api/evaluation", dependencies=processing_input_required)
app.include_router(frequency.router,      prefix="/api/frequency", dependencies=processing_input_required)
# app.include_router(enhancement.router,    prefix="/api/enhancement")
# app.include_router(restoration.router,    prefix="/api/restoration")
# app.include_router(segmentation.router,   prefix="/api/segmentation")


@app.get("/api/upload-limits")
def upload_limits(db: Session = Depends(get_db)):
    """The size limits of the admin settings (todo D2), in MB, for the pages that warn before sending.

    Open to anyone: it is only these numbers, and a 401 here would sign a guest out of the page."""
    current = platform_settings.read(db)
    return {name: current[name] for name in ("lesson_file_mb", "lesson_dataset_mb", "template_cover_mb")}


@app.post("/api/upload", dependencies=processing_audit_required)
async def api_upload(files: list[UploadFile] = File(...)):
    # The type comes from the bytes and the server picks the extension; the bytes
    # are stored unchanged, so the image a node processes is the one uploaded.
    # Every file is checked before any is written, so a rejected batch leaves nothing behind.
    # F3: each file streams to a temporary ".part" file in chunks with size limits, so memory
    # holds one file at most; the batch is renamed into place only when every file passed.
    if len(files) > MAX_UPLOAD_FILES:
        raise HTTPException(status_code=413, detail=f"Upload at most {MAX_UPLOAD_FILES} files at a time")
    file_limit = (await run_in_threadpool(platform_settings.read_now))["upload_file_mb"] * 1024 * 1024
    ensure_dirs(UPLOAD_DIR)
    parts: list[tuple[str, str, str]] = []  # (client filename, temporary path, extension)
    try:
        total = 0
        for f in files:
            part = os.path.join(UPLOAD_DIR, f"{uuid.uuid4().hex}.part")
            parts.append((f.filename, part, ""))
            size = 0
            with open(part, "wb") as out:
                while chunk := await f.read(UPLOAD_CHUNK_BYTES):
                    size += len(chunk)
                    total += len(chunk)
                    if size > file_limit:
                        raise HTTPException(
                            status_code=413,
                            detail=f"{f.filename}: each file must be {file_limit // (1024 * 1024)} MB or smaller",
                        )
                    if total > MAX_UPLOAD_BATCH_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail=f"One upload must be {MAX_UPLOAD_BATCH_BYTES // (1024 * 1024)} MB or smaller in total",
                        )
                    out.write(chunk)
            with open(part, "rb") as written:
                contents = written.read()
            try:
                ext = checked_upload_extension(f.filename, contents)
            except UploadRejected as exc:
                raise HTTPException(status_code=422, detail=f"{f.filename}: {exc}") from exc
            parts[-1] = (f.filename, part, ext)
    except BaseException:
        for _, part, _ in parts:
            if os.path.exists(part):
                os.remove(part)
        raise

    saved = []
    for filename, part, ext in parts:
        path = os.path.join(UPLOAD_DIR, f"{uuid.uuid4().hex}{ext}")
        os.replace(part, path)
        url = static_url(path)
        saved.append({
            "name": filename,
            # F13: "path" was the absolute path on the server (folders and the OS account name).
            # Every processing route resolves /static/... to the file (resolve_image_path), and
            # the Image Input nodes send this value as image_path, so it is the same URL now.
            "path": url,
            "url": url,
        })
    return {"files": saved}


@app.get("/api/health/db")
def database_health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    return {"status": "ok", "database": "postgresql"}
