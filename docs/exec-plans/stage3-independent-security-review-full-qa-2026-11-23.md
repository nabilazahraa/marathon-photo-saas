# Stage 3 independent security review and full applicable QA

Date: 23 November 2026 (Asia/Karachi). Reviewer: independent Codex AI session,
acting as security reviewer and QA engineer; this session did not implement the
reviewed changes. No delegation was used.

**Overall verdict: PASS WITH FINDINGS.** No Critical, High or Medium finding.
One Low documentation finding and one Informational attributes observation.
The reviewed snapshot is safe to proceed to GitHub PR review. This is independent
review evidence, not final human approval, permission to publish, authorization to
change AWS, or a declaration of deployment/phase completion.

## Reviewed snapshot and independence

- Repository: `E:\marathon\marathon_photo_deploy`.
- Branch: `chore/stage3-deployment-readiness`.
- HEAD/baseline: `3e5cd125a9cb573002f2bd056f08a57e4a65f022`.
- Scope: all ten tracked files changed against HEAD, plus both untracked files
  present at review start. The index had no staged changes.
- Snapshot identifier: `dc8dd460f6c94087accb22bb4d13a17d2d1a281604dc81319da4246c93065037`.
  This is SHA-256 of UTF-8 JSON for the manifest entries below, sorted by path;
  each entry contains `path`, `sha256`, and integer `bytes`, serialized using
  `sort_keys=True` and `separators=(',', ':')`. Hashes cover raw worktree bytes.
- This report is the only additional unignored file created by the reviewer and
  is excluded from its own reviewed snapshot. Ignored build/test evidence was
  generated under `infra/.tools/independent-stage3-review/`, `infra/dist/`,
  `infra/cdk.out/` and the existing bootstrap-plan output directory.
- Read `AGENTS.md`, P3-002/P3-023/P3-024 task records, Phase 3 governance, the
  implementation report, deployment/bootstrap runbooks, prior P3-023/P3-024 review
  evidence, all scoped diffs and both untracked files. Independently extracted
  baseline infrastructure files with `git show` into an ignored directory; did
  not reuse the implementer's baseline render as independent evidence.
- No application, infrastructure source, task record, frozen file, manifest,
  checker, dependency lockfile, Git index or Git configuration was edited. No
  commit, push, PR, merge, AWS API operation, outbound message or payment occurred.

| Reviewed path | Bytes | Raw SHA-256 |
|---|---:|---|
| `.gitattributes` | 602 | `d52bb7fe073a4bd7405e24a465436be0141118c5352b8dbabb19cdeab72c1af0` |
| `README.md` | 20776 | `c3ba324d21d4d31a9270f0accde91fe518c91d2968fe2a540a0f79779779f5ee` |
| `docs/architecture/dev-aws-stack.md` | 25156 | `c422d0516bbb8c9d099658105f03178d087703f63c73a38ac243439b6a973d25` |
| `docs/architecture/p3-002-bootstrap-security.md` | 16069 | `5b2eaa5964f9c51ea2464fbbf30f10a0ccf17bc3d8feab2666675185410e8135` |
| `docs/exec-plans/p3-002-deployment-readiness.md` | 14442 | `f6eda3cd35ed777a62e282afe430575c7aa25e3bd8b245c1276c5ac968c44281` |
| `docs/exec-plans/stage3-deployment-readiness-2026-11-23.md` | 12985 | `99b59a0982ea056191cdac852bcc02db121f4c74a46b9bea92206cbce994ad84` |
| `infra/README.md` | 5004 | `ff34557ee3cfd459947d81f37082c532b225ebfe6e12a1e88de778ae29023694` |
| `infra/lib/bootstrap-plan.ts` | 25190 | `78df5a15dc253986a03621791fd1696af89a8b1d9612524be0787cc875a5cfd1` |
| `infra/lib/dev-stack.ts` | 24891 | `5cd10e462afcd03d3c6d64d416f4ef983b5e7204c763ed02a32146df4105c1ae` |
| `infra/test/bootstrap-plan.test.ts` | 17916 | `5421b8cc4d62226223be347bea4b98e4546f938a5b35589dbe725628e5d2570e` |
| `infra/test/dev-stack.test.ts` | 23575 | `6df519e98185374d1498ff7dc460345b9e6d1654e3743c1f05b4eed33cb65362` |
| `tasks/P3-002.yaml` | 16681 | `69ce9fd4891e465e4455c3e4b4fd8900af86776dcb1de168892de7d13b119b94` |

## Findings

### F1 — Low: task evidence still describes the resolved CRLF failure as current

Affected location: `tasks/P3-002.yaml:62` (new evidence entry).
Related correct record: `docs/exec-plans/stage3-deployment-readiness-2026-11-23.md:145-154`.

The task says the repository checker "fails" and describes equality only after
CRLF normalization. The final reviewed files instead equal their approved blobs
and manifest hashes without normalization, and the checker passes. The entry is
dated the same day without identifying itself as the initial, superseded result.
This can mislead review/release coordination about whether the integrity blocker
is still open. No integrity bypass or runtime defect was found.

Recommended fix in a separate implementation session: identify this entry as the
initial pre-correction result and append/link the final raw-byte verification and
resolved blocker. Preserve historical evidence and outstanding hosted-CI/human
approval gates. This documentation correction need not block PR review.

### I1 — Informational: `-text` deliberately preserves bytes on check-in too

Affected locations: `.gitattributes:3-12`; integrity enforcement at
`scripts/check_repo.py:38-42` (unchanged).

All ten rules are anchored exact paths and match exactly the checksum manifest's
ten entries. `-text` disables Git end-of-line conversion on both checkout and
check-in. It does not set `-diff` or `-merge`, so the existing textual diff and
merge behavior remains available. This matches the
[Git attributes specification](https://git-scm.com/docs/gitattributes).

Expected tradeoff: an editor can still introduce CRLF, and Git will preserve that
change rather than normalize it away. The unchanged raw-byte checker rejects it;
there is no weakening of the frozen-file invariant. Existing CRLF worktrees may
need a verified, targeted re-materialization after adopting the attributes;
attributes alone are not a repair of arbitrary existing on-disk contents. The
current reviewed worktree has already been repaired and verifies exactly.

Recommendation: retain the narrow rules and mandatory raw-hash CI check. If
documenting recovery for other existing Windows clones, require inspection and
verification of approved blobs first; avoid blanket normalization or overwriting
unreviewed local edits. No code fix is required for this observation.

## Security and deployment review results

| Requested check | Independent disposition |
|---|---|
| PostgreSQL version and parameter group | PASS. `infra/lib/dev-stack.ts:141` and `:148` both declare `PostgresEngineVersion.of('17.11', '17')`. Synthesized DB instance has `Engine=postgres`, `EngineVersion=17.11`, and references the single `postgres17` parameter group. A parameter group has a major-version family, not a separate minor-version field. Its TLS/privacy parameters are unchanged. |
| Remove all USD 150 budget infrastructure | PASS. No `AWS::Budgets::*`, `budgets:` grant, `budgets.amazonaws.com` publisher, budget ARN or `MonthlyBudget` reference remains in any of the three generated templates. Source removal includes resource retention and both budget dependencies, not operational SNS retention. |
| Preserve operational notifications | PASS for configuration. `infra/lib/dev-stack.ts:335-364` retains the topic, TLS policy, NoEcho email parameter, approval reference, retained subscription and same-account/alarm-prefix-scoped CloudWatch publish grant. All seven complete alarm resources are identical to baseline and target the operational topic. Actual delivery remains a live deployment requirement. |
| IAM/trust/boundary restrictions | PASS for preservation. Application IAM resources and bootstrap template are unchanged. Foundation changes remove exactly five budget actions and their budget resource statement. No new allow, broader resource, weaker condition, changed trust or boundary mutation was generated. Existing exact operator trust, disabled lookup/image roles, two restricted PassRole hops, bounded runtime roles, private encrypted/versioned bootstrap bucket and retained transport policies remain. |
| P3-023 grant narrowing | PASS for preservation. Migration 0016, Alembic runner, database startup verification and all API/database tests are unchanged against HEAD. Inspected the worker consent/enrollment/match revocations, worker `UPDATE(processing_status)` exception, app publication/batch/review column grants and AI-config revocations. No schema or API contract is altered by this delta. |
| P3-024 security fixes | PASS for preservation. Fresh templates preserve foundation-owned Access Analyzer/EventBridge/SNS monitoring and explicit execution-role denies; all four runtime S3 statements retain `s3:ResourceAccount`. Cleanup AddPermission is pinned to EventBridge; PutTargets retains `ForAllValues:ArnEquals` plus `Null: false`. Optional exact-origin originals-only CORS and needed CORS grants remain. Checksum/length signing and 40 MP/JPEG scan/segment/FF00 defenses and their regression tests are unchanged in API/web files. |
| Frozen integrity on Windows | PASS. All ten worktree files equal HEAD, index and approved raw SHA-256 values; 30 forced checkout-filter cases preserve them; every in-memory CRLF mutation is rejected by the actual unchanged checker. |
| Scope and unrelated changes | PASS apart from F1. No database, migration, API/web, dependency, CI, checker or checksum-manifest diff. Documentation changes concern this correction, current ownership, existing alarm/redrive counts and explicitly historical cost arithmetic. No new real data or credentials were introduced. |
| Foundation/bootstrap consistency | PASS. Independent full-template comparison has exactly the expected deltas below; parameters, conditions, rules and outputs are otherwise identical. |
| New AWS deployment blockers | None identified in this source/template delta. Public AWS documentation confirms RDS 17.11 exists; it does not establish current account/region/class orderability or effective deployment permissions. Existing live checks and owner approvals remain mandatory. |

AWS announced RDS PostgreSQL 17.11 support on 25 August 2026; the
[AWS announcement](https://aws.amazon.com/about-aws/whats-new/2026/08/amazon-rds-postgresql-18-6-17-11-16-15-15-19-14-24/)
and [RDS release notes](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-versions.html)
were checked independently. No AWS account/API query was made.

## Independent QA results

Environment: Windows PowerShell; Node `v24.14.1`; npm `11.11.0`. Current locked
dependency versions were inspected with `npm.cmd ls --all --prefix infra`, which
passed with no missing/invalid dependencies. Package and lockfile have no HEAD
diff. A clean dependency reinstall was not performed in this review.

| Check actually run | Result |
|---|---|
| Root `python scripts/check_repo.py` | PASS, exit 0: repository conventions, task YAML, Python syntax and frozen raw hashes |
| `infra/`: `npm.cmd test` | PASS, exit 0: strict TypeScript build and **29/29 tests**, zero skips/failures |
| `infra/`: `npm.cmd run synth` | PASS, exit 0: credential-free `cdk synth --no-lookups --quiet`, **75 resources** |
| `infra/`: `npm.cmd run bootstrap:plan` | PASS, exit 0: offline build/render, **13 foundation resources and 8 bootstrap resources** |
| `infra/`: `npm.cmd audit --audit-level=moderate --offline=false --registry=https://registry.npmjs.org --json` | PASS online, exit 0: **zero vulnerabilities**, including zero Moderate/High/Critical |
| Fresh HEAD extraction: `npm.cmd test` | PASS, exit 0: baseline strict build and **28/28 tests**, zero skips/failures |
| Fresh HEAD extraction: synth and bootstrap-plan scripts | PASS, exit 0: independent baseline render used for complete comparison |
| Complete generated-template assertions | PASS: only permitted resource/property changes; no other resource or non-resource template changes |
| Application requirements | PASS: **zero budget resources**, **PostgreSQL 17.11**, attached **postgres17** group, **exactly seven alarms** |
| Ten frozen files | PASS: worktree = index = HEAD = manifest digest for every file, without normalization |
| Forced checkout-filter probes | PASS: all ten paths with each `core.autocrlf=true/false/input`, forcing `core.eol=crlf` (**30 cases**), preserve approved bytes |
| Actual-checker fault injection | PASS: monkeypatched `Path.read_bytes` in memory to return CRLF for each frozen path in turn; all **10 cases** raise the exact `Frozen file changed` assertion; no frozen file was edited |
| Git attributes and check-in probes | PASS: exact manifest coverage, `text=unset`, `diff`/`merge` unspecified; CRLF input yields a different Git object hash and manifest digest |
| `git diff --check` | PASS, exit 0; Git's LF-to-CRLF notices for unrelated text paths are warnings, not whitespace failures |
| Both reviewed untracked files | PASS: separately checked no trailing whitespace and final newline |
| Unchanged contract paths | PASS: `git diff HEAD --` empty for `db/`, `apps/`, `.github/`, checker, manifest and infrastructure package/lockfile |

The initial sandboxed test attempt built TypeScript but its Node child processes
failed with `spawn EPERM`; no tests ran in that attempt. The permitted retry above
ran all 29 cases successfully. Synthesis and baseline comparison ran with AWS
credential/profile variables removed, configuration/credential paths redirected to
a nonexistent local path, and EC2 metadata disabled. Bootstrap-plan generation
reads only the pinned local CDK bootstrap contract. CDK reported unconfigured
feature flags on both baseline and final renders; synthesis still passed. No new
feature flag behavior was introduced.

Database/API regression execution was not applicable to a changed contract:
there are no changes to migrations, grants, API/web implementation, schemas,
contracts, drivers, or runtime environment settings. Their preservation was
verified against the requested HEAD. No API pytest or real-PostgreSQL harness was
run, and no mocked database substitute was used. The infrastructure minor-version
change still requires real RDS 17.11 migration/LOGIN/RLS/TLS/restore validation
before activation; this report does not claim that live compatibility evidence.
Hosted CI, live IAM simulation, CloudFormation execution and SNS delivery were
not run by this review.

## Complete independent generated-template comparison

The reviewer rendered both the requested HEAD and the reviewed source using the
same installed pinned dependency tree. Baseline extraction and comparison evidence
are ignored under `infra/.tools/independent-stage3-review/`.

- Application **76 to 75 resources**: remove only `MonthlyBudget`; update only
  `DatabaseB269D8BB.Properties.EngineVersion` from `17.6` to `17.11`; remove only
  the Budgets publishing statement from `AlertsPolicy425C338D` and renumber the
  unchanged CloudWatch statement Sid from `2` to `1`.
- Foundation **13 to 13 resources**: `ExecutionPermissions3` loses only its
  `Budget` statement (`ModifyBudget`, `ViewBudget`, `TagResource`, `UntagResource`,
  `ListTagsForResource` and the exact budget ARN). `ExecutionBoundary` loses only
  those five service actions. Every other property is identical.
- Restricted bootstrap **8 to 8 resources**: byte-for-byte identical to HEAD.
- All seven complete CloudWatch alarm resources are identical to HEAD:
  `CleanupErrors`, `DatabaseCpu`, `DatabaseLowStorage`, `DeadLetterVisible`,
  `QueueAge`, `WorkerErrors`, `WorkerThrottles`, each prefixed `marathon-photo-dev-`.
- All non-resource content of all three templates is identical to HEAD.

| Fresh final artifact | SHA-256 |
|---|---|
| `infra/cdk.out/MarathonPhotoDev.template.json` | `0065ef6580cb355bc76761b8492bedb8feae66ba2ea0a63d72bccde861da9e8a` |
| `infra/.tools/bootstrap-plan/foundation.json` | `460f3668b20ff43bcde7a584862a129b9744f16680a72fe459cb79f8b86233e6` |
| `infra/.tools/bootstrap-plan/bootstrap.json` | `a71c525a8331799f4486fe0ceb57ca2cc3bccfba9c3fb79818132b2c6a903814` |

## Outstanding release and deployment requirements

1. A future published commit needs green required hosted CI and nabilazahraa's
   final human approval referencing that exact head SHA. This report identifies
   an uncommitted snapshot; the baseline SHA is not the new change's approved head.
   Substantive fixes after this review need corresponding independent review/QA.
2. Record separate `production_aws` owner decisions for foundation, restricted
   bootstrap, assets/change-set preparation, application deployment and outbound
   confirmation/delivery steps. Verify the approved account, `us-east-1`, exact
   operator trust, template hashes, resource scope, costs and notification inputs.
3. Check live RDS 17.11 `db.t4g.micro` orderability and capacity, existing RDS
   service-linked role, effective policies/boundaries, tag-on-create and rollback,
   network permissions, retained-resource/name conflicts and analyzer availability.
   Confirm cleanup AddPermission/PutTargets conditions with the IAM policy simulator
   and review trust/resource-policy diffs in every change set. Existing external
   access monitoring is detective; boundaries do not constrain role trust.
4. Approve and privately supply operational/security alert destinations; obtain
   authorized SNS confirmations and actual operational/security finding delivery
   evidence. Separately verified billing alerts must cover initial confirmation
   and ongoing/retained-resource charges. Seven operational alarms do not replace
   account-spend monitoring. Removal here assumes the documented undeployed stack;
   reconcile any unexpected existing/retained budget before a future update.
5. Validate unchanged schema/migrations and least-privilege LOGINs under real RDS
   17.11, including active-membership/RLS, TLS, grants/startup checks and restore.
   Keep worker, event-source mapping and cleanup function/schedule disabled until
   their packaging, bootstrap and activation evidence/decisions exist.
6. Browser uploads still need API UploadRole integration, originals HeadObject
   and preview-signing permissions; no API compute is supplied here. Supply an
   owner-approved UploadOrigin only when appropriate and exercise deployed CORS
   under its existing gates. Real participant data, biometrics, payments and
   retention/deletion approvals remain separate.

## Reviewer assignment retained for evidence

User assignment: independent security reviewer and QA engineer who did not
implement the change; repository/branch as above; review every uncommitted and
untracked change against `3e5cd125a9cb573002f2bd056f08a57e4a65f022`. Read AGENTS,
relevant Phase 3 tasks and the 23 November Stage 3 deployment-readiness report.
Verify both PostgreSQL declarations, complete USD 150 budget removal, functional
operational alarms/SNS, IAM/trust/boundaries/safeguards, P3-023/P3-024 preservation,
exact frozen Windows bytes and `-text` consequences, bounded scope, consistent
foundation/bootstrap artifacts and absence of new deployment blockers. Run the
repository checker, infrastructure build/all tests, CDK synthesis, restricted
bootstrap-plan generation, online dependency security audit and whitespace checks;
run relevant database/API checks if their contracts change. Assert zero synthesized
AWS Budget resources, PostgreSQL 17.11 and exactly seven alarms. Return a ranked
verdict/findings with exact paths/lines, explanations/fixes, independent results,
PR-review disposition and remaining deployment requirements; save this report in
`docs/exec-plans/` with snapshot and baseline identity. Restrictions: read-only
review; no application/infrastructure edits, commit, push, PR, merge, AWS changes
or self-approval; report fixes for a separate implementation session.


## Independent documentation delta review - 23 November 2026

Date: 23 November 2026 (Asia/Karachi). Reviewer: fresh independent Codex AI
security reviewer/QA, task `/root/stage3_delta_review`. This reviewer did not
write or edit the task correction or implementation verification evidence. This
is the separately requested AI delta review, not final human approval.

**Delta verdict: PASS. F1 (Low) is closed for the reviewed documentation delta;
no new finding. I1 remains Informational.** The original PASS WITH FINDINGS
snapshot, findings and full applicable QA above remain historical evidence and
have not been rewritten. This appendix supports preparation for GitHub review
when publication is explicitly requested; it authorizes no publication or AWS
operation and declares no deployment readiness or phase completion.

### Exact review identity and scope

- Repository: `E:\marathon\marathon_photo_deploy`.
- Branch independently verified: `chore/stage3-deployment-readiness`.
- Unchanged HEAD independently verified:
  `3e5cd125a9cb573002f2bd056f08a57e4a65f022`.
- Compared only the follow-up against saved raw BEFORE bytes under
  `infra/.tools/stage3-final-review-fix/before/`, the starting 13-path manifest
  `before.json`, and final reviewed inputs `delta-review-input.json`.
- Task input: `tasks/P3-002.yaml`, **17415 bytes**, raw SHA-256
  `e888c794bd918ef932970844976d8d0f63ca206c8a7bba2853e00a16b56d743b`.
- Verification-report input:
  `docs/exec-plans/stage3-deployment-readiness-2026-11-23.md`, **17145 bytes**,
  raw SHA-256
  `795c58e099c00827f4a8ee3dbb7aea8b597b80ee1d7688d3c809c5b2b138e1ef`.
- Original independent report before this appendix: **19467 bytes**, raw SHA-256
  `67a22d0bf07080c40e04fdb3a97a5e74e6376f5a4264eea32e6b228734693726`.
  It equalled its saved BEFORE copy exactly; these bytes remain the exact prefix.
- Before appending, only the task and verification report differed from the
  13-path starting manifest. All ten other paths besides those two and this
  independent report remain byte-identical to that manifest. No implementation,
  infrastructure source/test, attributes, dependency, schema, application,
  contract, CI or approval/release-gate change is introduced by this delta.

### Findings and evidence

F1 is resolved at `tasks/P3-002.yaml:62-63`: the original failure and normalized
comparison remain recorded as the explicitly historical, superseded initial
result. The added current entry records the unchanged checker passing and all
ten frozen files equalling approved raw HEAD/index/manifest bytes without
normalization, links this independent report and retains hosted CI and exact-head
human approval requirements. This changes verification evidence only; task
status, security decisions and release gates are not changed.

The verification report's original 12985 bytes are an exact prefix of its final
17145 bytes. Its appended final section faithfully separates the historical
snapshot, final implementer rerun and independent delta disposition, and retains
publication, CI, human and AWS restrictions. No historical report section was
removed or rewritten. The original independent report was unchanged before this
review and receives only this appendix.

Checks actually performed by this reviewer:

| Independent check | Result |
|---|---|
| `python scripts/check_repo.py` | PASS, exit 0; repository conventions, task YAML and frozen v0.2 raw integrity |
| `git diff --check` | PASS, exit 0; existing LF-to-CRLF notices are warnings only |
| Raw task/report input hashes and byte counts | PASS; match both final input manifest entries above |
| Full follow-up task diff and report prefix comparison | PASS; only historical/current evidence correction and appended verification section |
| Starting-manifest preservation | PASS; all ten other paths remain exact; original independent report exact before appendix |
| Frozen-file verification | PASS; independently compared all ten raw files to HEAD, index and manifest hashes without normalization |
| Contract/index preservation | PASS; no staged diff; HEAD diff empty for `db/`, `apps/`, `.github/`, checker, manifest and infra package/lockfile |
| Current generated templates | PASS; raw hashes match all three original independently reviewed final artifacts |
| Required application properties | PASS; 75 resources, PostgreSQL 17.11, single attached `postgres17` group and exactly seven CloudWatch alarms |
| Budget absence | PASS across all three templates; zero `AWS::Budgets::*`, budget actions/ARNs/publishers or `MonthlyBudget` references |
| Foundation/bootstrap counts | PASS; 13 foundation and eight restricted bootstrap resources |

Current artifact hashes independently calculated:

| Artifact | Raw SHA-256 |
|---|---|
| `infra/cdk.out/MarathonPhotoDev.template.json` | `0065ef6580cb355bc76761b8492bedb8feae66ba2ea0a63d72bccde861da9e8a` |
| `infra/.tools/bootstrap-plan/foundation.json` | `460f3668b20ff43bcde7a584862a129b9744f16680a72fe459cb79f8b86233e6` |
| `infra/.tools/bootstrap-plan/bootstrap.json` | `a71c525a8331799f4486fe0ceb57ca2cc3bccfba9c3fb79818132b2c6a903814` |

All seven alarm names are preserved: `marathon-photo-dev-` plus `CleanupErrors`,
`DatabaseCpu`, `DatabaseLowStorage`, `DeadLetterVisible`, `QueueAge`,
`WorkerErrors` and `WorkerThrottles`. Exact template equality preserves the full
previously reviewed IAM/trust/boundary/SNS and P3-023/P3-024 configuration; this
review does not independently re-execute effective cloud policy behavior.

Implementer rerun evidence inspected, distinct from this reviewer's actual runs:
`commands.json` records exit 0 for test, synth and bootstrap-plan; `test.log`
records strict TypeScript build and 29 passes, zero failures/skips/cancellations;
`synth.log` records `cdk synth --no-lookups --quiet` with the existing non-failing
feature-flag notice; `bootstrap-plan.log` records build and local-only rendering
with no AWS calls. `preservation.json` agrees with the independently calculated
artifact hashes/counts. The parent additionally supplied its actual online audit
tool evidence (exec_command chunk `473328`):
`npm.cmd audit --audit-level=moderate --offline=false --registry=https://registry.npmjs.org --json`,
exit 0, auditReportVersion 2, empty vulnerabilities and zero info/low/moderate/high/
critical/total vulnerability counts. That audit output is parent-provided tool
evidence, not a new independent audit run or an audit log in this directory.
This reviewer did not rerun infra tests, synthesis, bootstrap-plan generation,
online audit or a database/API harness for this documentation-only delta.

I1 is retained unchanged: narrow `-text` rules deliberately preserve check-in
bytes too; editors may introduce CRLF and the mandatory unchanged raw-byte checker
must reject it. No fix or weakening is introduced here.

### Publication and remaining requirements

The documentation correction is ready to accompany the previously reviewed
Stage 3 change for GitHub review when the user explicitly requests publication.
No commit, stage, push, PR, merge, AWS operation or human approval occurred in
this review. Required hosted CI remains outstanding; nabilazahraa must approve
the exact future committed head after required evidence exists. The current
baseline HEAD is not an approved head for the uncommitted change.

All original release/deployment requirements remain: separate owner
`production_aws` decisions before foundation/bootstrap, assets/change-set,
application deployment and outbound confirmation/delivery; live RDS 17.11
orderability and real migration/LOGIN/RLS/TLS/restore validation; effective
IAM/network/cleanup policy simulation and change-set review; privately approved
notification destinations and confirmed operational/security delivery; separately
verified billing coverage; existing upload/CORS integration and disabled runtime
activation gates. Real participant data, biometrics, payments and retention/
deletion approvals remain separate. This AI review supplies none of those owner
or live-environment approvals.

### Delta reviewer assignment retained verbatim

> You are a fresh independent AI security reviewer/QA for a documentation-only Stage 3 follow-up in E:\marathon\marathon_photo_deploy. You did not write/edit the task correction or verification evidence. User explicitly requested obtaining an independent delta review if required; record your own disposition. Read AGENTS.md and both docs/exec-plans/stage3-deployment-readiness-2026-11-23.md and docs/exec-plans/stage3-independent-security-review-full-qa-2026-11-23.md. Branch must be chore/stage3-deployment-readiness, unchanged HEAD 3e5cd125a9cb573002f2bd056f08a57e4a65f022. Review ONLY follow-up delta against saved BEFORE bytes in infra/.tools/stage3-final-review-fix/before/ (not the entire pre-existing Stage 3 diff): tasks/P3-002.yaml historical/current-status correction near lines 62-63, plus appended final verification section of Stage 3 verification report. Starting 13-path hashes: infra/.tools/stage3-final-review-fix/before.json; reviewed final task/report hashes: delta-review-input.json in same directory. Verify F1 Low is resolved, history preserved, no implementation/source or approval/release gate changes, and all original non-doc files remain byte-identical to starting manifest. Independently run python scripts/check_repo.py and git diff --check, inspect recorded commands.json/test.log/synth.log/bootstrap-plan.log, and independently check current generated template hashes match the original independent review report, with 17.11, postgres17, zero budgets and exactly seven alarms. No need to repeat all infra tests or online audit for a docs-only delta; distinguish your actual runs from implementer rerun evidence. User restrictions: no AWS operations, no commit/stage/push/PR/merge, no application/infrastructure/task/verification-report edits, no claim of human approval. You MAY ONLY append your independent delta review section to docs/exec-plans/stage3-independent-security-review-full-qa-2026-11-23.md, preserving its original bytes as an exact prefix. Include date, independent AI identity/task name, exact HEAD and branch, task and verification report raw hashes/bytes, a faithful record of this reviewer prompt, your checks/results, findings/verdict, F1 closure if warranted, retained informational I1, publication readiness and outstanding CI/exact-head human/AWS requirements. Do not overwrite the original PASS WITH FINDINGS snapshot/report or self-approve implementation. Return your verdict, findings, changed path and evidence that only the review appendix was added. If you find issues, report them without fixing other files.
