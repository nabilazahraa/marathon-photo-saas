# R9: PrivateTaskRun condition operator and final dormant grant

## What failed in R8
R8 ran the dormant stage. All six stack updates succeeded and API task definition
revision 4 was registered. The stage then stopped on the task-specific temporary
operator policy: Access Analyzer returned a new `WARNING TYPE_MISMATCH` at
`Statement[6].Condition.Bool["ecs:enable-execute-command"]` in `P6Phase4Release`.
The launcher stops on any finding it has not reviewed, so the final
`put_role_policy` never ran. R8 journal: `phase4-execution-state-r8.json`, raw SHA-256
`b43d24ae1eb30828b7c3bcd452a40cbf4c325cb3a065e8e6dbcb47f039a50d0f`, failure
`stage.dormant / LocalValueError / unresolved_policy_validation_finding`,
`attempting: dormant`.

## Correction
`ecs:enable-execute-command` is a String condition key (AWS Service Authorization
Reference, Amazon ECS). In `operator.policy.template.json`, statement `PrivateTaskRun`,
only that key moves from `Bool` to the existing `StringEquals` map, still with the
value `"false"`. The region, exact cluster, exact task-definition resource, every
other statement and every explicit deny are unchanged. `verify_revision` makes the
template bytes exactly `canonical(correct(R8 template)) + "\n"`. The pre-task policy
(which drops PrivateTaskRun/PrivateTaskPass) is byte-identical to R8's, so the policy
installed now stays valid. No permission is added and the ECS Exec restriction is
kept. There is no warning waiver, and the approved RuntimeBoundary exception is not
widened.

## Recovery
`phase4_reconcile_r9.py` has three modes:
- No flags: verifies the package and revision offline, with no AWS calls.
- `--prepare-journal`: authenticates the exact R8 journal and R8 approval, then runs the
  read-only live preflight:
  - the six stacks are on their candidate templates
  - the HostedRuntime `ApiTask` is revision 4, with the sealed image digest
  - the service is still on rollback revision 3
  - SES sending is disabled
  - the operator role has only its baseline inline policies plus `P6Phase4Release`
  - `P6Phase4Release` equals the pre-task policy, so no final grant exists
  - the aggregate inline size is within 10,240
  - all seven resolved documents pass validation with revision 4
  - the processing pipeline is unchanged

  It then exclusively creates `phase4-execution-state-r9.json`. The new journal keeps
  `attempting`/`failure`, all history, receipts, `apiTaskArn` and budgets, embeds the R8
  journal and approval, and records the hashes of every existing journal and approval.
  No journal or approval file is edited.
- `--complete-dormant`: reruns the same preflight, writes `r9FinalGrantAttempted`, then
  calls the existing `install()` once. That installs only the task-specific
  `P6Phase4Release`. The mode reads the exact grant back, rechecks the checkpoint and
  marks `dormant` complete through code. If an attempt was already recorded, the run
  is readback-only: it completes only if the exact grant is present, otherwise it
  stops. It does no CloudFormation update, image publish, task registration or
  prerequisite replay.

Later stages bind to R9 through `phase4_reconcile_r7.require_reconciled`. That check
verifies R9's history and then re-runs the R8/R7 checks against the embedded R8
checkpoint under the R8 approval. The old R8 approval cannot drive R9 (manifest hash),
and the R9 approval cannot drive R8/R7 code (reference). The normal `dormant` stage
cannot be rerun, because `attempting` is still set.

## Evidence from preparation (9 December 2026, read-only)
- Live state: the service is on revision 3 (1/1 running). Revision 4 is ACTIVE with
  digest `sha256:fffaa244…` and is the HostedRuntime `ApiTask`. The six stacks are
  candidate-applied. SES sending is disabled. The live `P6Phase4Release` equals the
  pre-task policy. The operator baseline inline policies match and nothing is attached.
- Access Analyzer: the R8 task grant gives 1 finding (`TYPE_MISMATCH`, the one above).
  The corrected grant gives 0 findings. All seven resolved documents with revision 4
  pass the launcher's own `validate_result`; RuntimeBoundary keeps only its approved
  finding.
- IAM `simulate-custom-policy`, `ecs:RunTask`: the intended request (revision 4, exact
  cluster, exec `false`, us-east-1) is allowed. Exec `true`, a wrong cluster, revision 3
  and us-west-2 all get implicitDeny. The pre-task policy denies the intended request.
  Simulation is not proof of execution.
- Aggregate inline size with the new grant: 8,821 of 10,240.
- Production-code dry run: `reconcile` plus `live_preflight` ran through the real
  `DiagnosticSession` and launcher helpers. It authenticated the R8 journal with the
  bootstrap secret held in memory. It also passed `require_reconciled` both inside
  `reconcile` (R8 manifest from Git) and through the later-stage R9 binding (real R9
  manifest, captured state, real R8/R7 chain). The granted-readback
  check correctly failed before the grant. Only the final local write was intercepted,
  and every journal and approval was unchanged. The credential exporter was not used:
  preparation used a static-key profile, which the exporter correctly refuses.

## After R9 human approval, merge and green post-merge CI
The `production_aws` decision `P6-001-PHASE4-20261209-R9` must name account
089296488629/us-east-1, the final approved PR head and the R9 manifest SHA-256 in the
PR. Use a fresh temporary-credential profile with more than 600 s remaining. Do not
lower the guard or use static keys. Run one deployment at a time.

```bash
set -euo pipefail
cd ~/code/mp-P6-001-r9            # execution worktree holding infra/.tools
git fetch origin main && git switch --detach origin/main
PY=apps/api/.venv/bin/python
PROFILE=marathon-dev               # temporary-credential profile for your identity
APPROVED_HEAD='<exact approved R9 PR head>'
MANIFEST_SHA256='<R9 manifest SHA-256 from the PR>'
APPROVAL=infra/.tools/phase4-approval-r9.json
STATE=infra/.tools/phase4-execution-state-r9.json
test "$(shasum -a 256 infra/operations/p6-001/phase4/operation.json | cut -d' ' -f1)" = "$MANIFEST_SHA256"
test ! -e "$APPROVAL"
test "$(shasum -a 256 infra/.tools/phase4-execution-state-r8.json | cut -d' ' -f1)" = b43d24ae1eb30828b7c3bcd452a40cbf4c325cb3a065e8e6dbcb47f039a50d0f
"$PY" -c 'import json,sys; open(sys.argv[1],"x").write(json.dumps({"manifestSha256":sys.argv[2],"reference":"P6-001-PHASE4-20261209-R9","approvedBy":sys.argv[4],"approvedHead":sys.argv[3],"gate":"production_aws"}))' "$APPROVAL" "$MANIFEST_SHA256" "$APPROVED_HEAD" '<nabilazahraa or Shaheer Tariq>'
"$PY" infra/operations/p6-001/phase4_reconcile_r9.py
"$PY" infra/operations/p6-001/phase4_reconcile_r9.py --prepare-journal --profile "$PROFILE" --approval "$APPROVAL"
"$PY" infra/operations/p6-001/phase4_reconcile_r9.py --complete-dormant --profile "$PROFILE" --approval "$APPROVAL"
```

The attempt flag is saved before `install()`, and `install()` repeats its read checks
before writing. Any failure after the flag, even a transient read error before the
write, leaves the R9 journal readback-only for good. Finishing then needs a new exact
recovery decision (a new revision or the existing plan-bound recovery). Stop; do not edit
the journal.

Stop at the first non-zero exit, keep every file, and look at the sanitized label.
Never retry blindly. Do not invoke prerequisites, publish-api or dormant.

Then, keeping uploads quiescent and meeting every original migration gate (backup
under 24 h, PITR under 15 min, live head 0017, RDS identity/TLS/authority/privacy/logging),
refresh credentials between stages and run each stage on its own:

```bash
stage() { "$PY" infra/operations/p6-001/phase4_deploy.py --execute --profile "$PROFILE" --approval "$APPROVAL" --state "$STATE" --stage "$1"; }
stage migrate
stage api
stage frontend
stage forwarding
stage activate
# Create only the approved synthetic registration through the staff UI; private prompts.
"$PY" infra/operations/p6-001/phase4_otp.py --execute --profile "$PROFILE" --approval "$APPROVAL" --state "$STATE"
```

After OTP succeeds or fails, replace the synthetic registration email with a fresh
`.invalid` address through the staff UI. Only after a successful OTP and the cleanup
has actually been done:

```bash
EVIDENCE=infra/.tools/phase4-cleanup-r9.json
printf '%s' '{"syntheticRegistrationEmailRemoved":true,"syntheticFixtureOnly":true}' > "$EVIDENCE"
"$PY" infra/operations/p6-001/phase4_deploy.py --execute --profile "$PROFILE" --approval "$APPROVAL" --state "$STATE" --stage acceptance --evidence "$EVIDENCE"
stage cleanup-permissions
```

The approved rollback stays `stage rollback` followed by `stage cleanup-permissions`.
It restores API revision 3, frontend alias `hd60e8v4w3`, SES disabled and the prior
identity settings, with no SQL downgrade.

## Limits and residual risk
All original limits still apply:
- $1 incremental usage, and no fixed-cost increase
- at most six private Fargate tasks of 15 min or less; none used so far
- one OTP challenge with up to three SES submissions, and no resend
- publication attempts: two of three used; publication is complete
- no new infrastructure, real data, biometrics, payments, DNS change or SES production
  access
- the R6 regional wildcard `ecs:DeregisterTaskDefinition` stays disclosed and is not
  widened

Live provider, backup, migration, networking, forwarding and OTP risks remain.
P6-001's monitoring, budget and edge acceptance is deferred. Hosted Phase 4 activation
is not complete.
