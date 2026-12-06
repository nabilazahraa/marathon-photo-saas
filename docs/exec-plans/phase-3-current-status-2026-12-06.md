# Phase 3 status and remaining execution plan — 6 December 2026

**Subsequent owner update:** P3-021 approved and PR #61 merged at `406fc78292f6d92500c3cfee6622ef241bf1236c`; P3-019/020 also merged, live benchmarks outstanding. Their earlier source-status rows below are historical. See the [consolidated Stage 3 plan and updated blockers](p3-stage3-consolidated-plan-2026-12-06.md). Stage 1/2 acceptance remains unchanged.

Phase 3 remains in progress. **Stages 1 and 2 are accepted for restricted synthetic development.** This records the owner's latest acceptance instruction and the minimal Stage 2 readback; it does not declare Phase 3 exit, operational recovery readiness or production acceptance. Nabilazahraa retains Phase 3 owner authority; Shaheer Tariq remains project lead, per [governance](phase-3-governance.md).

## Accepted evidence and boundaries

[Stage 1 acceptance](../../tasks/P3-STAGE1-ACCEPTANCE.yaml) retains platform administration, organizer onboarding, event/race creation, roster import, photographer onboarding, five private original JPEG uploads and batch sealing, pricing, event publishing and public discovery. All 57 hosted authorization/isolation checks passed; both isolation events remain draft. Processing of the queued images was not accepted. Completed tests were not repeated.

[Stage 2 acceptance](../../tasks/P3-STAGE2-ACCEPTANCE.yaml) adds owner-confirmed hosted administrator/organizer authentication, dashboards, refresh persistence and existing application functionality at `https://marathon-photo-dev-web.amplify.app`.

Minimal read-only verification completed at `2026-12-06T07:23:19.877876Z`:

| Requested check | Result |
|---|---|
| Final Amplify deployment | PASS: `u2m95c9uz3` SUCCEEDED; production ENVIRONMENT alias routes 100% to it. |
| Persistent sessions | PASS: runtime selects DynamoDB table `marathon-photo-dev-web-auth`; table ACTIVE, KMS SSE enabled; TTL enabled on `ttl`. |
| Application encryption | PASS: runtime binds the expected enabled symmetric envelope CMK `a03d1023-5d2f-4482-a0ad-696d0cfa4e51`. Table SSE uses a separate AWS-managed KMS key. |
| Runtime retention | PASS: production runtime log group has seven-day retention. |
| Existing backend | PASS: `/health/live` and `/health/ready` both HTTP 200. |

Private metadata evidence: `.storage/stage2-gen3-20261205/acceptance-read-only-20261206T072303401223Z/`. Its `checks.json` SHA-256 is `3039aaecd18dce8f1b6a39e17b0665a06eb310fa5dfed456c76ebc1c4742bec2`. No session items, secret payloads, log events or original objects were read. This verifies storage configuration, not expiry/invalidation behavior. No AWS resources were modified.

Released frontend commit: `3e4a99439c325b29f02a1e95532b53c2e69937be`; successful hosted CI run `47574120396`; final source manifest SHA-256 `a12b4d8043e1d6060e18233f6f30b3c1403610d59e2e36c55146ac1be2d0bb78`. Historical manifests and release evidence remain unchanged. Documentation acceptance is not a replacement exact-head release approval.

## Remaining task status and dependencies

The source status column preserves task-file labels. `implemented` is not a claim of final hosted acceptance. Old deployment/CI/approval entries must be reconciled against later receipts before treating them as outstanding; no repeat audit or reimplementation is requested here. Phase 2 dependencies are already accepted at phase level. Each numbered task links to its detailed acceptance and evidence requirements.

| Task | Source status | Recorded dependencies | Current disposition / remaining work |
|---|---|---|---|
| [P3-000](../../tasks/P3-000.yaml) Planning | implemented | — | Planning exists; no new implementation needed. Historical exact-head release requirements remain with their releases. |
| [P3-001](../../tasks/P3-001.yaml) Decisions | implemented | 000 | Owner decisions #1–27 retained. Dataset record #22 and operation-specific approvals still required for the real benchmark. |
| [P3-002](../../tasks/P3-002.yaml) AWS infrastructure | implemented | 001 | Existing restricted development backend/frontend deployed. Restore, snapshot/F2 and outstanding operational evidence remain; no infrastructure reprovisioning needed. |
| [P3-003](../../tasks/P3-003.yaml) Worker principal/grants | implemented | 001; P2-008, P2-010 | Hosted initialization through migration 0016 complete. Retain principal/RLS restrictions; remaining worker-grant disposition tracked with 023. |
| [P3-004](../../tasks/P3-004.yaml) Private storage | implemented | 001 | Original upload path accepted in Stage 1. Processed variants/preview path still needs hosted acceptance. |
| [P3-005](../../tasks/P3-005.yaml) Queue/worker | implemented | 003 | Dispatch verified; consumption disabled. Hosted leases, retries, idempotence, partial failure and dead-letter recovery remain. Preserve recorded follow-up fixes; reconcile their release evidence rather than repeating QA. |
| [P3-006](../../tasks/P3-006.yaml) Upload workflow | implemented | 003, 004; P2-008 | Synthetic ingestion/window accepted in Stage 1; hosted frontend upload retest deferred to final acceptance. |
| [P3-007](../../tasks/P3-007.yaml) Validation/dedupe/usage | implemented | 005, 006; P2-011 | No live processing acceptance. Resolve/disposition remaining activation findings, including concurrency and lease-bound writes with 023; prove deduplicated usage. |
| [P3-008](../../tasks/P3-008.yaml) Watermarked variants | implemented | 007 | Before enabling previews, close recorded font/fallback and decoder-memory/package-load findings or obtain applicable explicit disposition. Verify private, metadata-stripped variants. |
| [P3-009](../../tasks/P3-009.yaml) Bib OCR/roster | implemented | 007; P2-010 | Hosted DetectText, roster/rematch and recovery evidence outstanding; accuracy benchmark is 019. Migration 0015 is already included in hosted 0016 initialization. |
| [P3-010](../../tasks/P3-010.yaml) Lifecycle/cleanup | implemented | 007 | Hosted expired/partial/replayed upload cleanup proof remains; cleanup processing stays disabled pending separate approval. |
| [P3-011](../../tasks/P3-011.yaml) Match review/correction | implemented | 009 | Needs processed-photo fixtures and hosted review/correction demonstration. |
| [P3-012](../../tasks/P3-012.yaml) Photo publish/hide | implemented | 008 | Processed-photo publication/privacy evidence remains. Stage 1 event publishing is separate. |
| [P3-013](../../tasks/P3-013.yaml) Progress/usage | implemented | 008, 009, 010; P2-011 | Upload/validating counters observed; processed-stage transitions and deduplicated totals remain. |
| [P3-014](../../tasks/P3-014.yaml) Failed-job/retry API | implemented | 005 | Needs controlled failed-job fixture and hosted bounded retry evidence. |
| [P3-015](../../tasks/P3-015.yaml) Synthetic face adapter | implemented | 007 | Synthetic-only isolation acceptance remains in exit scope. Real biometric indexing stays disabled; no real-biometric activation needed to complete this task. |
| [P3-016](../../tasks/P3-016.yaml) Photographer upload UI | implemented | 006, 007; P2-016 | Existing browser-to-AWS ingestion passed. Hosted upload retest deferred to final acceptance. |
| [P3-017](../../tasks/P3-017.yaml) Organizer library/review UI | implemented | 011, 012, 013; P2-015 | Hosted dashboard access confirmed. Processed-photo review/publish journey remains; comprehensive hosted regression deferred. |
| [P3-018](../../tasks/P3-018.yaml) Admin failed-job UI | implemented | 014; P2-014 | Hosted admin dashboard access confirmed; controlled failure/retry journey remains for exit. |
| [P3-019](../../tasks/P3-019.yaml) OCR benchmark | planned | 009, 002 | Implement synthetic-tested harness; run on 1,000–2,000 consenting labeled images only after dataset/custody, AWS, real-data and retention/deletion approvals. Aggregate precision, recall, cost and deletion evidence required. |
| [P3-020](../../tasks/P3-020.yaml) Throughput | planned | 008, 009, 002 | Measure at least 10k synthetic images, failure recovery and costs; project 50k within six hours with explicit OCR quota assumptions. Separate bounded load/activation approval required. Full production-scale rehearsal remains Phase 6. |
| [P3-021](../../tasks/P3-021.yaml) Deletion | planned | 012, 003 | Implement audited tombstone and idempotent original/variant purge within 24h, hidden reads, photographer denial, retained usage and one-time admin reversal. #14/#15 retention decisions already approved; new security/schema deltas and live deletion operations need their applicable approvals. |
| [P3-022](../../tasks/P3-022.yaml) Phase exit | planned | 010, 015, 016, 017, 018, 019, 020, 021; P2-018 | Live SQS/Lambda end-to-end demo, negative/recovery evidence, API contract v0.5 reconciliation, runtime/demo runbooks and final owner acceptance. Includes the three newly deferred hosted test groups. |
| [P3-023](../../tasks/P3-023.yaml) Grant narrowing | implemented | 003, 007, 009, 015 | Hosted migration 0016 present. Task still records remaining database lease-binding limitation for worker photo/usage INSERT; establish exact-source disposition before worker activation. |
| [P3-024](../../tasks/P3-024.yaml) AWS blockers/CORS | approved | 002, 004, 007, 010, 023 | Existing exact-head approval retained. Original multipart/CORS requirements exercised in Stages 1/2; do not repeat them. Remaining concurrency, effective runtime/cleanup policy and security-alert delivery evidence is not closed by frontend acceptance. |

### Runtime and infrastructure support work

| Record | Recorded status/dependencies | Current disposition |
|---|---|---|
| [P3-INTEGRATION](../../tasks/P3-INTEGRATION.yaml) | implemented_pending_review; 002, 003, 004, 005 | Historical integration label; existing ingestion operational. Worker integration still needs activation-specific evidence. Reuse subsequent review/release records. |
| [P3-RUNTIME](../../tasks/P3-RUNTIME.yaml) | implemented_with_blockers; 002, 003, 004, 005, 006, 008, 009, 017, 024 | ECS/private RDS/original uploads and hosted sessions operational within accepted scopes. Disabled Lambda packaging/runtime and processing acceptance remain separate. |
| [P3-RUNTIME-ENDPOINTS](../../tasks/P3-RUNTIME-ENDPOINTS.yaml) | implemented_with_blockers; RUNTIME | Hosted HTTPS origin, callback and CORS configuration complete. Remaining runtime/production hardening is not implied by sign-in success. |
| Stage 1/2 setup, invitation, authorization and deployment records | Historical prepared/blocked labels exist | Successful owner-reported executions and receipts supersede the corresponding preparation blockers. No repeat bootstrap, identities, IAM, secret creation or deployment. Stage 1 IAM restoration receipt confirms boundary restored and temporary AdministratorAccess removed. |

Infrastructure MS records retain their historical labels and dependencies below. The [manual deployment amendment](p3-002-ms09-readiness/manual-deployment.md) is the bounded alternative to the proposed automated workflow. Do not make implementation of the deferred automation or MS08 a new product-completion prerequisite.

| P3-002 milestone | Recorded status | Dependencies (MS suffixes; all under P3-002) |
|---|---|---|
| [MS-02](../../tasks/P3-002-MS-02.yaml) | documented | P3-002 |
| [MS-03](../../tasks/P3-002-MS-03.yaml) | proposed | 02 |
| [MS-04](../../tasks/P3-002-MS-04.yaml) | in_review | 02, 03 |
| [MS-05](../../tasks/P3-002-MS-05.yaml) | in_review | 04 |
| [MS-06](../../tasks/P3-002-MS-06.yaml) | implemented_locally | 03, 04, 05 |
| [MS-07](../../tasks/P3-002-MS-07.yaml) | documentation_implemented_locally | 02, 03, 04, 05, 06 |
| [MS-07B](../../tasks/P3-002-MS-07B.yaml) | implemented_locally_independent_evidence_separate | 03, 06, 07 |
| [MS-08](../../tasks/P3-002-MS-08.yaml) | proposed; optional hardening deferred under manual path | 06, 07 |
| [MS-09](../../tasks/P3-002-MS-09.yaml) | local_implementation_pending_independent_review_and_owner_release | 03, 04, 05, 06, 07 |

Functional deployment does not close F2 snapshot/failed-create/replacement lifecycle proof, restore evidence, outstanding security/billing notification delivery, cost/credit monitoring and custody obligations. The accepted manual/shared-role path retains its documented limitations, distinct operator/verifier, change freeze, private evidence and exact-operation approvals; automated IR02/IR03 guarantees are not claimed. Restore/update/delete authority cannot be inferred from earlier CREATE approvals.

## Shortest remaining execution sequence

1. **Meet the RDS restoration deadline: 11 December 2026.** Prepare the smallest private, isolated restore drill, named operator/verifier, encrypted backup/custody and exact restore approval. After approval, validate restored schema, principals/RLS and application readiness without overwriting the current database. Cleanup of the restored target needs its own authorization. Shaheer is the proposed operator, not an approved assignment. This runs in parallel with local product work; it is not waived by either stage acceptance.
2. **Finish P3-021 locally and reconcile only worker activation blockers.** Reuse existing code and reviews for 005/007/008/023/024 and runtime packaging. Address actual remaining findings and required product decisions, with independent review/QA appropriate to changed code, hosted CI and exact-head owner approval. Do not rebuild/redeploy already accepted components without a necessary delta. Existing historical CI labels alone do not justify repeating completed QA.
3. **Prepare a separately approved bounded synthetic processing pilot.** Keep processing disabled until the exact worker code/configuration, cost bounds and activation operation are reviewed/approved. Reuse the five existing originals and synthetic event/roster first; add only fixtures needed for corrupt/replay/duplicate/partial-failure cases. Prove validation → dedupe → private variants → DetectText/roster → organizer review/correction/photo publication → usage, then controlled dead-letter/retry and cleanup. Use the synthetic face adapter only; do not enable real biometric processing. Close applicable runtime policy and notification/operational prerequisites before activation.
4. **Run 019 and 020 in parallel once the pilot is healthy and each scope is approved.** Prepare the benchmark harness on synthetic data while waiting for the owner's labeled dataset record/approvals. Run the real-data DetectText benchmark only after those gates; synthetic evidence alone does not complete 019. Execute the separately approved synthetic throughput/recovery measurement with quotas and cost limits.
5. **Complete P3-022 once 019/020/021 and the processing/recovery evidence are complete.** Perform one final hosted acceptance pass, including deferred comprehensive regression, hosted uploads and session invalidation/revocation; exercise new-route tenant/event isolation and the end-to-end product demo. Reconcile API/runbooks, retain review/CI/evidence, then obtain exact-head owner exit acceptance. No repeat of the already accepted 57-check suite is required before this final acceptance scope.

## Explicit deferrals and approval boundaries

- Comprehensive hosted regression, hosted upload retesting and session invalidation testing: **DEFERRED to final Phase 3 acceptance**, not passed by this record.
- Participant gallery placeholder: **DEFERRED**. Participant login and personal gallery are Phase 4; they are not a new Phase 3 dependency.
- Lambda processing remains disabled. This Stage 2 readback did not recheck disablement or activate processing. Queued ingestion is not completed validation/OCR acceptance.
- Real email delivery, payments, real biometric processing and production provisioning remain disabled/unapproved. Synthetic acceptance does not approve real data use.
- Retain all seven gate categories: schema/security invariant, product scope, production AWS operations, real participant data, biometric policy, payment provider, retention/deletion. Existing recorded decisions stand in their approved scope; new operations/deltas require applicable separate approvals. Independent review/QA, hosted CI and exact-head owner release requirements remain.
- Restricted development acceptance does not close full production hardening, scaling, backup/restore, security/cost notification delivery or the RDS deadline. No AWS mutation is authorized by this plan.
