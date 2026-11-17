# OpenAPI v0.2 reconciliation (P0-002)

**Status:** proposed; API owner approval and schema owner confirmation are pending.
**Owner of every resolution and deferral:** `nabilazahraa` (API and interim schema owner).
**Inputs:** [P0-001 gap report](openapi-v0.1-gap-report.md), [schema decisions](../database/schema-decisions.md), immutable schema v0.2 and [security rules](../database/database_security.md).
**Contract:** [marathon_photo_openapi_v0_2.yaml](marathon_photo_openapi_v0_2.yaml). v0.1 is unchanged.

This is a design artifact, not an implemented service. A resolved gap means the contract now expresses the requirement, not that runtime authorization was tested. Deferral does not remove an SRS requirement or change a product phase. P0-006 must give the deferred work concrete task IDs before implementation. No SQL, roles, RLS policies or approved biometric/payment/retention policy is changed here.

## Cross-cutting gaps

| ID | Disposition | Contract/evidence and remaining work |
|---|---|---|
| X1 | Resolved by S1; payment payload deferred to P5 | Root `x-authorization-rules` and cookie/challenge descriptions require authenticated HMAC locator before local context, then secret-hash lookup, active registration, expiry and revocation checks. The merchant locator has its own organization/merchant layout; provider signature is still required. No client UUID or bib proves identity. |
| X2 | Explicitly deferred to P1-001 | `listMyOrganizations` is a 503-only placeholder until the separately gated S2 resolver is approved and delivered. This contract does not imply it exists in v0.2. No cross-tenant membership query or extra DB grant is introduced. |
| X3 | S3 semantics recorded; remaining implementation deferred | Idempotency-Key is removed everywhere. Upload batches require client UUIDv4 `batchId`, scoped replay comparison and generic 409 conflicts. The canonical upload manifest/outcome storage design is deferred to P3 because existing sessions do not store the complete request. Orders/checkout remain payment-gated: future client order UUID plus line-item comparison and order lock before payment-attempt lookup/reuse are mandatory. The trigger lock alone does not implement replay detection. |
| X4 | Resolved | Every staff operation has `x-required-roles` and `x-scope-source`; root rules specify cumulative organization/assignment checks. Photographers get assigned-event metadata and their own upload sessions, no roster, match review or commerce. Owner/admin access remains tenant-bound; platform-admin identity is separate. |
| X5 | Resolved | Required `Problem.code`, root `x-error-codes` and the error mapping below define 409/422 outcomes without SQL or private data. Writes declare 400/409/422; protected operations declare 401/403/404. Gated stubs declare no success path. |
| X6 | Resolved | Shared `BibNumber`, `Currency`, `Slug`, `Confidence` schemas constrain requests and projections. Bibs remain trimmed nonempty text, with leading zeros intact. Confidence is 0–100 in hundredths, money is nonnegative integer minor units. |

Role lists are a proposed API permission matrix for owner review. They grant no database privileges. Organization roles listed for a route are allowed roles; `assignmentRequiredFor` additionally requires a same-event role from the accompanying list. An organization photographer cannot acquire roster or commerce permission merely through an event assignment. Query/body organization and path event values are selection hints, checked against identity and server-owned records before transaction-local context is set.

## All 33 original operations

Numbers match P0-001 section 2. Each row addresses every finding in that row, including inherited X1–X6 items. All deferrals have the owner named above.

| # | Original operation ID | Disposition | Resolution or deferral with reason/phase |
|---|---|---|---|
| 1 | listPublicEvents | Resolved + deferred | Published-only projection, UUID URLs, name/date filters, slug/timezone/locationLabel. Organizer name and archived public visibility are S4/S5, P2, because current public grants cannot read organizations or archived events. |
| 2 | getPublicEvent | Resolved + deferred | Same safe projection as #1; no assumption of globally unique event slug. S4/S5 remain P2 owner decisions. |
| 3 | requestMagicLink | Resolved + deferred | Login-only purpose, generic 202, roster-bound delivery, trimmed text bib and rate-limited response. S6 keyed verifier and S11 non-registration abuse storage remain P4 prerequisites for production; P1 uses synthetic auth adapters only. Enrollment/download purposes need later reviewed contracts. |
| 4 | consumeMagicLink | Resolved | S1 signed locator before tenant lookup; lock, expiry/purpose/attempt checks and atomic single use, generic invalid-token error, 429, Secure/HttpOnly/SameSite cookie. Real auth still depends on #3's production prerequisites. |
| 5 | logoutParticipant | Resolved | S1 cookie verification, server revocation and clearing cookie; CSRF/origin checks. |
| 6 | getParticipantSession | Resolved | Session-derived event/registration and latest consent kind/action/version/expiry. No proof keys or guardian identifiers. Consent rows are not an authorization shortcut. |
| 7 | listMyPhotos | Resolved | Approved matches and published photos only; dedupe photoId across sources; separate signed thumbnail and watermarked preview URLs/expiry. No clean original or candidate release. |
| 8 | createFaceSearchUpload | Explicitly deferred | P4 biometric/retention-gated stub. Future uploadId equals face_search_requests.id, authorized row and query deletion deadline precede provider call. No retention duration chosen. |
| 9 | executeVerifiedFaceSearch | Explicitly deferred | P4 gated stub, with same request moving to processing only after live-session/consent/enrollment/AI checks. Status/results placeholder added. Candidates reach gallery only after approval; D-03 remains open. |
| 10 | createParticipantOrder | Explicitly deferred | P5 payment-gated stub. S3 client UUID/replay comparison preserved; merchant, order reference and immutable prices server-assigned. Single-kind request design remains narrower than allowed mixed SQL lines; final request awaits commerce contract. |
| 11 | getParticipantOrder | Resolved | Order reference, paidAt, immutable line items and scoped entitlement records replace the boolean. Session event AND registration ownership enforced. |
| 12 | createCheckout | Explicitly deferred | P5 payment-gated stub; no provider/checkoutUrl contract invented. S3 explicitly locks order before open-attempt lookup/reuse. Browser success never grants access. |
| 13 | createAuthorizedDownload | Explicitly deferred | P5 payment/download-validity-gated stub. Future authorization requires active session/registration, approved published personal match, current photo or event_all entitlement and audit before private signed delivery. Free/manual grant flow and D-08 period remain open. |
| 14 | listMyOrganizations | Explicitly deferred | S2 function is a separate gated P1-001 change, not baseline v0.2. 503-only until delivered; subject-to-user mapping is server-verified. |
| 15 | listOrganizerEvents | Resolved | Verify selected organization against active membership; photographers/billing/viewers require active event assignment, return only their permitted event metadata. No roster or finance fields. |
| 16 | createOrganizerEvent | Resolved + deferred | Adds timezoneName/default, locationLabel and slug constraint; owner/admin only. S9 branding/races/checkpoints remain P2 because the baseline has no storage. Creation is draft; published_at is server-owned. |
| 17 | getOrganizerEvent | Resolved | Explicit membership/assignment rules and same-tenant event lookup; derived processing status does not imply a SQL column. |
| 18 | updateOrganizerEvent | Resolved + deferred | Accepts basic event details only, rejects unknown fields. Status and galleryMode transitions removed until P2 lifecycle/order rules are reviewed. No arbitrary publication path is promised. |
| 19 | createRosterImport | Explicitly deferred | S7 P2 503-only stub until private upload/preview/errors/atomic commit flow and storage are specified. No photographer/billing access. |
| 20 | finalizeRosterImport | Explicitly deferred | S7 P2 stub; removes false promise that existing columns store row errors or that validation equals commit. Invalid CSV must never partially commit. |
| 21 | getRosterImportStatus | Resolved + deferred | Existing uploaded/validating/completed/failed state and accepted/rejected counts only. Error report link remains S7 P2, no nonexistent field promised. |
| 22 | createPhotoUploadBatch | Resolved + deferred | Client UUID batchId, exact scoped replay 200/201/409, hash hint only, private signed writes. Full durable request-manifest comparison must be specified in P3 before enabling retries; do not infer filenames/checksums from nonexistent session columns. |
| 23 | completePhotoUploadBatch | Resolved + deferred | Adds own-session GET/complete/abort and batch GET; completion returns per-file pending/accepted/duplicate/rejected outcomes. Worker verifies bytes/hash/dimensions before atomic unique accepted-photo count/usage. Durable rejection/duplicate details are P3 storage design, not new columns. |
| 24 | listOrganizerPhotos | Resolved | Dedicated organizer page exposes processing/publication, source filename, server checksum and uploader membership, with authorized derivatives if ready. Participant projection no longer reused. |
| 25 | updatePhotoPublication | Resolved + deferred | Server sets published_at and audits hide/review/publish. S10 deletion remains P3 retention gate; hiding is not deletion, no DELETE grant implied. |
| 26 | listPhotoMatches | Resolved | Adds immutable OCR/correction/box/confidence evidence, reviewer/reason/time and opaque concurrency token. No private provider IDs or original keys. |
| 27 | reviewPhotoMatch | Resolved | Candidate/approved/rejected, required reason and expectedReviewToken; lock/recompute token with history high-water mark; server reviewer/time; append-only history route. Stable evidence/consent conflict errors; bib correction and audited manual-match routes added. |
| 28 | setEventPhotoPricing | Resolved + deferred | Owner/admin/billing only, valid currency, deactivate-and-insert prices preserving snapshots. Requires verified event payment currency; onboarding settings/provider remain P5 payment gate. No pricing rates chosen. |
| 29 | getEventUsage | Resolved | Owner/admin/billing only; accepted unique usage, allowance, extras and platform overage stay separate from photo sales; currency constraint added. |
| 30 | listOrganizerOrders | Resolved | Owner/admin/billing only, same event/tenant; richer immutable order/entitlement projection. No photographer visibility. |
| 31 | createPlatformOrganization | Explicitly deferred | S8/S12 P2 stub; no false OrganizationMembership response. Approval state, initial owner/invitation and audited cross-tenant admin access require reviewed designs and any necessary separately gated SQL. |
| 32 | setEventFeeContract | Explicitly deferred | S12 P2 stub; admin resolver/grants do not exist. Fee status/acceptance flow must be specified with that phase before an API promises it. No platform rates chosen. |
| 33 | receivePaymentWebhook | Explicitly deferred | P5 payment stub changes URL to approved S1 merchantLocator layout. HMAC locator does not replace provider signature; merchant/provider/event dedupe and amount/currency/order checks remain mandatory. No provider body/signature scheme selected. |

## Additional findings from sections 3–8

The table below closes gaps that span several operations and all section 8 omissions. Endpoint deferral means the route/contract must be added or revised by a later task, not that the feature is dropped.

| Area | Disposition, reason, phase and owner |
|---|---|
| Upload session lifecycle (section 3) | GET/complete/abort routes bind session -> batch -> verified event/uploader. Multipart completion validates part ETags; single PUT omits parts. Completed/aborted/expired replays return terminal status or conflict. Canonical manifest, durable per-file outcome and session-capability refresh details need P3 design by nabilazahraa; no metadata columns are invented. |
| Review history/concurrency (section 4) | Read database-generated photo_match_reviews; accept reviewReason and candidate state. Opaque expectedReviewToken compares full review state plus history under a row lock, preventing a decision-change-and-revert race. Correction tokens cover current correction actor/time/state. P1-priority manual match/bib correction route shapes are recorded here without changing their delivery phase; nabilazahraa approves the matrix. |
| Face consent/enrollment/config/status (section 5; section 8) | 503-only consent, enrollment, query-status and AI-config placeholders, P3/P4, nabilazahraa. Existing tables/guards remain authoritative. Policy version, guardian process, authorization evidence, identity binding, retention/deletion durations and withdrawal operational behavior await biometric_policy/retention_deletion approval. No real face data or provider invocation is authorized. Do not activate enrollment/search before withdrawal/cleanup is implemented. |
| Order/entitlement scopes (section 6) | Richer Order plus GET /participant/entitlements expose photo/event_all, purchase/free_event/manual and existing valid/revoked timestamps. Free/manual issuance and D-08 validity policy are deferred to P5 by nabilazahraa; schemas do not issue grants. |
| Prepaid/vouchers (section 6) | Schema gallery_mode remains paid/free. Prepaid is an unresolved SRS discrepancy, not silently added to the enum. nabilazahraa must resolve product_scope and any schema gate in P0-006's backlog before a prepaid/voucher implementation task; P1-priority FR-PAY-08 remains unmapped pending that assignment. |
| Merchant settings/refunds/webhooks (sections 6, 8) | P5 payment gate, nabilazahraa. No provider, settlement, refund allocation/status mutation API or successful webhook is designed. Existing SQL financial constraints are preserved; final contracts must cover duplicate events and refund-driven entitlement revocation. |
| Platform invoices (sections 6, 8) | P5, nabilazahraa: read/create/acceptance contract deferred until platform billing workflow is approved. Invoice ledger stays separate from organizer sales; do not conflate usage overage with payments. |
| Staff invitations/memberships/assignments (section 8) | P2, nabilazahraa: existing tables are known, but invite identity delivery and scoped permission-edit contract need a reviewed workflow. No guessed Cognito invitation API or new storage. Required before Phase 2 implementation/acceptance, not dropped. |
| No-results/support cases (section 8) | P4, nabilazahraa: support_cases exists; support route, permitted subject/contact payload and safe no-enumeration behavior deferred to verified participant/support workflow. No public registration lookup is added. |
| Registration edits and wrong-email support (section 8) | P4, nabilazahraa: defer identity re-verification, email-change/challenge invalidation and staff support permissions until FR-AUT-06 flow is agreed. Client cannot set its own identity. |
| Organization approval/suspension (section 8) | S8/S12 P2, nabilazahraa: baseline has active/suspended/closed but no pending/approved state; require state/workflow decision plus audited admin access. No speculative enum or schema change. |
| Retention/deletion/withdrawal (section 8) | P3/P4, nabilazahraa under retention_deletion and biometric_policy where applicable. Schema lacks photo DELETE permission; cannot implement deletion by hiding or setting a nonexistent state. Lifecycle and cleanup evidence require a separate approved contract. |
| Processing jobs and DLQ review (section 8) | P3, nabilazahraa: photo_processing_jobs exposes queue/job states in SQL, but retry/lease/version transition API and safe DLQ recovery require the worker design. Not a generic arbitrary status-edit endpoint. |
| Platform-admin views (section 8) | S12 P2/P6, nabilazahraa: dedicated admin grants/resolvers and auditing must be reviewed before operational cross-tenant views. No owner/superuser service credentials. |

## Schema-decision index (section 7)

| ID | Disposition / next owner action |
|---|---|
| S1 | Adopt merged P0-007 HMAC locator; root authorization rules, challenge/session and merchant stub reflect separate credential layouts. |
| S2 | Explicitly unavailable until separately approved/delivered P1-001 resolver. |
| S3 | Remove header; record client UUID and locked replay semantics. P3 must settle canonical upload manifest comparison; P5 gates order/checkout implementation. |
| S4 | P2 nabilazahraa: public organizer display-name resolver/grant not in baseline. |
| S5 | P2 nabilazahraa: archived public access not granted; current API published only. |
| S6 | P4 nabilazahraa: keyed bib/email verifier prerequisite; no plaintext-index deviation approved. |
| S7 | P2 nabilazahraa: private row errors and atomic preview/commit design. |
| S8 | P2 nabilazahraa: approval state and owner onboarding design. |
| S9 | P2 nabilazahraa: branding/races/checkpoints storage and lifecycle design. |
| S10 | P3 nabilazahraa: photo removal/retention policy and separately gated schema if needed. |
| S11 | P4 nabilazahraa: IP/unknown-bib abuse-control storage/edge design. |
| S12 | P2 nabilazahraa: audited platform-admin cross-tenant access, separately gated SQL if needed. |

Phase 1 health coverage (gap report section 9): `GET /health/live` and `GET /health/ready` expose no tenant/configuration data; readiness can return a generic 503. These are contract definitions only.

## Stable error mapping

Map a known invariant to the following safe code. Unknown database exceptions become a generic server error with requestId; never expose SQL text, constraint names, token values, private keys or participant data. These are API requirements; no exception handler is implemented in P0-002.

| Invariant / failure | HTTP / Problem.code |
|---|---|
| Missing/invalid identity or live participant session | 401 invalid_identity / invalid_session |
| Invisible/cross-tenant/cross-event/other-registration resource | 404 resource_not_found; never return the hidden resource |
| Inadequate staff role/assignment | 403 insufficient_permission |
| Missing current entitlement at download | 403 entitlement_required |
| Duplicate resource/UUID or changed replay payload | 409 resource_conflict; collision details are not exposed |
| Optimistic review token mismatch | 409 stale_review |
| Approved bib/correction contradicts evidence | 409 bib_evidence_conflict |
| Face enrollment/search grant/session/AI guard failure | 409 face_authorization_required; gated routes still return 503 until approved |
| Attempt to rewrite immutable raw OCR | 409 immutable_evidence |
| Cart/order transition after checkout, invalid paid/refund state | 409 order_state_conflict |
| Payment amount/merchant/currency/terminal-transition mismatch | 409 payment_state_conflict |
| Refund unrelated to order/capture or exceeds capture | 409 refund_limit_exceeded |
| Invalid/revoked/mismatched entitlement mutation | 409 entitlement_conflict |
| Invalid bib/currency/slug/confidence/upload/product snapshot | 422 invalid_bib / invalid_currency / invalid_slug / invalid_confidence / invalid_upload / invalid_price_snapshot |
| Challenge/resend/abuse limit | 429 rate_limited; never reveal whether a registration exists |
| Missing approved feature/design or required dependency | 503 feature_unavailable / dependency_unavailable |

## Verification

Run from the repository root with Python 3.13 and `python3 -m pip install -r requirements-dev.txt`:

```sh
python3 scripts/check_repo.py
python3 -m openapi_spec_validator docs/api/marathon_photo_openapi_v0_2.yaml
python3 -m unittest discover -s docs/api/tests -p 'test_*.py' -v
python3 -X dev -W error::ResourceWarning -m unittest discover -s tests -t . -v
```

The validator is pinned to openapi-spec-validator 0.9.0, which supports Python 3.13 and the existing OpenAPI 3.0.3 format ([upstream CLI](https://openapi-spec-validator.readthedocs.io/en/latest/), [package](https://pypi.org/project/openapi-spec-validator/0.9.0/)). CI runs the same contract validation and regression tests. Payload/metadata tests are contract-level evidence, not runtime multi-tenant security tests; Phase 1 must still implement two-organization/multiple-event negative tests under real PostgreSQL RLS. Human API approval and schema-owner no-change confirmation are required before marking P0-002 done.
