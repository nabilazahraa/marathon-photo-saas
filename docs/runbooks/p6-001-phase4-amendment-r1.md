# Phase 4 prerequisites amendment R1

Preparation only. No AWS mutation, deployment, journal reconciliation or email was
performed for this amendment. PR94 is merged at
`71e139e85b5d0860dbae5e053093cf260f1a56ae`; its reviewed head is
`e8c1a2792cf2d1d212ec220fc57a6b9525b8382f`. The old approval is
`P6-001-PHASE4-20261208`, manifest
`4f34b0ca60445dcfa8cc819fb7fe789f56adfe86741a3c92e3fc2ccd6a0684c1`.

## Cause and exact exception

The old launcher required zero Access Analyzer findings, including intentional
warnings. `SecurityFoundation/RuntimeBoundary`, managed policy
`arn:aws:iam::089296488629:policy/marathon-photo/dev/RuntimeBoundary`, already has
`OriginalConditionalDeletes` at statement index 1. It allows only `s3:DeleteObject`
on the original-object prefix in this account/region, with `Null s3:if-match=false`
and literal `StringNotEquals s3:if-match="*"`. Missing headers and wildcard deletes
remain disallowed; a concrete ETag is required. `StringNotLike` is not substituted.

This predates Phase 4: `infra/lib/bootstrap-plan.ts`, the conditional-deletion
assertions in `infra/test/dev-stack.test.ts`, the three-context authorization
matrix in `infra/test/ms06-authorization.ts`, and the fifth deployment IAM audit
(`docs/exec-plans/p3-002-fifth-deployment-iam-audit/README.md`) record it. AWS explains
[negated string comparison](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_condition_operators.html),
[S3 conditional deletes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-deletes.html),
and the conditional nature of the
[wildcard warning](https://docs.aws.amazon.com/IAM/latest/UserGuide/access-analyzer-reference-policy-checks.html).

Only `WARNING / WILDCARD_WITHOUT_LIKE_OPERATOR` is accepted for that named policy
and the complete reviewed statement. The location must be exactly one path:
`Statement[1].Condition.StringNotEquals["s3:if-match"]`, and its full span must
select precisely the quoted literal `"*"` in the actual canonical request. The
observed start/end offsets are 442/445, line 1. Changed statements are rejected
even when the service returns no findings. Other identities, types, codes,
locations, duplicate findings, missing findings, unknown response fields or a
pagination token stop before writes. No IAM document or candidate template changes.

## Failed attempt and read-only evidence, 8 December 2026

The original worktree is `.storage/p6-001-monitoring-drift`. Its ignored journal
`infra/.tools/phase4-execution-state.json` authenticated using the existing bootstrap
secret in memory and the old manifest-derived HMAC key. Original raw SHA-256:
`a697d121bf134421008114e8f24b10b3269501ba940bab8c4c2e65bc505e4240`.
State is exactly old-manifest binding, `completed: []`, `attempting: prerequisites`.
Filesystem modification time: `2026-12-08T11:59:01.380307Z`; the journal itself has
no signed timestamp or error label. No original journal byte was edited.

The approved old `install()` calls validation before its first IAM mutation.
Read-only observations at about 13:37–13:44 UTC confirm:

- DeploymentOperator has only its two original inline policies, matching manifest
  hashes/trust, no boundary or managed attachments; `P6Phase4Release` is absent.
- HostedExecution has no inline policies; `P6Phase4TaskDefinitionRead` is absent.
  Its boundary is still v3, original hash
  `a54f8b8a4635efe6f203f842e02b9451505189f3176e9ac11b593d155b19ced0`,
  last updated 4 December. Existing managed policy versions remain unchanged.
- Deployed RuntimeBoundary is still v3, last updated 6 December, hash
  `51e93f86e4c88e294ff5f2e7c68c77b66f8d09280aab66eb8f0e841dddd14ea4`.
  Fresh read-only validation reproduces the same single warning/location on this
  deployed baseline. The warning was not introduced by the Phase 4 SES addition.
- All six owning-stack original template hashes match the old frozen baselines.
  The old API task remains active; API liveness/readiness and frontend return 200;
  processing configuration fingerprints match; SES sending remains disabled.
- Fully paginated regional CloudTrail `ReadOnly=false` lookup from
  `11:44:01.380307Z` through `13:37:22.197094Z` contains only ConsoleLogin and an
  existing upload-cleanup worker CreateLogStream. No IAM or deployment operation
  appears. The worker log stream is normal existing pipeline activity.

Together, the authenticated stage, pre-write control flow and unchanged live
baselines support that the failed attempt made no AWS configuration mutation.
CloudTrail is eventually consistent, regional and limited to recorded management
events; this is not proof about every data-plane action or unrelated actor. No
database inspection, sending test or drift investigation was repeated. Sanitized
IAM hashes/version sets in `phase4/reconciliation-baseline.json` are rechecked
before recovery; no addresses, secret values or raw CloudTrail payloads are evidence.

## Reconciliation and new approval

The new PR requires independent Codex security review, independent Codex QA,
mandatory hosted CI, exact-head human approval and human merge. The PR description
records final reports and the frozen new manifest SHA-256. Original migration,
artifact and unaffected review evidence remains valid. Do not run the historical
`freeze_phase4.py` for this amendment; `amend_phase4.py` permits only the listed
launcher/test additions and preserves every deployment/artifact/migration field.

Request **P6-001-PHASE4-20261208-R1** under `production_aws`, account
`089296488629`, region `us-east-1`, naming the new exact PR head and new manifest
hash. It must explicitly authorize this precise warning exception, one local
authenticated journal reconciliation after fresh read-only checks, and continuation
of the unchanged grouped operations under the amended hash. Original limits stay:
$1 incremental usage; six private tasks, maximum 15 minutes each; one challenge,
up to three SES submissions; zero new fixed cost. All original exclusions remain.
This document is a request, not a recorded approval. Old approval alone cannot
execute the amended package.

Frozen R1 manifest SHA-256:
`bfcd8a9a3e47c17d89ef2474887ed382586f2c225f683c7ca57e6d097fa50fdf`.
Focused local delta verification: 17 tests passed; Ruff lint/format and offline
package/history checks passed. A read-only live invocation of the new preflights
passed all seven policy results and the IAM/stack/routing/health checks, without
creating either journal or calling a mutation. Later test-fixture-only changes do
not invalidate this executable-path evidence. Final hosted checks/reviewer reports
are recorded on the amendment PR, not inferred from these local results.

`phase4_reconcile.py --prepare-journal` requires both detached approval records,
new merged-head/file binding, old committed package hashes, the exact observed
old journal raw hash, valid old HMAC, and the exact sole failed prerequisites state.
It checks four affected roles, all their managed policy versions/documents, six
stack baselines, old API/frontend routing, health/pipeline, sending disabled and
all seven policy validations. Any changed/incomplete result stops.

Only then it exclusively creates `infra/.tools/phase4-execution-state-r1.json`,
HMAC-bound to the amended manifest and new approval. The original authenticated
wrapper/failed attempt is embedded in its history; the old file stays untouched.
Existing destination, changed source, another stage, completed work, bad MAC,
old approval or unreviewed package cannot reset progress/budgets. Deploy and OTP
launchers require that new state/provenance; a fresh/old/unreconciled state fails.
No recovery has been executed during preparation. If interrupted recovery leaves
a destination file, preserve it and inspect; never delete/retry to reset it.

## Manual PowerShell continuation, only after new approval and human merge

Keep the original worktree and ignored artifacts/journal. Fetch/fast-forward its
existing task branch to main after the amendment merges. Do not switch to another
worktree with an empty state directory. Supply the full approved amendment head
and frozen manifest hash from the final PR report in the two variables below.

```powershell
Set-Location E:\marathon\marathon_photo_fix\.storage\p6-001-monitoring-drift
$ErrorActionPreference = 'Stop'
$Python = 'E:\marathon\marathon_photo_fix\apps\api\.venv\Scripts\python.exe'
$ApprovedHead = '<full approved amendment PR head>'
$ManifestSha256 = '<new frozen manifest SHA-256>'
git fetch origin main
if ($LASTEXITCODE) { throw 'Fetch failed' }
git merge --ff-only origin/main
if ($LASTEXITCODE) { throw 'Fast-forward failed; preserve journals and stop' }
$Manifest = 'infra/operations/p6-001/phase4/operation.json'
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $Manifest).Hash.ToLowerInvariant() -cne $ManifestSha256) {
    throw 'Manifest mismatch'
}
$OldApproval = 'infra/.tools/phase4-approval.json'
$Approval = 'infra/.tools/phase4-approval-r1.json'
$State = 'infra/.tools/phase4-execution-state-r1.json'
# Create this record only after the owner actually grants the R1 decision.
if (Test-Path -LiteralPath $Approval) { throw 'Existing approval: inspect, do not overwrite' }
$Record = @{
    manifestSha256 = $ManifestSha256
    reference = 'P6-001-PHASE4-20261208-R1'
    approvedBy = 'Shaheer Tariq'
    approvedHead = $ApprovedHead
    gate = 'production_aws'
} | ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $PWD $Approval), $Record, [Text.UTF8Encoding]::new($false))
& $Python infra/operations/p6-001/phase4_deploy.py
if ($LASTEXITCODE) { throw 'Package verification failed' }
& $Python infra/operations/p6-001/phase4_reconcile.py
if ($LASTEXITCODE) { throw 'Amendment verification failed' }
# Reauthenticate privately only if needed: aws login --profile marathon-dev
& $Python infra/operations/p6-001/phase4_reconcile.py --prepare-journal --profile marathon-dev --old-approval $OldApproval --approval $Approval
if ($LASTEXITCODE) { throw 'Reconciliation failed; preserve both files and stop' }
function Invoke-Phase4Stage([string] $Stage) {
    & $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage $Stage
    if ($LASTEXITCODE) { throw "Stage $Stage stopped; inspect without automatic retry" }
}
Invoke-Phase4Stage prerequisites
Invoke-Phase4Stage publish-api
Invoke-Phase4Stage dormant
```

At this boundary, keep uploads quiescent and confirm the original migration
preconditions. The launcher performs the live database/privacy/backup checks; a
mismatch stops, with no unapproved parameter change. Continue the same session:

```powershell
Invoke-Phase4Stage migrate
Invoke-Phase4Stage api
Invoke-Phase4Stage frontend
Invoke-Phase4Stage forwarding
Invoke-Phase4Stage activate
# Create exactly the approved fresh synthetic registration through the staff UI.
& $Python infra/operations/p6-001/phase4_otp.py --execute --profile marathon-dev --approval $Approval --state $State
if ($LASTEXITCODE) { throw 'OTP stopped; perform required fixture cleanup, inspect and stop' }
```

After success **or failure**, replace that registration's email with fresh
`.invalid` using the staff UI. Only after actual successful OTP and cleanup:

```powershell
$Evidence = 'infra/.tools/phase4-cleanup-r1.json'
[IO.File]::WriteAllText((Join-Path $PWD $Evidence), '{"syntheticRegistrationEmailRemoved":true,"syntheticFixtureOnly":true}', [Text.UTF8Encoding]::new($false))
& $Python infra/operations/p6-001/phase4_deploy.py --execute --profile marathon-dev --approval $Approval --state $State --stage acceptance --evidence $Evidence
if ($LASTEXITCODE) { throw 'Acceptance failed; inspect and stop' }
Invoke-Phase4Stage cleanup-permissions
```

Approved rollback, when required after reconciliation:
`Invoke-Phase4Stage rollback`, then `Invoke-Phase4Stage cleanup-permissions`.
The unchanged original rollback restores retained API revision 3/frontend alias,
disables sending and restores recorded identity settings; no SQL downgrade.
Never repeat reconciliation after successful creation, delete journals, rebuild
artifacts, resend a challenge or infer cleanup success. No execution is included
in this preparation assignment.
