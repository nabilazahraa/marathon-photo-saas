"""Explicit mappings to existing v0.2 tables and reviewed migrations. Never creates DDL."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKeyConstraint,
    LargeBinary,
    MetaData,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(schema="marathon")


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AppUser(Base):
    __tablename__ = "app_users"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    auth_subject: Mapped[str] = mapped_column(Text)
    email_normalized: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Membership(Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        ForeignKeyConstraint(["user_id"], ["app_users.id"]),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    user_id: Mapped[UUID]
    role: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    invitation_revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (ForeignKeyConstraint(["organization_id"], ["organizations.id"]),)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    slug: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    timezone_name: Mapped[str] = mapped_column(Text)
    location_label: Mapped[str | None] = mapped_column(Text)
    gallery_mode: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Migration 0003 (S9). Object keys are private; the public role cannot read them.
    brand_primary_color: Mapped[str | None] = mapped_column(Text)
    logo_object_key: Mapped[str | None] = mapped_column(Text)
    cover_object_key: Mapped[str | None] = mapped_column(Text)

    @property
    def has_logo(self) -> bool:
        return self.logo_object_key is not None

    @property
    def has_cover(self) -> bool:
        return self.cover_object_key is not None


class EventReview(Base):
    """Migration 0040, read-only here: fotosho's check of an event and its images. The rows
    are written by the database only; an event without one was last changed before 0040."""

    __tablename__ = "event_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id"], ["events.organization_id", "events.id"]
        ),
    )
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    listing_status: Mapped[str] = mapped_column(Text)
    listing_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    listing_reason: Mapped[str | None] = mapped_column(Text)
    listing_note: Mapped[str | None] = mapped_column(Text)
    approved_logo_key: Mapped[str | None] = mapped_column(Text)
    rejected_logo_key: Mapped[str | None] = mapped_column(Text)
    logo_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    logo_reason: Mapped[str | None] = mapped_column(Text)
    logo_note: Mapped[str | None] = mapped_column(Text)
    approved_cover_key: Mapped[str | None] = mapped_column(Text)
    rejected_cover_key: Mapped[str | None] = mapped_column(Text)
    cover_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cover_reason: Mapped[str | None] = mapped_column(Text)
    cover_note: Mapped[str | None] = mapped_column(Text)
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EventBibRule(Base):
    """Migration 0010. Full bib length includes the literal optional prefix."""

    __tablename__ = "event_bib_rules"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id"], ["events.organization_id", "events.id"]
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(primary_key=True)
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    allowed_characters: Mapped[str] = mapped_column(Text, server_default=text("'0123456789'"))
    min_length: Mapped[int] = mapped_column(server_default=text("1"))
    max_length: Mapped[int] = mapped_column(server_default=text("6"))
    prefix: Mapped[str | None] = mapped_column(Text)


class EventUploadWindow(Base):
    """Migration 0010. Read-only to API; writes require the identity-ticket function."""

    __tablename__ = "event_upload_windows"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id"], ["events.organization_id", "events.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "changed_by_membership_id"],
            ["organization_memberships.organization_id", "organization_memberships.id"],
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(primary_key=True)
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    is_open: Mapped[bool] = mapped_column(server_default=text("false"))
    changed_by_membership_id: Mapped[UUID | None]
    changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Assignment(Base):
    __tablename__ = "event_staff_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id"], ["events.organization_id", "events.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "membership_id"],
            ["organization_memberships.organization_id", "organization_memberships.id"],
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    event_id: Mapped[UUID]
    membership_id: Mapped[UUID]
    event_role: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)


class Registration(Base):
    __tablename__ = "registrations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id"], ["events.organization_id", "events.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "event_id", "import_batch_id"],
            [
                "registration_import_batches.organization_id",
                "registration_import_batches.event_id",
                "registration_import_batches.id",
            ],
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    event_id: Mapped[UUID]
    bib_number: Mapped[str] = mapped_column(Text)
    email_normalized: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str | None] = mapped_column(Text)
    race_category: Mapped[str | None] = mapped_column(Text)
    import_batch_id: Mapped[UUID | None]
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RegistrationImportBatch(Base):
    __tablename__ = "registration_import_batches"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    event_id: Mapped[UUID]
    uploaded_by_membership_id: Mapped[UUID]
    private_source_object_key: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    accepted_count: Mapped[int]
    rejected_count: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ParticipantChallenge(Base):
    __tablename__ = "participant_auth_challenges"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id", "registration_id", "sent_to_email_normalized"],
            [
                "registrations.organization_id",
                "registrations.event_id",
                "registrations.id",
                "registrations.email_normalized",
            ],
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    event_id: Mapped[UUID]
    registration_id: Mapped[UUID]
    purpose: Mapped[str] = mapped_column(Text)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary)
    sent_to_email_normalized: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_attempt_count: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ParticipantSession(Base):
    __tablename__ = "participant_sessions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id", "registration_id"],
            ["registrations.organization_id", "registrations.event_id", "registrations.id"],
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    event_id: Mapped[UUID]
    registration_id: Mapped[UUID]
    session_token_hash: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    """Insert-only for the app role; written through marathon_api.audit.record_audit."""

    __tablename__ = "audit_events"
    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        ForeignKeyConstraint(["actor_user_id"], ["app_users.id"]),
        ForeignKeyConstraint(
            ["organization_id", "event_id"], ["events.organization_id", "events.id"]
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    actor_user_id: Mapped[UUID | None]
    event_id: Mapped[UUID | None]
    action: Mapped[str] = mapped_column(Text)
    resource_type: Mapped[str] = mapped_column(Text)
    resource_id: Mapped[UUID | None]
    safe_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class EventRace(Base):
    """Migration 0003 (S9)."""

    __tablename__ = "event_races"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id"], ["events.organization_id", "events.id"]
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    event_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    distance_m: Mapped[int | None]
    sort_order: Mapped[int]
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class EventCheckpoint(Base):
    """Migration 0003 (S9)."""

    __tablename__ = "event_checkpoints"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id", "race_id"],
            ["event_races.organization_id", "event_races.event_id", "event_races.id"],
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    event_id: Mapped[UUID]
    race_id: Mapped[UUID]
    name: Mapped[str] = mapped_column(Text)
    distance_m: Mapped[int | None]
    sort_order: Mapped[int]
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class RegistrationImportRow(Base):
    """Migrations 0004 and 0006 (S7). Personal fields are purged after commit/failure."""

    __tablename__ = "registration_import_rows"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id", "import_batch_id"],
            [
                "registration_import_batches.organization_id",
                "registration_import_batches.event_id",
                "registration_import_batches.id",
            ],
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(primary_key=True)
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    import_batch_id: Mapped[UUID] = mapped_column(primary_key=True)
    row_number: Mapped[int] = mapped_column(primary_key=True)
    bib_number: Mapped[str | None] = mapped_column(Text)
    email_normalized: Mapped[str | None] = mapped_column(Text)
    display_name: Mapped[str | None] = mapped_column(Text)
    race_category: Mapped[str | None] = mapped_column(Text)
    error_codes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    registration_status: Mapped[str | None] = mapped_column(Text)


class PhotoProduct(Base):
    """One active price per product kind per event (partial unique index in v0.2)."""

    __tablename__ = "photo_products"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id"], ["events.organization_id", "events.id"]
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    event_id: Mapped[UUID]
    product_kind: Mapped[str] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(Text)
    price_minor: Mapped[int] = mapped_column(BigInteger)
    active: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class EventFeeContract(Base):
    """Read-only for organizers; written by platform admins through migration 0002."""

    __tablename__ = "event_fee_contracts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id"], ["events.organization_id", "events.id"]
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    event_id: Mapped[UUID]
    participant_tier_limit: Mapped[int]
    registered_participant_count: Mapped[int]
    fixed_fee_minor: Mapped[int] = mapped_column(BigInteger)
    included_unique_photo_count: Mapped[int]
    per_extra_photo_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PhotoUploadBatch(Base):
    """Frozen v0.2 batch. original_count counts accepted photos, never sessions."""

    __tablename__ = "photo_upload_batches"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    event_id: Mapped[UUID]
    uploader_membership_id: Mapped[UUID]
    status: Mapped[str] = mapped_column(Text, server_default=text("'uploading'"))
    original_count: Mapped[int] = mapped_column(server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class PhotoUploadSession(Base):
    """Unvalidated receipt; completing this row does not accept or bill a photo."""

    __tablename__ = "photo_upload_sessions"
    source_filename: Mapped[str | None] = mapped_column(Text)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID]
    event_id: Mapped[UUID]
    upload_batch_id: Mapped[UUID]
    object_key: Mapped[str] = mapped_column(Text)
    provider_multipart_upload_id: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'initiated'"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
