# Marathon Photo SaaS: current architecture decision

**Status:** selected direction; Phase 1 backend foundation complete (owner-confirmed 17 November 2026). Phase 2 complete (owner-confirmed 19 November 2026); Phase 3 is current. See `docs/exec-plans/phase-3-progress.md`.
**Source:** the handover decision of 16 November 2026 (original: [`docs/handover/ARCHITECTURE_CURRENT_FASTAPI.md`](../handover/ARCHITECTURE_CURRENT_FASTAPI.md)), plus later project-lead decisions recorded in AGENTS.md.

This document supersedes the Django/DRF and Django ORM passages in `docs/historical/marathon_photo_aws_architecture_v0_1.md`. It does not claim that any infrastructure has been deployed. The historical v0.1 schema and API are not authoritative over v0.2.

Phase 3 development endpoint amendment (owner decision, December 2026): use the
HTTP API default AWS HTTPS endpoint, VPC Link, internal ALB and private ECS tasks.
Stage 1 keeps Next.js/session storage on exactly `http://localhost:3000`; Stage 2
uses Amplify's generated HTTPS domain and the existing encrypted DynamoDB session
store. No custom domain/certificate, Amplify app or session table is needed for
Stage 1. PostgreSQL remains the sole business-data authority. See the
[scoped release sequence](../exec-plans/p3-generated-https-endpoints.md).

## Product boundary
- **One platform:** an independent, multi-organizer B2B2C SaaS. Sports in Pakistan is the proposed first pilot organizer, not the owner of the software.
- **One web app:** a Next.js app for public events, participants, a unified organizer/photographer dashboard, and restricted platform-admin pages.
- **Tenant data:** events, photos, participants, pricing and finance data are owned by each tenant. They are isolated in PostgreSQL using event and organization composite references, RLS and server authorization.
- **Initial scale:** about 10,000 runners and 50,000 event photos. The design targets smaller 10k events and future 50k-image events.

## Finalized stack and service responsibilities
| Layer | Decision | Role |
|---|---|---|
| Web | Next.js + TypeScript (planned); AWS Amplify Hosting (planned) | Responsive public, participant, organizer/photographer and admin experiences |
| Main backend | **FastAPI + Pydantic + SQLAlchemy 2.x on Python 3.13** (project-lead decision, 17 Nov 2026), containerized on **ECS Fargate** | Versioned REST API, business rules, identity verification, event permissions, financial state |
| API ingress | Development: default HTTPS HTTP API → VPC Link → internal HTTP ALB → private ECS | Public TLS terminates at API Gateway; FastAPI retains authentication and tenant/event authorization. Production edge/WAF acceptance is separate |
| Primary database | PostgreSQL 16+ (local target 17); Amazon RDS PostgreSQL in the cloud | Sole authoritative business-data source: one database, the `marathon` schema, v0.2 SQL plus reviewed migrations. DynamoDB is limited to ephemeral Stage 2 web authentication state |
| Staff identity | Amazon Cognito User Pools, through a JWT verification adapter | Staff login. The backend checks the subject against PostgreSQL memberships and event assignments |
| Participant login | Email Magic Link or code, with verified event and registration identity; Amazon SES planned | Single-use challenges and a short-lived session bound to event and registration. No public account enumeration |
| Photo storage | Private S3: originals, thumbnails/previews, roster imports, temporary permitted selfie/query objects | Direct uploads with presigned operations. No publicly accessible originals |
| Async processing | SQS + dead-letter queues + Lambda | Independent validation, metadata, thumbnail/preview, OCR and gated face processing, recovery jobs, retries and idempotency |
| Image/AI | Amazon Rekognition as the pilot benchmark candidate | Bib text detection and event-specific face indexing and search. Performance is to be measured |
| HD delivery | CloudFront or scoped signed delivery | Authorization-gated clean downloads after entitlement approval |
| Operations | CloudWatch, IAM, Secrets Manager, KMS, AWS Budgets, CDK, GitHub Actions OIDC | Visibility, least privilege, reproducible releases, spend safeguards |

**Phase 3 owner** (AGENTS.md, active-conversation decision of 20 November 2026):
Shaheer Tariq owns implementation, API/schema decisions, review coordination and
final human approvals. Nabila will not participate in Phase 3; her historical
Phases 0-2 ownership and decisions remain attributed to her. Independent security
review/QA, hosted CI, exact-head approval and owner-only `production_aws` approval
are preserved; see [Phase 3 governance](../exec-plans/phase-3-governance.md).

## Mandatory security invariants
1. **Identity and access:** every privileged action checks identity **and** active organization membership or event assignment.
2. **Tenant context:** never trust an organization ID supplied by the browser. Select the verified tenant on the server, open a database transaction, and run `SELECT set_config('marathon.organization_id', …, true)` before tenant-scoped queries. Missing context fails closed.
3. **Database roles:** production app connections are never the `postgres` superuser, the owner or a `BYPASSRLS` principal. Use scoped LOGIN roles mapped to the existing NOLOGIN groups, and measure pool reuse to prevent context leaking between requests.
4. **Participant challenge:** the bib/email challenge uses generic responses, short expiry, secure single-use token storage, rate controls and event-verified sessions. A bib is **not** a password.
5. **What participants see:** only approved matches and published previews enter participant galleries. HD originals require a paid, free or approved prepaid entitlement. External callback signatures are verified before any database transition.
6. **Biometrics:** face indexing of event photographs, participant identity enrollment and searching are **separate operations**. Communications consent never authorizes recognition. Withdrawn consent blocks new searches and triggers cleanup.
7. **Idempotency:** photo processing and finance event handlers are idempotent. Retries must not duplicate accepted photos, invoice usage, payments or entitlements.

## Data architecture
- **Schema size:** the handover reports that schema v0.2 has 38 tables, 37 of them with FORCE RLS, and 67 foreign keys.
- **Mapping:** map the existing schema with SQLAlchemy 2.x. Do not use destructive ORM autogeneration or ad-hoc DDL to reshape it.
- **Databases:** keep development and disposable test databases separate. The handover names the validated disposable database `marathon_photo_test_02`. It is not for development or production.

## Core sequence
1. Staff create the event and import the authoritative registration roster.
2. Staff upload originals directly to S3.
3. The API complete call rechecks the photographer assignment and enqueues validation to SQS (P3-001 #24); no S3 notifications. Lambda processes the photos, creates derivatives and runs detection, then writes versioned evidence to PostgreSQL.
4. The organizer reviews and publishes.
5. The participant proves their bib and email registration through a Magic Link, and gets an approved, watermarked gallery.
6. Later, a free, prepaid or provider-verified paid entitlement permits a short-lived HD download.

## Request paths
- **Interactive development:** Next.js → generated HTTPS HTTP API → private VPC Link/internal ALB → FastAPI → private PostgreSQL, with RLS and backend membership/event authorization. Photo parts go directly from the browser to private S3 using signed PUTs.
- **Photo:** private S3 upload → authorized API completion → SQS → Lambda stages → OCR and approved recognition → private variants and immutable evidence in PostgreSQL and S3.

## Deployment approach
- **Phase 1:** runs locally on PostgreSQL 17 with simulated external adapters.
- **Phase 3:** may use selected real AWS services in a non-production account for benchmarking. Do **not** defer all AI integration until Phase 6.
- **P3-002 local infrastructure:** TypeScript CDK in `infra/`, private original/preview buckets, SQS/DLQ, disabled Lambda shell, private PostgreSQL 17 RDS, Secrets Manager, IAM, alarms and USD 150/month warning budget (50/80/100% = USD 75/120/150). Shaheer Tariq requested this increase on 20 November 2026 and now owns the Phase 3 budget/deployment decision; separately recorded production_aws approval remains pending. See the [development stack runbook](dev-aws-stack.md). This has not been deployed or bootstrapped; runtime/storage/OCR and worker-grant integration remain P3-003/P3-004/P3-005/P3-009.
- **Phase 6:** creates and hardens the production service: ECR, ECS, ALB, RDS, private networking, Amplify, S3, SQS, Lambda and the rest. It adds infrastructure as code, observability, load testing, security and cost controls.
- **AWS account status:** an AWS account and `us-east-1` region selection exist, based on Shaheer's status updates in the handover. The resource inventory, MFA, budgets and effective IAM permissions have not been independently validated. Production AWS requires an account, MFA, budget, IAM, network and cost review, plus explicit approval.

## Deferred and gated
- **API contract:** Phase 0 reconciliation is complete. v0.2 is the preserved design baseline; v0.3 records the Phase 1 resolver success path. See `docs/api/phase-1-runtime.md` for the implemented subset.
- **Real data and face processing:** require verified written authorization and feature-specific consent, legal and operational controls.
- **Payments:** provider, settlement and refund decisions wait until core photo discovery is proven.

## Outstanding choices (not blockers for Phase 1)
- payment gateway, direct-to-organizer settlement and chargeback policy;
- final biometric policy text, retention, minors and deletion operating rules;
- photo-pricing tiers and allowances;
- concrete confidence thresholds;
- download cutoff;
- production cloud NAT, endpoints and RDS sizing (development choices are documented in P3-002);
- production operating budget (development is locally configured at USD 150/month per the 20 November 2026 requested amendment to P3-001 #20; owner confirmation pending);
- production region/data residency (development is us-east-1, approved under P3-001 #19; each real dataset still needs its own #22 evidence).

Do not present these as final or silently insert invented values.
