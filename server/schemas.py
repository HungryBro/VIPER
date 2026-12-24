from datetime import datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator, BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints, field_validator,
    model_validator,
)

from .html_sanitize import MAX_HTML_LENGTH, sanitize_html
from .name_login import name_key
from .node_catalog import LESSON_NODE_TYPES
from .platform_settings import SETTINGS


def _setting_range(name: str) -> dict:
    low, high, _ = SETTINGS[name]
    return {"ge": low, "le": high}


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str
    avatar_url: str | None
    role: str
    status: str
    banned_until: datetime | None
    can_teach: bool = False


class NameLogin(BaseModel):
    """extra="forbid": nobody can send a role or can_teach with a new name."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)] | None = None

    @field_validator("name")
    @classmethod
    def printable(cls, value: str) -> str:
        # Invisible characters would make a name that looks the same as someone else's.
        if not value.isprintable():
            raise ValueError("name has characters that cannot be shown")
        return " ".join(value.split())


class AdminUserPublic(UserPublic):
    provider: str
    last_login_at: datetime | None
    created_at: datetime
    group_id: int | None = None  # admins only: never add this to UserPublic


def _group_name(value: str) -> str:
    value = " ".join(value.split())
    # NFKC can make the comparison key far longer than the name, so the key is checked too.
    if not value.isprintable() or not 1 <= len(value) <= 80 or len(name_key(value)) > 255:
        raise ValueError("name must be 1 to 80 characters that can be shown")
    return value


class AdminGroupName(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, AfterValidator(_group_name)]


class AdminGroup(BaseModel):
    id: int
    name: str
    members: int


class AdminUserDeletion(BaseModel):
    """What deleting an account would do (Q293)."""

    blockers: list[str]
    counts: dict[str, int]


class AdminUserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["admin", "user"] | None = None
    status: Literal["active", "banned"] | None = None
    banned_until: datetime | None = None
    can_teach: StrictBool | None = None


def _unique_ids(value: list[int]) -> list[int]:
    if len(set(value)) != len(value):
        raise ValueError("user_ids must be unique")
    return value


# The accounts one bulk request may name.
UserPicks = Annotated[list[int], Field(min_length=1, max_length=500), AfterValidator(_unique_ids)]


class AdminUserBulk(AdminUserUpdate):
    """One order for several accounts (B1). dry_run answers the same and writes nothing."""

    user_ids: UserPicks
    dry_run: StrictBool = False
    # Moving to a group (B3) is an order here only, not on PATCH. null means "no group".
    group_id: StrictInt | None = None

    @model_validator(mode="after")
    def one_order(self):
        orders = self.model_fields_set & {"role", "status", "can_teach", "group_id"}
        # Only group_id means something when it is sent as null.
        if len(orders) != 1 or any(name != "group_id" and getattr(self, name) is None for name in orders):
            raise ValueError("send exactly one of role, status, can_teach or group_id")
        if "banned_until" in self.model_fields_set and self.status != "banned":
            raise ValueError("banned_until requires status='banned'")
        return self


class AdminUserSkipped(BaseModel):
    id: int
    display_name: str
    reason: str


class AdminUserBulkResult(BaseModel):
    updated: list[AdminUserPublic]
    skipped: list[AdminUserSkipped]
    leaving: dict[int, str] = {}  # a group order only: the group each updated account leaves


class AdminUserBulkDelete(BaseModel):
    """Delete several accounts (B2). expected: how many the admin confirmed after a dry_run."""

    model_config = ConfigDict(extra="forbid")

    user_ids: UserPicks
    dry_run: StrictBool = False
    expected: StrictInt | None = None

    @model_validator(mode="after")
    def confirmed(self):
        if not self.dry_run and self.expected is None:
            raise ValueError("expected is required unless dry_run")
        return self


class AdminUserDoomed(BaseModel):
    id: int
    display_name: str
    email: str


class AdminUserBulkDeleteResult(BaseModel):
    deleted: list[AdminUserDoomed]  # with dry_run: who would be
    skipped: list[AdminUserSkipped]
    counts: dict[str, int]  # the total of what goes with them


class AdminSettings(BaseModel):
    trash_retention_days: int
    grading_timeout_minutes: int
    grading_concurrency: int
    yolo_train_concurrency: int
    reference_concurrency: int
    train_epochs_max: int
    train_image_size_max: int
    train_batch_max: int
    upload_file_mb: int
    lesson_file_mb: int
    lesson_dataset_mb: int
    template_cover_mb: int


class AdminSettingsUpdate(BaseModel):
    """Only what is sent changes; null is not a value."""

    model_config = ConfigDict(extra="forbid")

    trash_retention_days: int = Field(None, strict=True, **_setting_range("trash_retention_days"))
    grading_timeout_minutes: int = Field(None, strict=True, **_setting_range("grading_timeout_minutes"))
    grading_concurrency: int = Field(None, strict=True, **_setting_range("grading_concurrency"))
    yolo_train_concurrency: int = Field(None, strict=True, **_setting_range("yolo_train_concurrency"))
    reference_concurrency: int = Field(None, strict=True, **_setting_range("reference_concurrency"))
    train_epochs_max: int = Field(None, strict=True, **_setting_range("train_epochs_max"))
    train_image_size_max: int = Field(None, strict=True, **_setting_range("train_image_size_max"))
    train_batch_max: int = Field(None, strict=True, **_setting_range("train_batch_max"))
    upload_file_mb: int = Field(None, strict=True, **_setting_range("upload_file_mb"))
    lesson_file_mb: int = Field(None, strict=True, **_setting_range("lesson_file_mb"))
    lesson_dataset_mb: int = Field(None, strict=True, **_setting_range("lesson_dataset_mb"))
    template_cover_mb: int = Field(None, strict=True, **_setting_range("template_cover_mb"))


class TrashItem(BaseModel):
    kind: Literal["course", "lesson", "lab"]
    id: int
    name: str
    context: str  # course code, or the course a lesson or Lab is in
    deleted_by: str | None
    reason: str | None
    deleted_at: datetime
    days_left: int


TRASH_PICK_LIMIT = 200  # rows one preview or permanent delete may name (Q246)


class TrashRef(BaseModel):
    kind: Literal["course", "lesson", "lab"]
    id: int


class TrashSelection(BaseModel):
    items: list[TrashRef] = Field(min_length=1, max_length=TRASH_PICK_LIMIT)


class TrashCounts(BaseModel):
    courses: int
    lessons: int
    labs: int
    files: int
    submissions: int
    enrollments: int


class TrashPreviewItem(TrashRef):
    name: str
    context: str
    included_in: str | None  # the picked course or lesson that already takes this row
    counts: TrashCounts  # what goes with this row, itself not counted


class TrashPreview(BaseModel):
    items: list[TrashPreviewItem]
    total: TrashCounts  # every row that would be deleted, each once


class AdminAuditActorPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str


class AdminAuditLogPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_id: int | None
    actor: AdminAuditActorPublic | None
    action: str
    target_type: str | None
    target_id: str | None
    details: dict[str, Any]
    request_path: str | None
    status_code: int | None
    created_at: datetime


class AdminAuditActionCount(BaseModel):
    action: str
    count: int


class WorkflowDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]


class TemplateOwnerPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    display_name: str
    avatar_url: str | None


class TemplateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    visibility: Literal["private", "public"] = "private"
    workflow: WorkflowDocument
    # Only an admin or a user with can_teach may send true (403 otherwise).
    is_official: StrictBool = False

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Template name cannot be blank")
        return cleaned

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str) -> str:
        return value.strip()


class TemplateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    visibility: Literal["private", "public"] | None = None
    workflow: WorkflowDocument | None = None
    # true marks an owned template as Official; false on an Official is rejected.
    is_official: StrictBool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Template name cannot be blank")
        return cleaned

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else value

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("At least one template field must be provided")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Template fields cannot be null")
        return self


class TemplateLessonSummary(BaseModel):
    """Which lesson a kind='lesson_answer' Template belongs to (todo T3b)."""

    lesson_id: int | None
    lesson_title: str | None
    course_id: int | None
    course_title: str | None
    deleted: bool


class TemplateSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    owner: TemplateOwnerPublic
    name: str
    description: str
    visibility: Literal["private", "public"]
    cover_url: str | None
    comments_enabled: bool
    is_official: bool = False
    official_key: str | None = None
    kind: Literal["regular", "lesson_answer"] = "regular"
    lesson: TemplateLessonSummary | None = None
    created_at: datetime
    updated_at: datetime


class TemplateDetail(TemplateSummary):
    workflow: WorkflowDocument


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def validate_body(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Comment cannot be blank")
        return cleaned


class CommentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    template_id: int
    author_id: int
    author: TemplateOwnerPublic
    body: str
    created_at: datetime


class AdminTemplateCommentsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comments_enabled: bool


class YOLOAnnotation(BaseModel):
    """One labelled box, as fractions of the image: centre x/y, width and height."""
    class_id: int = Field(ge=0)
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    width: float = Field(gt=0.0, le=1.0)
    height: float = Field(gt=0.0, le=1.0)


# ---- ข้อมูลของผู้ใช้เอง (/api/me/*) ----
# คีย์ใน metadata ของ audit log ที่ผู้ใช้เห็นได้ในประวัติของตัวเอง
# (ไม่รวม owner_id, deleted_by, ชื่อผู้ใช้อื่น หรือ from/to ของการเปลี่ยนสิทธิ์)
ME_ACTIVITY_DETAIL_KEYS = frozenset(
    {"category", "operation", "method", "duration_ms", "success", "visibility", "is_official", "template_id", "provider"}
)


class MeActivityPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    target_type: str | None
    target_id: str | None
    details: dict[str, Any]
    request_path: str | None
    status_code: int | None
    created_at: datetime

    @field_validator("details", mode="before")
    @classmethod
    def _only_safe_details(cls, value: Any) -> dict[str, Any]:
        if not isinstance(value, dict):
            return {}
        return {k: v for k, v in value.items() if k in ME_ACTIVITY_DETAIL_KEYS}


class MeSummary(BaseModel):
    template_count: int
    public_template_count: int
    run_count: int
    activity_count: int
    last_run_at: datetime | None
    last_activity_at: datetime | None
    last_login_at: datetime | None
    member_since: datetime


def _strip_course_text(value: Any) -> Any:
    # Runs before the length limits, so they apply to the stored value.
    return value.strip() if isinstance(value, str) else value


def _clean_course_code(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().upper() or None
    return value


class CourseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, max_length=20)
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=1000)

    _code = field_validator("code", mode="before")(_clean_course_code)
    _text = field_validator("title", "description", mode="before")(_strip_course_text)


class CourseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # A blank or null code means "keep the current code".
    code: str | None = Field(default=None, max_length=20)
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, min_length=1, max_length=1000)

    _code = field_validator("code", mode="before")(_clean_course_code)
    _text = field_validator("title", "description", mode="before")(_strip_course_text)

    @model_validator(mode="after")
    def reject_null_text(self):
        if any(getattr(self, field) is None for field in self.model_fields_set - {"code"}):
            raise ValueError("Course title and description cannot be null")
        return self


class CoursePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    owner_name: str
    code: str
    title: str
    description: str
    status: Literal["draft", "published", "archived"]
    created_at: datetime
    updated_at: datetime
    lesson_count: int
    enrolled_count: int
    enrolled: bool
    can_manage: bool
    # Sent to the course's managers only; others get null.
    publish_blockers: list[str] | None = None


class CourseStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["draft", "published", "archived"]


class CourseDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)

    # A blank reason is no reason.
    _reason = field_validator("reason", mode="before")(
        lambda value: (value.strip() or None) if isinstance(value, str) else value
    )


class EnrollmentPublic(BaseModel):
    # Carries learner emails: only the course's managers may receive it.
    user_id: int
    name: str
    email: str
    enrolled_at: datetime


class CoursePage(BaseModel):
    items: list[CoursePublic]
    next: str | None


LessonLevel = Literal["พื้นฐาน", "ปานกลาง", "ขั้นสูง"]


class LessonUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=120)
    subtitle: str | None = Field(default=None, max_length=200)
    # Markdown keeps its leading and trailing whitespace.
    content_md: str | None = Field(default=None, max_length=20000)
    content_html: str | None = Field(default=None, max_length=MAX_HTML_LENGTH)
    minutes: int | None = None
    level: LessonLevel | None = None

    _text = field_validator("title", "subtitle", mode="before")(_strip_course_text)

    @field_validator("content_html")
    @classmethod
    def clean_content_html(cls, value: str | None) -> str | None:
        return None if value is None else sanitize_html(value)

    @field_validator("minutes")
    @classmethod
    def clamp_minutes(cls, value: int | None) -> int | None:
        return None if value is None else max(1, min(600, value))

    @model_validator(mode="after")
    def reject_null(self):
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Lesson fields cannot be null")
        return self


class LessonActivitySummary(BaseModel):
    """What a lesson response says about its Lab: nothing from the answer."""

    model_config = ConfigDict(from_attributes=True)

    exists: bool = True
    version: int
    reference_status: str


class LessonPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course_id: int
    position: int
    title: str
    subtitle: str
    content_md: str
    content_html: str
    minutes: int
    level: LessonLevel
    color: str
    # Lab activities do not exist yet.
    activity: LessonActivitySummary | None = None


class LessonPreviewPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    course_id: int
    title: str
    subtitle: str


class LessonLookupPublic(BaseModel):
    locked: bool
    lesson: LessonPublic | LessonPreviewPublic


class LessonMove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: Literal[-1, 1]


# ---- ไฟล์ของบท (T1) ----
class LessonAssetLinkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=1, max_length=1000)

    @field_validator("name", "url", mode="before")
    @classmethod
    def strip_text(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("url")
    @classmethod
    def only_web_links(cls, value: str) -> str:
        # The page puts this in an href: javascript:, data: and file: must never get in.
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname or any(
            char.isspace() or not char.isprintable() for char in value
        ):
            raise ValueError("ลิงก์ต้องขึ้นต้นด้วย http:// หรือ https://")
        return value


class LessonAssetPublic(BaseModel):
    # storage_key is deliberately not a field: clients only ever get file_url.
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    name: str
    size: int | None
    content_type: str | None
    url: str | None
    file_url: str | None = None
    source: str
    hidden_from_learners: bool
    created_at: datetime


class LessonAssetManagerPublic(LessonAssetPublic):
    """The list as course managers see it. Learners get LessonAssetPublic, which has neither field."""

    answer_version: int | None
    used_in_answer: bool


class LessonAssetUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hidden_from_learners: StrictBool


# ---- Lab ของบท (T3) ----
NodeState = Literal["hidden", "locked", "editable"]
Percent = Annotated[float, Field(ge=0, le=100, strict=True)]
HintText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class ActivityAnswerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_id: int = Field(ge=1, le=2**31 - 1)


class ActivityWeights(BaseModel):
    model_config = ConfigDict(extra="forbid")

    structure: int = Field(ge=0, le=100, strict=True)
    result: int = Field(ge=0, le=100, strict=True)

    @model_validator(mode="after")
    def add_up_to_100(self):
        if self.structure + self.result != 100:
            raise ValueError("structure และ result ต้องรวมกันได้ 100")
        return self


# ---- เกณฑ์การตรวจ (T6b, tasks/lab-grading-spec.md) ----
CriterionKind = Literal["image", "mask", "count", "higher", "lower", "bbox", "align", "structure"]
CriterionMetric = Literal["psnr", "iou", "count_pct", "ratio", "f1", "corner_px", "structure"]
CriterionSource = Literal["answer", "target_file", "number"]
FiniteFloat = Annotated[float, Field(strict=True, allow_inf_nan=False)]

KIND_METRICS: dict[str, set[str]] = {
    "image": {"psnr"},
    "mask": {"iou"},
    "count": {"count_pct"},
    "higher": {"ratio"},
    "lower": {"ratio"},
    "bbox": {"f1"},
    "align": {"corner_px", "psnr"},  # against the answer: corner_px, against a target image: psnr
    "structure": {"structure"},
}
# The spec table "อะไรตรวจด้วยอะไร". A node type not listed here is never scored.
NODE_RESULT_KIND: dict[str, str] = {
    **dict.fromkeys(("clahe", "msrcr", "zeroDce", "dncnn", "realesrgan", "swinir"), "image"),  # groups still off
    **dict.fromkeys((
        "fourier-spectrum", "frequency-filter", "notch-filter", "fourier-combine", "gaussian-convolution",
    ), "image"),
    **dict.fromkeys(("otsu", "snake"), "mask"),
    **dict.fromkeys(("yolo-train", "classification-evaluation", "detection-evaluation", "psnr", "ssim"), "higher"),
    "brisque": "lower",
    **dict.fromkeys(("sift", "orb", "surf", "bfmatcher", "flannmatcher"), "count"),
    "yolo-detect": "bbox",
    **dict.fromkeys(("homography-align", "affine-align"), "align"),
}
# Q170: the user asked to go back to the earlier units and values, so the percent system below is off.
# True turns it back on. Read it as schemas.PERCENT_CRITERIA, at the time of use.
PERCENT_CRITERIA = False
# Q164–Q165: against the answer a result is scored by how many percent it is off. This table is the only
# one; the web gets it from ActivityManagerView. group -> level -> (full marks up to, 0 from).
# Trial values: they need testing on sample work before real marks depend on them.
PCT_BANDS: dict[str, dict[str, tuple[float, float]]] = {
    "base": {"strict": (5, 10), "normal": (10, 20), "lenient": (20, 40)},
    "random": {"strict": (15, 30), "normal": (25, 50), "lenient": (40, 80)},
    "training": {"strict": (10, 20), "normal": (15, 30), "lenient": (25, 50)},
    "mask": {"strict": (10, 30), "normal": (15, 40), "lenient": (25, 50)},
    "align": {"strict": (0.5, 1.5), "normal": (1, 3), "lenient": (2, 6)},
}
PCT_GROUP: dict[str, str] = {
    **dict.fromkeys(("sift", "orb", "surf", "bfmatcher", "psnr", "ssim", "brisque"), "base"),
    "flannmatcher": "random",
    **dict.fromkeys(("yolo-train", "classification-evaluation", "detection-evaluation"), "training"),
    **dict.fromkeys(("otsu", "snake"), "mask"),
    **dict.fromkeys(("homography-align", "affine-align"), "align"),
}


def _from_old_numbers(item: dict) -> tuple[float | None, float | None]:
    """Q167: an older custom pair as (full_pct, zero_pct); nothing when it cannot be said in percent."""
    full, zero, metric = item.get("full_at"), item.get("zero_at"), item["metric"]
    if full is None:
        return None, None
    if metric == "count_pct":
        zero = 2 * full if zero is None else zero
    elif metric == "ratio" and zero is not None:
        full, zero = abs(1 - full) * 100, abs(1 - zero) * 100
    elif metric == "iou" and zero is not None:
        full, zero = (1 - full) * 100, (1 - zero) * 100
    else:  # corner_px: pixels say nothing without the picture's size
        return None, None
    full, zero = (round(min(100.0, max(0.0, value)), 4) for value in (full, zero))
    return (full, zero) if full < zero else (None, None)


def percent_form(item: dict) -> dict:
    """A criterion as it is read (Q167; the stored one is not changed). One scored in percent has a
    level and may have full_pct/zero_pct of its own; a pair that does not fit gives way to the level."""
    group = PCT_GROUP.get(item.get("node_type") or "")
    if group is None or item.get("source") != "answer":
        return item
    level, full, zero = item["strictness"], item.get("full_pct"), item.get("zero_pct")
    if level == "custom":
        level, (full, zero) = "normal", _from_old_numbers(item)
    read = {key: value for key, value in item.items() if key not in ("full_pct", "zero_pct")}
    read.update(strictness=level, zero_at=None, full_at=None)
    low, high = PCT_BANDS[group][level]
    if (low if full is None else full) < (high if zero is None else zero):
        read.update({key: value for key, value in (("full_pct", full), ("zero_pct", zero)) if value is not None})
    return read


def percent_band(item: dict) -> tuple[float, float]:
    """(full marks up to, 0 from) in percent off, of a criterion whose node type is in PCT_GROUP."""
    read = percent_form({**item, "source": "answer"})
    full, zero = PCT_BANDS[PCT_GROUP[read["node_type"]]][read["strictness"]]
    return read.get("full_pct", full), read.get("zero_pct", zero)


_SOURCE_KINDS = {
    "target_file": {"image", "mask", "bbox", "align"},
    "number": {"count", "higher", "lower"},
}


class Criterion(BaseModel):
    """One grading criterion. Whether the target file exists is checked by the router."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    kind: CriterionKind
    metric: CriterionMetric
    node_type: str | None = None
    # Q149: the answer node this one scores. Left out when None, so criteria by type stay as stored.
    node_id: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", exclude_if=lambda value: value is None,
    )
    source: CriterionSource = "answer"
    target_asset_id: int | None = Field(default=None, ge=1, le=2**31 - 1, strict=True)
    target_value: FiniteFloat | None = None
    strictness: Literal["lenient", "normal", "strict", "custom"] = "normal"
    zero_at: FiniteFloat | None = None  # strictness = custom: only target_file, number and older criteria
    full_at: FiniteFloat | None = None
    # Q166: percent off the answer, each one replacing the level's. Left out when None.
    full_pct: Percent | None = Field(default=None, exclude_if=lambda value: value is None)
    zero_pct: Percent | None = Field(default=None, exclude_if=lambda value: value is None)
    weight: int = Field(ge=0, le=100, strict=True)

    @model_validator(mode="after")
    def consistent(self):
        if self.metric not in KIND_METRICS[self.kind]:
            raise ValueError(f"metric {self.metric} ใช้กับ kind {self.kind} ไม่ได้")
        if self.kind == "structure":
            if self.node_type is not None or self.node_id is not None:
                raise ValueError("เกณฑ์โครงสร้างไม่มี node_type และ node_id")
        elif NODE_RESULT_KIND.get(self.node_type or "") != self.kind:
            raise ValueError(f"node_type {self.node_type} ให้ผลชนิด {self.kind} ไม่ได้")
        if self.source != "answer" and self.kind not in _SOURCE_KINDS[self.source]:
            raise ValueError(f"source {self.source} ใช้กับ kind {self.kind} ไม่ได้")
        if self.kind == "align" and (self.metric == "psnr") != (self.source == "target_file"):
            raise ValueError("align: เทียบเฉลยใช้ corner_px เทียบภาพเป้าหมายใช้ psnr")
        if self.source == "target_file" and self.target_asset_id is None:
            raise ValueError("source = target_file ต้องมี target_asset_id")
        if self.source == "number" and self.target_value is None:
            raise ValueError("source = number ต้องมี target_value")
        if self.strictness == "custom" and (self.zero_at is None or self.full_at is None or self.zero_at == self.full_at):
            raise ValueError("strictness = custom ต้องมี zero_at และ full_at ที่ไม่เท่ากัน")
        # Values the chosen source or strictness does not use are never stored.
        if self.source != "target_file":
            self.target_asset_id = None
        if self.source != "number":
            self.target_value = None
        if self.strictness != "custom":
            self.zero_at = self.full_at = None
        if PERCENT_CRITERIA:  # off: full_pct/zero_pct typed earlier are stored, unused, never cleared (Q173)
            group = PCT_GROUP.get(self.node_type or "")
            if group is None or self.source != "answer" or self.strictness == "custom":
                self.full_pct = self.zero_pct = None
            elif self.full_pct is not None or self.zero_pct is not None:
                full, zero = PCT_BANDS[group][self.strictness]
                full = full if self.full_pct is None else self.full_pct
                zero = zero if self.zero_pct is None else self.zero_pct
                if full >= zero:
                    raise ValueError(f"% ที่ได้เต็ม ({full:g}) ต้องน้อยกว่า % ที่ได้ 0 ({zero:g})")
        return self


class LearnerCriterion(BaseModel):
    """What a learner may know of a criterion. Never add a target, a threshold or a value.

    node_type is sent only when the learner already knows that kind of node (one they can add,
    or one shown in the starter workflow); otherwise it is None.
    """

    id: str
    kind: str
    metric: str
    weight: int
    node_type: str | None = None


class ActivityUpdate(BaseModel):
    """Every field is optional; only the ones sent change.

    node ids and the score limit depend on the stored activity: the router checks those.
    """

    model_config = ConfigDict(extra="forbid")

    node_states: dict[str, NodeState] | None = None
    allowed_node_types: list[str] | None = None
    instructions_md: str | None = Field(default=None, max_length=20000)
    instructions_html: str | None = Field(default=None, max_length=MAX_HTML_LENGTH)
    hints: list[HintText] | None = Field(default=None, max_length=10)
    weights: ActivityWeights | None = None
    tolerances: dict[str, Percent] | None = None
    criteria: list[Criterion] | None = Field(default=None, min_length=1, max_length=20)  # the whole list
    # [percent, score] rows, highest percent first. None: the system default.
    score_bands: list[tuple[Percent, Annotated[float, Field(ge=0, le=100, strict=True)]]] | None = Field(
        default=None, min_length=1, max_length=10
    )
    max_score: int | None = Field(default=None, ge=1, le=100, strict=True)
    timeout_minutes: int | None = Field(default=None, ge=1, le=30, strict=True)

    @field_validator("instructions_html")
    @classmethod
    def clean_instructions_html(cls, value: str | None) -> str | None:
        return None if value is None else sanitize_html(value)

    @field_validator("allowed_node_types")
    @classmethod
    def known_and_unique(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return value
        unknown = sorted(set(value) - set(LESSON_NODE_TYPES))
        if unknown:
            raise ValueError(f"ชนิดโหนดที่ใช้ไม่ได้: {', '.join(unknown)}")
        if len(set(value)) != len(value):
            raise ValueError("ชนิดโหนดซ้ำกัน")
        return value

    @field_validator("score_bands")
    @classmethod
    def highest_percent_first(cls, value):
        if value is not None:
            percents = [percent for percent, _ in value]
            if any(a <= b for a, b in zip(percents, percents[1:])):
                raise ValueError("ช่วงคะแนนต้องเรียงเปอร์เซ็นต์จากมากไปน้อยและไม่ซ้ำ")
        return value

    @field_validator("criteria")
    @classmethod
    def weights_add_up(cls, value: list[Criterion] | None) -> list[Criterion] | None:
        if value is not None:
            if len({item.id for item in value}) != len(value):
                raise ValueError("id ของเกณฑ์ซ้ำกัน")
            if sum(item.weight for item in value) != 100:
                raise ValueError("น้ำหนักของเกณฑ์ต้องรวมกันได้ 100")
        return value

    @model_validator(mode="after")
    def null_only_where_it_means_default(self):
        for field in self.model_fields_set - {"score_bands", "max_score", "timeout_minutes"}:
            if getattr(self, field) is None:
                raise ValueError(f"{field} เป็น null ไม่ได้")
        return self


class ActivityLearnerView(BaseModel):
    """Everything a learner may know. Add a field here only if it cannot reveal a hidden node."""

    role: Literal["learner"] = "learner"
    lesson_id: int
    version: int
    instructions_md: str
    instructions_html: str
    hint_count: int
    allowed_node_types: list[str]
    starter_workflow: dict[str, Any]
    epoch_limit: int | None
    max_score: int
    score_bands: list[list[float]]
    criteria: list[LearnerCriterion]


class ReferenceOutput(BaseModel):
    """A node of the answer run whose picture or model can be kept as a lesson file (T8)."""

    node_id: str
    node_type: str
    label: str
    outputs: list[Literal["image", "mask", "model"]]


class ReferenceFileKeep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str = Field(min_length=1, max_length=200)
    output: Literal["image", "mask", "model"]


class ActivityManagerView(BaseModel):
    role: Literal["manager"] = "manager"
    lesson_id: int
    version: int
    source_template_id: int | None
    answer_copied_at: datetime | None
    answer_workflow: dict[str, Any]
    input_refs: list[dict[str, Any]]
    node_states: dict[str, NodeState]
    allowed_node_types: list[str]
    instructions_md: str
    instructions_html: str
    hints: list[str]
    weights: dict[str, int]
    tolerances: dict[str, float]
    effective_tolerances: dict[str, float]
    score_bands: list[list[float]] | None
    max_score: int | None
    effective_score_bands: list[list[float]]
    effective_max_score: int
    timeout_minutes: int | None
    epoch_limit: int | None
    reference_status: str
    reference_needed: bool
    reference_idle: bool
    reference_error: str | None
    reference_outputs: list[ReferenceOutput]
    warnings: list[str]
    criteria: list[Criterion]
    node_order: list[str]  # Q152: the answer's node ids in the order their names are numbered
    percent_criteria: bool  # Q170: PERCENT_CRITERIA, managers only
    percent_bands: dict[str, dict[str, tuple[float, float]]]  # Q165: PCT_BANDS, managers only
    percent_groups: dict[str, str]  # node type -> group of PCT_BANDS
    has_answer: bool
    created_at: datetime
    updated_at: datetime


class ActivityDeleted(BaseModel):
    submission_count: int


class ActivityHintRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Still accepted so an older client gets no 422, but ignored (todo T5): the server counts
    # the hints in the learner's draft.
    opened: int = Field(default=0, ge=0, le=1000, strict=True)


class ActivityHint(BaseModel):
    index: int
    hint: str
    opened: int
    total: int


# ---- Draft ของผู้เรียน (T5) ----
class DraftUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow: dict[str, Any]


class DraftView(BaseModel):
    workflow: dict[str, Any]
    hints_opened: int
    # activity.hints[:hints_opened]: only the hints this learner has opened (todo T6), so the
    # panel can show them again without a hint that is still closed ever leaving the server.
    opened_hints: list[str]
    activity_version: int
    saved: bool
    updated_at: datetime | None
    # the server changed the workflow (instructor changed node states): the client shows a notice
    adjusted: bool = False


# ---- งานที่ส่ง (T9a) ----
class SubmissionCriterionResult(BaseModel):
    """What a learner sees of one criterion. raw is the learner's own measured value; no
    reference value, target value or threshold belongs here."""

    id: str
    kind: str
    weight: int
    pct: float
    raw: float | str | None
    reason: str | None
    warning: str | None


class SubmissionView(BaseModel):
    """Everything a learner may know of their own submission. Built field by field."""

    role: Literal["learner"] = "learner"
    id: int
    lesson_id: int
    activity_version: int
    status: Literal["queued", "running", "done", "failed"]
    queue_ahead_rounds: int | None
    structure_pct: float | None
    result_pct: float | None
    total_pct: float | None
    score: float | None
    max_score: int
    overridden: bool
    best_score: float | None
    criteria: list[SubmissionCriterionResult]
    failure_reason: str | None
    created_at: datetime
    graded_at: datetime | None


class MySubmissions(BaseModel):
    """A learner's own history of one Lab, newest first."""

    best_submission_id: int | None
    submissions: list[SubmissionView]


class SubmissionDetail(SubmissionView):
    """For the course managers: also the work, the whole feedback and the override."""

    role: Literal["manager"] = "manager"
    user_id: int
    user_name: str
    workflow: dict[str, Any]
    feedback: dict[str, Any] | None
    auto_score: float | None
    override_score: float | None
    override_reason: str | None


class SubmissionBrief(BaseModel):
    id: int
    status: str
    score: float | None
    activity_version: int
    created_at: datetime


class SubmissionLearner(BaseModel):
    user_id: int
    user_name: str
    best_score: float | None
    attempts: int
    last_submitted_at: datetime
    submissions: list[SubmissionBrief]


class SubmissionList(BaseModel):
    max_score: int
    learners: list[SubmissionLearner]


class SubmissionGroup(BaseModel):
    id: int
    name: str


class SubmissionSummary(BaseModel):
    """One learner's attempts at one Lab, as numbers and names only (todo T10b, Q225)."""

    course_id: int
    course_title: str
    lesson_id: int
    lesson_title: str
    user_id: int
    user_name: str
    best_score: float | None
    max_score: int
    attempts: int
    last_submitted_at: datetime
    status: str  # of the latest attempt
    # The learner's group (B5, Q307), set on side=teaching only. The route leaves unset fields
    # out, so on side=mine the key is not in the answer at all.
    group: SubmissionGroup | None = None


class SubmissionOverview(BaseModel):
    rows: list[SubmissionSummary]


class ScoreOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: float = Field(ge=0, allow_inf_nan=False)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class RegradeResult(BaseModel):
    queued: int


# ---- Template เฉลยของบท (T3b) ----
class AnswerVersionView(BaseModel):
    """An older answer of a Lab (course managers only)."""

    version: int
    created_at: datetime
    asset_ids: list[int]  # its files that are still there and the current answer does not use
    same_as_current: bool


class AnswerHistoryView(BaseModel):
    current_asset_ids: list[int]
    versions: list[AnswerVersionView]


class AnswerTemplateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=160)
    workflow: dict[str, Any]

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Template name cannot be blank")
        return cleaned


class AnswerTemplateView(BaseModel):
    id: int
    name: str
    workflow: dict[str, Any]
    updated_at: datetime
    in_use_version: int | None


class AnswerTemplateSaveResult(BaseModel):
    template: AnswerTemplateView
    in_use_version: int | None
    submission_count: int

