# Development AWS infrastructure (P3-002)

Local implementation only. Nothing has been deployed. This stack implements P3-001
#12, #18–#21, #23, #24 and #27 under `infra/`. Production remains Phase 6.
The [runbook](../docs/architecture/dev-aws-stack.md) covers design, bootstrap,
integration, costs, approval gates and teardown.

Security remediation is local and unapproved. The original independent review
verdict remains **FAIL**. Read the [finding disposition](../docs/exec-plans/p3-002-security-remediation.md),
[required GitHub protections](../docs/architecture/p3-002-github-protection.md) and
[restricted bootstrap design](../docs/architecture/p3-002-bootstrap-security.md).
No repository setting or AWS resource is changed by these files.

The 23 November 2026 readiness correction sets PostgreSQL 17.11 with the
`postgres17` parameter-group family and removes the USD 150 `MonthlyBudget`,
its SNS publisher grant and budget permissions from the restricted execution
policies/boundary. All seven operational CloudWatch alarms and retained SNS
alerts remain. Billing alerts must be verified separately before deployment;
no existing AWS resource is changed by this local patch. Current Phase 3
owner-only gates and final human approval belong to nabilazahraa. This local
configuration authorizes no bootstrap or deployment. Independent security review/QA, hosted CI and exact-head approval
remain required; see [Phase 3 governance](../docs/exec-plans/phase-3-governance.md).

Requires Node.js >=22.18 and npm. All direct dependencies are pinned and the npm
lockfile is committed with the source. The CDK CLI runs compiled TypeScript.

```bash
cd infra
npm ci
npm test
npm run synth
npm run bootstrap:plan # Offline JSON plan generation only; NOT AWS bootstrap
# Equivalent explicit CLI command after npm test builds the app:
npx cdk synth --no-lookups --quiet
npm audit --audit-level=moderate --offline=false
```

These commands need no AWS credentials, AWS account ID, Docker, database or CDK
bootstrap stack. They do not deploy resources. `cdk.out/`, `dist/`, caches and local
context are ignored. Do not commit synthesized outputs or local account settings.
CI runs the same tests and synth without configuring AWS credentials and includes
the infrastructure job in the required `checks` aggregate.

Initial deployment requires an owner-approved monitored destination supplied
privately as required `ApprovedAlertEmail` (NoEcho) and an
`AlertDestinationApproval` reference, without defaults. Do not put an address in
source, context or command arguments. SNS confirmation and separately authorized
delivery checks are still required; deploying while `PendingConfirmation` does
not establish working alerts. An independently verified billing notification path
must cover the initial confirmation window. SNS topic/policy/subscription and
bucket/queue TLS policies are retained on deletion and replacement. Runtime roles
require the separately managed `/marathon-photo/dev/RuntimeBoundary`; the offline
bootstrap design defines it. No account/operator/destination is invented locally.

The 22 November 2026 follow-up pins CDK **2.278.0**, with installed bundled
minimatch **11.0.9**, addressing the former moderate
[GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249) locally.
A fresh `npm audit --audit-level=moderate` after clean locked installation reports
zero vulnerabilities. Existing CI thresholds are unchanged. The
[advisory status record](../docs/architecture/p3-002-dependency-advisory.md) and
[follow-up report](../docs/exec-plans/p3-002-security-followup-2026-11-22.md)
contain dependency, IAM and compatibility evidence. Independent finding
disposition and all release/deployment gates remain outstanding. Keep synth
inputs and worker assets trusted and reviewed.

**P6-001 live configuration (default since the combined release, 9 December 2026).**
A default synth of `bin/dev.ts` (Processing) and `bin/hosted.ts` (Application and
HostedRuntime, stage1, complete) produces the templates deployed by the P6-001 combined
release, `infra/operations/p6-001/release/*.release.template.json`, except CDK resource
metadata; `test/p6-001-release.test.ts` holds them to it. That includes the worker
activation (no concurrency caps, queue link on with at most 8 at once, cleanup schedule
on), worker code from the `WorkerPackageKey` parameter, the NoEcho `SenderAddress` and
`SandboxRecipientAddress` parameters, the Phase 4 activation switch and `PaymentTestMode`.
Any change to these stacks must update both the CDK and, through a reviewed release, the
templates. SecurityFoundation is not a CDK stack: its template is the source.

**P5-007 download role (11 December 2026; Application superseded by P4-007 branding and
HostedRuntime by P6-002 part 2, see
[the operations runbook](../docs/runbooks/operations.md)).** The default synth of Application and
HostedRuntime now produces the P5-007 release templates,
`infra/operations/p5-007/release/*.release.template.json` (the P6-001 templates plus the
API role's permission to assume `MarathonPhotoDev-Download` and the API task's
`MARATHON_DOWNLOAD_ROLE_ARN`); Processing stays on the P6-001 template. The download role
itself is in the SecurityFoundation P5-007 template. Until P5-007 is deployed, main is
ahead of the live Application, HostedRuntime and SecurityFoundation stacks. See
[the P5-007 runbook](../docs/runbooks/p5-007-download-role.md).

**P4-007 branding objects (12 December 2026).** The default synth of Application now
produces `infra/operations/p4-007-branding/release/Application.release.template.json`: the
P6-002 template plus `BrandingObjects`, the API role's `s3:GetObject` and `s3:PutObject` on
`branding/*` in the originals bucket (event logos and covers). The SecurityFoundation
template in the same release is the P4-012 one (P6-002 plus `PersonLabels`) plus the
matching `BrandingObjects` allowance on RuntimeBoundary, so it supersedes the P4-012
SecurityFoundation template and deploying it applies both; HostedRuntime is unchanged.
Generate and check them with `branding_templates.py [--check]`. Until this release is
deployed (SecurityFoundation first, then Application, each on its own production_aws
decision) main is ahead of the live Application and SecurityFoundation stacks, and branding
uploads on the hosted stack answer 503. The P6-002 pipeline manifest
(`operations/p6-002/release/release.json`) must move to these templates with that
deployment, or the pipeline refuses the next API deploy. RuntimeBoundary is now 5,950 of
IAM's 6,144 managed-policy characters before the NoEcho addresses (`SenderAddress` appears
4 times, `SandboxRecipientAddress` twice): 194 characters are left for them, and the
generator reserves a 30-character sender and a 35-character recipient. Check a new sender
or recipient against that before deploying, and expect the next boundary statement to need
room made first.

The historical definitions below remain for their contract tests: context
`p6001LiveRelease=false` gives the **disabled infrastructure shell**, which raises the
generic `WORKER_NOT_INSTALLED` error if explicitly invoked, has reserved concurrency zero
and a disabled event source mapping. The fixture under `test/fixtures/worker` is synthetic
test code, not the P3-005 application.

Warning: a synth with `workerAsset` or `p6001LiveRelease=false` gives the disabled or
asset-built historical Processing (and the historical Application from `bin/dev.ts`);
deploying either would undo the P6-001 release. `enableWorker=true` is rejected
(MS-05). The historical handoff example below is kept for reference only:

```bash
npm run build
npx cdk synth --no-lookups --quiet \
  -c workerAsset=/absolute/path/to/reviewed/python-lambda-package \
  -c enableWorker=true \
  -c bootstrapEvidence=reference-to-reviewed-dev-database-bootstrap
```

The package must contain `index.py` exposing `handler`, Python 3.13 Linux ARM64
dependencies, and the P3-005 partial-batch implementation. This task does not build
or implement it. An evidence string is a configuration guard, not an approval or
proof of database readiness. Account, region, deployment and dataset gates still
apply. Do not run `cdk bootstrap`, `deploy`, `destroy` or any live integration check
as part of local verification.
