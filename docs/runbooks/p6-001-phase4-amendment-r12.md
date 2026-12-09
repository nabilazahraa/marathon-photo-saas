# R12: record the verified R11 migration and keep stage credentials alive

## What happened under R11
R11 ran on 9 December 2026 under `P6-001-PHASE4-20261209-R11`. `--prepare-journal`
and `--verify-trust` succeeded: nabila-admin assumed the operator role, and nothing was
written. The first `migrate` run then:
1. Assumed the operator role at 10:18:11Z.
2. Launched exactly one private migration task at 10:19:12Z: RunTask event
   `c4c16db9-4316-4edd-a085-7cda26a03d52`, task
   `…/marathon-photo-dev/12d1c69fe9944975b198774435cf75d8`, task definition rev 4.
3. The task exited 0 after about 31 s. Its log stream holds exactly one completion
   record, and every field is true: `migration_committed`, `setup_committed`,
   `catalog_verified`, `cleanup_completed`, `temporary_login_disabled`,
   `authority_restored`. These are the launcher's own success criteria.
4. The launcher then aborted at `credentials.export`
   (`fresh_private_credentials_required`) before recording the stage.

The R11 journal (raw SHA-256
`44032975a0f6b4a10c89538d0bab0dcd7515568bf43a4f366a4c21aa8a1c81e2`) holds
`attempting: migrate`, that failure, `privateRuns: 1` and the task receipt. A rerun is
blocked by design. The existing recovery path offers only rollback-only.

The database now has the Phase 4 schema. The API is still on rev 3 and SES sending is
still disabled. Keep uploads paused until the api stage completes.

## Root cause
- `aws login` issues 15-minute credentials. The CLI renews them at about 300 s left
  (measured: 306 s left at 10:32:35Z, then 899 s at 10:33:01Z).
- The launcher's refreshing base session used botocore's default 600 s mandatory
  refresh. Every refresh must pass `metadata()`'s >600 s check.
- Between 600 s and 300 s, the CLI still returns the old credentials, so a mandatory
  refresh failed and aborted the stage. A stage therefore had about 5 usable minutes,
  and slower stages (api, forwarding, activate) would abort partway through.
- `operator_session()` also exported a second time, mid-stage.

## Change
- **`phase4_credentials.py`** (exact patch):
  - The base session's mandatory refresh floor is 120 s.
  - Between 600 s and 120 s, a failed refresh keeps the current, still-valid
    credentials (botocore's advisory refresh) instead of aborting.
  - Every credential the launcher adopts still passes the unchanged >600 s check. The
    CLI's renewal at about 300 s leaves 180 s of margin. Below 120 s, a failed refresh
    still aborts.
  - A refresh must return the same caller ARN as the stage's first export. A mid-stage
    login as anyone else is never adopted.
  - The floor applies only to the base session. A directly configured operator profile
    keeps the default 600 s.
- **`phase4_deploy.py` and `phase4_contract.py`** (exact patches): one checked base
  session per stage, at the start, before the stage is marked as attempted.
  `operator_session()` reuses it instead of exporting again mid-stage. The contract
  wrapper, which is what `phase4_deploy` imports, passes it through.
- **`phase4_reconcile_r7.py`:** only the two R12 dispatch insertions.
- **Tests:** `test_phase4_release_r3.py`'s `refreshing()` stub accepts the new
  optional argument, and R11's manifest checks move to R11's merged head.
- **Unchanged:** the manifest apart from `filesSha256`/`amendmentR12`, the diagnostics
  allowlist, IAM, artifacts, stacks and budgets.

## Recovery (`phase4_reconcile_r12.py --prepare-journal`)
- **Journal checks:** authenticates the exact R11 journal and approval bytes. It
  rechecks R11 (and through it R10 and R9) against the R11 manifest from Git. It
  requires exactly this migrate abort: one private run, this task, migrate mode and the
  trust verified.
- **Read-only live preflight:**
  - exactly one RunTask since 04:30Z: this event, the operator session, this task, rev 4
  - the task, if ECS still lists it: STOPPED with exit 0. If ECS has dropped it after
    about an hour: `MISSING`. Exit 0 then rests on the direct observation recorded
    above and bound in `amendmentR12.observedExitCode`. The completion record is the
    task's last step.
  - the log stream holds exactly the bound completion record. Every page is read.
  - the service is still on rev 3, the R9 grant is unchanged, and the trust means the
    same
  - the launcher's own post-stage `pipeline()` check passes
- **New journal:** exclusively creates `phase4-execution-state-r12.json`, applying
  exactly the launcher's success bookkeeping: `migrate` is appended to `completed`, and
  `attempting` and `failure` are cleared. Nothing is rerun, and all history and receipts
  are kept.
- **Later stages** bind to R12 through the R7 dispatch, with the embedded R11 checks.

## Preparation evidence (9 December 2026, read-only)
The production-code dry run used the real `DiagnosticSession`, the `shaheer` profile
for reads, and the real R11 journal. Authentication, the R11/R10/R9 chain, every live
check and `pipeline()` passed. The R12 write was intercepted, and every existing file
was unchanged. The resulting state is `completed` through migrate, and the only change
is `reconciliationR12` added with `attempting` and `failure` removed.

## After R12 approval, merge, green post-merge CI and the R12 production_aws decision
The decision `P6-001-PHASE4-20261209-R12` must name 089296488629/us-east-1, the approved
head and the R12 manifest SHA-256. Merge with a merge commit. Each stage start needs
credentials with more than 600 s left: start a stage within about 5 minutes of
`aws login` or of a CLI renewal.

```bash
set -euo pipefail
cd ~/code/mp-P6-001-r9 && git fetch origin main && git switch --detach origin/main
PY=apps/api/.venv/bin/python; PROFILE=marathon-dev
APPROVAL=infra/.tools/phase4-approval-r12.json
STATE=infra/.tools/phase4-execution-state-r12.json
# write APPROVAL with manifestSha256, reference P6-001-PHASE4-20261209-R12, approvedBy, approvedHead, gate production_aws
"$PY" infra/operations/p6-001/phase4_reconcile_r12.py
"$PY" infra/operations/p6-001/phase4_reconcile_r12.py --prepare-journal --profile "$PROFILE" --approval "$APPROVAL"
"$PY" infra/operations/p6-001/phase4_deploy.py --execute --profile "$PROFILE" --approval "$APPROVAL" --state "$STATE" --stage api
```

Then continue with frontend, forwarding, activate, OTP, acceptance with
`infra/.tools/phase4-cleanup-r12.json`, and cleanup-permissions. Run one stage at a
time, and stop at the first failure.

## Limits and residual risk
All earlier limits still apply: $1 incremental usage, no fixed-cost increase, at most
six private tasks of 15 min or less (one used), one OTP challenge with up to three SES
submissions, and no rebuild or replay.

If the CLI cannot renew (for example, the aws login session ends), a stage still aborts
below 120 s, possibly partway through, and stops readback-only. Live forwarding, OTP and
SES risks remain. Hosted Phase 4 activation is not complete.
