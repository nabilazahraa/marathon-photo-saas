# R11: order-insensitive operator trust comparison and R10 recovery

## What failed during R10
R10 ran under `P6-001-PHASE4-20261209-R10` on 9 December 2026.
- `--prepare-journal` succeeded and created `phase4-execution-state-r10.json`.
- `--apply-trust` saved `r10TrustAttempted` and called `update_assume_role_policy`
  once. The approved trust is live: `nabila-admin` and `shaheer-admin`, `sts:AssumeRole`,
  nothing else.
- The STS probe was then denied. AWS authorization details for that request show an
  implicit deny with no matching trust statement. The new trust had not propagated
  within the probe's 60 s.
- The approved readback-only rerun refused at `operator_trust_readback`. IAM returns
  the two principals in either order from one read to the next: both orders appeared
  within five consecutive reads. R10 compared the bytes exactly.

The R10 journal (raw SHA-256
`2040ca20d0d44991ffa857cb83a3b401ae6a94c62cb03d18e945438cb4f3a249`) records
`r10TrustAttempted` with no `r10TrustApplied`, and `r10Failure` set to that readback
guard. No private task ran. The service is still on revision 3 and SES sending is
still disabled.

R10's runbook also stated that `install()` keeps its exact trust check, so rollback
still works. That was wrong for the same reason: `install()` hashes the live trust
exactly, so rollback would pass or fail depending on the order IAM returned.

## Change
- **Comparison:** the operator trust's `Principal.AWS` list is compared sorted.
  Everything else stays exact: one statement, the effect, the action, no conditions,
  no extra or duplicate principals. Sorted, the live trust is byte-for-byte R10's
  approved document.
- **Manifest:** `prerequisites.operatorTrustSha256` is unchanged (R10's
  `08e8abfa…`). Only the file hashes and `amendmentR11` change.
- **Code, checked byte-exactly offline:**
  - `phase4_deploy.py` gains only `principal_order()` and its use in `install()`'s
    operator baseline. This fixes rollback.
  - `phase4_reconcile_r7.py` gains only the two R11 dispatch insertions.
  - The diagnostics allowlist is unchanged. R11 adds no AWS method.
- **Trust writes: none.** R11 has no `update_assume_role_policy` or `put_role_policy`
  call. A test asserts this.

## Recovery (`phase4_reconcile_r11.py`)
- **`--prepare-journal`:** authenticates the exact R10 journal and R10 approval bytes.
  It rechecks R10 (and through it R9, R8 and R7) against the R10 manifest from Git. It
  requires exactly the R10 readback failure: `r10TrustAttempted`, no `r10TrustApplied`,
  nothing attempting and no private run. The read-only live preflight runs all R10
  checks (the CloudTrail denial, no `RunTask` since 04:30Z, service on revision 3, R9
  final grant unchanged). It also requires the live trust to mean exactly R10's trust.
  It then exclusively creates `phase4-execution-state-r11.json`. R10's attempt flag
  and failure are kept as evidence, and nothing is cleared.
- **`--verify-trust`:**
  1. Requires the launcher's verified caller to be `nabila-admin`, so the probe proves
     the newly trusted principal. It then reads the trust once and requires the same
     meaning.
  2. Proves STS honours it: up to 30 AssumeRole attempts, 10 s apart (5 min). The
     credentials are discarded.
  3. Sets `r11TrustVerified`.

  It never writes the trust. A different meaning stops at once, before the probe.
- **Later stages:** every later stage binds to R11 through the R7 dispatch, and
  requires `r11TrustVerified` plus the embedded R10 checks. Neither the R10 approval nor
  the R10 entrypoint can drive R11.

## Preparation evidence (9 December 2026, read-only)
The production-code dry run used the real `DiagnosticSession`, the `shaheer` profile
for reads, and the real R10 journal.
- Authentication, the R10/R9/R8/R7 chain and the live preflight all passed.
- The R11 journal write was intercepted, and every existing file was unchanged. Later
  stages are correctly refused until the trust is verified.
- Six live reads returned both principal orders. Every read meant exactly R10's trust,
  and every read matched the deploy baseline hash.

## After R11 approval, merge, green post-merge CI and the R11 production_aws decision
The decision `P6-001-PHASE4-20261209-R11` must name 089296488629/us-east-1, the approved
head and the R11 manifest SHA-256. Merge with a merge commit, not a squash. The
unmodified R10 journal and approval must still be in `infra/.tools`. Run
`aws login --profile marathon-dev` just before each command, because the launcher needs
more than 600 s of credential life.

```bash
set -euo pipefail
cd ~/code/mp-P6-001-r9 && git fetch origin main && git switch --detach origin/main
PY=apps/api/.venv/bin/python; PROFILE=marathon-dev
APPROVAL=infra/.tools/phase4-approval-r11.json
STATE=infra/.tools/phase4-execution-state-r11.json
# write APPROVAL with manifestSha256, reference P6-001-PHASE4-20261209-R11, approvedBy, approvedHead, gate production_aws
"$PY" infra/operations/p6-001/phase4_reconcile_r11.py
"$PY" infra/operations/p6-001/phase4_reconcile_r11.py --prepare-journal --profile "$PROFILE" --approval "$APPROVAL"
"$PY" infra/operations/p6-001/phase4_reconcile_r11.py --verify-trust --profile "$PROFILE" --approval "$APPROVAL"
```

Then continue the R9 runbook's stages using `APPROVAL`/`STATE` from R11: migrate
(uploads paused), api, frontend, forwarding, activate, OTP, acceptance with
`infra/.tools/phase4-cleanup-r11.json`, then cleanup-permissions. Run one stage at a time
with fresh credentials, and stop at the first failure.

## Limits and residual risk
All R10, R9 and original limits still apply: $1 incremental usage, no fixed-cost
increase, at most six private tasks of 15 min or less (none used), one OTP challenge
with up to three SES submissions, and no rebuild or replay.

Other exact comparisons in the forward stages cover permission policies, CloudFormation
templates and ECS configuration. None of these has a principal list, and all of them
have passed repeated live exact checks. Live migration, forwarding, OTP and SES risks
remain. Hosted Phase 4 activation is not complete.
