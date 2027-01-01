import zoneinfo
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, WithJsonSchema, field_validator
from pydantic.alias_generators import to_camel


class ResponseModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


FailedJobCategory = Literal[
    "processing", "validation", "duplicate_cleanup", "publication", "bib_rematch", "upload_cleanup"
]
FailedJobErrorCode = Literal[
    "processing_failed",
    "bib_rematch_blocked",
    "processor_unavailable",
    "biometrics_disabled",
    "retries_exhausted",
    "transport_exhausted",
    "invalid_image",
    "unsupported_format",
    "image_too_large",
    "authority_revoked",
    "missing_original",
    "object_changed",
    "duplicate",
    "cleanup_failed",
    "accepted_original_protected",
    "queue_unavailable",
    "provider_unavailable",
]


class AdminJobRetryRequest(ResponseModel):
    """Empty explicit command. Clients cannot supply state or scope overrides."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class AdminFailedJob(ResponseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, from_attributes=True, extra="forbid"
    )
    job_id: UUID
    organization_id: UUID
    event_id: UUID
    category: FailedJobCategory
    job_kind: Literal[
        "preview",
        "bib_ocr",
        "face_index",
        "validation",
        "duplicate_cleanup",
        "publication",
        "bib_rematch",
        "upload_cleanup",
    ]
    status: Literal["failed", "dead_letter"]
    processing_version: int | None = Field(ge=1)
    attempt_count: int | None = Field(ge=0)
    max_attempts: int | None = Field(ge=1)
    error_code: FailedJobErrorCode | None
    recorded_at: datetime
    finished_at: datetime | None
    retryable: bool
    retry_reason: Literal[
        "unsupported_recovery", "cleanup_eligibility_required", "eligible_cleanup"
    ]


class AdminFailedJobList(ResponseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    items: list[AdminFailedJob] = Field(max_length=100)
    next_cursor: str | None


class AdminJobRetryView(ResponseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, from_attributes=True, extra="forbid"
    )
    job_id: UUID
    organization_id: UUID
    event_id: UUID
    category: Literal["upload_cleanup"]
    status: Literal["pending"]
    attempt_count: int = Field(ge=0, le=5)
    transitioned: bool
    delivery: Literal["durable_cleanup_intent"]


MatchDecision = Literal["candidate", "approved", "rejected"]


class MatchReasonRequest(ResponseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid", hide_input_in_errors=True
    )
    reason: str = Field(min_length=1, max_length=500, strict=True)

    @field_validator("reason")
    @classmethod
    def valid_reason(cls, value: str) -> str:
        if not value.strip() or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid reason")
        return value


class MatchReviewRequest(MatchReasonRequest):
    expected_decision: MatchDecision
    review_token: str = Field(pattern=r"^[a-f0-9]{64}$")


class BibCorrectionRequest(MatchReasonRequest):
    corrected_bib_number: str = Field(min_length=1, max_length=64, strict=True)
    expected_corrected_bib_number: str | None = Field(max_length=64)
    registration_id: UUID
    correction_token: str = Field(pattern=r"^[a-f0-9]{64}$")


class ManualMatchRequest(MatchReasonRequest):
    photo_id: UUID
    registration_id: UUID


class MatchView(ResponseModel):
    id: UUID
    event_id: UUID
    photo_id: UUID
    registration_id: UUID
    source_kind: Literal["bib", "face", "manual"]
    detected_bib_id: UUID | None
    decision: MatchDecision
    is_active: bool
    validity_reason: str
    outdated: bool
    revalidation_required: bool
    # The runner can see and buy the photo now (marathon.photo_purchasable).
    current_eligibility: bool
    # P4-013: a current candidate shown to the runner without staff review (face evidence or a
    # bib read on a person); staff may still reject it. A current candidate without such
    # evidence is waiting for staff.
    shown_without_review: bool
    # P4-013: rejected by the runner ("This isn't me"); other unreviewed rejections are automatic.
    hidden_by_runner: bool
    reviewed_at: datetime | None
    review_token: str


class BibDetectionView(ResponseModel):
    id: UUID
    photo_id: UUID
    raw_ocr_text: str
    bib_candidate: str
    detection_confidence: float | None
    corrected_bib_number: str | None
    corrected_at: datetime | None
    correction_reason: str | None
    correction_token: str


class MatchList(ResponseModel):
    items: list[MatchView]
    next_cursor: str | None


class MatchRunner(ResponseModel):
    """P4-013: one runner with photo matches, for match review grouped by runner."""

    registration_id: UUID
    bib_number: str
    display_name: str | None
    registration_status: str
    # Photos matched to the runner. There is at most one match per photo and runner, so each
    # count below is of photos too, and they add up to photos.
    photos: int
    # Current candidates without evidence that skips review: these wait for staff.
    waiting: int
    # Current matches the runner sees: approved, or candidates shown without review.
    shown: int
    # Rejected by staff, or automatically (face consent withdrawn, registration not active).
    rejected: int
    # Rejected by the runner ("This isn't me").
    hidden_by_runner: int
    # Not rejected, and a re-check after a roster or bib change is still pending.
    outdated: int
    # Not rejected, and the re-check found the match no longer applies.
    no_longer_matching: int
    # Up to three photos for thumbnails, waiting ones first.
    sample_photo_ids: list[UUID]


class MatchRunnerPage(ResponseModel):
    items: list[MatchRunner]
    # Runners in this view (all runners with matches, or only those waiting for staff).
    total: int
    offset: int
    limit: int
    runners_with_matches: int
    waiting_runners: int
    waiting_matches: int
    # Matches in the whole event whose re-check is pending; above zero while it runs.
    outdated_matches: int


class MatchHistoryView(ResponseModel):
    id: UUID
    from_decision: MatchDecision | None
    to_decision: MatchDecision
    reason: str | None
    recorded_at: datetime


class MatchHistoryList(ResponseModel):
    items: list[MatchHistoryView]
    next_cursor: str | None


class BibCorrectionView(ResponseModel):
    detected_bib_id: UUID
    match: MatchView | None
    rematch_pending: bool
    corrected_at: datetime


class UploadRequest(ResponseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid", hide_input_in_errors=True
    )


class UploadWindowChange(UploadRequest):
    is_open: bool = Field(strict=True)


class UploadWindowView(ResponseModel):
    event_id: UUID
    is_open: bool
    changed_by_membership_id: UUID | None
    changed_at: datetime | None


class UploadBatchCreate(UploadRequest):
    batch_id: UUID = Field(description="Client-generated UUIDv4; reuse for retries")

    @field_validator("batch_id")
    @classmethod
    def uuid4_only(cls, value: UUID) -> UUID:
        if value.version != 4:
            raise ValueError("UUIDv4 required")
        return value


class UploadSessionCreate(UploadRequest):
    source_filename: str | None = Field(default=None, min_length=1, max_length=255)

    @field_validator("source_filename")
    @classmethod
    def safe_source_filename(cls, value: str | None) -> str | None:
        if value is not None and any(ord(c) < 32 or ord(c) == 127 or c in "/\\" for c in value):
            raise ValueError("Invalid source filename")
        return value

    upload_id: UUID = Field(description="Client-generated UUIDv4; reuse for retries")

    @field_validator("upload_id")
    @classmethod
    def uuid4_only(cls, value: UUID) -> UUID:
        if value.version != 4:
            raise ValueError("UUIDv4 required")
        return value


class UploadSessionView(ResponseModel):
    validation_status: Literal["pending", "accepted", "rejected", "duplicate", "failed"] | None = (
        None
    )
    validation_error_code: (
        Literal[
            "invalid_image",
            "unsupported_format",
            "image_too_large",
            "authority_revoked",
            "missing_original",
            "object_changed",
            "duplicate",
            "processing_failed",
            "retries_exhausted",
            "transport_exhausted",
        ]
        | None
    ) = None
    photo_id: UUID | None = None
    id: UUID
    upload_batch_id: UUID
    status: Literal["initiated", "uploading", "completed", "aborted", "expired"]
    expires_at: datetime
    completed_at: datetime | None
    part_size_bytes: int = 10 * 1024 * 1024
    max_file_size_bytes: int = 50 * 1024 * 1024


class UploadBatchView(ResponseModel):
    validation_pending_count: int = 0
    rejected_count: int = 0
    duplicate_count: int = 0
    validation_failed_count: int = 0
    id: UUID
    event_id: UUID
    status: str
    original_count: int
    sessions: list[UploadSessionView] = Field(default_factory=list)


# Canonical base64 of a 32-byte SHA-256 digest, as S3's x-amz-checksum-sha256 header.
SHA256_BASE64 = r"^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=$"


class UploadPartRequest(UploadRequest):
    part_number: int = Field(strict=True, ge=1, le=5)
    content_length: int = Field(
        strict=True, ge=1, le=10 * 1024 * 1024, description="Exact byte length of this part"
    )
    checksum_sha256: str = Field(
        pattern=SHA256_BASE64, description="Base64 SHA-256 of this part's exact bytes"
    )


class UploadPartView(ResponseModel):
    part_number: int
    url: str
    expires_in: int


class UploadCompletedPart(UploadRequest):
    part_number: int = Field(strict=True, ge=1, le=5)
    etag: str = Field(pattern=r'^(?:[0-9a-fA-F]{32}|"[0-9a-fA-F]{32}")$')
    checksum_sha256: str = Field(pattern=SHA256_BASE64)


class UploadComplete(UploadRequest):
    parts: list[UploadCompletedPart] = Field(min_length=1, max_length=5)

    @field_validator("parts")
    @classmethod
    def ordered_parts(cls, value: list[UploadCompletedPart]) -> list[UploadCompletedPart]:
        numbers = [part.part_number for part in value]
        if numbers != sorted(set(numbers)):
            raise ValueError("Parts must be unique and ascending")
        return value


ReviewStatus = Literal["none", "pending", "approved", "rejected"]


class ReviewPart(ResponseModel):
    """One thing fotosho checks (migration 0040). `status` is none when there is nothing to
    check: an event never published, or no image. Reason and note only when refused."""

    status: ReviewStatus = "none"
    reason: str | None = None
    note: str | None = None
    # Images only: an image approved earlier is what runners see until this one is approved.
    earlier_public: bool = False


class EventReviewView(ResponseModel):
    listing: ReviewPart
    logo: ReviewPart
    cover: ReviewPart
    hidden: bool = False


class EventView(ResponseModel):
    id: UUID
    organization_id: UUID
    slug: str
    name: str
    starts_at: datetime | None
    timezone_name: str
    location_label: str | None
    # P5-006: derived from events.gallery_mode and the P5-001 prepaid flag.
    gallery_mode: Literal["free", "prepaid", "paid"]
    status: str
    # Added in Phase 2 (v0.4); OrganizerEvent allows additional properties.
    published_at: datetime | None = None
    brand_primary_color: str | None = None
    has_logo: bool = False
    has_cover: bool = False
    # P6-067: what fotosho has checked, and whether it has hidden the event.
    review: EventReviewView | None = None


class OrganizationView(ResponseModel):
    organization_id: UUID
    organization_name: str
    role: str


class OrganizationList(BaseModel):
    items: list[OrganizationView]


class StaffViewer(ResponseModel):
    """P6-014: the signed-in staff member's memberships and platform-admin status in one call.

    Dashboard navigation only: neither grants anything, every later request is checked again.
    """

    platform_admin: bool
    organizations: list[OrganizationView]


class EventList(ResponseModel):
    items: list[EventView]
    next_cursor: str | None = None


class ParticipantView(ResponseModel):
    event_id: UUID
    registration_id: UUID
    bib_number: str
    has_face_enrollment: bool = False


# Platform admin (P2-007). Requests reject unknown fields; responses carry no roster,
# photo, order or personal data.
SLUG = r"^[a-z0-9]+(-[a-z0-9]+)*$"
EMAIL = r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$"


class RequestModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", alias_generator=to_camel, populate_by_name=True, str_strip_whitespace=True
    )


class AdminOrganizationCreate(RequestModel):
    id: UUID
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=63, pattern=SLUG)


class AdminOrganizationView(ResponseModel):
    id: UUID
    name: str
    slug: str
    status: str
    created_at: datetime


class AdminOrganizationList(ResponseModel):
    items: list[AdminOrganizationView]


class AdminOrganizationStatusChange(RequestModel):
    status: Literal["active", "suspended", "closed"]


class AdminOrganizationStatusView(ResponseModel):
    organization_id: UUID
    status: str


class AdminOwnerInvitation(RequestModel):
    email: str = Field(min_length=3, max_length=320, pattern=EMAIL)

    @property
    def email_normalized(self) -> str:
        return self.email.strip().lower()


class AdminOwnerInvitationView(ResponseModel):
    membership_id: UUID
    organization_id: UUID
    role: Literal["owner"] = "owner"
    status: Literal["invited"] = "invited"


class AdminFeeContract(RequestModel):
    participant_tier_limit: int = Field(gt=0, le=2_147_483_647)
    registered_participant_count: int = Field(ge=0, le=2_147_483_647)
    fixed_fee_minor: int = Field(ge=0, le=9_223_372_036_854_775_807)
    included_unique_photo_count: int = Field(ge=0, le=2_147_483_647)
    per_extra_photo_minor: int = Field(ge=0, le=9_223_372_036_854_775_807)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class AdminFeeContractView(ResponseModel):
    fee_contract_id: UUID
    organization_id: UUID
    event_id: UUID
    status: Literal["draft"] = "draft"


class AdminSavedFeeContract(ResponseModel):
    fee_contract_id: UUID
    organization_id: UUID
    event_id: UUID
    participant_tier_limit: int
    registered_participant_count: int
    # Decimal strings preserve PostgreSQL bigint exactly in JavaScript clients.
    fixed_fee_minor: str = Field(pattern=r"^[0-9]+$")
    included_unique_photo_count: int
    per_extra_photo_minor: str = Field(pattern=r"^[0-9]+$")
    currency: str
    status: Literal["draft", "accepted", "billed", "closed"]
    accepted_at: datetime | None


# Organizer staff management (P2-008).
MembershipRole = Literal["owner", "admin", "billing", "photographer", "viewer"]
EventRole = Literal["manager", "editor", "photographer", "viewer"]


class MemberView(ResponseModel):
    membership_id: UUID
    user_id: UUID
    email: str
    display_name: str | None
    role: str
    status: str
    created_at: datetime


class MemberList(ResponseModel):
    items: list[MemberView]


class StaffInvitationCreate(RequestModel):
    email: str = Field(min_length=3, max_length=320, pattern=EMAIL)
    role: MembershipRole

    @property
    def email_normalized(self) -> str:
        return self.email.strip().lower()


class StaffInvitationView(ResponseModel):
    membership_id: UUID
    organization_id: UUID
    role: str
    status: Literal["invited"] = "invited"


class MemberUpdate(RequestModel):
    role: MembershipRole | None = None
    status: Literal["revoked"] | None = None


class InvitationAcceptance(RequestModel):
    invitation_revision: int = Field(strict=True, ge=1, le=9_007_199_254_740_991)


class OwnInvitationView(ResponseModel):
    membership_id: UUID
    organization_id: UUID
    organization_name: str
    role: str
    invitation_revision: int


class OwnInvitationList(ResponseModel):
    items: list[OwnInvitationView]


class InvitationAcceptanceView(ResponseModel):
    membership_id: UUID
    organization_id: UUID
    role: str
    invitation_revision: int
    status: Literal["active"] = "active"


class MemberStatusView(ResponseModel):
    membership_id: UUID
    role: str
    status: str


class StaffAssignmentUpdate(RequestModel):
    event_role: EventRole
    status: Literal["active", "revoked"] = "active"


class StaffAssignmentView(ResponseModel):
    membership_id: UUID
    event_id: UUID
    event_role: str
    status: str


class StaffAssignmentList(ResponseModel):
    items: list[StaffAssignmentView]


# Event workspace (P2-009).
TIMEZONES = frozenset(zoneinfo.available_timezones())
COLOR = r"^#[0-9A-Fa-f]{6}$"


def _check_timezone(value: str | None) -> str | None:
    if value is not None and value not in TIMEZONES:
        raise ValueError("unknown timezone")
    return value


class EventCreate(RequestModel):
    id: UUID
    organization_id: UUID
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=63, pattern=SLUG)
    starts_at: datetime | None = None
    timezone_name: str = "Asia/Karachi"
    location_label: str | None = Field(default=None, max_length=200)
    gallery_mode: Literal["paid", "free"] = "paid"

    _tz = field_validator("timezone_name")(_check_timezone)


class EventUpdate(RequestModel):
    """Only fields present in the request change; nullable fields accept null."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    slug: str | None = Field(default=None, min_length=1, max_length=63, pattern=SLUG)
    starts_at: datetime | None = None
    timezone_name: str | None = None
    location_label: str | None = Field(default=None, max_length=200)
    # P5-006: gallery mode changes only through PUT .../gallery-mode (P5-001).
    brand_primary_color: str | None = Field(default=None, pattern=COLOR)

    _tz = field_validator("timezone_name")(_check_timezone)


class EventStatusChange(RequestModel):
    status: Literal["draft", "published", "archived"]


class CheckpointCreate(RequestModel):
    name: str = Field(min_length=1, max_length=120)
    distance_m: int | None = Field(default=None, ge=0, le=1_000_000)
    sort_order: int = Field(default=0, ge=-10_000, le=10_000)


class CheckpointUpdate(RequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    distance_m: int | None = Field(default=None, ge=0, le=1_000_000)
    sort_order: int | None = Field(default=None, ge=-10_000, le=10_000)
    status: Literal["active", "archived"] | None = None


class CheckpointView(ResponseModel):
    id: UUID
    race_id: UUID
    name: str
    distance_m: int | None
    sort_order: int
    status: str


class RaceCreate(RequestModel):
    code: str = Field(min_length=1, max_length=40, pattern=SLUG)
    name: str = Field(min_length=1, max_length=120)
    distance_m: int | None = Field(default=None, gt=0, le=1_000_000)
    sort_order: int = Field(default=0, ge=-10_000, le=10_000)


class RaceUpdate(RequestModel):
    """The race code is immutable: rosters reference it."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    distance_m: int | None = Field(default=None, gt=0, le=1_000_000)
    sort_order: int | None = Field(default=None, ge=-10_000, le=10_000)
    status: Literal["active", "archived"] | None = None


class RaceView(ResponseModel):
    id: UUID
    code: str
    name: str
    distance_m: int | None
    sort_order: int
    status: str
    checkpoints: list[CheckpointView] = []


class RaceList(ResponseModel):
    items: list[RaceView]


# Roster import (P2-010).
class ImportRowError(ResponseModel):
    row_number: int
    codes: list[str]


class ImportPreviewRow(ResponseModel):
    row_number: int
    bib_number: str | None
    email: str | None
    display_name: str | None
    race_category: str | None
    status: str | None


class ImportView(ResponseModel):
    id: UUID
    event_id: UUID
    status: str
    accepted_count: int
    rejected_count: int
    errors: list[ImportRowError]
    preview: list[ImportPreviewRow]
    # P4-009, while a clean file awaits commit: rows adding a runner, rows changing one
    # already on the roster, how many change a runner's email, how many end an active
    # runner's sign-in (status no longer active), whether the changes exceed the commit
    # limit, and the token the commit sends back.
    new_count: int | None = None
    update_count: int | None = None
    email_change_count: int | None = None
    sign_in_end_count: int | None = None
    too_many_changes: bool | None = None
    impact: str | None = None


NO_CONTROL = r"^[^\x00-\x1f\x7f]*$"


class RegistrationCreate(RequestModel):
    """P4-009: one runner added by hand. Checked by the roster import rules."""

    bib_number: str = Field(min_length=1, max_length=32, pattern=NO_CONTROL)
    email: str = Field(min_length=3, max_length=320, pattern=NO_CONTROL)
    display_name: str | None = Field(default=None, max_length=200, pattern=NO_CONTROL)
    race_category: str | None = Field(default=None, max_length=120, pattern=NO_CONTROL)
    status: Literal["active", "withdrawn"] = "active"


class RegistrationView(ResponseModel):
    id: UUID
    bib_number: str
    email: str
    display_name: str | None
    race_category: str | None
    status: str


class RegistrationList(ResponseModel):
    items: list[RegistrationView]
    next_cursor: str | None = None


# Pricing and usage (P2-011). Rates are configured by people, never defaulted by code.
# Keep integer arithmetic internally; JSON numbers cannot preserve bigint in browsers.
# Computed overage may exceed bigint, so this response type has no bigint upper bound.
ExactMinor = Annotated[
    int,
    PlainSerializer(str, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": r"^[0-9]+$"}, mode="serialization"),
]


class PriceView(ResponseModel):
    id: UUID
    product_kind: str
    currency: str
    price_minor: ExactMinor
    created_at: datetime


class PriceList(ResponseModel):
    items: list[PriceView]


class PriceInput(RequestModel):
    price_minor: int = Field(ge=0, le=9_223_372_036_854_775_807)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class PricingUpdate(RequestModel):
    """Only kinds present change; null deactivates that kind's price."""

    single_photo: PriceInput | None = None
    all_event_photos: PriceInput | None = None


class FeeContractSummary(ResponseModel):
    status: str
    participant_tier_limit: int
    registered_participant_count: int
    fixed_fee_minor: ExactMinor
    included_unique_photo_count: int
    per_extra_photo_minor: ExactMinor
    currency: str


class UsageView(ResponseModel):
    event_id: UUID
    accepted_photo_count: int
    registered_participant_count: int
    fee_contract: FeeContractSummary | None
    included_photos_remaining: int | None
    overage_photo_count: int | None
    estimated_overage_minor: ExactMinor | None
    allowance_warning: Literal["none", "warning", "notice", "exceeded"] | None


class PipelineBatchCounts(ResponseModel):
    uploading: int
    processing: int
    completed: int
    failed: int


class PipelineProgress(ResponseModel):
    event_id: UUID
    batch_id: UUID | None
    batch_status: Literal["uploading", "processing", "completed", "failed"] | None
    batches: PipelineBatchCounts
    upload_attempt_count: int
    uploaded_count: int
    accepted_photo_count: int
    uploading_count: int
    validation_pending_count: int
    rejected_count: int
    duplicate_count: int
    validation_failed_count: int
    abandoned_count: int
    processing_count: int
    processing_failed_count: int
    failed_count: int
    published_count: int


# Public directory (P2-012). Published events of active organizations only (S4/S5).
class PublicEventView(ResponseModel):
    id: UUID
    slug: str
    name: str
    starts_at: datetime | None
    timezone_name: str
    location_label: str | None
    gallery_mode: str
    status: Literal["published"] = "published"
    published_at: datetime | None
    brand_primary_color: str | None
    organizer_name: str
    organizer_slug: str
    # Event branding for runners: whether a logo or cover exists, and a short version that
    # changes with each upload, for cache-busting image URLs. Never the object key.
    has_logo: bool = False
    has_cover: bool = False
    logo_version: str | None = None
    cover_version: str | None = None


class PublicEventPage(ResponseModel):
    items: list[PublicEventView]
    next_cursor: str | None = None


# P3-012: bounded publication mutations; all security/timestamp fields are server-owned.
PublicationStatus = Literal["hidden", "review", "published"]
MAX_PUBLICATION_PHOTOS = 100


class PhotoPublicationRequest(RequestModel):
    publication_status: PublicationStatus


class BulkPhotoDeletionRequest(RequestModel):
    """P3-021: irreversible organizer tombstones, at most 100 per atomic request."""

    photo_ids: list[UUID] = Field(min_length=1, max_length=MAX_PUBLICATION_PHOTOS)

    @field_validator("photo_ids")
    @classmethod
    def unique_photos(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Duplicate photograph identifiers")
        return value


PhotoUsageReversalReason = Literal[
    "billing_error", "duplicate_upload", "test_upload", "processing_error"
]


class AdminPhotoUsageReversalRequest(RequestModel):
    """Platform-admin billing correction. No organization/event selector is accepted."""

    reason: PhotoUsageReversalReason


class AdminPhotoUsageReversalView(ResponseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, from_attributes=True, extra="forbid"
    )
    photo_id: UUID
    organization_id: UUID
    event_id: UUID
    reversed: bool
    deleted: bool


class BulkPhotoPublicationRequest(PhotoPublicationRequest):
    photo_ids: list[UUID] = Field(min_length=1, max_length=MAX_PUBLICATION_PHOTOS)

    @field_validator("photo_ids")
    @classmethod
    def unique_photos(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Duplicate photograph identifiers")
        return value


class PhotoLibraryItem(ResponseModel):
    """Organizer photo metadata (P3-017). No object keys, filenames or participant data."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, from_attributes=True, extra="forbid"
    )
    id: UUID
    upload_batch_id: UUID
    publication_status: Literal["hidden", "review", "published"]
    processing_status: Literal["pending", "running", "completed", "failed"]
    checksum_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    byte_size: int = Field(gt=0)
    mime_type: Literal["image/jpeg", "image/png", "image/webp"]
    width_px: int = Field(gt=0)
    height_px: int = Field(gt=0)
    captured_at: datetime | None
    uploaded_at: datetime
    published_at: datetime | None
    photographer_membership_id: UUID


class PhotoLibraryList(ResponseModel):
    items: list[PhotoLibraryItem] = Field(max_length=100)
    next_cursor: str | None
