import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

NOW = func.now()


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=NOW, nullable=False)


ROLE = Enum("admin", "owner", "moderator", native_enum=False, create_constraint=True, name="role")
CHANNEL_TYPE = Enum(
    "woocommerce",
    "generic_api",
    "simulator",
    native_enum=False,
    create_constraint=True,
    name="channel_type",
)
CHANNEL_STATUS = Enum(
    "active", "paused", "error", native_enum=False, create_constraint=True, name="channel_status"
)
EVENT_STATUS = Enum(
    "queued",
    "processing",
    "done",
    "failed",
    native_enum=False,
    create_constraint=True,
    name="event_status",
)
VISIBILITY = Enum(
    "visible", "hidden", native_enum=False, create_constraint=True, name="event_visibility"
)
REVIEW_STATE = Enum(
    "none", "pending", "resolved", native_enum=False, create_constraint=True, name="review_state"
)
ACTION_TYPE = Enum("hide", "restore", native_enum=False, create_constraint=True, name="action_type")
ACTION_STATUS = Enum(
    "pending", "done", "failed", native_enum=False, create_constraint=True, name="action_status"
)
FEEDBACK_ACTION = Enum(
    "keep",
    "hide",
    "restore",
    "confirm",
    native_enum=False,
    create_constraint=True,
    name="feedback_action",
)
OVERRIDE_OUTCOME = Enum(
    "keep", "hide", native_enum=False, create_constraint=True, name="override_outcome"
)
RULE_KIND = Enum(
    "blacklist",
    "whitelist_phone",
    "whitelist_domain",
    "whitelist_phrase",
    native_enum=False,
    create_constraint=True,
    name="rule_kind",
)
RULE_ACTION = Enum("review", "hide", native_enum=False, create_constraint=True, name="rule_action")
LABEL = Enum("toxic", "spam", native_enum=False, create_constraint=True, name="label")
SIGNATURE_SOURCE = Enum(
    "model_hide",
    "moderator_confirmed",
    native_enum=False,
    create_constraint=True,
    name="signature_source",
)
JOB_KIND = Enum("audit", "dryrun", native_enum=False, create_constraint=True, name="job_kind")
JOB_STATUS = Enum(
    "queued",
    "processing",
    "done",
    "failed",
    native_enum=False,
    create_constraint=True,
    name="job_status",
)


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    # Per-tenant salt for author_key = HMAC_SHA256(tenant_salt, lower(identifier)) (docs/08).
    tenant_salt: Mapped[str] = mapped_column(String(64), nullable=False)
    policy: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=sql_text("'{}'::jsonb")
    )
    policy_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=sql_text("1")
    )
    retention_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=sql_text("90")
    )
    created_at: Mapped[datetime] = _created_at()


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(ROLE, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sql_text("true")
    )
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint(
            "(role = 'admin' AND tenant_id IS NULL) OR (role <> 'admin' AND tenant_id IS NOT NULL)",
            name="user_admin_has_no_tenant",
        ),
    )


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(8), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = _created_at()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_api_keys_tenant", "tenant_id", "created_at"),)


class Channel(Base):
    __tablename__ = "channels"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(CHANNEL_TYPE, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Fernet-encrypted JSON. Never returned by the API (docs/08).
    config_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(
        CHANNEL_STATUS, nullable=False, server_default=sql_text("'active'")
    )
    poll_cursor: Mapped[dict | None] = mapped_column(JSONB)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (Index("ix_channels_tenant_type", "tenant_id", "type"),)


class Event(Base):
    __tablename__ = "events"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="RESTRICT"), nullable=False
    )
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    product_external_id: Mapped[str | None] = mapped_column(String(200))
    product_name: Mapped[str | None] = mapped_column(String(500))
    author_display: Mapped[str | None] = mapped_column(String(200))
    author_key: Mapped[str | None] = mapped_column(String(64))
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    text: Mapped[str | None] = mapped_column(Text)
    text_hash: Mapped[str | None] = mapped_column(String(64))
    norm_hash: Mapped[str | None] = mapped_column(String(64))
    created_at_source: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )
    status: Mapped[str] = mapped_column(
        EVENT_STATUS, nullable=False, server_default=sql_text("'queued'")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sql_text("0"))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(120))
    error: Mapped[str | None] = mapped_column(Text)
    visibility: Mapped[str] = mapped_column(
        VISIBILITY, nullable=False, server_default=sql_text("'visible'")
    )
    review_state: Mapped[str] = mapped_column(
        REVIEW_STATE, nullable=False, server_default=sql_text("'none'")
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "channel_id", "external_id", name="uq_events_tenant_channel_ext"
        ),
        Index(
            "ix_events_status_received",
            "status",
            "received_at",
            postgresql_where=sql_text("status IN ('queued', 'processing')"),
        ),
        Index("ix_events_tenant_received", "tenant_id", sql_text("received_at DESC")),
        Index(
            "ix_events_tenant_review_received",
            "tenant_id",
            "review_state",
            sql_text("received_at DESC"),
            postgresql_where=sql_text("review_state = 'pending'"),
        ),
        Index(
            "ix_events_tenant_author_received",
            "tenant_id",
            "author_key",
            sql_text("received_at DESC"),
        ),
        Index("ix_events_tenant_text_hash", "tenant_id", "text_hash"),
        Index("ix_events_tenant_norm_hash", "tenant_id", "norm_hash"),
    )


class Decision(Base):
    __tablename__ = "decisions"

    id: Mapped[uuid.UUID] = _uuid_pk()
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    labels: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    p_toxic: Mapped[float | None] = mapped_column(Float)
    p_spam: Mapped[float | None] = mapped_column(Float)
    layer: Mapped[str] = mapped_column(String(40), nullable=False)
    reasons: Mapped[list | dict | None] = mapped_column(JSONB)
    evidence: Mapped[list | dict | None] = mapped_column(JSONB)
    thresholds: Mapped[dict | None] = mapped_column(JSONB)
    explain: Mapped[list | None] = mapped_column(JSONB)
    shadow: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sql_text("false"))
    policy_version: Mapped[int] = mapped_column(Integer, nullable=False)
    model_version: Mapped[str | None] = mapped_column(String(120))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        Index("ix_decisions_event_created", "event_id", sql_text("created_at DESC")),
        Index("ix_decisions_tenant_created", "tenant_id", sql_text("created_at DESC")),
        Index(
            "ix_decisions_tenant_decision_created",
            "tenant_id",
            "decision",
            sql_text("created_at DESC"),
        ),
    )


class Action(Base):
    __tablename__ = "actions"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="RESTRICT"), nullable=False
    )
    type: Mapped[str] = mapped_column(ACTION_TYPE, nullable=False)
    status: Mapped[str] = mapped_column(
        ACTION_STATUS, nullable=False, server_default=sql_text("'pending'")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sql_text("0"))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_actions_status_next", "status", "next_attempt_at"),
        Index("ix_actions_tenant_event", "tenant_id", "event_id"),
    )


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(FEEDBACK_ACTION, nullable=False)
    human_toxic: Mapped[bool | None] = mapped_column(Boolean)
    human_spam: Mapped[bool | None] = mapped_column(Boolean)
    neg_legit: Mapped[bool | None] = mapped_column(Boolean)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        Index("ix_feedback_tenant_created", "tenant_id", sql_text("created_at DESC")),
    )


class Override(Base):
    __tablename__ = "overrides"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    norm_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[str] = mapped_column(OVERRIDE_OUTCOME, nullable=False)
    label: Mapped[str | None] = mapped_column(String(16))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (UniqueConstraint("tenant_id", "norm_hash", name="uq_overrides_tenant_norm"),)


class Rule(Base):
    __tablename__ = "rules"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(RULE_KIND, nullable=False)
    pattern: Mapped[str] = mapped_column(Text, nullable=False)
    is_regex: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sql_text("false")
    )
    action: Mapped[str | None] = mapped_column(RULE_ACTION)
    label: Mapped[str | None] = mapped_column(LABEL)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sql_text("true"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (Index("ix_rules_tenant_enabled", "tenant_id", "enabled"),)


class SpamSignature(Base):
    __tablename__ = "spam_signatures"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    simhash: Mapped[int] = mapped_column(BigInteger, nullable=False)
    band0: Mapped[int] = mapped_column(Integer, nullable=False)
    band1: Mapped[int] = mapped_column(Integer, nullable=False)
    band2: Mapped[int] = mapped_column(Integer, nullable=False)
    band3: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(SIGNATURE_SOURCE, nullable=False)
    created_at: Mapped[datetime] = _created_at()
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_signatures_tenant_band0", "tenant_id", "band0"),
        Index("ix_signatures_tenant_band1", "tenant_id", "band1"),
        Index("ix_signatures_tenant_band2", "tenant_id", "band2"),
        Index("ix_signatures_tenant_band3", "tenant_id", "band3"),
    )


class AuditJob(Base):
    __tablename__ = "audit_jobs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(JOB_KIND, nullable=False)
    filename: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(
        JOB_STATUS, nullable=False, server_default=sql_text("'queued'")
    )
    total: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sql_text("0"))
    processed: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sql_text("0"))
    summary: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_audit_jobs_tenant_created", "tenant_id", sql_text("created_at DESC")),
    )


class AuditItem(Base):
    __tablename__ = "audit_items"

    id: Mapped[uuid.UUID] = _uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("audit_jobs.id", ondelete="CASCADE"), nullable=False
    )
    row_idx: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str | None] = mapped_column(Text)
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    decision: Mapped[str | None] = mapped_column(String(16))
    labels: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    p_toxic: Mapped[float | None] = mapped_column(Float)
    p_spam: Mapped[float | None] = mapped_column(Float)
    layer: Mapped[str | None] = mapped_column(String(40))
    reasons: Mapped[list | dict | None] = mapped_column(JSONB)
    trace: Mapped[dict | None] = mapped_column(JSONB)

    __table_args__ = (Index("ix_audit_items_job_row", "job_id", "row_idx"),)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(Text, nullable=False)
    entity: Mapped[str | None] = mapped_column(Text)
    entity_id: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (Index("ix_audit_log_created", sql_text("created_at DESC")),)
