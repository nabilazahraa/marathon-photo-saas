# Phase 1: implementation and verification

**Closed:** the project owner confirmed Phase 1 complete on 17 November 2026. PR #1
(`task/P1-002-secure-api-foundation`) was merged into `main` as `f0bfc8b`. The
independent-review record for that PR was not re-verified when Phase 2 began; the
historical notes below are kept as written at delivery time.

Phase 0 was confirmed complete by the project owner on 17 November 2026. Phase 1
implementation and local verification are recorded below. The Phase 1 PR carries
the commit and hosted CI evidence; independent review remains pending. The checkout
began on an unborn main branch with documents only.

| Task | Delivery | Release state |
|---|---|---|
| P1-001 | Approved S2 membership resolver, versioned SQL migration structure and SQL regression checks | Implemented; independent review pending |
| P1-002 | FastAPI factory, nine core ORM mappings, scoped roles, Cognito verifier, server authorization, signed participant test stubs, health/readiness, safe logs/errors, containers and CI | Implemented; independent review pending |
| P1-003 | Root project guidance, setup README, frozen baseline checks, runtime contract and reproducible test harness | Implemented; independent review pending |

`status: implemented` in task records deliberately does not mean merged or approved.

## Verification evidence

Verified on 17 November 2026 (Asia/Karachi), Python 3.13.3, uv 0.9.10,
Docker PostgreSQL **17.12**, with no real participant data or AWS calls.

| Exact command/check from repository root | Result |
|---|---|
| `python3.13 scripts/check_repo.py` | Exit 0; frozen schema and original test-file hashes unchanged |
| `apps/api/.venv/bin/ruff format --check apps/api scripts db/migrations` | Exit 0; 17 files formatted |
| `apps/api/.venv/bin/ruff check apps/api scripts db/migrations` | Exit 0 |
| `apps/api/.venv/bin/mypy --strict apps/api/src` | Exit 0; nine source files |
| `apps/api/.venv/bin/python scripts/db.py test` | Exit 0; six original SQL suites, migration SQL suite, **67 Python tests and 72 contract subtests passed** |
| `apps/api/.venv/bin/pip-audit --skip-editable` | Exit 0; no known vulnerabilities; editable local package intentionally excluded |
| Gitleaks 8.24.2 `dir /repo --redact --no-banner` in Docker against a copy of Git-visible files | Exit 0; no leaks; ignored local secrets excluded |
| `docker compose up -d --build api` after bootstrap | Exit 0; non-root API and PostgreSQL containers started |
| HTTP GET `/health/live`, `/health/ready`, `/docs`, `/openapi.json` on localhost:8000 | All 200 |
| Runtime environment assertion in API container | UID 10001; bootstrap and migration credentials absent |
| Database inventory after tests | Development database preserved; zero disposable test databases remaining |

The test harness covers two organizations, multiple events, tenant read/write denial,
missing/rolled-back RLS context and pool reuse, assignment and membership revocation,
photographer roster/commerce denial, real RS256 verification failures, signed-locator
tampering and rotation, participant expiry/revocation/registration binding, concurrent
one-time challenge consumption, secure cookies, CSRF checks and safe error/log output.
Core ORM columns and nullability are compared with the real v0.2 database.

Docker development PostgreSQL listens on localhost **55433**, leaving the existing local
service on 5432 untouched. API docs are at **http://localhost:8000/docs**. The generated
`.env` has mode 0600 and is ignored by Git. The temporary native validation cluster was
stopped; the project Compose database and API remain running.

One upstream Starlette warning recommends migrating TestClient from httpx to httpx2.
Tests pass with the agreed locked httpx setup; this warning is retained as follow-up.
The macOS host repeatedly marked virtualenv .pth files hidden. Tests now explicitly
load `src`, and the documented host Uvicorn command uses `--app-dir apps/api/src`.


## Boundaries

Staff authentication needs a configured Cognito pool/client and administratively provisioned
app_users and memberships. JWT cryptographic tests use locally generated RSA keys; no live
Cognito integration is claimed. The synthetic participant adapter is test-only, with no public
issuance route. Generic challenge acknowledgement does not deliver email. Real Magic Links,
lookup abuse controls and email verification remain Phase 4. Biometrics, gallery, uploads,
commerce and production deployment remain in their planned phases.

## Release gates remaining

- Independent security/schema review and full QA by a non-implementing session or engineer.
- Hosted GitHub Actions `checks` passing on the PR head revision (see the PR checks).
- Human approval before merge. No remote branch protection was configured in this session.
