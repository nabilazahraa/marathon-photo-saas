# Marathon Photo SaaS - current architecture decisions

**Updated for handover:** 16 November 2026. This supersedes Django/DRF framework passages in `marathon_photo_aws_architecture_v0_1.md`. It does not claim that infrastructure has been deployed.

## Product boundary

- One independent multi-organizer B2B2C SaaS platform; Sports in Pakistan is the proposed first pilot organizer, not the owner of the entire software.
- One Next.js web app for public events, participants, unified organizer/photographer dashboard, and restricted platform-admin pages.
- Tenant-owned event, photos, participants, pricing, and finance data, isolated in PostgreSQL using event/organization composite references, RLS, and server authorization.
- Initial scale: ~10,000 runners and ~50,000 event photos; target supports smaller 10k and future 50k-image events.

## Finalized stack and service responsibilities

| Layer | Decision | Role |
|---|---|---|
| Web | Next.js + TypeScript (planned), AWS Amplify Hosting (planned) | Responsive public, participant, organizer/photographer, and admin experiences |
| Main backend | **FastAPI (Python), SQLAlchemy 2.x**, Pydantic | Versioned REST API, business rules, identity verification, event permissions, financial state; containerized on **ECS Fargate** |
| API ingress | Application Load Balancer (ALB) + TLS; WAF for public protection | Direct route to ECS; API Gateway not required for MVP |
| Primary database | PostgreSQL 16+ / Amazon RDS PostgreSQL in cloud | Sole authoritative relational source of truth; v0.2 SQL schema; no DynamoDB/MongoDB |
| Staff identity | Amazon Cognito User Pools | Staff login; backend verifies subject against PostgreSQL memberships/event assignments |
| Participant login | Email Magic Link / code, with verified event+registration identity; Amazon SES planned | Single-use challenges and short-lived event/registration-bound participant session |
| Photo storage | S3 private originals, private thumbnails/previews and temporary permitted selfie/query objects | Direct uploads using presigned operations, no publicly accessible originals |
| Async processing | SQS + dead-letter queues + Lambda | Independent thumbnail/preview, OCR/face, recovery jobs, retry/idempotency |
| Image/AI | Amazon Rekognition as pilot benchmark candidate | Detect bib text and event-specific face indexing/search; performance to be measured |
| HD delivery | CloudFront or scoped signed delivery | Authorization-gated clean downloads after entitlement approval |
| Operations | CloudWatch, IAM, Secrets Manager, KMS, budgets, CDK, GitHub Actions OIDC | Visibility, least privilege, reproducible releases, spend safeguards |

## Mandatory security invariants

1. Identity **and** active organization membership/event assignment checked on every privileged action.
2. Never trust the organization ID supplied by a browser. Select the verified tenant on the server, open a DB transaction and `SELECT set_config('marathon.organization_id', ..., true)` before tenant-scoped queries.
3. Production app DB connections are never `postgres` superuser, owner or `BYPASSRLS` principals. Use scoped LOGIN roles mapped to the existing NOLOGIN groups; measure pool reuse to prevent cross-request context leakage.
4. Bib/email challenge uses generic responses, short expiry, secure single-use token storage, rate controls and event-verified sessions. A bib is **not** a password.
5. Only approved matches and published previews enter participant galleries; HD originals require paid, free or approved prepaid entitlement. External callback signatures are verified before DB transition.
6. Face indexing of event photographs, participant identity enrollment and searching are **separate operations**. Communications consent never authorizes recognition. Withdrawn consent blocks new searches and triggers cleanup.
7. Photo processing and finance event handlers are idempotent; retries must not duplicate accepted photos, invoice usage, payments or entitlements.

## Core sequence

Staff creates event and imports authoritative registration roster -> uploads originals direct to S3 -> object notifications to SQS -> Lambda processes/derives/detects -> writes versioned evidence to PostgreSQL -> organizer reviews and publishes -> participant proves bib+email registration via Magic Link -> gets approved watermarked gallery -> later free/prepaid or provider-verified paid entitlement permits short-lived HD download.

## Deployment approach

Phase 1 starts locally on PostgreSQL 17 and simulated external adapters. Phase 3 may exercise selected real AWS services in a nonproduction account for benchmark testing; do **not** defer all AI integration until Phase 6. Phase 6 creates/hardens the production service (ECR/ECS/ALB/RDS/private networking/Amplify/S3/SQS/Lambda etc.), infrastructure as code, observability, load testing, security and cost controls. An account and `us-east-1` region selection exist based on Shaheer's status updates; resource inventory, MFA, budgets and effective IAM permissions have not been independently validated.

## Outstanding choices (not blockers for Phase 1)

Payment gateway/direct-to-organizer settlement and chargeback policy; final biometric policy text/retention/minors/deletion operational rules; photo-pricing tiers/allowances; concrete confidence thresholds; download cutoff; cloud NAT/endpoints/RDS sizing; operational budget; region/data residency confirmation. Do not represent these as finalized or silently insert invented values.

