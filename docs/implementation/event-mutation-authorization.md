# P2-020: event authority through commit

Implemented locally on 18 November 2026; independent security review, independent full
QA, hosted CI and exact-head human approval remain outstanding. P2-020 is incomplete.
Sources: SRS v1.0 server authorization and FR-ORG-03/05, current architecture identity
and tenant invariants, schema decisions S9/S13, and P2-019's transaction guard.

## Mutation inventory

Every write in `apps/api/src/marathon_api/routers/events.py` now enters the existing
`onboarding.staff_transaction` guard before resource locking, mutation or audit:

| Function | Resource operations after authority locks |
|---|---|
| `create_event` | Event INSERT, including unique/FK waits; creation audit |
| `update_event` | Event UPDATE lock; details and brand colour; update audit |
| `set_event_status` | Event UPDATE lock; transition/publication checks and audit |
| `_save_branding` via `upload_event_branding` | Event UPDATE lock; logo/cover reference and audit |
| `create_race` | Race INSERT and FK waits; creation audit |
| `update_race` | Race UPDATE lock; update and audit |
| `create_checkpoint` | Race UPDATE lock; active-race check, checkpoint INSERT and audit |
| `update_checkpoint` | Checkpoint UPDATE lock; update and audit |

`event_scope` and `selected_org` remain discovery/admission checks using server-resolved
tenant candidates. They grant no lasting authority. The final guard runs in fresh
sessions, sets transaction-local tenant context, then checks current stored authority
under RLS. Owner/admin capability is required for all these mutations. Assigned
photographers, viewers and billing staff acquire no event-management capability.

## Lock protocol and serialization

The first implementation kept the identity lock on a separate backend. Independent
review correctly identified that backend termination could release authority while
the tenant transaction survived. That implementation is superseded by migration 0008:

1. Non-locking owner/admin capability preflight; acceptance first resolves own eligibility.
2. Fail-fast admission, then tenant transaction and transaction-local organization context.
3. Identify the tenant backend PID, xid8 transaction ID and session LOGIN. The separate
   identity principal issues a private 30-second ticket for the exact verified subject
   and tenant, bound to those transaction coordinates. Issuance commits and closes.
4. `lock_mutation_identity(ticket)` consumes the ticket and locks the matching active
   `app_users` row `FOR SHARE` **in the tenant transaction**. No user ID is an input.
5. Organization `FOR NO KEY UPDATE`, active check, then active actor membership
   `FOR SHARE` and owner/admin check (own membership `FOR UPDATE` for acceptance).
6. Existing resource locks, mutations and audit INSERT, then one commit/rollback releases
   all authority locks. Issuer backend loss cannot release the tenant's identity lock.

The guard is shared with P2-019 membership/invitation/assignment writes and invitation
acceptance. Resource lock strengths and composite tenant/event
predicates remain intact. A statement waiting for a row lock observes the current row
after the preceding writer commits; active checks then fail closed. Once authority
locks are held, identity disabling, organization suspension, membership revocation and
demotion cannot commit ahead of the event mutation/audit transaction. A mutation that
wins serializes before withdrawal; a withdrawal that wins causes denial, with no event
write or audit. This is serialization, not cancellation of the winning request.

Organization locking must precede membership and resource locks. `NO KEY UPDATE`
conflicts with staff/acceptance/status writers while allowing organization FK
`KEY SHARE` locks from existing resource/audit writers. Replacing it with `UPDATE`
would restore P2-019's organization/event cycle. Losing the tenant backend rolls back
both mutation/audit and identity lock together; losing the issuer backend cannot let
identity disabling overtake the tenant commit.
Operational writers must follow the documented order when acquiring several of these
locks. Arbitrary SQL using a different order is not a deadlock-free protocol.

## Migration 0008 privilege boundary

The dedicated `marathon_mutation_guard` owner is NOLOGIN, NOSUPERUSER, NOBYPASSRLS,
NOCREATEDB, NOCREATEROLE, NOREPLICATION, with no incoming/outgoing role memberships.
It has schema USAGE, column SELECT on `app_users(id,auth_subject,status)`, and column
UPDATE(status) solely because PostgreSQL SHARE locking requires UPDATE privilege on
at least one column. No API principal inherits that role or gains app-user access.
Its only other access is SELECT/INSERT/DELETE and UPDATE(id) for SKIP LOCKED cleanup
on a private FORCE RLS ticket table; it cannot read tenant memberships/resources.

Both functions use `SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp`,
fully qualified tables/functions, no dynamic SQL, and no PUBLIC EXECUTE. Issuance is
identity-role-only; redemption is app-role-only. Each also checks SESSION_USER's group,
so privileged `SET ROLE` alone is not caller authentication. Ticket redemption checks
actual session LOGIN, PID, xid8, tenant context and expiry, then consumes the ticket and
checks both subject binding and active user status under the row lock. Unknown UUIDs,
client identity GUCs, another user ID, changed subject, another transaction/backend,
another LOGIN/tenant, expired tickets and replay cannot select another identity.

Consumption is transactional, **not an irreversible one-shot operation across
subtransactions**. A second redemption without rollback fails. A PostgreSQL savepoint
rollback restores the deleted ticket and releases identity locks acquired after that
savepoint. The same unexpired ticket can then be redeemed again in the same backend,
LOGIN and root xid8, with a fresh active-user/subject check; intervening identity disabling
denies that redemption. Successful root commit makes consumption permanent. Full root
rollback restores the ticket but a later root transaction has a different xid8 and
cannot redeem it. Neither expiry nor savepoint rollback preserves an already released
authorization lock. The previous broad "single-use" wording is qualified by these rules.

Application mutations use a fresh **root-only** transaction. The shared guard is installed
before identity redemption and rejects SQLAlchemy Session/Connection savepoints, raw
transaction-control commands and multiple-statement execution. It also rejects manual
commit and marks rollback/any rejected attempt as invalid for subsequent SQL and final
commit, even if code catches the exception. Only the outer tenant context owns commit
or cleanup rollback. Post-audit tests prove caught attempts cannot commit mutation/audit;
a fresh request can recover. Guarded code uses ordinary single-statement SQLAlchemy
execution, never direct DBAPI transaction control or arbitrary SQL. This is an application
protocol, not a database restriction on malicious code possessing raw app credentials.

The nested-comment review fix replaces regex stripping with the narrowly defined
`mutation_sql.py` statement envelope: **one unquoted SELECT, INSERT or UPDATE**,
with at most one trailing semicolon followed only by whitespace/comments. These are
the only statement kinds used by the reviewed event, staff and acceptance paths.
All other leading operations fail closed, including COMMIT/END, ROLLBACK/ABORT,
SAVEPOINT/RELEASE, BEGIN/START, PREPARE, SET TRANSACTION, CTEs, DDL, DO, CALL and COPY.
The scanner counts nested block comments, recognizes CR/LF line comments, doubled
quotes in strings/identifiers, explicit E-string escapes and matching ASCII dollar
tags. Comment markers and semicolons inside quoted tokens are data. Keyword matching
is case insensitive and comments cannot join fragments into a permitted keyword.

Empty statements, multiple statements, unterminated comments/quotes/dollar bodies,
unbalanced parentheses, NUL/surrogate input and unsupported lexical forms are rejected
before driver execution. Unicode escape syntax, non-ASCII unquoted identifiers/dollar
tags, ambiguous dollar boundaries and ordinary quoted strings containing backslashes
are deliberately unsupported. The latter avoids depending on
`standard_conforming_strings`; use bound parameters or explicit E strings instead.
This is a lexical/statement-kind allowlist, not a complete SQL grammar parser.
PostgreSQL still checks statement grammar and permissions; syntactically invalid SQL
cannot commit a transaction. New statement kinds require a reviewed extension.
The validator never interpolates bind values or changes SQL, grants, RLS or lock order.
Every validation rejection poisons the root transaction before raising a generic 503:
catching it cannot permit further SQL or commit, and cleanup rollback remains possible.

The identity principal remains the trusted verified-subject adapter, as with S2/S13.
Database functions do not verify Cognito JWTs. A compromised identity principal can
already alter app_users and can issue tickets for other subjects; this is not a claim
to defend against compromise of that existing trust boundary. The app principal alone
cannot mint tickets, inspect them, or directly lock/read arbitrary app users. Tickets
never leave server/database internals or enter HTTP/audit/log output. Successful
redemption deletes them; abandoned or rolled-back tickets expire after 30 seconds and
issuance prunes at most 100 expired rows using SKIP LOCKED. No background cleanup runs
without traffic; table growth/maintenance needs operational review before deployment.

## Bounded contention

Capability checks run before blocking row locks and admission; final checks remain
inside the authoritative transaction. Guarded/preflight/issuer transactions set local
lock_timeout=2s, statement_timeout=5s and idle_in_transaction_session_timeout=10s.
Lock/statement timeout rolls back and returns generic 503 without SQL details; pool
checkout is bounded at 1s. Clients must retry a fresh request after transient contention.

Each Database instance admits at most two guarded transactions per organization and
four total before pool checkout. Both existing pools allow ten connections, leaving
capacity for other work. Excess guard requests fail immediately with 503. One busy
organization therefore cannot fill either pool; tests prove a different organization
can still create an event. Limits are process-local backpressure, not a distributed
fairness/rate-limit guarantee. Global admission saturation can reject new writes in any
tenant; deployment-wide pool sizing, load and abuse controls remain review work.

### Three-organization availability assessment

The deterministic saturation test admits two blocked writes from A and two from B.
All four are observed in real PostgreSQL lock waits using `pg_blocking_pids`. C's
authenticated read succeeds, but C's write returns a safe 503 without mutation/audit,
despite unused physical pool capacity. Cancelling one A/B waiter rolls it back and frees
one slot; C can then commit while the other organizations are still blocked. Releasing
the remaining blockers restores normal operation and all admission/pool slots.

The current policy meets bounded-resource/safe-failure goals and protects against one
organization filling a pool. It **does not guarantee unrelated-tenant write availability
or fairness when two organizations fill global admission**. SRS v1.0 tenant isolation
requires negative cross-tenant access checks; its performance figures are proposed
targets rather than approved capacity/SLA commitments. No quantitative fairness target
has been approved. Therefore these tests do not establish production multi-tenant
availability acceptance. That remains a release/design decision.

| Option | Benefit | Trade-off |
|---|---|---|
| Retain two-per-organization/four-total fail-fast admission | Simple, bounded, safe transient failure and quick cancellation recovery | Two busy tenants can deny other tenants' writes; no scheduling fairness |
| Lower per-organization concurrency or reserve capacity | Limits noisy-tenant occupancy and can admit C in this scenario | More same-tenant 503s or idle reserved capacity; fixed reservations cannot cover unlimited active tenants |
| Bounded fair per-tenant queue/scheduler | Can explicitly distribute scarce execution capacity | Requires approved fairness/latency rules, queue caps, cancellation/expiry behavior, worker coordination and additional security/QA |

No new admission/scheduling architecture is introduced here. Changing capacity values
alone moves the saturation threshold; it does not prove fairness. A future reviewed
design must retain bounded pools, queue sizes and waits rather than allowing unbounded
waiting requests.

## Verification and limits

`test_event_authorization.py` exercises nine HTTP cases (eight mutation functions,
with both logo and cover), four withdrawals, both winning transaction orders, exact
state/audit snapshots, and denied retries. Actual PostgreSQL lock holders are paused
using SQLAlchemy execution hooks; `pg_blocking_pids` proves a competing transaction
waits. SQL results and lock waits are real, not mocked query responses or timing guesses.
Additional cases retain authority while waiting on event/race/checkpoint/FK locks,
pause after audit INSERT before commit, inject failures after real audit INSERT to
verify complete rollback, and retain the adversarial earlier-resource-writer FK cycle
probe in both orders. P2-019's API event/staff tests now expect early organization
serialization; the separate FK probe still tests lock compatibility directly.

`test_mutation_sql.py` adds lexical adversarial cases and real PostgreSQL execution of
legitimate quoted SQL inside the shared authorized transaction. The three reported
nested-comment commands are tested before identity acquisition and after real audit
INSERT across all 13 event/staff/acceptance mutation cases. Rejections are caught
deliberately; subsequent SQL is denied. While the poisoned transaction remains open,
`pg_blocking_pids` proves identity disabling still waits on its retained lock. On exit,
mutation and audit snapshots roll back exactly; withdrawal commits, subsequent requests
deny the disabled identity, and reactivation permits a fresh request. A rolled-back
ticket row may remain until expiry/cleanup, but attempted redemption in a new root xid8
fails even after reactivation. Admission counters and both pools return to zero checkouts.

The final isolated PostgreSQL 17.12/API harness passed **657 tests and 72 contract
subtests**, no skips, in **664.48 seconds**. The 153 new cases comprise 98 lexical
checks and 55 real PostgreSQL cases: 13 legitimate quoted statements, 3 pre-identity
rejections and 39 post-audit attempts. All six frozen suites, migrations 0001-0008
and eight migration SQL suites passed. Ruff (69 files), strict mypy (32 sources),
repository integrity and web typecheck/110 tests/production build passed. The 30
warnings remain existing Starlette/Alembic deprecations. This is implementer evidence,
not independent approval; P2-020 remains incomplete and a release blocker.

The populated 0007-to-0008 test injects failure on the final Alembic version UPDATE,
after both new functions, the private table and final EXECUTE grants exist. It compares
all existing data, relation/type/function/policy/schema/column ACLs, roles, memberships
and the unchanged 0007 stamp after rollback, then retries and checks successful/no-op
upgrades. New and safe pre-existing owner cases are tested, plus all unsafe role flags
and both membership directions. Roles are cluster-wide: test-only owner aliases isolate
these cases rather than altering the real guard role, which could own objects in another
database. Only that role identifier is rewritten in actual migration SQL; all DDL,
failure injection, catalog checks and Alembic bookkeeping run on real PostgreSQL.

Scope is event workspace mutation authority plus the corrected P2-019 guard. Inspection
also found pre-resource-lock authorization in `routers/roster.py` (`_store_import`,
commit/discard) and `routers/pricing.py` (`set_pricing`); neither retains actor authority
through commit. Those require separately scoped hardening, including billing assignment
locking for pricing. Platform-admin functions in migration 0002 use their own authority
checks and need a separate revocation-through-commit review. Participant sessions and
future ingestion, biometric and payment mutations are outside this guarantee. There is
no application-wide strict revocation claim.

The organization lock deliberately serializes concurrent event/staff writes within one
organization, including different events. Slow resource waits therefore delay other
writes. One tenant connection lasts through commit; an identity connection is used only
briefly for issuance. Independent security/QA and deployment load review remain required
before release. Ordinary reads keep their existing request-time checks.

Branding bytes are written before the guarded database reference transaction, as before.
Denied/failed saves can leave unreferenced local private objects; referenced branding and
audits roll back together. Object storage is not a PostgreSQL transaction participant.
Replacement/orphan cleanup remains under the retention/deletion gate; no deletion policy
or production storage guarantee is introduced here.

See [task record](../../tasks/P2-020.yaml) and
[Phase 2 evidence](../exec-plans/phase-2-progress.md) for final local results and pending gates.

The backend-loss regressions terminate the real issuer or tenant PostgreSQL backend
after audit INSERT and before commit, across all nine event cases and four shared
staff/acceptance paths. `pg_blocking_pids` proves disabling still waits on the tenant
when the issuer dies; tenant death instead rolls back state/audit before disabling can
commit. Additional tests cover function ACL/owner/search_path/RLS, actual caller
restrictions, impersonation/replay attempts, timeout rollback, early capability denial
and pool isolation under real organization-lock waits. No independent approval is claimed.
