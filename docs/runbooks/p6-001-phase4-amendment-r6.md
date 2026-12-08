# R6 consolidated Phase 4 continuation

Preparation only: no AWS mutations, deployment retries, rebuild or sending occurred.
Source/artifacts remain pinned to ba196f696d20f092024ed5a1fff34964c851cf1c.

Verified live: original five journals preserved; R5 journal SHA-256
2719a332d3120afe65c4e7eb5ddf0e99ef2f4354620664253c32064f5a9d7044;
completed prerequisites/publication; four candidate stacks applied; HostedRuntime
UPDATE_ROLLBACK_COMPLETE at baseline; HostedWebSessions baseline; original budgets.
The frozen recovery-r6-baseline.json records the fully compared progressed IAM.
Original R4 continuation remains absent. R6 exclusively creates a new authenticated
journal embedding the exact R5 source, approval, historical records and source hashes.

## Consolidated changes

Both HostedExecution identity and boundary gain only these provider requirements,
restricted to us-east-1: DescribeLogGroups, DescribeResourcePolicies,
DescribeIndexPolicies on *; GetDataProtectionPolicy on existing runtime log group;
ListServiceDeployments on exact API service; DescribeServiceDeployments and
StopServiceDeployment on its deployment ARN family; DeregisterTaskDefinition on *.
AWS does not support resource scoping for those wildcard metadata/deregistration
actions. Deregistration permits regional task-definition deregistration beyond the
API family: this unavoidable breadth requires explicit approval. Existing denies,
trust, attachments and other statements are preserved. No version is deleted;
current four-version boundary inventory has room for one new default version.
The identity and boundary are separately journaled before writes; ambiguous results
allow exact readback, never blind repeat. These grants remain needed for owning-stack
lifecycle/rollback; temporary operator permissions follow existing cleanup.

Private launch sizing now matches frozen 512 CPU/1024 MiB; rollback identity readback
uses the existing read session. ExecuteChangeSet explicitly disables
RetainExceptOnCreate; task replacement retains prior revision. Initial-create rollback
still needs deregistration because candidate has no DeletionPolicy Retain.

Read-only evidence: six-stack/current IAM comparison passed; corrected live recovery
predicates passed; Access Analyzer exact proposed policies passed; IAM simulations
allowed corrected provider permissions, task registration/tagging/passrole/service
update, Initializer secrets/RDS, candidate execution settings/KMS, Gen3 environment,
frontend publication/rollback, SES configuration and conditional OTP sending.
Original migration rehearsals/builds/reviews remain applicable. Simulation is not
execution proof: provider behavior, networking, migration data/authority, quiescence,
backup age, quota and forwarding measurement remain mandatory runtime gates.

## Approval

After mandatory CI and exact-head human merge approval, record production_aws
P6-001-PHASE4-20261209-R6 for account 089296488629/us-east-1, exact final PR head and
manifest SHA-256 7d6fc85ac84d6f02dde44bf0ebb74d2809350244184873ce65ec1ef716e3c225.
Authorize exclusive R6 recovery, the exact identity/boundary update above (including
regional wildcard deregistration), continuation from HostedRuntime, then unchanged
migration/API/frontend/forwarding/activation/OTP/acceptance/cleanup/rollback stages.
Preserve $1 incremental, six private tasks <=15 minutes, one OTP challenge <=3 SES
submissions, no fixed infrastructure cost. No resets, DNS, access requests or rebuilds.

## Manual PowerShell

Only after actual approval and merge. Preserve every previous approval and journal.

```powershell
Set-Location E:\marathon\marathon_photo_fix\.storage\p6-001-monitoring-drift
$ErrorActionPreference = 'Stop'
$Python = 'E:\marathon\marathon_photo_fix\apps\api\.venv\Scripts\python.exe'
$ApprovedHead = '<exact approved R6 PR head>'
$ManifestSha256 = '7d6fc85ac84d6f02dde44bf0ebb74d2809350244184873ce65ec1ef716e3c225'
$Approval = 'infra/.tools/phase4-approval-r6.json'
$State = 'infra/.tools/phase4-execution-state-r6.json'
git fetch origin main
if ($LASTEXITCODE) { throw 'Fetch failed' }
git merge --ff-only origin/main
if ($LASTEXITCODE) { throw 'Fast-forward failed' }
if ((Get-FileHash infra/operations/p6-001/phase4/operation.json -Algorithm SHA256).Hash.ToLowerInvariant() -cne $ManifestSha256) { throw 'Manifest mismatch' }
if (Test-Path -LiteralPath $Approval) { throw 'Preserve existing approval; inspect' }
$Record = @{manifestSha256=$ManifestSha256; reference='P6-001-PHASE4-20261209-R6'; approvedBy='Shaheer Tariq'; approvedHead=$ApprovedHead; gate='production_aws'} | ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $PWD $Approval), $Record, [Text.UTF8Encoding]::new($false))
& $Python infra/operations/p6-001/phase4_reconcile_r6.py
if ($LASTEXITCODE) { throw 'Offline verification failed' }
& $Python infra/operations/p6-001/phase4_reconcile_r6.py --prepare-journal --profile marathon-dev --approval $Approval
if ($LASTEXITCODE) { throw 'Recovery stopped; preserve all evidence' }
& $Python infra/operations/p6-001/phase4_reconcile_r6.py --apply-permission --profile marathon-dev --approval $Approval
if ($LASTEXITCODE) { throw 'Permission step stopped; inspect; no blind retry' }
function Invoke-Phase4Stage([string] $Stage) {
    & $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage $Stage
    if ($LASTEXITCODE) { throw "Stage $Stage stopped; inspect; do not retry" }
}
Invoke-Phase4Stage dormant
```

This verifies/skips four successful updates and starts HostedRuntime. Never repeat
prerequisites or publish-api. Continue remaining migration/OTP/acceptance commands
in [R4](p6-001-phase4-amendment-r4.md) using R6 Approval/State/function above and a new
phase4-cleanup-r6.json attestation. Preserve attended migration and fixture cleanup gates.

## Future exact-plan recovery

No recovery is automatic. Existing phase4_reconcile_r3.py --prepare-journal --state
$State --approval $Approval --recovery-plan <plan.json> --recovery-approval <grant.json>
uses an independently owner-approved plan and grant. A plan has exactly
manifestSha256, sourceJournalSha256 (raw failed state), stage, action. The grant has
manifestSha256, approvedHead, approvedBy, gate=production_aws, unique reference and
recoveryPlanSha256 (SHA-256 of canonical JSON, sorted keys/compact/no newline).
A new exclusive phase4-execution-recovery-<plan hash>.json preserves all history/budgets.
Use that returned path as State; never edit source journals.

retry-dormant is supported only for the same four-stack prefix, sending disabled,
old running API/frontend, exact corrected IAM/default/version inventory, no private
runs/OTP and stable rolled-back HostedRuntime baseline, after renewed live checks.
Rollback-only recovery is available for other supported interrupted stages; it
preserves attempting and budgets and permits only rollback/cleanup. A failure after
HostedRuntime succeeds (five-stack prefix), ambiguous migration/OTP or other later
forward retry is deliberately not authorized by this mechanism. Such a continuation
needs additional evidence/review; do not claim arbitrary forward recovery is ready.
No code amendment is needed for the safely supported exact-plan actions above.
