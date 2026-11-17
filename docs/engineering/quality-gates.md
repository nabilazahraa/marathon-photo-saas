# Engineering quality gates

## Every change
- Matches approved task scope and architecture.
- Tests cover behavior and failure paths.
- Formatting, lint and type checks pass for touched components.
- No secrets, participant media, roster data or personal data in fixtures/logs.
- Docs/contracts updated when behavior changes.
- Independent review records findings and evidence.

## Backend security
- Tenant scope comes from verified server identity/membership, never arbitrary request input.
- Transaction-local RLS context is set in the same transaction as protected queries.
- Missing tenant context denies access.
- Cross-organization/event reads and writes are tested negatively.
- Photographer permissions do not imply billing/roster permissions.
- Application DB role is least privilege; owner/superuser prohibited.
- Logs/errors do not leak tokens, participant data or private object keys.

## Media and recognition
- Originals remain private; preview/download paths separately authorized.
- Upload validation, checksums/dedupe, retries and replay behavior tested.
- Face indexing/search disabled unless event authorization, participant consent, identity binding, retention and deletion requirements are met.
- Bib and face candidate matches never establish identity by themselves.
- Real pilot data stays out until signed permission/scope evidence is reviewed.

## Evidence
Record exact commands, exit codes, test counts, environment, review outcome, commit/PR and residual risks. Build success alone is not acceptance evidence.

## Engineering standards (P0-004)
**Status:** Phase 0 completed per project owner on 17 November 2026. Standards implemented in Phase 1; see the root README for current commands. Independent review and hosted CI remain pending.

### Repository layout
| Path | Contents | Introduced in |
|---|---|---|
| `apps/api/` | FastAPI service: `pyproject.toml`, `src/marathon_api/`, `tests/` | Phase 1 |
| `apps/web/` | Next.js app | Phase 2 |
| `packages/` | Shared web code only when a product task needs it; do not scaffold empty packages | As needed |
| `db/migrations/` | Versioned SQL applied **on top of** schema v0.2, named `NNNN_<description>.sql`. Phase 1 defines the migration runner in its approved task | Phase 1 |
| `db/tests/` | Database tests for the migrations, in the same style as the v0.2 suites | Phase 1 |
| `docs/database/` | **Frozen** schema v0.2 and its six original SQL suites. They run unchanged, so the baseline stays reproducible | exists |
| `infra/` | AWS CDK | Phase 3 (non-production), Phase 6 (production) |
| `docker-compose.yml` | Local PostgreSQL 17 | Phase 1 |
| `tasks/`, `scripts/`, `docs/` | Planning, workflow tooling and documentation | exists |

### Decisions
| Area | Decision | Why |
|---|---|---|
| Python | 3.13 (`.python-version`) | Project-lead decision |
| Python dependencies | `uv`, with `pyproject.toml` and a committed `uv.lock`. The exact `uv` version will be pinned in CI when the API is scaffolded | Fast, reproducible locks, one tool for venv, install and run |
| Python lint and format | `ruff check` and `ruff format`, line length 100 | One fast tool replaces flake8, isort and black |
| Python types | `mypy --strict` on `src/` | Catches tenant-context and model mistakes early |
| Python tests | `pytest` and `httpx` against a real PostgreSQL. No SQLite or mocked database for data-access tests | RLS and constraints only exist in PostgreSQL |
| Backend libraries | FastAPI, Pydantic 2, SQLAlchemy 2.x and psycopg 3. Versions are pinned in `uv.lock` at the start of Phase 1 | Architecture decision |
| Migrations | Hand-written SQL files in `db/migrations/`, applied by Alembic with **autogenerate disabled**. Bookkeeping lives outside the `marathon` schema | Satisfies "no destructive ORM autogeneration". SQL stays reviewable by the schema owner |
| Database, local | PostgreSQL 17 in Docker Compose. Two databases: `marathon_photo_dev` for development and `marathon_photo_test_*`, which is disposable and recreated per run. The harness will create a fresh test database before each run. The existing v0.2 runner accepts names starting with `marathon_photo_test`, requires an empty schema on initial application, and does not create or drop databases | Keeps development data apart from the disposable test database |
| Database credentials, local | A Phase 1 bootstrap script will create LOGIN roles mapped to the v0.2 group roles. Passwords come from a git-ignored `.env`. Privileged credentials are restricted to bootstrap, migrations and the test harness; API queries and authorization tests use least-privilege application roles, never owner, superuser, migration or BYPASSRLS credentials | Least privilege from day one |
| Node | 24, with an exact patch pinned in `.nvmrc` when the web app is scaffolded | One agreed runtime major for local development and CI |
| Web packages | `pnpm`, with an exact version in `package.json`'s `packageManager` and a committed `pnpm-lock.yaml` when the web app is scaffolded | Strict, reproducible installs |
| Web quality | TypeScript `strict`, ESLint, Prettier and Vitest. Next.js version pinned at the start of Phase 2 | Standard Next.js toolchain |
| Security checks | `gitleaks` secret scan in CI. `pip-audit` for Python and `pnpm audit --prod` for web | AGENTS.md: no secrets, and dependency risk reviewed |
| CI | GitHub Actions `checks`: repository checks, then the API, database and web jobs as each component lands | Required before merge |

Exact tool versions are recorded in the component lockfile or CI configuration when that component is scaffolded (API in Phase 1, web in Phase 2), and updated through reviewed PRs. Python quality tools and `pip-audit` belong to the API development dependency group; web quality tools belong to web `devDependencies`. Repository checks use only the Python standard library; contract-test dependencies are in the API dev group.

### Current verification

Use the exact commands in [README.md](../../README.md). The full harness is
`uv run --project apps/api python scripts/db.py test`: fresh database → unchanged
v0.2 schema and six baseline suites → Alembic migrations → db/tests → Python tests.
The original baseline runner is preserved. Frozen-file hashes are checked by
scripts/check_repo.py. No task-selection tool or custom review skills are installed.
Frontend commands remain deferred to Phase 2. Hosted CI and independent review
must be recorded separately from local test success.
