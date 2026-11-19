# P2-014 independent QA — 19 November 2026

Independent automated QA: **PASS**. Authenticated browser acceptance: **NOT VERIFIED**
(acceptance gate remains open). No application defect was identified in the automated
scope. No application correction or feature change was made.

## Reviewed snapshot and scope

Read `AGENTS.md`, `tasks/P2-014.yaml`, `tasks/P2-007.yaml`, the P2-014 implementation
report, v0.4 API contract and its relevant changes, runtime API documentation, Cognito
login documentation, schema decisions and the relevant authentication/session source.
Reviewed all 26 uncommitted P2-014 files, including untracked migration, SQL suite,
upgrade tests, component, loader and web tests. The owner reports final independent
code review as APPROVE WITH CONDITIONS, all three previous LOW findings closed and no
new findings. That reported review is separate from this execution evidence.

Base HEAD: `4a07b7a0ad23e28b0eb617b27290b6b6b99970a3`. This is an **uncommitted** snapshot;
the base SHA alone does not identify the reviewed implementation. Raw worktree SHA-256
hashes of all 26 implementation files are recorded in
[the snapshot manifest](P2-014-qa-snapshot-2026-11-19.json). Aggregate snapshot hash:
`df0d09483339dc61c4e1425b1aa9ff92cfd5ef749226d142881b6316e92536b4`.
The two QA evidence files are additional documentation and are excluded from that
26-file manifest. The original 26 files were not edited during this QA.

## Independently executed checks

Commands below ran from the repository root unless otherwise stated. `PY` denotes
`apps/api/.venv/Scripts/python.exe` (Python 3.13.17); `UV` denotes
`C:/Users/hp/AppData/Local/Python/pythoncore-3.13-64/Scripts/uv.exe` (uv 0.9.10).
Node was v24.14.1, npm v11.11.0 and PostgreSQL 17.12.

| Check | Command | Final exit/result |
|---|---|---|
| Locked Python dependencies | `& UV sync --locked --offline --project apps/api` | 0; resolved/audited 81 packages |
| Locked web dependencies, in `apps/web` | `npm.cmd ci --cache E:/marathon/marathon_photo_app/.storage/p2-014-qa/npm-cache --offline=false --ignore-scripts` | 0; 30 packages added, 31 audited |
| Frozen schema/repository integrity | `& PY scripts/check_repo.py` | 0; frozen v0.2 and repository conventions passed; repeated after cleanup |
| Complete PostgreSQL/API harness | `& PY .storage/p2-014-qa/run_full.py` | 0; wrapper invoked `PY scripts/db.py test` with isolated cluster settings |
| Ruff formatting | `& PY -m ruff format --check apps/api scripts db/migrations` | 0; 71 files formatted |
| Ruff lint | `& PY -m ruff check apps/api scripts db/migrations` | 0; all checks passed |
| Strict mypy | `& PY -m mypy --strict apps/api/src` | 0; 32 source files passed |
| Web TypeScript, in `apps/web` | `npm.cmd run typecheck` | 0 |
| Complete web tests, in `apps/web` | `npm.cmd test` | 0; **118 tests**, 18 suites, no failures, cancellations, skips or todos |
| Production build, in `apps/web` | `npm.cmd run build` | 0; compilation, TypeScript, page generation and finalization passed |
| Python vulnerability audit | `& PY -m pip_audit --skip-editable --cache-dir .storage/p2-014-qa/pip-audit-cache` | 0; no known vulnerabilities; local editable `marathon-api` excluded as requested by flag |
| npm vulnerability audit, in `apps/web` | `npm.cmd audit --offline=false --cache E:/marathon/marathon_photo_app/.storage/p2-014-qa/npm-cache` | 0; zero known vulnerabilities |
| Git whitespace hygiene | `git diff --check` and final `git -c core.safecrlf=false diff --check` | 0 |
| Dependency file hygiene | `git diff --name-only -- apps/api/uv.lock apps/web/package-lock.json apps/web/package.json` | 0; no changed dependency files |

The complete harness reported:

```text
666 passed, 37 warnings, 72 subtests passed in 629.05s (0:10:29)
```

No tests failed or skipped. The 72 contract subtests are reported separately from the
666 tests. API contract validation includes runtime v0.4 route inventory, local reference
resolution, unique operation IDs, real PostgreSQL-backed response-schema validation,
the fee-contract GET 503 reference, plus the original API contract regressions.

The harness used a freshly initialized, loopback-only PostgreSQL cluster, not an existing
service. Exact initialization/start commands were:

```powershell
& E:/PostgreSQL/17/bin/initdb.exe -D E:/marathon/marathon_photo_app/.storage/p2-014-qa/pgdata -U postgres -A trust --encoding=UTF8 --no-locale
& E:/PostgreSQL/17/bin/pg_ctl.exe -D E:/marathon/marathon_photo_app/.storage/p2-014-qa/pgdata -l E:/marathon/marathon_photo_app/.storage/p2-014-qa/postgres.log -o '-h 127.0.0.1 -p 57614 -c log_statement=none -c log_min_error_statement=panic' -w start
```

The temporary wrapper set `MARATHON_BOOTSTRAP_DSN` to the disposable cluster's
`postgres` maintenance database on `127.0.0.1:57614`, set `PSQL_BIN` to
`E:/PostgreSQL/17/bin/psql.exe`, and invoked `scripts/db.py test` using the API virtualenv
Python. The privileged bootstrap connection was used only for test administration.
Runtime API tests used the generated separate, restricted LOGIN principals.

All six original SQL suites passed unchanged: `00_schema_smoke`, `10_constraints`,
`20_rls`, `30_biometrics`, `40_financial`, and `50_photo_processing`.
Alembic applied migrations 0001–0009. All nine migration suites passed:
`10_membership_resolver`, `20_platform_admin`, `30_event_structure`,
`40_roster_import_rows`, `50_public_directory`, `60_import_row_status`,
`70_staff_onboarding`, `80_mutation_identity_guard`, and `90_admin_fee_contract_read`.

## Security and migration results

The real PostgreSQL suite verifies migration 0009's function owner is the existing
NOLOGIN, NOBYPASSRLS resolver, with fixed `search_path`, STABLE SECURITY DEFINER behavior,
no PUBLIC EXECUTE, identity-only execution and no direct identity contract-table access.
Missing tenant context still denies ordinary app reads, and unrelated tenant context
cannot broaden the exact organization/event function result.

Populated migration tests passed existing-data/ACL/RLS preservation, successful no-op
retry and atomic late-failure rollback of function creation, grants and version stamp.
This is transaction rollback evidence; migrations remain deliberately forward-only,
and no supported Alembic downgrade is claimed.

The full harness also passed staff onboarding, invitation acceptance, P2-019/P2-020
transaction guards, event authorization, identity withdrawal and tenant attack-matrix
regressions. API fee-contract tests passed billing/non-admin denial, sanitized malformed
UUIDs and safe 401/403/404/422 envelopes, disabled identity/revoked admin checks, all stored
statuses, exact bigint amounts, independent stored acceptance instant/microseconds and
NULL handling, and absence of read mutations/audit side effects.
These are automated integration observations, not browser observations or a new release
approval for other tasks.

## Browser acceptance — NOT VERIFIED

A separate disposable synthetic database was migrated through 0009 and populated with
two organizations, three events, one accepted fee contract and five subject-linked staff
identities (admin, organizer, photographer, billing, unaffiliated). No participant roster
was needed. Separate scoped app/identity/public LOGIN credentials were generated.
Real FastAPI and the production Next.js build both reported successful startup.

Temporary, ignored QA helpers prepared a local synthetic issuer with RS256/JWKS,
single-use authorization codes, S256 PKCE verification, state/nonce, token expiry and
ID-token `at_hash`. Because application configuration pins a Cognito HTTPS issuer,
test-only transport wrappers routed only the synthetic issuer's token/JWKS addresses to
loopback; a local gateway translated that synthetic provider's browser redirect origin.
No application verifier, callback, session store, API authorization or database query
result was replaced; no runtime admin permission was hard-coded. These wrappers were
external QA resources and have been removed. Their preparation does **not** establish
that the intended end-to-end synthetic login works.

Browser tooling failed before an application page or login was exercised:

- Browser discovery returned no browser surfaces: `The browser access host is unavailable`.
- Native Chrome selection through CUA timed out: `Computer Use app approval timed out`.
- The native computer-use fallback could discover Chrome, but stopped on the new-tab
  action because it could not determine the current browser URL with enough confidence
  to enforce policy. Its stop instruction was honored; no further browser input occurred.

The issuer counters were **zero authorizations, zero code exchanges, zero JWKS fetches
and zero verified PKCE exchanges**. No authenticated browser session was established.

| Requested browser acceptance | Result |
|---|---|
| Admin login and retrieval of a saved contract | NOT VERIFIED |
| Save draft, navigate away, refresh and return | NOT VERIFIED |
| Displayed amounts/currency/allowances/status/acceptedAt match PostgreSQL | NOT VERIFIED in browser; API integration coverage passed |
| Initial/empty/missing/loading/503/retry states | NOT VERIFIED in browser; web mocked/component coverage passed |
| Organizer/photographer/billing/unaffiliated denial | NOT VERIFIED in browser; API integration coverage passed |
| Disabled identities/revoked admins | NOT VERIFIED in browser; API integration coverage passed |
| Expired sessions without contract exposure | NOT VERIFIED in browser; automated authentication/session coverage passed |
| Save-to-read redirects and full reloads | NOT VERIFIED |
| Keyboard/focus/mobile viewport | NOT VERIFIED |
| No token/contract/error leaks through browser URLs or logs | NOT VERIFIED end-to-end; automated privacy/error checks passed |

No component rendering, mocked fetch response, server startup or earlier owner-reported
Cognito result is counted as browser acceptance in this report. No live AWS/Cognito
operation was performed for this QA.

## Warnings, environment failures and changes

The 37 test warnings were one existing Starlette/httpx deprecation warning and 36
Alembic `path_separator` deprecation warnings (5 in migration 0007 tests, 24 in 0008,
7 in 0009). They caused no failure. Git emitted CRLF-to-LF advisory messages on the
initial diff check; frozen-file byte integrity passed without altering frozen files.

Initial restricted-tool attempts failed due to environment constraints: uv cache access
denied (exit 2), cache-only npm install missing a package (exit 1), Node test/build
child-process `spawn EPERM` (exit 1 each), and PostgreSQL Windows restricted-token startup
errors. Automatic approval review permitted the required scoped reruns outside the
process sandbox; the final commands above passed. No approval rejection remained.
An initial sandboxed startup/harness attempt was interrupted; the final complete
harness result comes from the independent successful rerun.

No tracked application, authentication, database migration, frozen schema, dependency
lockfile, task record or original implementation-report file changed. Only this report
and its snapshot manifest were added as persistent QA documentation. Installing locked
dependencies and building regenerated ignored `node_modules`/Next.js outputs. Temporary
QA scripts/configuration/keys were confined to `.storage/p2-014-qa` and removed.

## Cleanup and remaining gate

The harness removed its own test databases and generated LOGIN roles. An operator-only
cleanup removed the separate browser test database and its three generated LOGIN roles,
then confirmed no `marathon_photo_test_*` databases remained in the isolated cluster.
The browser issuer/gateway/FastAPI/Next processes stopped. A final listener check found
no services on ports 57614–57618. The disposable cluster was stopped with:

```powershell
& E:/PostgreSQL/17/bin/pg_ctl.exe -D E:/marathon/marathon_photo_app/.storage/p2-014-qa/pgdata -m fast -w stop
```

The temporary cluster directory, private DSNs, issuer helpers, transport wrappers, caches
and run logs were deleted after path-boundary verification. No development/production
database, AWS resource, real participant data, outbound message or payment was used.
No commit, push, PR, merge or deployment occurred.

**Independent PostgreSQL/API/web QA: PASS.**
**Authenticated browser acceptance: NOT VERIFIED — gate not passed due to browser-tooling blockage.**

P2-014 cannot be declared fully accepted from this result. Authenticated browser
acceptance, hosted CI and eventual exact-head human approval remain outstanding.
