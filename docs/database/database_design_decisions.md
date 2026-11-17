# Marathon Photo SaaS — database design decisions (v0.2)

**Engine:** PostgreSQL 16+ · **Persistence:** one PostgreSQL database, `marathon` schema · **Application:** future FastAPI + SQLAlchemy 2.x · **Images:** private S3 objects (only keys and metadata in PostgreSQL) · **Target:** 10k–50k accepted images/event.

## Preserved decisions

1. Organizations own events; memberships are global-user-to-organization; optional event staff assignments refine a member's permissions.
2. Every tenant child row carries `organization_id`, every event child carries `event_id`, and composite foreign keys enforce identical organization/event/runner/photo boundaries.
3. Bibs are **unique across the whole event**, regardless of race category. `0001` remains text, not integer. Another event can reuse `0001`.
4. Participant identity means a verified roster registration, challenged via its email; an email may belong to several participants. Never treat a bib or face match as authentication.
5. Originals are private S3 objects; variants are watermarked previews. Duplicate accepted originals are blocked by `(organization_id,event_id,original_sha256)`.
6. Payment confirmation, not browser success callbacks, grants download access. Organizers remain merchant of record; platform contracts/invoices are distinct.
7. Use 64-bit **integer minor units**, upper-case 3-letter currency, immutable line snapshots; this design assumes no arithmetic conversion across currencies in a single order.

## Four justified new tables

| Table | Why a separate entity is necessary |
|---|---|
| `photo_upload_sessions` | Track abandoned/multipart upload attempts before validated photos exist. |
| `face_search_requests` | Record and authorize each discrete face search against an active consent version, active enrollment and verified participant session. |
| `photo_match_reviews` | Preserve prior AI/manual approval decisions and reviewer history without overwriting a single mutable status. |
| `platform_audit_events` | Record platform-scope actions without falsely assigning them to a tenant. |

## Integrity strategy

| Enforced directly in PostgreSQL | Deliberately requires authorized transactional service logic |
|---|---|
| UUID keys; same-tenant/event relationships; event bib uniqueness; hash size; nonnegative price and size; status enums; one active product price per kind; one purchase entitlement per order item. | Staff permission matrix (owner vs billing vs event photographer), email delivery, challenge token comparison/atomic consumption, guardian verification and consent UI. |
| Latest consent version for enrollment/search, negative consent check, active search/session/AI configuration, event/runner/photo evidence consistency. | Biometric lawful-basis and age/guardian policy, provider face search execution and immediate final consent recheck, external biometric deletion API. |
| Order-line snapshots vs current active price, payment total/currency/merchant consistency, terminal payment states, paid-order capture, refund-to-capture aggregate cap. | Webhook cryptographic signature validation before setting `signature_verified`, provider transaction reconciliation, customer-visible settlement timeline. |
| Grant maps to purchased paid line; download issuance maps to approved published participant photo and live entitlement. | Refund effect on already-granted or already-issued URLs; temporary provider failure recovery; revocation of external signed URLs; fraud review. |
| Independent jobs by photo/kind/version, valid leases/retry counts, OCR evidence immutability, corrected bib approvals. | Claim/renew leases with atomic `UPDATE … RETURNING` or `FOR UPDATE SKIP LOCKED`, SQS idempotency, AI confidence thresholds and human reviewer workflow. |

## Order and payment semantics

- An order starts `pending`. A payment attempt cannot be created unless at least one order item exists and the **sum of snapshot line prices equals `orders.total_minor`**.
- Once checkout starts, order items cannot be changed. Price/merchant/currency/runner/order identity is immutable after checkout. Terminal payment outcomes cannot be rewritten.
- The successful payment attempt must capture exactly the amount of its order. **At most one** attempt per order can have `status='succeeded'`.
- Refund capacity reserves all `requested`, `pending` and `succeeded` refunds. A row-level lock on the payment serializes concurrent reservations; failed refunds release capacity. Completed refunds cannot be rolled back to failed.
- A purchased entitlement must map to one paid line, the same participant, the same product kind and, for a single photo, the exact purchased photo. Entitlement identity is immutable; revocation updates remain possible after later refunds.
- On a **full** order refund, a database trigger revokes purchase-sourced entitlements automatically. Revocation is irreversible on the existing row. **Partial** refund allocation, bundle revocation and chargeback response are **not decided** by schema alone; write transactional service rules before enabling real payments.

## Match and image semantics

- Face detections (`detected_faces`) are observations inside uploaded **event photos**; enrollments (`face_enrollments`) represent participant identity bindings; a search request (`face_search_requests`) represents **permission to query**. They are distinct entities.
- Raw OCR fields never change. Human corrections add corrected bib, actor, time and reason. An approved bib match cannot disagree with the current corrected/raw bib.
- `photo_registration_matches` allows exactly one evidence type: face (face detection + enrollment), bib (bib detection), or human (no detection identifiers, reviewer required). A review-history row is appended on match insertion and review changes.
- Event photo publications and participant match approvals are two independent gates. A download also requires a valid entitlement.
- A processing version distinguishes reruns under changed models or transforms. A lease and due timestamp distinguish recovery attempts; database rows are not SQS message state.

## Deliberately limited complexity

- No PostgreSQL partitions, materialized galleries, cross-event bib index, vector search, stored embeddings, photo-byte storage or extra database engine at pilot scale.
- Event-all packages cover all **approved published** photos for the verified runner, including those added later unless product terms establish an explicit cutoff (not specified here).
- Each `photo_products` row is an event-level product-kind price. Single-photo identity is stored on `order_items.photo_id`, not duplicated into a product per photo.
- One active enrollment per participant per event; historical revoked/deleted enrollments remain for deletion evidence.

## Open product and legal decisions

1. Payment provider, provider reconciliation rules, dispute/chargeback states and merchant credential lifecycle.
2. Which entitlements partial refunds or chargebacks revoke and how partial refund amounts allocate across line items (full order refunds already revoke every purchase-sourced entitlement).
3. Final prices, platform fee tiers, taxation, invoice adjustments and money rounding (already all in minor units).
4. Consent text/policy versions, jurisdiction, guardian proof, face-search lawful basis, retention days and deletions of source selfies/S3 images/Rekognition collection.
5. Whether a consent search request may run across full event history, and exact operator-review thresholds.
6. Actual registration reconciliation semantics for duplicate CSV rows, email changes, bib transfers and deleted participants.
7. Rate limits, anti-automation and challenge-attempt budgets; this schema stores counters but cannot enforce external delivery or identity proof alone.

**Verification result:** The user executed the v0.2 DDL and each of the six corrected SQL test scripts on a clean real PostgreSQL 17.12 database. All suites passed; see `database_validation_results.md`. The Python runner's end-to-end success was not separately observed, because the user ran the corrected SQL scripts individually after the initial harness failures. Concurrency, load and external-service scenarios remain out of scope for the completed database tests.
