# P3-002 independent security findings follow-up

22 November 2026. Authorized local implementation and verification only.
**Independent approval and AWS deployment readiness are not established.**

## Workspace and authority

The required preflight commands returned:

```text
git rev-parse --show-toplevel
E:/marathon/marathon_photo_app_p3_002_security
git branch --show-current
task/P3-002-security-followup
git rev-parse HEAD
69c87d4915fe982f0b38d128e4a021baee37dd75
git status --short
(empty: initially completely clean)
```

The supplied follow-up brief authorizes local N1/F5 implementation and full
local verification, and prohibits staging, commits, publication, remote settings
and live AWS access. Project instructions, P3-002's complete task record,
P3-001 approved decisions, the security/advisory/bootstrap/protection documents,
current architecture and development stack runbook were read. P3-002's formal
dependency remains **P3-001**. No task YAML, governance approval or owner decision
was changed. The unchanged task YAML's older F5 evidence is historical and is
superseded for local dependency status by this report.

## Findings addressed and permission model

**N1:** the original `WorkerMappings` grant put create/get/update/delete under
an event-source-mapping ARN. Creation does not support that resource model, so
the grant could not authorize creation. The old lifecycle grant also lacked a
function restriction across its generated mapping UUIDs.

The implementation replaces that one statement in `ExecutionPermissions1`:

| Statement | Actions | Resource | Required conditions |
|---|---|---|---|
| `CreateWorkerMapping` | `lambda:CreateEventSourceMapping` only | `*` | `StringEquals` RequestedRegion `us-east-1`; `ArnEquals` FunctionArn to the exact worker |
| `WorkerMappingLifecycle` | `lambda:GetEventSourceMapping`, `lambda:UpdateEventSourceMapping`, `lambda:DeleteEventSourceMapping` only | `arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:event-source-mapping:*` | The same exact region and function conditions |

The condition keys are exactly `aws:RequestedRegion` and `lambda:FunctionArn`.
The required function value is:

```text
arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:function:marathon-photo-dev-worker
```

There is no function wildcard, alias/version suffix, `IfExists`, additional
action or trusted principal. Account/region pseudo-parameters resolve in the
approved development foundation stack, whose existing account/region rules are
unchanged. Missing FunctionArn fails the required condition. The wildcard UUID
supports service-generated mapping IDs while FunctionArn narrows their use.

Authority checked on 22 November:

- [AWS Lambda service authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_lambda.html): create has no resource type; get/update/delete use `eventSourceMapping`; all four list `lambda:FunctionArn`.
- [AWS Lambda function permissions guide](https://docs.aws.amazon.com/lambda/latest/dg/permissions-user-function.html): shows function conditions on mapping operations. Its general read-only example is broader than the action table; the action table supplies the specific lifecycle scope used here.

These source-based assertions do not simulate AWS's authorization engine or
prove CloudFormation provider behavior. Authorized live policy validation is
still required. All boundaries, three execution-policy attachments, deployment
and execution trust, and both service-conditioned PassRole hops remain intact.

**F5:** `aws-cdk-lib` is pinned from **2.277.0 to 2.278.0**. The verified
[published registry manifest](https://registry.npmjs.org/aws-cdk-lib/2.278.0)
declares bundled `minimatch: ^11.0.9`. The actual
clean installed copy is **11.0.9** at
`infra/node_modules/aws-cdk-lib/node_modules/minimatch/package.json`.
`npm ls aws-cdk-lib minimatch --all` returns the single path
`marathon-photo-dev-infra -> aws-cdk-lib@2.278.0 -> minimatch@11.0.9`, exit 0.
The [GitHub-reviewed advisory](https://github.com/advisories/GHSA-g3hv-75wg-m249)
identifies `>=7.0.0 <11.0.1` as affected and 11.0.1 as patched.

The online baseline audit returned **two moderate package entries for that one
advisory**, zero high/critical, moderate-threshold exit **1**. Fresh online JSON
and moderate-threshold audits after the update return **zero findings at all
severities**, exit **0**. No dependency override, node_modules edit, downgrade,
audit fix, suppression, threshold change or accepted vulnerability was used.

The candidate's registry integrity matches the lockfile:

```text
sha512-E5OfaAeWGpZk9TWUodhsNLLCPzM8ObydK5BewEgfOGwYt6UA+8po/+SyLLuFr4DoSjw17vMZg9eCNP6nlymNJg==
```

Only the following package records change, plus the root CDK pin:

| Package | Before | After | Reason |
|---|---|---|---|
| aws-cdk-lib | 2.277.0 | 2.278.0 | Requested verified candidate |
| @aws-cdk/asset-awscli-v1 | 2.2.292 | 2.2.297 | Exact dependency required by new CDK |
| bundled @aws/cloudformation-validate | 1.14.0 | 1.17.1 | New CDK tarball, declared `~1.17.0` |
| bundled graceful-fs | 4.2.11 | 4.2.12 | New CDK tarball |
| bundled minimatch | 10.2.6 | 11.0.9 | Patched new CDK bundle |
| bundled @isaacs/nonrecursive-glob-match | absent | 1.1.0 | New minimatch dependency |

All other lock records and direct pins remain unchanged, including constructs
10.8.1, @types/node 22.20.5, CLI 2.1149.0, TypeScript 5.9.3 and YAML 2.9.1.
Node 24.14.1 satisfies minimatch's `20 || >=22` requirement and the project's
Node >=22.18 requirement. No dependency conflict was reported.

## Complete changed-file inventory

| Path | Change |
|---|---|
| `infra/lib/bootstrap-plan.ts` | Split and restrict mapping grants |
| `infra/test/bootstrap-plan.test.ts` | Two mapping regressions; exact deployment/execution trust and both PassRole assertions |
| `infra/package.json` | Pin CDK 2.278.0 only |
| `infra/package-lock.json` | Standard npm-generated corresponding dependency records |
| `infra/README.md` | Current dependency/audit result and remaining gates |
| `README.md` | Replace stale current advisory claim with local remediation status |
| `docs/architecture/p3-002-bootstrap-security.md` | Document AWS-supported N1 scope and validation limits |
| `docs/architecture/p3-002-dependency-advisory.md` | Current fix/audit evidence; preserve prior investigation as history |
| `docs/exec-plans/p3-002-security-remediation.md` | Dated follow-up; preserve prior remediation/publication history |
| `docs/exec-plans/p3-002-security-followup-2026-11-22.md` | This implementation and verification report |

All ten files are within P3-002's allowed paths. No application, worker, web,
schema, migration, frozen suite, task YAML, workflow, credential or secret file
was modified. Generated templates, test logs, scan snapshots, dependency caches
and local test tooling remain ignored under `infra/.tools/`, `infra/.npm-cache/`,
`infra/dist/`, `infra/cdk.out/` and existing dependency/build ignore rules.

## Exact infrastructure compatibility results

The unmodified source was built, tested and synthesized before edits. Baseline
application/foundation/bootstrap hashes reproduced the previously recorded
committed hashes. Comparisons parse entire templates, including parameters,
rules, outputs, dependencies, retention and metadata; no fields are excluded.

| Template | Resources before/after | Difference |
|---|---|---|
| Application `MarathonPhotoDev` | 72 / 72 | Entire JSON object and file hash identical |
| Restricted bootstrap | 8 / 8 | Entire JSON object and file hash identical; version contract 34 |
| Security foundation | 8 / 8 | Only `/Resources/ExecutionPermissions1/Properties/PolicyDocument/Statement` |

Foundation resource additions/removals: **zero**. Within that one statement
array, only old `WorkerMappings` is removed and `CreateWorkerMapping` plus
`WorkerMappingLifecycle` are inserted in its place. Every other statement and
all other resource properties are identical. This was checked separately by
filtering those three Sids and comparing the remaining arrays exactly.
The retained compiled pre-edit bootstrap renderer also produces the identical
baseline plans with the new dependencies, isolating the dependency-only effect
from the N1 source change. No bootstrap contract change occurred.

CDK's informational unset-feature-flags count changes from 84 to 85 with the
library release. No new flag is enabled and the application template remains
byte-identical. The CLI's `AI agent detected` stderr notice is rendered by
PowerShell as a NativeCommandError record, but synthesis itself exits 0; neither
notice is a synthesis validation failure.

This preserves USD 150, USD 75/120/150 alerts and the required approved private
notification parameters/subscription; all S3/SQS transport-policy retention and
TLS settings; storage, alarms, networking, RDS and secrets; runtime permissions;
zero worker concurrency and disabled event mapping. No cleanup scheduler is
introduced or enabled.

| Artifact | Final SHA-256 |
|---|---|
| Application | `9ee7d1ebc39373f8724be6c32ac64a5aadb41df0e54694dfdc500c4f63943d11` |
| Restricted bootstrap | `a71c525a8331799f4486fe0ceb57ca2cc3bccfba9c3fb79818132b2c6a903814` |
| Foundation (before) | `b560ac867eda0acf9b369e82ae8e0d8834569582b723697b8bf09f372fa307f5` |
| Foundation (after) | `1ee734ce82ba121a0f29d325d9acaf71b6430521604f5283a2af9aa977812e97` |
| Infra lockfile | `617295d60023db27615bd81c7d7e0fcf20d9be0064dfa4e1bd15a96a0ce02fab` |

Conservative compact policy character counts after substituting account,
partition and region, retaining Fn::Sub JSON overhead, are:
ExecutionPermissions1 **4366**, ExecutionPermissions2 **3945**,
ExecutionPermissions3 **2006**, ExecutionBoundary **5923**, DeploymentBoundary
**1662**, FilePublishingBoundary **493**, RuntimeBoundary **2392**, DisabledBoundary
**103**. All eight are below the 6,144-character managed-policy limit. Existing
policy splitting and the three execution policy attachments are unchanged.

## Verification commands and results

Environment: Windows PowerShell, Python 3.13.17, uv 0.9.10, PostgreSQL 17.12,
Node 24.14.1, npm 11.11.0. Commands below use `npm` with
`--offline=false --cache .npm-cache --registry=https://registry.npmjs.org
--fetch-retries=0 --fetch-timeout=15000` for online infrastructure operations.
Web commands use `../../infra/.npm-cache`. Existing public registry caches and
tools are local verification aids, not additional project dependencies.

| Command/check | Result |
|---|---|
| Baseline `npm ci`, `npm test`, `npm run synth`, `npm run bootstrap:plan` | Passed; **21** tests, no failures/skips; hashes matched committed evidence |
| `npm view aws-cdk-lib@2.278.0 version dependencies bundleDependencies engines dist.integrity --json` | Published candidate metadata verified |
| `npm install --save-exact aws-cdk-lib@2.278.0` | Passed; only necessary package records changed |
| Post-update `npm ci` | Completely clean locked install passed; lockfile reproducible |
| `npm run build` | Strict TypeScript passed |
| `npm test` | **23 passed**, zero failures/skips: eight bootstrap and 15 stack tests |
| `npm run synth` | Passed; no lookups, credentials unavailable, no AWS call |
| `npm run bootstrap:plan` | Passed offline, foundation/bootstrap eight resources each, version 34 |
| `npm ls aws-cdk-lib minimatch --all` and installed package.json read | CDK 2.278.0 -> minimatch 11.0.9; no conflicting/vulnerable minimatch path |
| `npm audit --audit-level=moderate --json` and final plain audit | Zero vulnerabilities, exit 0; baseline exit 1 with two moderate entries |
| Local semantic template comparison | Exact results above; no unexpected additions, removals or property changes |
| cfn-lint 1.60.1, `--non-zero-exit-code error -t` all three templates | Exit 0; no errors, one existing W3005 redundant WorkerRole dependency warning |
| `node .tools/security-followup/mutation-check.cjs` | Nine injected defects each failed an assertion, as expected |
| `uv sync --locked --project apps/api --python <installed Python 3.13>` | Passed, 81 locked packages; no Python lockfile change |
| `python scripts/check_repo.py` using the API interpreter | Passed repository conventions, task YAML and frozen baseline hashes |
| `ruff format --check apps/api scripts db/migrations infra/test/fixtures` | Passed; 74 files already formatted |
| `ruff check apps/api scripts db/migrations infra/test/fixtures` | Passed |
| `mypy --strict apps/api/src` | Passed; 32 source files |
| `uv run --locked --project apps/api python scripts/db.py test` | Passed six frozen SQL suites, upgrades 0001-0009, nine migration SQL suites, **768 tests + 72 subtests**; no failures/skips; 713.15 seconds |
| Web `npm ci`, `npm run typecheck`, `npm test`, `npm run build` | All passed; **130 tests in 19 suites**, zero failures/skips; telemetry disabled |
| Web `npm audit --audit-level=moderate` | Zero vulnerabilities, exit 0 |
| API `pip-audit --skip-editable --progress-spinner=off` | No known vulnerabilities; editable local project excluded as requested |
| Gitleaks 8.30.1 `dir <exact ten-file snapshot> --redact --no-banner` | No leaks, exit 0; no suppression added |
| `git diff --exit-code HEAD -- AGENTS.md tasks/ docs/database/ db/ apps/ .github/` | Exit 0; all protected/out-of-scope tracked content unchanged |
| `git diff --check` / `git diff --cached --exit-code` | Exit 0; whitespace clean and index unchanged |
| Local documentation link check | All relative links in changed documents resolve |

The mutation harness changes only in-memory generated objects inside isolated
test processes. It rejects incorrect creation resource scope, missing function
condition, wildcard lifecycle resource, unrelated function, extra mapping action,
broadened deployment trust, extra execution trust, and both broadened PassRole
resources. No source, installed dependency or actual IAM identity is mutated.
Exact object assertions also detect altered conditions, service principals,
account/region scoping and function wildcards. This is regression sensitivity
evidence, not an AWS IAM simulator or an independent security review.

The full database test uses a newly initialized workspace-only cluster listening
at **127.0.0.1:55447**, with local disposable test administrator authentication,
and only the repository's `scripts/db.py test` lifecycle. It creates random
`marathon_photo_test_*` databases and generated LOGINs. The existing development
database and PostgreSQL service are not used. No `.env` was created or changed.
SQL statement/error logging is suppressed; credentials are not printed.

Pytest reports **37 warnings**: one existing-category Starlette/httpx TestClient
deprecation and 36 Alembic path_separator deprecations (five in migration 0007,
24 in 0008 and seven in 0009). No required test was skipped. The post-harness
catalog check found **zero generated test databases, zero generated test LOGINs
and no development database** in this cluster. The cluster was stopped, and its
verified workspace-only data directory and server log were removed. Existing
database services/data were untouched. Repository/frozen-baseline and protected
path checks were repeated successfully after verification.

## Failed attempts and corrections

- Initial npm calls inherited offline mode and failed `ENOTCACHED`; explicit
  online attempts in the restricted sandbox failed through the blocked network
  proxy. Authorized elevated public-registry calls succeeded. API dependency
  downloads had the same sandbox restriction and succeeded on the authorized retry.
- Baseline Node tests failed sandbox child-process spawn with `EPERM`; rerunning
  with local process execution access passed. PostgreSQL's restricted-token startup
  failed in the sandbox and succeeded with the same local execution access.
  Initdb printed Windows restricted-token diagnostics but completed successfully.
- Two inline Node inspection commands lost quote characters under PowerShell;
  stdin here-strings corrected the inspections. Relative inspection paths were
  corrected to match their working directory; no project source was affected.
- The initial ignored tools directory included a redundant `infra` segment; all
  actual evidence uses `infra/.tools/security-followup/`. The unused empty
  directories were verified and removed without recursive deletion.
- One multi-file documentation patch failed its context check atomically; the
  corrected patch applied. No partially applied change was retained.
- Reusing the pre-existing cfn-lint package through Python 3.13 exposed a Python
  extension mismatch; direct `python -m cfnlint` is also not its entry point.
  Its existing Python 3.10-compatible `bin/cfn-lint.exe` launcher with an explicit
  read-only PYTHONPATH succeeded. No project dependency was changed to run lint.

## Remaining findings, approvals and AWS prerequisites

N1 and F5 have local corrections and verification. They do not close the original
independent FAIL review. No known dependency vulnerability remains in the fresh
infra/API/web audits, which is limited to their advisory databases at this date.

- **F1 High remains open:** an authorized GitHub administrator must enforce and
  independently verify the exact main-branch controls in
  [the protection requirements](../architecture/p3-002-github-protection.md).
  Remote protection was not re-queried or changed in this follow-up.
- **F2 High:** independent review of the restricted authority, the N1 amendment,
  operator identities/effective policies and future authorized AWS policy/provider
  validation remain outstanding. All previous restrictions are preserved.
- **F3/F4 Medium:** retention and parameterized alert corrections remain intact;
  independent review and separately authorized retained-resource, notification
  confirmation and live delivery evidence are still required.
- **F5 Medium:** verified dependency correction awaits independent disposition
  against the eventual reviewed code head. No risk exception is claimed.
- Shaheer coordinates separate independent security review and full QA. This
  implementing session's tests are not independent QA or approval. New-head hosted
  CI and exact-head human approval remain required; no hosted CI was triggered.
- Separate `production_aws` decisions must authorize foundation, restricted
  bootstrap and application deployment, with privately verified development
  account/operator, us-east-1, IAM/template scope, formal USD 150 budget acceptance,
  approved alert destination and outbound confirmation/delivery authorization.
  Independent initial billing-alert coverage, retained-resource custody, RDS
  service-linked role/orderability, effective IAM/network/TLS, LOGIN/RLS bootstrap,
  migration and restore evidence remain prerequisites or authorized live checks.
- P3-003/P3-004/P3-005/P3-009 integration and artifact/activation gates remain;
  real-data, biometric and retention/deletion gates are unchanged. No worker or
  P3-010 cleanup scheduler was enabled.

No GitHub repository API/UI operation, PR modification, setting change, AWS service API call,
bootstrap, deployment, resource creation in AWS, notification, real participant
data, production database access or live payment occurred. The original P3-002
branch and Draft PR #13 were not modified. No other task branch was changed.

## Final local state

Final HEAD remains **69c87d4915fe982f0b38d128e4a021baee37dd75**, on
**task/P3-002-security-followup**. The index is unchanged. Final short status:

```text
 M README.md
 M docs/architecture/p3-002-bootstrap-security.md
 M docs/architecture/p3-002-dependency-advisory.md
 M docs/exec-plans/p3-002-security-remediation.md
 M infra/README.md
 M infra/lib/bootstrap-plan.ts
 M infra/package-lock.json
 M infra/package.json
 M infra/test/bootstrap-plan.test.ts
?? docs/exec-plans/p3-002-security-followup-2026-11-22.md
```

All changes are **unstaged and uncommitted**. Local implementation stops here
for Shaheer's review; this report authorizes no publication or deployment.
