# Stage 3 deployment-readiness correction — 23 November 2026

## Checkout and scope

Work was performed only in `E:\marathon\marathon_photo_deploy` on
`chore/stage3-deployment-readiness`. Before edits, the working tree was clean and
HEAD, local `main` and `origin/main` all pointed to
`3e5cd125a9cb573002f2bd056f08a57e4a65f022`. This is the merged P3-023/P3-024
baseline. `AGENTS.md` was read before changes. No remote fetch was performed.

The uncommitted diff in `E:\marathon\marathon_photo_app_p3_015` was inspected
read-only as a reference. No old file was copied wholesale, and that checkout
was not modified. Its older dependency versions, task state and verification
results were not reused as current evidence.

The active user request authorizes these local corrections, not an AWS change,
release approval or publication. All changes remain uncommitted. No commit,
push, merge, PR creation, AWS operation, outbound message or live payment occurred.

## Changes

- `infra/lib/dev-stack.ts`: change both the RDS instance and parameter-group
  engine declarations from PostgreSQL 17.6 to 17.11. The parameter-group family
  remains `postgres17`; TLS/privacy parameters and the instance attachment remain.
- Remove the USD 150 `MonthlyBudget`, Budgets SNS publishing statement, retention
  setting and budget creation dependencies. Preserve the operational SNS topic,
  TLS policy, subscription, required private destination/approval parameters,
  retention and account/alarm-scoped CloudWatch publisher permission.
- `infra/lib/bootstrap-plan.ts`: remove all five budget-specific execution
  actions and the budget ARN grant. The derived execution boundary also loses
  those five actions. This corrects a permission left behind by the old patch.
- Update database and operational alert assertions, including the exact names of
  all seven alarms and the attached parameter group. Add a foundation/bootstrap
  regression forbidding budget resources, grants and boundary actions.
- Update root/infrastructure READMEs, the stack runbook, restricted bootstrap
  guidance, deployment checklist and `tasks/P3-002.yaml`. Remove stack-budget
  deployment/check/teardown instructions and require separately verified billing
  coverage. Correct current approval ownership to nabilazahraa where these
  deployment instructions still named the former owner. Historical evidence is
  preserved in the existing dated records.
- Correct the runbook's existing alarm count to seven and queue redrive count to
  20. Using its unchanged historical planning rates, seven alarms make the idle
  estimate USD 56.18 and the larger example USD 125.20. These are arithmetic
  corrections, not refreshed pricing or a spending approval.

## Verification

| Check | Result |
|---|---|
| Clean locked install | `npm.cmd ci --ignore-scripts --no-audit --no-fund` passed; no dependency or lockfile changes |
| Baseline infrastructure suite | 28/28 passed, zero skips/failures |
| Updated infrastructure suite | `npm.cmd test`: 29/29 passed, zero skips/failures; includes all 28 existing cases with updated expectations plus one new regression; strict TypeScript build passed |
| CDK synthesis | `npm.cmd run synth` passed with `--no-lookups --quiet`; 75 application resources |
| Bootstrap plan generation | `npm.cmd run bootstrap:plan` passed offline; 13 foundation resources (eight policies plus five monitoring resources), eight restricted bootstrap resources |
| Online security audit | `npm.cmd audit --audit-level=moderate --offline=false --registry=https://registry.npmjs.org --json`: exit 0, zero vulnerabilities at every severity |
| Template checks | Zero `AWS::Budgets::*` resources, budget actions, budget publisher grants or `MonthlyBudget` references across all three templates; RDS engine 17.11; attached `postgres17` parameter group; all seven alarms preserved |
| Semantic baseline comparison | Passed for complete application, foundation and bootstrap templates; only changes listed below |
| Whitespace | `git diff --check` passed |
| Repository checker | Initially failed on Windows CRLF checkout conversion; after the path-specific attributes fix below, `python scripts/check_repo.py` passes unchanged, exit 0 |
| Frozen integrity checks | All ten frozen worktree files now match their approved HEAD/index blobs and manifest hashes byte for byte, without normalization; the manifest and checker are unchanged |

The sandbox initially blocked Node test-runner child processes with `spawn EPERM`;
the standard suite passed after retry with process execution enabled. A new alarm
assertion initially used `DlqVisible`; it was corrected to the baseline's unchanged
`DeadLetterVisible`, then the complete suite passed. The first audit attempt was
network-blocked and produced no audit result; the authorized online retry above
is the reported audit. No offline audit result was used.

For both baseline and final synthesis, AWS credential variables were removed from
the child process, profile/config/credential paths pointed to nonexistent local
inputs, and EC2 metadata was disabled. No AWS bootstrap or deployment was run.

## Complete generated-template comparison

The baseline was rendered before edits in this checkout with the same locked
dependencies and saved under ignored `infra/.tools/stage3-baseline/`.

- Application: 76 → 75 resources. Only `MonthlyBudget` was removed. The only
  modified resources are `DatabaseB269D8BB` (engine version) and
  `AlertsPolicy425C338D` (Budgets publisher removed; CDK renumbers the remaining
  CloudWatch statement's Sid without changing its permissions). All other template
  content is identical, including parameters, conditions, rules and outputs.
- Foundation: 13 → 13 resources. Only `ExecutionPermissions3` and
  `ExecutionBoundary` change: remove the budget statement and its five derived
  ceiling actions. Every other property is identical, including external-access
  monitoring, own-account S3 conditions, cleanup permission principal and target
  conditions, scoped event-source mappings, boundaries and both PassRole hops.
- Restricted bootstrap: eight resources; byte-for-byte identical to baseline.
- All seven CloudWatch alarm resource objects are identical to baseline:
  `CleanupErrors`, `DatabaseCpu`, `DatabaseLowStorage`, `DeadLetterVisible`,
  `QueueAge`, `WorkerErrors`, `WorkerThrottles` (each has the
  `marathon-photo-dev-` prefix). Their thresholds, metrics and SNS actions remain.

| Final artifact | SHA-256 |
|---|---|
| `infra/cdk.out/MarathonPhotoDev.template.json` | `0065ef6580cb355bc76761b8492bedb8feae66ba2ea0a63d72bccde861da9e8a` |
| `infra/.tools/bootstrap-plan/foundation.json` | `460f3668b20ff43bcde7a584862a129b9744f16680a72fe459cb79f8b86233e6` |
| `infra/.tools/bootstrap-plan/bootstrap.json` | `a71c525a8331799f4486fe0ceb57ca2cc3bccfba9c3fb79818132b2c6a903814` |

Generated artifacts and `infra/.tools/stage3-verification.json` remain ignored.
Database/schema/migrations, API/web code, dependencies, CI and the frozen baseline
are unchanged. The comparison preserves the merged P3-023/P3-024 security fixes.

## Windows CRLF follow-up — 23 November 2026

The follow-up began in the same repository/branch at unchanged HEAD
`3e5cd125a9cb573002f2bd056f08a57e4a65f022`, preserving the existing ten modified
Stage 3 files and this untracked report. `AGENTS.md`, the checksum manifest and
this report were read before edits. The old P3-015 checkout was not accessed.

Root cause: system configuration `F:/Git/etc/gitconfig` sets `core.autocrlf=true`;
`core.eol` is unset. There were no repository `.gitattributes` rules or local
`info/attributes` overrides. Git reported `i/lf w/crlf` for all ten manifest
entries. Their approved Git/index blobs have LF endings and match every expected
SHA-256. Working-tree CRLF conversion changed their raw hashes even though Git
showed no SQL content changes. `scripts/check_repo.py` correctly hashes raw
`Path.read_bytes()` data without normalization, so its failure was valid.

Only two versioned paths are added/updated by this follow-up:

- New root `.gitattributes`: ten anchored, exact-path `-text` rules, one for each
  entry in `docs/database/baseline-sha256.json`. These disable Git line-ending
  conversion only for the frozen schema, SQL suites/fixture and their frozen
  README/Python runner. No global Git configuration or unrelated path is changed.
- This report: record the correction, successful re-verification and remaining
  gates. All other existing uncommitted Stage 3 files remain byte-identical to
  the hashes captured before this follow-up, including `tasks/P3-002.yaml`.

After validating every HEAD/index blob against the unchanged manifest and proving
that each working-tree difference was solely CRLF conversion, the ten checkout
files were restored directly from their approved Git blobs. No SQL or baseline
content was edited, no expected hash was changed, and the checker was neither
modified nor bypassed. Frozen paths have no Git diff and now show
`i/lf w/lf attr/-text`. The manifest's own working-tree bytes and the checker are
unchanged from the start of this follow-up. Git's checkout-filter output also
matched every approved blob with both `core.autocrlf=true` and `core.eol=crlf`
explicitly forced, verifying the rules independently of the machine default.
Finally, `git checkout-index --force --index --` with only the ten verified
manifest paths re-materialized those same approved bytes and refreshed their
cached checkout statistics. This cleared stale modified markers without staging
any content; the staged diff remains empty.

| Re-verification command/check | Result |
|---|---|
| `python scripts/check_repo.py` | Passed, exit 0; repository conventions, task YAML and frozen baseline |
| `git diff --check` | Passed, exit 0 |
| `npm test` from `infra/` | Passed, exit 0; 29/29 tests, zero failures/skips; strict TypeScript build passed |
| `npm run synth` | Passed, exit 0; 75 application resources |
| `npm run bootstrap:plan` | Passed, exit 0; 13 foundation resources, eight restricted bootstrap resources; offline only |
| `npm audit --audit-level=moderate --offline=false --registry=https://registry.npmjs.org --json` | Passed online, exit 0; zero vulnerabilities at every severity |
| Frozen byte verification | All ten working-tree files equal their HEAD and index blobs and approved SHA-256 values; manifest unchanged |
| Infrastructure preservation | All three regenerated templates match the SHA-256 values above byte for byte; PostgreSQL 17.11, zero budget resources, attached `postgres17` parameters and all seven unchanged alarms |
| Security/foundation/bootstrap preservation | Byte-identical templates preserve all P3-023/P3-024 fixes and exactly the previously documented Stage 3 delta; restricted bootstrap remains identical to merged-main baseline |
| File scope | Existing Stage 3 changes preserved; only `.gitattributes` and this report added/updated by this follow-up; frozen paths, checker, manifest, migrations, application code and infrastructure source have no new changes |

Node test-runner child processes and the online audit were run with the required
sandbox execution/network permissions. Synthesis used the same credential-free
environment described above. Generated verification evidence remains ignored
under `infra/.tools/crlf-verification/`; no AWS call, deployment, commit, push,
PR, merge, independent security approval or independent QA occurred.

## Remaining blockers

The CRLF repository-checker blocker is resolved. No local verification failure
remains before independent review or hosted CI. Those checks have not been
performed for this uncommitted delta, and their release gates remain open:

1. This uncommitted delta still requires independent security review/full QA,
   hosted CI and nabilazahraa's exact-head human approval. Implementer checks are
   not independent approval. No delegation was requested or performed.
2. Each foundation/bootstrap, asset/change-set, application deployment and
   outbound confirmation/delivery step needs its own `production_aws` decision.
   No AWS authority is inferred from authentication or this local correction.
3. Live RDS 17.11 orderability, migration/LOGIN/RLS/TLS/restore compatibility,
   effective IAM/network permissions, the cleanup AddPermission/PutTargets policy
   simulation, confirmed operational/security subscriptions and actual delivery
   remain unverified. Separately managed billing alerts must be verified too.
4. Existing P3-024 deployment limitations remain: browser uploads still need API
   UploadRole integration, HeadObject and preview-signing permissions; CORS has
   not been exercised against a deployed bucket. `UploadOrigin` remains opt-in
   and owner-supplied. The worker and cleanup function/schedule remain disabled;
   packaged runtime integration and activation need their existing review gates.

Local readiness checks do not establish deployment readiness or phase completion.

## Final review documentation fix and publication preparation - 23 November 2026

Follow-up scope: resolve F1 (Low) in the independent Stage 3 report. The repository
remains on `chore/stage3-deployment-readiness` at unchanged HEAD
`3e5cd125a9cb573002f2bd056f08a57e4a65f022`. All earlier sections are preserved as
historical evidence for their respective snapshots. The independent report's
original snapshot and PASS WITH FINDINGS verdict are not rewritten.

Only `tasks/P3-002.yaml` receives a status correction: the initial CRLF failure is
explicitly historical/superseded, followed by the current verified state. The
checker passes unchanged, and all ten frozen files match their approved raw
HEAD/index blobs and manifest hashes without normalization. Hosted CI and
exact-head human approval remain open. No other implementation change was made.
This report records the rerun; the existing independent review report records the
separate delta-review disposition. Those are the only three paths changed during
this follow-up. All pre-existing Stage 3 implementation changes are preserved.

| Requested verification | Final result |
|---|---|
| Root `python scripts/check_repo.py` | PASS, exit 0; repository conventions, task YAML and frozen raw baseline hashes |
| Root `git diff --check` | PASS, exit 0; only existing Git LF-to-CRLF notices for other text paths |
| `infra/`: `npm.cmd test` | PASS, exit 0; strict TypeScript build, 29/29 tests, zero failures/skips/cancellations |
| `infra/`: `npm.cmd run synth` | PASS, exit 0; credential-free `--no-lookups --quiet`, 75 application resources |
| `infra/`: `npm.cmd run bootstrap:plan` | PASS, exit 0; offline build/render, 13 foundation resources and eight restricted bootstrap resources |
| `infra/`: `npm.cmd audit --audit-level=moderate --offline=false --registry=https://registry.npmjs.org --json` | PASS online, exit 0; zero vulnerabilities at every severity |
| Generated artifacts and security preservation | PASS; all three templates are byte-identical to the independently reviewed final artifact hashes recorded above |
| Required template properties | PASS; PostgreSQL 17.11, attached `postgres17` parameter group, zero AWS Budget resources/grants/publishers and exactly seven unchanged CloudWatch alarms |
| Frozen files and unchanged contracts | PASS; all ten raw files equal HEAD/index/manifest; checker, manifest, schema/migrations, API/web contracts, dependency locks and CI are unchanged |

AWS credential/profile variables were removed from the synthesis child process,
credential/config paths pointed to a nonexistent local path, metadata was disabled
and CLI telemetry was disabled. Node/CDK child processes and the online audit used
the necessary sandbox permissions. The first output wrapper stopped on a Windows
console encoding error while printing test output; the corrected UTF-8 wrapper
reran the full sequence and recorded each successful exit status. There was no
application or infrastructure edit to resolve that wrapper error. CDK's existing
feature-flag notice remains unchanged and did not fail synthesis.

Ignored follow-up evidence is under `infra/.tools/stage3-final-review-fix/`:
the starting 13-path raw-byte manifest, before copies of the three documentation
paths, command exit statuses/logs and template preservation checks. The complete
templates retain all reviewed trust policies, IAM conditions, permissions
boundaries, deployment safeguards, alarms/SNS and P3-023/P3-024 fixes. No
database/API regression harness was rerun for this documentation-only correction;
no contract or executable source changed.

The local change is prepared for GitHub publication after the independent delta
disposition is recorded, when the user explicitly requests publication. Nothing
was staged, committed, pushed or published; no PR or merge occurred. No existing
AWS budget, database or other cloud resource was queried or modified. There is no
deployment or human approval. Hosted CI and nabilazahraa's exact-head approval
remain required after a future commit; all separately recorded `production_aws`
and live IAM/RDS/notification/billing requirements remain in force.
