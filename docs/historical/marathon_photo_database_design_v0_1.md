# Marathon Photo SaaS — PostgreSQL Database Design v0.1

**Status:** Draft implementation design derived from approved SRS v1.0  
**Prepared:** 15 November 2026  
**First planned event:** Karachi Marathon 2027  
**Pilot design volume:** 10,000 registrations and approximately 50,000 photographs  
**Target:** Amazon RDS for PostgreSQL; SQL file `marathon_photo_schema_v0_1.sql`

## 1. Design decisions

1. **PostgreSQL is the source of truth** for organizations, registrations, photo metadata, AI evidence, participant identity, payments, access rights and organizer charges. Large image bytes live in private S3 objects, not PostgreSQL.
2. **Multi-tenancy is explicit.** Every organizer-owned table carries `organization_id`. Every event-specific table carries both `organization_id` and `event_id`. Composite foreign keys make mixing tenant/event references fail at the database boundary.
3. **The organizer and photographer share one portal.** Organization membership and event assignments determine permissions; photographers do not obtain payment or registration-roster management permissions merely by being assigned to an event.
4. **A bib number is not a password.** The participant must supply their event bib plus the email on the authoritative roster, then consume a short-lived email Magic Link. Access stays bound to the verified registration.
5. **Facial matches are secondary evidence.** A random selfie never creates a trusted registration binding. Face enrollment requires separately reviewed consent, an identity-binding method and an active enrollment. Until that workflow is approved, only verified bib-associated search is released.
6. **Only approved matches are shown.** AI candidate scores and underlying face/bib detections are saved for repeatable evaluation and manual review. A low-confidence candidate is not automatically exposed to a participant.
7. **Original images are private.** `photos` stores an S3 object key for each original, while `photo_variants` stores genuinely downscaled, permanently watermarked previews. No original object key is delivered to an unpaid browser.
8. **Payment events grant rights, not browser redirects.** An authenticated provider webhook marks the payment as confirmed, and the backend creates `download_entitlements`. Only an authorized download request receives a short-lived CloudFront/S3 delivery URL.
9. **The organizer is merchant of record** for runner photograph sales. The platform bills its separate fixed event fee and photo-overage fee.
10. **Currency amounts use integer minor units.** For example, PKR 1,250.00 is represented as `125000`. Orders keep immutable price snapshots.

## 2. Logical ERD — organizers and participant identity

```mermaid
erDiagram
  ORGANIZATIONS ||--o{ ORGANIZATION_MEMBERSHIPS : has
  APP_USERS ||--o{ ORGANIZATION_MEMBERSHIPS : joins
  ORGANIZATIONS ||--o{ EVENTS : hosts
  EVENTS ||--o{ EVENT_STAFF_ASSIGNMENTS : assigns
  ORGANIZATION_MEMBERSHIPS ||--o{ EVENT_STAFF_ASSIGNMENTS : works_at
  EVENTS ||--o{ REGISTRATION_IMPORT_BATCHES : imports
  EVENTS ||--o{ REGISTRATIONS : registers
  REGISTRATIONS ||--o{ PARTICIPANT_AUTH_CHALLENGES : verifies
  REGISTRATIONS ||--o{ PARTICIPANT_SESSIONS : authenticates
  REGISTRATIONS ||--o{ PARTICIPANT_CONSENT_EVENTS : records
  REGISTRATIONS ||--o{ FACE_ENROLLMENTS : opts_into
  PARTICIPANT_CONSENT_EVENTS ||--o{ FACE_ENROLLMENTS : authorizes
```

Critical relationships:

- `UNIQUE (organization_id, event_id, bib_number)` allows bib `0001` in separate events while blocking duplicate bibs in one event.
- Emails can be shared by multiple registrations (e.g. family registrations), so **email alone is not a unique participant identifier**.
- A Magic Link challenge cannot be addressed to any email except the email stored on that exact registration (four-column foreign key).
- The face-enrollment consent reference is constrained to the **same registration**, not merely the same event.
- `event_staff_assignments` references an event and membership within the **same organization**.

## 3. Logical ERD — image ingestion and matching

```mermaid
erDiagram
  EVENTS ||--o{ PHOTO_UPLOAD_BATCHES : receives
  PHOTO_UPLOAD_BATCHES ||--o{ PHOTOS : contains
  PHOTOS ||--o{ PHOTO_VARIANTS : derives
  PHOTOS ||--o{ PHOTO_PROCESSING_JOBS : processes
  PHOTOS ||--o{ DETECTED_FACES : detects
  PHOTOS ||--o{ DETECTED_BIBS : detects
  PHOTOS ||--o{ PHOTO_REGISTRATION_MATCHES : associates
  REGISTRATIONS ||--o{ PHOTO_REGISTRATION_MATCHES : appears_in
  DETECTED_FACES ||--o{ PHOTO_REGISTRATION_MATCHES : supports
  DETECTED_BIBS ||--o{ PHOTO_REGISTRATION_MATCHES : supports
  EVENTS ||--|| EVENT_AI_CONFIGS : configures
```

The primary retrieval query is conceptually:

```sql
SELECT DISTINCT p.id, v.private_object_key AS preview_key, p.captured_at
FROM marathon.photo_registration_matches m
JOIN marathon.photos p
  ON (p.organization_id, p.event_id, p.id) =
     (m.organization_id, m.event_id, m.photo_id)
JOIN marathon.photo_variants v
  ON (v.organization_id, v.event_id, v.photo_id) =
     (p.organization_id, p.event_id, p.id)
WHERE m.organization_id = :organization_id
  AND m.event_id = :event_id
  AND m.registration_id = :verified_registration_id
  AND m.decision = 'approved'
  AND p.publication_status = 'published'
  AND v.variant_kind = 'watermarked_preview';
```

`:verified_registration_id` **must come from the validated server session**, never from a caller-controlled request parameter. A manual claim may add an approved match only after review.

## 4. Logical ERD — payments, entitlements and organizer fees

```mermaid
erDiagram
  ORGANIZATIONS ||--o{ MERCHANT_ACCOUNTS : owns
  EVENTS ||--|| EVENT_PAYMENT_SETTINGS : uses
  MERCHANT_ACCOUNTS ||--o{ EVENT_PAYMENT_SETTINGS : connects
  EVENTS ||--o{ PHOTO_PRODUCTS : prices
  REGISTRATIONS ||--o{ ORDERS : places
  ORDERS ||--o{ ORDER_ITEMS : includes
  PHOTO_PRODUCTS ||--o{ ORDER_ITEMS : snapshots
  ORDERS ||--o{ PAYMENT_ATTEMPTS : attempts
  PAYMENT_ATTEMPTS ||--o{ PAYMENT_WEBHOOK_EVENTS : confirms
  ORDERS ||--o{ REFUNDS : adjusts
  ORDER_ITEMS ||--o{ DOWNLOAD_ENTITLEMENTS : grants
  REGISTRATIONS ||--o{ DOWNLOAD_ENTITLEMENTS : receives
  DOWNLOAD_ENTITLEMENTS ||--o{ DOWNLOAD_EVENTS : authorizes
  EVENTS ||--|| EVENT_FEE_CONTRACTS : bills
  EVENTS ||--o{ PHOTO_USAGE_EVENTS : counts
  EVENT_FEE_CONTRACTS ||--o{ PLATFORM_INVOICES : invoiced_as
```

An entitlement has one of two scopes:

| Access kind | Photo reference | Meaning |
|---|---|---|
| `photo` | Required | A paid or complimentary right to one particular photograph. |
| `event_all` | Absent | A paid or complimentary right to all **approved, published** photos associated with this verified registration, including later additions if allowed by the commercial cutoff rule. |

Every download still verifies the requested photograph belongs to the registration's approved result set. Purchasing a package does not authorize photographs of unrelated participants.

## 5. Physical table inventory

| Domain | Tables |
|---|---|
| Organizations/staff | `organizations`, `app_users`, `organization_memberships`, `events`, `event_staff_assignments` |
| Merchant configuration | `merchant_accounts`, `event_payment_settings` |
| Registrations/auth | `registration_import_batches`, `registrations`, `participant_auth_challenges`, `participant_sessions` |
| Biometrics/consent | `participant_consent_events`, `event_ai_configs`, `face_enrollments` |
| Photos and AI | `photo_upload_batches`, `photos`, `photo_variants`, `photo_processing_jobs`, `detected_faces`, `detected_bibs`, `photo_registration_matches` |
| Participant commerce | `photo_products`, `orders`, `order_items`, `payment_attempts`, `payment_webhook_events`, `refunds`, `download_entitlements`, `download_events` |
| Platform revenue/operations | `event_fee_contracts`, `photo_usage_events`, `platform_invoices`, `support_cases`, `audit_events` |

## 6. Non-negotiable authorization rules

| Boundary | Enforcement |
|---|---|
| Organization A must not read Organization B records | Trusted backend authorization, `organization_id` query predicates, PostgreSQL RLS, integration tests. |
| A photo may not refer to another event's registration | Composite `(organization_id, event_id, …)` foreign keys. |
| A face or bib detection may not be attached to a different photo | Composite foreign keys including `photo_id`. |
| A user's enrollment consent may not belong to another runner | Composite foreign key including `registration_id`. |
| An order item or entitlement may not be reassigned to another buyer | Composite foreign keys including `registration_id`. |
| Magic Links must be single-use and short-lived | Only token hashes stored; `expires_at`, `consumed_at`, retries and atomic consumption checked in backend. |
| A participant sees only their photos | Verified event/registration session, approved match, published photo, and entitlement where appropriate. |
| A staff member sees only permitted event data | Verify active organization membership, event assignment and role on every API operation. RLS alone cannot enforce role permissions. |
| Paid originals must remain unavailable until settlement | Only signature-verified, amount-verified, idempotent payment events create access grants in a transaction. |
| Original image cannot be requested by guessing an S3 key | S3 private ACL/bucket policy, server-issued short-lived signed delivery, entitlement check, separate preview objects. |

### RLS context in a pooled application connection

The sample below **only runs after the API has authenticated and authorized the organization**:

```sql
BEGIN;
SELECT set_config('marathon.organization_id', :validated_organization_uuid, true);
SELECT id, name FROM marathon.events
WHERE organization_id = :validated_organization_uuid;
COMMIT;
```

`true` makes the configuration transaction-local. A missing tenant context denies tenant-scoped rows. Use distinct least-privileged application and migration credentials. The application DB role must not own the tables or have `BYPASSRLS`. **RLS is defense in depth**, since a trusted backend connection can set a custom PostgreSQL configuration parameter; the backend still must validate the requested organization before setting it.

## 7. Idempotency, lifecycle and operational rules

- Deduplicate accepted original images by SHA-256 **within an event**; preserve an original per accepted unique photo and its distinct low-resolution variants.
- `photo_processing_jobs` has a uniqueness constraint per photo, task type and processing version. Worker retries must be safe after SQS redelivery; dead letters enter an organizer-visible review queue.
- `photo_registration_matches` keeps one candidate per `(photo, registration, source)` and an independent approval decision. AI threshold changes are versioned operationally, not retroactively trusted.
- `payment_webhook_events` has a unique provider event reference. A repeated valid webhook must not create duplicate payments or entitlements.
- A payment and its entitlements should be committed in one PostgreSQL transaction after signature, amount, currency, merchant and order ownership checks.
- Refund success should revoke applicable entitlements according to a documented policy; avoid deleting financial history.
- Count event usage through unique `accepted_original` and optional `reversed_original` records. Compute **net accepted unique photo count** and apply the contracted overage rate. Never charge for duplicate delivery notifications.
- Explicit retention/deletion jobs must remove S3 originals, preview derivatives, Rekognition face data and temporary enrollment selfies under the chosen policy. Financial audit records may require separate retention rules.
- Separate payment state (`pending`, `paid`, `refunded`), photo state (`hidden`, `review`, `published`) and processing state (`pending`, `running`, `completed`, `failed`).

## 8. What is deliberately not enforced by this DDL alone

1. Verification that an uploaded enrollment consent is actually for facial search, remains active, and satisfies a guardian/identity review. This requires an approved workflow and transactional service checks.
2. Validation that a face/bib candidate is genuinely associated with a registration, thresholded correctly, and has not been rejected by an operator. The matcher and review logic own this decision.
3. Currency equality and exact sums between product, order, order items, payment and provider receipt. The checkout service must validate these atomically.
4. Guarantee that a created entitlement comes from a fully confirmed, valid paid order or authorized complimentary approval. Restrict grants to the payment/entitlement service.
5. Guarantee that an `event_all` download is for a photo that actually matches the participant, and that a `photo` grant targets the same photo as the download. The signed URL issuing endpoint must recheck these facts.
6. Whether future photos are included in an all-photo package and how long downloads remain available. Requires commercial policy approval.
7. Authorization of staff actions at the organization/event/role level. PostgreSQL RLS only isolates tenant rows; application permissions remain mandatory.

## 9. Test plan before writing the API

| Test | Expected result |
|---|---|
| Create two organizers and one event each with bib `0001`. | Both valid; duplicate bib in one event rejected. |
| Assign Organization B membership to Organization A event. | Composite FK rejects it. |
| Associate a photo from Event A with a registration from Event B. | Composite FK rejects it. |
| Associate face detection from Photo A to match row for Photo B. | Composite FK rejects it. |
| Bind a face enrollment to another runner's consent event. | Composite FK rejects it. |
| Attach another participant's order item to an entitlement. | Composite FK rejects it. |
| Use application DB role without transaction-local tenant context. | Tenant queries return no rows. |
| Set Organization A context and query Organization B. | Organization B rows invisible/updates refused. |
| Replay the same payment provider event. | Unique constraint/idempotent worker prevents second grant. |
| Queue an already accepted photo and replay SQS delivery. | No duplicate original or usage charge. |
| Request original before paying or using mismatched registration session. | HTTP 403 and no signed original URL. |
| Request after payment with approved match. | HD download works and is audited. |

**Validation note:** This file defines the intended test cases; a running PostgreSQL instance and application services are required to execute them. No production deployment or live tenant data has been touched.

## 10. Open decisions before final migration

| ID | Decision | Blocks |
|---|---|---|
| DB-01 | Choose provider with direct organizer merchant settlement, refunds and signed webhooks. | Final payment integration. |
| DB-02 | Approve trusted identity binding, consent, minors/guardian policy and selfie retention. | Facial enrollment rollout. |
| DB-03 | Finalize tier prices, included unique photos and overage amounts. | Final organizer contract billing. |
| DB-04 | Define partial/full refund effect on per-photo and all-photo entitlements. | Refund worker and entitlement revocation. |
| DB-05 | Define purchase cutoff, how newly uploaded photos affect all-photo packages, and download expiry. | Product/entitlement policy. |
| DB-06 | Approve region, retention windows, legal processing terms and operational quotas. | Production deployment. |
| DB-07 | Decide whether a bib is unique across an event or only within a race category. **Current design enforces event-wide uniqueness.** | Roster import contract. |

## 11. Recommended implementation order

1. Review the seven DB decisions and approve this physical model.
2. Convert the SQL into versioned migrations and provision an isolated development PostgreSQL database.
3. Run the relationship, tenant-isolation and RLS tests above **before** implementing the public API.
4. Build organization/event/roster endpoints first, then ingestion/AI tables, then verified participant access.
5. Integrate the selected merchant payment provider and entitlement worker only after the webhook contract is confirmed.
6. Execute a synthetic 50,000-photo indexing rehearsal; measure database indexes and adjust with `EXPLAIN (ANALYZE, BUFFERS)` on representative queries.

## References

- PostgreSQL — [Row Security Policies](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)
- PostgreSQL — [Constraints](https://www.postgresql.org/docs/current/ddl-constraints.html)
- PostgreSQL — [System Administration Functions (`set_config`)](https://www.postgresql.org/docs/current/functions-admin.html)
