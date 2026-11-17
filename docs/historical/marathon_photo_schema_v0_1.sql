-- Marathon Photo SaaS | PostgreSQL schema v0.1 | 15 November 2026
-- Draft implementation of approved SRS v1.0. Review before production migration.
-- Target: PostgreSQL 16+ on Amazon RDS. No real participant data is included.
-- All amounts are integer minor currency units (for example, paisa for PKR).
-- Database connections serving tenant requests MUST set the validated tenant
-- context with set_config('marathon.organization_id', '<uuid>', true) inside
-- each transaction. A separate, non-login migration owner should own tables.

BEGIN;
CREATE SCHEMA IF NOT EXISTS marathon;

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
  UNIQUE (organization_id, slug)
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
  UNIQUE (provider, provider_merchant_reference)
);

CREATE TABLE marathon.event_payment_settings (
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  merchant_account_id UUID NOT NULL,
  currency CHAR(3) NOT NULL,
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
  bib_number TEXT NOT NULL CHECK (bib_number <> ''),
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
  token_hash BYTEA NOT NULL UNIQUE,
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
  session_token_hash BYTEA NOT NULL UNIQUE,
  expires_at TIMESTAMPTZ NOT NULL,
  revoked_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  CHECK (expires_at > created_at)
);

CREATE TABLE marathon.participant_consent_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  consent_kind TEXT NOT NULL CHECK (consent_kind IN ('face_search','communications')),
  action TEXT NOT NULL CHECK (action IN ('granted','withdrawn')),
  policy_version TEXT NOT NULL,
  verified_guardian_reference TEXT,
  proof_object_key TEXT,
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id)
);

CREATE TABLE marathon.event_ai_configs (
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  provider TEXT NOT NULL DEFAULT 'aws_rekognition',
  face_collection_reference TEXT,
  bib_model_version TEXT,
  face_model_version TEXT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, event_id),
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id)
);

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
    CHECK (status IN ('pending','active','revoked','failed')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  revoked_at TIMESTAMPTZ,
  UNIQUE (organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id, consent_event_id)
    REFERENCES marathon.participant_consent_events(organization_id, event_id, registration_id, id)
);

CREATE UNIQUE INDEX one_active_enrollment_per_runner
  ON marathon.face_enrollments(organization_id, event_id, registration_id)
  WHERE status = 'active';

CREATE UNIQUE INDEX one_active_registration_per_indexed_face
  ON marathon.face_enrollments(organization_id, event_id, provider_face_reference)
  WHERE status = 'active' AND provider_face_reference IS NOT NULL;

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
    REFERENCES marathon.photo_upload_batches(organization_id, event_id, id)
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
  last_error_code TEXT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, photo_id, job_kind, processing_version),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id)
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
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, photo_id, id),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id)
);

CREATE UNIQUE INDEX unique_indexed_face_reference
  ON marathon.detected_faces(organization_id, event_id, provider_face_reference)
  WHERE provider_face_reference IS NOT NULL;

CREATE TABLE marathon.detected_bibs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  photo_id UUID NOT NULL,
  raw_ocr_text TEXT NOT NULL,
  bib_candidate TEXT NOT NULL,
  bounding_box JSONB NOT NULL DEFAULT '{}'::jsonb,
  detection_confidence NUMERIC(5,2)
    CHECK (detection_confidence BETWEEN 0 AND 100),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, photo_id, id),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id)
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
  reviewed_by_membership_id UUID,
  reviewed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, photo_id, registration_id, source_kind),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, photo_id, detected_face_id)
    REFERENCES marathon.detected_faces(organization_id, event_id, photo_id, id),
  FOREIGN KEY (organization_id, event_id, photo_id, detected_bib_id)
    REFERENCES marathon.detected_bibs(organization_id, event_id, photo_id, id),
  FOREIGN KEY (organization_id, reviewed_by_membership_id)
    REFERENCES marathon.organization_memberships(organization_id, id),
  CHECK ((source_kind = 'face' AND detected_face_id IS NOT NULL)
      OR (source_kind = 'bib' AND detected_bib_id IS NOT NULL)
      OR (source_kind = 'manual'))
);

-- 5. Organizer-defined products, checkout, refunds, and purchased access -------

CREATE TABLE marathon.photo_products (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  product_kind TEXT NOT NULL CHECK (product_kind IN ('single_photo','all_event_photos')),
  currency CHAR(3) NOT NULL,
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
  merchant_account_id UUID,
  order_reference TEXT NOT NULL UNIQUE,
  currency CHAR(3) NOT NULL,
  total_minor BIGINT NOT NULL CHECK (total_minor >= 0),
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','paid','failed','cancelled','refunded','partially_refunded')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  paid_at TIMESTAMPTZ,
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id),
  FOREIGN KEY (organization_id, merchant_account_id)
    REFERENCES marathon.merchant_accounts(organization_id, id)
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
  currency CHAR(3) NOT NULL,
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
  currency CHAR(3) NOT NULL,
  status TEXT NOT NULL DEFAULT 'initiated'
    CHECK (status IN ('initiated','pending','succeeded','failed','cancelled')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, order_id)
    REFERENCES marathon.orders(organization_id, event_id, id),
  FOREIGN KEY (organization_id, merchant_account_id)
    REFERENCES marathon.merchant_accounts(organization_id, id)
);

CREATE UNIQUE INDEX payment_attempt_provider_idempotency
  ON marathon.payment_attempts(merchant_account_id, provider, provider_payment_reference)
  WHERE provider_payment_reference IS NOT NULL;

CREATE TABLE marathon.payment_webhook_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  payment_attempt_id UUID NOT NULL,
  provider TEXT NOT NULL,
  provider_event_reference TEXT NOT NULL,
  signature_verified BOOLEAN NOT NULL DEFAULT FALSE,
  processing_status TEXT NOT NULL DEFAULT 'received'
    CHECK (processing_status IN ('received','processed','rejected','failed')),
  received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  processed_at TIMESTAMPTZ,
  UNIQUE (provider, provider_event_reference),
  FOREIGN KEY (organization_id, event_id, payment_attempt_id)
    REFERENCES marathon.payment_attempts(organization_id, event_id, id)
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
  FOREIGN KEY (organization_id, event_id, payment_attempt_id)
    REFERENCES marathon.payment_attempts(organization_id, event_id, id)
);

CREATE TABLE marathon.download_entitlements (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  registration_id UUID NOT NULL,
  source_order_item_id UUID,
  access_kind TEXT NOT NULL CHECK (access_kind IN ('photo','event_all')),
  photo_id UUID,
  grant_reason TEXT NOT NULL CHECK (grant_reason IN ('purchase','free_event','manual')),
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
  CHECK ((access_kind = 'photo' AND photo_id IS NOT NULL)
      OR (access_kind = 'event_all' AND photo_id IS NULL)),
  CHECK ((grant_reason = 'purchase' AND source_order_item_id IS NOT NULL)
      OR (grant_reason <> 'purchase' AND source_order_item_id IS NULL)),
  CHECK (valid_until IS NULL OR valid_until > valid_from)
);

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
  currency CHAR(3) NOT NULL,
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
  currency CHAR(3) NOT NULL,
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

-- 7. Tenant indexes and query-path indexes ------------------------------------

CREATE INDEX registrations_by_verified_contact
  ON marathon.registrations(organization_id, event_id, email_normalized, bib_number);
CREATE INDEX auth_challenges_by_runner
  ON marathon.participant_auth_challenges(organization_id, event_id, registration_id, expires_at DESC);
CREATE INDEX participant_sessions_by_runner
  ON marathon.participant_sessions(organization_id, event_id, registration_id, expires_at DESC);
CREATE INDEX published_photos_by_event
  ON marathon.photos(organization_id, event_id, published_at DESC)
  WHERE publication_status = 'published';
CREATE INDEX photo_matches_by_participant
  ON marathon.photo_registration_matches(organization_id, event_id, registration_id, photo_id)
  WHERE decision = 'approved';
CREATE INDEX photo_matches_needing_review
  ON marathon.photo_registration_matches(organization_id, event_id, created_at)
  WHERE decision = 'candidate';
CREATE INDEX detected_bib_lookup
  ON marathon.detected_bibs(organization_id, event_id, bib_candidate);
CREATE INDEX photo_processing_queue
  ON marathon.photo_processing_jobs(organization_id, event_id, status, updated_at)
  WHERE status IN ('queued','failed');
CREATE INDEX orders_by_runner
  ON marathon.orders(organization_id, event_id, registration_id, created_at DESC);
CREATE INDEX entitlements_by_runner
  ON marathon.download_entitlements(organization_id, event_id, registration_id, access_kind)
  WHERE revoked_at IS NULL;
CREATE INDEX photo_usage_by_event
  ON marathon.photo_usage_events(organization_id, event_id, recorded_at DESC);
CREATE INDEX audit_by_event
  ON marathon.audit_events(organization_id, event_id, occurred_at DESC);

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
    'participant_consent_events','event_ai_configs','face_enrollments',
    'photo_upload_batches','photos','photo_variants','photo_processing_jobs',
    'detected_faces','detected_bibs','photo_registration_matches',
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

COMMIT;
