# Phase 4 all-stage diagnostics and authorized recovery, R3

Preparation only. No AWS configuration changes, deployment retries, real journal
recovery or application rebuild were performed for this amendment. PR110 merged
at `2dceac9`; approved head `5ea8b89b79b2c3d215d6fcc58cf3b508257814ba`, approval
`P6-001-PHASE4-20261208-R2`, manifest
`b732a868031b745b6c74ea88e423962378f6608e3f2df920cc943ace8e77bd36`.

## Publication evidence and limits

Targeted read-only evidence on 8 December authenticates the R2 journal, SHA-256
`a936a994b1c6f3d35be4061a64bc102cba1c78f718360f085102f8a675543b96`:
completed=[prerequisites], attempting=publish-api; both prior histories and R2
approval intact. No private task or OTP budget has been consumed in this observed
state. All three source journal files remain untouched.

Fully paginated ECR CloudTrail lookup, 20:40–20:50:20 PKT (15:40–15:50:20 UTC):
the config blob completed at 20:47:15. A new upload for the first filesystem layer
negotiated 10 MiB parts. The first 10 MiB UploadLayerPart succeeded server-side at
20:47:20, later than the owner's first lookup. No second part, completion or error
event identifies the client exception. The availability response is complete:
one config blob AVAILABLE with matching SHA-256/size, sixteen UNAVAILABLE. The
first missing layer is 28,102,207 bytes; the largest is 41,640,722 bytes.

The locked SDK is botocore 1.44.5. Its upload request/response model matches the
code; the server accepted the same request shape. It used connect=5s, read=30s,
one total request attempt. Ten MiB is within the API's 20 MiB maximum and agrees
with the negotiated part size. The known short config upload completed. There is
no evidence of a size/API incompatibility. The exact client exception, including
whether the successful part's acknowledgement reached it, cannot be recovered.
CloudTrail is eventually consistent and does not record client transport failures.
No permission change is inferred from this evidence.

References: [upload API](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_UploadLayerPart.html),
[negotiated part size](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_InitiateLayerUpload.html),
[digest-checked completion](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_CompleteLayerUpload.html),
[SDK timeout/retry controls](https://docs.aws.amazon.com/botocore/latest/reference/config.html).

R3 uses a bounded ECR-specific 10s connect/300s read timeout with no automatic
write retry, honours the negotiated 5–20 MiB part size, validates each returned
upload ID/last-byte acknowledgement and checks local blob SHA-256 before completion.
Only complete ECR blobs with exact requested digest and size are reused after
local sealed-artifact verification. Incomplete/unknown upload IDs are never resumed
or treated as verified blobs: a missing blob gets a fresh upload only under explicit
continuation approval. No extra token/download permission is introduced. The
immutable tag is never overwritten; a conflicting tag stops, and identical bytes
may be reused. Original incomplete parts are not deleted or assumed to have expired.
ECR exposes no reviewed abort/status operation for those upload IDs in this package.

## All-stage changes and review

Diagnostics now cover all reviewed SDK operations, paginated reads, subprocesses,
HTTP health/OTP, every deployment stage, acceptance, rollback and cleanup. Output
contains finite operation labels, allowlisted service codes, fixed local/transport
classifications and source-allowlisted guard labels. Arbitrary exception messages,
URLs, subprocess output, policies, SQL, private inputs and credentials are never
serialized. Active-stage failures are saved into the authenticated journal when
possible; failure of that save does not obscure stdout diagnostics. Private tasks
emit finite step/error classification plus existing cleanup booleans. A passive
SQLAlchemy error hook retains only allowlisted SQLSTATE, including when the pinned
migration core replaces the original exception. It changes no SQL or cleanup logic.

The audit covered IAM, ECR, CFN, DB/private transport, ECS, Amplify, forwarding,
SES, OTP, acceptance and rollback. Confirmed blockers fixed together:

- Existing profile/operator credentials now refresh privately and remain bound to
  account/exact role, without longer sessions or broader IAM. Each credential
  export rechecks account and expiry; near-expiry/unrefreshable credentials stop.
  Long dormant/forwarding stages no longer depend on one static one-hour token.
- Provider change-set names/IDs, task ARNs and frontend deployment IDs are saved
  before subsequent polling; failure retains known created-resource receipts.
- Rollback now reads back restored frontend routing, retained ECS task definition,
  prior SES identity settings and disabled sending.
- Exact IAM policy-set verification rejects truncated/incomplete lists.

Local SDK/installed Gen3 service models, CLI ID format, pinned Next action IDs,
multipart protocol, transport/core/image bindings and forwarding/OTP semantics
were reviewed; no other confirmed deterministic API/shape blocker was found.
External outages, expiring private login, changed live baselines, database privacy/
authority/backup gates and unprovable partial side effects can still stop execution.
This is not a guarantee that every remaining live operation succeeds.

Read-only installed-IAM verification passed: HostedExecutionBoundary v4 matches
the reviewed target; both installed inline grants and all checked trust/attachment/
policy hashes match. P6Phase4Release has no RunTask/PassRole grant before exact task
binding. It can remain for this bounded continuation; it has **no automatic expiry**.
Remove it after acceptance or approved rollback/cleanup. If continuation is deferred,
obtain owner direction for removal; this assignment does not remove/reinstall IAM.

All IAM policy/template bytes, application source
`ba196f696d20f092024ed5a1fff34964c851cf1c`, artifact digests, migration SQL and original
limits remain unchanged. Unaffected review, migration rehearsal, builds and SES
evidence carry forward. Focused R3 tests, affected compatibility checks and final
independent Codex security/QA reports are recorded on the PR. Required hosted CI
is submitted there; ChatGPT/owner monitors it, not this implementing session.

## Approval and initial R3 recovery

Manifest SHA-256:
`d51f5c569adf8f4a1957a7b184e90e29f8b0e8b2bf72e717168f5d22d300849b`.

Require green final-head CI, exact-head human approval/merge, and production_aws
**P6-001-PHASE4-20261208-R3**, account 089296488629/us-east-1, naming the new head
and hash. Scope: all-stage diagnostics and confirmed launcher fixes, one pinned
R3 recovery preserving completed prerequisites and three original journals, then
unchanged publication/deployment/migration/activation/OTP/cleanup/rollback. Original
$1 incremental usage, six private tasks/max 15 minutes each, one challenge/up to
three SES submissions and zero additional fixed cost remain. Publication has a
conservative cap of three attempts including the interrupted original; another
attempt always needs a separate recovery grant after failure. No DNS, production
access request, worker/configuration expansion or application rebuild is included.

Initial recovery authenticates all three journal hashes/HMACs, their approval
history, exact observed source state, old merged package bytes, new merged exact
head/hash approval, installed IAM, original stack/health/pipeline/SES baselines,
artifact integrity and partial ECR state. It exclusively creates
phase4-execution-state-r3.json, retaining prerequisites as completed and embedding
the previous signed journal. It records the historical publication attempt as one;
it resets no task/OTP budget. Old approvals cannot authorize the new hash.

Only after that actual approval and merge, use the existing execution worktree:

```powershell
Set-Location E:\marathon\marathon_photo_fix\.storage\p6-001-monitoring-drift
$ErrorActionPreference = 'Stop'
$Python = 'E:\marathon\marathon_photo_fix\apps\api\.venv\Scripts\python.exe'
$ApprovedHead = '<final owner-approved R3 PR head>'
$ManifestSha256 = 'd51f5c569adf8f4a1957a7b184e90e29f8b0e8b2bf72e717168f5d22d300849b'
$Approval = 'infra/.tools/phase4-approval-r3.json'
$State = 'infra/.tools/phase4-execution-state-r3.json'
& {
    git fetch origin main
    if ($LASTEXITCODE) { throw 'Fetch failed' }
    git merge --ff-only origin/main
    if ($LASTEXITCODE) { throw 'Fast-forward failed' }
    if ((Get-FileHash infra/operations/p6-001/phase4/operation.json -Algorithm SHA256).Hash.ToLowerInvariant() -cne $ManifestSha256) { throw 'Manifest mismatch' }
    if (Test-Path -LiteralPath $Approval) { throw 'Existing approval: inspect; do not overwrite' }
    $Record = @{manifestSha256=$ManifestSha256; reference='P6-001-PHASE4-20261208-R3'; approvedBy='Shaheer Tariq'; approvedHead=$ApprovedHead; gate='production_aws'} | ConvertTo-Json
    [IO.File]::WriteAllText((Join-Path $PWD $Approval), $Record, [Text.UTF8Encoding]::new($false))
    & $Python infra/operations/p6-001/phase4_deploy.py
    if ($LASTEXITCODE) { throw 'Package verification failed' }
    & $Python infra/operations/p6-001/phase4_reconcile_r3.py --prepare-journal --profile marathon-dev --old-approval infra/.tools/phase4-approval-r2.json --approval $Approval
    if ($LASTEXITCODE) { throw 'Recovery stopped; preserve every journal' }
}
function Invoke-Phase4Stage([string] $Stage) {
    & $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage $Stage
    if ($LASTEXITCODE) { throw "Stage $Stage stopped; inspect operation/errorCode/guard; do not retry" }
}
& {
    Invoke-Phase4Stage publish-api
    Invoke-Phase4Stage dormant
}
```

Do not rerun prerequisites. After keeping uploads quiescent and satisfying the
original migration preconditions:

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

After success or failure, replace its email with fresh .invalid through staff UI.
Only after actual successful OTP and cleanup:

```powershell
& {
    $Evidence = 'infra/.tools/phase4-cleanup-r3.json'
    [IO.File]::WriteAllText((Join-Path $PWD $Evidence), '{"syntheticRegistrationEmailRemoved":true,"syntheticFixtureOnly":true}', [Text.UTF8Encoding]::new($false))
    & $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage acceptance --evidence $Evidence
    if ($LASTEXITCODE) { throw 'Acceptance failed' }
    Invoke-Phase4Stage cleanup-permissions
}
```

Approved rollback remains `Invoke-Phase4Stage rollback`, then
`Invoke-Phase4Stage cleanup-permissions`. It restores retained API/frontend,
disables sending/restores identity settings and reads back routing, API task and SES. No
SQL downgrade. Failed cleanup/authority must be reconciled before further rollout.

## Later failures: recovery without a diagnostic-code amendment

Every failed stage remains blocked. Inspect its sanitized failure and provider
receipts. Regular approved rollback may use the interrupted journal directly.
For a separate continuation journal, this same frozen package supports only:

- retry-publish: completed prerequisites only, interrupted publication, fewer than
  three publication attempts, fresh full publication/IAM/baseline preflights.
- rollback-only: any interrupted deployment/OTP stage; permits only rollback and
  permission cleanup, never migration replay, stage skipping, OTP resend or rollout.

A distinct owner recovery decision must approve a canonical JSON plan with exactly
manifestSha256, sourceJournalSha256, stage and action. Its detached grant must have
exactly manifestSha256, approvedHead, approvedBy, gate=production_aws, a new unique
P6-001-prefixed reference and recoveryPlanSha256. The latter is SHA-256 of the
plan serialized with Python json.dumps(sort_keys=True,separators=(',',':')).encode(),
without newline. The head/hash must match the merged R3 package and existing R3
grouped approval. A plain old approval, changed source or mismatching plan is denied.
The recovery preserves all state/budgets/receipts and embeds its source signed
journal plus grant; exclusively creates a plan-hash-named journal. No old file is
edited. The group approval does not preapprove unknown future plans.

After owner approval of the exact plan/grant, run:

```powershell
& $Python infra/operations/p6-001/phase4_reconcile_r3.py --prepare-journal --profile marathon-dev --approval $Approval --state $State --recovery-plan infra/.tools/recovery-plan.json --recovery-approval infra/.tools/recovery-approval.json
if ($LASTEXITCODE) { throw 'Specific recovery denied; preserve journals' }
```

Set $State to the returned stateFilename under infra/.tools only after success;
invoke publish-api for retry-publish or the remaining rollback/cleanup-permissions
stages for rollback-only. Never rerun a completed stage. Do not create/edit an approval
until the owner grants it. Ambiguous
database side effects or cleanup are never treated as permission to rerun a task.
