# Marathon Photo SaaS — schema relationships v0.2

The physical model contains **38 tables**: the original 34 plus four additions. `organization_id` is the hard tenant boundary; `event_id` scopes races and galleries. UUID primary keys remain globally unique in normal operation, but **composite FKs**, not UUID improbability, enforce ownership.

## 1. Organizations and staff (5 tables)

| Table | Parent / role |
|---|---|
| `organizations` | Tenant root, one-to-many events and memberships. |
| `app_users` | Globally unique staff account / Cognito subject, outside tenant scope. |
| `organization_memberships` | A staff user belongs to an organization with org-wide role and status; unique `(organization_id,user_id)`. |
| `events` | Owned by one organization; unique `(organization_id,slug)`. |
| `event_staff_assignments` | Joins **same-organization** event and membership, with event-specific role/status. |

## 2. Registration, participant login, and consent (8 tables)

| Table | Parent / role |
|---|---|
| `registration_import_batches` | Event-scoped roster import; uploader must be membership of same organization. |
| `registrations` | Authoritative participant-in-event roster; event-wide bib unique; optional import batch is same event. |
| `participant_auth_challenges` | A registration-specific magic-link token hash; four-part FK ensures email is current roster email. |
| `participant_sessions` | Verified registration's live/revoked session hash, not staff Cognito session. |
| `participant_consent_events` | Versioned action history per registration and consent purpose. |
| `event_ai_configs` | One event-level AI configuration and Rekognition collection lifecycle. |
| `face_enrollments` | One participant's consent-bound provider-face identity; same registration FK to consent event. |
| `face_search_requests` | One permitted/denied face query, bound to same registration's session, enrollment and face-search consent. |

## 3. Photo ingestion and matching (9 tables)

| Table | Parent / role |
|---|---|
| `photo_upload_batches` | Event-scoped photographer upload batch; uploader membership checked. |
| `photo_upload_sessions` | Multipart/incomplete S3 attempts, same event/batch, unique event object key. |
| `photos` | Accepted original image metadata per upload batch; unique event SHA-256 hash and original key. |
| `photo_variants` | Up to one row per photo and kind (thumbnail/watermarked preview); versioned watermark. |
| `photo_processing_jobs` | A row per original photo × job kind × processing version, with lease/retry lifecycle. |
| `detected_faces` | Face detection evidence for **exactly one** photo; provider deletion lifecycle. |
| `detected_bibs` | OCR evidence for exactly one photo; raw immutable, correction fields separate. |
| `photo_registration_matches` | Joins **same-event** photo and registration; face/bib/manual evidence variants mutually exclusive. |
| `photo_match_reviews` | Audit history for a particular event/organization's match, actor linked to same organization. |

## 4. Organizer commerce (9 tables)

| Table | Parent / role |
|---|---|
| `merchant_accounts` | Merchant-of-record config owned by organization and payment provider. |
| `event_payment_settings` | A given event chooses one verified merchant and one transaction currency. |
| `photo_products` | Per-event price for `single_photo` or `all_event_photos`; one active price per kind. |
| `orders` | One participant's checkout, event and exact same-organization merchant. |
| `order_items` | One purchased product snapshot; same participant/order/event; optional exact photo for single-photo product. |
| `payment_attempts` | Payment tied to `(org,event,order,merchant)` and matching provider; cannot target unrelated merchant/order. |
| `payment_webhook_events` | Idempotent provider event for a given same-event payment, merchant and provider. |
| `refunds` | `(org,event,order,payment)` composite FK; cumulative reserved refunds cannot exceed captured amount. |
| `download_entitlements` | Participant-specific right; optional purchase provenance points to **same participant's order item**. |

## 5. Downloads, platform fees and operations (7 tables)

| Table | Parent / role |
|---|---|
| `download_events` | One issued short-lived delivery URL, tied to same participant/photo/event/entitlement; database checks current entitlement and approved published match. |
| `event_fee_contracts` | One contracted event fee and included-photo count per event. |
| `photo_usage_events` | Append-only accepted/reversed original accounting, same event/photo. |
| `platform_invoices` | Invoice for same-event fee contract, distinct from runner photo sales. |
| `support_cases` | Event-scoped support case optionally linked to exact same-event registration. |
| `audit_events` | Tenant-scoped business audit trail, optionally event-scoped. |
| `platform_audit_events` | Dedicated platform-scope audit trail, independent of tenant impersonation. |

## Relationship diagram: entitlement and payment proof

```mermaid
erDiagram
  REGISTRATIONS ||--o{ ORDERS : places
  ORDERS ||--o{ ORDER_ITEMS : contains
  PHOTO_PRODUCTS ||--o{ ORDER_ITEMS : priced_as
  ORDERS ||--o{ PAYMENT_ATTEMPTS : charged_by
  PAYMENT_ATTEMPTS ||--o{ REFUNDS : refunded_by
  ORDER_ITEMS ||--o| DOWNLOAD_ENTITLEMENTS : grants
  DOWNLOAD_ENTITLEMENTS ||--o{ DOWNLOAD_EVENTS : authorizes
```

## Relationship diagram: evidence and human review

```mermaid
erDiagram
  PHOTOS ||--o{ DETECTED_BIBS : OCR
  PHOTOS ||--o{ DETECTED_FACES : detects
  PHOTOS ||--o{ PHOTO_REGISTRATION_MATCHES : matches
  REGISTRATIONS ||--o{ PHOTO_REGISTRATION_MATCHES : identified_in
  PHOTO_REGISTRATION_MATCHES ||--o{ PHOTO_MATCH_REVIEWS : reviewed_as
  FACE_ENROLLMENTS ||--o{ PHOTO_REGISTRATION_MATCHES : face_evidence
```

## Query-path examples

- Participant lookup: `(organization_id,event_id,bib_number)` unique; verify exact email, then consume a challenge and use a registration-bound session.
- Gallery lookup: select approved matches by `(organization_id,event_id,registration_id)` and published photos; return only watermarked variants.
- Checkout: insert order and lines, then initiate payment; trigger checks immutable line total, provider, currency and merchant.
- Download: insert one audit `download_event` only after a valid live entitlement plus an approved match to the specific published photo.
- Photo processing: claim due jobs by `next_attempt_at`, renew lease, update evidence and complete with one processing version; SQS redelivery cannot insert duplicate job identity.

**Attention:** a valid FK validates identity, not subjective truth. A reviewer may assign a wrong participant to a photo; review UI, role permissions and evidence thresholds remain necessary. No extra vector database is needed to store photo-to-registration relationships.
