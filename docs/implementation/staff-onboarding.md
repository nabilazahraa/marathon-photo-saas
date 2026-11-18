# Staff onboarding (P2-019)

Implemented locally on `task/P2-019-staff-onboarding`, 18 November 2026. **Not complete
or independently approved.** Owner approval covers the activation rule and implementation
plan, including migration 0007 and stale-assignment remediation. Independent security/schema
review and full independent QA remain required by AGENTS.md. No commit, push, PR or deployment.

## Identity and provisioning

The existing `IdentityProvisioner.ensure_user(email_normalized)` interface is preserved.
`CognitoProvisioner` uses the locked AWS SDK and the fixed configured Cognito pool. For the
approved email-sign-in pool it performs `AdminGetUser`, creates only on `UserNotFoundException`,
and resolves the canonical provider user's immutable `sub`. Creation uses
`MessageAction=SUPPRESS`, `ForceAliasCreation=False`; it never asserts `email_verified`,
resets passwords, transfers aliases, enables users, or assigns Cognito groups.

Existing-user responses must be enabled, usable (`CONFIRMED`/`FORCE_CHANGE_PASSWORD`),
have the expected email and a valid immutable subject. Email is only a provider lookup
input/contact check. Application lookup is by returned subject; an existing database email
with a different subject or ambiguous database identity returns 409. Inactive app users
are refused. The unique subject insert handles concurrent provisioning; duplicate
membership invitations return 409. Provider failure returns a generic 503/409 and creates
no membership. Provider errors, responses and personal fields are never included in errors
or audit metadata. A future provider creation followed by database failure can leave a
provider-only user; retry resolves that user rather than deleting or relinking identities.

**Development configuration:**

```powershell
# Keep this in the ignored root .env, or set it in the API terminal:
$env:MARATHON_STAFF_PROVISIONING = 'disabled'
```

The default is disabled. Settings reject `cognito` provisioning in development/test;
the factory checks disabled mode before constructing an SDK client or resolving AWS
credentials. Therefore all email-driven invitation creation returns 503 locally, including
known database emails. No database-email fallback exists. Tests explicitly inject fakes or
an SDK client protected by `botocore.stub.Stubber`, with static synthetic credentials.

Future owner-authorized production configuration can select `cognito` with the fixed
`MARATHON_COGNITO_ISSUER` and a workload IAM role limited to `AdminGetUser`/`AdminCreateUser`
on that pool. No access keys belong in templates. This task did not enable that mode,
inspect/change IAM or pool triggers, contact Cognito provisioning APIs, create users or send
messages. Validate pool configuration/triggers and authorize initial credential delivery
before enabling it: suppressed delivery alone does not let a new user obtain a password.
See [AWS AdminCreateUser](https://docs.aws.amazon.com/cognito-user-identity-pools/latest/APIReference/API_AdminCreateUser.html)
and [AdminGetUser](https://docs.aws.amazon.com/cognito-user-identity-pools/latest/APIReference/API_AdminGetUser.html).

## Authentication-only invitation access

The existing Cognito login flow validates signed tokens, exact subjects, PKCE/state/nonce
and deadlines. API authentication still requires an active app user. Session admission
allows existing active staff/platform admins, or users with their own eligible invitations.
Users without any of those are refused. A pending membership is never put into the active
viewer membership list. Existing access tokens stay server-side in the opaque session.

The callback/login can redirect through `/dashboard`; its `requireViewer` guard redirects
users without active access to `/invitations` before dashboard content is rendered. Every
organization/event API call retains live membership, role and assignment checks. The separate
invitations page uses authenticated `staffClient`, lists only own invitations and offers
explicit accept forms and sign-out. Users who lose all access see no workspace permissions.

The existing POST Server Action and Next.js origin checking remain in effect; no allowed
origins are broadened. Form selectors/revisions are validated, identity comes from the
current server session, and the API independently verifies the access token. Only the
membership selector and revision are sent; no email, subject, user, organization or role
authority is accepted. Fixed flash codes avoid reflecting errors. Pages/API responses use
no-store. Acceptance reloads active API access and revalidates navigation without refreshing
tokens or extending the cookie/session deadline. Logout remains local session revocation
plus Cognito logout. Production web authentication remains disabled pending a shared store.

## Database and acceptance transaction

Apply only reviewed numbered migrations through Alembic. Frozen v0.2 and its six SQL
suites are unchanged; no ORM DDL or invitation table is added.

Migration 0007 adds `invitation_revision` and an update trigger. Role edits, revocation
and reissue advance it; invited-to-active acceptance preserves it. Clients cannot override
the counter. Membership user/organization binding is immutable. Read-only invitation
resolver functions use the existing NOLOGIN/NOBYPASSRLS role, fixed search path and
identity-only execution grants. Only `app_users(id,status)` is additionally readable by that
resolver. Neither app/public/worker roles nor PUBLIC gain function execution. The existing
active-membership resolver is untouched. As with S2, the identity principal is trusted to
supply a user ID resolved from a verified subject, never an untrusted request body.

**Upgrade data repair:** the uncommitted 0007 migration now revokes only active event
assignments whose membership is already `invited` or `revoked`. Pre-0007 revoke/reissue
could leave these legacy grants active; acceptance must not revive them. Each changed
assignment gets one `staff_assignment.invalidated` system audit (`actor_user_id = NULL`,
fixed `source: migration_0007` / `reason: legacy_inactive_membership`) in the same
Alembic transaction. Existing active memberships' assignments and already-revoked
assignments are unchanged. Membership status/role/identity are not rewritten. A failed
audit aborts the data repair, DDL and version stamp together. This is a deliberate,
bounded data change in a migration awaiting independent schema/security approval.

It runs once on upgrade. New-flow assignments explicitly made after upgrade, including
ones made while an invitation is pending, remain intact on acceptance. There is no
unconditional acceptance-time assignment wipe. Stop old writers during an eventual
authorized migration; do not run mixed old/new application versions across this change.
No development/production database has been upgraded in this task. If an earlier copy
of uncommitted 0007 was applied elsewhere, do not alter its Alembic stamp or replay it;
obtain a separately reviewed corrective migration for that database.

`GET /v1/staff/invitations` lists own invited memberships of active organizations only.
`POST /v1/staff/invitations/{membershipId}/accept` requires a positive integer
`invitationRevision`. It resolves own membership eligibility without blocking row locks,
then uses migration 0008's identity-issued transaction ticket to lock the active app user
on the tenant connection. It locks the active organization against suspension and the membership
against lifecycle changes, rechecks ownership/state/revision, and changes only status.
The membership and one privacy-safe `membership.accepted` audit commit together. The
identity connection is closed after ticket issuance; the tenant transaction owns every
authorization lock through commit. Issuer backend termination cannot release identity
protection; tenant backend termination rolls back the mutation and audit together.

Staff membership/invitation and event-assignment writes use the same organization-level
serialization as acceptance. The lock order is active app user (shared, tenant
transaction), organization (`FOR NO KEY UPDATE`), actor membership (shared),
target membership (exclusive), then assignments. Organization status and current actor
role/status are checked after acquiring the organization lock, rather than trusting the
earlier request snapshot. Owner counts are read under this lock. Two owners removing
each other cannot both succeed; a request waiting behind actor revocation/demotion or
organization suspension fails authorization. If the privileged write obtains the lock
first, the authority change waits until that write and its audit have committed.

`NO KEY UPDATE` conflicts with other staff/acceptance serialization locks and the
platform status function's `FOR UPDATE`. It permits foreign-key `KEY SHARE` locks:
event editing can hold an event `FOR UPDATE`, while an assignment/invalidation waits
for that event and retains its organization lock. The event audit can still take its
organization FK lock and commit, breaking the previous organization/event lock cycle.
Organization keys are not changed by these staff operations. This compatibility is
verified under real held locks in both acquisition orders, in addition to the existing
owner-removal and authority-withdrawal tests.

The existing platform organization-status function already takes the conflicting
organization lock. Direct operational membership writers must follow this lock order
too; application locking is not a new database constraint on privileged operator SQL.
The provider/global identity provisioning phase remains separate from the final tenant
transaction, which rechecks authority before granting any membership. External provider
side effects cannot be rolled back with tenant SQL; no live provisioning is enabled.

Invalid/expired tokens or inactive identities return 401; unrelated/revoked/unavailable
invitations return 404; stale revisions return 409; malformed/extra fields return 422.
Repeated acceptance of the same active revision returns 200 without another activation
event. Concurrent acceptance serializes to one transition and one event. Multiple
organization invitations are independent. Acceptance never creates event assignments or
platform-admin grants. Owner/admin invitation restrictions remain unchanged.

**P2-020 independent-review follow-up:** the shared guard now also protects all event
workspace mutations. The original separate-backend identity lock was insufficient
under backend loss and is superseded by migration 0008. The app role cannot mint a
ticket, inspect the private FORCE RLS ticket table or impersonate another identity by
passing its UUID/GUC. The identity role remains the trusted verified-subject adapter;
compromise of that principal is outside this boundary. See the
[full owner/ACL/search_path and transaction design](event-mutation-authorization.md).

Staff writes reject non-owner/admin capability before blocking locks and recheck it
inside the final transaction. Acceptance rejects unrelated invitations before locking.
Guard waits are bounded: 2s lock timeout, 5s statement timeout, 10s idle-transaction
timeout and 1s pool checkout. Timeout/admission failure returns generic 503 and rolls
back. Process-local admission allows two guarded transactions per organization/four
total, preserving pool capacity for unrelated work. This is bounded backpressure, not
distributed fairness or abuse prevention. Independent security/schema review of 0008,
full QA, hosted CI and human approval remain outstanding. Roster, pricing and platform
admin mutations remain outside this guarantee; no application-wide strict revocation.

The remaining P2-020 conditions qualify ticket "single use": deletion and identity locks
follow PostgreSQL savepoint rollback semantics. The shared application guard now requires
one root transaction, rejects nested/manual transaction control, and prevents continued
SQL/commit after rejected attempts, even if caught. The populated 0007-to-0008 rollback
and unsafe-owner tests are recorded in P2-020. Three-organization saturation demonstrates
that A/B can deny C's guarded writes until a slot recovers; reads remain available.
This bounded fail-fast policy does not establish fair multi-tenant write availability.

The shared guard's nested-comment follow-up replaces regex validation with a single
SELECT/INSERT/UPDATE allowlist. A lexical scanner handles nested/line comments, quoted
identifiers/strings, E strings and dollar quotes; multiple statements and unsupported
or malformed lexical forms fail closed. Caught rejections poison the entire root and
retain authorization locks until cleanup rollback. The same post-audit PostgreSQL
regressions cover staff membership, invitations, assignments and acceptance as well as
all event writes; see the [exact envelope and limits](event-mutation-authorization.md).

## Event-assignment remediation

Revocation, reinvitation and role changes lock the membership, revoke its active event
assignments, and record one `staff_assignment.invalidated` audit per affected event in
the same tenant transaction. Reinvitation also invalidates legacy stale assignments on
already-revoked memberships. Event assignment writers take the same membership lock:
an assignment that wins the race is revoked; a writer after revocation is refused.
Audit failure rolls back both the membership and assignment changes.

Acceptance never restores old assignments. An authorized owner/admin must explicitly save
fresh assignments, with the existing photographer pairing rule and tenant/event checks.
A photographer regains only the explicitly assigned event's metadata/upload capabilities,
never another event, roster, billing or platform administration. Owner/admin organization
roles retain their existing organization-wide capabilities independently of assignments.

## Verification and acceptance checklist

All results below are automated/synthetic. No live P2-019 onboarding flow is claimed.
The owner's 17 November P2-013 login results remain historical evidence for login only;
see [Cognito staff login](cognito-staff-login.md). They do not establish invitation,
live callback replay or timed-expiry acceptance.

The table below is historical pre-0008 verification. The independent-review follow-up
uses migration 0008 and the corrected guard; current results are tracked in
[P2-020](../../tasks/P2-020.yaml) and the latest Phase 2 progress section. In particular,
the repository checker now passes, and bounded contention timeouts have been added.
Current final evidence: **657 tests + 72 contract subtests** in the complete
PostgreSQL/API harness, no skips, in **664.48 seconds**. This includes **153 new
nested-comment/allowlist cases**, the earlier 66 remaining-condition cases and 50 review
cases; six frozen SQL suites and eight migration suites passed.
Ruff on 69 Python files, strict mypy on 32 sources, repository integrity and web
110 tests/typecheck/build pass. Independent approval remains outstanding.

| Check | Evidence |
|---|---|
| Final full database run | Isolated local PostgreSQL 17.12 cluster; existing `scripts/db.py test`; **219 tests and 72 contract subtests passed**, no skips |
| SQL/migrations | Six frozen suites, Alembic 0001-0007 and `db/tests/10` through `70` passed; populated 0006-to-0007 repair/audit/rollback, scoped HTTP acceptance/event access, and already-applied no-op passed in a second disposable database |
| Web | 110 tests, TypeScript and production build passed |
| Python static checks | Ruff formatting/lint: 62 files checked; strict mypy: 31 source files passed; `uv sync --locked --offline` passed |
| Earlier built-app HTTP smoke | Separate loopback port: `/invitations` and `/dashboard` return 307 to login with no-store; unauthenticated acceptance redirects to login; simulated cross-origin acceptance is aborted by Next.js (HTTP 500). Not rerun for this API/test-only follow-up |
| Repository checker | Fails on pre-existing frozen working-copy CRLF/hash mismatch; all ten committed hashes and CRLF-normalized working copies match; frozen files untouched; `git diff --check` passed |

The pre-0008 pytest warnings are the existing Starlette/httpx TestClient deprecation and
Alembic's legacy `prepend_sys_path` separator configuration (exercised by the new test).
There are five warning occurrences: one Starlette and four Alembic invocations.
The HTTP smoke used no authenticated session and proves neither authenticated browser
acceptance nor live Cognito onboarding. No new timeout, token refresh or CSRF exception was added.

PostgreSQL tests exercise actual scoped LOGIN principals, exact-subject/same-email denials,
all membership roles, invited-only restrictions, multi-organization isolation, revocation,
stale/reissued/modified revisions, concurrent acceptance, one audit, assignment invalidation,
newly authorized event permissions and staff concurrency. Failure-injection tests
verify complete rollback on audit and SDK errors, with no partial identity or membership creation.
No SQL query results are mocked.

The security-review follow-up replaces HTTP-start barriers with a database lock-wait
observer. It pauses the winning request after PostgreSQL acquires its lock and requires
`pg_blocking_pids` to show the competing API transaction waiting on that winner before
either can proceed. Both orders are covered for acceptance versus revocation/role edits,
assignment versus revocation, and administrator revocation/demotion or organization
suspension versus membership, reinvitation and assignment writes. Mutual owner
revocation/demotion is tested with exactly two active owners, both winner identities;
one owner remains and denied writes produce no audit. Concurrent duplicate acceptance
and invitations also prove a real wait, one transition and one audit. Existing audit
failure regressions verify rollback of activation and assignment invalidation.

The populated upgrade test preserves active/invited/revoked memberships across every
role, pending/suspended organization invitations, valid active-membership assignments,
platform-admin grants, existing table ACLs/RLS/policies, constraints, role attributes
and role memberships, and the original active-only resolver. All existing memberships
receive revision 1. The test checks the intended restricted column grant and own-only
invitation visibility after upgrade. It injects a real database audit failure, proves
upgrade rollback, then retries successfully. Legacy grants on invited/revoked memberships
are revoked and audited exactly once. Real scoped-login HTTP acceptance/event checks
then prove both photographer and viewer users cannot reach the old events, while valid
existing access and fresh assignments to different events survive, including repeated
acceptance. Revoked memberships are tested through explicit reissue as well.

Additional controlled races prove that concurrent identity inserts actually wait inside
`INSERT ... ON CONFLICT` for the same subject (same-organization and two-organization
invitations), with one identity and one audit per created membership. Identity disabling
versus acceptance/staff writes is exercised in both orders. Failures after a real audit
INSERT roll back membership status, role, revision, assignments and audits. The SQL suite
checks immutable subject/tenant bindings and one revision increment for a combined edit.
Cross-module deadlock tests keep the event editor independently authorized: they prove
FK lock compatibility and final assignment revocation, not closure of P2-020.

The existing harness creates/removes only `marathon_photo_test_*` databases and scoped
test LOGINs. The root bootstrap DSN initially pointed to an unavailable port, so QA used
installed PostgreSQL 17 binaries to initialize a separate temporary cluster in ignored
`.venv` storage on a temporary loopback port, with an ephemeral password. The existing
development instance, data and private environment files were untouched. The test database
was dropped and temporary cluster stopped; no Docker dependency was introduced.

Standard reproduction with a valid **local QA bootstrap connection**, never an API DSN:

```powershell
$env:PSQL_BIN = 'E:\PostgreSQL\17\bin\psql.exe'
$env:MARATHON_STAFF_PROVISIONING = 'disabled'
uv sync --locked --project apps/api
uv run --project apps/api python scripts/db.py test
uv run --project apps/api ruff format --check apps/api scripts db/migrations
uv run --project apps/api ruff check apps/api scripts db/migrations
uv run --project apps/api mypy --strict apps/api/src
Push-Location apps/web
npm run typecheck
npm test
npm run build
Pop-Location
python3 scripts/check_repo.py
```

Do not bootstrap/reset development databases to run tests. A future approved browser QA
environment must contain synthetic Cognito-subject-linked invitations through a reviewed
fixture/operator process; this task intentionally provides no development bypass or session
minting route. Test own-only listing and dashboard refusal, view current organization/role,
accept one invitation, verify fresh access, independently accept a second, revoke/reissue
and replay a stale acceptance, verify assignments remain inaccessible until freshly saved,
then sign out and check expiry. Do not record credentials, tokens or callback URLs.

## Independent review and production requirements

- Independent security/schema review of migration 0007, the trusted resolver boundary,
  revisions/locks, assignment invalidation/audits, provider subject resolution and limited
  session admission. Owner product approval does not satisfy this gate.
- Full independent QA, including authenticated browser/CSRF/navigation behavior and the
  concurrent lifecycle cases. Implementer-run tests are evidence, not independent approval.
- Independently re-review P2-020 and migration 0008 before Phase 2 security acceptance.
  Event writes now share the corrected guard; neither task is independently approved.
- Re-review the owner-removal and in-flight authorization fixes and the deterministic
  PostgreSQL race/upgrade evidence. The requested changes have been implemented and
  tested locally; no independent approval is recorded. Per-organization serialization
  reduces same-tenant write concurrency. The tenant connection lasts through commit;
  identity issuance is brief and closes before identity locking. Admission/timeouts bound
  contention; load, pool capacity and distributed fairness still need deployment review.
- Review the eventual exact head and applicable hosted CI after separately authorized
  publication. All work currently remains local and uncommitted.
- Shared protected session/attempt storage before deployed authentication; token refresh
  and global JWT revocation remain unimplemented. No security deadlines were extended.
- Separately authorize and verify production Cognito/IAM/pool-trigger configuration and
  credential/invitation delivery. This task's SDK stubs do not prove live AWS provisioning.

P2-019 and Phase 2 remain incomplete until their required reviews and approvals.

## Changed file inventory

API implementation and dependencies:

```text
.env.example
apps/api/pyproject.toml
apps/api/uv.lock
apps/api/src/marathon_api/cognito_provisioner.py
apps/api/src/marathon_api/database.py
apps/api/src/marathon_api/identity.py
apps/api/src/marathon_api/main.py
apps/api/src/marathon_api/models.py
apps/api/src/marathon_api/onboarding.py
apps/api/src/marathon_api/routers/onboarding.py
apps/api/src/marathon_api/routers/staff.py
apps/api/src/marathon_api/schemas.py
apps/api/src/marathon_api/settings.py
apps/api/src/marathon_api/users.py
```

Database and API verification:

```text
db/migrations/0007_staff_onboarding.sql
db/migrations/versions/0007_staff_onboarding.py
db/tests/70_staff_onboarding.sql
apps/api/tests/test_admin.py
apps/api/tests/test_cognito_login.py
apps/api/tests/test_cognito_provisioning.py
apps/api/tests/test_contract_v0_4.py
apps/api/tests/test_staff.py
apps/api/tests/test_staff_onboarding.py
apps/api/tests/db_races.py
apps/api/tests/test_migration_0007.py
```

Web:

```text
apps/web/next.config.ts
apps/web/src/app/dashboard/layout.tsx
apps/web/src/app/invitations/actions.ts
apps/web/src/app/invitations/page.tsx
apps/web/src/lib/auth/authorize.ts
apps/web/src/lib/invitations.ts
apps/web/src/lib/notices.ts
apps/web/src/lib/types.ts
apps/web/src/lib/viewer.ts
apps/web/src/server/staff.ts
apps/web/tests/invitations.test.ts
```

Documentation and tasks:

```text
docs/api/marathon_photo_openapi_v0_4.yaml
docs/api/phase-2-runtime.md
docs/database/schema-decisions.md
docs/exec-plans/phase-2-progress.md
docs/implementation/cognito-staff-login.md
docs/implementation/staff-onboarding.md
tasks/P2-008.yaml
tasks/P2-013.yaml
tasks/P2-019.yaml
tasks/P2-009.yaml
tasks/P2-020.yaml
```

Private environment files, frozen baseline files and the existing development databases
were not modified. Temporary QA scripts/logs/clusters live only in ignored virtualenv
storage; their servers are stopped and they are not part of this change.
