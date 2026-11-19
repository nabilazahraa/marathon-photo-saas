# Marathon Photo project instructions

Read this file before changing the project. Claude Code imports it through CLAUDE.md.

## Sources and status
1. Explicit project-owner decisions in the active conversation.
2. SRS v1.0 in docs/requirements/ and approved schema decisions in docs/database/schema-decisions.md.
3. Frozen docs/database/marathon_photo_schema_v0_2.sql and its original six SQL suites.
4. docs/architecture/current-architecture.md and docs/api/marathon_photo_openapi_v0_2.yaml.
5. docs/exec-plans/phase-delivery-plan.md, docs/roadmap.md and engineering guidance.
Handover originals are historical evidence; v0.1 SQL/API and Django architecture are superseded.
The project owner confirmed Phases 0 and 1 complete on 17 November 2026 and Phase 2 complete on 19 November 2026. Current work is Phase 3.
API and interim schema owner: nabilazahraa. Project lead: Shaheer Tariq.

## Mandatory invariants
- Authenticate staff with a verified Cognito subject, then check active user, organization, membership and event assignment. A JWT or client organization selector alone grants no rights.
- Set marathon.organization_id with set_config(..., true) in the same transaction as tenant queries. Missing context must deny reads and writes. Recheck active membership under RLS.
- API database credentials must be separate LOGIN principals with only their intended NOLOGIN group. Reject superuser, owner, CREATEROLE, CREATEDB and BYPASSRLS credentials and unrelated inherited roles.
- RLS separates organizations; application authorization must also separate events. Photographers have only assigned-event metadata/upload rights, no roster, match review or billing rights.
- Preserve schema v0.2 and baseline tests byte for byte. Changes go in reviewed numbered SQL migrations through Alembic; never use create_all, drop_all or autogenerate.
- Isolate disposable marathon_photo_test_* databases from marathon_photo_dev. Never run destructive tests on development or production.
- Participant scope comes from a verified signed locator and live server session bound to event and registration. Bibs and face matches never authenticate anyone.
- Participant adapters remain synthetic, test-only stubs. Never expose a route minting sessions from client identity fields. Production Magic Link, abuse controls and email delivery are Phase 4.
- Originals, object keys, participant data, cookies, tokens, credentials and SQL errors must not appear in logs, errors, fixtures or commits. Use synthetic .invalid addresses in new fixtures.
- Biometrics remain disabled until applicable authorization, consent, identity binding, retention and deletion gates are met. Payments require provider verification before entitlement creation.
- No production changes, real participant datasets, outbound messages or live payments without explicit authorization.

## Delivery and approvals
Keep phase scope bounded. Use tasks/P1-NNN.yaml to record dependencies, implementation paths, verification and remaining evidence. Do not claim a phase complete from build success alone.
Seven approval gates: schema_or_security_invariant, product_scope, production_aws, real_participant_data, biometric_policy, payment_provider, retention_deletion. The first two may be reviewed by an independent planner/reviewer/QA; the remaining gates require the project owner. Never fabricate an approval.
Routine changes need checks and human review; substantive changes also need independent review and focused QA; protected schema/security changes need independent review and full QA. An implementing session cannot approve itself. Record outstanding review honestly. Do not delegate unless the user or an existing applicable instruction requests it.
Never commit to main. Use task/<ID>-<slug> or chore/<slug> when commits are requested; prefix task commits with their ID. Never merge a PR. Human approval must reference the exact head SHA, and substantive later changes invalidate it. Do not push or open PRs unless requested for this workspace.

## Stack and commands
Python 3.13, uv 0.9.10, FastAPI, Pydantic 2, SQLAlchemy 2, psycopg 3, PostgreSQL 17. The Phase 2 web dashboard lives in apps/web (Next.js); see its task record before scaffolding. Lock Python dependencies in apps/api/uv.lock.
From apps/api: uv sync --locked; uv run ruff format --check .; uv run ruff check .; uv run mypy --strict src; uv run pytest -q.
From root: python3 scripts/check_repo.py. See README.md for database bootstrap, migrations, full verification and local startup. Data-access tests require real PostgreSQL, never SQLite or mocked query results.
