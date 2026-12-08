# Phase 4 bootstrap permission and dormant continuation, R4

Preparation only: no AWS mutation, live deployment retry, application build or
journal recovery was executed for this amendment. PR111 merged at
`bdb077b`; approved head `ed1010d4aa72cf3292acf42f401297f0729c9b2c`, manifest
`d51f5c569adf8f4a1957a7b184e90e29f8b0e8b2bf72e717168f5d22d300849b`.

## Confirmed blocker and minimum change

Owner-supplied CloudTrail establishes the root cause: DeploymentOperator lacked
ssm:GetParameters on the CDK bootstrap version parameter during HostedSecurity
CreateChangeSet. It is not necessary to repeat that investigation. R4 adds exactly
one Allow statement to the existing temporary P6Phase4Release inline policy:

```json
{"Sid":"ExactBootstrapVersionRead","Effect":"Allow","Action":"ssm:GetParameters","Resource":"arn:aws:ssm:us-east-1:089296488629:parameter/cdk-bootstrap/hnb659fds/version","Condition":{"StringEquals":{"aws:RequestedRegion":"us-east-1"}}}
```

No wildcard SSM grant, new role/policy/attachment, permissions-boundary change or
service-role reassignment. The amendment verifier requires this sole policy delta.
The temporary policy keeps its existing cleanup lifecycle; it has no expiry.

Targeted static inspection of remaining candidate templates, operator grants and
saved execution-role baselines found no other confirmed permission gap. The CDK
bootstrap parameter also appears in the other CDK candidates. Existing recorded
roles cover their reviewed IAM, ECS, Gen3 and secret changes. The full saved SES
execution-role policy is unavailable in the baseline, limiting that static check;
no speculative grant is added. Live provider/service restrictions can still stop
execution. Existing sanitized diagnostics and refreshing credentials are preserved.

## Authenticated recovery and retained progress

The local observed R3 source journal SHA-256 is
`bb35a484e24a30d9a9a520f5d58abf4fb50fe90d3012bf2fb3a7567efcc15afb`.
It records completed=[prerequisites,publish-api], attempting=dormant,
dormantApplied=[SecurityFoundation,Application], publicationAttempts=2, no consumed
private tasks or OTP challenge. The owner reports both applied stacks UPDATE_COMPLETE
and all other dormant stacks unreached. No live reinspection was needed during
preparation; mandatory checks run in the approved recovery before continuation.

R4 recovery pins that exact source, authenticates its HMAC and all three earlier
journals/approval histories, verifies the old merged package, and rejects changed
source bytes or concurrent changes to any of the four originals. It verifies:

- Exact installed prerequisites, original policies/trust/attachments, applied
  RuntimeBoundary version/document and DemoApi inline document.
- SecurityFoundation and Application candidate templates, UPDATE_COMPLETE,
  recorded execution-role binding and sender parameters (NoEcho remains masked).
- Remaining stack baselines, old running API/frontend, disabled SES and pipeline.
- Original local sealed artifact integrity, immutable ECR tag/manifest/digest,
  and all completed blobs with exact sizes/digests. There is no publication write.

It exclusively creates phase4-execution-state-r4.json and embeds the complete R3
signed source. Successful prerequisites/publication, the first two applied stacks,
provider receipts, approval history and all budgets are retained; only the pending
dormant attempt marker is cleared. All four originals remain untouched. A new
manifest-derived HMAC binds the R4 journal; old approvals cannot authorize it.

A separate approved --apply-permission command validates Access Analyzer results
and exact existing IAM/aggregate policy size, writes only the reviewed operator
inline document, then reads it back. Its signed attempted flag precedes the write.
If acknowledgement is ambiguous, repeating this command performs readback only;
it never resubmits the IAM write. An unchanged/mismatching policy stops. No other
prerequisite mutation is repeated. Existing rollback installation accepts only the
exact old or new reviewed policy, so rollback remains possible after interruption.

Dormant requires the signed permission receipt and fresh exact policy readback. It
then re-verifies both completed stacks before skipping them and starts at
HostedSecurity, followed by Ses, HostedRuntime and HostedWebSessions. It never
repeats the successful stack updates or ECR publication. Any new failed deployment
stage remains blocked; existing separately approved plan-bound rollback recovery
remains available. This is not permission to retry an unknown failure or reset budgets.

Application source ba196f696d20f092024ed5a1fff34964c851cf1c, API/frontend artifacts,
six candidate templates, migration SQL, diagnostics and credential refresh bytes
remain unchanged. Previous builds, migration rehearsals and unaffected security/QA
evidence carry forward. Focused tests and final independent Codex review reports
are recorded on the amendment PR. Hosted CI is submitted there, not monitored by
the implementing session. Deferred drift/monitoring work is out of scope.

## Required amendment approval

Manifest SHA-256:
`62457b2279f2a1ee8692f3ab2316576ff9da71246c8a6cf1366ceeb4f183d0cd`.

Require green mandatory final-head CI, exact-head human approval and merge. Then
record production_aws **P6-001-PHASE4-20261208-R4**, account 089296488629,
region us-east-1, naming the exact final PR head and manifest above. Scope:

1. Read-only preflights and exclusive authenticated R4 journal recovery.
2. One scoped P6Phase4Release update adding only the exact bootstrap GetParameters
   grant, Access Analyzer validation, policy readback and ambiguity readback-only
   reconciliation. No other prerequisite installation.
3. Continue dormant from HostedSecurity, retaining both applied stacks and published
   image; then the unchanged migration/backend/frontend/forwarding/activation/OTP,
   acceptance, cleanup and rollback operations.

Retain original $1 incremental usage, six private tasks/max 15 minutes each, one
OTP challenge/up to three SES submissions, no additional fixed infrastructure cost,
and all original restrictions. Consumed budgets carry forward. No DNS, production
access request, application rebuild, ECR republication, drift or monitoring changes.
No future unknown recovery plan is preapproved. Do not execute from this preparation
branch before the owner approval and merge.

## Exact manual PowerShell continuation

After actual approval/merge, use the existing execution worktree with its journals
and artifacts. Replace ApprovedHead with the exact R4 head the owner approved.
These commands intentionally stop on an existing approval/journal; inspect rather
than overwrite or rerun preparation. The IAM application is a separate explicit step.

```powershell
Set-Location E:\marathon\marathon_photo_fix\.storage\p6-001-monitoring-drift
$ErrorActionPreference = 'Stop'
$Python = 'E:\marathon\marathon_photo_fix\apps\api\.venv\Scripts\python.exe'
$ApprovedHead = '<exact owner-approved R4 PR head>'
$ManifestSha256 = '62457b2279f2a1ee8692f3ab2316576ff9da71246c8a6cf1366ceeb4f183d0cd'
$Approval = 'infra/.tools/phase4-approval-r4.json'
$State = 'infra/.tools/phase4-execution-state-r4.json'
& {
    git fetch origin main
    if ($LASTEXITCODE) { throw 'Fetch failed' }
    git merge --ff-only origin/main
    if ($LASTEXITCODE) { throw 'Fast-forward failed' }
    if ((Get-FileHash infra/operations/p6-001/phase4/operation.json -Algorithm SHA256).Hash.ToLowerInvariant() -cne $ManifestSha256) { throw 'Manifest mismatch' }
    if (Test-Path -LiteralPath $Approval) { throw 'Existing approval: inspect; do not overwrite' }
    $Record = @{manifestSha256=$ManifestSha256; reference='P6-001-PHASE4-20261208-R4'; approvedBy='Shaheer Tariq'; approvedHead=$ApprovedHead; gate='production_aws'} | ConvertTo-Json
    [IO.File]::WriteAllText((Join-Path $PWD $Approval), $Record, [Text.UTF8Encoding]::new($false))
    & $Python infra/operations/p6-001/phase4_reconcile_r4.py
    if ($LASTEXITCODE) { throw 'Amendment verification failed' }
    & $Python infra/operations/p6-001/phase4_reconcile_r4.py --prepare-journal --profile marathon-dev --old-approval infra/.tools/phase4-approval-r3.json --approval $Approval
    if ($LASTEXITCODE) { throw 'Recovery stopped; preserve every journal' }
}
& $Python infra/operations/p6-001/phase4_reconcile_r4.py --apply-permission --profile marathon-dev --approval $Approval
if ($LASTEXITCODE) { throw 'Permission step stopped; inspect sanitized diagnostics; no deployment retry' }
function Invoke-Phase4Stage([string] $Stage) {
    & $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage $Stage
    if ($LASTEXITCODE) { throw "Stage $Stage stopped; inspect diagnostics; do not retry" }
}
Invoke-Phase4Stage dormant
```

Do not invoke prerequisites or publish-api. Keep uploads quiescent and satisfy all
original migration authority/privacy/backup gates before the following block:

```powershell
& {
    Invoke-Phase4Stage migrate
    Invoke-Phase4Stage api
    Invoke-Phase4Stage frontend
    Invoke-Phase4Stage forwarding
    Invoke-Phase4Stage activate
}
# Create only the approved synthetic registration through staff UI; private prompts.
& $Python infra/operations/p6-001/phase4_otp.py --execute --profile marathon-dev --approval $Approval --state $State
if ($LASTEXITCODE) { throw 'OTP stopped; clean up fixture, inspect and stop' }
```

After success or failure, replace the synthetic registration email with fresh
.invalid through staff UI. Only after successful OTP and actual fixture cleanup:

```powershell
& {
    $Evidence = 'infra/.tools/phase4-cleanup-r4.json'
    [IO.File]::WriteAllText((Join-Path $PWD $Evidence), '{"syntheticRegistrationEmailRemoved":true,"syntheticFixtureOnly":true}', [Text.UTF8Encoding]::new($false))
    & $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage acceptance --evidence $Evidence
    if ($LASTEXITCODE) { throw 'Acceptance failed' }
    Invoke-Phase4Stage cleanup-permissions
}
```

Approved rollback remains Invoke-Phase4Stage rollback, then remaining
cleanup-permissions. Never rerun completed stages, manually edit journals or reset
budgets. Existing R3 plan-bound recovery supports rollback-only for an interrupted
later stage, under a new exact recovery-plan owner grant bound to the R4 head/hash.
