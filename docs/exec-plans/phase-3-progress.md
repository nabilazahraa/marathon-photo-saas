# Phase 3: bulk photo ingestion and AI processing

**Status (6 December 2026):** Phase 3 remains in progress. Stages 1 and 2 are accepted for restricted synthetic development against the deployed AWS backend and hosted frontend. Phase 3 exit and production/recovery acceptance remain outstanding. See the [current task status, dependencies and shortest execution plan](phase-3-current-status-2026-12-06.md), [Stage 1 acceptance](../../tasks/P3-STAGE1-ACCEPTANCE.yaml) and [Stage 2 acceptance](../../tasks/P3-STAGE2-ACCEPTANCE.yaml). The RDS restoration deadline remains **11 December 2026**. The project owner confirmed Phase 2 complete on 19 November 2026 ([phase-2-progress.md](phase-2-progress.md)).
Scope and acceptance criteria are in [phase-delivery-plan.md](phase-delivery-plan.md#phase-3-bulk-photo-ingestion-and-ai-processing).

Latest source update: P3-019/020/021 are merged; live processing, restoration and benchmarks remain. See the [Stage 3 consolidated implementation/deployment plan](p3-stage3-consolidated-plan-2026-12-06.md).

`status: planned` means not started. `status: implemented` never means reviewed, merged or approved.

The dated records below preserve historical evidence. Current ownership is governed by the 22 November decision in [phase-3-governance.md](phase-3-governance.md): nabilazahraa owns Phase 3 implementation, review coordination and final human approvals; Shaheer Tariq remains project lead. Historical ownership and deployment-status statements below are superseded in that scope.

## Historical Phase 3 ownership (20 November 2026; superseded 22 November)

The active-conversation project ownership decision assigns Phase 3 implementation,
API/schema decisions, review coordination and final human approvals to **Shaheer
Tariq**; Nabila (`nabilazahraa`) will not participate in Phase 3. All 23 task owners
are updated. [The governance record](phase-3-governance.md) explains the authority,
the absence of an outgoing-owner consent requirement in the reviewed rules, and
the preserved approval boundaries. Shaheer must obtain separate independent
security review/QA for work he implements; hosted CI, exact-head human approval
and separately recorded `production_aws` approval are still required. No such
approval is granted by transferring ownership.

## Historical owner decisions (nabilazahraa, 18 November 2026)
- **Phase 3 exit is a working product:** a live end-to-end demo on a dev AWS stack (P3-022).
- **AWS stack built alongside the app** (P3-002, in slices with P3-004, P3-005 and P3-009). Deployment waits for recorded `production_aws` approval.
- **Face matching uses a synthetic recognizer only** (P3-015), so no `biometric_policy` approval is needed for it. Real face indexing stays disabled (AGENTS.md).
- **Participant login and personal gallery remain Phase 4.**
- **Upload window (19 Nov 2026, P3-001 #13):** events stay `published` and listed; a separate per-event upload window controls uploads.
- **Worker runtime (19 Nov 2026, P3-001 #23):** SQS triggers a Lambda worker in the dev account, as in the architecture; no local worker process.
- **Dev database (19 Nov 2026, P3-001 #27):** a dev RDS PostgreSQL 17 in the dev stack mirrors the current local database (same schema, migrations and principals).
- **Test data:** the owner reports a dataset from consenting participants. Its consent scope, storage, retention and deletion are recorded under `real_participant_data` before use (P3-001 #22). It never enters the repository.

All decisions #1–#27 in [P3-001](../../tasks/P3-001.yaml) were approved by the owner on 19 November 2026 and recorded in [schema-decisions.md](../database/schema-decisions.md#phase-3-decisions-p3-001).

## Backlog (build order)
Protected tasks use the P2-018 release gates (independent security review and full QA); substantive tasks need independent review and focused QA.

| Task | Delivery | Risk | Owner-only gates |
|---|---|---|---|
| P3-000 | Planning and backlog | routine | none |
| P3-001 | Phase 3 decisions | substantive | retention_deletion, production_aws |
| P3-002 | Dev AWS stack as code, built alongside | protected | production_aws (deploy) |
| P3-003 | Migration: worker principal, narrowed grants, bib rules | protected | none |
| P3-004 | Private object storage adapter | substantive | none |
| P3-005 | Queue adapter and worker runtime | substantive | none |
| P3-006 | Upload batches, multipart sessions, ingestion window | substantive | none |
| P3-007 | Validation, checksum dedupe, usage ledger | substantive | none |
| P3-008 | Thumbnail and watermarked preview stage (preview URL routes) | substantive | none |
| P3-009 | Bib OCR, format rules, roster validation | substantive | none |
| P3-010 | Batch lifecycle and abandoned-upload cleanup | substantive | none |
| P3-011 | Match review and bib correction API | substantive | none |
| P3-012 | Photo publication and hiding API | substantive | none |
| P3-013 | Organizer progress and usage warnings API | substantive | none |
| P3-014 | Admin failed-job review and retry API | protected | none |
| P3-015 | Face indexing with a synthetic recognizer | protected | none (owner decision) |
| P3-016 | Photographer bulk upload web view | substantive | none |
| P3-017 | Organizer photo library, review and dashboard | substantive | none |
| P3-018 | Admin failed jobs web view | substantive | none |
| P3-019 | Bib benchmark on the consenting dataset | protected | real_participant_data, production_aws, retention_deletion |
| P3-020 | 10k–50k throughput measurement | substantive | none |
| P3-021 | Photo deletion | protected | retention_deletion |
| P3-022 | Phase 3 exit: live demo, evidence, contract v0.5 | substantive | production_aws |
| P3-024 | Close production_aws review blockers (N1/N2, part binding, M1, cleanup IAM) | protected | none (precedes production_aws) |

## Critical path
P3-001 → P3-003 → P3-005 → P3-006 → P3-007 → P3-008 / P3-009 → P3-011 / P3-012 / P3-013 → P3-016 / P3-017 → P3-022.
P3-002 and P3-004 run alongside from P3-001.

## Open items
- P3-001 conditions: #22 dataset record before P3-019. The dev AWS account (#18) and region (#19) are in place, and us-east-1 is cleared for the consenting dataset (owner, 19 Nov 2026). No legal review of #15 is needed for now (owner, 19 Nov 2026).
- **Upload completion trigger (#24)** is approved in P3-001: authorized API completion enqueues validation, with no S3 notifications. Duplicate-completion/delivery evidence remains P3-005/P3-007 work.
- Migration numbering continues after the last merged migration (0009 on main), so Phase 3 starts at 0010.
- **Schedule risk:** the Phase 3 exit (P3-022) depends on owner-only gates: dataset approval for P3-019 (`real_participant_data`) and approval of #14/#15 for P3-021 (`retention_deletion`, now given).
- Backlog review: the owner judged the earlier independent review sufficient (19 Nov 2026); merge needs human approval on the exact head SHA.

## P3-002 local infrastructure (19 November 2026)

TypeScript CDK, assertion tests and credential-free CI synth are implemented in
`infra/`; the existing Phase 2 application and frozen SQL are unchanged. The
[stack runbook](../architecture/dev-aws-stack.md) describes private buckets,
queue/DLQ, private PostgreSQL 17, separate Secrets Manager LOGINs, least-privilege
roles, a disabled Lambda shell, alarms, budget, costs and teardown.

The [local verification report](p3-002-local-verification.md) records final checks
and blockers. The worker remains disabled pending P3-003/P3-004/P3-005/P3-009
integration and reviewed hosted database bootstrap. SNS subscriptions and live
delivery verification remain pending. Upstream CDK's moderate bundled minimatch
advisory is an open dependency review item. Independent security review, full QA,
hosted CI, exact-head human approval and separate `production_aws` approval have
not been supplied by this implementing session. The initial local-only work
performed no deployment or Git publishing; the later explicit review-publication
request authorizes task-branch commits/push and a draft PR only.

### Budget amendment (20 November 2026)

Shaheer Tariq requested increasing P3-001 #20 from USD 100 to **USD 150/month**.
The local P3-002 configuration now uses 50/80/100% alerts at **USD 75/120/150**;
all other infrastructure settings are preserved. The original 19 November approval
covered USD 100. The subsequent 20 November ownership decision transfers formal
budget acceptance and the owner-only `production_aws` decision to Shaheer; Nabila
confirmation is no longer required for Phase 3. Neither the budget request nor
the ownership transfer constitutes bootstrap or deployment approval.

### AWS readiness reported in the conversation (20 November 2026)

The user reports working CLI authentication with profile `marathon-dev` in
`us-east-1`, no `CDKToolkit` and no deployed infrastructure. The development account
ID remains outside tracked files under P3-001 #18. This governance-only turn makes
no AWS API calls; authentication and resource absence are user-reported readiness,
not independent verification or authority to bootstrap. All P3-002 release and
owner-only deployment gates remain outstanding.

### Governance verification (20 November 2026)

Repository/task-YAML/frozen baseline checks and `git diff --check` passed. A
structured comparison of all 23 task records confirms only ownership and the
explicit governance/decision evidence changed: risks, dependencies, acceptance,
allowed paths, statuses, verification commands and all approval/release-gate lists
are preserved. CDK source/test, package/lockfile and template hashes are unchanged;
the existing template retains USD 150 with USD 75/120/150 alerts and 71 resources.
See [local verification](p3-002-local-verification.md#phase-3-ownership-follow-up-20-november-2026).
No AWS command, bootstrap, deployment or Git publishing action was performed.

### Draft review preparation (20 November 2026)

The user subsequently authorized task-branch commits/push and a draft PR, selecting
Nabila's `main` for a P3-002-only diff. That base matches the worktree parent;
Shaheer's separate repository main is 58 commits behind and is left unchanged.
Final local checks passed: 13 CDK assertions/build/synth, six frozen SQL suites,
nine migration SQL suites, 768 Python tests plus 72 contract subtests, 130 web
tests/typecheck/build, lint/types and repository integrity. Candidate-file Gitleaks
scan found no leaks; disposable review databases/roles and cluster/log were removed.
The 13th assertion covers a pre-publication fix for narrowly scoped worker log
writing; all other USD 150 stack settings are unchanged. The bundled minimatch
advisory remains unresolved and [documented](../architecture/p3-002-dependency-advisory.md).
Hosted CI status belongs to the published head/PR. Independent security review,
full QA, exact-head human approval and `production_aws` remain separate gates;
neither publication nor local regression success supplies them. No merge or AWS
bootstrap/deployment is authorized.

### Security remediation of PR #13 (20 November 2026)

The user supplied the independent review of head `1e72a7ac`: **FAIL**, two High,
three Medium, no Critical. The review is preserved as the original verdict, not
overridden by implementation success. [The remediation record](p3-002-security-remediation.md)
maps F1-F5 to local changes, evidence and remaining manual actions.

Read-only GitHub queries confirm `main` is unprotected with no effective rules;
exact administrator settings are documented, not applied. An offline bootstrap
renderer now produces a restricted foundation/bootstrap proposal with reviewed
scope still pending. Four retained bucket/queue policies keep their TLS denies
on deletion/replacement. A required private approved destination and approval
reference configure one SNS subscription, and budget/topic/policy/subscription
are retained after teardown. Confirmation and service-specific delivery tests,
including initial independent account billing coverage, remain manual gates.

Clean locked install, strict TypeScript, 21 local tests, credential-free synth,
offline plan generation, repository/frozen-baseline checks and template lint
passed (one redundant CDK dependency warning). The application has 72 resources;
existing non-remediation infrastructure properties are unchanged. The bundle
still contains minimatch 10.2.6: fresh online audit has two moderate package
entries; a patched override is ineffective and npm's proposed downgrade adds high
findings. F5 remains unresolved without a patch or approved scoped exception.

The prior hosted CI success concerns the published old head only. At the initial
remediation pass these changes were uncommitted/unpublished as instructed. Independent
security re-review/full QA, new-head hosted CI, exact-head human approval and
separate `production_aws` approval remain required. No settings update, outbound
message, AWS call, commit, push, merge, bootstrap or deployment occurred.

### Remediation publication follow-up (20 November 2026)

The user subsequently authorized commit/push of that remediation and update of
draft PR #13, followed by new-head hosted CI monitoring. Repeated local checks
passed: clean locked install, strict TypeScript, 21 tests, credential-free synth,
offline plan rendering, semantic comparison and template lint (one known warning).
The moderate minimatch finding is still open; no risk exception is granted.
The original 19 files plus the requested
[deployment-readiness checklist](p3-002-deployment-readiness.md) are the 20-file
publication scope. Exact published SHA and observed CI status belong to PR #13.
The administrator handles branch protection separately. All independent/owner
approval and application integration gates remain, and no AWS change or merge
is authorized by publication.
