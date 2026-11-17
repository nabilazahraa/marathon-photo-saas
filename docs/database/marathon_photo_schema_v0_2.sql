-- Marathon Photo SaaS | PostgreSQL schema v0.2 | 15 November 2026
-- Revised standalone schema. No production data. Tested constraints must remain intact.
-- Target: PostgreSQL 16+ on Amazon RDS. No real participant data is included.
-- All amounts are integer minor currency units (for example, paisa for PKR).
-- Database connections serving tenant requests MUST set the validated tenant
-- context with set_config('marathon.organization_id', '<uuid>', true) inside
-- each transaction. A separate, non-login migration owner should own tables.

BEGIN;
CREATE SCHEMA IF NOT EXISTS marathon;

-- Group roles are NOLOGIN; production login roles must be separately provisioned
-- and granted only the group they require. No role here owns tenant tables.
DO $roles$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'marathon_app_role') THEN
    CREATE ROLE marathon_app_role NOLOGIN NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'marathon_worker_role') THEN
    CREATE ROLE marathon_worker_role NOLOGIN NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'marathon_public_role') THEN
    CREATE ROLE marathon_public_role NOLOGIN NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'marathon_identity_role') THEN
    CREATE ROLE marathon_identity_role NOLOGIN NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'marathon_platform_auditor') THEN
    CREATE ROLE marathon_platform_auditor NOLOGIN NOBYPASSRLS;
  END IF;
END;
$roles$;

-- 1. Platform, organization membership, and event boundaries -----------------

CREATE TABLE marathon.organizations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL CHECK (length(trim(name)) > 0),
  slug TEXT NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  status TEXT NOT NULL DEFAULT 'active'
    CHECK (status IN ('active','suspended','closed')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE marathon.app_users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  auth_subject TEXT NOT NULL UNIQUE,
  email_normalized TEXT NOT NULL
    CHECK (email_normalized = lower(trim(email_normalized))),
  display_name TEXT,
  status TEXT NOT NULL DEFAULT 'active'
    CHECK (status IN ('active','disabled')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE marathon.organization_memberships (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL REFERENCES marathon.organizations(id),
  user_id UUID NOT NULL REFERENCES marathon.app_users(id),
  role TEXT NOT NULL CHECK (role IN ('owner','admin','billing','photographer','viewer')),
  status TEXT NOT NULL DEFAULT 'invited'
    CHECK (status IN ('invited','active','revoked')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, id),
  UNIQUE (organization_id, user_id)
);

CREATE TABLE marathon.events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL REFERENCES marathon.organizations(id),
  slug TEXT NOT NULL CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  name TEXT NOT NULL,
  starts_at TIMESTAMPTZ,
  timezone_name TEXT NOT NULL DEFAULT 'Asia/Karachi',
  location_label TEXT,
  gallery_mode TEXT NOT NULL DEFAULT 'paid'
    CHECK (gallery_mode IN ('paid','free')),
  status TEXT NOT NULL DEFAULT 'draft'
    CHECK (status IN ('draft','ingesting','review','published','archived')),
  published_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, id),
  UNIQUE (organization_id, slug),
  CHECK (status <> 'published' OR published_at IS NOT NULL)
);

CREATE TABLE marathon.event_staff_assignments (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  membership_id UUID NOT NULL,
  event_role TEXT NOT NULL
    CHECK (event_role IN ('manager','editor','photographer','viewer')),
  status TEXT NOT NULL DEFAULT 'active'
    CHECK (status IN ('active','revoked')),
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id),
  FOREIGN KEY (organization_id, membership_id)
    REFERENCES marathon.organization_memberships(organization_id, id),
  UNIQUE (organization_id, event_id, membership_id)
);

-- 2. Merchant configuration and authoritative registration roster -------------

CREATE TABLE marathon.merchant_accounts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL REFERENCES marathon.organizations(id),
  provider TEXT NOT NULL,
  provider_merchant_reference TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','verified','disabled')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, id),
  UNIQUE (organization_id, id, provider),
  UNIQUE (provider, provider_merchant_reference)
);

CREATE TABLE marathon.event_payment_settings (
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  merchant_account_id UUID NOT NULL,
  currency CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','verified','disabled')),
  PRIMARY KEY (organization_id, event_id),
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id),
  FOREIGN KEY (organization_id, merchant_account_id)
    REFERENCES marathon.merchant_accounts(organization_id, id)
);

CREATE TABLE marathon.registration_import_batches (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  uploaded_by_membership_id UUID NOT NULL,
  private_source_object_key TEXT,
  status TEXT NOT NULL DEFAULT 'uploaded'
    CHECK (status IN ('uploaded','validating','completed','failed')),
  accepted_count INTEGER NOT NULL DEFAULT 0 CHECK (accepted_count >= 0),
  rejected_count INTEGER NOT NULL DEFAULT 0 CHECK (rejected_count >= 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id),
  FOREIGN KEY (organization_id, uploaded_by_membership_id)
    REFERENCES marathon.organization_memberships(organization_id, id)
);

CREATE TABLE marathon.registrations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  bib_number TEXT NOT NULL CHECK (bib_number = trim(bib_number) AND bib_number <> ''),
  email_normalized TEXT NOT NULL
    CHECK (email_normalized = lower(trim(email_normalized))),
  display_name TEXT,
  race_category TEXT,
  import_batch_id UUID,
  status TEXT NOT NULL DEFAULT 'active'
    CHECK (status IN ('active','withdrawn','disputed','deleted')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, bib_number),
  UNIQUE (organization_id, event_id, id, email_normalized),
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id),
  FOREIGN KEY (organization_id, event_id, import_batch_id)
    REFERENCES marathon.registration_import_batches(organization_id, event_id, id)
);

-- 3. Participant verification and explicitly consented facial enrollment ------

CREATE TABLE marathon.participant_auth_challenges (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  purpose TEXT NOT NULL CHECK (purpose IN ('login','enrollment','download')),
  token_hash BYTEA NOT NULL UNIQUE CHECK (octet_length(token_hash) = 32),
  sent_to_email_normalized TEXT NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  consumed_at TIMESTAMPTZ,
  failed_attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (failed_attempt_count >= 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id, sent_to_email_normalized)
    REFERENCES marathon.registrations(organization_id, event_id, id, email_normalized),
  CHECK (expires_at > created_at)
);

CREATE TABLE marathon.participant_sessions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  session_token_hash BYTEA NOT NULL UNIQUE CHECK (octet_length(session_token_hash) = 32),
  expires_at TIMESTAMPTZ NOT NULL,
  revoked_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  CHECK (expires_at > created_at)
);

CREATE TABLE marathon.participant_consent_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  consent_kind TEXT NOT NULL
    CHECK (consent_kind IN ('face_enrollment','face_search','communications')),
  action TEXT NOT NULL CHECK (action IN ('granted','withdrawn')),
  policy_version TEXT NOT NULL,
  verified_guardian_reference TEXT,
  proof_object_key TEXT,
  -- Assigned after locking the registration, so withdrawals cannot be outrun
  -- by concurrently inserting an older grant. Scoped per runner + consent kind.
  consent_version BIGINT NOT NULL DEFAULT 0 CHECK (consent_version > 0),
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ,
  retention_until TIMESTAMPTZ,
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, registration_id, id),
  UNIQUE (organization_id, event_id, registration_id, consent_kind, consent_version),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  CHECK (expires_at IS NULL OR expires_at > recorded_at),
  CHECK (retention_until IS NULL OR retention_until > recorded_at)
);

CREATE TABLE marathon.event_ai_configs (
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  provider TEXT NOT NULL DEFAULT 'aws_rekognition',
  face_collection_reference TEXT,
  bib_model_version TEXT,
  face_model_version TEXT,
  face_indexing_enabled BOOLEAN NOT NULL DEFAULT FALSE,
  face_search_enabled BOOLEAN NOT NULL DEFAULT FALSE,
  face_retention_until TIMESTAMPTZ,
  collection_deletion_requested_at TIMESTAMPTZ,
  collection_deleted_at TIMESTAMPTZ,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, event_id),
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id),
  CHECK (NOT face_search_enabled OR (face_indexing_enabled
         AND collection_deletion_requested_at IS NULL)),
  CHECK (NOT face_indexing_enabled OR face_collection_reference IS NOT NULL),
  CHECK (collection_deleted_at IS NULL OR collection_deletion_requested_at IS NOT NULL),
  CHECK (collection_deleted_at IS NULL OR NOT face_indexing_enabled)
);

CREATE UNIQUE INDEX unique_event_face_collection
  ON marathon.event_ai_configs(provider, face_collection_reference)
  WHERE face_collection_reference IS NOT NULL;

CREATE TABLE marathon.face_enrollments (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  consent_event_id UUID NOT NULL,
  binding_method TEXT NOT NULL
    CHECK (binding_method IN ('verified_registration_photo','staff_verified','verified_selfie')),
  provider_face_reference TEXT,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','active','revoked','deletion_pending','deleted','failed')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  revoked_at TIMESTAMPTZ,
  provider_deletion_requested_at TIMESTAMPTZ,
  provider_deleted_at TIMESTAMPTZ,
  source_image_deleted_at TIMESTAMPTZ,
  retention_until TIMESTAMPTZ,
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id, consent_event_id)
    REFERENCES marathon.participant_consent_events(organization_id, event_id, registration_id, id),
  CHECK (status <> 'active' OR revoked_at IS NULL),
  CHECK (status <> 'active' OR provider_face_reference IS NOT NULL),
  CHECK (provider_deleted_at IS NULL OR provider_deletion_requested_at IS NOT NULL),
  CHECK (status <> 'deleted' OR provider_deleted_at IS NOT NULL),
  CHECK (retention_until IS NULL OR retention_until > created_at)
);

CREATE UNIQUE INDEX one_active_enrollment_per_runner
  ON marathon.face_enrollments(organization_id, event_id, registration_id)
  WHERE status = 'active';

CREATE UNIQUE INDEX one_active_registration_per_indexed_face
  ON marathon.face_enrollments(organization_id, event_id, provider_face_reference)
  WHERE status = 'active' AND provider_face_reference IS NOT NULL;

-- Every face search is recorded *before* calling Rekognition. A trigger later
-- checks current face-search consent, an active enrollment and a live session.
CREATE TABLE marathon.face_search_requests (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  participant_session_id UUID NOT NULL,
  face_enrollment_id UUID NOT NULL,
  consent_event_id UUID NOT NULL,
  status TEXT NOT NULL DEFAULT 'authorized'
    CHECK (status IN ('authorized','processing','completed','rejected','failed')),
  query_object_key TEXT,
  query_object_delete_after TIMESTAMPTZ,
  query_object_deleted_at TIMESTAMPTZ,
  requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  processed_at TIMESTAMPTZ,
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id, participant_session_id)
    REFERENCES marathon.participant_sessions(organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id, face_enrollment_id)
    REFERENCES marathon.face_enrollments(organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id, consent_event_id)
    REFERENCES marathon.participant_consent_events(organization_id, event_id, registration_id, id),
  CHECK (query_object_key IS NULL OR query_object_delete_after IS NOT NULL),
  CHECK (query_object_delete_after IS NULL OR query_object_delete_after > requested_at),
  CHECK (query_object_deleted_at IS NULL OR query_object_key IS NOT NULL),
  CHECK (processed_at IS NULL OR processed_at >= requested_at),
  CHECK (status <> 'completed' OR processed_at IS NOT NULL)
);

-- 4. Original images, derived previews, asynchronous jobs, and evidence --------

CREATE TABLE marathon.photo_upload_batches (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  uploader_membership_id UUID NOT NULL,
  status TEXT NOT NULL DEFAULT 'uploading'
    CHECK (status IN ('uploading','processing','completed','failed')),
  original_count INTEGER NOT NULL DEFAULT 0 CHECK (original_count >= 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id),
  FOREIGN KEY (organization_id, uploader_membership_id)
    REFERENCES marathon.organization_memberships(organization_id, id)
);

-- Multipart sessions are separate from accepted photos: unfinished uploads do
-- not have validated dimensions/hash yet and must not count toward billing.
CREATE TABLE marathon.photo_upload_sessions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  upload_batch_id UUID NOT NULL,
  object_key TEXT NOT NULL,
  provider_multipart_upload_id TEXT,
  status TEXT NOT NULL DEFAULT 'initiated'
    CHECK (status IN ('initiated','uploading','completed','aborted','expired')),
  expires_at TIMESTAMPTZ NOT NULL,
  completed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, object_key),
  FOREIGN KEY (organization_id, event_id, upload_batch_id)
    REFERENCES marathon.photo_upload_batches(organization_id, event_id, id),
  CHECK (expires_at > created_at),
  CHECK (status <> 'completed' OR completed_at IS NOT NULL)
);

CREATE TABLE marathon.photos (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  upload_batch_id UUID NOT NULL,
  source_filename TEXT,
  original_object_key TEXT NOT NULL,
  original_sha256 BYTEA NOT NULL CHECK (octet_length(original_sha256) = 32),
  byte_size BIGINT NOT NULL CHECK (byte_size > 0),
  mime_type TEXT NOT NULL CHECK (mime_type IN ('image/jpeg','image/png','image/webp')),
  width_px INTEGER NOT NULL CHECK (width_px > 0),
  height_px INTEGER NOT NULL CHECK (height_px > 0),
  captured_at TIMESTAMPTZ,
  processing_status TEXT NOT NULL DEFAULT 'pending'
    CHECK (processing_status IN ('pending','running','completed','failed')),
  publication_status TEXT NOT NULL DEFAULT 'hidden'
    CHECK (publication_status IN ('hidden','review','published')),
  published_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, original_sha256),
  UNIQUE (organization_id, event_id, original_object_key),
  FOREIGN KEY (organization_id, event_id, upload_batch_id)
    REFERENCES marathon.photo_upload_batches(organization_id, event_id, id),
  CHECK (publication_status <> 'published' OR published_at IS NOT NULL)
);

CREATE TABLE marathon.photo_variants (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  photo_id UUID NOT NULL,
  variant_kind TEXT NOT NULL CHECK (variant_kind IN ('thumbnail','watermarked_preview')),
  private_object_key TEXT NOT NULL,
  width_px INTEGER NOT NULL CHECK (width_px > 0),
  height_px INTEGER NOT NULL CHECK (height_px > 0),
  watermark_version INTEGER NOT NULL CHECK (watermark_version > 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, photo_id, variant_kind),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id)
);

CREATE TABLE marathon.photo_processing_jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  photo_id UUID NOT NULL,
  job_kind TEXT NOT NULL CHECK (job_kind IN ('preview','face_index','bib_ocr')),
  processing_version INTEGER NOT NULL DEFAULT 1 CHECK (processing_version > 0),
  status TEXT NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued','running','completed','failed','dead_letter')),
  attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
  max_attempts INTEGER NOT NULL DEFAULT 5 CHECK (max_attempts > 0),
  next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  lease_owner TEXT,
  lease_expires_at TIMESTAMPTZ,
  started_at TIMESTAMPTZ,
  finished_at TIMESTAMPTZ,
  last_error_code TEXT,
  last_error_at TIMESTAMPTZ,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, photo_id, job_kind, processing_version),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id),
  CHECK (attempt_count <= max_attempts),
  CHECK ((lease_owner IS NULL) = (lease_expires_at IS NULL)),
  CHECK (status <> 'running' OR lease_expires_at IS NOT NULL),
  CHECK (status <> 'running' OR started_at IS NOT NULL),
  CHECK (status <> 'completed' OR finished_at IS NOT NULL),
  CHECK (finished_at IS NULL OR started_at IS NOT NULL)
);

CREATE TABLE marathon.detected_faces (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  photo_id UUID NOT NULL,
  provider_face_reference TEXT,
  bounding_box JSONB NOT NULL DEFAULT '{}'::jsonb,
  detection_confidence NUMERIC(5,2)
    CHECK (detection_confidence BETWEEN 0 AND 100),
  provider_deletion_requested_at TIMESTAMPTZ,
  provider_deleted_at TIMESTAMPTZ,
  retention_until TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, photo_id, id),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id),
  CHECK (provider_deleted_at IS NULL OR provider_deletion_requested_at IS NOT NULL)
);

CREATE UNIQUE INDEX unique_indexed_face_reference
  ON marathon.detected_faces(organization_id, event_id, provider_face_reference)
  WHERE provider_face_reference IS NOT NULL;

CREATE TABLE marathon.detected_bibs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  photo_id UUID NOT NULL,
  raw_ocr_text TEXT NOT NULL CHECK (length(trim(raw_ocr_text)) > 0),
  bib_candidate TEXT NOT NULL CHECK (bib_candidate = trim(bib_candidate) AND bib_candidate <> ''),
  corrected_bib_number TEXT,
  corrected_by_membership_id UUID,
  corrected_at TIMESTAMPTZ,
  correction_reason TEXT,
  bounding_box JSONB NOT NULL DEFAULT '{}'::jsonb,
  detection_confidence NUMERIC(5,2)
    CHECK (detection_confidence BETWEEN 0 AND 100),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, photo_id, id),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id),
  FOREIGN KEY (organization_id, corrected_by_membership_id)
    REFERENCES marathon.organization_memberships(organization_id, id),
  CHECK ((corrected_bib_number IS NULL AND corrected_by_membership_id IS NULL
      AND corrected_at IS NULL AND correction_reason IS NULL)
    OR (corrected_bib_number IS NOT NULL AND corrected_by_membership_id IS NOT NULL
      AND corrected_at IS NOT NULL AND correction_reason IS NOT NULL
      AND corrected_bib_number = trim(corrected_bib_number)
      AND corrected_bib_number <> '' AND length(trim(correction_reason)) > 0))
);

CREATE TABLE marathon.photo_registration_matches (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  photo_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  source_kind TEXT NOT NULL CHECK (source_kind IN ('face','bib','manual')),
  decision TEXT NOT NULL DEFAULT 'candidate'
    CHECK (decision IN ('candidate','approved','rejected')),
  confidence NUMERIC(5,2) CHECK (confidence BETWEEN 0 AND 100),
  detected_face_id UUID,
  detected_bib_id UUID,
  face_enrollment_id UUID,
  reviewed_by_membership_id UUID,
  reviewed_at TIMESTAMPTZ,
  review_reason TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, photo_id, registration_id, source_kind),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, photo_id, detected_face_id)
    REFERENCES marathon.detected_faces(organization_id, event_id, photo_id, id),
  FOREIGN KEY (organization_id, event_id, photo_id, detected_bib_id)
    REFERENCES marathon.detected_bibs(organization_id, event_id, photo_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id, face_enrollment_id)
    REFERENCES marathon.face_enrollments(organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, reviewed_by_membership_id)
    REFERENCES marathon.organization_memberships(organization_id, id),
  CHECK ((source_kind = 'face' AND detected_face_id IS NOT NULL
          AND detected_bib_id IS NULL AND face_enrollment_id IS NOT NULL)
      OR (source_kind = 'bib' AND detected_face_id IS NULL
          AND detected_bib_id IS NOT NULL AND face_enrollment_id IS NULL)
      OR (source_kind = 'manual' AND detected_face_id IS NULL
          AND detected_bib_id IS NULL AND face_enrollment_id IS NULL)),
  CHECK ((reviewed_by_membership_id IS NULL) = (reviewed_at IS NULL)),
  CHECK (source_kind <> 'manual' OR reviewed_by_membership_id IS NOT NULL)
);

CREATE TABLE marathon.photo_match_reviews (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  match_id UUID NOT NULL,
  from_decision TEXT CHECK (from_decision IN ('candidate','approved','rejected')),
  to_decision TEXT NOT NULL CHECK (to_decision IN ('candidate','approved','rejected')),
  actor_membership_id UUID,
  reason TEXT,
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (organization_id, event_id, match_id)
    REFERENCES marathon.photo_registration_matches(organization_id, event_id, id),
  FOREIGN KEY (organization_id, actor_membership_id)
    REFERENCES marathon.organization_memberships(organization_id, id)
);

-- 5. Organizer-defined products, checkout, refunds, and purchased access -------

CREATE TABLE marathon.photo_products (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  product_kind TEXT NOT NULL CHECK (product_kind IN ('single_photo','all_event_photos')),
  currency CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  price_minor BIGINT NOT NULL CHECK (price_minor >= 0),
  active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id)
);

CREATE UNIQUE INDEX one_active_price_per_product_kind
  ON marathon.photo_products(organization_id, event_id, product_kind)
  WHERE active;

CREATE TABLE marathon.orders (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  merchant_account_id UUID NOT NULL,
  order_reference TEXT NOT NULL UNIQUE,
  currency CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  total_minor BIGINT NOT NULL CHECK (total_minor >= 0),
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','paid','failed','cancelled','refunded','partially_refunded')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  paid_at TIMESTAMPTZ,
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, id, merchant_account_id),
  UNIQUE (organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  FOREIGN KEY (organization_id, merchant_account_id)
    REFERENCES marathon.merchant_accounts(organization_id, id),
  CHECK (status <> 'paid' OR paid_at IS NOT NULL)
);

CREATE TABLE marathon.order_items (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  order_id UUID NOT NULL,
  product_id UUID NOT NULL,
  product_kind_snapshot TEXT NOT NULL
    CHECK (product_kind_snapshot IN ('single_photo','all_event_photos')),
  photo_id UUID,
  unit_price_minor BIGINT NOT NULL CHECK (unit_price_minor >= 0),
  currency CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id, order_id)
    REFERENCES marathon.orders(organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, product_id)
    REFERENCES marathon.photo_products(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id),
  CHECK ((product_kind_snapshot = 'single_photo' AND photo_id IS NOT NULL)
      OR (product_kind_snapshot = 'all_event_photos' AND photo_id IS NULL))
);

CREATE TABLE marathon.payment_attempts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  order_id UUID NOT NULL,
  merchant_account_id UUID NOT NULL,
  provider TEXT NOT NULL,
  provider_payment_reference TEXT,
  amount_minor BIGINT NOT NULL CHECK (amount_minor >= 0),
  captured_minor BIGINT NOT NULL DEFAULT 0
    CHECK (captured_minor >= 0 AND captured_minor <= amount_minor),
  currency CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  status TEXT NOT NULL DEFAULT 'initiated'
    CHECK (status IN ('initiated','pending','succeeded','failed','cancelled')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, order_id, id),
  UNIQUE (organization_id, event_id, id, provider, merchant_account_id),
  FOREIGN KEY (organization_id, event_id, order_id, merchant_account_id)
    REFERENCES marathon.orders(organization_id, event_id, id, merchant_account_id),
  FOREIGN KEY (organization_id, merchant_account_id, provider)
    REFERENCES marathon.merchant_accounts(organization_id, id, provider),
  CHECK (status <> 'succeeded' OR captured_minor = amount_minor),
  CHECK (status = 'succeeded' OR captured_minor = 0)
);

CREATE UNIQUE INDEX one_successful_capture_per_order
  ON marathon.payment_attempts(order_id)
  WHERE status = 'succeeded';

CREATE UNIQUE INDEX payment_attempt_provider_idempotency
  ON marathon.payment_attempts(merchant_account_id, provider, provider_payment_reference)
  WHERE provider_payment_reference IS NOT NULL;

CREATE TABLE marathon.payment_webhook_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  payment_attempt_id UUID NOT NULL,
  merchant_account_id UUID NOT NULL,
  provider TEXT NOT NULL,
  provider_event_reference TEXT NOT NULL,
  signature_verified BOOLEAN NOT NULL DEFAULT FALSE,
  processing_status TEXT NOT NULL DEFAULT 'received'
    CHECK (processing_status IN ('received','processed','rejected','failed')),
  received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  processed_at TIMESTAMPTZ,
  UNIQUE (merchant_account_id, provider, provider_event_reference),
  FOREIGN KEY (organization_id, event_id, payment_attempt_id, provider, merchant_account_id)
    REFERENCES marathon.payment_attempts(organization_id, event_id, id, provider, merchant_account_id),
  CHECK (processing_status <> 'processed' OR signature_verified)
);

CREATE TABLE marathon.refunds (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  order_id UUID NOT NULL,
  payment_attempt_id UUID NOT NULL,
  provider_refund_reference TEXT,
  amount_minor BIGINT NOT NULL CHECK (amount_minor > 0),
  status TEXT NOT NULL DEFAULT 'requested'
    CHECK (status IN ('requested','pending','succeeded','failed')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (organization_id, event_id, order_id)
    REFERENCES marathon.orders(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, order_id, payment_attempt_id)
    REFERENCES marathon.payment_attempts(organization_id, event_id, order_id, id)
);

CREATE UNIQUE INDEX refund_provider_idempotency
  ON marathon.refunds(payment_attempt_id, provider_refund_reference)
  WHERE provider_refund_reference IS NOT NULL;

CREATE TABLE marathon.download_entitlements (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  source_order_item_id UUID,
  access_kind TEXT NOT NULL CHECK (access_kind IN ('photo','event_all')),
  photo_id UUID,
  grant_reason TEXT NOT NULL CHECK (grant_reason IN ('purchase','free_event','manual')),
  granted_by_membership_id UUID,
  valid_from TIMESTAMPTZ NOT NULL DEFAULT now(),
  valid_until TIMESTAMPTZ,
  revoked_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id, source_order_item_id)
    REFERENCES marathon.order_items(organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id),
  FOREIGN KEY (organization_id, granted_by_membership_id)
    REFERENCES marathon.organization_memberships(organization_id, id),
  CHECK ((access_kind = 'photo' AND photo_id IS NOT NULL)
      OR (access_kind = 'event_all' AND photo_id IS NULL)),
  CHECK ((grant_reason = 'purchase' AND source_order_item_id IS NOT NULL)
      OR (grant_reason <> 'purchase' AND source_order_item_id IS NULL)),
  CHECK (grant_reason <> 'manual' OR granted_by_membership_id IS NOT NULL),
  CHECK (valid_until IS NULL OR valid_until > valid_from)
);

CREATE UNIQUE INDEX one_purchase_entitlement_per_item
  ON marathon.download_entitlements(source_order_item_id)
  WHERE grant_reason = 'purchase';

CREATE TABLE marathon.download_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  photo_id UUID NOT NULL,
  entitlement_id UUID NOT NULL,
  issued_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  signed_url_expires_at TIMESTAMPTZ NOT NULL,
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id, entitlement_id)
    REFERENCES marathon.download_entitlements(organization_id, event_id, registration_id, id),
  CHECK (signed_url_expires_at > issued_at)
);

-- 6. Event fee, unique-photo allowance, billing, and support trails ------------

CREATE TABLE marathon.event_fee_contracts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  participant_tier_limit INTEGER NOT NULL CHECK (participant_tier_limit > 0),
  registered_participant_count INTEGER NOT NULL CHECK (registered_participant_count >= 0),
  fixed_fee_minor BIGINT NOT NULL CHECK (fixed_fee_minor >= 0),
  included_unique_photo_count INTEGER NOT NULL CHECK (included_unique_photo_count >= 0),
  per_extra_photo_minor BIGINT NOT NULL CHECK (per_extra_photo_minor >= 0),
  currency CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  status TEXT NOT NULL DEFAULT 'draft'
    CHECK (status IN ('draft','accepted','billed','closed')),
  accepted_at TIMESTAMPTZ,
  UNIQUE (organization_id, event_id),
  UNIQUE (organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id)
);

CREATE TABLE marathon.photo_usage_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  photo_id UUID NOT NULL,
  usage_kind TEXT NOT NULL CHECK (usage_kind IN ('accepted_original','reversed_original')),
  photo_delta SMALLINT NOT NULL CHECK (photo_delta IN (-1, 1)),
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, photo_id, usage_kind),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id),
  CHECK ((usage_kind = 'accepted_original' AND photo_delta = 1)
      OR (usage_kind = 'reversed_original' AND photo_delta = -1))
);

CREATE TABLE marathon.platform_invoices (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  fee_contract_id UUID NOT NULL,
  invoice_reference TEXT NOT NULL UNIQUE,
  currency CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  total_minor BIGINT NOT NULL CHECK (total_minor >= 0),
  status TEXT NOT NULL DEFAULT 'draft'
    CHECK (status IN ('draft','issued','paid','void')),
  issued_at TIMESTAMPTZ,
  paid_at TIMESTAMPTZ,
  FOREIGN KEY (organization_id, event_id, fee_contract_id)
    REFERENCES marathon.event_fee_contracts(organization_id, event_id, id)
);

CREATE TABLE marathon.support_cases (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID,
  case_kind TEXT NOT NULL
    CHECK (case_kind IN ('wrong_email','missing_photo','incorrect_match','access','refund','other')),
  status TEXT NOT NULL DEFAULT 'open'
    CHECK (status IN ('open','investigating','resolved','closed')),
  subject TEXT NOT NULL,
  opened_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  resolved_at TIMESTAMPTZ,
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id)
);

CREATE TABLE marathon.audit_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL REFERENCES marathon.organizations(id),
  actor_user_id UUID REFERENCES marathon.app_users(id),
  event_id UUID,
  action TEXT NOT NULL,
  resource_type TEXT NOT NULL,
  resource_id UUID,
  safe_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id)
);

-- Platform-wide actions must not be disguised as actions in an arbitrary tenant.
CREATE TABLE marathon.platform_audit_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  actor_user_id UUID REFERENCES marathon.app_users(id),
  organization_id UUID REFERENCES marathon.organizations(id),
  action TEXT NOT NULL,
  resource_type TEXT NOT NULL,
  resource_id UUID,
  safe_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 7. Database-enforced cross-row invariants -------------------------------
-- Trigger checks supplement (not replace) PostgreSQL FKs/CHECKs and app auth.

CREATE FUNCTION marathon.lock_runner_consent(p_org UUID,p_event UUID,p_runner UUID)
RETURNS void LANGUAGE plpgsql AS $fn$
BEGIN
  -- Shared transaction lock for grant, withdrawal, enrollment and search.
  -- Hash collisions only serialize unrelated runners; they cannot grant access.
  PERFORM pg_advisory_xact_lock(hashtextextended(
    p_org::text || ':' || p_event::text || ':' || p_runner::text, 0));
END;
$fn$;

CREATE FUNCTION marathon.serialize_face_consent_event()
RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
  -- Serialize grant/withdrawal with face-search request authorization.
  PERFORM marathon.lock_runner_consent(NEW.organization_id,NEW.event_id,NEW.registration_id);
  PERFORM 1 FROM marathon.registrations
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND id = NEW.registration_id;
  IF NOT FOUND THEN RAISE EXCEPTION 'registration not found for consent'; END IF;
  IF NEW.action = 'granted' AND NEW.expires_at IS NOT NULL
     AND NEW.expires_at <= now() THEN
    RAISE EXCEPTION 'cannot grant expired consent';
  END IF;
  SELECT COALESCE(MAX(consent_version),0) + 1 INTO NEW.consent_version
    FROM marathon.participant_consent_events
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND registration_id = NEW.registration_id AND consent_kind = NEW.consent_kind;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER consent_serialization
BEFORE INSERT ON marathon.participant_consent_events
FOR EACH ROW EXECUTE FUNCTION marathon.serialize_face_consent_event();

CREATE FUNCTION marathon.validate_face_enrollment()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE latest RECORD;
BEGIN
  PERFORM 1 FROM marathon.participant_consent_events
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND registration_id = NEW.registration_id AND id = NEW.consent_event_id
     AND consent_kind = 'face_enrollment' AND action = 'granted';
  IF NOT FOUND THEN
    RAISE EXCEPTION 'face enrollment must reference a face-enrollment grant';
  END IF;
  IF NEW.status IN ('pending','active') THEN
    PERFORM marathon.lock_runner_consent(NEW.organization_id,NEW.event_id,NEW.registration_id);
    PERFORM 1 FROM marathon.registrations WHERE organization_id = NEW.organization_id
      AND event_id = NEW.event_id AND id = NEW.registration_id AND status = 'active';
    IF NOT FOUND THEN RAISE EXCEPTION 'face enrollment denied for inactive registration'; END IF;
    SELECT id, action, expires_at INTO latest
      FROM marathon.participant_consent_events
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.registration_id AND consent_kind = 'face_enrollment'
     ORDER BY consent_version DESC LIMIT 1;
    IF latest.id IS NULL OR latest.action <> 'granted'
       OR latest.id <> NEW.consent_event_id
       OR (latest.expires_at IS NOT NULL AND latest.expires_at <= now()) THEN
      RAISE EXCEPTION 'face enrollment requires the latest active face-enrollment grant';
    END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER face_enrollment_consent_guard
BEFORE INSERT OR UPDATE ON marathon.face_enrollments
FOR EACH ROW EXECUTE FUNCTION marathon.validate_face_enrollment();

CREATE FUNCTION marathon.validate_face_search_request()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE latest RECORD;
  enrolled BOOLEAN;
  session_ok BOOLEAN;
  feature_on BOOLEAN;
BEGIN
  PERFORM 1 FROM marathon.participant_consent_events
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND registration_id = NEW.registration_id AND id = NEW.consent_event_id
     AND consent_kind = 'face_search' AND action = 'granted';
  IF NOT FOUND THEN
    RAISE EXCEPTION 'face search must reference a face-search grant';
  END IF;
  IF NEW.status IN ('authorized','processing','completed') THEN
    -- Both this trigger and the withdrawal trigger lock the same runner.
    PERFORM marathon.lock_runner_consent(NEW.organization_id,NEW.event_id,NEW.registration_id);
    PERFORM 1 FROM marathon.registrations
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND id = NEW.registration_id AND status = 'active';
    IF NOT FOUND THEN RAISE EXCEPTION 'face-search runner not found'; END IF;

    SELECT id, action, expires_at INTO latest
      FROM marathon.participant_consent_events
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.registration_id AND consent_kind = 'face_search'
     ORDER BY consent_version DESC LIMIT 1;
    IF latest.id IS NULL OR latest.action <> 'granted'
       OR latest.id <> NEW.consent_event_id
       OR (latest.expires_at IS NOT NULL AND latest.expires_at <= now()) THEN
      RAISE EXCEPTION 'face search denied: no current face-search consent';
    END IF;

    SELECT EXISTS (
      SELECT 1 FROM marathon.face_enrollments
       WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
         AND registration_id = NEW.registration_id
         AND id = NEW.face_enrollment_id AND status = 'active'
         AND revoked_at IS NULL
         AND (retention_until IS NULL OR retention_until > now())
    ) INTO enrolled;
    SELECT EXISTS (
      SELECT 1 FROM marathon.participant_sessions
       WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
         AND registration_id = NEW.registration_id
         AND id = NEW.participant_session_id
         AND revoked_at IS NULL AND expires_at > now()
    ) INTO session_ok;
    SELECT EXISTS (
      SELECT 1 FROM marathon.event_ai_configs
       WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
         AND face_search_enabled AND face_indexing_enabled
         AND collection_deleted_at IS NULL
         AND (face_retention_until IS NULL OR face_retention_until > now())
    ) INTO feature_on;
    IF NOT enrolled OR NOT session_ok OR NOT feature_on THEN
      RAISE EXCEPTION 'face search denied: enrollment, session or event AI disabled';
    END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER face_search_authorization_guard
BEFORE INSERT OR UPDATE ON marathon.face_search_requests
FOR EACH ROW EXECUTE FUNCTION marathon.validate_face_search_request();

CREATE FUNCTION marathon.apply_face_consent_withdrawal()
RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
  IF NEW.action = 'withdrawn' AND NEW.consent_kind IN ('face_enrollment','face_search') THEN
    UPDATE marathon.face_enrollments
       SET status = CASE WHEN provider_face_reference IS NULL THEN 'revoked'
                         ELSE 'deletion_pending' END,
           revoked_at = COALESCE(revoked_at, NEW.recorded_at),
           provider_deletion_requested_at = CASE
             WHEN provider_face_reference IS NOT NULL
             THEN COALESCE(provider_deletion_requested_at, now())
             ELSE provider_deletion_requested_at END
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.registration_id
       AND status IN ('pending','active');
    UPDATE marathon.face_search_requests
       SET status = 'rejected', processed_at = GREATEST(now(),requested_at)
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.registration_id
       AND status IN ('authorized','processing');
    UPDATE marathon.photo_registration_matches
       SET decision = 'rejected', reviewed_by_membership_id = NULL,
           reviewed_at = NULL, review_reason = 'face consent withdrawn'
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.registration_id AND source_kind = 'face'
       AND decision <> 'rejected';
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER on_face_consent_withdrawal
AFTER INSERT ON marathon.participant_consent_events
FOR EACH ROW EXECUTE FUNCTION marathon.apply_face_consent_withdrawal();

-- Suspension/withdrawal of the underlying registration must also invalidate
-- live biometric actions, even if explicit consent has not been withdrawn.
CREATE FUNCTION marathon.revoke_inactive_registration_face_access()
RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
  IF OLD.status = 'active' AND NEW.status <> 'active' THEN
    PERFORM marathon.lock_runner_consent(NEW.organization_id,NEW.event_id,NEW.id);
    UPDATE marathon.face_enrollments
       SET status = CASE WHEN provider_face_reference IS NULL THEN 'revoked'
                         ELSE 'deletion_pending' END,
           revoked_at = COALESCE(revoked_at,now()),
           provider_deletion_requested_at = CASE
             WHEN provider_face_reference IS NOT NULL
             THEN COALESCE(provider_deletion_requested_at,now())
             ELSE provider_deletion_requested_at END
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.id AND status IN ('pending','active');
    UPDATE marathon.face_search_requests
       SET status='rejected',processed_at=GREATEST(now(),requested_at)
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.id AND status IN ('authorized','processing');
    UPDATE marathon.photo_registration_matches
       SET decision='rejected',reviewed_by_membership_id=NULL,reviewed_at=NULL,
           review_reason='participant registration inactive'
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.id AND source_kind='face' AND decision <> 'rejected';
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER inactive_registration_face_access
AFTER UPDATE OF status ON marathon.registrations
FOR EACH ROW EXECUTE FUNCTION marathon.revoke_inactive_registration_face_access();

CREATE FUNCTION marathon.guard_event_photo_face_index()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE enabled BOOLEAN;
  requires_indexing BOOLEAN := FALSE;
BEGIN
  IF TG_TABLE_NAME = 'detected_faces' THEN
    requires_indexing := NEW.provider_face_reference IS NOT NULL;
  ELSIF TG_TABLE_NAME = 'photo_processing_jobs' THEN
    requires_indexing := NEW.job_kind = 'face_index' AND NEW.status = 'running';
  END IF;
  IF requires_indexing THEN
    SELECT EXISTS (
      SELECT 1 FROM marathon.event_ai_configs
       WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
         AND face_indexing_enabled AND collection_deletion_requested_at IS NULL
         AND collection_deleted_at IS NULL
         AND (face_retention_until IS NULL OR face_retention_until > now())
    ) INTO enabled;
    IF NOT enabled THEN RAISE EXCEPTION 'event face indexing is disabled'; END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER face_index_job_guard
BEFORE INSERT OR UPDATE OF job_kind,status ON marathon.photo_processing_jobs
FOR EACH ROW EXECUTE FUNCTION marathon.guard_event_photo_face_index();

CREATE TRIGGER indexed_photo_face_guard
BEFORE INSERT OR UPDATE OF provider_face_reference ON marathon.detected_faces
FOR EACH ROW EXECUTE FUNCTION marathon.guard_event_photo_face_index();

CREATE FUNCTION marathon.protect_raw_bib_evidence()
RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
  IF ROW(NEW.raw_ocr_text, NEW.bib_candidate, NEW.bounding_box, NEW.detection_confidence,
         NEW.photo_id, NEW.organization_id, NEW.event_id)
     IS DISTINCT FROM
     ROW(OLD.raw_ocr_text, OLD.bib_candidate, OLD.bounding_box, OLD.detection_confidence,
         OLD.photo_id, OLD.organization_id, OLD.event_id) THEN
    RAISE EXCEPTION 'raw OCR evidence is immutable; use correction fields';
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER raw_bib_evidence_immutable
BEFORE UPDATE ON marathon.detected_bibs
FOR EACH ROW EXECUTE FUNCTION marathon.protect_raw_bib_evidence();

CREATE FUNCTION marathon.validate_photo_match()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE bib TEXT;
  runner_bib TEXT;
  enrollment_ok BOOLEAN;
  search_grant_ok BOOLEAN;
BEGIN
  IF NEW.decision = 'approved' AND NEW.source_kind = 'bib' THEN
    SELECT COALESCE(corrected_bib_number, bib_candidate) INTO bib
      FROM marathon.detected_bibs WHERE id = NEW.detected_bib_id
        AND organization_id = NEW.organization_id AND event_id = NEW.event_id;
    SELECT bib_number INTO runner_bib FROM marathon.registrations
     WHERE id = NEW.registration_id AND organization_id = NEW.organization_id
       AND event_id = NEW.event_id;
    IF bib IS DISTINCT FROM runner_bib THEN
      RAISE EXCEPTION 'approved bib match contradicts OCR/correction evidence';
    END IF;
  END IF;
  IF NEW.decision = 'approved' AND NEW.source_kind = 'face' THEN
    PERFORM marathon.lock_runner_consent(NEW.organization_id,NEW.event_id,NEW.registration_id);
    SELECT EXISTS (
      SELECT 1 FROM marathon.face_enrollments
      WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
        AND registration_id = NEW.registration_id AND id = NEW.face_enrollment_id
        AND status = 'active' AND revoked_at IS NULL
    ) INTO enrollment_ok;
    SELECT EXISTS (
      SELECT 1 FROM marathon.participant_consent_events c
      WHERE c.organization_id = NEW.organization_id AND c.event_id = NEW.event_id
        AND c.registration_id = NEW.registration_id AND c.consent_kind = 'face_search'
        AND c.action = 'granted'
        AND (c.expires_at IS NULL OR c.expires_at > now())
        AND c.consent_version = (
          SELECT max(consent_version) FROM marathon.participant_consent_events
          WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
            AND registration_id = NEW.registration_id AND consent_kind = 'face_search'
        )
    ) INTO search_grant_ok;
    IF NOT enrollment_ok OR NOT search_grant_ok THEN
      RAISE EXCEPTION 'approved face match requires active enrollment and face-search consent';
    END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER photo_match_integrity_guard
BEFORE INSERT OR UPDATE OF decision, source_kind, registration_id, photo_id,
  detected_bib_id, detected_face_id, face_enrollment_id
ON marathon.photo_registration_matches
FOR EACH ROW EXECUTE FUNCTION marathon.validate_photo_match();

CREATE FUNCTION marathon.capture_match_review()
RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
  IF TG_OP = 'INSERT' THEN
    INSERT INTO marathon.photo_match_reviews (
      organization_id, event_id, match_id, from_decision, to_decision,
      actor_membership_id, reason
    ) VALUES (NEW.organization_id, NEW.event_id, NEW.id, NULL, NEW.decision,
              NEW.reviewed_by_membership_id, NEW.review_reason);
  ELSIF NEW.decision IS DISTINCT FROM OLD.decision
     OR NEW.review_reason IS DISTINCT FROM OLD.review_reason
     OR NEW.reviewed_by_membership_id IS DISTINCT FROM OLD.reviewed_by_membership_id THEN
    INSERT INTO marathon.photo_match_reviews (
      organization_id, event_id, match_id, from_decision, to_decision,
      actor_membership_id, reason
    ) VALUES (
      NEW.organization_id, NEW.event_id, NEW.id, OLD.decision,
      NEW.decision, NEW.reviewed_by_membership_id, NEW.review_reason
    );
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER photo_match_review_history
AFTER INSERT OR UPDATE OF decision,review_reason,reviewed_by_membership_id
ON marathon.photo_registration_matches
FOR EACH ROW EXECUTE FUNCTION marathon.capture_match_review();

CREATE FUNCTION marathon.validate_bib_correction()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE runner_bib TEXT;
BEGIN
  IF NEW.corrected_bib_number IS DISTINCT FROM OLD.corrected_bib_number THEN
    IF EXISTS (
      SELECT 1 FROM marathon.photo_registration_matches m
      JOIN marathon.registrations r
        ON r.organization_id = m.organization_id AND r.event_id = m.event_id
       AND r.id = m.registration_id
      WHERE m.organization_id = NEW.organization_id AND m.event_id = NEW.event_id
        AND m.detected_bib_id = NEW.id AND m.decision = 'approved'
        AND r.bib_number IS DISTINCT FROM COALESCE(NEW.corrected_bib_number,NEW.bib_candidate)
    ) THEN RAISE EXCEPTION 'correction contradicts approved bib matches; review first'; END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER corrected_bib_match_guard
BEFORE UPDATE OF corrected_bib_number ON marathon.detected_bibs
FOR EACH ROW EXECUTE FUNCTION marathon.validate_bib_correction();

CREATE FUNCTION marathon.validate_order_line()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE ord RECORD;
  product RECORD;
  eligible BOOLEAN;
  checked_order_id UUID;
  checked_organization_id UUID;
  checked_event_id UUID;
BEGIN
  -- Serialize item writes against checkout initiation for this order.
  IF TG_OP = 'DELETE' THEN
    checked_order_id := OLD.order_id;
    checked_organization_id := OLD.organization_id;
    checked_event_id := OLD.event_id;
  ELSE
    checked_order_id := NEW.order_id;
    checked_organization_id := NEW.organization_id;
    checked_event_id := NEW.event_id;
  END IF;
  SELECT * INTO ord FROM marathon.orders
   WHERE id = checked_order_id
     AND organization_id = checked_organization_id
     AND event_id = checked_event_id
   FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'order not found'; END IF;
  IF ord.status <> 'pending' OR EXISTS (
    SELECT 1 FROM marathon.payment_attempts p
    WHERE p.organization_id = ord.organization_id AND p.event_id = ord.event_id
      AND p.order_id = ord.id
  ) THEN RAISE EXCEPTION 'cannot mutate cart after checkout initiation'; END IF;

  IF TG_OP <> 'DELETE' THEN
    IF TG_OP = 'UPDATE' AND
       ROW(NEW.organization_id, NEW.event_id, NEW.registration_id, NEW.order_id)
       IS DISTINCT FROM
       ROW(OLD.organization_id, OLD.event_id, OLD.registration_id, OLD.order_id) THEN
      RAISE EXCEPTION 'cannot move an order line to another order or runner';
    END IF;
    SELECT * INTO product FROM marathon.photo_products
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND id = NEW.product_id;
    IF NOT FOUND OR NOT product.active
       OR product.product_kind <> NEW.product_kind_snapshot
       OR product.currency <> NEW.currency OR product.currency <> ord.currency
       OR product.price_minor <> NEW.unit_price_minor THEN
      RAISE EXCEPTION 'order item must snapshot current active product and currency';
    END IF;
    IF NEW.product_kind_snapshot = 'single_photo' THEN
      SELECT EXISTS (
        SELECT 1 FROM marathon.photo_registration_matches m
        JOIN marathon.photos ph ON ph.organization_id = m.organization_id
         AND ph.event_id = m.event_id AND ph.id = m.photo_id
        WHERE m.organization_id = NEW.organization_id AND m.event_id = NEW.event_id
          AND m.registration_id = NEW.registration_id AND m.photo_id = NEW.photo_id
          AND m.decision = 'approved' AND ph.publication_status = 'published'
      ) INTO eligible;
      IF NOT eligible THEN RAISE EXCEPTION 'single photo is not approved and published for runner'; END IF;
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER order_line_integrity_guard
BEFORE INSERT OR UPDATE OR DELETE ON marathon.order_items
FOR EACH ROW EXECUTE FUNCTION marathon.validate_order_line();

CREATE FUNCTION marathon.validate_payment_attempt()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE ord RECORD;
  item_sum NUMERIC;
  item_count BIGINT;
  merchant_ok BOOLEAN;
  reserved_refunds NUMERIC;
BEGIN
  IF TG_OP = 'UPDATE' AND
     ROW(NEW.organization_id,NEW.event_id,NEW.order_id,NEW.merchant_account_id,
         NEW.provider,NEW.amount_minor,NEW.currency)
     IS DISTINCT FROM
     ROW(OLD.organization_id,OLD.event_id,OLD.order_id,OLD.merchant_account_id,
         OLD.provider,OLD.amount_minor,OLD.currency) THEN
    RAISE EXCEPTION 'payment attempt identity and amount are immutable';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF OLD.status IN ('succeeded','failed','cancelled') AND
       (NEW.status IS DISTINCT FROM OLD.status OR
        NEW.captured_minor IS DISTINCT FROM OLD.captured_minor) THEN
      RAISE EXCEPTION 'terminal payment result is immutable';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
      (OLD.status = 'initiated' AND NEW.status IN ('pending','succeeded','failed','cancelled')) OR
      (OLD.status = 'pending' AND NEW.status IN ('succeeded','failed','cancelled'))
    ) THEN RAISE EXCEPTION 'invalid payment status transition'; END IF;
  END IF;

  SELECT * INTO ord FROM marathon.orders
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND id = NEW.order_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'payment order not found'; END IF;
  IF NEW.amount_minor <> ord.total_minor OR NEW.currency <> ord.currency
     OR NEW.merchant_account_id <> ord.merchant_account_id THEN
    RAISE EXCEPTION 'payment amount/currency/merchant does not match order';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF ord.status <> 'pending' THEN RAISE EXCEPTION 'order is not payable'; END IF;
    SELECT COUNT(*), COALESCE(SUM(unit_price_minor),0)
      INTO item_count, item_sum FROM marathon.order_items
     WHERE organization_id = ord.organization_id AND event_id = ord.event_id
       AND order_id = ord.id;
    IF item_count = 0 OR item_sum <> ord.total_minor THEN
      RAISE EXCEPTION 'order total does not equal immutable line-item snapshot total';
    END IF;
    SELECT EXISTS (
      SELECT 1 FROM marathon.merchant_accounts m
      JOIN marathon.event_payment_settings s
        ON s.organization_id = m.organization_id AND s.merchant_account_id = m.id
      WHERE m.organization_id = NEW.organization_id AND m.id = NEW.merchant_account_id
        AND m.provider = NEW.provider AND m.status = 'verified'
        AND s.event_id = NEW.event_id AND s.status = 'verified'
        AND s.currency = NEW.currency
    ) INTO merchant_ok;
    IF NOT merchant_ok THEN RAISE EXCEPTION 'merchant and event payment settings not verified'; END IF;
  END IF;

  IF TG_OP = 'UPDATE' THEN
    SELECT COALESCE(SUM(amount_minor),0) INTO reserved_refunds
      FROM marathon.refunds
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND payment_attempt_id = NEW.id AND status IN ('requested','pending','succeeded');
    IF reserved_refunds > NEW.captured_minor THEN
      RAISE EXCEPTION 'captured amount is below existing refunds';
    END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER payment_attempt_integrity_guard
BEFORE INSERT OR UPDATE ON marathon.payment_attempts
FOR EACH ROW EXECUTE FUNCTION marathon.validate_payment_attempt();

CREATE FUNCTION marathon.validate_order_transition()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE paid_attempt BOOLEAN;
  completed_refund_total NUMERIC;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF ROW(NEW.organization_id,NEW.event_id,NEW.registration_id,
           NEW.merchant_account_id,NEW.currency,NEW.total_minor)
       IS DISTINCT FROM
       ROW(OLD.organization_id,OLD.event_id,OLD.registration_id,
           OLD.merchant_account_id,OLD.currency,OLD.total_minor)
       AND EXISTS (SELECT 1 FROM marathon.payment_attempts
                    WHERE organization_id = OLD.organization_id
                      AND event_id = OLD.event_id AND order_id = OLD.id) THEN
      RAISE EXCEPTION 'cannot alter order financial identity after checkout';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
      (OLD.status = 'pending' AND NEW.status IN ('paid','failed','cancelled')) OR
      (OLD.status = 'paid' AND NEW.status IN ('partially_refunded','refunded')) OR
      (OLD.status = 'partially_refunded' AND NEW.status = 'refunded')
    ) THEN RAISE EXCEPTION 'invalid order status transition'; END IF;

    IF NEW.status = 'paid' AND OLD.status <> 'paid' THEN
      SELECT EXISTS (
        SELECT 1 FROM marathon.payment_attempts
         WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
           AND order_id = NEW.id AND status = 'succeeded'
           AND captured_minor = NEW.total_minor
      ) INTO paid_attempt;
      IF NOT paid_attempt THEN RAISE EXCEPTION 'paid order requires successful full capture'; END IF;
    END IF;
    IF NEW.status IN ('partially_refunded','refunded') AND NEW.status <> OLD.status THEN
      SELECT COALESCE(SUM(r.amount_minor),0) INTO completed_refund_total
      FROM marathon.refunds r JOIN marathon.payment_attempts p
        ON p.organization_id = r.organization_id AND p.event_id = r.event_id
       AND p.id = r.payment_attempt_id
      WHERE r.organization_id = NEW.organization_id AND r.event_id = NEW.event_id
        AND r.order_id = NEW.id AND r.status = 'succeeded' AND p.status = 'succeeded';
      IF (NEW.status = 'refunded' AND completed_refund_total <> NEW.total_minor)
         OR (NEW.status = 'partially_refunded'
             AND (completed_refund_total <= 0 OR completed_refund_total >= NEW.total_minor)) THEN
        RAISE EXCEPTION 'order refund status disagrees with completed refund totals';
      END IF;
    END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER order_transition_guard
BEFORE UPDATE ON marathon.orders
FOR EACH ROW EXECUTE FUNCTION marathon.validate_order_transition();

-- Full refunds eliminate purchased download rights even if the caller forgets
-- to issue a separate entitlement-revocation statement.
CREATE FUNCTION marathon.revoke_purchases_on_full_refund()
RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
  IF NEW.status = 'refunded' AND OLD.status <> 'refunded' THEN
    UPDATE marathon.download_entitlements e SET revoked_at = now()
      FROM marathon.order_items i
     WHERE i.organization_id = NEW.organization_id AND i.event_id = NEW.event_id
       AND i.order_id = NEW.id
       AND e.organization_id = i.organization_id AND e.event_id = i.event_id
       AND e.source_order_item_id = i.id AND e.grant_reason = 'purchase'
       AND e.revoked_at IS NULL;
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER revoke_entitlements_on_refund
AFTER UPDATE OF status ON marathon.orders
FOR EACH ROW EXECUTE FUNCTION marathon.revoke_purchases_on_full_refund();

CREATE FUNCTION marathon.validate_refund_limit()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE pay RECORD;
  already_reserved NUMERIC;
BEGIN
  IF TG_OP = 'UPDATE' AND
     ROW(NEW.organization_id,NEW.event_id,NEW.order_id,NEW.payment_attempt_id,NEW.amount_minor)
     IS DISTINCT FROM
     ROW(OLD.organization_id,OLD.event_id,OLD.order_id,OLD.payment_attempt_id,OLD.amount_minor) THEN
    RAISE EXCEPTION 'refund identity and amount are immutable';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF OLD.status IN ('succeeded','failed') AND NEW.status IS DISTINCT FROM OLD.status THEN
      RAISE EXCEPTION 'terminal refund status is immutable';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
      (OLD.status = 'requested' AND NEW.status IN ('pending','succeeded','failed')) OR
      (OLD.status = 'pending' AND NEW.status IN ('succeeded','failed'))
    ) THEN RAISE EXCEPTION 'invalid refund status transition'; END IF;
  END IF;
  SELECT * INTO pay FROM marathon.payment_attempts
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND order_id = NEW.order_id AND id = NEW.payment_attempt_id FOR UPDATE;
  IF NOT FOUND OR pay.status <> 'succeeded' THEN
    RAISE EXCEPTION 'refund requires a captured payment belonging to its order';
  END IF;
  SELECT COALESCE(SUM(amount_minor),0) INTO already_reserved
    FROM marathon.refunds
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND payment_attempt_id = NEW.payment_attempt_id
     AND status IN ('requested','pending','succeeded') AND id <> NEW.id;
  IF NEW.status IN ('requested','pending','succeeded')
     AND already_reserved + NEW.amount_minor > pay.captured_minor THEN
    RAISE EXCEPTION 'refunds exceed captured payment';
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER refund_capture_guard
BEFORE INSERT OR UPDATE ON marathon.refunds
FOR EACH ROW EXECUTE FUNCTION marathon.validate_refund_limit();

CREATE FUNCTION marathon.validate_download_entitlement()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE line RECORD;
  order_status TEXT;
  event_gallery_mode TEXT;
BEGIN
  IF TG_OP = 'UPDATE' AND
     ROW(NEW.organization_id,NEW.event_id,NEW.registration_id,
         NEW.source_order_item_id,NEW.access_kind,NEW.photo_id,NEW.grant_reason)
     IS DISTINCT FROM
     ROW(OLD.organization_id,OLD.event_id,OLD.registration_id,
         OLD.source_order_item_id,OLD.access_kind,OLD.photo_id,OLD.grant_reason) THEN
    RAISE EXCEPTION 'entitlement identity cannot be changed; revoke instead';
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.revoked_at IS NOT NULL
     AND NEW.revoked_at IS DISTINCT FROM OLD.revoked_at THEN
    RAISE EXCEPTION 'revoked entitlement is immutable';
  END IF;

  IF NEW.grant_reason = 'purchase' THEN
    SELECT i.*, o.status AS purchased_order_status INTO line
      FROM marathon.order_items i JOIN marathon.orders o
        ON o.organization_id = i.organization_id AND o.event_id = i.event_id
       AND o.id = i.order_id
     WHERE i.organization_id = NEW.organization_id AND i.event_id = NEW.event_id
       AND i.registration_id = NEW.registration_id AND i.id = NEW.source_order_item_id;
    IF NOT FOUND OR (TG_OP = 'INSERT' AND line.purchased_order_status <> 'paid')
       OR (line.product_kind_snapshot = 'single_photo'
           AND (NEW.access_kind <> 'photo' OR NEW.photo_id IS DISTINCT FROM line.photo_id))
       OR (line.product_kind_snapshot = 'all_event_photos'
           AND (NEW.access_kind <> 'event_all' OR NEW.photo_id IS NOT NULL)) THEN
      RAISE EXCEPTION 'purchase entitlement must match a paid order item and product';
    END IF;
  ELSIF NEW.grant_reason = 'free_event' THEN
    SELECT gallery_mode INTO event_gallery_mode FROM marathon.events
     WHERE organization_id = NEW.organization_id AND id = NEW.event_id;
    IF event_gallery_mode IS DISTINCT FROM 'free' THEN
      RAISE EXCEPTION 'free entitlement requires an event in free-gallery mode';
    END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER download_entitlement_integrity_guard
BEFORE INSERT OR UPDATE ON marathon.download_entitlements
FOR EACH ROW EXECUTE FUNCTION marathon.validate_download_entitlement();

CREATE FUNCTION marathon.validate_download_event()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE entitled BOOLEAN;
BEGIN
  SELECT EXISTS (
    SELECT 1 FROM marathon.download_entitlements e
    JOIN marathon.photos p ON p.organization_id = e.organization_id
      AND p.event_id = e.event_id AND p.id = NEW.photo_id
    WHERE e.organization_id = NEW.organization_id AND e.event_id = NEW.event_id
      AND e.registration_id = NEW.registration_id AND e.id = NEW.entitlement_id
      AND e.revoked_at IS NULL AND e.valid_from <= now()
      AND (e.valid_until IS NULL OR e.valid_until > now())
      AND (e.access_kind = 'event_all' OR (e.access_kind = 'photo' AND e.photo_id = NEW.photo_id))
      AND p.publication_status = 'published'
      AND EXISTS (
        SELECT 1 FROM marathon.photo_registration_matches m
        WHERE m.organization_id = NEW.organization_id AND m.event_id = NEW.event_id
          AND m.registration_id = NEW.registration_id AND m.photo_id = NEW.photo_id
          AND m.decision = 'approved'
      )
  ) INTO entitled;
  IF NOT entitled THEN
    RAISE EXCEPTION 'download requires current entitlement and approved published match';
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER downloaded_photo_guard
BEFORE INSERT ON marathon.download_events
FOR EACH ROW EXECUTE FUNCTION marathon.validate_download_event();

CREATE FUNCTION marathon.validate_photo_usage()
RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
  IF NEW.usage_kind = 'reversed_original' AND NOT EXISTS (
    SELECT 1 FROM marathon.photo_usage_events
    WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
      AND photo_id = NEW.photo_id AND usage_kind = 'accepted_original'
  ) THEN RAISE EXCEPTION 'cannot reverse a photo that was never accepted'; END IF;
  RETURN NEW;
END;
$fn$;

CREATE TRIGGER photo_usage_reversal_guard
BEFORE INSERT ON marathon.photo_usage_events
FOR EACH ROW EXECUTE FUNCTION marathon.validate_photo_usage();

-- 7. Tenant indexes and query-path indexes ------------------------------------

CREATE INDEX registrations_by_verified_contact
  ON marathon.registrations(organization_id, event_id, email_normalized, bib_number);
CREATE INDEX auth_challenges_by_runner
  ON marathon.participant_auth_challenges(organization_id, event_id, registration_id, expires_at DESC);
CREATE INDEX participant_sessions_by_runner
  ON marathon.participant_sessions(organization_id, event_id, registration_id, expires_at DESC);
CREATE INDEX published_photos_by_event
  ON marathon.photos(organization_id, event_id, published_at DESC, id DESC)
  WHERE publication_status = 'published';
CREATE INDEX photo_matches_by_participant
  ON marathon.photo_registration_matches(organization_id, event_id, registration_id, photo_id)
  WHERE decision = 'approved';
CREATE INDEX photo_matches_needing_review
  ON marathon.photo_registration_matches(organization_id, event_id, created_at)
  WHERE decision = 'candidate';
CREATE INDEX detected_bib_lookup
  ON marathon.detected_bibs(organization_id, event_id, bib_candidate);
CREATE INDEX corrected_bib_lookup
  ON marathon.detected_bibs(organization_id, event_id, corrected_bib_number)
  WHERE corrected_bib_number IS NOT NULL;
CREATE INDEX photo_processing_queue
  ON marathon.photo_processing_jobs(organization_id, event_id, status, updated_at)
  WHERE status IN ('queued','failed');
CREATE INDEX orders_by_runner
  ON marathon.orders(organization_id, event_id, registration_id, created_at DESC, id);
CREATE INDEX entitlements_by_runner
  ON marathon.download_entitlements(organization_id, event_id, registration_id, access_kind)
  WHERE revoked_at IS NULL;
CREATE INDEX photo_usage_by_event
  ON marathon.photo_usage_events(organization_id, event_id, recorded_at DESC);
CREATE INDEX audit_by_event
  ON marathon.audit_events(organization_id, event_id, occurred_at DESC);

-- Cost-justified indexes for selective FKs and queue/reconciliation queries.
CREATE INDEX staff_by_event
  ON marathon.event_staff_assignments(organization_id,event_id,status,membership_id);
CREATE INDEX imports_by_event
  ON marathon.registration_import_batches(organization_id,event_id,created_at DESC);
CREATE INDEX upload_sessions_by_batch
  ON marathon.photo_upload_sessions(organization_id,event_id,upload_batch_id,status);
CREATE INDEX upload_sessions_expiry
  ON marathon.photo_upload_sessions(expires_at)
  WHERE status IN ('initiated','uploading');
CREATE INDEX processing_jobs_due
  ON marathon.photo_processing_jobs(next_attempt_at, id)
  WHERE status IN ('queued','failed');
CREATE INDEX processing_jobs_expired_leases
  ON marathon.photo_processing_jobs(lease_expires_at, id)
  WHERE status = 'running';
CREATE INDEX consent_history_by_runner
  ON marathon.participant_consent_events
     (organization_id,event_id,registration_id,consent_kind,consent_version DESC);
CREATE INDEX face_search_audit_by_runner
  ON marathon.face_search_requests(organization_id,event_id,registration_id,requested_at DESC);
CREATE INDEX pending_biometric_deletions
  ON marathon.face_enrollments(provider_deletion_requested_at)
  WHERE status = 'deletion_pending' AND provider_deleted_at IS NULL;
CREATE INDEX match_reviews_by_match
  ON marathon.photo_match_reviews(organization_id,event_id,match_id,recorded_at DESC);
CREATE INDEX refunds_by_payment
  ON marathon.refunds(organization_id,event_id,payment_attempt_id,status);
CREATE INDEX downloads_by_runner
  ON marathon.download_events(organization_id,event_id,registration_id,issued_at DESC,id);
CREATE INDEX support_cases_by_event
  ON marathon.support_cases(organization_id,event_id,status,opened_at DESC);
CREATE INDEX platform_audit_latest
  ON marathon.platform_audit_events(occurred_at DESC,id);

-- 8. Row-level security: database defense in depth, not authorization ---------
-- app_users is intentionally outside tenant RLS: lookup is strictly through
-- the protected staff-auth service. The platform-admin service has separate
-- credentials. Never expose these DB credentials to a browser or organizer.

ALTER TABLE marathon.organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.organizations FORCE ROW LEVEL SECURITY;
CREATE POLICY organization_isolation ON marathon.organizations
  USING (id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);

DO $tenant_policies$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'organization_memberships','events','event_staff_assignments',
    'merchant_accounts','event_payment_settings','registration_import_batches',
    'registrations','participant_auth_challenges','participant_sessions',
    'participant_consent_events','event_ai_configs','face_enrollments','face_search_requests',
    'photo_upload_batches','photo_upload_sessions','photos','photo_variants','photo_processing_jobs',
    'detected_faces','detected_bibs','photo_registration_matches','photo_match_reviews',
    'photo_products','orders','order_items','payment_attempts',
    'payment_webhook_events','refunds','download_entitlements','download_events',
    'event_fee_contracts','photo_usage_events','platform_invoices',
    'support_cases','audit_events'
  ] LOOP
    EXECUTE format('ALTER TABLE marathon.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE marathon.%I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON marathon.%I USING '
      || '(organization_id = NULLIF(current_setting(''marathon.organization_id'', true), '''')::uuid) '
      || 'WITH CHECK (organization_id = NULLIF(current_setting(''marathon.organization_id'', true), '''')::uuid)',
      t
    );
  END LOOP;
END;
$tenant_policies$;

-- Public event discovery is an explicit exception to tenant-context denial.
-- It applies *only* to a narrowly granted read-only database role and only
-- to published event columns, not to runner rosters/photos/transactions.
CREATE POLICY public_published_events
  ON marathon.events FOR SELECT TO marathon_public_role
  USING (status = 'published');

ALTER TABLE marathon.platform_audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.platform_audit_events FORCE ROW LEVEL SECURITY;
CREATE POLICY restricted_platform_audit
  ON marathon.platform_audit_events FOR ALL TO marathon_platform_auditor
  USING (true) WITH CHECK (true);

-- Explicit group-role permissions. Login roles are provisioned separately;
-- no tenant role owns tables, has BYPASSRLS or receives DELETE privileges.
REVOKE ALL ON SCHEMA marathon FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA marathon FROM PUBLIC;
GRANT USAGE ON SCHEMA marathon TO marathon_app_role,marathon_worker_role,
  marathon_public_role,marathon_identity_role,marathon_platform_auditor;

GRANT SELECT ON ALL TABLES IN SCHEMA marathon TO marathon_app_role;
REVOKE SELECT ON marathon.app_users,marathon.platform_audit_events
  FROM marathon_app_role;
GRANT INSERT,UPDATE ON ALL TABLES IN SCHEMA marathon TO marathon_app_role;
REVOKE INSERT,UPDATE ON marathon.app_users,marathon.platform_audit_events,
  marathon.photo_match_reviews,marathon.download_events,
  marathon.photo_usage_events,marathon.audit_events,
  marathon.participant_consent_events,marathon.payment_webhook_events
  FROM marathon_app_role;
GRANT INSERT ON marathon.photo_match_reviews,marathon.download_events,
  marathon.photo_usage_events,marathon.audit_events,
  marathon.participant_consent_events,marathon.payment_webhook_events
  TO marathon_app_role;

GRANT SELECT ON marathon.events,marathon.registrations,marathon.photos,
  marathon.photo_variants,marathon.photo_processing_jobs,marathon.detected_bibs,
  marathon.detected_faces,marathon.face_enrollments,marathon.event_ai_configs,
  marathon.participant_consent_events,marathon.photo_registration_matches,
  marathon.photo_match_reviews,marathon.photo_usage_events,marathon.photo_upload_batches,
  marathon.organization_memberships TO marathon_worker_role;
GRANT SELECT,INSERT,UPDATE ON marathon.photo_processing_jobs,marathon.photo_variants,
  marathon.detected_faces,marathon.detected_bibs,marathon.photo_registration_matches,
  marathon.photos TO marathon_worker_role;
GRANT INSERT ON marathon.photo_usage_events TO marathon_worker_role;
GRANT INSERT ON marathon.photo_match_reviews TO marathon_worker_role;

GRANT SELECT (id,organization_id,slug,name,starts_at,timezone_name,
  location_label,gallery_mode,status,published_at)
  ON marathon.events TO marathon_public_role;
GRANT SELECT,INSERT,UPDATE ON marathon.app_users TO marathon_identity_role;
GRANT SELECT ON marathon.platform_audit_events TO marathon_platform_auditor;
GRANT INSERT ON marathon.platform_audit_events TO marathon_platform_auditor;

-- An unexpected pre-existing role with the same name must never bypass RLS.
DO $role_safety$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname IN
    ('marathon_app_role','marathon_worker_role','marathon_public_role',
     'marathon_identity_role','marathon_platform_auditor')
    AND (rolsuper OR rolbypassrls OR rolcanlogin)
  ) THEN RAISE EXCEPTION 'unsafe marathon database role attributes'; END IF;
END;
$role_safety$;

COMMIT;
