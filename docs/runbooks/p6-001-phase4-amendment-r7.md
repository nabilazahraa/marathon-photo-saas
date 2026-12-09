# R7: compact boundary and recover proven failed R6 write

Preparation only. No AWS mutation, journal recovery execution, deployment retry,
artifact rebuild or CI monitoring occurred. R6 audits/builds/rehearsals are reused.

Boundary compaction removes optional Sid fields, groups statements only when all
remaining non-Action fields match, and unions Actions. Singleton Actions serialize
as strings. Exact allow/deny/action/resource/condition tuples are preserved.
Canonical size: 6,621 -> 5,841 characters (below IAM's 6,144 managed-policy limit).
This differs from the supplied 5,859 serialization solely because singleton Action
lists serialize as strings. hosted-execution-read.policy.json is byte-for-byte unchanged.
The frozen revision guard accepts only the deterministic compaction of approved R6.

## Targeted live evidence

Authenticated R6 journal SHA-256:
2423ae275a9a89b5576e2ea652188d2db9f69fae23c2695b0bad1bb69bdfdf89.
Its exact approval names head92abc5aaa56d0ce47ac4d70bb9cb565b7598eee8 and manifest
7d6fc85ac84d6f02dde44bf0ebb74d2809350244184873ce65ec1ef716e3c225.
Completed=[prerequisites,publish-api], dormantApplied has the same four stacks,
publicationAttempts=2; no private task/OTP used. logsPermissionStarted and
logsBoundaryAttempted=true, identity not attempted, failure=iam.create_policy_version /
LimitExceeded. No R7 continuation existed.

Live HostedExecutionBoundary versions remain v1,v2,v3,v4, default v4; its document
hash exactly equals frozen progressed R6 baseline. Existing identity likewise equals
pre-R6 baseline. Fully paginated targeted CloudTrail records the failed write at
9 December 2026 05:21:40 PKT: event5f697dbb-49b7-4c9d-8c7b-548eb6d6d67d,
requestb8ff156a-63e1-4c68-8b6d-3636b4dc2b4e, LimitExceededException, exact boundary ARN.
This confirms this attempted write created no policy version; identity write was not
reached. CloudTrail is eventually consistent; live exact baseline comparisons are
also mandatory. R7 repeats those targeted checks before recovery. Remaining inherited
R6 recovery guards and Access Analyzer validation passed read-only with compact policy.
No re-audit of unaffected release paths was performed.

## Recovery and pre-write checks

After new approval, exclusive R7 journal embeds the complete authenticated R6 journal,
old approval, all preserved source-file hashes and historical approvals/journals.
It only reauthorizes the proven failed boundary write by resetting its two flags in
the NEW state; the original six journals/approval files remain untouched. All completed
stacks/stages, receipts and budgets carry forward. No deletion or version recreation.

Before remaining boundary/inline writes: compact managed-policy characters <=6,144;
live complete policy version inventory has 1-4 entries (no pruning); aggregate hosted
inline replacement size <=10,240; complete nonpaginated IAM reads; existing exact
baseline and policy validation guards. Each write remains durably flagged before call;
an ambiguous ACK permits readback only. After success, exact compact document/identity
readback and inherited live guards remain mandatory. Recovery never authorizes an
unproven or different failed write.

## Required new approval

After green mandatory CI and exact-head human merge approval, authorize production_aws
P6-001-PHASE4-20261209-R7, account089296488629/us-east-1, exact R7 PR head and manifest
2bf490297f2e6caaf94af391c16105d165c578028e890265bbd4b8d5eee76588.
Scope: exact semantics-preserving compaction, authenticated failed-write recovery,
one compact boundary version/create-default and unchanged identity operation,
then remaining R6 grouped deployment from HostedRuntime. Original $1 incremental,
six private tasks <=15 minutes, one OTP challenge <=3 SES submissions, no additional
fixed cost; no budget reset, DNS, production access request, app rebuild or publication.
Existing R6 regional wildcard permission disclosure remains in force: compaction
neither expands nor reduces its grants/denies.

## Exact manual PowerShell

Only after actual approval/merge; do not overwrite any previous record.

```powershell
Set-Location E:\marathon\marathon_photo_fix\.storage\p6-001-monitoring-drift
$ErrorActionPreference = 'Stop'
$Python = 'E:\marathon\marathon_photo_fix\apps\api\.venv\Scripts\python.exe'
$ApprovedHead = '<exact approved R7 PR head>'
$ManifestSha256 = '2bf490297f2e6caaf94af391c16105d165c578028e890265bbd4b8d5eee76588'
$Approval = 'infra/.tools/phase4-approval-r7.json'
$State = 'infra/.tools/phase4-execution-state-r7.json'
git fetch origin main
if ($LASTEXITCODE) { throw 'Fetch failed' }
git merge --ff-only origin/main
if ($LASTEXITCODE) { throw 'Fast-forward failed' }
if ((Get-FileHash infra/operations/p6-001/phase4/operation.json -Algorithm SHA256).Hash.ToLowerInvariant() -cne $ManifestSha256) { throw 'Manifest mismatch' }
if (Test-Path -LiteralPath $Approval) { throw 'Preserve existing approval; inspect' }
$Record = @{manifestSha256=$ManifestSha256; reference='P6-001-PHASE4-20261209-R7'; approvedBy='Shaheer Tariq'; approvedHead=$ApprovedHead; gate='production_aws'} | ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $PWD $Approval), $Record, [Text.UTF8Encoding]::new($false))
& $Python infra/operations/p6-001/phase4_reconcile_r7.py
if ($LASTEXITCODE) { throw 'Offline verification failed' }
& $Python infra/operations/p6-001/phase4_reconcile_r7.py --prepare-journal --profile marathon-dev --approval $Approval
if ($LASTEXITCODE) { throw 'Recovery stopped; preserve every journal' }
& $Python infra/operations/p6-001/phase4_reconcile_r7.py --apply-permission --profile marathon-dev --approval $Approval
if ($LASTEXITCODE) { throw 'Permission step stopped; inspect; no blind retry' }
function Invoke-Phase4Stage([string] $Stage) {
    & $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage $Stage
    if ($LASTEXITCODE) { throw "Stage $Stage stopped; inspect; do not retry" }
}
Invoke-Phase4Stage dormant
```

This verifies/skips four completed stacks and resumes HostedRuntime. Do not rerun
prerequisites/publication or R6 failed permission command. Continue R6/R4 remaining
staged commands with R7 Approval/State/function and phase4-cleanup-r7.json attestation.
The same exact-plan four-stack retry-dormant and separate rollback-only mechanisms
remain supported; other forward retries remain unsupported. Networking/provider
execution, backup/quiescence/migration and forwarding/OTP runtime gates remain risks,
not proven by preparation. Domain authentication/production access remain outstanding.
