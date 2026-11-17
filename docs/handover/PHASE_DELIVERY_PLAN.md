# Marathon Photo SaaS - six-phase delivery plan

**Owner handover:** Shaheer Tariq -> interim implementer Nabila Zahra.  **Start:** Phase 1, not started.  **Source of truth:** current architecture decision + SRS v1.0 + database schema v0.2.  **Status:** a plan, not a statement that features exist.

## Phase 0 - documentation reconciliation before coding

- Mark Django/DRF and Django ORM references in legacy AWS architecture as superseded by FastAPI, SQLAlchemy 2.x and Pydantic.
- Reconcile the OpenAPI v0.1 contract against database v0.2 (including upload sessions, match review history, face search request/consent, finance entitlement scopes).
- Agree repository, Python/tool versions, formatting and test standards; name one API owner and one DB-schema owner.
- Exit: signed-off FastAPI architecture decision and v0.2-aligned API draft; explicit Phase 1 backlog.

## Phase 1 - secure API foundation

**Implement:** monorepo or coordinated repos; FastAPI application factory; route groups; settings/secrets patterns; Pydantic request/response models; SQLAlchemy 2.x mappings to **existing** v0.2 tables without destructive autogeneration; scoped PostgreSQL LOGIN roles and transaction-local RLS; Cognito JWT verification adapter; stub participant challenge/session adapter; health/readiness; structured logs, error format, tests and Docker dev setup.

**Acceptance:** clean local start; all core models map; at least two organizations and multiple events in tests; one tenant cannot view/write another; missing tenant context denies; event photographer lacks billing/roster rights; no superuser credentials in API settings; automated CI tests pass. The DB's original six SQL test scripts remain reproducible. Development DB is separate from validated disposable test DB.

## Phase 2 - organizer and event workspace

**Implement:** Next.js application shell; organizer and photographer permissions within one dashboard; organization onboarding/approval, membership and event assignment; event branding/details/races/checkpoints; registration CSV upload, preview, errors and commit; event-scoped bib uniqueness; event status/publication; event pricing interface and basic photo allowance/usage visibility; initial platform-admin operational views.

**Acceptance:** organizer creates two separate events; photographer can access assigned event uploads but not roster/commerce; invalid CSV is reported without partial corruption; duplicate event bib is rejected; public directory includes published events only; cross-tenant API negative tests pass.

## Phase 3 - bulk photo ingest and AI processing

**Implement:** S3 private original upload flow, image checksums/dedupe, bulk sessions, storage adapter; SQS + DLQ; Lambda processing stages, watermarked thumbnail/preview variants, metadata extraction, processing versions/retries/leases/failure recovery; Rekognition `DetectText` bib OCR and gated per-event face indexing/search development; immutable detection evidence, corrected bibs, approved/candidate/rejected match review; usage ledger and organizer pipeline dashboard.

**Acceptance:** 1,000-2,000 authorized labeled images benchmarked with precision/recall and cost; corrupt input and replayed notifications handled; no original leaked in preview; partial job failure recoverable; photo count/usage deduplicated; no cross-event Rekognition collection references; preliminary 10k-50k capacity approach measured. Real data use stays within Sports in Pakistan's documented permitted scope.

## Phase 4 - participant discovery and core proof

**Implement:** public event pages; bib/email Magic Link verification (no enumeration, one-use expiry, secure session cookies and rate control); paginated, mobile-friendly personalized watermarked gallery; merge/dedupe bib and reviewed face matches; clear no-results/support fallback; optional authorized selfie enrollment/search with separate consent and verified identity binding; withdrawal and deletion request flow; accessible UX.

**Acceptance / CORE MVP GATE:** demonstrate organizer upload -> asynchronous processing -> corrected/approved registration match -> verified participant login -> protected personal gallery using real authorized pilot sample. Show 2-tenant negative tests, genuine bib search metrics, face false-positive review, unauthorized selfie test, no original access, and graceful no-match behavior. Do not move to payments merely because a page renders.

## Phase 5 - purchases, downloads, financial controls

**Implement:** organizer price configuration, single-photo and all-event packages, order-line price snapshots, checkout states; optionally free/prepaid test mode to validate access before provider selection; merchant-provider integration chosen later; cryptographic webhook verification and reconciliation; captured-payment and refund consistency; purchase entitlements; signed HD delivery; download audit; usage-based platform invoices separate from organizer photo-sales funds.

**Acceptance:** success-page spoof does not grant access; duplicate webhooks have one effect; amounts/currency/merchant/order consistent; unrelated and over-cap refunds fail; full refund revokes relevant grants; cross-tenant purchase/download denied; clean originals downloadable only for entitled personal matches. Real paid checkout requires an approved gateway and commercial refund rules.

## Phase 6 - production deployment and release validation

**Implement:** AWS CDK environment, ECR image build, ECS Fargate behind ALB/WAF, RDS PostgreSQL private access, S3 + CloudFront, SQS/Lambda, Cognito/SES/Rekognition, IAM/Secrets Manager/KMS, Amplify web, GitHub Actions OIDC CI/CD, budgets, monitoring, alarms, backups/restore and runbooks. Benchmark performance, concurrency, consent revocation races, failure injections and cost.

**Acceptance:** no public database or unprotected originals; effective roles checked; real RLS service-role tests; event-scale rehearsal (~50k photos, ~10k registrations), monitored queues/DLQs; backup/restore exercise; operational handover; agreed biometric policy; approved merchant terms for live paid operations. Only launch when blockers are resolved.

## Decisions deferred by Shaheer until core workflow is proven

- Exact payment gateway and organizer merchant onboarding.
- Final participant biometric consent copy, retention durations, guardian process and external provider deletion SLA. **Do not bypass existing consent gates while deferred.**
- Final pricing tiers/overage rates and production deployment tuning; use labeled examples in fixtures only.

## Operating rule for Nabila

Keep each phase bounded, tested, and demonstrated. Do not make speculative schema changes when the v0.2 structure already enforces invariants. Propose any change via reviewed versioned SQL, a database test and updated architecture/API docs. Never send participant photos, registration exports, selfies, access keys or passwords through ordinary project handover files.

