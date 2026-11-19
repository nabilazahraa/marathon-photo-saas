# Phase 2: organizer and event workspace

Phases 0 and 1 were confirmed complete by the project owner on 17 November 2026.

**Phase 2 is complete.** The project owner, nabilazahraa, confirmed it on 19 November 2026, after PR #8 (P2-018
acceptance corrections and search_path hardening) merged to `main` as `aa71aca`. Phase 3 is current. Known
non-blocking limits and production work stay listed in the P2-019 and P2-020 task records. The P2-000 to P2-012
rows below are unchanged from when they were written; the task files are authoritative.
Scope and acceptance criteria are in [phase-delivery-plan.md](phase-delivery-plan.md#phase-2-organizer-and-event-workspace).
Schema and product decisions are in [schema-decisions.md](../database/schema-decisions.md#phase-2-decisions-p2-001).

`status: implemented` in a task file never means reviewed, merged or approved.

| Task | Delivery | State |
|---|---|---|
| P2-000 | Phase 1 close-out and Phase 2 status | Implemented; human review pending |
| P2-001 | Phase 2 decisions (S4, S5, S7, S8, S9, S12, S13) | Implemented; independent product-scope review pending |
| P2-002 | Migration 0002: organization approval and platform-admin functions | Implemented; independent security/schema review and full QA pending |
| P2-003 | Migration 0003: event branding, races and checkpoints; Event ORM columns | Implemented; independent security/schema review and full QA pending |
| P2-004 | Migration 0004: roster import staging rows and error report | Implemented; independent security/schema review and full QA pending |
| P2-005 | Migration 0005: public directory resolver | Implemented; independent security/schema review and full QA pending |
| P2-006 | API split into routers/services and shared tenant audit writer | Implemented; human review pending |
| P2-007 | Platform-admin API and contract v0.4 (admin routes) | Implemented; independent security/schema review and full QA pending |
| P2-008 | Staff invitations, membership roles and event assignments | Implemented; independent security review and full QA pending |
| P2-009 | Event workspace: events, publication, branding, races, checkpoints | Implemented; independent review and focused QA pending |
| P2-010 | Roster CSV import (preview, errors, commit) and roster list; migration 0006 | Implemented; independent security/schema review and full QA pending |
| P2-011 | Pricing and usage/allowance API | Implemented; independent review and focused QA pending |
| P2-012 | Public event directory API over the public LOGIN principal | Implemented; independent review and focused QA pending |
| P2-013 | Web shell and login | Implemented; merged (PR #4); owner states independent review and focused QA not pending; production shared sessions remain |
| P2-014 | Platform-admin web views | Implemented; merged (PR #7); owner states independent review and focused QA not pending |
| P2-015 | Organizer web workspace | Implemented; owner states independent review and focused QA not pending; branding upload disabled locally until Phase 3 storage |
| P2-016 | Photographer web view | Implemented; owner states independent review and focused QA not pending |
| P2-017 | Public directory web page | Implemented; published-only directory checked over HTTP on 19 Nov 2026; owner states independent review and focused QA not pending |
| P2-018 | Acceptance evidence and API contract v0.4 | Implemented; F1-F4, C1-C2, R1, M1, LOW-1, L1, L2 and LOW-A corrected; QA and hosted CI passed; owner F3 browser check passed; merged (PR #8, `aa71aca`) |
| P2-019 | Cognito staff provisioning and explicit invitation acceptance | Implemented; combined independent review passed at `4a07b7a`; merged (PR #6); live provisioning and shared sessions remain production work |
| P2-020 | Event mutation authorization through transaction commit | Implemented; combined independent review passed at `4a07b7a`; merged (PR #6); documented limits remain in the task record |

## Open decisions
- **HIGH Phase 2 security blocker: P2-020 review and release evidence.** Event mutations
  now reuse P2-019's authority guard through resource mutation/audit commit. Local
  hardening does not close [P2-020](../../tasks/P2-020.yaml): independent security review,
  independent full QA, hosted CI and exact-head human approval are outstanding. Roster,
  pricing and platform-admin authority need separately scoped review/hardening; no
  application-wide strict revocation guarantee is claimed.

  The independent HIGH/MEDIUM follow-up supersedes the initial separate identity-backend
  design: migration 0008 now retains the identity lock in the tenant transaction itself.
  Early capability checks, bounded lock/pool waits and admission limits are implemented.
  Independent re-review and all release evidence remain outstanding; see the latest
  follow-up below rather than treating earlier verification as approval of this revision.
- **Dashboard acceptance and deployment.** The owner selected the existing Cognito
  configuration on 17 November 2026. The real adapter now supports local single-process
  development. The owner reported live local login/admin/denial/logout/restart results
  on 17 November 2026. Live successful-callback replay, timed expiry, broader role
  browser acceptance and reviewed shared sessions before deployment remain outstanding.
  P2-019 implements separate explicit invitation acceptance and limited invited-only
  sessions. Login alone grants no organization rights; onboarding review remains pending.
- **Admin fee-contract viewing review.** Migration 0009, the exact-pair admin GET and
  saved-contract UI are implemented. Independent review and release approval remain
  outstanding; see the implementation evidence at the end of this document.

## Verification evidence

### P2-000 to P2-002 (17 November 2026)
Python 3.13, uv 0.9.10, PostgreSQL 17 (`postgres:17` image), no real participant data,
no AWS calls.

| Check from repository root | Result |
|---|---|
| `python3 scripts/check_repo.py` | Exit 0; frozen schema and original test hashes unchanged |
| `uv run --project apps/api ruff format --check apps/api scripts db/migrations` | Exit 0; 18 files formatted |
| `uv run --project apps/api ruff check apps/api scripts db/migrations` | Exit 0 |
| `uv run --project apps/api mypy --strict apps/api/src` | Exit 0; nine source files |
| `uv run --project apps/api python scripts/db.py test` | Exit 0; six original SQL suites, migrations 0001 and 0002, `db/tests/10_membership_resolver.sql` and `db/tests/20_platform_admin.sql`, **67 Python tests and 72 contract subtests passed** |

The harness ran against a throwaway local PostgreSQL 17 container with a freshly
generated password. The checkout had no `.env`, and the development Compose database
was not used. The harness dropped its `marathon_photo_test_*` database, and the
container was then removed.

`20_platform_admin.sql` checks:
- Every function's owner, `SECURITY DEFINER` setting and fixed `search_path`.
- No `EXECUTE` for `PUBLIC`, app, worker or public roles, and no direct grant on the
  internal guard.
- The resolver role has no `CREATE`, roster, photo, order or audit-read rights.
- `platform_admins` cannot be read directly.
- The organization status default is unchanged.
- All five functions refuse a non-admin.
- The pending → active → suspended → active → closed sequence works, and invalid
  transitions are rejected.
- The owner is added as an invited membership.
- The audit trail has exactly six rows with no extra metadata.
- Pending organizations are excluded from the S2 resolver.
- Fee contracts can be edited as drafts but not once accepted.
- Revoked admins and disabled admin accounts are refused.

**Follow-up for P2-007:** extend the API readiness check to confirm the admin
functions exist and the new role is safe.

### P2-003 to P2-005 (17 November 2026)
Same toolchain and throwaway PostgreSQL 17 container as above. No real participant data.
The development database was not used.

| Check from repository root | Result |
|---|---|
| `python3 scripts/check_repo.py` | Exit 0; frozen baseline unchanged |
| `uv run --project apps/api ruff format --check apps/api scripts db/migrations` | Exit 0; 21 files formatted |
| `uv run --project apps/api ruff check apps/api scripts db/migrations` | Exit 0 |
| `uv run --project apps/api mypy --strict apps/api/src` | Exit 0 |
| `uv run --project apps/api python scripts/db.py test` | Exit 0; six original suites, migrations 0001–0005, `db/tests/10` to `50`, **67 Python tests and 72 contract subtests passed**; no test database left behind |

- **`30_event_structure.sql`** checks:
  - Forced RLS, no `DELETE`, and branding object keys hidden from the public role.
  - Race and checkpoint creation, duplicate and invalid race codes, and invalid colours.
  - Cross-tenant writes are refused by RLS, and rows mixing tenants are refused by foreign keys.
  - Nothing is visible from another tenant or without tenant context.
- **`40_roster_import_rows.sql`** checks:
  - Leading zeros are preserved, and free-text error codes and unnormalized emails are rejected.
  - Duplicate row numbers are rejected.
  - Purging removes personal fields but keeps the error report, and a purge that leaves
    data behind is rejected.
  - Cross-tenant visibility and writes are refused.
- **`50_public_directory.sql`** checks:
  - Ownership, hardening and execute grants, and that results contain no private columns.
  - The public role has no grant on `organizations`.
  - Only published events of active organizations appear; draft, archived,
    pending-organization and suspended-organization events stay hidden.
  - Organizer names and slugs are returned.
  - Keyset pagination works, including undated events.
  - Name search matches the query as literal text, so `%` and `_` are not wildcards.
  - Date filters and the 100-row limit cap work.

**Fixes made during verification:**
1. Alembic sends each migration file through the database driver, which reads `%` as a
   parameter marker. Migration 0003 therefore uses explicit statements instead of
   `format()`. Migrations must not contain `%`.
2. A wrong expectation in the directory test was corrected: a fixture event's name
   contains a literal `%`.
3. The Event ORM model gained the three branding columns, so the ORM-to-database
   comparison test passes.

**Follow-up for P2-012:** public reads must call the directory functions. ORM
`select(Event)` through the public role would fail, because that role cannot read the
branding object keys.

### Assisted security review and QA of P2-000 to P2-005 (17 November 2026)
**Not an independent review.** These checks were requested by the owner and run from
the implementing session. The security review was done by a fresh sub-agent with no
implementation context. Neither check satisfies the independent-review release gate,
which still needs a non-implementing reviewer and human approval of the exact head SHA.

**Security review.** Scope: migrations 0002–0005, their Alembic wrappers and the
`Event` ORM columns. It found no HIGH or MEDIUM finding at confidence 0.8 or above. It
checked:
- Hardening of each `SECURITY DEFINER` function: fixed `search_path`, no `PUBLIC`
  execution, NOLOGIN owner roles, and the temporary `CREATE` grant revoked.
- Resolver policies: none reaches the app, worker, public, identity or LOGIN roles.
- Column grants: object keys are not exposed.
- Escalation paths: no `DELETE` grants, and `platform_admins` cannot be written by any API role.
- The draft-only fee-contract upsert and the whitelisted status transitions.
- Tenant RLS on the new tables, which matches the baseline exactly.
- The personal-data purge constraint.

Noted, not counted as a finding: the role-safety guard does not check for *members* of
the resolver roles. Exploiting that would need an attacker who already holds
`CREATEROLE`, and the approved 0001 pattern has the same gap. The S12 accepted risk is
unchanged.

**Mutation QA.** For each mutation, a clone of schema v0.2 plus migrations 0001–0005
was broken in one way, and the matching SQL test was run against it. Every test passed
on the unbroken clone first. The 17 mutations:
- Execute rights granted to the app role, the identity role or the internal guard.
- The admin check bypassed.
- `platform_admins` made readable.
- The admin resolver allowed to read rosters.
- The organization status default changed.
- Logo keys exposed to the public role.
- Open RLS policies added to races and import rows, and forced RLS turned off.
- `DELETE` granted.
- The purge constraint and the error-code constraint dropped.
- Organizations made readable by the public role.
- The directory resolver's policies widened to any organization, or to archived events.
- Directory execute rights granted to the app role.

**Result:** the first run caught 15 of 17. The two that survived widened the directory
resolver's RLS policies. The functions' own `WHERE` filters still blocked those rows,
so this was a gap in the test, not exposed data. `50_public_directory.sql` now asserts
the exact policy conditions. The rerun caught **17 of 17**, and the full harness
passed again (exit 0; 67 Python tests and 72 subtests). The mutation script was a
throwaway file and is not part of the repository.

### P2-006 (17 November 2026)
`main.py` is now only the app factory. The rest of the code moved into:
- `context.py`: shared app state.
- `http.py`: problem responses, exception handlers and request logs.
- `deps.py`: staff authentication and tenant/event scoping.
- `routers/health.py`, `routers/organizer.py` and `routers/participant.py`.

The new `audit.py` writes `audit_events` inside the caller's tenant transaction. It
uses an insert without `RETURNING`, because the app role may insert audit rows but
never update them. Metadata may contain only UUIDs, integers, booleans and short
lowercase tokens, so emails, names, object keys and free text are rejected before
they reach the database. `AuditEvent` is mapped in `models.py`.

**Evidence that behaviour is unchanged:**
- The OpenAPI generated by `create_app` is byte-for-byte identical before and after:
  every path, method, operation ID and schema.
- A smoke test of health, the staff 401, the participant 401, validation 422, the
  logout origin 403 and an unknown path gave identical status codes, content types,
  `X-Request-ID` and `Cache-Control` headers on the pre-refactor commit (in a temporary
  worktree) and on the refactored code.
- FastAPI 0.163 lists included routers as lazy entries in `app.routes`. No code or
  test reads `app.routes`.

| Check from repository root | Result |
|---|---|
| `uv run --project apps/api ruff format --check apps/api scripts db/migrations` | Exit 0; 30 files formatted |
| `uv run --project apps/api ruff check apps/api scripts db/migrations` | Exit 0 |
| `uv run --project apps/api mypy --strict apps/api/src` | Exit 0; 17 source files |
| `uv run --project apps/api python scripts/db.py test` | Exit 0; all SQL suites, **81 Python tests** (the 67 existing tests unchanged plus 14 audit tests) and 72 contract subtests |

The audit tests cover the metadata allow-list, rejection of unsafe actions before any
database call, tenant-scoped writes and reads, a refused cross-tenant write, a refused
write without tenant context, and a refused `UPDATE` through the app LOGIN role.

**Follow-up, done at the owner's request:** routing errors now use the problem format.
The handler is registered on Starlette's base `HTTPException`, so an unknown path
returns a `resource_not_found` 404 and a wrong method returns a `method_not_allowed`
405. Both are `application/problem+json`, and the 405 keeps its `Allow` header.
`tests/test_http.py` covers both without a database. The full harness passed again
(exit 0; **83 Python tests** and 72 subtests).

### P2-007 (17 November 2026)
**Routes:** five `/v1/admin/...` routes, documented in
[phase-2-runtime.md](../api/phase-2-runtime.md) and the new contract revision
[v0.4](../api/marathon_photo_openapi_v0_4.yaml).
- v0.4 is v0.3 with the admin placeholders replaced, plus an `OrganizationId` parameter
  and the admin schemas.
- Every `$ref` resolves, and there are no duplicate operation IDs.
- `openapi-spec-validator` is not in the locked dependencies, so structural validation
  of the whole document was not run.

**Design:**
- The API never reads `platform_admins` and never sets a tenant context for admin work.
- The S12 functions refuse non-admins (SQLSTATE `42501`, mapped to 403) and write the
  platform audit row in the same transaction.
- Other SQLSTATEs are mapped to 404, 409 or 422. Anything unmapped stays a generic 503.
- Owner invitation first checks that the actor is an admin, before any lookup or
  provisioning. That check runs `admin_list_organizations` with `LIMIT 1`.
- The identity provisioner is a test-only fake. With no provisioner, an unknown email
  returns 503 and creates nothing.
- Readiness confirms the identity principal can run the admin functions and cannot read
  `platform_admins` directly.

| Check from repository root | Result |
|---|---|
| `python3 scripts/check_repo.py` | Exit 0 |
| `uv run --project apps/api ruff format --check apps/api scripts db/migrations` | Exit 0 |
| `uv run --project apps/api ruff check apps/api scripts db/migrations` | Exit 0 |
| `uv run --project apps/api mypy --strict apps/api/src` | Exit 0; 20 source files |
| `uv run --project apps/api python scripts/db.py test` | Exit 0; all SQL suites, **91 Python tests** (8 new in `test_admin.py`) and 72 contract subtests |

`test_admin.py` uses the real identity LOGIN role. It covers:
- **Refusals:** no token gets 401. Owner, photographer and member-less tokens get
  401/403 on all five routes, the provisioner is never called, and nothing changes.
- **Organization lifecycle:** pending creation; 409 for a duplicate id or slug; 422 for
  an invalid slug, unknown fields or a blank name; listing; every allowed and forbidden
  status transition; 404 for an unknown organization; audit rows.
- **Invitations:**
  - Existing users are invited with case and whitespace normalized; a repeat returns 409.
  - An invited owner cannot operate the organization.
  - Unknown emails go through the provisioner.
  - Ambiguous emails return 409; the default app returns 503 and creates nothing.
  - The email is never echoed or audited.
- **Fee contracts:** draft upsert reuses the same contract; a mismatched organization
  and event returns 404; invalid terms return 422; a non-draft contract returns 409.
- **Revoked admin:** refused with 403.
- **Contract:** all admin payloads validate against the v0.4 schemas.

### P2-008 (17 November 2026)
**Routes:** five organizer staff routes, documented in
[phase-2-runtime.md](../api/phase-2-runtime.md#organizer-staff-management-p2-008). Their
v0.4 schema entries are deferred to P2-018.

**Changes to shared code:**
- `errors.mapped_db_errors` maps the SQLSTATEs of expected constraint failures for both
  admin and tenant transactions.
- `users.find_or_provision_user` is shared by owner and staff invitations.
- New owner/admin-only capabilities: `staff` and `manage`.

**Ordering:** invitations authorize the actor before any identity lookup or
provisioning, then check the actor's role again inside the write transaction.

**Defect found and fixed during verification:** the member list read ORM instances
after their identity session had committed, which raised a `DetachedInstanceError` (a
generic 503). The cause was found with a throwaway pytest plugin that was never
committed. Values are now copied inside the session.

**Verification:** the full harness passed (exit 0; **96 Python tests**, 5 of them new
in `test_staff.py`, and 72 subtests). Formatting, lint and `mypy --strict` passed.

`test_staff.py` covers:
- Refusals for no token, photographer, member-less and other-tenant actors, with no
  side effects.
- The member list and its fields, with other tenants hidden.
- Invitations: the provisioner, duplicates, an existing user staying invited-only, the
  admin-versus-owner role rules, validation, 503 with nothing created, and emails never
  audited.
- Member updates: role change, empty body, the admin limits, no self-change, unknown and
  other-tenant memberships, final revocation, and the exact audit sequence.
- Assignments: grant then revoke changes the photographer's event access, the
  photographer-role pairing rule, unknown and other-tenant memberships, and audit counts.

### P2-009 (17 November 2026)
**Routes:** ten event-workspace routes, documented in
[phase-2-runtime.md](../api/phase-2-runtime.md#event-workspace-p2-009). Their v0.4
schema entries are deferred to P2-018.

**New code:**
- `EventRace` and `EventCheckpoint` ORM mappings, which the ORM-to-database comparison
  test also covers.
- `storage.py`: a local-disk adapter that keeps keys inside its root, writes files as
  0600 and checks file signatures.
- `branding_storage_dir` setting, which production refuses; `.storage/` is ignored by
  Git and Docker.
- 413 and 415 problem codes.

**Phase acceptance item demonstrated:** "an organizer creates two separate events".

**Verification:** the full harness passed (exit 0; **101 Python tests**, 5 of them new
in `test_events.py`, and 72 subtests). A debug run reported no hidden database errors.
Formatting, lint and `mypy --strict` passed.

The tests:
- Delete the events they create, so shared fixtures stay exact.
- Check permissions for photographers and other tenants.
- Check validation, duplicate ids and slugs, and slugs being per organization.
- Check every publication transition, with exact audit rows.
- Check branding: the 503, 415, 422 and 413 responses, an assigned photographer reading
  but not writing, no key in responses, and exactly one file stored.
- Check races and checkpoints: duplicate and invalid codes, the immutable code,
  cross-event paths returning 404, and archived races refusing new checkpoints.

### P2-010 (17 November 2026)
**Routes:** five roster routes, documented in
[phase-2-runtime.md](../api/phase-2-runtime.md#roster-import-p2-010). Their v0.4 schema
entries are deferred to P2-018.

**Migration 0006 (new, protected):** migration 0004's staging table had nowhere to hold
registration status, which SRS §6.2 lists as a minimum field. Migration 0006 adds a
nullable, CHECK-constrained `registration_status` column. Status is not personal data,
so it survives the purge. 0004 was not edited, and `db/tests/60_import_row_status.sql`
covers the new column.

**Phase acceptance items demonstrated:**
- "An invalid CSV is reported without partial corruption."
- "A duplicate bib within an event is rejected", both within a file and against the
  live roster at upload and at commit.

**Verification:** the full harness passed (exit 0; **110 Python tests**, with 4 parser
unit tests and 5 integration tests new, and 72 subtests). The SQL suites passed,
including test 60, and a debug run reported no hidden database errors. Formatting, lint
and `mypy --strict` passed.

The tests cover:
- Photographer and other-tenant refusals, and 415/413 limits, with nothing stored.
- Preview then commit, with leading zeros, withdrawn status and email normalization.
- Personal data purged after commit, a repeat commit or discard returning 409, and audit
  rows that hold no emails or bibs.
- A failed batch: codes only, no personal values stored, commit refused, empty roster.
- File-level errors reported on row 1.
- Two clean previews sharing a bib, where the second commit fails as a whole.
- Race-code validation and normalization, and discard.

### P2-011 (17 November 2026)
**Routes:** three routes, documented in
[phase-2-runtime.md](../api/phase-2-runtime.md#pricing-and-usage-p2-011). Their v0.4
schema entries are deferred to P2-018.

**New code:** `PhotoProduct` and `EventFeeContract` ORM mappings, which the
ORM-to-database comparison test also covers. Price writes call `authorize_event` again
inside the write transaction.

**Verification:** the full harness passed (exit 0; **113 Python tests**, 3 of them new
in `test_pricing.py`, and 72 subtests), and a debug run reported no hidden database
errors. Formatting, lint and `mypy --strict` passed. The tests:
- Show billing access is per event: an assigned billing member can read and write, but
  not on an unassigned event and not the roster. Photographers are refused and other
  tenants get 404.
- Check price history: exactly one active row per kind, history rows kept, no-ops, null
  deactivation, validation, and exactly four audits.
- Check usage: no contract, then a contract with three accepted photos and one reversal,
  giving 2 used, 0 remaining, 1 overage and 5 minor units. No object keys are exposed.

**Two test-only defects fixed during verification:** a token missing from the test
verifier, because a scripted edit missed a reformatted line; and an audit count that
included a previous test's change.

### P2-012 (17 November 2026)
**Routes:** two anonymous routes, documented in
[phase-2-runtime.md](../api/phase-2-runtime.md#public-event-directory-p2-012). They use
a separate public LOGIN principal and only migration 0005's functions. Their v0.4
additions (`organizerName`, `organizerSlug`, `publishedAt`, `brandPrimaryColor` and the
`limit` parameter) are deferred to P2-018.

**Public DSN wiring:**
- `MARATHON_PUBLIC_DSN` is optional: without it, public routes return 503.
- An empty value, as Compose passes when the variable is unset, counts as unset.
- The DSN must differ from the app and identity DSNs and is checked for privileged
  users the same way they are.
- The harness, `init_env.py`, `.env.example` and Compose now pass it.
- Readiness checks the principal's group, its execute rights on the directory functions
  and that it cannot read `organizations`.

**Phase acceptance item demonstrated:** "the public directory shows published events
only". Events are published through the real organizer API, then read anonymously.

**Verification:** the full harness passed (exit 0; **117 Python tests**, 4 of them new
in `test_public.py`, and 72 subtests), and a debug run reported no hidden database
errors. Formatting, lint and `mypy --strict` passed. The tests cover:
- Published-only listing, newest first, with draft, archived and seeded draft events
  hidden; the organizer name and slug; no private fields; 404 for hidden events.
- A suspended organization disappearing from the directory.
- The literal name filter (`%` and `_` are not wildcards) and date bounds.
- Walking every cursor page with `limit=1`, and 422 for a bad cursor, limit or date.
- Payloads validating against v0.4's `EventPage` and `PublicEvent`.
- 503 without the public principal, with readiness still passing.

### Assisted security review and QA of P2-006 to P2-012 (17 November 2026)
**Not an independent review.** These checks were requested by the owner and run from
the implementing session. The security review was done by a fresh read-only sub-agent
over `3e186a7..53cc236`. Neither check satisfies the independent-review release gate.

**Security review.** It found no HIGH or MEDIUM finding at confidence 0.8 or above.
It checked:
- Authentication and tenant scoping, and role and event separation.
- That every write path rechecks authorization inside its transaction.
- Path IDs and cross-tenant IDs.
- The admin role-management rules.
- That invitations authorize before any side effect.
- Branding uploads: type and signature checks, streaming size limit, server-built keys,
  no traversal, `nosniff`.
- CSV import: personal-data purging, code-only errors, atomic commit, bound parameters.
- The public directory principal and the cursor.
- Settings validation of the public DSN, and leakage through errors, logs and audit
  rows.

The reviewer also made five below-threshold observations:
1. **Fixed:** branding download, race listing, pricing and usage checked the event
   assignment only in `event_scope`'s earlier transaction. They now call
   `authorize_event` inside the reading transaction (commits `e81cf98`, `807e5ae`).
2. **Open:** WebP and other images are not decoded or re-encoded. Re-encoding is
   suggested before S3 in Phase 3.
3. **Open:** admins can give non-photographer members `manager` or `editor` event roles.
   This grants nothing today, but depends on `authorize_event` keeping its upload rule.
4. **Open:** DSN separation compares whole strings. The startup exact-group
   `check_role` is the real control.
5. **Addressed in P2-019, independent review pending:** provider-resolved subjects replace
   the database email shortcut. Explicit acceptance is self-only and revision-checked;
   matching emails never link accounts or grant rights. See the P2-019 evidence below.

**Mutation QA.** In a throwaway worktree with a throwaway PostgreSQL 17 container, 20
single-rule mutations were applied one at a time, and the relevant test modules were
run against each.
- A canary mutation (M00) confirmed the tests ran against the mutated code.
- The first verified run caught 18 of 20. Every caught mutation failed a named test on
  exactly the rule that was broken.
- **Survivor M10 (no streaming size limit on uploads):** the `Content-Length` precheck
  masked it. A chunked-upload test was added.
- **Survivor M18 (an empty public DSN not treated as unset):** nothing tested it.
  Settings unit tests were added (`03cdca1`).
- Rerunning M00, M10 and M18 caught all three, so **20 of 20** are now caught.

The mutations covered:
- Admin role escalation, self-change, the photographer pairing rule, invitation before
  the admin check, and guessing between ambiguous emails.
- Billing opened to all roles, and the roster opened to photographers.
- Republishing an archived event, and publishing without a start time.
- Accepting any bytes as an image, and removing the upload size limit.
- A no-op personal-data purge, and skipping the live bib recheck at commit.
- Allowing duplicate bibs within a file, and overwriting price history.
- The public directory using the app principal.
- Emails allowed in audit metadata, a dropped `Allow` header, and the empty public DSN.

**Final verification on head `03cdca1`:**
- `check_repo` passed, and 50 files were already formatted.
- `ruff`, and `mypy --strict` on 28 source files, passed.
- The full harness passed (exit 0; **120 Python tests** and 72 subtests), with no test
  database left behind.

### P2-013 to P2-018 continuation audit (17 November 2026)

The recovered working tree already contained the Next.js dashboard, web CI job,
expanded v0.4 contract, draft tenant matrix, contract tests and demo script. This
continuation checked that work, corrected the matrix coverage check, added contract
reference and operation-ID checks, and reconciled task records with actual delivery.
It does not provide independent review or approve a product/security decision.

**P2-018 correction:** FastAPI's included routers are lazy, so filtering
`app.routes` for `APIRoute` found no organizer/admin routes. The original coverage
assertion failed in the full harness. The check now reads the running app's generated
OpenAPI paths and checks both missing and stale matrix entries. The matrix covers
32 routes, with both tenant attack directions, a member-less user and the assigned
photographer. Fingerprints of 14 writable tables prove refused requests have no
database side effects. Public visibility is covered separately by `test_public.py`.

**Local verification of the uncommitted working tree:**

| Check | Result |
|---|---|
| `python3 scripts/check_repo.py` | Passed; frozen schema and six baseline suite hashes unchanged |
| API Ruff format and lint | Passed; 52 Python files formatted |
| API `mypy --strict` | Passed; 28 source files |
| `python scripts/db.py test` through the API virtualenv | Passed; six original SQL suites, migrations 0001–0006, migration SQL checks, **130 Python tests and 72 subtests** |
| Web `npm run typecheck` | Passed |
| Web `npm test` | **37 passed**, none skipped |
| Web `npm run build` | Passed; all dashboard and public routes compiled |
| `pip-audit --skip-editable` | No known vulnerabilities; local editable project skipped |
| `npm audit --audit-level=moderate` | Zero vulnerabilities |

The database run used a new temporary PostgreSQL **17.4** cluster on loopback with
generated credentials. The harness created and removed its own
`marathon_photo_test_*` database and LOGIN roles; the temporary cluster was stopped
and removed. No development database, AWS account or real participant dataset was
used. API checks used the existing locked virtualenv executables because `uv run`
failed in this sandbox. Web checks ran under the installed Node **23.11.0**; hosted
CI's Node 22.20 run is still outstanding. The harness reports one existing Starlette
test-client deprecation warning.

**Remaining evidence:** [phase-2-demo.md](phase-2-demo.md) maps all six acceptance
items to API/web tests and manual demo steps. Those browser steps have not been
executed. Staff sign-in remains unavailable; the session store is in-process and
only the synthetic test adapter exists. P2-014 contract viewing was subsequently implemented through migration 0009; its review gates remain open.
Independent review, focused QA, hosted CI, and human approval of an exact committed
head remain pending. Phase 2 is **not complete**. Nothing was committed, pushed,
published or merged by this continuation.

### P2-013 Cognito integration (17 November 2026)

This section preserves the original implementation run. The verification follow-up
below supersedes its pending live-test statement and records updated test counts.

The owner selected the existing manually configured Cognito pool/client in us-east-1,
with localhost callback/sign-out URLs, code grant and OpenID/email scopes. The
implementation preserves the existing dashboard/auth interfaces and FastAPI
authorization. No AWS resources, production systems, development database contents
or frozen baseline files were changed.

**Implemented:** server-only code exchange with S256 PKCE, single-use state, nonce,
RS256 access/ID validation with fixed-issuer JWKS, API-backed permission checks before
session creation, local HTTP cookie support, secure cookie expiry, Cognito logout,
generic callback failures and privacy headers/log controls. An operator-only local
initial-admin tool grants by independently verified subject, with an atomic audit;
email is metadata only. No automatic user linking or invitation activation occurs.

**Current verification:** Python 3.13.17, Node 24.14.1, PostgreSQL 17.12. The existing
locked virtualenv and npm installation were used; no dependency was added. Node test
workers and isolated PostgreSQL setup required execution outside the filesystem
sandbox. Checks below are implementation-session evidence, not independent approval.

| Check | Result |
|---|---|
| Web `npm run typecheck` | Passed |
| Web `npm test` | **80 passed**, no skips; generated RSA signatures, PKCE/state/nonce, callback/replay/expiry, key-cache behavior, API authorization responses and cookie policy |
| Web `npm run build` | Passed; production compilation and all routes built |
| Built-app HTTP smoke | Passed: unconfigured `/login` 200, protected `/dashboard` 307 to login, callback without configuration/attempt 303 to generic notice; no-store/no-referrer headers |
| Configured built-app HTTP smoke | Passed with synthetic provider settings: actual multipart sign-in Server Action, S256 redirect, nonce/state, CSP origin, httpOnly local pending cookie, wrong state, missing/replayed attempts, provider denial, cookie expiry and no session on failure; no provider/API request |
| API Ruff lint/format | Passed; 54 Python files formatted |
| API `mypy --strict` | Passed; 28 source files |
| Disposable database harness | Passed; **six original SQL suites**, migrations 0001–0006 and all migration SQL checks, **139 Python tests and 72 contract subtests**, no skips |
| `git diff --check` | Passed |
| Root `scripts/check_repo.py` | **Fails on pre-existing Windows CRLF checkout of frozen files.** All ten frozen Git HEAD blobs match recorded SHA-256 hashes; worktree differences are only LF→CRLF and no frozen file is in the diff. These files were left byte-for-byte untouched |

The full database run used a new loopback-only temporary PostgreSQL cluster and fresh
generated credentials. The harness created/dropped its own `marathon_photo_test_*`
database and LOGIN roles, then the temporary cluster was stopped and removed. The
installed PostgreSQL service and development database were not used. An initial
Windows subprocess-output hang was resolved before the successful run. The existing
Starlette test-client deprecation warning remains. Earlier direct pytest runs skipped
database tests without a DSN; the final full harness supersedes those partial results.

The new database cases exercise real Cognito RS256 verification/key parsing followed
by real subject resolution and API authorization, unknown/disabled users, wrong
clients/token types/expired tokens, and same-email identities receiving no rights.
Bootstrap tests verify local guards, exact subject grants, disabled identities,
one-time behavior, duplicate-email separation and audit writes in real PostgreSQL.
The web authorization-response tests use synthetic HTTP responses and are not SQL
integration evidence. No test contacts Cognito or uses real staff credentials.

**Remaining:** live Cognito login/logout, first-password challenge, browser cookie/CSP
behavior, role-navigation and expiry acceptance using the actual configuration;
reviewed shared session storage before deployment; invitation provisioning/activation
in P2-008; independent security/product review, required independent QA, hosted CI on
the pinned CI runtimes and human approval of the exact eventual head. Local sessions
are process-local, explicitly opt-in and rejected for deployed origins/production
Marathon environments. Refresh and global JWT revocation are not implemented.
See [the setup/runbook](../implementation/cognito-staff-login.md) for exact PowerShell
commands and acceptance steps. Phase 2 is not complete. No approval, commit, push, PR
or merge was made by this session.

### P2-013 verification and PR #4 review preparation

This follow-up starts from PR #4/local head
`b7577523f0dec3c050aa67a420504fde56d86828`. The PR is open and Draft; its
published `checks` workflow run 7 succeeded and no independent review is recorded.
The additions below remain uncommitted/unpushed and are not covered by that CI run.
No PR state, branch ref or remote description was changed.

**Live evidence (owner report, 17 November 2026).** The owner reported successful
Cognito administrator login and first-time password change, OAuth code exchange
(200), JWKS retrieval, FastAPI JWT/database authorization, Platform Admin dashboard,
organizer/admin authorization endpoints (200), a second user without database rights
receiving 401, logout blocking continued dashboard access, rejection of a callback
without auth parameters, session loss after restarting Next, fresh-terminal API/web
startup, working root/web private env files, Git ignore rules and local PostgreSQL 17
without Docker. These were not independently rerun or observed by this agent. No
sensitive live values/logs are retained in the evidence. Git ignore status was also
checked directly without reading/changing either env file.

**Security investigation.** `finishSignIn` takes the pending attempt synchronously
before token exchange or API authorization can await. The callback route removes the
pending cookie and replaces the old session only on success. Controlled signed-token
regressions now prove successful and concurrent replays cannot add a second session
or exchange; invalid/missing/duplicate/expired attempts create none. The ten-minute
pending limit and eight-hour cap are unchanged and asserted explicitly. A token
expiring during API authorization cannot become a session. Real Next cookie
serialization and store checks cover conservative Max-Age/Expires, token/eight-hour
deadlines and rejection of captured IDs at/after expiry. Store destruction and
Max-Age=0 cover the local logout operations; the owner separately reported live logout.
No runtime defect was found in these reviewed paths, so only tests/docs changed.
The synthetic provider fixture now tracks each real start's nonce without manually
replacing its pending attempt.

A controlled PyJWT clock plus real signatures/PostgreSQL verifies organizer and admin
requests succeed before JWT expiry, return 401 exactly at/after expiry, and return
403 after admin revocation with an otherwise valid token. Existing subject/email
and least-privilege/tenant/event tests also passed. Web API-response simulations are
still distinguished from database-backed API tests.

| Follow-up check | Result |
|---|---|
| Web `npm test` | **101 passed**, no skips (21 additional replay/expiry/cookie cases) |
| Web `npm run typecheck` / `npm run build` | Passed; Next 16.4.5, Node 24.14.1; no dedicated web lint script exists |
| API Ruff format / lint | Passed; 54 Python files checked |
| API `mypy --strict` | Passed; 28 source files |
| Existing full disposable database harness | **140 Python tests + 72 contract subtests passed**, no skips; all six frozen SQL suites and migrations 0001-0006/checks passed |
| Private env ignore status | Both `.env` and `apps/web/.env.local` ignored |
| Frozen baseline / root repo checker | All ten committed hashes match, no frozen diff; checker still fails on pre-existing CRLF checkout bytes |
| `git diff --check` | Passed |
| Live successful-callback replay / timed browser/session expiry | **Not independently verified live**; do not infer from automation or blank-callback/restart tests |

The full harness used the installed PostgreSQL 17.12 binaries, a new temporary
loopback cluster and generated credentials, then removed its disposable database and
LOGIN roles; the cluster was stopped and removed. Existing development/legacy
PostgreSQL data, the running service and AWS resources were untouched. The existing
Starlette test-client deprecation warning remains. Sandbox process restrictions
required running Node workers and the isolated cluster outside the sandbox.

**Recommendation:** suitable to submit for independent review once an authorized
commit/push makes this verification patch available on PR #4. Keep the PR Draft.
The [prepared local review summary](../implementation/P2-013-pr-4-review-summary.md)
covers implementation, tests, attributed live results, guarantees and limitations.
Independent security/product review and independent QA, eventual-head CI and exact-head
human approval remain outstanding. Live successful-callback replay, timed expiry and
broader role browser acceptance remain explicitly pending. Shared session storage
must be implemented/reviewed before production authentication is enabled; no refresh,
global JWT revocation or invitation activation is added. No commit, push, remote PR
update, ready-state change or merge was performed, and no approval is recorded here.

## P2-019: staff onboarding (18 November 2026)

Owner approved exact verified Cognito subject plus explicit invitation acceptance, and
required stale event-assignment invalidation and invitation revision checks. Implemented
locally on `task/P2-019-staff-onboarding`; **not complete or independently approved**.
Historical invitation limitations above describe earlier work and are superseded here.

- AWS SDK provisioning adapter preserves `IdentityProvisioner`, resolves provider `sub`
  before database lookup, handles existing users/duplicate races/failures and never links
  by email. Default is disabled; development/test cannot enable live provisioning.
- Migration 0007 adds revision enforcement and restricted self-invitation resolvers.
  Existing active-membership resolution and frozen v0.2 are unchanged.
- Own invitation list/accept APIs lock/recheck identity, organization, membership and
  revision, set tenant context in the write transaction, and audit one activation.
  Unrelated/revoked/stale acceptance is denied; multiple organizations are independent.
- Invited-only opaque sessions reach `/invitations`, never protected dashboards. Existing
  JWT/state/PKCE/nonce checks, CSRF protections, expiry and logout are preserved.
- Revocation/reinvitation/role changes revoke old active event assignments and audit them
  transactionally. Assignment writers share the membership lock. Acceptance restores
  none; fresh authorized assignments restore only explicitly selected event access.

| Verification | Final result |
|---|---|
| Locked Python dependencies | `uv sync --locked --offline` passed; boto3 and transitive additions only |
| Ruff format/lint | Passed, 62 Python files |
| Strict mypy | Passed, 31 API source files |
| PostgreSQL harness | **219 tests and 72 contract subtests passed**, no skips; PostgreSQL 17.12 |
| Frozen SQL/migrations | Six original suites, upgrades 0001-0007, seven additional SQL suites and populated upgrade repair/audit/rollback plus scoped API event checks passed |
| Web tests/typecheck/build | **110 tests**, TypeScript and Next.js production build passed |
| Earlier built-app HTTP smoke | Unauthenticated redirects/no-store; session required for acceptance; simulated cross-origin action aborted by framework; not rerun for API/test-only security follow-up |
| Repository checker | Pre-existing CRLF/hash failure persists; all ten committed hashes and normalized working content match; no frozen edits |
| Diff hygiene | `git diff --check` passed; private env files remain ignored |

QA used synthetic .invalid identities and SDK Stubber responses only. Because the root
bootstrap DSN targeted an unavailable port, installed PostgreSQL binaries initialized a
separate temporary QA cluster with an ephemeral password/loopback port. The existing
harness created/dropped only its disposable `marathon_photo_test_*` database and LOGINs;
the cluster was stopped afterward. Development/legacy data and private env files were
unchanged. No Docker, AWS provisioning, outbound messages or live user creation occurred.

The final pytest warnings are the existing Starlette/httpx TestClient deprecation and
Alembic's legacy path-separator configuration exercised by the new migration test.
The built-app smoke was unauthenticated HTTP, not authenticated browser acceptance.
Owner-reported P2-013 live login evidence remains distinct; no live P2-019 provisioning,
callback replay or timed expiry is claimed.

The requested security-review changes are implemented locally: organizer staff writes
now serialize on the organization before actor/target membership locks, recheck current
authority, and retain identity/organization/actor locks through tenant mutation/audit
commit. Last-owner counts share the organization lock; suspension uses its existing
conflicting lock. Acceptance takes the same organization lock. New tests pause actual lock holders and require
`pg_blocking_pids` evidence of a competing blocked transaction, covering both lifecycle
orders, owner removal, administrator revocation/demotion and organization suspension
during membership, invitation and assignment writes, with committed/denied audit checks.
The latest independent REQUEST CHANGES follow-up replaces organization `FOR UPDATE`
with `FOR NO KEY UPDATE`, preserving staff/acceptance/status serialization while allowing
event/audit FK `KEY SHARE`. Controlled event-edit/assignment and event-edit/revocation
interleavings in both lock orders prove the former cycle is removed, with valid editor
authority, expected access and audit results. The separate event authority race remains
unfixed in P2-020; these tests do not establish application-wide strict revocation.

Uncommitted migration 0007 now intentionally revokes only active legacy assignments
of invited/revoked memberships and writes one system invalidation audit per change.
Existing active-member assignments and fresh post-upgrade assignments remain valid.
The populated 0006-to-0007 test verifies repair rollback on audit failure, unchanged
memberships/invitation states/security grants, then real scoped HTTP acceptance and
event denials for both photographers and viewers. Actual concurrent identity INSERTs,
identity disabling, acceptance/lifecycle races and failure after audit INSERT are also
covered with PostgreSQL evidence. Frozen schema/suites and events.py are unchanged.
These implementer-run fixes/results require independent re-review; no approval is claimed.

Independent security/schema review of 0007 and onboarding, full independent QA, actual
browser acceptance, applicable eventual-head CI and human approval remain outstanding.
Shared session storage is required before production web authentication; production login
remains disabled. Future AWS/IAM/pool-trigger and initial credential delivery need separate
authorization/validation. No commits, pushes, PRs, ready-state changes, merges or deployment.

See [task P2-019](../../tasks/P2-019.yaml) and the
[implementation, checklist and exact file inventory](../implementation/staff-onboarding.md).

## P2-020: event authority through commit (18 November 2026)

All eight event workspace mutation functions now use P2-019's shared transaction guard:
active identity `SHARE`, organization `NO KEY UPDATE`, active owner/admin membership
`SHARE`, then existing resource locks and mutation/audit commit. This covers event
creation, details/brand colour, publication status, logo/cover references, race creation
and editing, and checkpoint creation and editing. No migration, database grant change
or frozen baseline edit was necessary. Tenant context and assigned-staff capability
restrictions remain intact.

The new PostgreSQL regressions use real least-privilege connections and
`pg_blocking_pids` to prove waits in both withdrawal/mutation orders for revocation,
demotion, identity disabling and organization suspension. They cover exact state/audit
results, denied retries, authority retained during resource/FK waits, post-audit/pre-commit
waits, and rollback after real audit INSERT failure. P2-019's event/staff API tests now
expect early organization serialization; a separate probe retains its earlier-resource
writer/organization FK cycle in both orders, so `NO KEY UPDATE` compatibility remains tested.

Local QA uses Python 3.13.17, PostgreSQL 17.12 and Node 24.14.1, the existing installed
locked API virtualenv and npm dependencies. `uv` is unavailable on this shell's PATH;
equivalent virtualenv executables run the documented commands. PostgreSQL runs in fresh
temporary loopback-only clusters with generated credentials. The existing harness creates
and removes only its disposable `marathon_photo_test_*` databases and LOGIN roles; each
cluster is stopped and removed afterward. Sandbox worker/process restrictions required
running the isolated cluster and Node workers outside the filesystem sandbox. No
development/production database, AWS service, email or real participant data was used.

| Local verification | Result |
|---|---|
| Ruff format/lint | Passed; 63 Python files |
| Strict mypy | Passed; 31 source files |
| Repository integrity / frozen hashes | Passed without baseline changes |
| Web typecheck / tests / production build | Passed; 110 tests, no skips |
| Initial full PostgreSQL harness | Passed; 350 tests and 72 contract subtests, no skips |
| Expanded full PostgreSQL harness | **388 tests and 72 contract subtests passed**, no skips; 403.04 seconds; all 169 new P2-020 cases included |
| Diff hygiene | `git diff --check` passed |

The PostgreSQL harness includes all six frozen SQL suites, upgrades 0001-0007, all seven
migration SQL suites, and populated migration repair/rollback checks. Existing Starlette
TestClient and Alembic path-separator deprecation warnings remain. No new live browser
acceptance or hosted CI is claimed. Both temporary clusters were stopped and removed.

P2-020 stays **in progress and a release blocker** until independent security review
(`schema_or_security_invariant`), independent full QA, hosted CI and exact-head human
approval. Implementation-session tests are not independent approval. Organization-wide
write serialization and two retained connections require load/timeout review. Branding
storage is not transactional with PostgreSQL: denied/failed reference saves may leave
unreferenced private objects, and deletion policy remains separately gated.

Inspection found similar authority windows in roster import store/commit/discard and
pricing writes; platform-admin functions use a separate protocol requiring review.
These remain outside this event-workspace hardening; no application-wide strict
revocation claim is made. See the [complete scope and lock design](../implementation/event-mutation-authorization.md)
and [task/file inventory](../../tasks/P2-020.yaml). No commit, push, PR change, merge or deployment occurred.

## P2-019/P2-020 independent-review follow-up

The reviewer identified two defects in the initial guard: losing its separate identity
backend could release identity authorization before tenant commit, and low-capability
callers could queue on an organization lock before rejection. Earlier sections describe
that superseded design and its historical test results.

Migration **0008** adds a private FORCE RLS ticket table and two restricted SECURITY
DEFINER functions. Identity-only issuance binds the exact verified subject, tenant,
tenant session LOGIN, backend PID and xid8. App-only, single-use redemption locks the
active user row in the **same tenant transaction** as organization/membership/resource
locks and audit. Issuer loss cannot release that lock; losing the tenant backend instead
rolls back mutation/audit with it. P2-019 acceptance and every shared staff/event write
use the corrected protocol. No direct app-user access or inherited guard-role privilege
is granted to API principals; the new NOLOGIN owner, ACLs, search_path and caller checks
are covered by SQL and real-LOGIN tests. The trusted identity adapter remains an existing
security boundary, not a defense against compromise of identity credentials.

Non-locking capability checks run before row-lock acquisition and fail-fast admission;
authoritative checks remain in the final transaction. Guarded transactions have local
2s lock/5s statement/10s idle-transaction limits, and pool checkout is bounded at 1s.
Timeout/admission failure returns generic 503 with rollback. Each Database instance
admits two guarded transactions per organization/four total, preserving space in its
two ten-connection pools for other work. This is process-local backpressure, not
distributed fairness: global saturation can reject any tenant's new writes. Load,
abuse controls and deployment capacity still require review.

New PostgreSQL tests terminate real issuer/tenant backends **after audit INSERT and
before tenant commit**, across all nine event HTTP cases and membership, invitation,
assignment and acceptance paths. Real `pg_blocking_pids` waits prove disabling cannot
overtake tenant commit after issuer loss; tenant loss yields complete rollback. Tests
also cover identity/tenant/backend/transaction/LOGIN rebinding, expiry/replay, private
table and function access, temporary-object shadowing, prompt low-privilege denials,
timeout rollback and another organization's writes while one organization is blocked.
Existing authority-withdrawal and FK deadlock probes remain in the complete harness.

Current local evidence: Ruff, strict mypy and repository integrity pass; web typecheck,
all **110 tests** and production build pass. The final full PostgreSQL harness passed
**438 tests and 72 contract subtests**, no skips, in **478.05 seconds**, including all
**50 new review regressions**. All six frozen SQL suites, upgrades 0001-0008 and eight
migration SQL suites passed; populated 0007 repair/rollback assertions remain, followed
by 0008 before current runtime checks. Ruff covered 65 Python files; strict mypy covered
31 source files. Six deprecation warnings remain in the existing Starlette/Alembic
categories. `git diff --check` passes. PostgreSQL verification uses only new disposable loopback clusters and
`marathon_photo_test_*` databases. Frozen v0.2 remains unchanged. No development or
production database, AWS service, email, commit, push, PR change or deployment is used.
All temporary clusters, including the initial corrected migration-loader check, were
stopped and removed. Existing installed locked virtualenv executables were used because
`uv` was unavailable on PATH; no dependencies changed.

Migration 0008 and this revision require **independent security/schema re-review**, full
independent QA, hosted CI and exact-head human approval. Both tasks remain incomplete;
no independent approval is claimed. Tickets expire in 30 seconds and are pruned in
bounded batches on subsequent issuance; maintenance/table growth needs operational
review. Private branding orphan handling and separately scoped roster/pricing/admin
revocation work remain unchanged. See the [design](../implementation/event-mutation-authorization.md)
and [task record/file inventory](../../tasks/P2-020.yaml).

## P2-020 remaining review conditions

The follow-up adds a populated 0007-to-0008 migration test with failure injected at the
final Alembic version UPDATE, after every new object and EXECUTE grant exists. Exact
data/catalog/permissions/roles/stamp snapshots must match 0007 after failure; retry and
already-applied no-op are checked. New and safe pre-existing owner cases plus unsafe
LOGIN/SUPERUSER/BYPASSRLS/CREATEDB/CREATEROLE/REPLICATION and both role-membership
directions are covered. Cluster-wide owner names are isolated test aliases, never the
existing real guard role; the actual migration SQL/DDL and version bookkeeping execute
in disposable databases without mocked query results.

Savepoint tests document PostgreSQL's real behavior: rollback restores consumed tickets
and releases identity locks acquired after the savepoint. Same-root-xid redemption can
succeed again only with a current active identity and an unexpired bound ticket; identity
disabling between rollback and redemption denies it. The shared application guard now
requires one root transaction before identity acquisition. It rejects nested or manual
transaction control and multiple-statement SQL, prevents continued SQL/final commit even
after caught rejection, and leaves final commit/cleanup rollback to the tenant context.
Tests inject caught control attempts after audit INSERT across all 13 event/staff/acceptance
cases and verify full rollback and fresh-request recovery. No new migration is required.

The three-organization saturation test observes four genuine A/B lock waits. C's reads
remain available, but its guarded writes safely return 503 with no mutation/audit until
one slot is freed. Cancelling a waiter restores C write progress while other waits remain;
releasing blockers restores all admission and pool capacity. This meets bounded-resource
and safe-failure goals, **not guaranteed unrelated-tenant write availability/fairness**.
SRS targets are proposed and no quantitative fairness/SLA commitment is approved. The
[design assessment](../implementation/event-mutation-authorization.md#three-organization-availability-assessment)
compares retained fail-fast admission, reduced/reserved occupancy and a bounded fair
scheduler. No new admission/scheduling architecture is introduced without that decision.

The final full run passed **504 tests and 72 contract subtests**, no skips, in
**568.67 seconds**. The 66 new cases comprise 10 migration rollback/owner checks,
2 native savepoint/redemption checks, 52 post-audit control-attempt cases across 13
mutations, 1 Session savepoint attempt before identity acquisition, and 1 three-organization
saturation/recovery case. Six frozen SQL suites, upgrades 0001-0008 and all eight migration
SQL suites passed. Ruff format/lint (67 Python files), strict mypy (31 sources), repository
integrity, YAML/inventory/diff checks and web typecheck/110 tests/production build passed.
The 30 warnings are existing Starlette/Alembic deprecation categories, with extra Alembic
invocations from migration tests. The disposable cluster, test databases and isolated
owner-role aliases were removed. No development/production database or AWS was accessed;
no messages, commits, pushes, PR changes, merges or deployments occurred.

Both P2-019/P2-020 remain incomplete:
independent security re-review, full independent QA, hosted CI and exact-head human
approval are still required. The root guard is an application protocol, not protection
against malicious raw-credential code bypassing SQLAlchemy/using direct DBAPI control.
Private branding orphans, trusted identity credentials, traffic-driven ticket cleanup
and separately scoped roster/pricing/admin revocation remain existing limitations.

## P2-020 nested-comment transaction-control follow-up

The remaining MEDIUM review finding is implemented locally. The shared P2-019/P2-020
root guard no longer strips comments with a regex. It enforces one unquoted
SELECT/INSERT/UPDATE through a lexical scanner that counts nested PostgreSQL comments
and recognizes line comments, quoted identifiers/strings, E strings and dollar quotes.
All transaction operations, multiple statements and unsupported/malformed lexical forms
fail closed before execution. Caught rejection poisons subsequent SQL and final commit;
only cleanup rollback is permitted. The [implementation notes](../implementation/event-mutation-authorization.md)
define the deliberately restricted syntax and distinguish it from full SQL grammar
validation, which remains PostgreSQL's responsibility. No migration, grant, RLS,
admission or authorization-lock-order change is introduced.

The added tests include the three reported nested-comment COMMIT/ROLLBACK/SAVEPOINT
commands before identity acquisition and after real mutation/audit INSERT across all
13 guarded mutation cases. They deliberately catch rejection, prove identity disabling
still waits using `pg_blocking_pids`, require exact mutation/audit rollback, deny the
disabled actor, reject old-ticket redemption in a new root transaction and verify fresh
request/pool/admission recovery. Legitimate quoted SQL is also executed under the real
authorized PostgreSQL transaction; existing event/staff SQL remains covered by the full
harness. Independent review and release gates remain outstanding.

Final verification passed **657 tests and 72 contract subtests**, no skips, in
**664.48 seconds** on isolated PostgreSQL 17.12. All **153 new cases** passed: 98
lexical tests and 55 real PostgreSQL tests (13 legitimate statements, 3 pre-identity
attempts and 39 post-audit attempts). Six frozen SQL suites, migrations 0001-0008,
all eight migration SQL suites, Ruff format/lint (69 Python files), strict mypy
(32 sources), repository integrity/YAML/inventory/diff checks and web typecheck,
110 tests and production build passed. The 30 warnings are existing Starlette/Alembic
deprecation categories. An initial run's 13 test-unpacking errors were corrected;
the targeted 13-case rerun and final complete rerun passed. All three disposable
clusters were stopped and removed. No frozen schema, dependency, migration, grant or
lock ordering changed in this follow-up; no development/production database, AWS,
messages, commits, pushes, PR changes, merges or deployments were used.

P2-019/P2-020 remain **in progress**. Independent security re-review, independent full
QA, hosted CI and exact-head human approval remain required. The existing raw-DBAPI
trust boundary, admission fairness limitation, trusted identity issuer, traffic-driven
ticket cleanup, branding storage orphans and unreviewed roster/pricing/admin mutation
scope remain documented limitations.

## P2-014: Platform Admin Fee Contract Viewing

Implemented locally on 18 November 2026; **protected, in progress pending independent
review and release evidence**. The owner explicitly expanded the original web-only
task to permit the minimum read API. Migration 0009 adds one exact organization/event
read function using S12's existing resolver, active-admin guard, fixed search path and
identity-only EXECUTE. Existing table grants, RLS policies, fee rules and mutation audits
are unchanged. The API and readiness checks use separate identity credentials, with
no direct contract-table access. Frozen v0.2 and its six suites remain unchanged.

The existing dashboard design now includes a saved-contract lookup, persisted details
after saving, all four stored statuses, participant tier/count, fixed fee, included
photos, overage price, currency and acceptance time. GET money values are exact decimal
strings in minor units. Loading, initial, missing, invalid and safe retry states are
covered; expired/revoked access uses the existing guards. No event discovery or new
contract lifecycle behavior is introduced.

Local web typecheck, **118 tests**, production build, Python Ruff formatting/lint
(71 files), strict mypy (32 sources), frozen-baseline checks, YAML/diff checks and both
dependency audits and `uv 0.9.10 sync --locked --offline` passed (lockfile unchanged).
Focused real-PostgreSQL verification passed **23 tests** with
639 deselected, all six frozen SQL suites and all nine migration SQL suites. The final
complete run passed **662 tests and 72 contract subtests**, no skips, in **702.40 seconds**.
All migrations 0001-0009 and all SQL suites passed. The 37 warnings are existing
Starlette/Alembic deprecation categories, with extra migration-test invocations.
Earlier runs exposed stale migration-suite head checks and cascading synthetic-contract
fixture cleanup failures; both were corrected before the final passing run.
Populated migration tests prove
existing-data/ACL/RLS preservation, no-op retry and atomic rollback on a late failure.
The API attack matrix includes the new route. All database work uses a fresh disposable
PostgreSQL 17.12 cluster and random test databases; temporary clusters are cleaned up.

The [implementation and exact file inventory](../implementation/platform-admin-fee-contract-viewing.md)
and [P2-014 task record](../../tasks/P2-014.yaml) document the justified scope expansion.
Independent full QA subsequently passed on 19 November 2026 for its recorded snapshot.
Authenticated synthetic-data browser acceptance also **PASSED** on that date: all 16
final Playwright/Chrome scenarios exercised actual Next.js, FastAPI, signed local OIDC
and isolated PostgreSQL 17.12. The browser exposed a draft save-to-read redirect defect;
the shared flash helper now preserves existing query selectors, with one regression.
Web typecheck, 119 tests and production build passed after the correction. The
[browser report](../api/P2-014-browser-acceptance-2026-11-19.md) records observed pages,
API responses, screenshots, cleanup and an initial synthetic JWKS transport deviation.
Independent review/QA confirmation of the new correction, outstanding exact-head
`schema_or_security_invariant` / `product_scope` evidence, hosted CI and human approval
remain required. No self-approval or phase completion is claimed. No development/production
database, real data, outbound messages, payments, commits, pushes, PR changes, merges or
deployments were used. Disposable test services, database, roles and helper files were removed.

### P2-018 independent acceptance corrections (19 November 2026)

Corrections for F1-F4 and C1-C2 are implemented locally from baseline
`110d475cb40f6e6525255efe82363b0bc2af7931`. The separate acceptance worktree and its
evidence remain read-only. See the [detailed correction report](../implementation/P2-018-acceptance-corrections.md)
and [new verification evidence](../api/P2-018-corrections-evidence-2026-11-19/).

Authenticated LOGIN verification, exact monetary response strings, post-action shared
layout refresh, task YAML validation and operation availability labels are covered by
new regressions. This implementing session grants no approval. Independent security
review, independent full QA, hosted CI and exact-head human approval remain outstanding.
P2-018 and Phase 2 are not complete.
