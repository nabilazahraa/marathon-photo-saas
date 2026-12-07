# Marathon Photo SaaS: product delivery plan

**Status:** Phases 0 and 1 complete, confirmed by the project owner on 17 November 2026 ([phase-1-progress.md](phase-1-progress.md)). Phase 2 complete, confirmed by the project owner on 19 November 2026 after PR #8 merged ([phase-2-progress.md](phase-2-progress.md)). Phase 3 is current.
**Sources:**
- The handover phase plan of 16 November 2026 (`docs/handover/`, added by P0-003).
- SRS v1.0 (`docs/requirements/`).
- Schema v0.2 (`docs/database/`).
- The architecture decision (`docs/architecture/current-architecture.md`).

**Requirement mapping:** the IDs (FR-…, NFR-…) map SRS requirements to phases from the plan's own content. The owners confirm the mapping in P0-006. SRS dates are targets, not commitments.

Each phase describes **product** delivery. Engineering workflow and tooling may help execute a phase, but they are never phase outcomes or acceptance criteria. See [`docs/roadmap.md`](../roadmap.md).

---

## Phase 0: documentation and architecture reconciliation
- **Capabilities delivered:** none to users. Phase 0 gives Marathon Photo a consistent, approved contract to build on.
- **Requirements satisfied:** the SRS §12 approval checklist (architecture direction agreed). It also prepares the API contract for SRS §6.
- **Dependencies:** the handover documents, SRS v1.0 and schema v0.2.
- **Technical work:**
  - Mark Django/DRF and the Django ORM as superseded in the legacy AWS architecture.
  - Reconcile OpenAPI v0.1 against schema v0.2: upload sessions, match review history, face-search request and consent, and finance entitlement scopes.
  - Agree the repository layout, Python and tool versions, and formatting and test standards.
  - Name one API owner and one schema owner.
- **Constraints:** no schema change without the schema owner's approval. No product code.
- **Acceptance:**
  - A signed-off FastAPI architecture decision.
  - A v0.2-aligned API draft.
  - Schema-owner decisions recorded for the blockers found in reconciliation.
  - An explicit, approved Phase 1 backlog.

## Phase 1: secure API foundation
- **Capabilities delivered:** a running FastAPI backend that models Marathon Photo's real domain (organizations, memberships, events, staff assignments, registrations) with tenant isolation, staff authentication and a participant session placeholder. Every later phase builds its features on it.
- **Requirements satisfied:**
  - NFR-SEC-01: tenant enforcement with negative tests.
  - SRS §3: server-side authorization by identity, membership, assignment and role.
  - FR-AUT-03: session bound to event and registration, as a stub.
  - NFR-REL-02: integrity, through the v0.2 constraints.
  - Groundwork for NFR-OBS-01: structured logs and error format.
- **Dependencies:** Phase 0 exit. The API draft. Schema-owner decisions on lookups before the tenant is known, cross-organization membership listing, and idempotency storage (gap report S1–S3).
- **Technical work:**
  - A monorepo or coordinated repositories.
  - FastAPI application factory, route groups and settings/secrets patterns.
  - Pydantic request and response models.
  - SQLAlchemy 2.x mappings to the existing v0.2 tables, with no destructive autogeneration.
  - Scoped PostgreSQL LOGIN roles and transaction-local RLS context.
  - A Cognito JWT verification adapter.
  - A stub participant challenge/session adapter.
  - Health and readiness endpoints, structured logs and the error format.
  - A Docker development setup and CI.
- **Security and business constraints:**
  - Tenant scope comes only from verified identity, membership and assignment.
  - Missing tenant context fails closed.
  - Least-privilege roles; never owner, superuser or migration credentials.
  - A valid JWT alone grants no tenant access.
  - The development database stays separate from the disposable test database.
- **Acceptance (observable):**
  - Clean local start.
  - All core models map to v0.2.
  - Tests use at least two organizations and multiple events.
  - One tenant cannot read or write another's data.
  - Missing tenant context is denied.
  - An event photographer has no billing or roster rights.
  - No superuser credentials appear in API settings.
  - CI passes.
  - The six original SQL test suites stay reproducible.
  - The development database is separate from the validated test database.

## Phase 2: organizer and event workspace
- **Capabilities delivered:** organizers and photographers work in one web dashboard:
  - Platform admins approve organizations.
  - Organizers invite staff and assign them to events.
  - Organizers create and brand events, with races and checkpoints.
  - Organizers import and validate the registration roster.
  - Organizers publish events and set photo prices.
  - Usage and allowance are visible.
  - Platform admins get initial operational views.
- **Requirements satisfied:**
  - FR-ORG-01 to FR-ORG-05.
  - FR-ORG-07: usage and allowance visibility.
  - FR-PUB-01 and FR-PUB-02: published-event directory.
  - FR-PAY-02: price configuration interface.
  - FR-BIL-01 to FR-BIL-03: allowance and overage visibility.
  - FR-OPS-01: initial admin views.
  - SRS §6.2: roster CSV contract.
  - NFR-SEC-01.
- **Dependencies:** Phase 1. Schema-owner decisions on organization approval state, event branding/races/checkpoints, the roster error report and public organizer name (gap report S4–S9, as needed).
- **Technical work:**
  - Next.js application shell.
  - Organizer and photographer permissions within one dashboard.
  - Organization onboarding and approval, membership, and event assignment.
  - Event branding, details, races and checkpoints.
  - Registration CSV upload, preview, errors and commit.
  - Bib uniqueness across the event.
  - Event status and publication.
  - Pricing interface and basic usage visibility.
  - Initial platform-admin views.
- **Security and business constraints:**
  - Photographers are limited to uploads for their assigned events, with no roster or commerce access.
  - Bibs are text and preserve leading zeros.
  - No real participant contact data in fixtures.
  - Organizers keep 100% of photo sales, and pricing rates stay open (SRS §2).
- **Acceptance (observable):**
  - An organizer creates two separate events.
  - A photographer can reach assigned-event uploads but not roster or commerce.
  - An invalid CSV is reported without partial corruption.
  - A duplicate bib within an event is rejected.
  - The public directory shows published events only.
  - Cross-tenant API negative tests pass.

## Phase 3: bulk photo ingestion and AI processing
- **Capabilities delivered:**
  - Photographers upload large photo sets directly to private storage.
  - The platform validates and deduplicates them, then creates watermarked thumbnails and previews and extracts metadata.
  - It detects bib numbers by OCR and, where authorized, indexes faces per event.
  - It keeps immutable detection evidence.
  - Organizers review, correct and approve matches, and watch pipeline progress and usage.
- **Requirements satisfied:**
  - FR-UPL-01 to FR-UPL-07.
  - FR-AI-01 and FR-AI-02.
  - FR-ORG-06: publish or hide photos.
  - FR-ORG-07: progress and errors.
  - FR-BIL-02: unique accepted photos.
  - FR-OPS-02: dead-letter review and safe retry.
  - NFR-REL-01, NFR-SEC-04 and NFR-PER-02 (benchmark).
- **Dependencies:** Phase 2, which provides events, staff, assignments and roster. Recognition benchmark data within documented authorization. Decisions on photo deletion (S10).
- **Technical work:**
  - Private S3 original upload flow, checksums and dedupe, bulk sessions, and a storage adapter.
  - SQS with a dead-letter queue (DLQ).
  - Lambda stages for validation, watermarked variants and metadata.
  - Processing versions, retries, leases and recovery.
  - Rekognition `DetectText` bib OCR.
  - Gated per-event face indexing and search development.
  - Corrected bibs and candidate/approved/rejected match review.
  - Usage ledger and organizer pipeline dashboard.
- **Security and business constraints:**
  - Originals never leave private storage.
  - Face indexing only where event authorization and database gates allow; no flag bypasses them.
  - Real data only within Sports in Pakistan's documented permitted scope.
  - Duplicate uploads are never billed twice.
  - Rekognition is a benchmark candidate, not an accuracy guarantee (SRS §2).
- **Acceptance (observable):**
  - 1,000–2,000 authorized labeled images benchmarked for precision, recall and cost.
  - Corrupt input and replayed notifications are handled.
  - No original leaks into a preview.
  - A partial job failure is recoverable.
  - Photo counts and usage are deduplicated.
  - No Rekognition collection is referenced across events.
  - A preliminary approach for 10k–50k photos is measured.

## Phase 4: participant discovery and core product proof
- **Capabilities delivered:**
  - Public event pages.
  - A participant proves their registration with bib, email and a Magic Link.
  - They then browse a mobile-friendly, personal, watermarked gallery of bib matches and reviewed face matches, with a clear no-results and support route.
  - Optional selfie search with separate consent and verified identity binding.
  - Withdrawal and deletion requests.
- **Requirements satisfied:**
  - FR-PUB-03: gallery status.
  - FR-AUT-01 to FR-AUT-06.
  - FR-AI-03 to FR-AI-07.
  - FR-GAL-01 and FR-GAL-02.
  - FR-OPS-04: withdrawal and deletion requests.
  - NFR-SEC-02, NFR-SEC-05, NFR-UX-01, NFR-UX-02 and NFR-PER-01.
- **Dependencies:**
  - Phase 3: approved matches and previews.
  - The participant identity decisions, S1 and S6.
  - The biometric policy decisions, SRS D-02 and D-03. Face features stay disabled until they are approved.
- **Technical work:**
  - Public event pages.
  - Bib/email Magic Link: no enumeration, one-use expiry, secure session cookies and rate control.
  - Paginated personal gallery.
  - Merge and dedupe of bib and reviewed face matches.
  - No-results and support fallback.
  - Optional authorized selfie enrollment and search.
  - Withdrawal and deletion request flow.
  - Accessible UX.
- **Security and business constraints:**
  - A bib or face match never proves identity.
  - Sessions are server-bound to event and registration.
  - Search selfies are ephemeral, under an approved retention rule.
  - Unverified face matches are never auto-released (D-03). Revised 7 December 2026 by the owner: strong selfie matches for a signed-in, consented participant are released without staff review.
- **Acceptance: the core MVP gate (observable):**
  - Demonstrate end to end, on a real authorized pilot sample: organizer upload → asynchronous processing → corrected and approved match → verified participant login → protected personal gallery.
  - Two-tenant negative tests.
  - Genuine bib-search metrics.
  - Face false-positive review.
  - An unauthorized-selfie test.
  - No original access.
  - Graceful no-match behaviour.
  - Do not move to payments just because a page renders.

## Phase 5: commerce (purchases, downloads, financial controls)
- **Capabilities delivered:**
  - Organizers set single-photo and all-event package prices.
  - Participants buy through the organizer's merchant integration, then download clean originals through short-lived signed links.
  - Refunds and duplicate payments are handled consistently.
  - Platform invoices stay separate from organizer sales.
- **Requirements satisfied:**
  - FR-GAL-03 to FR-GAL-05.
  - FR-PAY-01 to FR-PAY-07. FR-PAY-03 is conditional on an approved gateway.
  - FR-BIL-04.
  - NFR-SEC-03 and NFR-REL-02.
- **Dependencies:**
  - The Phase 4 core MVP gate.
  - The payment provider decision (SRS D-01, payment gate).
  - The download period and package rules (D-08).
  - Pricing tiers (D-04).
- **Technical work:**
  - Price configuration, packages, order-line price snapshots and checkout states.
  - An optional free or prepaid test mode before the provider is chosen.
  - A merchant-provider adapter.
  - Cryptographic webhook verification and reconciliation.
  - Captured-payment and refund consistency.
  - Purchase entitlements, signed HD delivery and download audit.
  - Usage-based platform invoices.
- **Security and business constraints:**
  - Only a verified provider callback creates entitlements.
  - The platform takes no commission on organizer sales.
  - A real paid checkout needs an approved gateway and refund rules.
- **Acceptance (observable):**
  - A spoofed success page grants no access.
  - Duplicate webhooks have one effect.
  - Amount, currency, merchant and order stay consistent.
  - Unrelated and over-cap refunds fail.
  - A full refund revokes the relevant grants.
  - Cross-tenant purchase and download are denied.
  - Clean originals download only for entitled personal matches.

## Phase 6: production hardening and launch
- **Capabilities delivered:** Marathon Photo running in production on AWS at event scale, with monitoring, recovery and an operational handover, ready for the pilot event.
- **Requirements satisfied:**
  - NFR-REL-03, NFR-OBS-01, NFR-CST-01 and NFR-PRV-01.
  - NFR-PER-01 and NFR-PER-02 validated at scale.
  - The SRS §8 release gates.
- **Dependencies:**
  - Phases 1–5.
  - Production AWS approval: account, MFA, budget, IAM, network and cost review.
  - Region and RDS decisions (D-05).
  - An agreed biometric policy.
  - Approved merchant terms for live paid operation.
- **Technical work:**
  - An AWS CDK environment and ECR image builds.
  - ECS Fargate behind ALB/WAF.
  - Private RDS PostgreSQL.
  - S3 with CloudFront.
  - SQS and Lambda.
  - Cognito, SES and Rekognition.
  - IAM, Secrets Manager and KMS.
  - Amplify for the web app.
  - GitHub Actions OIDC CI/CD.
  - Budgets, monitoring, alarms, backup and restore, and runbooks.
  - Benchmarks for performance, concurrency, consent-revocation races, failure injection and cost.
- **Security and business constraints:**
  - No public database and no unprotected originals.
  - Production changes only with explicit approval.
  - Launch only when the blockers are resolved.
- **Acceptance (observable):**
  - Effective roles are checked.
  - Real RLS service-role tests pass.
  - An event-scale rehearsal (about 50k photos and 10k registrations) runs with monitored queues and DLQs.
  - A backup and restore exercise is completed.
  - Operational handover is done.
  - The biometric policy is agreed.
  - Merchant terms are approved for live paid operation.

---

## Cross-cutting requirements (every phase that touches them)
- **FR-OPS-03:** audit events for permissions, photo removal, manual matches, refunds and deletion.
- **NFR-SEC-01:** tenant negative tests.
- **AGENTS.md:** the mandatory invariants.

## Not yet mapped (owner to assign in P0-006; not dropped)
- FR-PUB-04: organizer-facing product, contact, pricing and policy pages.
- P1-priority items: FR-PUB-05, FR-ORG-08, FR-UPL-08, FR-AUT-07, FR-AI-08, FR-AI-09, FR-GAL-06, FR-GAL-07, FR-PAY-08, FR-BIL-05 and FR-OPS-05.

## Decisions deferred by Shaheer until the core workflow is proven (handover)
- **Payments:** the exact payment gateway and organizer merchant onboarding.
- **Biometrics:** the final consent copy, retention durations, the guardian process and the provider deletion SLA. Do not bypass the existing consent gates while these are deferred.
- **Pricing and production:** final pricing tiers and overage rates, and production tuning. Use labeled examples in fixtures only.

## Operating rule
- **Scope:** keep each phase bounded, tested and demonstrated.
- **Schema:** do not make speculative schema changes where v0.2 already enforces the invariant. Propose any change as reviewed, versioned SQL with a database test and updated architecture and API docs.
- **Sensitive files:** never send participant photos, registration exports, selfies, access keys or passwords through ordinary project files.
- **Completion:** each phase needs implementation, automated tests, a demo against its acceptance criteria and concise change and risk notes. Build success or a static UI is not completion.
