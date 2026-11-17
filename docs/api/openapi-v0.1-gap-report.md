# Gap report: OpenAPI v0.1 compared with schema v0.2 (P0-001)

**Status:** analysis for Phase 0. It changes no contract, schema or policy.
**Inputs:** [`marathon_photo_openapi_v0_1.yaml`](marathon_photo_openapi_v0_1.yaml) (cited as `api:L<n>`) and [`../database/marathon_photo_schema_v0_2.sql`](../database/marathon_photo_schema_v0_2.sql) (cited as `sql:L<n>`), checked against the SRS v1.0 and the phase plan.
**Owners:** API contract and database schema are both `nabilazahraa` for now. API-only gaps are resolved in P0-002. Schema decisions ([§7](#7-decisions-for-the-schema-owner)) are taken in P0-007.

Legend: ✅ consistent · ⚠️ gap the API can fix alone · ❌ contradicts the schema, or cannot be built on it as-is. A ❌ needs a schema-owner decision, or an API redesign chosen in P0-002.

## 1. Cross-cutting findings (read first)

**X1. ❌ Lookups before the tenant is known are impossible under RLS.**
- **The problem:** every tenant table has `FORCE ROW LEVEL SECURITY` with `organization_id = current_setting('marathon.organization_id')` (`sql:L1647-1671`). Missing context returns no rows. Three flows receive only a secret, with no organization or event:
  - `POST /participant/auth/consume` takes `{token}` only (`api:L79-101`). The token hash lives in RLS-protected `participant_auth_challenges` (`sql:L175`).
  - Every `ParticipantSession` request carries only the cookie (`api:L767-771`). The session hash is in RLS-protected `participant_sessions` (`sql:L193`).
  - `POST /webhooks/payments/{provider}` (`api:L727`) must find `payment_attempts`/`merchant_accounts` (`sql:L621`, `L105`). Both are RLS-protected.
- **Option A, event locator through the public role:** carry a non-secret **event** ID alongside the secret, and resolve its organization through the published-event read that `marathon_public_role` already allows (`sql:L1676-1678`, column grant `L1719-1721`).
  - Examples: magic link `?e=<eventId>&t=<token>`; session cookie `<eventId>.<opaque>`.
  - **Not for webhooks.** The public role has no grant or policy on `merchant_accounts` (tenant-isolated, `sql:L1651`), so a merchant locator cannot be resolved this way. Webhooks need Option B, or an event or organization locator chosen by the platform in the endpoint URL.
  - **Published events only.** Once an event is `archived` or unpublished, the public policy no longer resolves it. Buyers could then not log in or download within `valid_until` (SRS D-08), and late refund webhooks resolved through the event would fail. This weighs towards Option B.
  - **Security tension, needs sign-off.** Option A sets tenant context from a locator the client sends, *before* authentication. `docs/database/database_security.md` says context must be set "from server-owned data, not from untrusted request parameters", after a trusted service has validated identity (lines 25 and 35). It is probably still safe, because the secret-hash lookup is the real authenticator and a wrong locator returns zero rows. Even so, this is a `schema_or_security_invariant` decision, not an API-only change. The closest documented intent is the "trusted server resolver" (`database_security.md` line 45).
- **Option B, schema:** narrowly scoped `SECURITY DEFINER` lookup functions or dedicated policies (token hash → organization/event). v0.2 has no `SECURITY DEFINER` functions today (`database_security.md` line 57).
- **Who decides:** the schema owner chooses (see §7 S1). This blocks the Phase 1 participant session stubs.

**X2. ❌ A staff member's memberships across organizations cannot be listed.**
- **The problem:** `GET /organizer/organizations` (`api:L290`) needs every active membership of the signed-in user. But:
  - `organization_memberships` is tenant-isolated (`sql:L1650`).
  - `marathon_identity_role` is granted only `app_users` (`sql:L1722`).
- **Result:** with no organization context, the query returns nothing, so the organization picker, and everything after it, has no data source. This needs a user-scoped read path (§7 S2).

**X3. ❌ `Idempotency-Key` has nowhere to be stored.**
- **The problem:** it is required on `POST /participant/orders` (`api:L208`), checkout (`api:L257`) and upload batches (`api:L477`). No table or column stores keys or responses. PostgreSQL is the sole relational store (AGENTS.md).
- **Result:** either the schema gains a key store (§7 S3), or P0-002 drops the header in favour of natural keys:
  - upload `object_key`, unique per event (`sql:L363`), which works because the client knows the file before upload;
  - orders: `order_reference` is unique (`sql:L579`) but **server-assigned**, so it cannot dedupe client retries unless the client supplies it. A client-generated order key would need a column, which is S3 again.

**X4. ⚠️ No role or assignment requirements per operation.**
- **The problem:** the schema distinguishes organization roles `owner|admin|billing|photographer|viewer` (`sql:L60`) and event roles `manager|editor|photographer|viewer` (`sql:L92`). The API states requirements only in prose, for uploads (`api:L470`).
- **Why it matters:** Phase 1 acceptance requires proving that "an event photographer has no billing or roster rights" (phase plan, Phase 1 acceptance). P0-002 should add an `x-required-roles` (organization and event) entry to every staff operation. These operations in particular must exclude photographers and viewers:
  - roster (`api:L411-462`);
  - pricing (`api:L610`);
  - usage (`api:L633`);
  - orders (`api:L650`).

**X5. ⚠️ Database trigger errors are not mapped to API errors.**
- **The problem:** many invariants are enforced as `RAISE EXCEPTION` in triggers (`sql:L879-1561`), for example the bib-evidence contradiction, missing face consent, and mutating a cart after checkout. The API defines generic responses only (`api:L831-867`).
- **Fix:** P0-002 should map them to stable `Problem.code` values with 409 or 422 statuses, and never leak SQL text.

**X6. ⚠️ Type and format details.**
- **Currency:** values are `CHAR(3)` matching `^[A-Z]{3}$` (`sql:L122` and others), but the API uses a free string (`api:L1016`, `L1237`, `L1291`). Add the pattern.
- **Slug:** must match `^[a-z0-9]+(-[a-z0-9]+)*$` (`sql:L71`). There is no API pattern (`api:L1073`).
- **Bib:** must be trimmed and non-empty (`sql:L154`). The API has no `minLength`/`pattern` (`api:L935`). Its string type with leading zeros (`'0001'`) is correct.
- **Confidence:** stored as `NUMERIC(5,2)` (`sql:L451` detected faces, `L505` matches), but the API declares `float` (`api:L1227`). Use `number` with `multipleOf: 0.01`.

## 2. Every operation

"Blocked by" points to a §1 item that must be resolved first.

| # | Operation | Class | Finding | Blocked by |
|---|---|---|---|---|
| 1 | `GET /events` (`api:L22`) | ❌ | `PublicEvent.status` allows `archived` (`api:L913`), but the public policy shows only `published` (`sql:L1676-1678`). The organizer name (SRS FR-PUB-01) is not readable by the public role, because `organizations` has no grant to it. There are no name/date filters (FR-PUB-02). `location` vs `location_label` (`sql:L75`). `timezone_name` and `slug` are not exposed. | S4, S5 |
| 2 | `GET /events/{eventId}` (`api:L37`) | ❌ | Same as #1. Event slugs are unique only per organization (`sql:L83`), so public URLs need an ID or `org-slug/event-slug`. | S4, S5 |
| 3 | `POST /participant/auth/challenges` (`api:L54`) | ⚠️ | There is no `purpose` (`login|enrollment|download`, `sql:L180`); the API is login-only. The roster email binding is correctly enforced by a composite foreign key (`sql:L188-189`). Per-registration attempt counters exist (`failed_attempt_count`, `sql:L185`, indexed per runner `L1569-1570`), but limits not keyed to a registration (per IP, unknown bib/email) have no defined store. SRS FR-AUT-04 (keyed verifier) conflicts with the plaintext email index (`sql:L1567-1568`). Pre-authentication event lookup works only for published events (consistent with X1 option A). | S6, S11 |
| 4 | `POST /participant/auth/consume` (`api:L79`) | ❌ | The token alone cannot locate the challenge under RLS. There is no 429 for repeated failures, although `failed_attempt_count` exists (`sql:L185`). | X1 |
| 5 | `POST /participant/auth/logout` (`api:L103`) | ⚠️ | Maps to `participant_sessions.revoked_at` (`sql:L200`). | X1 |
| 6 | `GET /participant/me` (`api:L114`) | ⚠️ | The fields map to `registrations` and an active `face_enrollments` row. Consent state is not exposed, but the face-search UI needs it. | X1 |
| 7 | `GET /participant/photos` (`api:L131`) | ⚠️ | Approved match plus published photo matches the indexes (`sql:L1576-1578` approved matches, `L1573-1575` published photos). There is only one `previewUrl`, but the schema has `thumbnail` and `watermarked_preview` variants (`sql:L402`, FR-UPL-05). A photo can have one match row per source kind (`sql:L514`), so the response must be de-duplicated by photo (FR-AI-04). | X1 |
| 8 | `POST /participant/face-search/uploads` (`api:L150`) | ⚠️ | See §5. There are no consent or enrollment endpoints. The deletion deadline for `query_object_key` is required (`sql:L324`), but its retention rule is undecided. | X1, policy |
| 9 | `POST /participant/face-search/queries` (`api:L171`) | ⚠️ | See §5. There is no way to read status or results. | X1 |
| 10 | `POST /participant/orders` (`api:L200`) | ❌ | See §6. Idempotency has no storage. The API allows one `productKind` per order, while the schema allows mixed lines (`product_kind_snapshot` per line, `sql:L603-604`); the API is stricter, which is acceptable. `order_reference` and the merchant are server-assigned (`sql:L579`, `L578`). | X3 |
| 11 | `GET /participant/orders/{orderId}` (`api:L225`) | ⚠️ | No line items, `orderReference` or `paidAt` (`sql:L573-594`). | X1 |
| 12 | `POST .../checkout` (`api:L244`) | ❌ | Idempotency (X3). The provider is undecided: the **payment approval gate** (SRS D-01). | X3, payment gate |
| 13 | `POST /participant/photos/{photoId}/download` (`api:L268`) | ✅/⚠️ | The checks mirror the `downloaded_photo_guard` trigger (`sql:L1522-1545`). How free-event entitlements are issued is unspecified (`grant_reason='free_event'`, `sql:L703`). `valid_until` policy is SRS D-08. | X1, policy |
| 14 | `GET /organizer/organizations` (`api:L290`) | ❌ | Memberships across organizations cannot be listed (X2). | X2 |
| 15 | `GET /organizer/events` (`api:L307`) | ⚠️ | `organizationId` as a query parameter is acceptable as a selection that is then verified (`api:L321`). Photographers should see only events they are assigned to (`event_staff_assignments`, `sql:L87`); this is unspecified. | X4 |
| 16 | `POST /organizer/events` (`api:L339`) | ⚠️/❌ | The body organization is verified (OK, `api:L1070`). It lacks `timezoneName` (required with a default, `sql:L74`), `locationLabel`, and the slug pattern. FR-ORG-03 needs logo, cover, categories and checkpoints, which have **no schema columns or tables**. | S9 |
| 17 | `GET /organizer/events/{eventId}` (`api:L361`) | ✅ | `processingStatus` is derived (no column), which is acceptable. | X4 |
| 18 | `PATCH /organizer/events/{eventId}` (`api:L379`) | ⚠️ | Any status transition is allowed, with no transition rules. `published_at` must be set by the server (`sql:L84`). `galleryMode` changes after orders exist are unspecified. | X4 |
| 19 | `POST .../registrations/imports` (`api:L411`) | ⚠️ | Maps to `registration_import_batches` (`sql:L132`). Roles must exclude photographers and billing. | X4 |
| 20 | `POST .../imports/{importId}/finalize` (`api:L428`) | ❌ | It promises a "row-level error report", but there is nowhere to store one (`sql:L132-148` has a source key and counts only). Phase 2 requires upload → preview → errors → commit with no partial commit, but the API combines validate and commit in one step. | S7 |
| 21 | `GET .../imports/{importId}` (`api:L446`) | ⚠️ | Statuses and counts match (`sql:L138-141`). There is no link to an error report. | S7 |
| 22 | `POST .../upload-batches` (`api:L464`) | ⚠️ | See §3. | X3 |
| 23 | `POST .../upload-batches/{batchId}/complete` (`api:L492`) | ⚠️ | See §3. | — |
| 24 | `GET .../photos` (`api:L510`) | ⚠️ | It reuses the participant `PhotoPage`. Organizers need `processingStatus`, `publicationStatus`, filename, checksum and uploader (`sql:L375-389`, FR-ORG-07, FR-UPL-03). | X4 |
| 25 | `PATCH .../photos/{photoId}` (`api:L528`) | ⚠️ | The enum matches (`sql:L385-386`). `published_at` is set by the server (`sql:L387`, CHECK `L394`). FR-ORG-06 "delete" has no endpoint, and the schema has no deleted state or DELETE grant (`sql:L1686-1687`). | S10 |
| 26 | `GET .../matches` (`api:L553`) | ⚠️ | See §4. | X4 |
| 27 | `PATCH .../matches/{matchId}` (`api:L585`) | ⚠️ | See §4. | X5 |
| 28 | `PUT .../pricing` (`api:L610`) | ⚠️ | Maps to `photo_products` with one active row per kind (`sql:L555-570`). The server must deactivate and insert rather than update, so order snapshots stay intact. The currency must equal the event payment-settings currency, or checkout fails (`sql:L1251-1254`, `L1329`). Merchant and payment settings have no API (payment gate). | X4, payment gate |
| 29 | `GET .../usage` (`api:L633`) | ✅ | Derived from `photo_usage_events` and `event_fee_contracts` (`sql:L770`, `L751`). | X4 |
| 30 | `GET .../orders` (organizer) (`api:L650`) | ⚠️ | Must be limited to owner, admin and billing (FR-PAY-07). | X4 |
| 31 | `POST /admin/organizations` (`api:L677`) | ⚠️/❌ | It returns `OrganizationMembership`, but the admin is not a member. There is no initial owner or invitation (SRS 4.1 step 1). Approve and suspend (FR-ORG-01) have no endpoints, and `organizations.status` has no pending or approval state (`sql:L40-41`). It must write `platform_audit_events` (`sql:L834`). | S8, S12 |
| 32 | `PUT /admin/events/{eventId}/fee-contract` (`api:L704`) | ⚠️ | The fields match `event_fee_contracts` (`sql:L751-768`). `status` and `acceptedAt`, and the organizer acceptance step, are missing. The admin service must resolve the event's organization before setting context, and no role can read unpublished events across organizations. | S12 |
| 33 | `POST /webhooks/payments/{provider}` (`api:L727`) | ❌ | Lookup before the tenant is known (X1). It maps cleanly to `payment_webhook_events` idempotency (`sql:L668`) and the `signature_verified` check (`sql:L671`). Provider undecided: payment gate. | X1, payment gate |

**Component schemas:** the 24 components in `api:L869-1293` are covered through the operations that use them, not classified one by one. The material component gaps are:
- `PhotoPreview`/`PhotoPage` is reused for organizers (#24).
- `MatchCandidate` has no evidence fields (§4).
- `Order` has a single entitlement flag (§6).
- `CreateEvent` and `OrganizerEvent` lack timezone and location (#16).
- `PublicEvent` allows `archived` (#1).
- `OrganizationMembership` is returned by an admin create (#31).
- `UploadInstruction` refers to a missing finalize call (§3).
- `ImportStatus` has no error-report link (#21).
- Currency fields lack a pattern (X6).

Components consistent with the schema: `EventFeeContract`, `EventUsage`, `PhotoPricing` (apart from currency), `CreateUploadBatch`, `PhotoUploadBatch`, `RosterImportUpload`, `CheckoutHandoff`, `SignedDownload`, `CreateOrder`, `MagicLinkRequest` (apart from the bib pattern), `ParticipantContext`, `Problem`, `GenericAccepted` and `EventPage`.

**Totals:** 33 operations: 3 ✅ (counting #13 ✅/⚠️ as ✅), 20 ⚠️, 10 ❌ (counting #16 and #31 ⚠️/❌ as ❌).

## 3. Upload sessions (Phase 0 area 1)
- **Mapping:**
  - Batch → `photo_upload_batches` (`sql:L333`).
  - Each returned `UploadInstruction.uploadId` → one `photo_upload_sessions` row (`sql:L351`), with a unique `object_key` per event, an `expires_at`, and a status of `initiated|uploading|completed|aborted|expired`.
- **Gaps:**
  - ⚠️ `UploadInstruction` says multipart uploads use "a finalize operation" (`api:L1122`), but no such endpoint exists. There is also no abort and no per-session status. P0-002 needs `POST .../uploads/{uploadId}/complete` (part ETags) and `.../abort`.
  - ⚠️ The client sends `sha256Hex` (`api:L1192`), but `photos.original_sha256` (`sql:L377`) must be computed by the server or worker. Treat the client hash as a hint only.
  - ⚠️ Duplicates: `UNIQUE (organization_id, event_id, original_sha256)` (`sql:L390`) rejects re-uploads. Batch completion must report duplicates and rejects per file without double-counting usage (FR-UPL-04; usage is unique per photo, `sql:L778`). The `complete` response is only `GenericAccepted` (`api:L503-508`), with no per-file outcome.
  - ⚠️ Unfinished sessions must not count towards billing (`sql:L349-350`). The API should state that `original_count` and usage change only for accepted photos.
- **Consistent:** the photographer must be assigned to the event; the uploader membership is recorded on the batch (`sql:L337`); bounded batch size (`api:L1181`).

## 4. Match review history (Phase 0 area 2)
- **Mapping:** decisions live on `photo_registration_matches` (`sql:L496`). Every insert and every decision, reason or reviewer change is copied to `photo_match_reviews` by the `photo_match_review_history` trigger (`sql:L1181`). History is therefore automatic, but **nothing in the API reads it**.
- **Gaps (all ⚠️ unless noted):**
  - No `GET .../matches/{matchId}/reviews`, although history is an explicit Phase 0 item.
  - `PATCH` takes only `decision` (`api:L603`). There is no `reviewReason` (`sql:L511`). The server must set `reviewed_by_membership_id` and `reviewed_at` together (CHECK at `sql:L533`). Moving back to `candidate` is allowed by the schema but not exposed.
  - No optimistic concurrency. Two reviewers can race, and both changes are recorded. Add `expectedDecision` or `If-Match`.
  - `MatchCandidate` (`api:L1209`) has no evidence fields: raw OCR text, corrected bib, bounding box, detection confidence, reviewer or reason (`sql:L467-494`). Reviewers can't judge without them.
  - No endpoints for bib correction (`detected_bibs.corrected_*` requires a reason, `sql:L488-493`, guarded at `L1205`) or for manual matches (`source_kind='manual'` requires a reviewer, `sql:L534`; FR-ORG-08, FR-AI-09 are P1).
  - Approval can fail in triggers: a bib match that contradicts its evidence (`sql:L1120`), or a face match without active enrollment and consent (`sql:L1143`). These need error codes (X5).

## 5. Face-search request and consent (Phase 0 area 3)
- **What the schema enforces:**
  - Every search is recorded in `face_search_requests` *before* the provider call.
  - A trigger requires the latest `face_search` consent grant, an active enrollment, a live session, and event AI enabled (`sql:L918-981`).
  - Consent withdrawal or an inactive registration revokes enrollments, rejects pending searches, and rejects face matches (`sql:L985-1051`).
  - The query image must have a deletion deadline (`sql:L324`).
- **Gaps:**
  - ⚠️ **No consent API at all.** There is nothing to grant or withdraw `face_enrollment`, `face_search` or `communications` consent (`participant_consent_events`, `sql:L208`), and nothing for policy version or guardian reference (minors, SRS D-02).
  - ⚠️ **No enrollment API.** Trusted identity binding (`binding_method`, `sql:L268`; FR-AI-05) has no flow.
  - ⚠️ Mapping: `uploads` should create the `face_search_requests` row (status `authorized`, holding the query object key and deletion deadline), and `queries` should move it to `processing`. `uploadId` then equals the request ID. P0-002 should state this explicitly.
  - ⚠️ No `GET` for request status or results. Results become `photo_registration_matches` with `source_kind='face'` (`sql:L527-531`), and they reach the gallery only once **approved** (`sql:L1576-1578`). Whether face matches are ever auto-shown is SRS D-03, an owner decision.
  - ⚠️ No organizer or admin API for `event_ai_configs` (`sql:L234`), so face indexing cannot be enabled per event.
  - ⚠️ `x-feature-flag: verified_face_search` (`api:L155`, `L176`) is acceptable only as an *extra* gate. Database triggers remain authoritative (AGENTS.md: no flag may bypass database safeguards).
  - **Approval gates (not decided here):** selfie retention period (FR-AI-06), minors and consent policy (D-02), and auto-release rules (D-03). These are the **biometric_policy / retention_deletion** gates.

## 6. Finance and entitlement scopes (Phase 0 area 4)
- **Mapping:**
  - Orders and lines → `orders`/`order_items`, with immutable snapshots enforced (`sql:L1218-1273`).
  - Payments → `payment_attempts`, one successful capture per order (`sql:L647`).
  - Entitlements → `download_entitlements` with `access_kind photo|event_all` and `grant_reason purchase|free_event|manual` (`sql:L695-729`).
  - Downloads → `download_events`, rechecked by trigger (`sql:L1522`).
- **Gaps:**
  - ❌ Idempotency storage (X3).
  - ⚠️ Free galleries: `gallery_mode='free'` (`sql:L76-77`) implies `free_event` entitlements, but the API never says who issues them or when. Manual grants (support) have no endpoint.
  - ⚠️ SRS FR-PAY-01 lists **prepaid** as a third gallery mode, but the schema and API have only `paid|free`. Vouchers are P1 (FR-PAY-08). Any change is a product_scope decision.
  - ⚠️ Refunds: the `refunds` table and triggers exist (`sql:L674`, `L1406-1467`), but there is no refund API and no refund webhook handling (FR-PAY-06). That depends on the payment provider (gate).
  - ⚠️ Entitlement scope in the API is a single boolean, `Order.entitlementsActive` (`api:L1023`). The participant can't see which photos or packages they own, or when access ends (`valid_until`, `sql:L706`; download period SRS D-08).
  - ⚠️ Organizer financial visibility must be role-limited (X4, FR-PAY-07). The platform ledger must stay separate from organizer sales (FR-BIL-04). The schema separates them (`platform_invoices`, `sql:L785`), but no API exposes invoices.
  - ⚠️ Merchant accounts and event payment settings (`sql:L105`, `L118`) have no API. This is deferred under the **payment gate** (D-01).

## 7. Decisions for the schema owner
Each item needs a schema change, or an explicit "no, the API will work around it". These sit under the `schema_or_security_invariant` gate.

| ID | Decision | Options | Blocks |
|---|---|---|---|
| S1 | Lookups before the tenant is known (X1) | A: non-secret **event** locator in links and cookies, resolved via the public role. It works for published events only, does not work for webhooks, and sets context from a client-sent locator, so it needs security sign-off. B: narrow `SECURITY DEFINER` lookups (also needed for webhooks under A) | Phase 1 participant sessions, webhooks |
| S2 | Listing one user's memberships across organizations (X2) | User-scoped policy on `organization_memberships`, or a definer function, or grant the identity role | Phase 1 staff authorization |
| S3 | Idempotency store (X3) | Key table, or natural keys where the client knows them (`object_key` for uploads). Orders and checkout have no client-known natural key | Orders, checkout, uploads |
| S4 | Organizer name on public pages (FR-PUB-01) | Public column grant on `organizations(name, slug)` for published events, or a denormalized event column | Public event pages |
| S5 | Are archived events public? (FR-PUB-03) | Extend the public policy to `archived`, or drop `archived` from the public API | Public event pages |
| S6 | Keyed verifier for bib/email (FR-AUT-04) | HMAC column and index, or record a deviation | Participant auth |
| S7 | Roster row-level error report | `error_report_object_key` column, a row-error table, or a deterministic key convention | Phase 2 roster import |
| S8 | Organization approval state (FR-ORG-01) | Add `pending` to `organizations.status`, or create organizations only on approval | Platform admin onboarding |
| S9 | Event branding, categories and checkpoints (FR-ORG-03) | New columns or tables | Phase 2 event workspace |
| S10 | Photo deletion (FR-ORG-06), which also touches the retention gate | Deleted state plus purge job, or hide-only | Phase 2 and 3 |
| S11 | Where rate limits not keyed to a registration live (FR-AUT-05): per IP, unknown bib/email. Per-registration counters already exist (`sql:L185`) | PostgreSQL table, or infrastructure-level (WAF/edge) | Participant auth |
| S12 | Platform-admin database access across tenants (#31, #32). The schema comment says the platform-admin service has separate credentials (`sql:L1636-1638`), but no such role exists. `marathon_platform_auditor` covers only `platform_audit_events`, and no role reads unpublished events across organizations | Dedicated admin role with explicit, audited policies, or definer functions per admin operation | Phase 2 platform-admin onboarding and fee contracts |

## 8. Operations the schema supports but the API omits
Planning input for P0-002 and P0-006. P0 is the SRS priority.
- Staff invitations, memberships and event assignments (FR-ORG-05, P0).
- Support route and cases for no-results (FR-AI-07, P0).
- Consent, enrollment and withdrawal (FR-AI-05, P0 conditional).
- Event AI configuration.
- Face-search results.
- Match evidence, history, corrections and manual matches.
- Merchant and payment settings (gate).
- Refunds (gate).
- Free and manual entitlements.
- Registration edits and support (FR-AUT-06, P0).
- Organization approve and suspend (FR-ORG-01, P0).
- Retention and deletion workflows (FR-OPS-04, P0, gate).
- Processing jobs and dead-letter review (FR-OPS-02, FR-ORG-07, P0).
- Platform-admin views (FR-OPS-01, P0).
- Platform invoices.

## 9. Recommended order for P0-002
1. Get the schema owner's decisions on **S1, S2 and S3** (P0-007). They block the Phase 1 foundation. S12 is needed before Phase 2 platform-admin work.
2. Make the API-only fixes: X4 role annotations, X5 error codes, X6 formats, and the per-operation ⚠️ items in §2–6.
3. Add missing P0 operations in the order the phase plan needs them: Phase 1 needs only health, auth and session. Phase 2 needs staff, events, roster and pricing.
4. Mark gated areas (payment, biometric, retention) as `x-gated` stubs, not designed endpoints.
