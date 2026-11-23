# P3-005 follow-up (M1, M3) AI independent review and QA evidence

Recorded under the 22 November 2026 owner decision in [AGENTS.md](../../../AGENTS.md):
a fresh AI subagent that did not write or edit the change counts as its independent
review/QA. This record is evidence, not approval. Exact-head human approval remains with
nabilazahraa.

| Item | Value |
|---|---|
| Change | Follow-up to PR #16 (P3-005) closing review findings M1 and M3 ([P3-005.md](P3-005.md)) |
| Commits reviewed | `2de6cfd` (initial fix), `8b25faa`..`39572b7` (fixes for review F1/F2) |
| Reviewers | Fresh Claude subagents (Opus), read-only, 23 November 2026 |
| Verdict | Initial: PASS WITH FINDINGS (F1 Medium, F2 Low/Medium). Delta: PASS (both closed; one Low test gap, closed in `c7ad4f3`) |

## Changes

- **M1:** `worker/lambda_handler.py` rejects `MARATHON_WORKER_DSN` whenever
  `AWS_LAMBDA_FUNCTION_NAME` is set, and outside Lambda accepts only a loopback host with
  no query string (libpq `host`/`hostaddr`/`service` overrides). Deployed workers use the
  Secrets Manager path with `sslmode=verify-full`.
- **M3:** SQS `maxReceiveCount` 5 → 20. `reconcile_dead_letter` (runtime and pipeline,
  including validation and cleanup) exhausts a job as `transport_exhausted` only when its
  attempt budget is spent or its durable publication can no longer replay (dead-lettered
  or 5 sends); otherwise it leaves the job for the scoped recovery sweep. The DLQ queue
  policy denies `sqs:SendMessage` unless `aws:SourceArn` is the cleanup EventBridge rule.

## Reviewer prompts (summary)

Initial: review `git diff origin/main...2de6cfd` for M1 bypasses (query-parameter hosts,
sockets, parse quirks), recoverability of budgeted jobs after DLQ deletion (processing,
validation, cleanup; stranded states; loops; max_attempts), DLQ deny effects on redrive
and EventBridge delivery, and test quality. Delta: confirm F1/F2 closed in `2de6cfd..HEAD`.

## Findings

- **F1 Medium, fixed:** `_loopback_dsn` checked only the URL host; `?host=`, `?hostaddr=`,
  `?host=/tmp` and `?service=` overrode it. Fixed by rejecting any env DSN in Lambda and
  any query string; regression tests added.
- **F2 Low/Medium, fixed:** budgeted jobs whose publication had dead-lettered could stay
  queued forever. Fixed by the `replayable` check; regression test added in `c7ad4f3`.
- Info: a delayed DLQ copy arriving while the fifth send is still queued exhausts the job
  one delivery early; live leases are still respected. Accepted.

**Passed:** budget check uses `min(row max_attempts, worker max)`; live leases return retry;
terminal rows unchanged; expired validation/cleanup rows replay through the publication
branch; DLQ deny keeps SQS redrive and EventBridge delivery (rule ARN plus CDK allow);
tests not weakened (dead-letter assertions now spend the budget first).

## QA

Full `scripts/db.py test` harness on `8b25faa` (23 November 2026): passed, 1630 tests,
72 subtests, 2 authorized-only skips, 1660 s. `39572b7` only matches an override signature;
`c7ad4f3` only adds a regression test (run by hosted CI). Ruff, mypy --strict, check_repo
and infra `npm test` (24 passed) pass.
