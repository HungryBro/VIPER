# server/utils_io.py
"""Where VIPER keeps files, and how a reference to one becomes a path on disk.

Every module that needs the project layout reads it from here.
"""
import io
import logging
import os
import re
import shutil
import uuid
import json
import zipfile
from pathlib import Path
from urllib.parse import urlparse
from typing import Callable, Optional
from fastapi import UploadFile

logger = logging.getLogger(__name__)

# --- Path Configuration ---
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.getenv("N2N_OUT", os.path.join(PROJECT_ROOT, "outputs"))
UPLOAD_DIR = os.path.join(OUT, "uploads")
# Files that must outlive outputs/ and are opened only through an endpoint that
# checks permission. Never mounted by /static.
STORAGE_DIR = os.path.realpath(os.getenv("VIPER_STORAGE_DIR", os.path.join(PROJECT_ROOT, "storage")))
# Rebuildable copies of storage files for the processing handlers, which only read
# under OUT. main.py answers 404 to every /static/private/ request.
PRIVATE_CACHE_DIR = os.path.join(OUT, "private")

# Result JSONs record absolute paths from the machine that produced them. The
# bundled samples were produced elsewhere, so a recorded path that no longer
# exists is looked up by file name in these folders under OUT, in this order.
_SEARCH_SUBDIRS = (
    os.path.join("samples", "json", "matching"),
    os.path.join("samples", "json", "alignment"),
    "samples",
    "uploads",
    "",
)


def ensure_dirs(*paths: str) -> None:
    for p in paths: os.makedirs(p, exist_ok=True)


def _inside_out(path: str) -> str:
    """`path` with links and `..` resolved, or ValueError when that lands outside OUT.

    Files under OUT are served by /static, so a client path that reached anywhere
    else could copy any server file (such as .env) to where anyone can download it.
    """
    real = os.path.realpath(path)
    root = os.path.realpath(OUT)
    if os.path.commonpath([real, root]) != root:
        raise ValueError("File must be inside the VIPER outputs folder")
    return real


# Set once at app startup (server/main.py's set_lesson_asset_lookup) to map a lesson asset's
# id to its storage/ key. Kept as a plug-in callback, not an import of the ORM models, so this
# low-level module stays free of a dependency on server.models.
_lesson_asset_lookup: Optional[Callable[[int], Optional[str]]] = None

# Whoever is allowed to use a lesson's own file as processing input has already been checked
# by the require_lesson_asset_access dependency (server/routers/lesson_assets.py), which runs
# before any processing handler. This module only turns the id into a file; it never re-checks
# who is asking (it cannot: it has no request or session here).
_LESSON_ASSET_FILE_URL = re.compile(r"^/api/lesson-assets/(\d+)/file$")


def set_lesson_asset_lookup(lookup: Callable[[int], Optional[str]]) -> None:
    global _lesson_asset_lookup
    _lesson_asset_lookup = lookup


def resolve_image_path(p: str) -> str:
    """Map a URL or /static path sent by the frontend to its file under OUT.

    Raises ValueError for a reference that points outside OUT.
    """
    if not p: return p
    if p.startswith("http://") or p.startswith("https://"):
        path_part = urlparse(p).path or ""
    else:
        path_part = p

    asset_match = _LESSON_ASSET_FILE_URL.fullmatch(path_part)
    if asset_match:
        if _lesson_asset_lookup is None:
            raise ValueError("Lesson asset lookup is not configured")
        key = _lesson_asset_lookup(int(asset_match.group(1)))
        if key is None:
            raise ValueError(f"Lesson asset not found: {asset_match.group(1)}")
        return materialize(key)

    if path_part.startswith("/static/"):
        rel = path_part[len("/static/"):]
        return _inside_out(os.path.join(OUT, rel.lstrip("/")))

    if "/uploads/" in path_part:
        name = Path(path_part).name
        return _inside_out(os.path.join(UPLOAD_DIR, name))
    # An absolute path the server returned earlier (a result's json_path or dataset_yaml).
    return _inside_out(p)


def storage_path(key: str) -> str:
    """The file under STORAGE_DIR that a stored key names.

    Raises ValueError for a key that is not a plain relative path or that resolves
    (through a link) to somewhere outside STORAGE_DIR.
    """
    if not key or os.path.isabs(key) or ".." in key.replace("\\", "/").split("/"):
        raise ValueError("Invalid storage key")
    real = os.path.realpath(os.path.join(STORAGE_DIR, key))
    if real == STORAGE_DIR or os.path.commonpath([real, STORAGE_DIR]) != STORAGE_DIR:
        raise ValueError("Invalid storage key")
    return real


def store_bytes(subdir: str, data: bytes, ext: str) -> str:
    """Write `data` under STORAGE_DIR/subdir with a new name; return its key (what the DB keeps)."""
    if not re.fullmatch(r"\.[a-z0-9]+", ext):
        raise ValueError("Invalid file extension")
    key = f"{subdir}/{uuid.uuid4().hex}{ext}"
    path = storage_path(key)
    ensure_dirs(os.path.dirname(path))
    part = f"{path}.part"
    try:
        with open(part, "wb") as out:
            out.write(data)
        os.replace(part, path)  # a reader never sees a half-written file
    except BaseException:
        if os.path.exists(part):
            os.remove(part)
        raise
    return key


def materialize(key: str) -> str:
    """Copy a stored file into PRIVATE_CACHE_DIR when missing or changed in size; return that path."""
    source = storage_path(key)
    cached = _inside_out(os.path.join(PRIVATE_CACHE_DIR, key))
    if not os.path.isfile(cached) or os.path.getsize(cached) != os.path.getsize(source):
        ensure_dirs(os.path.dirname(cached))
        part = f"{cached}.{uuid.uuid4().hex}.part"
        shutil.copyfile(source, part)
        os.replace(part, cached)
    return cached


def locate_file(path: str) -> str:
    """Find the file a request or a result JSON refers to; return `path` unchanged if none exists."""
    if not path or os.path.exists(path): return path

    try:
        mapped = resolve_image_path(path)
    except ValueError:
        mapped = ""  # a path recorded on another machine; looked up by name below
    if mapped and os.path.exists(mapped): return mapped

    name = os.path.basename(path)
    for sub in _SEARCH_SUBDIRS:
        candidate = os.path.join(OUT, sub, name)
        if os.path.exists(candidate): return candidate

    in_project = os.path.join(PROJECT_ROOT, path.lstrip("/"))
    if os.path.exists(in_project): return in_project
    return path


def read_json(path: str) -> dict:
    if not os.path.exists(path):
        raise FileNotFoundError(f"JSON file not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


async def save_upload(f: UploadFile, dst_dir: str) -> str:
    ensure_dirs(dst_dir)
    ext = os.path.splitext(f.filename)[1] or ".bin"
    fname = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(dst_dir, fname)
    with open(path, "wb") as out:
        out.write(await f.read())
    return path


# --- Checked uploads (B1, C2) ---
# The type of an uploaded file comes from its bytes, never from the client's
# filename or content-type, and the server picks the extension. Files under
# /static are served by extension, so an HTML or SVG file renamed to .png, or a
# .png that is really HTML, must never be stored as is.

# Image formats /api/upload has always taken (the Image Input nodes accept
# .jpg .jpeg .png .bmp .webp .tif .tiff). MPO is how Pillow reports a JPEG from
# some phone cameras.
UPLOAD_IMAGE_EXTENSIONS = {
    "JPEG": ".jpg",
    "MPO": ".jpg",
    "PNG": ".png",
    "BMP": ".bmp",
    "WEBP": ".webp",
    "TIFF": ".tif",
}
# The U-Net node uploads its weights through /api/upload. A PyTorch file is a
# zip archive (current format) or a pickle stream (legacy format).
UPLOAD_MODEL_EXTENSIONS = {".pt", ".pth"}
_ZIP_MAGIC = b"PK\x03\x04"
_PICKLE_PROTOCOL_BYTE = 0x80

COVER_IMAGE_FORMATS = {"JPEG": ".jpg", "MPO": ".jpg", "PNG": ".png", "WEBP": ".webp"}


class UploadRejected(ValueError):
    """The uploaded bytes are not a file type this endpoint accepts."""


def _pillow_open():
    """PIL.Image.open as Pillow ships it.

    Once ultralytics is imported it replaces PIL.Image.open with a wrapper that, when a file is
    not an image it knows, pip-installs pi-heif into the running environment (or raises
    ModuleNotFoundError when auto-install is off). An upload check must only ask Pillow, never
    install packages, so it uses the original function that ultralytics keeps.
    """
    from PIL import Image

    opener = Image.open
    if getattr(opener, "__module__", "").startswith("ultralytics"):
        from ultralytics.utils import patches

        opener = getattr(patches, "_image_open", opener)
    return opener


def detect_image_format(contents: bytes) -> Optional[str]:
    """Pillow's format name for these bytes ("JPEG", "PNG", ...), or None if they are not an image."""
    from PIL import Image, UnidentifiedImageError

    try:
        with _pillow_open()(io.BytesIO(contents)) as image:
            image_format = image.format
            image.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError, ImportError):
        return None
    return image_format


def checked_upload_extension(filename: Optional[str], contents: bytes) -> str:
    """The extension to store an /api/upload file under, decided from its bytes."""
    image_format = detect_image_format(contents)
    if image_format in UPLOAD_IMAGE_EXTENSIONS:
        return UPLOAD_IMAGE_EXTENSIONS[image_format]

    client_ext = os.path.splitext(filename or "")[1].lower()
    if client_ext in UPLOAD_MODEL_EXTENSIONS and (
        contents.startswith(_ZIP_MAGIC) or (contents[:1] and contents[0] == _PICKLE_PROTOCOL_BYTE)
    ):
        return client_ext
    raise UploadRejected(
        "Unsupported file: upload a JPEG, PNG, BMP, WebP or TIFF image, or a .pt/.pth model file"
    )


# --- Lesson files (T1) ---
# Stricter than /api/upload and separate from it: no model files by upload.
# Since todo D2 these two are the admin settings lesson_file_mb and lesson_dataset_mb; here are their defaults.
MAX_LESSON_FILE_BYTES = 20 * 1024 * 1024  # image, PDF, docx, pptx
MAX_LESSON_DATASET_BYTES = 200 * 1024 * 1024  # dataset zip
MAX_ZIP_ENTRIES = 20_000
MAX_ZIP_UNPACKED_BYTES = 2 * 1024 * 1024 * 1024

_LESSON_IMAGES = {
    "JPEG": (".jpg", "image/jpeg"),
    "MPO": (".jpg", "image/jpeg"),
    "PNG": (".png", "image/png"),
    "WEBP": (".webp", "image/webp"),
}
_OOXML = {
    "word/": (".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "ppt/": (".pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
}
# A torch checkpoint is itself a zip (with data.pkl inside), so these are refused by name
# inside a zip as well as on the uploaded file.
_PICKLE_EXTENSIONS = (".pt", ".pth", ".pkl", ".pickle", ".ckpt")
_LESSON_TYPES_MESSAGE = (
    "ไฟล์ชนิดนี้อัปโหลดไม่ได้ รับเฉพาะภาพ JPEG, PNG, WebP, ไฟล์ PDF, docx, pptx และ dataset แบบ zip"
)
_MODEL_MESSAGE = "อัปโหลดไฟล์ model (.pt, .pth หรือ pickle) ไม่ได้"


def lesson_asset_limit(
    first_bytes: bytes, file_bytes: int = MAX_LESSON_FILE_BYTES, dataset_bytes: int = MAX_LESSON_DATASET_BYTES
) -> int:
    """The size limit to stop reading at, before the type is fully known."""
    return dataset_bytes if first_bytes.startswith(_ZIP_MAGIC) else file_bytes


def _checked_zip_names(contents: bytes) -> list[str]:
    """Entry names of a zip that is safe to unpack later (the listing only; nothing is unpacked)."""
    try:
        with zipfile.ZipFile(io.BytesIO(contents)) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, ValueError, NotImplementedError, OSError) as exc:
        raise UploadRejected("ไฟล์ zip เสียหรืออ่านไม่ได้") from exc
    if not any(not entry.is_dir() for entry in entries):
        raise UploadRejected("ไฟล์ zip ว่าง")
    if len(entries) > MAX_ZIP_ENTRIES:
        raise UploadRejected(f"zip มีไฟล์เกิน {MAX_ZIP_ENTRIES:,} ไฟล์")
    # shortcut: these are the sizes the zip declares; whatever unpacks it must also stop at them.
    if sum(entry.file_size for entry in entries) > MAX_ZIP_UNPACKED_BYTES:
        raise UploadRejected(f"ขนาดรวมหลังแตก zip เกิน {MAX_ZIP_UNPACKED_BYTES // 1024 ** 3} GB")
    for entry in entries:
        name = entry.filename.replace("\\", "/")
        if name.startswith("/") or re.match(r"[A-Za-z]:", name) or ".." in name.split("/"):
            raise UploadRejected("zip มีชื่อไฟล์ที่ชี้ออกนอกโฟลเดอร์")
        if (entry.external_attr >> 16) & 0o170000 == 0o120000:
            raise UploadRejected("zip มี symlink")
        if name.lower().endswith(_PICKLE_EXTENSIONS):
            raise UploadRejected(_MODEL_MESSAGE)
    return [entry.filename for entry in entries]


def checked_lesson_asset(filename: Optional[str], contents: bytes) -> tuple[str, str, str]:
    """(kind, extension, content type) of a lesson file, decided from its bytes.

    The client's name only ever causes a refusal (a model extension), never an acceptance.
    """
    if os.path.splitext(filename or "")[1].lower() in _PICKLE_EXTENSIONS:
        raise UploadRejected(_MODEL_MESSAGE)
    image_format = detect_image_format(contents)
    if image_format in _LESSON_IMAGES:
        return ("image", *_LESSON_IMAGES[image_format])
    if contents.startswith(b"%PDF-"):
        return "document", ".pdf", "application/pdf"
    if contents.startswith(_ZIP_MAGIC):
        names = _checked_zip_names(contents)
        if "[Content_Types].xml" in names:
            for folder, (ext, content_type) in _OOXML.items():
                if any(name.startswith(folder) for name in names):
                    return "document", ext, content_type
        return "dataset", ".zip", "application/zip"
    raise UploadRejected(_LESSON_TYPES_MESSAGE)


# A YOLO dataset YAML (routers/detection.py, routers/evaluation.py) is a path on this
# server, not a reference the client should be able to point anywhere: resolve_image_path
# alone is not enough, because the file itself may name a 'path'/'train'/'val'/'test' that
# leads outside OUT, the way ultralytics.data.utils.check_det_dataset resolves it. This
# closes that: every path the YAML points at (including inside it) must stay under OUT.
# See tasks/plan.md's security section for when this gap existed and what to check in logs.
_DATASET_YAML_REJECTED = "Dataset YAML ใช้ไม่ได้"


def require_dataset_yaml(value: str) -> str:
    """`value` if it and every path named inside it resolve under OUT; else raises ValueError.

    The error never carries file contents or a server-side path: those go to the log only.
    """
    import yaml

    try:
        real = resolve_image_path(value)
    except ValueError:
        logger.warning("dataset_yaml outside OUT rejected: %r", value)
        raise ValueError(_DATASET_YAML_REJECTED)
    if not os.path.isfile(real):
        logger.warning("dataset_yaml not found: %r -> %r", value, real)
        raise ValueError(_DATASET_YAML_REJECTED)

    try:
        with open(real, "r", encoding="utf-8") as handle:
            config = yaml.safe_load(handle) or {}
    except Exception:
        logger.warning("dataset_yaml unreadable: %r", real, exc_info=True)
        raise ValueError(_DATASET_YAML_REJECTED)
    if not isinstance(config, dict):
        logger.warning("dataset_yaml not a mapping: %r", real)
        raise ValueError(_DATASET_YAML_REJECTED)

    # Mirrors how ultralytics resolves these keys: 'path' relative to the YAML's own folder
    # (or absolute), the rest relative to 'path' (or absolute). Each must land under OUT.
    root_value = config.get("path")
    root_candidate = root_value if isinstance(root_value, str) and root_value.strip() else os.path.dirname(real)
    try:
        root = _inside_out(root_candidate if os.path.isabs(root_candidate) else os.path.join(os.path.dirname(real), root_candidate))
    except ValueError:
        logger.warning("dataset_yaml 'path' outside OUT: %r in %r", root_value, real)
        raise ValueError(_DATASET_YAML_REJECTED)

    for key in ("path", "train", "val", "test"):
        raw = config.get(key)
        if raw is None:
            continue
        for item in (raw if isinstance(raw, list) else [raw]):
            if not isinstance(item, str):
                logger.warning("dataset_yaml '%s' is not a path string: %r in %r", key, item, real)
                raise ValueError(_DATASET_YAML_REJECTED)
            candidate = item if os.path.isabs(item) else os.path.join(root, item)
            try:
                _inside_out(candidate)
            except ValueError:
                logger.warning("dataset_yaml '%s' outside OUT: %r in %r", key, item, real)
                raise ValueError(_DATASET_YAML_REJECTED)
    return value


def reencode_cover(contents: bytes) -> tuple[bytes, str, str]:
    """Decode a cover image and encode its pixels afresh; returns (bytes, Pillow format, extension).

    Only what Pillow decodes as JPEG, PNG or WebP is accepted. Writing the pixels
    again drops anything else the file carried (scripts, trailing data, metadata).
    """
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with _pillow_open()(io.BytesIO(contents)) as image:
            image_format = image.format
            if image_format not in COVER_IMAGE_FORMATS:
                raise UploadRejected("Cover image must be a JPEG, PNG, or WebP file")
            image.load()
            # Re-encoding drops EXIF, so apply its rotation to the pixels first.
            pixels = ImageOps.exif_transpose(image)
    except UploadRejected:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError, ImportError) as exc:
        raise UploadRejected("Cover image must be a JPEG, PNG, or WebP file") from exc

    save_format = "JPEG" if image_format == "MPO" else image_format
    if save_format == "JPEG" and pixels.mode not in ("RGB", "L"):
        pixels = pixels.convert("RGB")
    options = {"quality": 90} if save_format in ("JPEG", "WEBP") else {}
    buffer = io.BytesIO()
    pixels.save(buffer, format=save_format, **options)
    return buffer.getvalue(), save_format, COVER_IMAGE_FORMATS[image_format]


def save_reencoded_cover(contents: bytes, dst_dir: str) -> tuple[str, str]:
    """reencode_cover written to a new file in dst_dir; returns (path, Pillow format)."""
    data, save_format, ext = reencode_cover(contents)
    ensure_dirs(dst_dir)
    path = os.path.join(dst_dir, f"{uuid.uuid4().hex}{ext}")
    with open(path, "wb") as out:
        out.write(data)
    return path, save_format


def static_url(abs_path: str) -> Optional[str]:
    """The /static URL that serves a file stored under OUT."""
    if not abs_path: return None
    try:
        rel = os.path.relpath(abs_path, OUT).replace("\\", "/")
        return f"/static/{rel}"
    except ValueError:
        return None
