# Phase 4 verified RuntimeBoundary transition, R5

Preparation/read-only verification only. PR112 merged at bb51eed; its approved
head e1268ec4ad3a372cb5b5ad4e463a3db91017b217 and manifest
62457b2279f2a1ee8692f3ab2316576ff9da71246c8a6cf1366ceeb4f183d0cd remain historical
approval evidence. Its recovery stopped before continuation creation or IAM writes.

## Confirmed cause and read-only evidence

R4 incorrectly required the RuntimeBoundary versions v2 and v3 both to remain plus
one new version. Direct IAM reads and fully paginated targeted CloudTrail establish
the actual CloudFormation transition at 8 December 2026 17:03:30 UTC (22:03:30 PKT):

| Evidence | Verified value |
| --- | --- |
| Policy | arn:aws:iam::089296488629:policy/marathon-photo/dev/RuntimeBoundary |
| Current versions | v3 non-default, v4 default; v2 absent |
| v4 creation | 2026-12-08T17:03:30+00:00 |
| v4 canonical document SHA-256 | 871421bc1e190b4d5ecf829caf4ce5bc468cbe1c9f6189f29ecc769c3f360281 |
| Approved candidate comparison | exact resolved SecurityFoundation RuntimeBoundary match |
| Retained v3 SHA-256 | 51e93f86e4c88e294ff5f2e7c68c77b66f8d09280aab66eb8f0e841dddd14ea4; original baseline match |
| CloudTrail | successful CreatePolicyVersion(v4,setAsDefault=true) and DeletePolicyVersion(v2) at the same timestamp |
| Recorded caller | cloudformation.amazonaws.com invoking MarathonPhotoDevDeploymentOperator |

The successful approved SecurityFoundation update performed the deletion; it is
not evidence of an unreviewed change to the effective policy. No version is recreated.
R5 permits only this exact ARN/inventory/default/time and both pinned document hashes,
and requires the v4 document to equal the frozen resolved candidate. Every other
policy/version/trust/attachment/document check is unchanged. Changed documents,
extra/missing/duplicate versions, different default/date or a different policy deny.

All remaining R4 live recovery predicates passed with the correction, using a
client wrapper that denied mutation methods: exact installed IAM and applied
policy baselines; all six stack states/templates; completed-stack role/parameter
readbacks; old running API and frontend routing; unchanged pipeline; disabled SES,
suppression/TLS/alarms; Access Analyzer for all resolved policies; public health;
sealed local artifact checks and immutable ECR image/all blobs. No further incorrect
assumption was found. The private read-only inspection used fresh account-validated
credentials held in memory; production credential/diagnostic code is unchanged.

All four original journals authenticate, including the exact pinned R3 source
bb35a484e24a30d9a9a520f5d58abf4fb50fe90d3012bf2fb3a7567efcc15afb. It still has
completed=[prerequisites,publish-api], attempting=dormant,
dormantApplied=[SecurityFoundation,Application], publicationAttempts=2; no private
task or OTP consumed. All original journal/approval bytes remained unchanged.
phase4-execution-state-r4.json and phase4-execution-state-r5.json are absent.

The operator policy remains exactly the R3 policy, with no bootstrap SSM addition.
Other installed IAM matches expected progressed baselines. Fully paginated IAM
CloudTrail inspection found no write events from the R4 approval file mtime
2026-12-08T19:02:41.514467Z through 19:11:56.811330Z. Together with the absent
continuation and the code path (preflight before exclusive creation, separate IAM
mode), this confirms no IAM write in the failed recovery. Limitations: CloudTrail
is eventually consistent; local mtime is not a signed execution timestamp. The
read-only verification itself performed zero AWS mutations and zero journal writes.

## Preserved execution and approval history

R5 uses the existing R4 recovery engine on the same pinned R3 source. It requires
the original R4 approval at infra/.tools/phase4-approval-r4.json, exact contents and
raw SHA-256 7a8773600cb1c1081638cbbbb41a87edf58b4f16161a7b7fd480b9a2f6ed003c.
The old approval is never overwritten. It checks R4 continuation absence before
and after live checks, exclusively creates phase4-execution-state-r5.json and
embeds the superseded approval alongside the existing four-journal history.
Completed prerequisites/publication, both applied stacks, receipts and budgets
carry forward unchanged. Old R4 approval cannot authorize the new manifest.

No IAM policy/template, application, artifact, migration, diagnostics or credential
refresh bytes change. Application source remains ba196f696d20f092024ed5a1fff34964c851cf1c.
Unchanged builds, rehearsals and review/QA evidence carry forward. R5 adds only
the exact guard correction, approval-preserving recovery bindings, focused tests
and instructions. Prior R4 recovery behavior remains available for old fixtures.
Independent final-head Codex security and QA reports are recorded on the PR.
Mandatory CI is submitted there; ChatGPT/owner monitors it, not the implementing agent.

## Required new approval

Manifest SHA-256:
`d71020bea8edbe8343a3f5b6325f362f863c825e69e371129e3518733f981770`.

After green mandatory final-head CI and exact-head human approval/merge, record
production_aws **P6-001-PHASE4-20261209-R5**, account 089296488629, us-east-1, naming
the final PR head and hash above. Authorize the exact verified transition acceptance,
exclusive R5 recovery preserving R4 approval and all history, then the unchanged
R4 scoped bootstrap permission operation/readback, dormant continuation from
HostedSecurity, and remaining migration/backend/frontend/forwarding/SES activation,
bounded OTP, acceptance, cleanup and rollback. No IAM version recreation or new grant.

Original $1 incremental usage, six private tasks/max 15 minutes each, one OTP challenge
with up to three SES submissions, no additional fixed cost and all restrictions remain.
Budgets are carried, not reset. No deployment was retried during preparation.
No DNS, production access request, rebuild, ECR republication or unrelated work.

## Exact manual PowerShell continuation

Only after actual new approval and merge. Set ApprovedHead to the exact approved
R5 PR head. Leave the R3/R4 approvals and all journals untouched.

```powershell
Set-Location E:\marathon\marathon_photo_fix\.storage\p6-001-monitoring-drift
$ErrorActionPreference = 'Stop'
$Python = 'E:\marathon\marathon_photo_fix\apps\api\.venv\Scripts\python.exe'
$ApprovedHead = '<exact owner-approved R5 PR head>'
$ManifestSha256 = 'd71020bea8edbe8343a3f5b6325f362f863c825e69e371129e3518733f981770'
$Approval = 'infra/.tools/phase4-approval-r5.json'
$State = 'infra/.tools/phase4-execution-state-r5.json'
& {
    git fetch origin main
    if ($LASTEXITCODE) { throw 'Fetch failed' }
    git merge --ff-only origin/main
    if ($LASTEXITCODE) { throw 'Fast-forward failed' }
    if ((Get-FileHash infra/operations/p6-001/phase4/operation.json -Algorithm SHA256).Hash.ToLowerInvariant() -cne $ManifestSha256) { throw 'Manifest mismatch' }
    if (Test-Path -LiteralPath $Approval) { throw 'Existing approval: inspect; do not overwrite' }
    $Record = @{manifestSha256=$ManifestSha256; reference='P6-001-PHASE4-20261209-R5'; approvedBy='Shaheer Tariq'; approvedHead=$ApprovedHead; gate='production_aws'} | ConvertTo-Json
    [IO.File]::WriteAllText((Join-Path $PWD $Approval), $Record, [Text.UTF8Encoding]::new($false))
    & $Python infra/operations/p6-001/phase4_reconcile_r4.py
    if ($LASTEXITCODE) { throw 'Amendment verification failed' }
    & $Python infra/operations/p6-001/phase4_reconcile_r4.py --prepare-journal --profile marathon-dev --old-approval infra/.tools/phase4-approval-r3.json --superseded-approval infra/.tools/phase4-approval-r4.json --approval $Approval
    if ($LASTEXITCODE) { throw 'Recovery stopped; preserve every journal and approval' }
    & $Python infra/operations/p6-001/phase4_reconcile_r4.py --apply-permission --profile marathon-dev --approval $Approval
    if ($LASTEXITCODE) { throw 'Permission step stopped; inspect diagnostics' }
}
function Invoke-Phase4Stage([string] $Stage) {
    & $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage $Stage
    if ($LASTEXITCODE) { throw "Stage $Stage stopped; inspect diagnostics; do not retry" }
}
Invoke-Phase4Stage dormant
```

The existing launcher remains named phase4_reconcile_r4.py; it selects the R5
bindings from the frozen manifest. Do not run prerequisites or publish-api.
After dormant succeeds, follow the remaining staged migration/OTP/acceptance/cleanup
blocks in the [R4 runbook](p6-001-phase4-amendment-r4.md), retaining the R5 Python,
Approval, State and Invoke-Phase4Stage values above. Use phase4-cleanup-r5.json for
the new fixture-cleanup attestation. Original migration preconditions and private
synthetic fixture/OTP cleanup requirements remain mandatory. Unknown failures stop;
no journal editing, budget reset or automatic replay is authorized.
