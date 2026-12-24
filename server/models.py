from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    false,
    func,
    text,
    true,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.types import JSON

from .database import Base


# PostgreSQL keeps workflow data as JSONB while SQLite remains available for
# fast, isolated model tests.
JSON_DOCUMENT = JSON().with_variant(JSONB, "postgresql")
# For nullable columns: Python None is stored as SQL NULL (so IS NULL finds it), not JSON "null".
NULLABLE_JSON = JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")


class ImageRecord(Base):
    __tablename__ = "images"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String, index=True)
    storage_path = Column(String)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())


class AlgorithmResult(Base):
    __tablename__ = "results"

    id = Column(Integer, primary_key=True, index=True)
    node_type = Column(String, index=True)
    parameters = Column(JSON_DOCUMENT)
    json_path = Column(String, nullable=True)
    vis_path = Column(String, nullable=True)
    json_url = Column(String, nullable=True)
    vis_url = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class UserGroup(Base):
    """A set of accounts, normally one student year (Q303, Q306). A user is in at most one."""

    __tablename__ = "user_groups"

    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    # name_login.name_key(name): names that differ only in case, width or spaces are one name.
    name_key = Column(String(255), nullable=False, unique=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'user')", name="ck_users_role"),
        CheckConstraint("status IN ('active', 'banned')", name="ck_users_status"),
    )

    id = Column(Integer, primary_key=True)
    provider = Column(String(32), nullable=False, default="google")
    provider_subject = Column(String(255), nullable=False, unique=True, index=True)
    email = Column(String(320), nullable=False, unique=True, index=True)
    display_name = Column(String(255), nullable=False)
    avatar_url = Column(Text, nullable=True)
    # Only for accounts that sign in with a password (Q288); see server/name_login.py.
    # Existing databases receive it through _ensure_user_columns in main.py.
    password_hash = Column(String(255), nullable=True)
    role = Column(String(16), nullable=False, default="user", server_default="user")
    status = Column(String(16), nullable=False, default="active", server_default="active")
    banned_until = Column(DateTime(timezone=True), nullable=True)
    # Teaching permission is separate from role: an admin grants it to a user.
    # Existing databases receive it through _ensure_user_columns in main.py.
    can_teach = Column(Boolean, nullable=False, default=False, server_default=false())
    # NULL = no group. Existing databases receive it through _ensure_user_columns in main.py.
    group_id = Column(Integer, ForeignKey("user_groups.id", ondelete="SET NULL"), nullable=True, index=True)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    templates = relationship("Template", back_populates="owner")
    comments = relationship("Comment", back_populates="author")


class Template(Base):
    __tablename__ = "templates"
    __table_args__ = (
        CheckConstraint(
            "visibility IN ('private', 'public')",
            name="ck_templates_visibility",
        ),
        CheckConstraint(
            "kind IN ('regular', 'lesson_answer')",
            name="ck_templates_kind",
        ),
        Index("ix_templates_visibility_created_at", "visibility", "created_at"),
        # One live lesson_answer Template per lesson (todo T3b). A regular template's
        # lesson_id is always NULL, so it never competes for this index.
        Index(
            "ix_templates_lesson_answer",
            "lesson_id",
            unique=True,
            postgresql_where=text("kind = 'lesson_answer' AND deleted_at IS NULL"),
            sqlite_where=text("kind = 'lesson_answer' AND deleted_at IS NULL"),
        ),
    )

    id = Column(Integer, primary_key=True)
    owner_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(160), nullable=False)
    description = Column(Text, nullable=False, default="", server_default="")
    visibility = Column(
        String(16),
        nullable=False,
        default="private",
        server_default="private",
    )
    workflow = Column(JSON_DOCUMENT, nullable=False)
    cover_url = Column(String(500), nullable=True)
    # storage/ key of an uploaded cover; cover_url then points at /api/templates/{id}/cover.
    cover_key = Column(String(200), nullable=True)
    # 'lesson_answer': the one Template that is a lesson's answer (todo T3b). Always private,
    # never Official; lesson_id names which lesson, SET NULL if that lesson is deleted.
    kind = Column(String(20), nullable=False, default="regular", server_default="regular")
    lesson_id = Column(Integer, ForeignKey("lessons.id", ondelete="SET NULL"), nullable=True)
    comments_enabled = Column(Boolean, nullable=False, default=True, server_default=true())
    # Built-in VIPER workflows are public resources but not owned by a learner.
    # These fields give them a stable database record for covers and comments.
    is_official = Column(Boolean, nullable=False, default=False, server_default=false(), index=True)
    official_key = Column(String(160), nullable=True, unique=True, index=True)
    # Soft delete (DELETE /api/templates/{id}). A deleted row keeps its data and
    # its official_key, so the seed never recreates a deleted Official template.
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    owner = relationship("User", back_populates="templates")
    comments = relationship(
        "Comment",
        back_populates="template",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Course(Base):
    __tablename__ = "courses"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','published','archived')",
            name="ck_courses_status",
        ),
        # A soft-deleted course releases its code.
        Index(
            "ix_courses_code_active",
            "code",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    id = Column(Integer, primary_key=True)
    owner_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    code = Column(String(20), nullable=False)
    title = Column(String(120), nullable=False)
    description = Column(Text, nullable=False)
    status = Column(String(16), nullable=False, default="draft", server_default="draft")
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    owner = relationship("User")
    # Soft-deleted lessons are filtered by the queries (_lesson_query), not here.
    lessons = relationship(
        "Lesson",
        back_populates="course",
        order_by="Lesson.position",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Lesson(Base):
    __tablename__ = "lessons"
    __table_args__ = (
        CheckConstraint(
            "level IN ('พื้นฐาน','ปานกลาง','ขั้นสูง')",
            name="ck_lessons_level",
        ),
    )

    id = Column(Integer, primary_key=True)
    course_id = Column(
        Integer,
        ForeignKey("courses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position = Column(Integer, nullable=False)
    title = Column(String(120), nullable=False)
    subtitle = Column(String(200), nullable=False, default="", server_default="")
    content_md = Column(Text, nullable=False, default="", server_default="")
    content_html = Column(Text, nullable=False, default="", server_default="")
    minutes = Column(Integer, nullable=False, default=20, server_default="20")
    level = Column(String(16), nullable=False, default="พื้นฐาน", server_default="พื้นฐาน")
    color = Column(String(16), nullable=False, default="blue", server_default="blue")
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    course = relationship("Course", back_populates="lessons")
    # The live Lab of the lesson, read for the summary in lesson responses.
    activity = relationship(
        "LessonActivity",
        primaryjoin="and_(Lesson.id == LessonActivity.lesson_id, LessonActivity.deleted_at.is_(None))",
        uselist=False,
        viewonly=True,
        lazy="selectin",
    )


class LessonAsset(Base):
    """A file (in storage/) or a link attached to a lesson."""

    __tablename__ = "lesson_assets"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('image','dataset','model','document','link')",
            name="ck_lesson_assets_kind",
        ),
    )

    id = Column(Integer, primary_key=True)
    lesson_id = Column(
        Integer,
        ForeignKey("lessons.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind = Column(String(16), nullable=False)
    name = Column(String(200), nullable=False)
    # A file has storage_key, size and content_type; a link has url only.
    storage_key = Column(String(200), nullable=True)
    url = Column(String(1000), nullable=True)
    size = Column(Integer, nullable=True)
    content_type = Column(String(100), nullable=True)
    source = Column(String(16), nullable=False, default="upload", server_default="upload")  # or answer_run
    # activity.version when an answer_run file was kept; NULL: uploads and files kept before this column.
    answer_version = Column(Integer, nullable=True)
    # True: only course managers may list, open or process the file (such as a grading target).
    hidden_from_learners = Column(Boolean, nullable=False, default=False, server_default=false())
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LessonActivity(Base):
    """The Lab of a lesson: the instructor's answer and how learners see and score it."""

    __tablename__ = "lesson_activities"
    __table_args__ = (
        CheckConstraint(
            "reference_status IN ('pending','running','done','failed')",
            name="ck_lesson_activities_reference_status",
        ),
        # One live activity per lesson. A soft-deleted one stays for the trash (todo T12)
        # and does not block a new one.
        Index(
            "ix_lesson_activities_lesson_active",
            "lesson_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    id = Column(Integer, primary_key=True)
    lesson_id = Column(Integer, ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False, index=True)
    source_template_id = Column(Integer, ForeignKey("templates.id", ondelete="SET NULL"), nullable=True)
    # When the answer was last copied from source_template_id (todo T3b): lets T4 tell whether
    # the answer Template has changed since.
    answer_copied_at = Column(DateTime(timezone=True), nullable=True)
    answer_workflow = Column(JSON_DOCUMENT, nullable=False)
    # [{node_id, key, url}]: the input files the answer points at (todo T8 copies them).
    input_refs = Column(JSON_DOCUMENT, nullable=False)
    node_states = Column(JSON_DOCUMENT, nullable=False)  # {node_id: hidden|locked|editable}
    allowed_node_types = Column(JSON_DOCUMENT, nullable=False)
    instructions_md = Column(Text, nullable=False, default="", server_default="")
    instructions_html = Column(Text, nullable=False, default="", server_default="")
    hints = Column(JSON_DOCUMENT, nullable=False)
    weights = Column(JSON_DOCUMENT, nullable=False)  # {structure, result}
    tolerances = Column(JSON_DOCUMENT, nullable=False)  # {node_id: percent}, only those set
    # Grading criteria (T6b). None: an older activity, converted from weights/tolerances when read.
    criteria = Column(NULLABLE_JSON, nullable=True)
    score_bands = Column(NULLABLE_JSON, nullable=True)  # None: the system default
    max_score = Column(Integer, nullable=True)
    timeout_minutes = Column(Integer, nullable=True)
    version = Column(Integer, nullable=False, default=1, server_default="1")
    reference_status = Column(String(16), nullable=False, default="pending", server_default="pending")
    reference_results = Column(NULLABLE_JSON, nullable=True)
    # Who saved the current answer: the answer run (T8) reads files and trains as this user.
    answer_set_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class LessonAnswerVersion(Base):
    """One answer a Lab has had: a row is added only when the answer itself changes."""

    __tablename__ = "lesson_answer_versions"
    __table_args__ = (UniqueConstraint("activity_id", "version", name="uq_lesson_answer_versions_activity_version"),)

    id = Column(Integer, primary_key=True)
    activity_id = Column(Integer, ForeignKey("lesson_activities.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False)  # activity.version right after this answer was saved
    answer_workflow = Column(JSON_DOCUMENT, nullable=False)
    asset_ids = Column(JSON_DOCUMENT, nullable=False)  # the lesson files this answer points at
    criteria = Column(NULLABLE_JSON, nullable=True)  # as they last were while this answer was in use
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LessonDraft(Base):
    """A learner's own working copy of a lesson's Lab (todo T5): one row per lesson and user."""

    __tablename__ = "lesson_drafts"
    __table_args__ = (UniqueConstraint("lesson_id", "user_id", name="uq_lesson_drafts_lesson_user"),)

    id = Column(Integer, primary_key=True)
    lesson_id = Column(Integer, ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    workflow = Column(JSON_DOCUMENT, nullable=False)
    # How many hints this learner has opened: counted here, never trusted from the client.
    hints_opened = Column(Integer, nullable=False, default=0, server_default="0")
    activity_version = Column(Integer, nullable=False, default=1, server_default="1")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class TrainingJob(Base):
    """A YOLO training job (todo T5). The database is the record; a running job also keeps
    its cancel flag in memory so the training loop does not open a session per batch."""

    __tablename__ = "training_jobs"

    id = Column(Integer, primary_key=True)
    job_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    lesson_id = Column(Integer, ForeignKey("lessons.id", ondelete="SET NULL"), nullable=True)
    # queued | running | success | fault | canceled (the names the web app reads)
    status = Column(String(16), nullable=False, default="queued")
    epochs = Column(Integer, nullable=False, default=0)
    current_epoch = Column(Integer, nullable=False, default=0)
    total_epochs = Column(Integer, nullable=False, default=0)
    progress = Column(Float, nullable=False, default=0.0)
    message = Column(Text, nullable=False, default="")
    error = Column(Text, nullable=True)
    cancel_requested = Column(Boolean, nullable=False, default=False, server_default=false())
    result = Column(NULLABLE_JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class Submission(Base):
    """A learner's work handed in for grading (todo T9a). The queue is these rows: status
    "queued", oldest queue_seq first (server/grading_runner.py)."""

    __tablename__ = "submissions"
    __table_args__ = (
        CheckConstraint("status IN ('queued','running','done','failed')", name="ck_submissions_status"),
        Index("ix_submissions_queue", "status", "queue_seq"),
    )

    id = Column(Integer, primary_key=True)
    lesson_id = Column(Integer, ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False, index=True)
    # A Lab removed and made again starts at version 1: the version alone does not name it.
    activity_id = Column(Integer, ForeignKey("lesson_activities.id", ondelete="CASCADE"), nullable=False, index=True)
    activity_version = Column(Integer, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    # What is actually graded: locked nodes as the answer has them, hidden ones gone.
    workflow = Column(JSON_DOCUMENT, nullable=False)
    status = Column(String(8), nullable=False, default="queued", server_default="queued")
    queue_seq = Column(Integer, nullable=False)
    structure_pct = Column(Float, nullable=True)
    result_pct = Column(Float, nullable=True)
    total_pct = Column(Float, nullable=True)
    score = Column(Float, nullable=True)  # override_score when there is one, else auto_score
    auto_score = Column(Float, nullable=True)
    override_score = Column(Float, nullable=True)
    override_reason = Column(Text, nullable=True)
    feedback = Column(NULLABLE_JSON, nullable=True)  # all of grade(): learners get it filtered
    failure_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    graded_at = Column(DateTime(timezone=True), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)


class Enrollment(Base):
    __tablename__ = "enrollments"
    __table_args__ = (
        CheckConstraint("status IN ('active','cancelled')", name="ck_enrollments_status"),
        # One row per learner and course: leaving and joining again flips the status.
        UniqueConstraint("course_id", "user_id", name="uq_enrollments_course_user"),
    )

    id = Column(Integer, primary_key=True)
    course_id = Column(
        Integer,
        ForeignKey("courses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status = Column(String(16), nullable=False, default="active", server_default="active")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Comment(Base):
    __tablename__ = "comments"
    __table_args__ = (Index("ix_comments_template_created_at", "template_id", "created_at"),)

    id = Column(Integer, primary_key=True)
    template_id = Column(
        Integer,
        ForeignKey("templates.id", ondelete="CASCADE"),
        nullable=False,
    )
    author_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    template = relationship("Template", back_populates="comments")
    author = relationship("User", back_populates="comments")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_created_at", "created_at"),
        Index("ix_audit_logs_actor_created_at", "actor_id", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    actor_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action = Column(String(100), nullable=False, index=True)
    target_type = Column(String(50), nullable=True)
    target_id = Column(String(100), nullable=True)
    details = Column("metadata", JSON_DOCUMENT, nullable=False, default=dict)
    request_path = Column(String(255), nullable=True)
    status_code = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    actor = relationship("User")


class PlatformSetting(Base):
    """One admin setting (todo T11): see server/platform_settings.py."""

    __tablename__ = "platform_settings"

    key = Column(String(50), primary_key=True)
    value = Column(Integer, nullable=False)
