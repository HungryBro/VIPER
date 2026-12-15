"""Admin settings (todo T11). A setting without a row has its default. Read at run time, never cached."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import PlatformSetting

# name: (min, max, default)
SETTINGS = {
    "trash_retention_days": (7, 30, 30),  # used by the trash (todo T12)
    "grading_timeout_minutes": (1, 30, 5),  # for a Lab that sets no timeout_minutes of its own
    "grading_concurrency": (1, 8, 4),
    # Running and training (todo D2). Concurrency: the pool is as big as the max, the setting limits it.
    "yolo_train_concurrency": (1, 4, 1),  # server/routers/detection.py, was max_workers=1
    "reference_concurrency": (1, 4, 1),  # server/reference_runner.py, was max_workers=1
    # Ceilings of a free Lab training (YOLOTrainReq). Their floors stay the old ge of the fields.
    "train_epochs_max": (1, 1000, 300),
    "train_image_size_max": (32, 2560, 1280),
    "train_batch_max": (1, 512, 128),
    # Uploads, in MB (the page shows MB): 1 to 1024.
    "upload_file_mb": (1, 1024, 200),  # /api/upload per file (main.MAX_UPLOAD_FILE_BYTES)
    "lesson_file_mb": (1, 1024, 20),  # image, PDF, docx, pptx (utils_io.MAX_LESSON_FILE_BYTES)
    "lesson_dataset_mb": (1, 1024, 200),  # dataset zip (utils_io.MAX_LESSON_DATASET_BYTES)
    "template_cover_mb": (1, 1024, 5),  # template cover (routers/templates.MAX_TEMPLATE_COVER_BYTES)
}


def read(db: Session) -> dict[str, int]:
    stored = dict(db.execute(select(PlatformSetting.key, PlatformSetting.value)).all())
    return {name: stored.get(name, default) for name, (_, _, default) in SETTINGS.items()}


def read_now() -> dict[str, int]:
    """read() in a session of its own, for code that has none (a worker thread, a middleware)."""
    from .routers.detection import _job_db  # late: the router imports this module

    with _job_db() as db:
        return read(db)
