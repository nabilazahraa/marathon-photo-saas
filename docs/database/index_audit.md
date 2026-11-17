# Marathon Photo SaaS — index audit v0.2

**Volume:** initial 10k accepted photos/event, design target 50k; no partitioning or materialized index structures needed at this stage. PostgreSQL B-tree indexes and selective partial indexes are adequate for expected filtered queries. Each FK is checked but **PostgreSQL does not automatically index the child FK columns**, hence selective secondary indexes.

## Core access-path indexes retained from v0.1

| Index / leading keys | Query supported |
|---|---|
| `registrations` unique `(organization_id,event_id,bib_number)` | Exact event+bib lookup, independent of race category. |
| `registrations_by_verified_contact` `(org,event,email_normalized,bib_number)` | Login roster verification with email and bib. |
| `auth_challenges_by_runner` `(org,event,registration,expires_at DESC)` | Latest challenge / expiration check. |
| `participant_sessions_by_runner` `(org,event,registration,expires_at DESC)` | Live participant session checks. |
| `published_photos_by_event` partial `(org,event,published_at DESC,id DESC)` | Paginate published event photo feed by timestamp and UUID tie-breaker. |
| `photo_matches_by_participant` partial `(org,event,registration,photo)` where `approved` | Resolve verified participant's photo gallery. |
| `photo_matches_needing_review` partial `(org,event,created_at)` where `candidate` | Manual-review queue per event. |
| `detected_bib_lookup` `(org,event,bib_candidate)` | Candidate matching from raw detected bibs. |
| `corrected_bib_lookup` partial `(org,event,corrected_bib_number)` | Human-corrected bib retrieval while preserving raw OCR evidence. |
| `photo_processing_queue` partial `(org,event,status,updated_at)` | Organizer status/queue dashboard. |
| `orders_by_runner` `(org,event,registration,created_at DESC,id)` | Participant's purchase history. |
| `entitlements_by_runner` partial `(org,event,registration,access_kind)` | Lookup of unrevoked rights. |
| `photo_usage_by_event` `(org,event,recorded_at DESC)` | Billing count/adjustment trail. |
| `audit_by_event` `(org,event,occurred_at DESC)` | Tenant/event audit list. |

Original identity/product/provider unique indexes remain: active enrollments, one active event product price, event SHA-256/original-key uniqueness, payment provider references, and the same-event match unique key.

## New v0.2 indexes

| Index | Why added |
|---|---|
| `staff_by_event` | Filter staff assignments by event and active/revoked status. |
| `imports_by_event` | Recent registration imports. |
| `upload_sessions_by_batch`, `upload_sessions_expiry` | Complete or sweep uncommitted uploads; expiry index is partial on open sessions. |
| `processing_jobs_due` | Global due-job discovery by next attempt time. |
| `processing_jobs_expired_leases` | Recover dead worker leases without scanning every completed job. |
| `consent_history_by_runner` | Fetch latest purpose-specific consent version efficiently. |
| `face_search_audit_by_runner` | Enumerate previous facial searches and deletions for one participant. |
| `pending_biometric_deletions` | Discover pending provider deletion confirmations. |
| `match_reviews_by_match` | Immutable decision history. |
| `refunds_by_payment` | Locked aggregate refund reservation/reconciliation. |
| `downloads_by_runner` | Participant access/audit history with keyset pagination. |
| `support_cases_by_event` | Organizer support queue. |
| `platform_audit_latest` | Privileged platform audit list. |
| `one_successful_capture_per_order` | Prevent a second successful full capture, even with distinct provider references. |
| `one_purchase_entitlement_per_item` | Prevent double entitlement minting from one purchased line. |
| `unique_event_face_collection` | Prevent a Rekognition collection from being assigned to two events/tenants. |

## Pagination and query design

Prefer keyset pagination over large OFFSET values:

```sql
-- Event gallery (published_at and id are a stable cursor pair)
SELECT id, published_at FROM marathon.photos
WHERE organization_id = :org AND event_id = :event
  AND publication_status = 'published'
  AND (published_at, id) < (:cursor_time, :cursor_id)
ORDER BY published_at DESC, id DESC LIMIT 100;
```

The composite index now matches the descending timestamp/UUID cursor. Favor the actual observed query shape rather than speculative duplicate indexes.

```sql
-- Approved participant photo IDs, then join photos/variants through event keys
SELECT photo_id FROM marathon.photo_registration_matches
WHERE organization_id = :org AND event_id = :event
  AND registration_id = :runner AND decision = 'approved'
ORDER BY photo_id LIMIT 100;
```

The processing worker should claim due jobs with an atomic transaction (typically `FOR UPDATE SKIP LOCKED`) and update its `lease_expires_at`, `attempt_count`, `status`; do not rely on the index to prevent duplicate external side effects.

## Foreign-key index assessment

- Primary composite FKs anchored on `(org,event,id)` in the parent remain backed by unique constraints.
- Child `photos` rows use event/sha/object-key uniqueness; photo-specific evidence and review child tables have `(org,event,photo,id)` or `(org,event,match)` patterns. Check actual FK delete/update workloads before adding additional broad child-FK indexes, especially because production should use controlled retention not cascading DELETE.
- Composite `(org,event,order,payment)` FK is enforced and refund aggregation has a dedicated index. Payments by provider have a unique reference index; webhook event idempotency has a global `(merchant,provider,event_reference)` uniqueness key.
- For participant face-search authorizations, a purpose-scoped consent version index is more useful than a global unfiltered `recorded_at` index.

## Avoid premature complexity

Do **not** create partitions for only 50k photos/event; they complicate cross-table FKs and uniqueness. Do not index every low-cardinality status column alone. No vector index is needed because raw embeddings are not stored. Use aggregated, time-limited audit/worker dashboards where practical.

## Benchmark plan (future, not performed here)

Generate synthetic events with 10k and 50k photos, realistic distributions of matches, jobs, variants and order rows. Then inspect `EXPLAIN (ANALYZE, BUFFERS)` for bib lookup, approved gallery, published feed, due-job claim, refunds per payment and entitlement validation. Check index hit rate, write cost and sequential scans before adding/removing indexes. **No real PostgreSQL query plans are available in this workspace.**
