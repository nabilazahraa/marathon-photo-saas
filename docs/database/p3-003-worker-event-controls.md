# P3-003: worker database and event controls

Implemented locally on 20 November 2026 in `task/P3-003-worker-database`, in the
separate `E:\marathon\marathon_photo_app_p3_003` worktree based on
`69c87d4915fe982f0b38d128e4a021baee37dd75`. The owner authorized committing,
pushing and opening a draft stacked PR on 20 November 2026. The review branch targets
`task/P3-002-dev-aws-stack` and **depends on
[P3-002 PR #13](https://github.com/nabilazahraa/marathon-photo-saas/pull/13)**,
which is not merged. Do not merge this task ahead of its parent; retarget after the
parent is merged and resolve/reverify any changed base. Publication state, exact
commit and hosted CI results are recorded on the draft PR. No deployment, hosted
bootstrap or development-database migration was performed. P3-002 is unchanged.
This is implementation evidence, not independent security review, independent QA,
schema approval or final human approval.

Sources are `tasks/P3-003.yaml`, approved P3-001 decisions #5, #9 and #13 in
[schema decisions](schema-decisions.md), the frozen v0.2 schema, and the existing
0008 identity-ticket/authority-lock protocol. Task dependencies remain P3-001,
P2-008 and P2-010. `tasks/P3-003.yaml` is intentionally unchanged: `tasks/` is
outside this task's allowed paths. This document records implementation paths,
verification and remaining evidence within the allowed `docs/database/` path.

## Migration and permissions

`db/migrations/0010_worker_event_controls.sql` is applied by the explicit Alembic
revision `0010_worker_event_controls.py`, with `down_revision = "0009"`.
Downgrade and ORM DDL remain disabled. No earlier migration or frozen baseline
file changes. All six original suites and their supporting files retain the
hashes in `baseline-sha256.json`.

The existing v0.2 `marathon_worker_role` remains NOLOGIN, non-owner,
NOSUPERUSER, NOBYPASSRLS, NOCREATEROLE, NOCREATEDB and NOREPLICATION, without
outgoing role memberships. LOGIN provisioning remains outside migration SQL:
`scripts/db.py` already creates a distinct worker LOGIN with only this group,
using a supplied or generated secret. No fixed LOGIN/password is introduced by 0010.
The separate hosted bootstrap remains P3-002 integration work requiring approval.

Worker registration SELECT is revoked at table and column levels and regranted
only for `id`, `event_id`, `bib_number` and `status`. Even `organization_id` is
excluded from that projection; RLS still applies its tenant predicate internally.
Names, emails, import provenance, category and timestamps are unreadable, including
when referenced only by a WHERE predicate or SELECT star. Existing app/identity/
public grants are unchanged. No worker roster writes are introduced.

`WorkerSettings` reads only `MARATHON_WORKER_DSN`, hides secret inputs, and needs no
API, identity, public or locator credentials. `WorkerDatabase` verifies before use
and disposes its engine on failed startup. It reuses `check_role` to inspect the
actual session LOGIN, effective role, all transitive membership edges (including
NOINHERIT/SET FALSE), admin options, dangerous attributes, ownership and configured
search path. It rejects an API LOGIN used as a worker. Additional checks reject
missing 0010, missing FORCE RLS, extra registration column reads/writes, roster
staging/batch reads and event-control writes, including direct LOGIN grants.
Connections keep catalog-first name resolution and hidden SQL bind parameters.

`WorkerDatabase.tenant(org)` sets `marathon.organization_id` with `set_config(...,
true)` inside the same transaction as tenant queries. Commit and rollback clear
context before pool reuse. Tenant context does not authenticate a queue message.
The future worker must verify event/job/photo relationships under RLS before work.

## Legacy worker trigger reachability and correction

The finalization investigation confirmed that the registration queries in two
frozen v0.2 functions are **reachable database code**, not dead queries:

| Function / attached trigger | Reachable operation and original regression after narrowing |
|---|---|
| `validate_photo_match()` / `photo_match_integrity_guard` | Worker INSERT of an approved bib match, or UPDATE entering/rechecking an approved bib decision, selected `registrations.organization_id`; PostgreSQL rejected it with insufficient privilege instead of checking evidence |
| `validate_bib_correction()` / `corrected_bib_match_guard` | Worker UPDATE changing `corrected_bib_number` joined on that column; even a correction with no approved match failed the privilege check |

The v0.2 worker already has INSERT/UPDATE on the match/detection tables, so SQL can
invoke these triggers today. A newly inserted `candidate` bib match does not enter
the approval branch; changing no correction does not enter the correction query.
There is currently no installed worker package or match-review router in
`apps/api/src/marathon_api`; `main.py` installs no review/correction endpoint.
P3-002's Lambda shell raises `WORKER_NOT_INSTALLED`, with concurrency/event source
disabled by default. P3-005 implements the runtime; P3-011 owns organizer review and
correction APIs. This absent application caller does **not** make the installed
trigger privilege regression safe to defer.

Migration 0010 therefore uses `CREATE OR REPLACE FUNCTION` to change only the two
registration lookups: approval selects by registration ID plus event ID, and the
correction join uses those same permitted columns. `events.id` is globally unique,
registration FORCE RLS still filters organization internally, and the unchanged
composite `(organization_id,event_id,registration_id)` FK prevents mixed-tenant or
mixed-event match rows. The match side retains its organization/event predicates.
Names/emails and registration `organization_id` remain unreadable to the worker;
no grant, policy exception, SECURITY DEFINER function or auto-approval is introduced.
Existing direct SQL decision privileges are preserved; Phase 3 worker application
code must still emit candidates only under P3-001 #10.

Focused real-LOGIN tests temporarily reinstall the exact original function in their
own disposable database, reproduce each insufficient-privilege failure, restore
the migrated definition and prove the same operation succeeds. Additional worker
and app tests cover candidate creation, explicit matching approval, contradictory
correction denial, rejection/correction/repointing/reapproval, review history and
immutable raw OCR. Wrong event/tenant and missing context fail under the existing
FK/RLS boundaries. The upgrade fixture verifies that function OIDs, owners,
SECURITY INVOKER status and ACLs are unchanged, that all function text except the
two lookup edits (including face-consent logic) is identical, and that late upgrade
failure rolls back both function definitions and metadata.

The existing `db/tests/100_worker_event_controls.sql` also executes the active
worker approval/correction/history guard paths, so the standard hosted harness
covers this correction. No legacy worker-query regression remains deferred.

## Event data and mutations

Both new tables use `(organization_id,event_id)` primary keys, composite event
foreign keys, ENABLE/FORCE RLS and tenant `USING`/`WITH CHECK` predicates. No
cross-tenant read policy or service DELETE/TRUNCATE right is added.
The two configuration rows use `ON DELETE CASCADE` for their event FK so existing
privileged operator/disposable-fixture deletion of an event cleans up its settings.
This grants no new event or configuration deletion capability to service roles.

| Table | State/defaults | Service permissions |
|---|---|---|
| `event_bib_rules` | Literal `allowed_characters='0123456789'`, `min_length=1`, `max_length=6`, nullable `prefix` | App and worker SELECT; owner/admin setter for changes |
| `event_upload_windows` | `is_open=false`, no actor/time until a real transition | App SELECT; worker SELECT of organization/event/state only; owner/admin setter for changes |

Bib lengths count the entire string, including any prefix. The alphabet is a
literal character set, never an executable regular expression. It must be
nonempty and contain no whitespace/control characters; lengths are positive and
ordered; a nonempty prefix must fit the maximum and use the configured alphabet.
Bibs remain case-sensitive text with leading zeroes intact. A rule edit does not
rewrite or invalidate existing registrations. OCR filtering belongs to P3-009;
this task stores the configuration rather than changing Phase 2 roster import.

Existing events are backfilled transactionally. An AFTER INSERT trigger supplies
defaults for future events. Its tenant context comes from the event row after the
event INSERT has passed RLS (or an explicit privileged operator insert). It restores
the prior context before returning. This supports privileged multi-tenant inserts
without granting a broad RLS policy. Missing-context service event INSERTs still
fail before the trigger can initialize anything. Initialization records a closed
window without claiming a staff actor performed a change.

API table writes are denied. The callable functions are:

```text
marathon.set_event_upload_window(ticket uuid, event uuid, is_open boolean) -> void
marathon.set_event_bib_rules(ticket uuid, event uuid, characters text,
                           min_length integer, max_length integer,
                           prefix text DEFAULT NULL) -> void
```

Each requires a fresh 0008 identity ticket issued by the separate trusted identity
principal from a verified Cognito subject, bound to the app LOGIN, tenant, backend,
root transaction and expiry. No actor/user ID or client identity setting is accepted.
The private helper consumes that ticket, locks the active app user in the caller's
transaction, locks the active organization `FOR NO KEY UPDATE`, then locks the
active owner/admin membership `FOR SHARE` under RLS and the selected event
`FOR NO KEY UPDATE`. Organization-wide owners/admins follow existing management
authorization; an event assignment grants no configuration rights. A photographer,
billing user or viewer cannot change a window or bib rules.

Window transitions store the acting membership and database timestamp and append
`event.upload_window_changed` with only `is_open` in safe audit metadata, in the same
statement/transaction. Repeating the current state preserves the previous actor/time
and creates no duplicate audit. Bib changes append `event.bib_rules_changed` with
empty metadata. Audit failure rolls back the state mutation. Event status values,
public directory policy and publication state are untouched.

The isolated function owner `marathon_event_controls` is NOLOGIN, NOBYPASSRLS and
has no incoming/outgoing role memberships or schema CREATE after installation.
It has only the table/column privileges needed for defaults, locks, writes and
audit. The privileged entry points use fixed `pg_catalog, marathon, pg_temp` search
paths, qualified references, no dynamic SQL and no PUBLIC EXECUTE. Only the app group
gets setter EXECUTE; only the isolated owner can call the private authority helper.
The helper receives no cross-tenant RLS exception.

## Changed files

All 12 changed/new files are within the task's allowed paths:

| Purpose | Paths |
|---|---|
| Migration | `db/migrations/0010_worker_event_controls.sql`, `db/migrations/versions/0010_worker_event_controls.py` |
| Runtime and mappings | `apps/api/src/marathon_api/database.py`, `settings.py`, `models.py` |
| New regressions | `db/tests/100_worker_event_controls.sql`, `db/tests/test_worker_event_controls.py` |
| Existing revision checks | `db/tests/70_staff_onboarding.sql`, `db/tests/80_mutation_identity_guard.sql` |
| Worker configuration example | `.env.example` |
| Documentation | `docs/database/schema-decisions.md`, `docs/database/p3-003-worker-event-controls.md` |

## Verification

Use the locked Python 3.13 environment and a dedicated local PostgreSQL 17 bootstrap
connection, never a development/hosted data database:

```text
uv sync --locked --project apps/api
uv run --project apps/api python scripts/check_repo.py
uv run --project apps/api ruff format --check apps/api scripts db/migrations
uv run --project apps/api ruff check apps/api scripts db/migrations
uv run --project apps/api mypy --strict apps/api/src
uv run --project apps/api python scripts/db.py test
uv run --project apps/api ruff format --check db/tests
uv run --project apps/api ruff check db/tests
uv run --project apps/api python -m pytest -q db/tests/test_worker_event_controls.py
```

The new SQL suite is automatically included by `scripts/db.py test`. The Python
suite is an explicit additional command because changing the shared harness,
CI workflow or `apps/api/tests/` is outside P3-003's allowed paths. Before release,
hosted CI must run that additional command through an authorized integration task.
The two existing non-frozen SQL suites `db/tests/70_staff_onboarding.sql` and
`80_mutation_identity_guard.sql` recognize the new 0010 revision; their security
assertions remain intact. The frozen suites are separately under
`docs/database/tests/` and were not edited.

The focused Python suite creates a randomly named `marathon_photo_test_*` database,
migrates to 0009, seeds synthetic events/registrations, provisions separate scoped
LOGINs and proves pre-0010 worker startup denial. It forces a failure at the last
Alembic version-stamp write, after asserting that real backfill and grant changes
were reached. Tables/functions, worker grants, function-owner role creation and
version stamp must roll back, preserving existing registrations. It then upgrades
successfully and reapplies head to check that defaults are not duplicated.
It cleans up only its own database/LOGINs. Coverage includes upgrade backfill,
defaults/context restoration, private-column denial, tenant/event scope, pool
commit/rollback reuse, direct-write denial, owner/admin transitions, audit/no-op
behavior, invalid bib settings, ticket forgery/replay/wrong tenant, live authority
withdrawal and concurrent authority locks through transaction end. Startup tests
alter only disposable LOGINs to prove unsafe attributes, ownership, extra role
edges and direct grants are rejected. Addresses are synthetic `.invalid` values.

Final local results on 20 November 2026 (uv 0.9.10, Python 3.13.17, PostgreSQL 17.12):

| Check | Result |
|---|---|
| Locked dependency sync | PASS; lockfile unchanged |
| Repository conventions and baseline SHA-256 | PASS; all 10 frozen file hashes match |
| Ruff format/lint, including `db/tests` | PASS; 75 Python files formatted |
| Strict mypy | PASS; 32 source files |
| Required `scripts/db.py test` harness | PASS, exit 0; six frozen SQL suites, migrations 0001-0010, all ten migration SQL suites including the active legacy-worker paths, **768 Python tests and 72 contract subtests**, no skips; final review-candidate rerun 634.89 seconds |
| Focused P3-003 PostgreSQL/Python suite | PASS; **61 tests**, no skips; 16.00 seconds, including seven new legacy-trigger cases and late upgrade rollback/replay/function-metadata assertions in fixture setup |
| Whitespace and allowed-path audit | PASS; all 12 changed/new files are allowed; P3-002 worktree remains clean |

The full harness reported 37 dependency deprecation warnings, with no test failures.
The review-finalization suite adds real-LOGIN reproduction and correction of both
legacy worker trigger failures and confirms app/worker behavior and isolation.
The normal SQL suite also covers the fixed worker paths for hosted CI. The candidate
file scan reported zero Gitleaks findings, without adding any suppression.
Initial full-harness compatibility findings were corrected: privileged cross-tenant
event default initialization now restores context; subordinate settings follow
privileged event cleanup; the two non-frozen migration revision checks accept 0010.
The final complete rerun passed after these corrections. An earlier interrupted
long run was stopped and its disposable database/cluster cleaned up; no result
from that run is counted as successful verification.

The saved existing development connection on port 55433 was unavailable; verification
used separate temporary PostgreSQL 17.12 clusters bound to loopback on port 55434.
The existing PostgreSQL service, all development databases and existing worktrees
were preserved. Temporary clusters were stopped after each run and removed after
verification; disposable databases and generated LOGINs were cleaned up by their
own harnesses.

## Remaining integration and release evidence

- P3-005 must construct `WorkerDatabase` from the worker-only Secrets Manager
  credential and reverify each queue message's tenant/event/job/photo under RLS.
  Never load the full `Registration` ORM entity: explicitly select the four permitted
  columns and filter by verified event/registration IDs. Registration tenant filtering
  is performed by RLS, since the worker cannot reference that column directly.
- P3-006 must add owner/admin window API/UI actions, obtain a fresh identity ticket
  in the transaction, and reject initiation/completion outside the upload window.
  Use the existing root-only mutation guard, admission limits, bounded timeouts and
  lock protocol. Do not consume the same ticket before invoking a setter: it redeems
  the ticket itself. API exposure and upload enforcement are not implemented here.
- P3-009 consumes event bib rules for OCR and roster matching. Worker matches stay
  `candidate`; no biometric feature or automatic approval is enabled. P3-011's
  organizer correction/review paths must use authorized app credentials. The active
  legacy trigger queries are corrected and regression-tested in 0010 as described
  above; there is no permission-error follow-up being deferred to those tasks.
- P3-004 object storage and P3-002 restricted hosted bootstrap/Secrets Manager
  integration remain separate. No AWS bootstrap, deployment or real-data processing
  is authorized by this implementation.
- `schema_or_security_invariant`, independent security review, independent full QA,
  hosted CI including the additional suite, and exact-head human approval remain
  release requirements. This implementing session cannot supply independent approval.
  Shaheer Tariq coordinates those reviews and final approval; publication or a green
  CI run does not supply those approvals. See the draft PR for exact-head CI status.
