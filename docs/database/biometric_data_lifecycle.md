# Biometric data lifecycle — Marathon Photo SaaS v0.2

**Principal invariant:** consent to communications is **never** consent to face enrollment or face searching. Bib-number search requires normal participant verification, **not biometric consent**.

## Three different operations

| Operation | Purpose | Database representation | Permission gate |
|---|---|---|---|
| **1. Index event photographs** | Detect faces appearing in photographer-uploaded race images and optionally index provider references. | `photos` → `detected_faces`; event-level `event_ai_configs.face_indexing_enabled`, collection reference, retention. | Event-level lawful basis/configuration; photo-processing worker. **A participant's selfie enrollment grant is not required just to record event photo processing state.** |
| **2. Enroll a participant** | Bind a Rekognition face reference to one **verified registration**, via an approved image/identity proof. | `participant_consent_events` (`face_enrollment`, `granted`) → `face_enrollments` (`pending` → `active`). | Latest unexpired **face-enrollment** consent; same org/event/registration; provider face reference required for active state. |
| **3. Search using participant's face** | Compare a permitted participant selfie/query against event data. | `participant_consent_events` (`face_search`, `granted`) + live `participant_sessions` + active `face_enrollments` → `face_search_requests`. | Latest unexpired **face-search** grant, unrevoked live session, active enrollment, event search feature enabled. A new DB request is denied after withdrawal. |

Face indexing at the event level and participant matching/search have distinct legal/consent treatment. Whether a given jurisdiction allows bulk photo-face indexing requires a specific policy review; the schema alone is not that policy.

## P3-015 synthetic-only verification boundary

P3-015 uses artificial numbered slots bound to explicitly supplied test photos;
it reads no image bytes, embeddings, selfies or participant identity. Its separate
test worker requires a local disposable `marathon_photo_test_*` PostgreSQL 17
database and the existing restricted worker LOGIN. The normal Worker and Lambda
pipeline continue to dead-letter face indexing as `biometrics_disabled`, including
when a face processor is accidentally registered. No route, setting, IAM permission
or deployment configuration enables facial features.

Controlled fixtures use provider `synthetic_p3_015` and a logical reference derived
from both organization and event, prefixed `synthetic:p3-015:`. These are artificial
database references, never AWS resources. Conditional job scheduling validates the
accepted receipt/checksum, original receipt identity, acceptance ledger, exact
event configuration/reference, enabled indexing and collection deletion/retention
state in the acceptance transaction. It persists a publication intent before any
queue send. Search enablement is not an indexing gate. NULL retention retains the
existing v0.2 semantics; this task sets no retention period or production policy.

Synthetic observations contain only version/slot markers and deterministic IDs;
their retention field copies the existing event configuration. Retrieval is scoped
to organization, event, photo, version and canonical collection, with deletion and
expiry checks. It is observation retrieval, not participant face searching. The
indexer creates no registration associations, enrollments, searches, sessions,
review decisions, gallery publication or download rights. Separate regression
tests exercise existing candidate-only contribution/history and consent restrictions.

The 18 November 2026 synthetic-only decision excludes the `biometric_policy` gate
for this task only. Real indexing remains disabled and outside Phase 3. All live
lawful-basis, consent/identity-binding, retention/deletion and independent release
requirements remain outstanding; synthetic tests approve none of them.

## Consent event history

`participant_consent_events` stores:

- Immutable identity (`registration_id`, `event_id`, `organization_id`), `consent_kind`, `action` (granted/withdrawn), `policy_version`, `recorded_at`, optional `expires_at`, `retention_until`, and privacy-preserving proof/guardian references.
- `consent_version` is allocated under a **transaction-scoped advisory lock per runner**, so a withdrawal and fresh grant/search cannot race through an old latest-consent state. Enrollment/search checks use the same lock.
- Consent is an **event ledger**: withdrawal inserts a new row instead of deleting or editing prior grants. Historical grant rows are not authority after withdrawal.
- Selfie storage uses private S3 object keys only as needed, with deletion deadlines. **No raw facial embeddings or source selfie image bytes** are stored in PostgreSQL.

## Enrollment and search state changes

```mermaid
flowchart TD
  A["Verified registration and session"] --> B["Explicit enrollment consent"]
  B --> C["Enrollment pending"]
  C --> D["Enrollment active with provider face reference"]
  D --> E["Separate face-search consent"]
  E --> F["Authorize individual search request"]
  F --> G["Provider search and review"]
  B --> H["Consent withdrawn or expired"]
  E --> H
  H --> I["Reject pending search requests"]
  I --> J["Revoke enrollment and request provider deletion"]
  J --> K["Confirm deletion; remove query and source objects"]
```

The `face_search_requests` table stores the **requested** permission state and query S3-key deletion deadline, without embedding. Only insertions/updates to `authorized`, `processing`, `completed` pass current-grant checks. Withdrawal immediately marks `authorized`/`processing` requests `rejected`, and active enrollments with provider refs `deletion_pending`; source-image and provider deletion timestamps are recorded separately.

The database cannot stop external Rekognition calls already in flight. Workers must re-evaluate current grant **immediately before** each call and abort if revoked, expired or deleted; the provider call, result publication and consent state need a documented race-handling policy. Asynchronous deletion needs idempotent retries and provider-response reconciliation. Never mark provider deletion confirmed simply because a message was published to SQS.

## Storage and removal inventory

| Data | Storage | Retention/deletion fields or policy |
|---|---|---|
| Event photo face detection ID, bounding box and confidence | `detected_faces` | `retention_until`, `provider_deletion_requested_at`, `provider_deleted_at`; event `face_retention_until`. |
| Rekognition event collection identity | `event_ai_configs` | `face_collection_reference`, `collection_deletion_requested_at`, `collection_deleted_at`; indexing must be disabled before deleting collection. |
| Participant enrollment reference | `face_enrollments` | `revoked_at`, `provider_deletion_requested_at`, `provider_deleted_at`, `status`, `retention_until`. |
| Original identity-binding selfie | Private S3 (not DB binary) | Delete and record `source_image_deleted_at`. A dedicated source key is intentionally absent in v0.2; if operationally required, add an explicitly private reference with a reviewed retention contract. |
| Face-search query image | Private temporary S3 | `face_search_requests.query_object_key`, `query_object_delete_after`, `query_object_deleted_at`. |
| Consent evidence | Consent ledger, optional private proof key | `policy_version`, guardian reference, `retention_until`; audit/legal retention decision pending. |
| Match evidence and reviewer decisions | `photo_registration_matches`, `photo_match_reviews` | Retain sanitized historical explanations under a policy; withdraw removes participant's active face-match approvals by marking them rejected, not by destroying history. |

## Operational safeguards

1. Do not default-enable face indexing or face searching. `event_ai_configs` flags default `FALSE`.
2. Never infer enrollment/search consent from participant registration, a communications checkbox, face presence in a race photo or a bib lookup.
3. Before each search, authenticate the participant login session (email OTP from 7 December 2026) and verify enrollment, current consent version, feature state and retention deadline. Log a face search request **before** the provider call.
4. Do not expose candidates until match decision is `approved`; all galleries still require approved+published relationships. From 7 December 2026 a selfie match at or above the similarity threshold is approved automatically for the enrolled participant (owner decision); weaker matches are dropped.
5. On withdrawal, reject not-yet-executed searches, revoke enrollments, queue provider deletion, delete selfie/query S3 objects and record actual provider confirmation. Retrying deletion must be safe.
6. Expiry is time-driven: because an expired `expires_at` does **not** fire a database trigger, worker cleanup must discover expiration and apply revocation/deletion. Authorization checks already reject expired grants.
7. Separate legal retention of consent/audit history from retention of biometric identifiers; do not retain raw face images just to keep evidence of consent.

**Owner decisions, 7 December 2026 (nabilazahraa, `biometric_policy` and `retention_deletion` authority):** she decided the retention periods, that selfie search has no age limit, that strong face matches are shown without staff review and that the roster email is the identity binding; see `docs/exec-plans/p4-p6-fast-track.md`. She overrode the requirement below for the items her decisions do not settle (jurisdiction, face-indexing lawful basis, external deletion SLAs, provider-deletion proof, legal audit retention): they do not need to be decided before the pilot or before production launch.

**Unresolved:** jurisdiction, minimum age and guardian policy, face-indexing lawful basis, precise retention duration, external deletion SLAs, provider-deletion proof, selfie binding-review procedure, temporary S3 object expiry, and legal audit retention. These must be approved before live facial features are enabled. (Superseded by the owner decisions of 7 December 2026 above.)
