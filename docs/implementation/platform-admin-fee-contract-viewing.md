# P2-014: Platform Admin Fee Contract Viewing

Implemented locally on 18 November 2026. **Protected security work; P2-014 remains in
progress pending review-condition closure and release evidence.** The user relayed a
review disposition of APPROVE WITH CONDITIONS, with three LOW findings and no reported
bypass, schema defect or scope violation. This session addresses those findings locally
and does not claim independent approval, commit changes or release the feature.

On **19 November 2026**, independent full QA was already recorded as PASS, and genuine
authenticated browser acceptance subsequently **PASSED** using Playwright 1.65.1,
Chrome 157, actual Next.js/FastAPI and disposable PostgreSQL 17.12 with local signed
synthetic OIDC. Browser testing found one real post-save redirect defect: `withFlash`
appended a second `?` to a lookup URL. Its separator is now `&` when a query exists;
one regression checks that selectors and the Saved notice remain usable. All 16 final
browser scenarios, web typecheck, 119 tests and production build passed. Only
`apps/web/src/lib/notices.ts` and `apps/web/tests/fee-contract.test.ts` changed in the
application during this acceptance work. The new correction requires independent
review/QA confirmation; the prior independent full QA applies to its original snapshot.
See the [browser acceptance report](../api/P2-014-browser-acceptance-2026-11-19.md)
for observed pages, authentication/authorization evidence, screenshots, a disclosed
initial synthetic JWKS transport deviation, and cleanup. Earlier limitations and
inventories below describe the original implementation/follow-up snapshots.

## Scope expansion and implementation

The project owner explicitly requested the minimum read-only API capability in the
active conversation. The original P2-014 `apps/web/` boundary could not satisfy that
request: P2-007 provided only a draft-contract PUT and its id/status receipt. Identity
credentials cannot SELECT contract rows, and using an app connection with an arbitrary
organization selector would bypass S12's platform-admin authority model.

Migration **0009** adds only `admin_get_fee_contract(actor, organization, event)`, a
STABLE SECURITY DEFINER function owned by the existing NOLOGIN/NOBYPASSRLS
`marathon_platform_admin_resolver`. It fixes `search_path`, revokes PUBLIC execution,
grants EXECUTE only to `marathon_identity_role`, and calls the existing active-user /
active-platform-admin guard before querying. The SELECT filters both identifiers.
It reuses existing table grants and RLS policies; no role membership, table grant,
policy, business constraint or existing database function changes.

`GET /v1/admin/organizations/{organizationId}/events/{eventId}/fee-contract` uses the
verified subject's resolved app-user id and the identity connection. No tenant context
is set by this privileged path, matching S12's existing organization listing. It returns
only persisted contract fields. Missing, unknown and mismatched pairs all return 404
after authorization; unauthenticated/inactive identities return 401 and non-admin or
revoked grants return 403. The existing response middleware disables caching and
sanitizes errors. Readiness requires the function and denies direct identity SELECT.

GET monetary fields are decimal **strings in minor units**, preserving the entire
PostgreSQL bigint range in JavaScript. Existing PUT request/response shapes are unchanged.
Stored statuses `draft`, `accepted`, `billed`, `closed` and nullable `acceptedAt` are read
as stored; the UI does not add acceptance or billing behavior. Registered participants
are labeled as the contract's count, not a live roster count. No rates are invented.

The dashboard retains existing forms, table/card/badge classes and organization
management. An explicit organization/event GET form loads a saved contract. A successful
save redirects to the same lookup and displays persisted values. A keyed Suspense
boundary supplies loading feedback. Initial, invalid-selector, absent-contract and
retryable-error states use safe fixed messages. Existing page guards handle 401/403;
the loader also rejects an unexpected organization/event in a response. API credentials
and tokens remain server-side and requests use `no-store`.

Reads do not write a mutation audit event, matching existing organization listing.
Draft saves still use the unchanged atomic `fee_contract.saved` audit path. Tests
compare contract rows and audit counts before/after reads. A separate read-audit policy
would require another explicit decision; it is not introduced here.

## Original implementation verification

Web typecheck, **118 tests** (including eight new fee-contract tests) and the Next.js
production build passed. Tests exercise authenticated exact-pair reads, non-admin
denial before fetch, invalid/duplicate selectors, mismatched response rejection,
401/403 propagation, 404/503 states, all stored statuses, exact large amounts,
acceptance time and the actual Server Component trees/accessibility props. TSX test
loading uses the existing pinned TypeScript dependency, without a new dependency.
Ruff formatting/lint, strict mypy, repository integrity, YAML/inventory/diff checks,
`uv 0.9.10 sync --locked --offline` and both dependency audits passed. The Python
and npm audits reported no known vulnerabilities; dependency lockfiles are unchanged.

The original implementation's complete real-PostgreSQL harness passed **662 tests and 72 contract subtests**,
with no skips, in **702.40 seconds**. All migrations 0001-0009, all six frozen SQL suites
and all nine migration SQL suites passed. The 37 warnings are existing Starlette/Alembic
deprecation categories (including extra migration-test invocations). Earlier runs exposed
stale migration-suite head checks and cascading synthetic-contract fixture cleanup
failures; both were corrected before the original passing run. The original focused run
also passed 23 tests with 639 deselected. The harness creates only random `marathon_photo_test_*`
databases and scoped LOGIN principals inside a fresh PostgreSQL **17.12** cluster on
a temporary loopback port. No existing PostgreSQL instance is used. Temporary clusters
are stopped and removed. The baseline's six SQL suites remain unchanged. Migration
0009 has its own privilege/RLS suite; populated-upgrade tests compare existing data,
table/column/schema/function ACLs, role memberships and RLS policies, and inject a late
failure to prove function/grant/version rollback. Two earlier SQL suites now recognize
revision 0009; the 0007 upgrade test retains its original assertions before upgrading
to the latest runtime requirements.

API tests cover exact saved fields, every supported status, maximum bigint precision,
two organizations, unknown/empty/mismatched selectors, non-admin and missing-token
denial, revoked grants and disabled identities. The existing full tenant attack matrix
now includes the GET and checks unchanged data fingerprints after denial.

## Review-condition follow-up

Only these four files change in this follow-up; the inventory below retains all 26 files
from the cumulative, uncommitted P2-014 implementation:

- `apps/api/tests/test_admin.py`
- `docs/api/marathon_photo_openapi_v0_4.yaml`
- `tasks/P2-014.yaml`
- `docs/implementation/platform-admin-fee-contract-viewing.md`

The new `test_active_billing_member_cannot_read_admin_fee_contracts` first proves that
the billing user has an active organizer membership, then denies access with 403 to
existing contracts in both its own organization and another organization. An admin
can retrieve each saved contract, so denial is not caused by missing data.

The parametrized `test_fee_contract_malformed_uuid_is_sanitized` independently exercises
malformed organization and event UUIDs with valid admin authentication. Both return 422.
A shared exact-envelope assertion checks numeric HTTP status, the fixed safe title/code,
a valid request id matching the response header, problem media type and no-store caching.
No contract fields, raw validation inputs, SQL errors or sensitive internal detail fit
that envelope. Existing unauthenticated/non-admin, mismatched-pair and revoked/disabled
identity checks also use it for 401/403/404.

`test_read_fee_contract_exact_pair_and_no_side_effects` now writes a fixed aware
PostgreSQL timestamp, `2026-11-18T12:34:56.123456+05:00`. It reads the stored timestamp
independently, checks it against that constant, derives the expected serialized value
from PostgreSQL and verifies the API's UTC instant and all six fractional digits.
The old self-referential expectation is removed. The separate
`test_fee_contract_null_acceptance_timestamp` verifies stored NULL and JSON null on a
draft contract. These are synthetic fixture writes, not a new acceptance workflow.

The fee-contract GET's HTTP 503 response now references the existing
`#/components/responses/FeatureUnavailable`. The existing admin contract-payload test
asserts that exact reference. No new error schema is introduced.

Focused disposable-PostgreSQL verification passed **20 tests**, 646 deselected, with
all six frozen and nine migration SQL suites. All **118 web tests**, TypeScript and
production build passed. Ruff, strict mypy and frozen-baseline/diff checks passed.
The complete PostgreSQL/API rerun passed **666 tests and 72 contract subtests**, with
no skips, in **682.35 seconds**. All six frozen SQL suites, migrations 0001-0009 and
all nine migration SQL suites passed. The 37 warnings are existing Starlette/Alembic
deprecation categories. Ruff formatting (71 files), lint, strict mypy (32 sources),
repository/frozen-baseline checks, task/API YAML and diff hygiene also passed.
The disposable clusters and test databases were stopped/removed. SHA-256 comparison
confirms that the other 22 implementation files remain byte-for-byte unchanged.
Migration 0009, existing privileges, API/Cognito/session
logic, fee rules and web source are unchanged in this follow-up. No new limitations
are introduced; existing browser/release requirements below remain outstanding.

The original remaining browser scope (now passed in the dated report above) was:

- Platform-admin viewing of previously saved terms, reload persistence and post-save viewing.
- Initial/loading/missing-contract/error/retry states, including malformed selectors.
- Billing/non-admin denial and expired/revoked access without rendering protected data.
- Keyboard access and responsive presentation of the existing dashboard design.

No live Cognito/AWS session or development/production database was used in the original
implementation session. Local automated checks do not constitute browser acceptance,
reviewer confirmation of condition closure or independent approval.

## Outstanding risks and approvals

- Reviewer confirmation of closure of the three LOW findings and exact-head evidence
  for `schema_or_security_invariant` and `product_scope` remain required. The conditional
  disposition is user-reported; no independent approval is asserted by this session.
- Independent full QA passed for its recorded original snapshot; authenticated browser
  acceptance passed after the new redirect correction. Independent review/QA confirmation
  of that correction, hosted CI and exact-head human approval remain release requirements.
  Local component/state tests and build success are not browser acceptance or approval.
- Migration 0009 must be reviewed and applied by an authorized operator before enabling
  the feature in another environment. Readiness fails without it. No development or
  production migration was applied in this session.
- Existing S12 risk remains: a compromised identity credential can impersonate a known
  admin id when calling resolver functions. Separate least-privilege credentials and
  secret handling remain mandatory. Reads authorize at their statement snapshot;
  mutation authority-through-commit hardening is outside this task.
- The lookup requires a known event id, preserving the existing dashboard workflow.
  Event discovery, contract acceptance, price rules, invoices and billing are outside
  this bounded change.

No AWS, development/production database, real participant data, outbound messages,
payments, commits, pushes, PRs, merges or deployments were used.

## Exact changed-file inventory

All paths are relative to the repository root.

| Area | Files |
|---|---|
| API service and boundary | `apps/api/src/marathon_api/admin.py`, `apps/api/src/marathon_api/database.py`, `apps/api/src/marathon_api/routers/admin.py`, `apps/api/src/marathon_api/schemas.py` |
| API tests | `apps/api/tests/test_admin.py`, `apps/api/tests/test_tenant_matrix.py`, `apps/api/tests/test_migration_0007.py`, `apps/api/tests/test_migration_0009.py` |
| Web views/actions | `apps/web/src/app/dashboard/admin/page.tsx`, `apps/web/src/app/dashboard/admin/actions.ts`, `apps/web/src/app/dashboard/admin/FeeContractDetails.tsx` |
| Web types/loader/tests | `apps/web/src/lib/types.ts`, `apps/web/src/lib/fee-contract.ts`, `apps/web/tests/fee-contract.test.ts`, `apps/web/tests/setup.mjs` |
| Migration | `db/migrations/0009_admin_fee_contract_read.sql`, `db/migrations/versions/0009_admin_fee_contract_read.py` |
| Migration SQL tests | `db/tests/70_staff_onboarding.sql`, `db/tests/80_mutation_identity_guard.sql`, `db/tests/90_admin_fee_contract_read.sql` |
| API documentation | `docs/api/marathon_photo_openapi_v0_4.yaml`, `docs/api/phase-2-runtime.md` |
| Delivery evidence | `docs/implementation/platform-admin-fee-contract-viewing.md`, `docs/exec-plans/phase-2-progress.md`, `tasks/P2-014.yaml`, `tasks/P2-007.yaml` |
