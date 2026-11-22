# P3-002 local implementation and verification

Local development IaC is implemented on `task/P3-002-dev-aws-stack`, based on
`7834389266903f1895e2646480b0dad6e0edaf62`. This report includes initial local
implementation, budget/governance amendments and review preparation. It is
implementer evidence, not independent approval or a Phase 3 completion claim.
No AWS account was accessed; no AWS bootstrap, deployment, resource mutation,
outbound participant message or dataset processing occurred. Historical local-only
sections below precede the later explicit request to commit/push and open a draft PR.

## Delivered scope

- TypeScript CDK app, exact dependency pins and npm lockfile under `infra/`.
- Two private encrypted S3 buckets, ownership/public-access/TLS controls, one-day
  incomplete-multipart cleanup, retained data and no S3 event notifications.
- Encrypted processing queue, DLQ, bounded receive count, restricted source redrive,
  TLS-only policies, long polling and visibility/retention settings.
- Private Python 3.13 ARM64 Lambda infrastructure, bounded concurrency, partial-batch
  mapping, exact storage/queue/secret grants, DetectText-only OCR permission and
  documented ENI wildcard exception. Default handler is a disabled fail-closed shell.
- Private encrypted PostgreSQL 17 RDS, TLS parameter group, protected snapshot
  removal, bounded storage, backups, private client security groups and separate
  generated bootstrap/app/identity/worker/public Secrets Manager credentials.
- Six alarms, operations dashboard, scoped SNS publishing and USD 150 account-wide
  budget alerts at 50/80/100% (USD 75/120/150), following Shaheer Tariq's request on
  20 November 2026. Formal budget acceptance now belongs to Shaheer's separately
  recorded Phase 3 `production_aws` approval. No
  subscriptions or real notification sends.
- Required CI aggregate includes the infrastructure build/assertions/synth/audit job,
  without AWS credentials or OIDC configuration.
- [Runbook](../architecture/dev-aws-stack.md) covers future private database bootstrap,
  IAM limits, application handoffs, notification delivery, costs and retained-resource
  teardown. [Local instructions](../../infra/README.md) give reproducible commands.

All 71 CloudFormation resources have supported development tags where their
resource schema permits them. Default template SHA-256 after the final local synth:
`c1853a90942c172085d1c4e74e77bc51c872227c9627ea5e8a263a32c8135eaa`.
Generated templates/assets remain ignored in `infra/cdk.out/`; the hash identifies
the local artifact and grants no deployment/release approval.

## Local checks

Environment: Windows PowerShell, Node 24.14.1, npm 11.11.0, project-pinned uv 0.9.10,
locked Python 3.13.17 environment, PostgreSQL 17.12. Commands use the installed
locked virtualenv/project-local uv where tools are absent from PATH. Dependencies
were downloaded only from public registries; application lockfiles are unchanged.

| Check | Result / exit code |
|---|---|
| `cd infra && npm ci` (clean lockfile install; cached packages, no install scripts needed) | Passed, 0 |
| `cd infra && npm test` | 12 assertions passed, zero failures/skips, 0; includes strict TypeScript compilation |
| `cd infra && npm run synth` | Passed, 0; `cdk synth --no-lookups --quiet`, no AWS credentials in the process |
| `cd infra && npm audit --audit-level=high` (online metadata) | 0; two moderate reports for one bundled minimatch issue, zero high/critical |
| `cd infra && npm audit --audit-level=moderate` (online metadata) | 1; known unresolved upstream bundled dependency, detailed below |
| `python scripts/check_repo.py` | Passed, 0; task YAML and frozen v0.2 SHA-256 checks |
| `ruff format --check apps/api scripts db/migrations infra/test/fixtures` | Passed, 0; 74 files already formatted |
| `ruff check apps/api scripts db/migrations infra/test/fixtures` | Passed, 0 |
| `mypy --strict apps/api/src` | Passed, 0; 32 source files |
| `uv run --locked --project apps/api python scripts/db.py test` | Passed, 0; all six frozen SQL suites, migrations 0001–0009 and nine migration SQL suites, 768 Python tests and 72 contract subtests; zero failures/skips |
| `pip-audit --skip-editable` in the locked API environment | Passed, 0; no known vulnerabilities, project editable skipped |
| `cd apps/web && npm ci && npm run typecheck` | Passed, 0 |
| `cd apps/web && npm test` | 130 tests / 19 suites, zero failures/skips, 0 |
| `cd apps/web && npm run build` | Passed, 0; production build and route generation |
| `cd apps/web && npm audit --audit-level=moderate` (online metadata) | Passed, 0; zero vulnerabilities |
| `git diff --check` | Passed, 0 |

Assertion coverage includes private encryption/TLS and no notification/public
storage policy, aborted multipart cleanup, queue retry/retention/redrive, placeholder
safety, rejected activation/region inputs, real asset wiring with a synthetic fixture,
isolated database routes/SG ingress, generated-secret retention and separation,
upload/worker prefix grants, no IAM users/keys/face/collection actions, restricted
SNS service publishers, budget-policy creation ordering, deployment account/region
rules and exhaustive supported `env=dev` tags. CDK's template validation also checks
resource dependency cycles. The assertion fixture never processes a job.

The native full database harness runs against a separate workspace-owned loopback
PostgreSQL cluster on port 55439, creates only random `marathon_photo_test_*`
databases and generated LOGIN roles, and cleans them in its `finally` block. It
does not connect to the existing local PostgreSQL service or development database.
All six frozen suites, migrations 0001–0009, all nine migration SQL suites, 768
Python tests and 72 contract subtests passed in the full run. Pytest completed in
670.93 seconds with no skips and 37 warnings in existing categories: one Starlette
TestClient deprecation and 36 Alembic `path_separator` deprecations. The harness
removed its generated test databases and LOGINs; a catalog check found zero of
each remaining. The isolated cluster was then stopped and removed along with its
server log. Existing development databases/services were untouched.

Windows sandbox denied Node subprocess creation on the first attempt; local tests
and synth were rerun with approved subprocess permissions. Docker's engine was
unavailable; the installed PostgreSQL 17 binaries supplied the isolated test cluster.
Initial template matcher failures were corrected, and the RDS generated-secret
retention assertion exposed and fixed attachment-only retention. The final CDK run
passed all 12 cases. The CLI emits an informational notice about 84 unset feature
flags; no synth validation error remains. Hosted CI and gitleaks have not run here.

## Costs and remaining blockers

Estimated idle spend is **USD 56.08/month** at 730 hours, excluding tax/free tiers,
variable service usage and retained backups. A one-pass 2,000-photo example is
roughly **USD 60–65/month** with the documented size/runtime assumptions. The 50k
example totals about USD 125.10 before requests/network/retries and other variable
costs, leaving USD 24.90 under the requested USD 150 budget. No measured throughput
or approval for a 50k run is implied. Existing rates and assumptions are unchanged.
The [cost worksheet and primary AWS sources](../architecture/dev-aws-stack.md#cost-estimate-usd-us-east-1-730-hoursmonth)
state each rate and assumption. This task incurred no deployed AWS resource cost.

1. **Dependency review:** current `aws-cdk-lib` 2.277.0 bundles minimatch 10.2.6,
   affected by [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249).
   npm reports the dependency and CDK parent as two moderate findings for the same
   issue. See the [refreshed advisory assessment](../architecture/p3-002-dependency-advisory.md).
   A targeted override does not replace the bundled copy; the suggested
   older CDK introduced additional audit findings in the evaluated install. Keep
   the current pinned release, prohibit untrusted synth globs/assets, and obtain
   independent risk review or an upstream patched release. No exception approved.
2. **Application slices:** P3-003 migration/narrow worker grants/principal validation;
   P3-004 storage, namespace/CORS/branding integration; P3-005 packaged Linux ARM64
   handler and secret/TLS/RLS/lease/partial-batch behavior; P3-009 OCR adapter. No
   application implementation for those tasks was added. Worker remains disabled.
3. **Hosted database readiness:** RDS orderability, baseline/Alembic compatibility,
   four scoped LOGINs, effective roles, narrowed registration-column denial, TLS,
   tenant isolation, backup/restore and connectivity need approved hosted evidence.
   CloudFormation creates an empty DB and secrets; it does not perform bootstrap.
4. **Operations:** approved SNS destinations, delivery test, later redrive/replay
   handling, secret rotation and measured sizing/costs remain. Prefix IAM does not
   replace tenant/event authorization; IAM cannot distinguish multipart/presigned
   use from other `PutObject` writes. Both limits are documented explicitly.
5. **Release/deployment:** independent security review, independent full QA, hosted
   CI, exact-head human approval, and separately recorded owner `production_aws`
   approval for the development account/region remain outstanding. No implementing
   session can approve itself. Real dataset authorization/retention/deletion evidence
   is still required before benchmark use; biometrics and payments remain disabled.
   The later 20 November ownership decision transfers formal acceptance of the
   USD 150 budget and the owner-only deployment gate to Shaheer Tariq. Nabila
   confirmation is no longer required for Phase 3; the prior 19 November approval
   covered the original budget only. No bootstrap/deployment approval is supplied.

Phase 3 is in progress. Production infrastructure remains Phase 6. This local
implementation does not establish live application, operational or phase acceptance.

## Budget amendment verification (20 November 2026)

Shaheer Tariq requested increasing the development budget from USD 100/month to
USD 150/month. CDK now uses USD 150 with unchanged percentage alerts at 50%, 80%
and 100%, corresponding to USD 75, USD 120 and USD 150. The assertion test checks
both the percentage configuration and the dollar amounts calculated from the
synthesized budget. Cost assumptions and resource sizing are unchanged; the cost
worksheet's budget headroom and spend-response amounts have been updated.

| Follow-up check | Result / exit code |
|---|---|
| `cd infra && npm run build` | Passed, 0; TypeScript compilation |
| `cd infra && npm test` | All 12 CDK assertions passed, zero failures/skips, 0 |
| `cd infra && npm run synth` | Passed, 0; credential-free synthesis with lookups disabled |
| Before/after synthesized template comparison | Passed, 0; exactly one changed property: `BudgetLimit.Amount`, 100 to 150; all other settings and all 71 resources unchanged |
| `python scripts/check_repo.py` | Passed, 0; decision/task YAML and frozen baseline hashes |
| `git diff --check` | Passed, 0 |

The pre-amendment template SHA-256 was
`52b76e469642a09b00f520c84aa2728686a65605aee4a470eb57b20977054bec`;
the current hash is recorded above. Full API/database/web regressions and audits
reported earlier are evidence from the initial implementation; this budget-only
follow-up reran the targeted checks above. The existing CDK feature-flag notice and
moderate dependency advisory remain unchanged.

P3-001 #20, schema decision history, Phase 3 progress, P3-002 task evidence and the
infrastructure documentation record the requester/date and distinguish this
request from the original owner approval. This budget follow-up initially recorded
pending `nabilazahraa` confirmation. The subsequent Phase 3 ownership decision
(below) supersedes that assignment: Shaheer now owns formal budget acceptance and
the owner-only `production_aws` gate. No deployment or release approval is inferred.
No deployment, commit, push or merge was performed.

## Phase 3 ownership follow-up (20 November 2026)

The active conversation assigns Phase 3 implementation, API/schema decisions,
review coordination and final human approvals to Shaheer Tariq; Nabila will not
participate in Phase 3. AGENTS.md, all 23 Phase 3 task owners, engineering and
architecture guidance, schema decision history and current budget/deployment
references are updated. Historical approvals retain their original attribution.
See the [governance record](phase-3-governance.md) for the examined rules and
authority: no outgoing-owner consent requirement was found; no consent from
Nabila is claimed.

Independent security review, independent full QA, hosted CI, exact-head human
approval and all seven owner/reviewer gates remain. Shaheer coordinates the
independent work and makes the final human decision; review of implementation he
performs cannot satisfy its independent security/QA gates. No approval outcome is
recorded in this follow-up. The existing moderate dependency finding and all
application/hosted integration blockers remain.

The user reports working CLI authentication using `marathon-dev`, `us-east-1`, no
`CDKToolkit` and no deployed infrastructure. Those facts are user-reported, not
verified by AWS calls here. The supplied account ID stays outside tracked files.
Neither credentials/profile contents nor AWS state were read in this turn.

Repository and governance-preservation checks passed with exit code 0:

| Governance follow-up check | Result |
|---|---|
| `python scripts/check_repo.py` using the locked API virtualenv | Passed; repository conventions, task YAML and frozen v0.2 hashes |
| Structured before/after comparison of all 23 P3 task records | All owners now Shaheer; risk, dependencies, approval/release gates, acceptance, allowed paths, status and verification commands unchanged |
| SHA-256 preservation checks | CDK stack/test source, package/lockfile and synthesized template unchanged; template remains `e10b0d0c1bdde483ebfbd550ac23b2c32839016f8d7a078ec57e962318334cd0` |
| Existing synthesized budget/notification assertions | USD 150; actual-cost percentage alerts 50/80/100% = USD 75/120/150; 71 resources retained |
| `git diff --check` | Passed |

These are targeted governance and preservation checks. The previously passing
TypeScript build, 12 CDK tests/synth and broader application regressions remain
historical evidence; application/database suites were not rerun for documentation
and owner-field changes. No independent review or hosted CI result is claimed.

No TypeScript/IAM/network/database code, dependency lockfile, runtime setting or
CI gate was changed in this governance-only follow-up. The USD 150 budget and
USD 75/120/150 percentage alerts are preserved. No bootstrap, deployment, commit,
push or merge was authorized or performed in that governance-only turn.

## GitHub review preparation (20 November 2026)

The later explicit request authorizes commits on `task/P3-002-dev-aws-stack`, push
and a **draft** PR; merge and all AWS bootstrap/deployment remain prohibited. The
user selected `nabilazahraa/marathon-photo-saas:main` for a P3-002-only diff. That
base matches `7834389266903f1895e2646480b0dad6e0edaf62`; the separate Shaheer
repository's `main` is 58 commits behind, so no main branch is synchronized or
rewritten. Push permission to the selected repository was verified.

The review is organized into an ownership/governance commit and an infrastructure,
CI, budget and operational-evidence commit. The final commit SHA, PR URL and hosted
CI state are authoritative in the GitHub PR metadata, not an inferred approval in
this report. Independent security review, full QA and exact-head human approval
remain uncompleted; Shaheer must record `production_aws` separately before cloud
changes. A draft PR and passing local checks do not fulfil those gates.

Pre-publication inspection found that the custom worker role lacked logging grants
despite its pre-created log group. It now grants only `logs:CreateLogStream` and
`logs:PutLogEvents` for that group. A new assertion proves the action and resource
scope. The default worker remains disabled. A before/after template comparison
confirmed this log-write grant is the only change from the previously verified
USD 150 template: all 71 resources, budget alerts, networking, database, storage,
queue, monitoring configuration and other IAM grants are unchanged. The current
template hash above supersedes the historical budget/governance hashes.

| Final local review-preparation check | Result / exit code |
|---|---|
| Locked API `uv sync --locked --project apps/api` | Passed, 0 |
| Clean locked infra install, `npm run build`, `npm test`, `npm run synth` | Passed, 0; **13** assertions, no skips; strict TypeScript and credential-free synth |
| Repository checker, Ruff format/lint and strict mypy | Passed, 0; frozen baseline intact, 74 formatted Python files, 32 typed source files |
| Full isolated PostgreSQL harness | Passed, 0; six frozen SQL suites, migrations 0001-0009, nine migration SQL suites, **768 tests + 72 subtests**, no skips; 655.95 seconds, 37 existing-category warnings |
| Database cleanup | Zero generated test databases/LOGINs remained; isolated review cluster and server log stopped/removed |
| Dashboard typecheck, tests and build | Passed, 0; **130 tests / 19 suites**, no skips |
| Online API and dashboard audits | Passed, 0; no known vulnerabilities (API editable project skipped) |
| Online infra audit | Two moderate entries for the same unresolved bundled minimatch issue; high threshold 0, moderate threshold 1; zero high/critical findings |
| Task/governance preservation | All 23 owners correct; risk, dependencies, acceptance, allowed paths, verification commands and approval/release-gate arrays preserved |
| Candidate files / secret scan | 44 reviewed text files; no environment, credential, binary, database, cache or generated-output paths; Gitleaks 8.30.1 reports no leaks |
| Whitespace and staged-content checks | `git diff --check` and exact-index secret/artifact checks required before each commit |

Gitleaks was downloaded from its official v8.30.1 release and the archive SHA-256
was verified before use. The scanner, public-registry caches, temporary snapshots,
local API helper and all installed dependencies stay under ignored tooling paths;
none are commit candidates. The synthetic Python asset is intentional assertion
input, not an application worker. Credentials, environment files, real data and
generated secrets are absent from the commit candidate set. No new secret-scan
suppression or dependency override was added.

The [advisory status record](../architecture/p3-002-dependency-advisory.md) preserves
the moderate finding and exposure-assessment limits; no fix, independent review
or risk acceptance is claimed. Hosted CI must be checked for the published head
and recorded in the PR; previous local evidence is not hosted CI evidence.

## Security remediation follow-up (20 November 2026)

The original independent review of published head `1e72a7ac` returned **FAIL**
(two High, three Medium, no Critical). The current uncommitted changes, exact
19-file inventory, 21-test/build/synth results, template hashes, dependency probes,
secret/artifact checks and manual blockers are recorded in
[P3-002 security remediation](p3-002-security-remediation.md). This current record
supersedes earlier resource/test counts for the local worktree only; all earlier
sections remain historical evidence. No AWS call, commit, push, merge, setting
change, bootstrap or deployment occurred. Independent finding disposition/full QA,
new-head hosted CI, exact-head human approval and `production_aws` remain pending.

The subsequent 20 November publication request authorizes committing/pushing that
remediation and monitoring draft PR #13. The original 19-file inventory plus the
requested [deployment checklist](p3-002-deployment-readiness.md) are 20 publication
files. Repeated build/21 tests/credential-free synth, offline render, semantic
comparison and lint preserve the same template hashes. CI must be observed for
the new published head; independent approval and all cloud changes remain separate.
