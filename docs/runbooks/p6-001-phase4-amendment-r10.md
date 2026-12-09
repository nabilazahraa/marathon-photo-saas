# R10: operator trust for nabila-admin and denied-migrate recovery

## What failed after R9
R9 completed the dormant stage. The `migrate` stage then stopped at `sts.assume_role`
with `AccessDenied` (CloudTrail event `fd305c6c-1277-4d19-ba8b-3b94d9079cb3`, request
`2fb927fd-ac9a-454c-bee5-fcd65236f589`, 2026-12-09T04:57:18Z, caller `nabila-admin`).
`MarathonPhotoDevDeploymentOperator` trusted only `shaheer-admin`. The stop happened
before any private task: the journal shows `privateRuns` absent and CloudTrail shows no
`RunTask` since 04:30Z. The R9 journal (`phase4-execution-state-r9.json`, raw SHA-256
`bc275fd3c95fd2e7eb6559610c020b2554597c08c728b2d638ddd175e92cd7b3`) now holds
`attempting: migrate`, so a plain rerun is blocked by design. None of the approved
recovery actions covers migrate.

## Change (owner decision, nabilazahraa, 9 December 2026: option 1, keep Shaheer)
- **Trust:** add `arn:aws:iam::089296488629:user/nabila-admin` to the operator role's
  trust policy. `shaheer-admin` stays. There are no other principals, no conditions and
  no wildcards. New trust SHA-256:
  `08e8abfa9b417d4c973c540be4f324b1f8afcce4264b3eeb4afacdce81c9064c`; previous:
  `c2556844…`. Access Analyzer gives 0 findings for this trust document.
- **Manifest:** only `prerequisites.operatorTrustSha256` changes. `install()` keeps its
  exact trust check, so rollback still works after the change.
- **Code, checked byte-exactly offline:**
  - `phase4_diagnostics.py` gains only `iam.update_assume_role_policy`.
  - `phase4_reconcile_r7.py` gains only the two R10 dispatch insertions.
- **Unchanged:** the operator's permission policies, every release artifact, the stacks
  and the budgets.

## Recovery (`phase4_reconcile_r10.py`)
- **`--prepare-journal`:** authenticates the exact R9 journal and the R9 approval bytes.
  It rechecks R9, R8 and R7 against the R9 manifest from Git. It requires the exact
  denied-migrate state with no private run. The read-only live preflight checks:
  - the exact CloudTrail denial
  - that no `RunTask` has happened since 04:30Z
  - that the service is still on revision 3
  - that the R9 final grant is unchanged

  It then exclusively creates `phase4-execution-state-r10.json`, clearing only
  `attempting` and `failure`. All history, receipts and budgets are kept, and the R9
  journal and approval are embedded. No existing file is edited.
- **`--apply-trust`:**
  1. Requires the live trust to be exactly the old document.
  2. Saves `r10TrustAttempted`.
  3. Calls `update_assume_role_policy` once.
  4. Reads the result back exactly.
  5. Proves STS honours the new trust, because IAM changes take a little while to spread:
     it assumes the operator role up to six times, 10 s apart, and discards the
     credentials.
  6. Sets `r10TrustApplied`.

  If an attempt was already recorded, the run is readback-only. It still runs the probe,
  so rerunning after a slow propagation is safe and writes nothing.

  Two outcomes fail closed and need a new owner decision rather than a retry:
  - The trust write itself is denied. The journal stays readback-only.
  - CloudTrail shows any `RunTask` in the account since 04:30Z. `--prepare-journal`
    refuses permanently.
- **Later stages:** every later stage binds to R10 through the R7 dispatch. It requires
  `r10TrustApplied`, then rechecks R9, R8 and R7 on the embedded checkpoint. Neither the
  R9 approval nor the R9 entrypoint can drive R10.

## Preparation evidence (9 December 2026, read-only)
- `nabila-admin` is allowed `iam:UpdateAssumeRolePolicy` and `sts:AssumeRole` (IAM
  simulation). The role's maximum session is 3,600 s, which matches the launcher.
- The production-code dry run used the real `DiagnosticSession` and the real R9 journal.
  Authentication, the R9/R8/R7 chain and live preflight all passed. The R10 write was
  intercepted, and all 18 existing files were unchanged. Later stages are correctly
  refused until the trust is applied. The live trust is still the old document.

## After R10 approval, merge, green post-merge CI and the R10 production_aws decision
The decision `P6-001-PHASE4-20261209-R10` must name 089296488629/us-east-1, the approved
head and the R10 manifest SHA-256. Merge with a merge commit, not a squash, so the
approved head is on main. The unmodified R9 journal and approval must still be in
`infra/.tools`. Run `aws login --profile marathon-dev` first.

```bash
set -euo pipefail
cd ~/code/mp-P6-001-r9 && git fetch origin main && git switch --detach origin/main
PY=apps/api/.venv/bin/python; PROFILE=marathon-dev
APPROVAL=infra/.tools/phase4-approval-r10.json
STATE=infra/.tools/phase4-execution-state-r10.json
# write APPROVAL with manifestSha256, reference P6-001-PHASE4-20261209-R10, approvedBy, approvedHead, gate production_aws
"$PY" infra/operations/p6-001/phase4_reconcile_r10.py
"$PY" infra/operations/p6-001/phase4_reconcile_r10.py --prepare-journal --profile "$PROFILE" --approval "$APPROVAL"
"$PY" infra/operations/p6-001/phase4_reconcile_r10.py --apply-trust --profile "$PROFILE" --approval "$APPROVAL"
```

Then continue the R9 runbook's stages using `APPROVAL`/`STATE` from R10: migrate (uploads
paused again), api, frontend, forwarding, activate, OTP, acceptance with
`infra/.tools/phase4-cleanup-r10.json`, then cleanup-permissions. Run one stage at a time
with fresh credentials, and stop at the first failure.

Removing `cleanup-permissions` deletes only the temporary `P6Phase4Release`. The trust
addition stays; removing it needs a separate decision.

## Limits and residual risk
All R9 and original limits still apply: $1 incremental usage, no fixed-cost increase,
at most six private tasks of 15 min or less (none used), one OTP challenge with up to
three SES submissions, and no rebuild or replay. Live migration, forwarding, OTP and
SES risks remain. Hosted Phase 4 activation is not complete.
