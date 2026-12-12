# Marathon Photo project instructions

Read this file before changing the project. Claude Code imports it through CLAUDE.md.

## Sources and status
1. Explicit project-owner decisions in the active conversation.
2. SRS v1.0 in docs/requirements/ and approved schema decisions in docs/database/schema-decisions.md.
3. Frozen docs/database/marathon_photo_schema_v0_2.sql and its original six SQL suites.
4. docs/architecture/current-architecture.md and docs/api/marathon_photo_openapi_v0_2.yaml.
5. docs/exec-plans/phase-delivery-plan.md, docs/roadmap.md and engineering guidance.
Handover originals are historical evidence; v0.1 SQL/API and Django architecture are superseded.
The project owner confirmed Phases 0 and 1 complete on 17 November 2026 and Phase 2 complete on 19 November 2026. The project owner (nabilazahraa) confirmed Phase 3 exited on 7 December 2026 (active conversation). Current work is Phases 4-6 on the fast track below (7-11 December 2026).
Project lead: Shaheer Tariq. Historical API and interim schema owner for Phases 0-2: nabilazahraa.
Phase 3 ownership: Shaheer Tariq held Phase 3 ownership from 20 November 2026. On 22 November 2026 (active conversation) nabilazahraa took over Phase 3 implementation ownership, API/schema decision responsibility, review coordination and final human approvals; Shaheer Tariq remains project lead. Phase 3 decisions and approvals recorded before 22 November stand until nabilazahraa revises them. This record overrides older Phase 3 task human_owner fields. See docs/exec-plans/phase-3-governance.md.
Phases 4-6: nabilazahraa is owner; see "Phases 4-6 fast track" below, which overrides the review tiers in "Delivery and approvals" for P4-P6 tasks only.

## Mandatory invariants
- Authenticate staff with a verified Cognito subject, then check active user, organization, membership and event assignment. A JWT or client organization selector alone grants no rights.
- Set marathon.organization_id with set_config(..., true) in the same transaction as tenant queries. Missing context must deny reads and writes. Recheck active membership under RLS.
- API database credentials must be separate LOGIN principals with only their intended NOLOGIN group. Reject superuser, owner, CREATEROLE, CREATEDB and BYPASSRLS credentials and unrelated inherited roles.
- RLS separates organizations; application authorization must also separate events. Photographers have only assigned-event metadata/upload rights, no roster, match review or billing rights.
- Preserve schema v0.2 and baseline tests byte for byte. Changes go in reviewed numbered SQL migrations through Alembic; never use create_all, drop_all or autogenerate.
- Isolate disposable marathon_photo_test_* databases from marathon_photo_dev. Never run destructive tests on development or production.
- Participant scope comes from a verified signed locator and live server session bound to event and registration. Bibs and face matches never authenticate anyone.
- The synthetic participant adapter remains a test-only stub. Never expose a route minting sessions from client identity fields. Production participant login is an emailed one-time code through SES with abuse controls, built in P4-001 (owner decision, 7 December 2026, replacing Magic Link); until it merges there is no production login.
- Originals, object keys, participant data, cookies, tokens, credentials and SQL errors must not appear in logs, errors, fixtures or commits. Use synthetic .invalid addresses in new fixtures.
- Biometrics remain disabled until applicable authorization, consent, identity binding, retention and deletion gates are met. Payments require provider verification before entitlement creation.
- No production changes, real participant datasets, outbound messages or live payments without explicit authorization.

## Delivery and approvals
Keep phase scope bounded. Use tasks/P<n>-NNN.yaml to record dependencies, implementation paths, verification and remaining evidence. Do not claim a phase complete from build success alone.
Seven approval gates: schema_or_security_invariant, product_scope, production_aws, real_participant_data, biometric_policy, payment_provider, retention_deletion. The first two may be reviewed by an independent planner/reviewer/QA; the remaining gates require the project owner. Never fabricate an approval.
For Phases 3-6, nabilazahraa is the project-owner authority for owner-only gates and final human approval. Ownership does not grant any gate approval: record each applicable decision separately, including production_aws before either CDK bootstrap or deployment. AWS CLI authentication, an account/region selection and a budget request are not deployment approval.
Routine changes need checks and human review; substantive changes also need independent review and focused QA; protected schema/security changes need independent review and full QA. An implementing session cannot approve itself. Record outstanding review honestly. Do not delegate unless the user or an existing applicable instruction requests it.
nabilazahraa coordinates/receives the independent reviews and QA and may give final human approval after the required evidence exists. If she implements work, her review of that work is not its independent security review or independent QA; obtain those from a separate reviewer/QA. An implementing agent/session cannot supply its own independent approval. Owner decision (nabilazahraa, 22 November 2026), an explicit exception to the previous sentence: for Phase 3, review and QA by a fresh AI subagent that did not write or edit the change counts as its independent security review/QA, whoever implemented it, including Shaheer Tariq's PRs and work by a session acting for nabilazahraa. Record it as AI review/QA with the change, head SHA, reviewer prompt and report. Owner-only gates and final exact-head human approval still need nabilazahraa. All task release gates, hosted CI and exact-head approval requirements remain in force.
Never commit to main. Use task/<ID>-<slug> or chore/<slug> when commits are requested; prefix task commits with their ID. Never merge a PR. Human approval must reference the exact head SHA, and substantive later changes invalidate it. Do not push or open PRs unless requested for this workspace.

## Phases 4-6 fast track (owner decisions, nabilazahraa, 7 December 2026)
Full record, task list and day plan: docs/exec-plans/p4-p6-fast-track.md. Goal: a complete product by 11 December 2026 on the hosted development stack, then a real pilot. Applies to P4, P5 and P6 tasks only; the mandatory invariants above are unchanged except the participant-login bullet, reworded for email OTP by owner decision.

Approach:
- One task per vertical slice (API, web and tests in one PR), tasks/P4-001..007, P5-001..005, P6-001..006. No sub-task or per-review inspection records; the PR description is the evidence record. Owner gate decisions are still recorded separately: the task's `approvals_required` plus the owner's dated decision.
- Each task file names its `assignee`: Claude (nabilazahraa's sessions) or Codex (Shaheer Tariq's sessions). A task and its branch belong to one tool. Do not edit another tool's task branch or owned paths; ask that track for the change.
- Review once per PR at its final head, by a fresh subagent of the same tool that did not write or edit the change (the 22 November owner rule): Claude subagents review Claude's PRs, Codex subagents review Codex's. Protected slices (participant login and sessions, biometrics, payment webhook, merchant accounts, entitlements and downloads, migrations and RLS, production stack, deploy roles and edge rules) get a security review plus QA; other slices need hosted CI and /code-review or the Codex equivalent. Fixes land in the same PR and only the delta is re-reviewed; the last report names the final head. No cross-tool review.
- Every PR needs an exact-head approval from nabilazahraa or Shaheer Tariq (owner decision, 7 December 2026: either may approve and merge any P4-P6 PR, whichever tool wrote it). No tool approves or merges.

Parallel tracks (each in its own git worktree, branch task/<ID>-<slug> from main, rebased on main each morning):
- A Participant, Claude: P4-001, P4-002, P4-004, P4-007, P4-005. Owns participant API code, participant web pages and the upload fixes.
- B Face, Claude: P4-003. Owns worker and face code.
- C Commerce, Claude: P5-001, P5-002, P5-003, P5-005. Owns commerce API code and checkout pages.
- D Operations, Codex: P4-006, P6-001, P6-002, P6-004, P6-006, P5-007 (download role, added 9 Dec 2026; nabilazahraa names the tool). Owns infra/, .github/ and runbooks.
- E Invoices and tests, Codex: P5-004, P6-005. Owns invoice code, admin invoice pages and e2e tests.
- F Acceptance, Claude: P6-003. Runs after every other task except the pilot.

Sequencing:
1. Shared contract first: Claude defines API paths, a block of migration numbers per track and the participant-session interface; it merges to main before any track branches.
2. P4-001 merges first among product tasks. Until then tracks B and C code against the test-only session stub; P4-003 does photo indexing first, selfie search after P4-001 and the gallery merge after P4-002.
3. Then P4-002 -> P4-004; P5-001 -> P5-002 -> P5-003 -> P5-005; P6-001 -> P6-002 -> P6-006. A migration's parent is the head on main at its last rebase; reserved numbers are identifiers, not a merge order.
4. Deployments to the hosted development stack are one at a time, after merge, each on a recorded `production_aws` decision for that deployment from nabilazahraa or Shaheer Tariq (as in Phase 3).
5. Last: P6-004 throughput run, P6-003 acceptance using the P6-005 suite, then the P4-005 real pilot (which also needs P4-006 and P4-007).

Decisions in force: selfie face search is in Phase 4 scope and is built now; the "Unresolved" list in docs/database/biometric_data_lifecycle.md does not block building it, and that document's consent and deletion design still applies. The owner recorded her `biometric_policy` and `retention_deletion` decisions on 7 December 2026 (values in the fast-track record): selfies deleted within 24 hours, event face data at gallery close or 90 days, no age limit, and strong face matches shown right away with no staff review of face matches (revising decision #10 and D-03 for face matches). On 12 December 2026 (active conversation) she removed staff review of bib matches too, for a number read on a person in the photo, with no OCR confidence floor; numbers read off a person (banners, signs, other background) keep staff review, and runners may hide any photo shown without staff approval (P4-012). She also overrode the remaining items of that "Unresolved" list: they need not be decided before the pilot or production launch. As an implementation default, face search stays off for each event until the organizer's attestation is recorded. Participant identity is the roster email; login is email OTP through SES. The real pilot is approved (`real_participant_data`); the owner holds the dataset details and they stay out of the repository. The payment provider is named later; build against the adapter's test mode, which never runs outside test or an explicitly flagged development stack, and do not ask until the real integration is next. Approvals for P4-P6 (owner decision, 7 December 2026): Shaheer Tariq may give PR approvals, hosted development stack deployment decisions and the throughput-run spend approval as well as nabilazahraa. Still needing nabilazahraa herself: production bootstrap or deployment, live payments, real participant data and biometric policy.

## Stack and commands
Python 3.13, uv 0.9.10, FastAPI, Pydantic 2, SQLAlchemy 2, psycopg 3, PostgreSQL 17. The Phase 2 web dashboard lives in apps/web (Next.js); see its task record before scaffolding. Lock Python dependencies in apps/api/uv.lock.
From apps/api: uv sync --locked; uv run ruff format --check .; uv run ruff check .; uv run mypy --strict src; uv run pytest -q.
From root: python3 scripts/check_repo.py. See README.md for database bootstrap, migrations, full verification and local startup. Data-access tests require real PostgreSQL, never SQLite or mocked query results.
