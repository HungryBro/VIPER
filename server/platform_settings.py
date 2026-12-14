"""Admin settings (todo T11). A setting without a row has its default. Read at run time, never cached."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import PlatformSetting

# name: (min, max, default)
SETTINGS = {
    "trash_retention_days": (7, 30, 30),  # used by the trash (todo T12)
    "grading_timeout_minutes": (1, 30, 5),  # for a Lab that sets no timeout_minutes of its own
    "grading_concurrency": (1, 8, 4),
}


def read(db: Session) -> dict[str, int]:
    stored = dict(db.execute(select(PlatformSetting.key, PlatformSetting.value)).all())
    return {name: stored.get(name, default) for name, (_, _, default) in SETTINGS.items()}
