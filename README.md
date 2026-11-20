# Marathon Photo SaaS

A multi-organizer sports photography platform. Organizers manage events and photographers;
verified participants will discover watermarked photos and buy originals. The backend uses
FastAPI, PostgreSQL tenant isolation and Cognito staff identity. Next.js begins in Phase 2.

**Phases 0 and 1 are complete**, as confirmed by the project owner on 17 November 2026
([Phase 1 evidence](docs/exec-plans/phase-1-progress.md)). **Phase 2 is complete**,
confirmed on 19 November 2026 ([Phase 2 evidence](docs/exec-plans/phase-2-progress.md)).
Current work is [Phase 3: bulk photo ingestion and processing](docs/exec-plans/phase-3-progress.md).
Production infrastructure, participant email login, real biometrics and payments remain
later or gated work.

Read [AGENTS.md](AGENTS.md), [the docs index](docs/README.md),
[architecture](docs/architecture/current-architecture.md), and
[the phase delivery plan](docs/exec-plans/phase-delivery-plan.md).
[CLAUDE.md](CLAUDE.md) imports the same project instructions for Claude Code.

## Local setup

Requires Python 3.13, uv **0.9.10**, PostgreSQL client (`psql`), and Docker Compose
for PostgreSQL 17. Alternatively use a dedicated local PostgreSQL 17 instance.

```bash
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install uv==0.9.10
uv sync --locked --project apps/api
python3 scripts/init_env.py
```

In this prepared checkout, `.venv`, `.env` and the development database already exist;
activate `.venv` to use the installed `uv`. The commands above are for a new clone.

The initializer creates a private `.env` with random credentials and refuses to overwrite an
existing file. Alternatively copy `.env.example` and replace every password/key placeholder. Keep each
role's DSN password consistent with its corresponding `MARATHON_*_PASSWORD`. Set the
container DSNs with hostname `db` on port 5432, and host DSNs with `127.0.0.1`
on port 55433. Compose uses host port 55433 to coexist with other local PostgreSQL
instances; set `MARATHON_DB_PORT` and host DSNs together to change it. Percent-encode any
reserved characters in DSN passwords; `secrets.token_urlsafe(32)` produces suitable values.
The local `.env` is ignored by Git; production uses a secret manager.

```bash
docker compose up -d db
uv run --project apps/api python scripts/db.py bootstrap
uv run --project apps/api uvicorn marathon_api.main:create_app --factory --app-dir apps/api/src --reload --no-access-log
```

Run commands from the repository root so settings load the root `.env`. Bootstrap creates
`marathon_photo_dev`, loads frozen schema v0.2, applies migration 0001, and creates separate
LOGIN roles for the API, identity adapter, worker and public discovery. It refuses to overwrite
an existing development database or reuse existing LOGIN roles. Privileged credentials are
used only by bootstrap, migrations and the disposable test harness. The API receives only its
two scoped DSNs; the container explicitly excludes bootstrap credentials.

The API serves [liveness](http://localhost:8000/health/live),
[readiness](http://localhost:8000/health/ready), and [interactive docs](http://localhost:8000/docs).
To run the API in Docker after bootstrap, stop the host API and run `docker compose up --build api`.

Health checks work without AWS. Staff endpoints require a configured Cognito issuer/client
and an active app_users row linked to an organization membership. There is no development
login bypass and no automatic staff enrollment. Test fixtures provide synthetic staff and
participant identities exclusively in disposable test databases.

## Verify

```bash
uv run --project apps/api python scripts/check_repo.py
uv run --project apps/api ruff format --check apps/api scripts db/migrations
uv run --project apps/api ruff check apps/api scripts db/migrations
uv run --project apps/api mypy --strict apps/api/src
uv run --project apps/api python scripts/db.py test
uv run --project apps/api pip-audit --skip-editable
```

The full harness creates a fresh `marathon_photo_test_<random>` database, runs **all six
unchanged v0.2 SQL suites**, applies Alembic migrations, runs migration-specific SQL checks,
and runs Python API/security/contract tests through real least-privilege LOGIN roles.
It drops only the database it created and its generated LOGIN roles in a `finally` block.
Development data is untouched. Running `pytest` directly without harness settings runs unit
checks and explicitly skips integration checks; this alone is insufficient for phase acceptance.
The original schema runner remains available at `docs/database/tests/run_tests.py`.

CI is defined in `.github/workflows/checks.yml`: repository conventions, formatting, lint,
strict types, PostgreSQL-backed tests, dependency audit, the web dashboard's typecheck, unit
tests, build and npm audit, credential-free CDK assertion tests/synthesis, and secret scanning. The aggregate
required status is `checks`. Independent review and a green hosted CI run are still release gates.

## Development AWS infrastructure

P3-002 adds a TypeScript CDK app under `infra/`. See the [local commands](infra/README.md)
and [development stack runbook](docs/architecture/dev-aws-stack.md) for the resource
design, integration boundaries, database bootstrap, pricing and teardown.

```bash
cd infra
npm ci
npm test
npm run synth
```

Local synthesis needs no AWS credentials. The stack contains private encrypted buckets,
SQS/DLQ, a disabled Lambda shell, private PostgreSQL 17 RDS, separate Secrets Manager
LOGIN secrets, scoped IAM, monitoring and a USD 150 monthly warning budget, with
50/80/100% alerts at USD 75/120/150. It does not
install a worker implementation or bootstrap the hosted database. P3-003/P3-004/P3-005/
P3-009 integration and review remain necessary. No resources have been deployed;
deployment requires separately recorded `production_aws` approval for the development
account and `us-east-1`. Shaheer Tariq requested the budget increase on 20 November
2026. The later [Phase 3 ownership decision](docs/exec-plans/phase-3-governance.md)
assigns implementation, review coordination and final human approvals to Shaheer;
Nabila will not participate in Phase 3. Formal budget acceptance now belongs in
Shaheer's separate `production_aws` approval; no bootstrap or deployment is
authorized by the ownership change. Independent review/QA, hosted CI and exact-head
approval remain mandatory.
Current upstream CDK has a tracked moderate bundled dependency
advisory; details and audit thresholds are in `infra/README.md`.
The [security remediation record](docs/exec-plans/p3-002-security-remediation.md)
tracks the original FAIL verdict, local corrections, required GitHub protections
and restricted bootstrap design. Initial deployment also requires a privately
supplied approved alert destination and confirmation/delivery evidence. No settings
or AWS resources are changed by local plan generation.
The [deployment-readiness checklist](docs/exec-plans/p3-002-deployment-readiness.md)
lists the remaining gates and exact future commands using `marathon-dev` for the
real development deployment; no bootstrap or deployment is authorized yet.

## Processing worker

P3-005 adds the SQS adapter, lease-fenced Lambda runtime and test-only local queue.
See [worker behavior, verification and integration requirements](docs/architecture/p3-005-processing-worker.md).
The worker remains disabled; reviewed preview/OCR processors, packaging/configuration
and separate approvals are required before activation. Normal CI needs no AWS credentials.

## Web dashboard

`apps/web` is the Next.js dashboard (Phase 2, P2-013 to P2-017). It requires Node.js 22.18
or later and npm. Dependencies are pinned in `apps/web/package-lock.json`.

```bash
cd apps/web
npm ci
npm run typecheck
npm test            # Node's built-in test runner; no network, no database
npm run build
MARATHON_API_BASE_URL=http://127.0.0.1:8000 MARATHON_WEB_ORIGIN=http://localhost:3000 npm run dev
```

- **Server-side access only.** The Next.js server is the only caller of the API. The
  browser holds an opaque httpOnly session cookie, never an access token. HTTPS uses
  `__Host-` cookies; explicit HTTP loopback development uses separate local cookies.
  Mutations are server actions, so Next.js checks their origin.
- **Cognito staff sign-in.** The server-only adapter uses authorization code flow with
  PKCE, state and nonce, verifies both tokens, and checks live API/database rights
  before creating a session. Configure the existing pool/client/domain as described in
  [Cognito setup and PowerShell instructions](docs/implementation/cognito-staff-login.md).
  Missing/unsafe configuration disables sign-in. There is no development bypass,
  automatic email linking or invitation activation.
- **Local sessions only.** `MARATHON_WEB_SESSION_STORE=memory-local` requires explicit
  development mode and loopback services. Sessions disappear on restart. Deployed
  sign-in is disabled until shared session storage is implemented and reviewed. A local
  production build is supported, but does not make process-local sessions deployable.
- **Initial platform admin.** The documented operator-only local bootstrap uses separate
  migration credentials and an independently verified Cognito subject, with an atomic
  database grant/audit. It cannot grant rights by matching email.
- **What works today:** the public directory at `/` works against a running API that has
  `MARATHON_PUBLIC_DSN` set.
- **Navigation follows roles.** Navigation and page guards mirror the API's capability
  rules: photographers see only assigned events and the upload placeholder. The API
  remains the authority and rechecks every request.

## Migrations and project layout

```text
apps/api/src/marathon_api/  app factory (main), settings, ORM mappings, auth, scoping (deps),
                           problem/log handling (http), audit writer, routers/ by route group
apps/api/tests/            unit and real-PostgreSQL behavior/security tests
apps/web/                  Next.js dashboard: src/app routes, src/lib pure logic, src/server
                           server-only session/API helpers, tests/ unit tests and fakes
infra/                     TypeScript development CDK app and CloudFormation assertion tests
db/migrations/            reviewed SQL + forward-only Alembic revisions
db/tests/                 migration-specific database tests
docs/                     requirements, contracts, frozen baseline and delivery plans
scripts/                  bootstrap/test harness and repository checks
tasks/                    Per-task implementation and verification records
```

Schema v0.2 and its baseline SQL suites are frozen and hash-checked. Do not edit them.
Add reviewed, numbered SQL in `db/migrations/` and an explicit Alembic revision. Autogeneration,
ORM schema creation and downgrades are disabled. Migration bookkeeping is in `public`, outside
`marathon`. For an already initialized development database, apply approved migrations with:

```bash
# Set MARATHON_MIGRATION_DSN separately to the local migration/admin connection.
uv run --project apps/api alembic -c alembic.ini upgrade head
```

See [the Phase 1 runtime contract](docs/api/phase-1-runtime.md) and [the Phase 2 runtime
contract](docs/api/phase-2-runtime.md) for the implemented endpoints; the
[v0.4 contract](docs/api/marathon_photo_openapi_v0_4.yaml) documents all of them.
The full [v0.3 product contract](docs/api/marathon_photo_openapi_v0_3.yaml) also describes future
phases; it does not claim those features exist. The [SRS](docs/requirements/Marathon_Photo_SaaS_SRS_v1_0.pdf)
and [schema decisions](docs/database/schema-decisions.md) retain the deferred product gates.
