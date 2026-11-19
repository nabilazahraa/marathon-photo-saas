# P2-018 acceptance corrections — 19 November 2026

Security review update — 19 November 2026

Independent review verdict: REQUEST CHANGES. The original F1 masked-credential defect was corrected, but a separate HIGH finding, R1, remains unresolved. R1 concerns credential-verification queries being influenced by the PostgreSQL startup search path. The behavior was reproduced in a disposable PostgreSQL 17 database.

P2-018 remains on HOLD. Independent security re-review, full QA, hosted CI and exact-head human approval remain outstanding.

R1 implementation update — 19 November 2026: the R1 correction and two real-PostgreSQL regressions were committed as `80dac32` (see [R1](#r1--catalog-first-name-resolution-in-credential-verification)).

Review and QA of `80dac32` — 19 November 2026 (see [Fresh-context review and QA](#fresh-context-security-re-review-and-qa-of-80dac32)):
- Security re-review: APPROVE WITH NOTES. R1 resolved. It raised MEDIUM M1, which existed before `80dac32`, plus LOW L1 and L2.
- Full QA: PASS WITH NOTES.

Both were run by fresh-context agents, launched by the implementing session. Whether they satisfy the independent-review gate is for the project owner to decide; neither is recorded as an approval.

M1 is corrected in `c55a667` (see [M1](#m1--runtime-session-search_path)). The re-review of `c55a667` gave APPROVE WITH NOTES and raised LOW-1. At nabilazahraa's direction, LOW-1, L1 and L2 are corrected together in the commit after `c55a667`, before Phase 3 adds the worker credential (see [LOW-1, L1 and L2](#low-1-l1-and-l2--runtime-path-pin-and-direct-read-checks)). That commit needs its own security re-review and QA. The `c55a667` QA was stopped before it reported, because the new commit supersedes it.

Raw correction and R1 evidence remains local pending privacy review and publication. This Draft PR includes the implementation, tests and documentation, not the complete raw evidence directories.

Implementation baseline: `110d475cb40f6e6525255efe82363b0bc2af7931`.
Workspace: `E:/marathon/marathon_photo_app_p2_018_fixes`.

F1-F4 and C1-C2 are corrected locally. This is an implementation and local verification
report, not independent acceptance or security approval. P2-018 and Phase 2 remain
in progress. No commit, push, PR, merge, deployment, AWS operation, production database,
real credential or real participant dataset was used.

The independent acceptance report and evidence were read from
`E:/marathon/marathon_photo_app_p2_018/docs/api/`. That worktree was treated as read-only.
Raw evidence was recorded in `docs/api/P2-018-corrections-evidence-2026-11-19/` in that
Windows workspace. That directory was never committed and is not in this repository, so
the evidence files cited below cannot be checked from the branch (QA note, 19 November 2026).
The original acceptance verdict and its historical evidence are not rewritten.

## F1 — authenticated database credentials

Previously, the effective PostgreSQL `current_user` could be a safe scoped group even
when the authenticated LOGIN remained superuser. Startup `options=-c role=...` masked
that unsafe authority; `SET ROLE NONE` restored it.

`check_role` now reads `session_user` independently of `current_user`. A recursive walk
of `pg_auth_members` includes every outbound membership edge, regardless of INHERIT or
SET options. Admission requires exactly the authenticated LOGIN and its intended scoped
NOLOGIN group. The effective role must be that LOGIN or that group. Both roles must lack
SUPERUSER, BYPASSRLS, CREATEROLE, CREATEDB and REPLICATION; only the authenticated principal
may have LOGIN. Administrative membership grants and any unexpected outbound group
relationships are rejected. Ownership checks include Marathon relations, functions and
schema, and the connected database. Catalog reads and the schema privilege function are
qualified with `pg_catalog`, so a startup search path cannot substitute a fake role view.

Safe startup role selection remains supported, including NOINHERIT LOGINs explicitly
selecting their intended group. Ordinary startup application names and statement timeouts
remain supported. The three component credentials still require separate scoped groups.
No database grants, roles, migrations, RLS policies, tenant context or transaction guards
were changed by the implementation. Unsafe privileges exist only briefly on generated
roles in private, disposable regression clusters.

`test_database_principals.py` provides 32 real-PostgreSQL cases:

- All three app/identity/public superuser LOGINs masked by their scoped startup roles,
  with explicit proof that `SET ROLE NONE` restores superuser and that both `verify()`
  and actual FastAPI lifespan startup reject the configuration.
- Five unsafe LOGIN attributes, both with and without startup role selection.
- Direct, indirect, non-inheriting and SET FALSE unrelated memberships, plus ADMIN OPTION.
- Table, function and connected-database ownership under a masked role.
- Separate safe component LOGINs with default, ordinary startup and scoped-role options.
- Every unsafe scoped-group attribute and a group incorrectly configured with LOGIN.
- Legitimate NOINHERIT plus explicit scoped startup role, and role-catalog shadowing.

A separate process regression starts actual Uvicorn instances with each masked unsafe
component credential. Each exits with status 3 during credential verification. Chrome
then confirms connection refusal on all three readiness URLs. The connection-refusal
check is paired with the exact startup rejection verdict; a closed port alone would
not establish that the credential guard ran. This is a configuration-admission fix,
not evidence of a formerly unauthenticated tenant escape.

## R1 — catalog-first name resolution in credential verification

Independent security review found that F1's catalog qualification covered relations
only. PostgreSQL also resolves unqualified functions and operators through
`search_path`, and a LOGIN's startup options or role defaults choose that path. A
schema listed before `pg_catalog` wins exact-signature lookups. `verify()` called
`has_table_privilege`, `has_function_privilege` and `to_regprocedure` unqualified, and
`check_role` compared roles with unqualified `=`/`<>` operators on `name` and `oid`.

Reproduced before the fix on a disposable `marathon_photo_test_*` database: an identity
LOGIN with a direct `SELECT` grant on `marathon.organization_memberships`, connecting
with `search_path=<schema>,pg_catalog` where `<schema>.has_table_privilege` returns
false, passed `Database.verify()`. Catalog-qualified evaluation of the same check
correctly reported the grant.

Correction in `apps/api/src/marathon_api/database.py`:

- New `catalog_connection(engine)` opens an explicit transaction and first runs
  `pg_catalog.set_config('search_path', 'pg_catalog, pg_temp', true)`. Every
  `check_role` query and every `verify()` migration/privilege query now runs on such a
  connection, so all functions and operators resolve to `pg_catalog` first. PostgreSQL
  never resolves functions or operators from `pg_temp`.
- The setting is transaction-local and reverts when the transaction ends. Pooled
  connections keep their configured path. Application queries, roles, grants,
  migrations, RLS and transaction guards are unchanged.
- Privilege and lookup functions in `verify()` are also written as `pg_catalog.*`
  as defense in depth.

Regressions in `apps/api/tests/test_database_principals.py`:

- `test_shadowed_privilege_function_cannot_admit_unsafe_identity_credential` reproduces
  the R1 bypass above. It first proves the shadow function is live on that connection,
  then requires `verify()` to reject the credential.
- `test_verifier_never_resolves_functions_or_operators_through_search_path` places a
  schema ahead of `pg_catalog` for all three safe component credentials. That schema
  holds raising traps for `has_function_privilege`, `has_table_privilege`,
  `has_schema_privilege`, `to_regprocedure`, `current_database` and for the `=`/`<>`
  operators on `name` and `oid`. It proves a trap fires on those connections, then
  requires `verify()` to succeed without reaching any trap. It also checks that the
  pooled connections still report their configured path afterwards.

Both regressions failed against the unfixed `database.py` and pass with the correction.
In the first, `verify()` did not raise. In the second, the shadowed `name = name`
operator was reached.

Observed, not changed: SQLAlchemy's one-time dialect setup on an engine's first
connection runs a type lookup that uses `oid = oid` through the session path. The trap
regression completes that setup before installing traps. This is driver type
introspection, not an authorization decision. The security re-review assessed it as
INFO: that code runs with the LOGIN's own rights and does not affect admission.

## M1 — runtime session search_path

The R1 security re-review of `80dac32` found MEDIUM M1, which existed before that
commit. The pin above covers verification only. Pooled application connections keep
the session path set by DSN options or role/database defaults. `Database.tenant` and
`mutation_timeouts` called `set_config` unqualified.

The reviewer reproduced the problem in a disposable database. The app DSN put a schema
before `pg_catalog`, and that schema held a `set_config` that forced org A.
`verify()` still passed. Inside `db.tenant(<org B>)`, the session read org A's rows.

Exploiting this needs control of the login's search path and a schema, created by
another role, that the login can use. The login itself has no CREATE privilege, and
functions are never resolved from `pg_temp`.

Correction in `database.py`:

- `check_role` now reads `pg_catalog.current_schemas(true)` before any other check and
  rejects the credential unless `pg_catalog` comes first, ignoring leading `pg_temp`
  entries. The message is "Database search_path must resolve pg_catalog first".
  `current_schemas(true)` reflects DSN options and role/database defaults, and puts
  `pg_catalog` first implicitly when the path does not name it. Default and
  catalog-first paths therefore still pass.
- `Database.tenant` and `mutation_timeouts` now call `pg_catalog.set_config` as defense
  in depth. The mutation statement envelope still accepts these statements.

Regressions in `test_database_principals.py`:

- `test_session_path_shadowing_tenant_context_is_rejected_at_startup` covers the
  reviewer's reproduction. It first proves the shadow redirects an unqualified call.
  It then requires both `verify()` and actual FastAPI startup to reject the credential.
  It also shows that `db.tenant(org B)` sets org B even with the shadow present.
- `test_role_default_search_path_is_rejected` covers a hostile path set with
  `ALTER ROLE ... SET search_path`.
- `test_catalog_first_session_paths_remain_supported` covers the default path,
  `pg_catalog,marathon,pg_temp`, `marathon,public` (implicit `pg_catalog` first) and
  `pg_temp,pg_catalog,marathon`. `test_catalog_first_rule` covers the rule itself.
- The R1 trap and shadow tests now bypass the new path check with `monkeypatch`, so
  they still exercise the pinned verification queries. The R1 bypass test also asserts
  the new startup rejection.

The two M1 rejection tests failed against the `80dac32` verifier and pass with the
correction.

Implementation verification on macOS: Ruff format and lint and `mypy --strict` passed.
`scripts/db.py test` exited 0 with **728 passed, 72 subtests passed** (715 + 13 M1 cases),
including the frozen SQL suites, migrations and migration SQL suites. This is not
independent QA.

## LOW-1, L1 and L2 — runtime path pin and direct-read checks

L1 and L2 were first deferred, then corrected at nabilazahraa's direction on 19 November
2026, together with LOW-1 from the `c55a667` re-review. All three are LOW, all three were
reproduced by the reviewers, and all need a privileged misconfiguration first.

- **LOW-1:** the M1 check read `current_schemas(true)` once, at startup.
  `current_schemas` leaves out schemas that don't exist yet or that the login can't use.
  - Such an entry (or a later `ALTER ROLE`/`ALTER DATABASE ... SET search_path`) could
    become active on the running pool without a restart.
  - The reviewer showed a planted `uuid = uuid` operator then taking effect inside
    `db.tenant()`.
- **L1:** the direct-read checks in `verify()` used `current_user` only. A grant made
  directly to a LOGIN that starts with `-c role=<group>` went undetected.
- **L2:** those checks used `has_table_privilege`, which ignores column-level grants.

Correction in `database.py`:

- `make_engine` registers a `connect` hook, inserted first, on every engine.
  - It sets `search_path` to `pg_catalog, marathon, pg_temp` for the connection's whole
    life, using qualified `pg_catalog.set_config` with a bound value, and commits it.
  - It runs before SQLAlchemy's first-connect dialect setup and before any application
    SQL, which also removes the earlier first-connect INFO note.
  - Pool rollbacks keep it. Connections opened after a later schema or role-setting
    change are pinned too.
  - `marathon` follows `pg_catalog` because the migration owner owns it. An explicit,
    final `pg_temp` stops temporary relations shadowing application relations.
- `check_role` now checks the configured path (`pg_settings.reset_val`, which comes from
  DSN options and role/database settings) instead of `current_schemas`.
  - It rejects the credential when an explicitly named `pg_catalog` follows any other
    entry, including missing schemas and `"$user"`. `pg_temp` entries are ignored.
  - A path that doesn't name `pg_catalog` passes, because PostgreSQL then puts it first.
    The default path and the catalog-first paths still work.
  - Quoted identifiers are parsed exactly, and a malformed value is rejected.
- Every direct-read check in `verify()` now requires both
  `NOT has_any_column_privilege(current_user, …)` and
  `NOT has_any_column_privilege(session_user, …)`. `has_any_column_privilege` also
  covers table-level grants.
- The per-transaction verification pin from R1 stays, so the checks don't depend on the
  hook.

Regressions in `test_database_principals.py`:

- `test_verifier_and_pooled_connections_never_resolve_through_search_path` replaces the
  R1 trap test.
  - The traps now also cover `has_any_column_privilege`, `current_schema`, `set_config`,
    `=` on `name`/`text`, `text`/`text`, and `<>(oid,oid)`.
  - The traps are installed before any engine connects, and a raw (unpinned) connection
    first proves they fire.
  - With the configured-path check bypassed, `verify()`, pooled connections and
    `db.tenant()` must never reach a trap, and pooled connections must report the pinned
    path.
- `test_path_entry_for_missing_schema_is_rejected`: a missing schema before `pg_catalog`
  is absent from `current_schemas` but still rejected.
- `test_path_changes_after_startup_never_reach_pooled_connections`:
  - `verify()` passes first.
  - Then a shadow `uuid = uuid` operator and an `ALTER ROLE ... SET search_path` are
    added, and the shadow is shown live for a new unpinned session.
  - New pooled connections are still pinned, and the comparison stays correct.
- `test_direct_reads_of_protected_tables_are_rejected` has 18 cases: six protected
  tables across the app, identity and public credentials. Each is granted as a table
  grant, a column grant (L2), or a grant to a NOINHERIT LOGIN behind `-c role=` (L1).
- The M1, role-default, supported-path and rule tests were updated for the
  configured-path rule and the pin.

Implementation verification on macOS: Ruff format and lint, `mypy --strict` and
`check_repo.py` passed. `scripts/db.py test` exited 0 with **757 passed, 72 subtests
passed**, including the frozen SQL suites, migrations and migration SQL suites. This is
not independent QA.

Against the `c55a667` verifier, the LOW-1 tests, the pooled trap test and all 12 column
and LOGIN-behind-role cases fail. The six plain table-grant cases already passed there.

### LOW-A — strict configured-path parsing

The security re-review of `d2b7c74` returned REQUEST CHANGES for one LOW finding,
LOW-A. Everything else held, including hook ordering, pin lifetime, `reset_val` sources
and L1/L2.

The `d2b7c74` parser accepted paths where PostgreSQL reads a different schema ahead of
`pg_catalog`. The reviewer reproduced each of these with a live shadow operator:
- quoted names with spaces, such as `" pg_catalog"` or `"   "`;
- quotes inside unquoted names, such as `a"b,pg_catalog,c"d`;
- Unicode whitespace;
- `pg_"catalog"`.

Runtime connections stayed pinned throughout. The configured path matters only if a
connection runs `RESET search_path`, `RESET ALL` or `DISCARD ALL`; the app runs none
of these.

Correction: `_path_entries` no longer reimplements PostgreSQL's identifier parsing.
- It accepts only lowercase ASCII identifiers: unquoted (ASCII-folded), double-quoted
  with no change, or `"$user"`.
- Separators may carry only PostgreSQL's ASCII whitespace.
- Anything else fails closed: quotes or spaces inside names, commas inside quotes, and
  empty or non-ASCII entries.
- The hook comment now notes that RESET/DISCARD would revert to the admitted path.

Tests:
- `test_catalog_first_rule` gains the reproduced strings, `pg_catalog,,marathon`,
  `"", pg_catalog`, a non-ASCII name, and a legitimate ASCII-whitespace path.
- `test_configured_paths_outside_strict_subset_are_rejected` sets two of them as real
  role settings, and admission rejects both.
- The `d2b7c74` parser accepted 7 of these hostile strings; the new parser rejects them
  all.
- Full harness: **768 passed, 72 subtests passed**, with Ruff and `mypy --strict` clean.

## F2 — exact monetary responses and display

Organizer price and usage responses now serialize monetary minor units as decimal
strings. The changed JSON fields are `Price.priceMinor`,
`UsageSummary.feeContract.fixedFeeMinor`, `perExtraPhotoMinor`, and
`UsageSummary.estimatedOverageMinor`. Null estimates remain null. Pydantic retains
integers internally, and the serializer/schema explicitly represent JSON money as
strings. PostgreSQL bigint storage, fee terms, price-history behavior and arithmetic
are unchanged. A computed overage estimate can exceed bigint and still serialize exactly.

The web types retain those strings through JSON parsing. `formatMinor` uses `BigInt`
quotient and remainder, with exactly two fractional digits, avoiding conversion through
JavaScript `number`. Ordinary 12345/54321 minor-unit prices display as PKR 123.45/543.21.
The maximum stored value `9223372036854775807` displays as
**PKR 92233720368547758.07**. API regressions verify exact storage/GET/PUT responses at
zero, ordinary values, values beyond JavaScript's safe-integer range and bigint maximum;
they also reject bigint overflow and exercise an estimate of twice bigint maximum.

Eleven web regressions cover ordinary/boundary amounts, zero versus absent estimate,
maximum bigint, larger computed estimates, and actual API-client JSON parsing. Chrome
verifies ordinary price saves, maximum fee display, exact maximum price prefilling and
client navigation using the production build and real API/database.

Compatibility consideration: consumers of these organizer response fields must accept
decimal strings. The bundled dashboard and v0.4 response schemas are updated together.
Existing input schemas and the dashboard's safe-integer form-write limits are unchanged;
the correction guarantees exact reads/display without silently rounding an unsupported
web form submission. Broader input UX changes were not part of this correction.

## F3 — event heading after mutations

The shared event layout was reused across action redirects, retaining its old status
although the child page and database had changed. After a successful server action,
`act` now calls Next.js `refresh()` before its flash redirect. Existing API reads use
`no-store`, so shared layouts and child pages receive current server metadata. Failed
mutations continue through the existing error/authorization handling.

The browser regression signs in through the real callback/token-verification flow using
a local signed synthetic OIDC issuer. It uses the actual event tabs and actual forms to
rename, publish, unpublish, republish and archive. It checks the shared heading, API status
and public-detail visibility, then navigates between overview and pricing again. A window
marker proves that the same browser document survives: there is no manual reload or
post-mutation `page.goto` hiding the original defect.

## F4 — task YAML

The five colon-containing titles in P2-002/003/004/005/010 are quoted. `check_repo.py` now
parses every task YAML using locked PyYAML and checks mapping shape, matching task ID and
a nonempty string title. Six regressions exercise valid tasks, malformed YAML, incorrect
title shape, mismatched IDs, empty titles and a properly quoted colon title. CI and the
README use the locked API environment for the repository checker. No Python dependency
or lockfile change was required; PyYAML was already a locked development dependency.

## C1/C2 — contract accuracy and availability

Public event names document `maxLength: 100`; public cursors document `maxLength: 200`.
Organizer event/roster cursors now use a separate UUID schema. Existing price/fee input
bigint upper bounds are explicit. Contract regressions compare every currently bounded
runtime query parameter and both UUID cursors with generated FastAPI constraints, and
exercise real HTTP boundaries and safe errors.

Every one of the 70 documented operations has `x-runtime-status`: 38 implemented,
3 placeholders, 3 test-only, and 26 future-phase operations absent from the runtime.
A regression compares those labels with the actual route inventory, including health.
`x-gated` remains a separate annotation for additional product gates. The acknowledgement-only
participant challenge, authorized orders/upload 503 placeholders, and synthetic participant
session lifecycle are explicitly distinguished from full future implementations. The
future request/response descriptions remain planning contracts. No future endpoint was
implemented. The informational C3 orders-pagination stub remains a disclosed placeholder.

Current P2-018/progress/demo records also stop claiming that admin contract viewing is
missing: migration 0009, exact-pair GET and the saved-contract UI are already present.
Historical verification sections remain historical evidence.

## Complete change inventory

| Path | Change |
|---|---|
| `apps/api/src/marathon_api/database.py` | Authenticated LOGIN, role graph/attributes/ownership and catalog qualification |
| `apps/api/src/marathon_api/schemas.py` | Exact monetary JSON serialization and generated response schemas |
| `apps/api/tests/test_database_principals.py` | 32 real-PostgreSQL credential/startup regressions |
| `apps/api/tests/test_pricing.py` | String assertions, ordinary/extreme storage and response/estimate regressions |
| `apps/api/tests/test_contract_v0_4.py` | Availability inventory, query-constraint parity and actual HTTP bounds |
| `apps/api/tests/test_task_yaml.py` | Task validator positive and negative regressions |
| `apps/web/src/components/format.ts` | Integer-only monetary formatting |
| `apps/web/src/lib/types.ts` | Exact monetary response strings |
| `apps/web/src/server/staff.ts` | Router refresh following successful actions |
| `apps/web/tests/money.test.ts` | Eleven exact monetary display/client regressions |
| `scripts/check_repo.py` | Parse and validate all task YAML alongside frozen checks |
| `.github/workflows/checks.yml`, `README.md` | Invoke checker in locked API environment |
| `tasks/P2-002.yaml`, `P2-003.yaml`, `P2-004.yaml`, `P2-005.yaml`, `P2-010.yaml` | Quote malformed titles |
| `tasks/P2-018.yaml` | Corrective scope, paths, protected review gate, evidence and outstanding approvals |
| `docs/api/marathon_photo_openapi_v0_4.yaml` | Exact money, parameter constraints, operation availability |
| `docs/api/phase-2-runtime.md` | Runtime correction/compatibility and availability documentation |
| `docs/exec-plans/phase-2-progress.md`, `phase-2-demo.md` | Current correction record and obsolete contract-viewing claims |
| `docs/implementation/P2-018-acceptance-corrections.md` | This implementation, verification and risk report |
| `docs/api/P2-018-corrections-evidence-2026-11-19/` | Reproduction helpers, command metadata/logs, browser results/screenshots and integrity manifests |

The evidence directory's README explains helper provenance and reproduction. Its manifest
lists every retained file/hash; the final source inventory records all changed project
paths/hashes. Frozen SQL/schema suites and migrations remain byte-for-byte unchanged.

## Verification

All final commands below exited 0. The complete final harness took 651.768 seconds;
pytest reported **713 passed, 72 subtests passed, 37 warnings, no skips**, in 642.84
seconds. Its 47 additional tests comprise 32 principal, 6 monetary boundary, 6 task
YAML and 3 contract tests. A preliminary full run passed 705 tests before eight
additional principal cases and final catalog qualification were settled; it does
not replace the final run.

| Check | Final result | Evidence |
|---|---|---|
| Locked Python sync | 81 packages resolved/audited; lock unchanged | `locked-sync.json` |
| Frozen schema and task YAML | Passed; original frozen hashes and all task YAML valid | `repo-integrity-final.*` |
| Ruff format | Passed; 73 Python files | `ruff-format-rerun.*` |
| Ruff lint | Passed without final warnings | `ruff-lint-final.*` |
| Strict API types | Passed; 32 source files | `mypy.*` |
| Complete PostgreSQL/API/contracts | 713 tests and 72 subtests passed; no skips | `postgresql-api-final.*` |
| Original SQL suites | All six unchanged suites passed | Within `postgresql-api-final.log` |
| Migrations/SQL checks | 0001-0009 and all nine migration SQL suites passed | Within `postgresql-api-final.log`; browser snapshot also reports 0009 |
| Focused principal suite | 32 passed; 681 intentionally deselected | `postgresql-principals-focused.*` |
| Actual unsafe API process startup | All 3 components rejected; exit 3 before serving | `credential-startup-results.json` |
| F1 Chrome startup checks | 3 connection-refusal cases passed, paired with exact guard rejection | `browser-startup-results.json` |
| F2/F3 production Chrome flows | 5 grouped scenarios passed; actual forms/navigation, no manual reload | `browser-regressions.json`; two PNGs |
| Web strict types | Passed | `web-typecheck.*` |
| Complete web tests | 130 tests, 19 suites; no skips/failures | `web-tests-final.*` |
| Production build | Passed; Next.js 16.4.5 optimized build | `production-build-final.*` |
| Python vulnerability audit | No known vulnerabilities; editable project excluded | `pip-audit.*` |
| npm vulnerability audit | Zero known vulnerabilities | `npm-audit.*` |
| Whitespace | Passed | `diff-check.*` |
| Cleanup/privacy/original evidence | All test databases/LOGINs disposed; ports released; 114 original evidence files unchanged; no scanned secret-pattern hits | `cleanup-integrity.json` and cleanup records |

The 37 warnings are the existing Starlette/httpx deprecation and 36 existing Alembic
`path_separator` deprecations. The web package defines no separate lint command;
TypeScript checks, tests and production compilation passed. Full Gitleaks execution
is not verified locally because the executable is absent; hosted CI remains a gate.
Frozen schema/baseline suites and every migration/database source are unchanged.
Generated runtime clusters, logs and isolated browser tooling were removed after
shutdown; dependency virtualenv/node_modules and package caches remain ignored.


Environment: Python 3.13.17, uv 0.9.10, PostgreSQL 17.12, Node 24.14.1, Next.js 16.4.5,
Chrome 157.0.8103.79 and isolated Playwright 1.65.1. Explicit Python/uv executables were
used because PATH's Python is 3.10 and uv is absent from PATH. Locked API/web installs
were used without modifying manifests/locks. The browser environment uses real application
authentication and authorization with only synthetic local identity transport. It binds
only loopback and blocks non-loopback identity/browser requests. It is not live Cognito,
AWS, email or a deployed-provider validation.

Initial verification attempts encountered Windows sandbox restrictions on dependency
networking, Node subprocess spawning, and pytest's default temporary directory. Locked
installs and required process checks succeeded with scoped permitted execution. A recorded
Ruff format check crashed while traversing two inaccessible temporary pytest cache
directories; removing only those generated workspace directories and rerunning passed.
The initial web-test/build recorder could not print Unicode to cp1252 after recording
successful child exit codes; its stdout encoding was corrected. Those child results
were successful, and final replay records are authoritative where present. The initial
non-database subset had 7 passes, 2 explicit integration skips and 5 temporary-directory
permission errors; the sandboxed Node run could not spawn its 8 test-file processes.
Neither is substituted for the final full harness or permitted web run. These setup
failures are not counted as product passes. No approval review rejected a requested action.

### R1 correction verification (macOS workspace, 19 November 2026)

Run after the R1 correction on `task/P2-018-remediation` (parent `ceb6c10`), using the
repository harness on local PostgreSQL. Each run used a fresh `marathon_photo_test_*`
database that the harness dropped afterwards. All commands exited 0:

- `scripts/check_repo.py`: repository conventions, task YAML and frozen v0.2 baseline OK.
- Ruff format (73 files) and Ruff lint passed. `mypy --strict` passed (32 source files).
- `scripts/db.py test`: six frozen SQL suites, migrations and migration SQL suites passed.
  **715 passed, 72 subtests passed, 37 warnings** (713 previous + 2 R1 regressions).

No web code changed, so web checks were not rerun. pip-audit was not rerun because no
dependency changed. Shaheer's raw R1 evidence directory is not in this workspace. This
local run is implementation evidence, not independent QA.

### Fresh-context security re-review and QA of 80dac32

Both were run on 19 November 2026 by fresh-context agents launched by the implementing
session, at exact head `80dac32`. They used only disposable `marathon_photo_test_*`
databases, changed no tracked files and created no commits.

**Security re-review: APPROVE WITH NOTES. R1 resolved, no regressions.**
- The reviewer extended the traps to `set_config`, to `=`/`<>` on mixed `name`/`text`
  operands and to `<>(oid,oid)`, under these paths:
  - `<shadow>,pg_catalog,marathon`
  - `pg_temp,<shadow>,pg_catalog`
  - `$user,<shadow>,pg_catalog`
- Those runs also used unusual startup settings: `transform_null_equals`,
  `standard_conforming_strings=off` and `default_transaction_read_only`.
- It also tried a hostile path set as a role default.
- In every case the verifier held, and the pin did not leak into pooled connections.
- Its full harness run: 715 passed, 72 subtests passed.
- Findings: M1 MEDIUM (fixed, see above), L1 and L2 LOW (deferred), and two INFO notes
  (SQLAlchemy first-connect introspection; gaps in the trap set).

**Full QA: PASS WITH NOTES.**
- Repository check, Ruff, `mypy --strict`, pip-audit, `uv sync --locked`, `npm ci`,
  web typecheck, `npm test` (130), `npm run build` and `npm audit` all passed.
- Harness: 715 passed, 72 subtests passed, 0 skipped. The six frozen suites, migrations
  0001–0009 and the nine migration SQL suites all passed.
- Frozen baseline hashes match, and `docs/database` and `db/migrations` are unchanged
  from `origin/main`.
- Acceptance: F1, F2 (API and formatter), F4, C1, C2 and R1 verified. F3 is not verified
  by automated QA.
- Notes: the cited evidence directory is missing, the AGENTS.md check command is
  outdated, monetary strings break external clients under an unchanged version, the
  web write cap is `Number.MAX_SAFE_INTEGER`, and the runtime search path was exposed
  (addressed by M1).

## Remaining risks and release gates

- Security re-review and full QA of the LOW-A commit (which follows `d2b7c74`) remain outstanding. Whether
  fresh-context agent reviews satisfy the independent gate is for the project owner to
  decide. This implementing session cannot approve its own protected change.
- F3 browser behavior has no automated coverage. The Windows browser evidence is not in
  the repository. On 19 November 2026 nabilazahraa checked it manually while signed in
  locally through Cognito on branch head `de6128b`, and it passed. After Publish,
  Unpublish and Archive, the event heading updated each time without a reload.
  - The owner membership for this check was created by a direct local development
    database insert, because invite provisioning is disabled locally.
  - So this is F3 evidence only, not P2-019 invitation evidence.
- Optional INFO from the `c55a667` re-review: a schema after `pg_catalog` that the
  migration owner controls could still supply better-matching overloads (e.g.
  `cardinality(text[])` in `routers/roster.py`). That needs CREATE on `marathon`.
- AGENTS.md still lists `python3 scripts/check_repo.py`, which fails without PyYAML.
  README and CI use `uv run --project apps/api`. AGENTS.md is outside P2-018's paths.
- Hosted CI, including its full Gitleaks job, and human approval referencing the exact
  eventual review head remain outstanding.
- Monetary response types change from JSON numbers to decimal strings. External clients
  must preserve precision and adapt to the documented response contract. This breaks
  outside v0.4 consumers, yet OpenAPI `info.version` stays `0.4.0` (QA note).
- The web form's existing maximum safe-integer write limit remains; extreme stored values
  display exactly, and out-of-range form writes are rejected without changing the value.
- Refresh affects successful server actions generally. Verified browser coverage targets
  name/status and prices; it is not exhaustive acceptance of every mutation/UI path.
- The scoped role guard verifies admission/configuration; it does not remove the operator's
  ability to change PostgreSQL roles after startup. Operational credential controls remain
  necessary. Existing RLS and authorization tests remain separate defenses.
- Original acceptance limitations remain: roster/pricing/admin writes have no new general
  revocation-through-commit guarantee; branding can leave unreferenced private objects;
  admission/session state remains process-local; deployed shared sessions/provider and
  retention/biometric/payment gates remain unresolved. No production readiness is claimed.

P2-018 and Phase 2 are not declared complete. There was no merge or deployment.
