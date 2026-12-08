# Phase 4 prerequisites amendment R2

Preparation only: no AWS mutation, deployment retry, real journal recovery or
application rebuild. PR105 merged at `fe5c57e0eb2291c4588801d1ea9c25e5f858c058`,
approved head `b83f22cd52a95929108ae53c82128366b6a1893f`, approval
`P6-001-PHASE4-20261208-R1`, manifest
`bfcd8a9a3e47c17d89ef2474887ed382586f2c225f683c7ca57e6d097fa50fdf`.

## Diagnosis and scope

The exact underlying exception cannot be established retrospectively. The old
`safe_main` deliberately emitted a generic label for non-ValueError exceptions,
discarding operation and SDK error classification. No signed failure detail was
retained. Permission simulation does not prove that an actual request succeeds;
no IAM change is inferred from it.

Targeted read-only evidence on 8 December authenticated the R1 journal at
`infra/.tools/phase4-execution-state-r1.json`: SHA-256
`70b98d72f0bb01221998b95dfced4b6293ed60b6500bdc49ac75a0f32f5162f0`,
only keys manifest/completed/attempting/reconciliation, completed=[], attempting
prerequisites, original history and R1 approval binding intact. File modification
time is 19:57:17 PKT (14:57:17 UTC); it is not a signed execution timestamp.
Later stage_order refusals occur before begin_stage/save and do not advance it.

Fully paginated regional IAM CloudTrail lookup for 19:47:17–20:02:23 PKT
(14:47:17–15:02:23 UTC) returned only read/simulation operations and no error code.
A second cross-service lookup for 19:57–19:59 PKT returned only reads, including
secret reads around the failed attempt, without recorded service errors or writes.
There is no recorded IAM write identifying an actual denied mutation. CloudTrail
delivery/coverage and absent local exception detail prevent a definitive cause.
Reuse the owner's successful IAM baseline, pipeline, seven policy validations and
simulation diagnostics; none were repeated. No configuration mutation was made
during this investigation. Existing API/pipeline configuration is preserved.

R2 adds finite prerequisites operation labels, allowlisted AWS codes and fixed
local/transport classifications. It never prints exception messages, request
parameters, policies, credentials, secret values or arbitrary service codes.
Unknown codes become UnrecognizedAwsError; unknown local exceptions become
UnrecognizedLocalError. Pipeline/install failures record only operation/errorCode
in the HMAC journal. Failure of that local save retains the original stdout
diagnostic. Existing guard labels and zero SDK retries remain unchanged.
SDK client construction and paginated export reads are covered. The private-task
packed contract has no new optional-module import dependency on error paths.

No underlying AWS defect has been confirmed; this is a diagnosable continuation,
not a permissions workaround. All IAM policies, candidate templates, application
release `ba196f696d20f092024ed5a1fff34964c851cf1c`, artifacts, migrations and original
operation limits are unchanged. R1's exact conditional-delete warning exception
is unchanged. Unaffected reviews/rehearsals/build evidence carry forward.

## Recovery and approvals

New frozen manifest SHA-256:
`b732a868031b745b6c74ea88e423962378f6608e3f2df920cc943ace8e77bd36`.
Focused local result: 11 R2 tests passed; Ruff passed. Final independent Codex
security/QA reports and required CI are recorded on the PR. CI monitoring is handed
to the owner after submission; passing CI must be confirmed before execution.

Require exact-head human approval/merge plus amended production_aws decision
**P6-001-PHASE4-20261208-R2**, account 089296488629/us-east-1, naming the new head
and hash. Explicit scope: sanitized diagnostics, one authenticated recovery of this
observed R1 failed attempt, then unchanged grouped operations/cleanup/rollback.
Limits remain $1 incremental usage, six private tasks/15 minutes each, one OTP
challenge/up to three SES submissions, zero additional fixed infrastructure cost.
No prior approval covers the R2 hash; this document records no new approval.

Recovery verifies old merged package bytes, exact R1 approval, both pinned journal
hashes and HMACs, exact unfinished prerequisites state, nested original history and
fresh existing read-only preflights before exclusive creation of
`phase4-execution-state-r2.json`. Both old files are untouched. R1 and original
approval bindings remain in the authenticated nested history; only the active
manifest and approval change. Completed stages remain empty. Any extra task/OTP
budget or progress field in the source is rejected, so consumed budgets cannot
be reset. Changed files, incomplete baselines, old approvals, races, wrong paths
or an existing destination stop. Deploy/OTP require R2 provenance. No general
reset/retry mechanism is added. Do not delete or manually edit any journal.

## Manual commands after CI, exact-head approval, human merge and R2 approval

Use the existing execution worktree and artifact directory. Substitute the final
approved full head from the PR report below. If a new failure occurs, stop and
share only operation/errorCode; do not retry stages or expand IAM.

```powershell
Set-Location E:\marathon\marathon_photo_fix\.storage\p6-001-monitoring-drift
$ErrorActionPreference = 'Stop'
$Python = 'E:\marathon\marathon_photo_fix\apps\api\.venv\Scripts\python.exe'
$ApprovedHead = '<final approved R2 PR head>'
$ManifestSha256 = 'b732a868031b745b6c74ea88e423962378f6608e3f2df920cc943ace8e77bd36'
$Approval = 'infra/.tools/phase4-approval-r2.json'
$State = 'infra/.tools/phase4-execution-state-r2.json'
& {
    git fetch origin main
    if ($LASTEXITCODE) { throw 'Fetch failed' }
    git merge --ff-only origin/main
    if ($LASTEXITCODE) { throw 'Fast-forward failed' }
    if ((Get-FileHash infra/operations/p6-001/phase4/operation.json -Algorithm SHA256).Hash.ToLowerInvariant() -cne $ManifestSha256) { throw 'Manifest mismatch' }
    if (Test-Path -LiteralPath $Approval) { throw 'Existing approval: inspect; do not overwrite' }
    $Record = @{manifestSha256=$ManifestSha256; reference='P6-001-PHASE4-20261208-R2'; approvedBy='Shaheer Tariq'; approvedHead=$ApprovedHead; gate='production_aws'} | ConvertTo-Json
    [IO.File]::WriteAllText((Join-Path $PWD $Approval), $Record, [Text.UTF8Encoding]::new($false))
    & $Python infra/operations/p6-001/phase4_deploy.py
    if ($LASTEXITCODE) { throw 'Package verification failed' }
    & $Python infra/operations/p6-001/phase4_reconcile_r2.py --prepare-journal --profile marathon-dev --old-approval infra/.tools/phase4-approval-r1.json --approval $Approval
    if ($LASTEXITCODE) { throw 'Recovery stopped; preserve all journals' }
}
function Invoke-Phase4Stage([string] $Stage) {
    & $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage $Stage
    if ($LASTEXITCODE) { throw "Stage $Stage stopped; inspect operation/errorCode without retry" }
}
& {
    Invoke-Phase4Stage prerequisites
    Invoke-Phase4Stage publish-api
    Invoke-Phase4Stage dormant
}
```

Keep uploads quiescent and satisfy the original migration preconditions before:

```powershell
& {
    Invoke-Phase4Stage migrate
    Invoke-Phase4Stage api
    Invoke-Phase4Stage frontend
    Invoke-Phase4Stage forwarding
    Invoke-Phase4Stage activate
}
# Create the approved fresh synthetic registration through staff UI; private input only.
& $Python infra/operations/p6-001/phase4_otp.py --execute --profile marathon-dev --approval $Approval --state $State
if ($LASTEXITCODE) { throw 'OTP stopped: clean up fixture, inspect and stop' }
```

After success or failure replace its email with fresh .invalid through staff UI.
Only after successful OTP and actual cleanup:

```powershell
& {
    $Evidence = 'infra/.tools/phase4-cleanup-r2.json'
    [IO.File]::WriteAllText((Join-Path $PWD $Evidence), '{"syntheticRegistrationEmailRemoved":true,"syntheticFixtureOnly":true}', [Text.UTF8Encoding]::new($false))
    & $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage acceptance --evidence $Evidence
    if ($LASTEXITCODE) { throw 'Acceptance failed' }
    Invoke-Phase4Stage cleanup-permissions
}
```

When required under R2 approval: `Invoke-Phase4Stage rollback`, then
`Invoke-Phase4Stage cleanup-permissions`. Original rollback/cleanup restrictions
and all exclusions remain; no SQL downgrade, DNS changes, production-access
requests, new infrastructure or additional messages are included.
