# R8: CloudTrail diagnostic allowlist

The only diagnostic change is adding "cloudtrail": {"lookup_events"} to the initial
METHODS dictionary, before LABELS is derived. Real DiagnosticSession now supports
both direct lookup and its SDK paginator with label cloudtrail.lookup_events.
Other CloudTrail operations remain denied. No IAM policies, application/artifacts,
R7 compaction, budget or deployment-stage behavior changes.

Four focused tests use actual DiagnosticSession/DiagnosticClient and real botocore
paginator with stubbed transport; verify multiple pages, sanitized failure label/code,
rejection of unrelated methods and preserved R7 approval/new R8 state binding.
Independent final-head Codex security/QA reports are recorded in the PR.
CI is submitted, not monitored by Codex. R6/R7 evidence is reused.

R7 stopped before journal creation, at the diagnostic service guard. R7 continuation
is absent and its detached approval remains exact, raw SHA-256:
dd8dbf95725aaac869cb87907da451c29e93f6d02150730f30461767a6dfec6d.
R6 source journal remains2423ae275a9a89b5576e2ea652188d2db9f69fae23c2695b0bad1bb69bdfdf89.
R8 authenticates the same source, preserves R7 approval bytes and all existing
history/progress/budgets, checks absent R7 journal before/after live checks, and
exclusively creates phase4-execution-state-r8.json. R7 approval cannot authorize R8.
The production recovery preflight is verified read-only through the actual
DiagnosticSession, including CloudTrail pagination, IAM/stack/health guards and
policy validation. Inspection intercepts the final exclusive local write only;
no journal or AWS mutation is performed. Source bytes remain unchanged.

After green mandatory CI and exact-head human merge approval, require production_aws
P6-001-PHASE4-20261209-R8 for089296488629/us-east-1, final PR head and manifest
 e80f1c7570d182419cb47ae3e3e2eaa6c4d8775c985c6b0568da4da6049ed6a5.
Scope: exact diagnostic correction, approval-preserving recovery, then unchanged R7
IAM operation and remaining grouped deployment. All original limits/restrictions and
R6 wildcard permission disclosures remain. No new IAM permission is introduced.

Only after actual approval/merge, execute manually:

```powershell
Set-Location E:\marathon\marathon_photo_fix\.storage\p6-001-monitoring-drift
$ErrorActionPreference = 'Stop'
$Python = 'E:\marathon\marathon_photo_fix\apps\api\.venv\Scripts\python.exe'
$ApprovedHead = '<exact approved R8 PR head>'
$ManifestSha256 = 'e80f1c7570d182419cb47ae3e3e2eaa6c4d8775c985c6b0568da4da6049ed6a5'
$Approval = 'infra/.tools/phase4-approval-r8.json'
$State = 'infra/.tools/phase4-execution-state-r8.json'
git fetch origin main
if ($LASTEXITCODE) { throw 'Fetch failed' }
git merge --ff-only origin/main
if ($LASTEXITCODE) { throw 'Fast-forward failed' }
if ((Get-FileHash infra/operations/p6-001/phase4/operation.json -Algorithm SHA256).Hash.ToLowerInvariant() -cne $ManifestSha256) { throw 'Manifest mismatch' }
if (Test-Path -LiteralPath $Approval) { throw 'Preserve existing approval; inspect' }
$Record = @{manifestSha256=$ManifestSha256; reference='P6-001-PHASE4-20261209-R8'; approvedBy='Shaheer Tariq'; approvedHead=$ApprovedHead; gate='production_aws'} | ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $PWD $Approval), $Record, [Text.UTF8Encoding]::new($false))
& $Python infra/operations/p6-001/phase4_reconcile_r7.py
if ($LASTEXITCODE) { throw 'Offline verification failed' }
& $Python infra/operations/p6-001/phase4_reconcile_r7.py --prepare-journal --profile marathon-dev --approval $Approval
if ($LASTEXITCODE) { throw 'Recovery stopped; preserve all journals/approvals' }
& $Python infra/operations/p6-001/phase4_reconcile_r7.py --apply-permission --profile marathon-dev --approval $Approval
if ($LASTEXITCODE) { throw 'Permission step stopped; inspect; no blind retry' }
function Invoke-Phase4Stage([string] $Stage) {
    & $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage $Stage
    if ($LASTEXITCODE) { throw "Stage $Stage stopped; inspect; do not retry" }
}
Invoke-Phase4Stage dormant
```

The R7 launcher selects R8 bindings from the manifest. Never overwrite old approvals
or journals, rerun prerequisites/publication/completed stacks, or reset budgets.
Continue R7/R6 staged instructions using these R8 variables and cleanup-r8 attestation.
Original $1/six private tasks<=15min/one OTP<=3SES submissions/no fixed cost persists.
Existing provider/network/migration/forwarding/OTP risks and restricted forward
recovery limits remain; this correction does not prove deployed acceptance.
