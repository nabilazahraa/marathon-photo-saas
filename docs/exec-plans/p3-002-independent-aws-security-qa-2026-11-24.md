# P3-002 independent AWS security review and infrastructure QA

24 November 2026 (Asia/Karachi). Reviewer: fresh, independent Codex AI session acting as a senior AWS cloud security engineer and infrastructure QA reviewer. This session did not implement or edit the reviewed correction. No delegation was used.

**Independent security verdict: PASS WITH FINDINGS for the local mapping-tag correction.** It grants the intended three actions on same-account, us-east-1 event-source mappings, without changing the execution boundary or unrelated function grants. No administrator or PowerUser permission was introduced.

**Independent QA verdict: FAIL for complete fifth-deployment lifecycle authorization coverage.** The local build, all 34 infrastructure tests, synthesis, offline plan, semantic comparison, integrity checks and fresh online dependency audit pass. Nevertheless, a concrete dashboard tag-resource scope gap and unresolved provider lifecycle calls prevent a full infrastructure authorization QA pass. A passing unit suite does not close these findings.

**GitHub publication:** the narrow mapping correction is suitable for publication as a review/draft change with this report and the outstanding findings disclosed, excluding the cleanup script. It is **not ready for an unconditional deployment-readiness claim, final release approval or deployment**. Hosted CI and nabilazahraa's exact committed-head human approval remain outstanding. This report authorizes no Git or AWS operation.

## Reviewed snapshot and restrictions

- Working directory: `E:\marathon\marathon_photo_deploy`.
- Exact branch: `task/P3-002-mapping-tag-resource`.
- Exact unchanged HEAD: `0a0c1647edd7d8306bb4e549c62e9de1348ac9c8`.
- All three tracked diffs and all four untracked files under the fifth-deployment audit directory were reviewed. The index was empty of staged changes before and after review. The correction remains uncommitted, so HEAD alone does not identify it; the raw-byte manifest below binds the reviewed worktree.
- `infra/cleanup-marathon-photo-rollback-third.ps1` was excluded from implementation/publication scope. It was not opened, executed, edited or included in the reviewed snapshot. Its presence in `git status` was observed only.
- No existing implementation, task, audit evidence, database file, manifest, dependency lockfile, Git index or configuration was modified. The only new unignored file from this session is this separate report. New ignored scripts/logs/artifacts are under `infra/.tools/p3-002-independent-review/`; normal ignored `infra/dist/` and `.tools/bootstrap-plan/` outputs were regenerated.
- No AWS API calls, deployments, bootstrap executions, change sets, policy/boundary changes, secret retrieval, messages, payments, staging, commits, pushes, PRs or merges occurred. Public AWS documentation was consulted through web browsing. The public npm vulnerability registry was queried for the requested dependency audit.
- This is AI independent review/QA evidence, not owner-only approval. No final human approval is asserted.

Read sources included AGENTS.md, the complete scoped diff, P3-002/P3-023/P3-024 records, Phase 3 governance, the audit README/inventory/matrix/results, `infra/README.md`, the development AWS architecture/runbook, restricted-bootstrap security design, deployment-readiness checklist, prior security/remediation/follow-up evidence and CI infrastructure commands. Application/database code preservation was checked through the complete tracked diff; unrelated API/web/database test suites were not rerun for this infrastructure-only delta.

## Findings by severity

| Severity | Count | Findings |
|---|---:|---|
| Critical | 0 | None identified |
| High | 0 | No new High security defect identified in this correction |
| Medium | 2 | F1 dashboard tagging scope; F2 unresolved lifecycle coverage |
| Low | 0 | None separately raised |
| Informational | 3 | I1 mapping-wide tag authority; I2 historical AWS evidence; I3 preserved design exposures and local-check limitations |

### F1 — Medium: dashboard tag lifecycle has no matching identity resource grant

Affected source: [bootstrap-plan.ts](../../infra/lib/bootstrap-plan.ts), `Monitoring` at line 115 and `Dashboard` at line 117. Affected logical resource: `Operations993AC38D`, `AWS::CloudWatch::Dashboard`, physical name `MarathonPhotoDev`.

The synthesized dashboard has three explicit tags (`env=dev`, `project=marathon-photo`, `task=P3-002`). Its ARN is `arn:aws:cloudwatch::ACCOUNT:dashboard/MarathonPhotoDev`. The cached regional schema declares TagResource for create, ListTagsForResource for read, and TagResource/UntagResource/ListTagsForResource for update. Those action names occur in the execution identity policies only in `Monitoring`, whose resource is the regional **alarm** prefix. `Dashboard` permits PutDashboard/GetDashboard/DeleteDashboards only. The boundary permits the tag actions, but it cannot supply the missing identity allow on the dashboard ARN.

This is a confirmed local policy resource-scope gap affecting a configured feature, not merely an optional feature's action-name omission. If the provider performs the declared tag/read calls, they are denied. Actual regional invocation order and whether tagging failure is fatal or downgraded to a warning were not exercised. Do not state that the next deployment certainly fails on this resource, or that it is covered.

The existing matrix preserves this evidence in empty `identity_sids_matching_primary_resource` arrays for the dashboard's three tag actions, but its profile prose emphasizes only Put/Get/Delete and the missing collection ListDashboards action. Action-name presence is insufficient. This finding is pre-existing in HEAD and is not caused by WorkerMappingTagging.

Required disposition before full lifecycle QA passes: an implementation session should review a narrowly scoped grant for these three actions on the exact global dashboard ARN, or provide authoritative evidence that the relevant handler calls cannot occur. Add a resource-specific regression assertion and update the audit assessment. Do not widen this review's implementation; no fix was made here. AWS documents dashboard tags and its global ARN in the [CloudFormation dashboard reference](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-cloudwatch-dashboard.html) and [CloudWatch TagResource API](https://docs.aws.amazon.com/AmazonCloudWatch/latest/APIReference/API_TagResource.html).

### F2 — Medium: full provider create/read/update/delete/rollback coverage remains unresolved

All 75 application logical IDs and all 34 provider profiles were independently reconciled. Cached schema SHA-256 values match the matrix; phase permission declarations match after documented S3 API-to-IAM alias normalization; action-level identity and boundary statement references match the independently regenerated candidate. This confirms inventory/matrix consistency, not authorization of every invocation.

There are 28 distinct raw read-handler declaration gaps across the schema superset (enumerated below). In addition, recovery/replacement/tag update paths lack actions or proven multi-resource context. Some calls are plainly feature-dependent; others may be unconditional default reads. No handler traces or equivalent evidence establish all applicable paths. This is an existing deployment-assurance gap, not evidence that all 28 calls are required. Do not blanket-grant the schema superset to eliminate the list.

| Area | Remaining gap or uncertainty | Required evidence/disposition |
|---|---|---|
| Lambda functions | GetFunctionCodeSigningConfig, GetFunctionRecursionConfig, GetRuntimeManagementConfig, GetFunctionScalingConfig absent | Establish actual read behavior for both inline Python shells, including default-feature reads |
| EC2 VPC/subnets | DescribeNetworkAcls, DescribeVpcEncryptionControls absent | Confirm regional stabilization/read branches; encryption-control feature is absent |
| EC2 associations/groups | ReplaceRouteTableAssociation; UpdateSecurityGroupRuleDescriptionsIngress/Egress; DescribeInstances deletion dependency absent | Resolve recovery/replacement/description-update and rollback applicability |
| EC2 tagging | CreateTags restricted by CreateAction and request tags; no general retagging or DeleteTags; mutations require resource project/env tags | Check every authorized parent/dependent resource and create/update/rollback request context; do not relax tag protections blindly |
| RDS | `ec2:DescribeAccountAttributes` absent from DBInstance create/read declarations; default aws/rds key dependency and snapshot/restore/retained-backup paths unresolved | The prefix is **ec2**, not rds; validate applicable calls, service-linked role, key access, engine/class orderability and rollback plan |
| S3 | Thirteen recognized read declarations absent, plus unresolved GetBucketDefaultStorageClass; legacy bucket tagging vs newer TagResource path unresolved | Establish actual default-feature reads and tag model. Normalize API aliases; do not invent unsupported IAM actions |
| Logs/SNS | Logs GetDataProtectionPolicy/DescribeIndexPolicies/DescribeResourcePolicies and SNS GetDataProtectionPolicy absent | Determine whether unconfigured policy/index features suppress reads |
| IAM roles | UpdateRoleDescription absent; managed-policy attach/detach and boundary removal intentionally denied | Resolve description-update behavior. Preserve immutable boundaries and separate security-policy administration |
| CloudWatch dashboard | Three tag actions present by name but absent on dashboard ARN | F1; include resource and condition evaluation |
| Collection list handlers | Several list actions absent | Listing an entire collection is distinct from read/stabilization of a known resource |
| Optional features | ECR, EFS, customer KMS filter encryption, replicas, VPN, Lattice, S3 Files/tables, secret replication and alternate secret-target types are unconfigured | Keep inapplicable branches separate; re-audit before enabling them |

Further checks must include actual physical-resource custody, parent-resource tags and all service-side policy intersections. Primary-ARN probes do not prove multi-resource EC2 authorization, KMS grants or dependent PassRole conditions. IAM GetRole probes against RDS/SNS resource ARNs and S3 asset probes against Lambda ARNs are dependent-resource placeholders, not confirmed authorization failures; they need their actual dependent ARN. The dashboard exception is different: its primary resource really is the dashboard.

### I1 — Informational: tag authority spans every mapping in the selected account/region

The mapping UUID wildcard includes mappings for other functions **within that account and region**. No worker-only tagging isolation is claimed. Tag keys/values are unrestricted by this statement. The exact worker FunctionArn restriction still applies to mapping create/get/update/delete. This residual tag scope is disclosed in the implementer's audit and confirmed by independent tests. Resource-tag ABAC could require a separate design review if stricter mapping custody is later required; no extra unsupported FunctionArn condition should be added to these tag APIs.

### I2 — Informational: cached AWS results are historical, not current-state verification

The cached role/policy and simulator files match the local baseline/candidate as described below. They cannot establish current policy versions, resource absence, stack status, operator approval, SCP/RCP/session/endpoint policy effects or future handler behavior. The user's cleanup and retained-stack status are accepted as task context, not independently rechecked. Existing audit statements about retained resources predate the latest reported cleanup; they describe risks, not a fresh inventory.

### I3 — Informational: unchanged design exposures and QA limits remain

Runtime-role trust and permitted bucket/queue/topic resource policies can still be edited by the restricted execution role; foundation Access Analyzer monitoring is detective. Runtime S3 ResourceAccount restrictions remain, while execution S3 lifecycle grants still use bucket-name prefixes without equivalent ownership conditions. EC2 creation is account/region scoped; tag restrictions do not prove every untagged create is prevented. These pre-existing properties were not expanded or newly approved.

The repository's generic `allowed()` unit helper matches action/resource and does not evaluate conditions or denies. Exact statement-shape assertions cover the new region condition, and this independent review additionally evaluated identity/boundary intersection and wrong/missing requested-region cases. Neither local evaluator nor historical IAM simulation is a live service authorization test.

## Mapping correction and authorization compatibility

Only `WorkerMappingTagging` was added to ExecutionPermissions2: TagResource, UntagResource and ListTags; resource `arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:event-source-mapping:*`; condition `StringEquals: aws:RequestedRegion = us-east-1`. The foundation and bootstrap retain approved-account equality assertions and the us-east-1 rule. Account/region pseudo-parameters resolve to the deployment target; no cross-account or cross-region wildcard was introduced. Local review does not establish an actual caller/account approval record.

AWS's [Lambda authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_lambda.html) supports all three actions on eventSourceMapping ARNs and does not list lambda:FunctionArn for them. Keeping tag permissions separate from FunctionArn-constrained mapping lifecycle statements is compatible. The [CloudFormation mapping Tags documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-lambda-eventsourcemapping.html) explicitly requires all three. The [global RequestedRegion key](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_condition-keys.html#condition-keys-requestedregion) supplies the request-region constraint.

ExecutionBoundary's RegionalServiceCeiling already includes each action exactly once through existing function tagging. It is unchanged and allows these actions with the region condition; expansion is unnecessary. A boundary supplies a ceiling, not an independent grant ([AWS boundary evaluation](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html)).

Existing WorkerInfrastructure tagging remains limited to `marathon-photo-dev-worker` and `marathon-photo-dev-upload-cleanup`. The delta grants no access to unrelated functions, layers, other resource types, accounts or regions, and no extra Lambda operations. Independent local tests include the permitted residual same-account second mapping, rather than pretending it is denied.

All eight generated managed policies were inspected through the generator and baseline comparison. Bootstrap attachments remain the three intended execution policies plus the existing boundary; disabled lookup/image roles retain denied assumption. No AdministratorAccess, PowerUserAccess, wildcard action allow, new principal/trust, IAM administration privilege or boundary-removal permission was introduced. Explicit denies on security foundation/monitoring remain. The [CDK bootstrap customization contract](https://docs.aws.amazon.com/cdk/v2/guide/bootstrapping-customizing.html) remains relevant; default administrator bootstrap is still prohibited by the project.

## Independent local QA: commands, results and exit codes

Commands ran from `infra/` unless marked root. Credential/config paths were pointed at nonexistent reviewer paths, AWS metadata disabled, and no account lookups used for synthesis. Tooling: Node v24.14.1, npm 11.11.0, TypeScript 5.9.3, CDK CLI 2.1149.0, aws-cdk-lib 2.278.0; cfn-lint 1.60.1 from an existing ignored local installation. The repository integrity checker ran under the available Python 3.10 interpreter; uv and the API virtual environment were unavailable. No API runtime or database behavior is inferred from that syntax/hash check. CI's Node 22.20 run remains required.

| Command/check | Exit | Exact result |
|---|---:|---|
| `npm test` (initial sandbox) | 1 | Build succeeded; test runner could not spawn its two file workers: EPERM; no assertions executed |
| `npm run build` | 0 | Strict TypeScript build passed |
| `node --test --test-isolation=none dist/test/bootstrap-plan.test.js dist/test/dev-stack.test.js` | 0 | 34 passed, 0 failed, 0 skipped, 0 cancelled |
| `npm test` (authorized sandbox exception for local process spawning) | 0 | Normal test isolation restored; build and all 34 tests passed, 0 failed/skipped/cancelled |
| `npm run bootstrap:plan` | 0 | Restricted foundation/bootstrap JSON rendered offline |
| `npm run synth -- --output .tools/p3-002-independent-review/candidate-assembly --notices false` | 0 | Credential-free, no-lookups CDK synthesis passed; 75 application resources |
| `node .tools/p3-002-independent-review/render-baseline.cjs` | 0 | Fresh HEAD sources extracted with git show and rendered using the same installed pinned CDK; CLI path-metadata context matched explicitly |
| Root: `python infra/.tools/p3-002-independent-review/compare_and_audit.py` | 0 | Semantic comparison passed; 33 independent scope cases passed; 75 resources/34 profiles reconciled; 10 frozen files match both worktree and HEAD blobs |
| Root: `python infra/.tools/p3-002-independent-review/verify_historical.py` | 0 | Cached policies/simulator inputs/results reconciled offline; 13 guard resource cases denied |
| Root: `python scripts/check_repo.py` | 0 | Repository conventions, task YAML, Python AST checks and raw frozen baseline checks passed |
| Root: `git diff --check` | 0 | No whitespace errors in tracked diff |
| Root: `git diff --cached --exit-code` | 0 | No staged changes |
| `npm audit --audit-level=moderate --json` | 0 | Zero reported vulnerabilities; initial default invocation was not relied on as proof of an online audit |
| `npm audit --audit-level=moderate --offline=false --json` (sandbox) | 1 | Network proxy refused registry connection; not a vulnerability finding |
| `npm.cmd audit --audit-level=moderate --offline=false --json --cache .tools/p3-002-independent-review/npm-cache` (authorized network exception) | 0 | Fresh public registry audit: 0 info/low/moderate/high/critical; 32 total dependencies |
| cfn-lint runner, all three candidate templates, `-r us-east-1 -f json` | 4 | 0 errors, 2 existing W3005 warnings: redundant WorkerRole dependency on each Lambda function |

The cfn-lint invocation from root was `python -c 'from cfnlint.runner import main; main()' -t infra/.tools/p3-002-independent-review/candidate-assembly/MarathonPhotoDev.template.json infra/.tools/bootstrap-plan/foundation.json infra/.tools/bootstrap-plan/bootstrap.json -r us-east-1 -f json`, with PYTHONPATH set to the existing `infra/.tools/p3-002-fifth-deployment-audit/lint-runtime`. Exit 4 is warning status, not a zero-exit result. An initial `python -m cfnlint` invocation was unavailable because that installed package has no __main__; the correct console entry point above was then used.

Reviewer helper iterations first exposed differences in CLI path metadata and S3 API aliases, then were corrected before the final comparisons. These were reviewer harness mismatches, not implementation test failures. No existing artifact was edited to make a comparison pass. The final application comparison includes path metadata and all other content without stripping properties.

The 33 independent scope cases comprise, for each new action, intended mapping allow, different-account deny, different-resource-region deny, wrong requested-region deny, absent-region fail-closed, unrelated function/layer/service denies and a second same-account mapping allow (27 cases), plus six denied unintended operations or lifecycle operations lacking the worker condition. They evaluate applicable identity allows/denies and boundary allows/denies using a limited local model. The existing suite also checks exact grant shape and boundary deduplication.

Local evidence: `infra/.tools/p3-002-independent-review/commands.json`, test logs (including `infra-tests-native.log`), `semantic-comparison.json`, `independent-scope-tests.json`, `inventory-independent-validation.json`, `frozen-verification.json`, `tracked-file-hashes.json`, `historical-independent-validation.json` and `historical-input-hashes.json`. These ignored artifacts were created by this reviewer, not substituted for the implementer's existing evidence. The explicit online audit result is also recorded in this session's tool output. No dependency installation or lockfile change occurred.

## Semantic infrastructure comparison against exact HEAD

The baseline was independently extracted from Git, not copied from the implementer's rendered baseline. Both renders used the same local dependencies and identical stack identity/context. Application and bootstrap templates are also byte-identical in the final matched render.

| Artifact | HEAD → candidate resource count | Complete semantic change |
|---|---|---|
| Application | 75 → 75 | None; every resource, parameter, rule, output, condition and metadata object identical |
| Restricted bootstrap | 8 → 8 | None |
| Security foundation | 13 → 13 | Only ExecutionPermissions2 adds WorkerMappingTagging; zero resource additions/removals; all non-resource content identical |
| ExecutionBoundary | Same policy | Identical; no new action, resource or condition |

Raw render hashes (SHA-256):

- application: HEAD `6a5e05c4d5c4d26b825d413e1f52fdccc0b8fe70560fc80150cf0a330f2d4459`; candidate `6a5e05c4d5c4d26b825d413e1f52fdccc0b8fe70560fc80150cf0a330f2d4459`.
- bootstrap: HEAD `a71c525a8331799f4486fe0ceb57ca2cc3bccfba9c3fb79818132b2c6a903814`; candidate `a71c525a8331799f4486fe0ceb57ca2cc3bccfba9c3fb79818132b2c6a903814`.
- foundation: HEAD `e11da2adbbb3ca94df6bd2daff6ba8a603bb370b428e5e133ba291225b7965e9`; candidate `06633d04ba3f05dff3047c9a73875e8a75b85e8ceed92641b46f339e88c09cac`.

Canonical semantic hashes use SHA-256 of UTF-8 JSON with sorted keys and compact separators (no newline):

- application: HEAD `5b0c520208c0c76a4a626d95b7a85c1b20c88fec6217b40dd9d6437f19ede491`; candidate `5b0c520208c0c76a4a626d95b7a85c1b20c88fec6217b40dd9d6437f19ede491`.
- bootstrap: HEAD `ef4b3029ca680ad302f3b44d85994093351bf7a9ab3c9a2a99a9c85a6d8552e6`; candidate `ef4b3029ca680ad302f3b44d85994093351bf7a9ab3c9a2a99a9c85a6d8552e6`.
- foundation: HEAD `0a4b221c46fe8369e452c5bb66f28919ce2b15605a95d73919cd10412b0e3d8c`; candidate `7c61c86ab97f68606c556807bd2a04a5c258bf7366eb0efa5b8069c6c5b138ee`.

ExecutionBoundary canonical policy hash: `9eb17cce2c4040cda086e49c39bb28e3f2d069154e64b64d0579e7492bca853f`. Resolved compact policy character counts: ExecutionPermissions1 4,124; ExecutionPermissions2 4,157; ExecutionPermissions3 3,735; ExecutionBoundary 5,936; DeploymentBoundary 1,602; FilePublishingBoundary 469; RuntimeBoundary 2,687; DisabledBoundary 103. All fit 6,144; the execution boundary retains 208 characters of headroom. This is not permission to expand it.

Preservation was established by complete template equality and source diff, plus the passing assertions:

- PostgreSQL 17.11; parameter family postgres17; private encrypted RDS, deletion protection, one-day backup retention and Snapshot deletion/replacement policy unchanged.
- Existing DescribeEngineDefaultParameters permission, exact-role Get/Delete fallback and RDS TLS/privacy parameters unchanged: force_ssl=1, log_min_messages=fatal, log_statement=none, log_min_error_statement=panic, duration logging disabled, terse errors and zero error-parameter logging.
- Both Lambda shells retain reserved concurrency zero; SQS mapping Enabled=false, BatchSize=1 and ReportBatchItemFailures; cleanup schedule DISABLED.
- Exactly seven CloudWatch alarms remain: DeadLetterVisible, QueueAge, WorkerErrors, CleanupErrors, WorkerThrottles, DatabaseLowStorage and DatabaseCpu. No budget resources/actions were reintroduced.
- P3-024 analyzer/rule/security topic, protected monitoring denies, runtime S3 ResourceAccount conditions, conditional ETag deletion, exact FunctionArn mapping lifecycle, EventBridge-only AddPermission and all-target/non-null PutTargets restrictions unchanged.
- P3-023 migrations, grants, startup/database authorization checks and all other application/database files have no tracked changes. Their runtime behavior was not retested here; source preservation is not a new independent approval of their prior implementation.

## Historical AWS evidence inspected offline

The cached role is attached only to ExecutionPermissions1/2/3, has no inline policy, and trusts only cloudformation.amazonaws.com. Cached policy documents for those policies and the inspected boundaries equal the freshly rendered HEAD documents after private account substitution. Cached ExecutionPermissions2 differs from the candidate only by absence of WorkerMappingTagging. Cached ExecutionBoundary equals the candidate. No private account/operator identifier is reproduced here.

Candidate simulation input contains exactly the three candidate execution documents and the unchanged boundary. Resource-specific results show 3 intended mapping allows and 9 wrong-account/resource-region/function denials. Wrong-requested-region simulation yields 3 additional denials. Cached live-principal simulation yields 3 mapping denials; its boundary permits the actions, while readback proves the missing identity statement. Missing-context values on denied evaluations must not be treated as blanket permission evidence. Thirteen protected-resource guard cases are denied, including both protected stacks. Aggregate mixed-resource decisions were not mistaken for the intended resource's result.

The existing validation-results.json records 26 Access Analyzer policy validations (zero errors, two existing literal-asterisk warnings), CloudFormation ValidateTemplate success for all three templates, restricted boundary restoration, pre-existing RDS service-linked role, disabled lookup/image roles and no PowerUser attachment. These are **prior-session results only**. They were inspected, not rerun. AWS explains that [IAM simulator results can differ from live service evaluation](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_testing-policies.html). Null OrganizationsDecisionDetail does not prove SCP permission.

The user's present context reports removal/absence verification of the failed application stack, RDS instance/snapshot, two buckets, two queues, five secrets and application SNS topic, with one residual PendingConfirmation subscription, CDKToolkit CREATE_COMPLETE and foundation UPDATE_COMPLETE. This review did not independently verify those observations and performed no cleanup. PendingConfirmation is neither notification delivery proof nor a live cleanup action authorized by this report.

## Remaining live validation and deployment blockers

1. Resolve F1 and F2 with independent review of any subsequent code/policy changes; retain exact artifact hashes and provider-call applicability evidence. This review does not expand any policy.
2. Obtain a separate owner decision for the narrowly reviewed foundation-policy update. In the cached inspected state, the identity correction is absent. After any later authorized update, verify exact policy/version readback, execution role attachments/trust and unchanged boundary. Do not deploy against the cached missing grant.
3. Check actual account/region/operator approval, session policies, SCP/RCP, endpoint/resource policies and the real multi-resource tag context. Cached matching ARNs do not establish current authorization or owner approval.
4. Reconcile resource custody against the latest reported cleanup and residual pending subscription before reuse. Confirm retained foundation/bootstrap status and whether the pending subscription needs any future authorized disposition; do not assume it proves a live topic or active alerts.
5. Validate PostgreSQL 17.11 orderability, DB class/default-key access, existing RDS service-linked role, network/TLS/grants/migration compatibility and restore evidence. Plan deletion protection, snapshot naming and retained-backup rollback explicitly; a DeleteDBInstance grant alone cannot overcome deletion protection.
6. Review exact trust/resource-policy changes and the planned change set once separately authorized. Keep runtime activation disabled. Uploaded assets, database bootstrap, participant data, biometrics, payments and retention/deletion preserve their existing gates.
7. Confirm approved notification endpoints and separately authorized confirmation/delivery tests for application and foundation monitoring, plus separate billing alerts. Seven configured alarms do not establish working delivery or cost monitoring.
8. Run hosted CI on the future committed candidate head. Obtain nabilazahraa's final exact-head human approval and each applicable production_aws decision before policy updates, bootstrap, change-set activity or application deployment. Existing approvals for other heads/steps do not approve this uncommitted delta.

The mapping correction can be reviewed/published with these blockers explicit; a fifth-deployment go decision remains blocked. No phase/task completion or human approval is fabricated.

## Exact worktree manifest

Snapshot SHA-256: `86afafb3ba150bad1788f24114a41ba39e02b3333e7aeccf1b4128b488b0c826`. Computed over the sorted seven entries below as UTF-8 JSON with sort_keys=True and separators=(',', ':'); each entry has path, bytes and sha256. Inputs were rechecked unchanged after testing and report generation. This report is excluded from its own input snapshot. A separate ignored manifest fingerprints every tracked file.

| Reviewed path | Bytes | Raw SHA-256 |
|---|---:|---|
| `docs/exec-plans/p3-002-fifth-deployment-iam-audit/README.md` | 21714 | `696373c372a7a38a3779143db11c5a70aaf1bb73f54cffaa8e68bbd3b5c22c9f` |
| `docs/exec-plans/p3-002-fifth-deployment-iam-audit/inventory-and-matrix.md` | 79468 | `c360fe1eeefc2714c5d7884d2d8a1e61565583288453d6531407dc4f428312a5` |
| `docs/exec-plans/p3-002-fifth-deployment-iam-audit/permission-matrix.json` | 4818281 | `351e45de7fec0a27eb794364d107160bedc3f0e6584ef12c809e503bc9e8ac25` |
| `docs/exec-plans/p3-002-fifth-deployment-iam-audit/validation-results.json` | 40237 | `5e881817a53da663111b4dbe03ee752d5e2bd8ccee64c7660e4cccd54346cf76` |
| `infra/lib/bootstrap-plan.ts` | 26357 | `0baaf4e92cfcb7e9031d919bbc22d8f21916018ea02ded33ea6c83a0c1674f74` |
| `infra/test/bootstrap-plan.test.ts` | 25025 | `7a42b8f4486db43625271a3ff3b7af109272cd63e512bb0eea323f8c574eee4c` |
| `tasks/P3-002.yaml` | 19713 | `715275f93e8f96b48ce0da29fe0f0cf387a169c6e35193eb65e5cfe32486ed67` |

## Appendix A — Complete 75-resource inventory reconciliation

Each row was matched against the independently generated template for exact logical ID, type, present property names and delete/replacement policy. Per-type lifecycle declarations, statement references and primary-ARN probes were independently reconciled against the existing matrix. Every row remains subject to F1/F2 and actual service/request context; no row is a live AWS authorization pass.

| # | Logical ID | Type | Delete / replace |
|---|---|---|---|
| 1 | `Network1C6012B5` | `AWS::EC2::VPC` | Delete / Delete |
| 2 | `NetworkegressSubnet1SubnetDD9141E9` | `AWS::EC2::Subnet` | Delete / Delete |
| 3 | `NetworkegressSubnet1RouteTable785C18D9` | `AWS::EC2::RouteTable` | Delete / Delete |
| 4 | `NetworkegressSubnet1RouteTableAssociation99474F35` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete |
| 5 | `NetworkegressSubnet1DefaultRoute6B128370` | `AWS::EC2::Route` | Delete / Delete |
| 6 | `NetworkegressSubnet1EIP83D80161` | `AWS::EC2::EIP` | Delete / Delete |
| 7 | `NetworkegressSubnet1NATGateway471A9240` | `AWS::EC2::NatGateway` | Delete / Delete |
| 8 | `NetworkegressSubnet2Subnet5FB97FE1` | `AWS::EC2::Subnet` | Delete / Delete |
| 9 | `NetworkegressSubnet2RouteTable9D1BC20A` | `AWS::EC2::RouteTable` | Delete / Delete |
| 10 | `NetworkegressSubnet2RouteTableAssociation38A7DCAA` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete |
| 11 | `NetworkegressSubnet2DefaultRouteC1AA2A20` | `AWS::EC2::Route` | Delete / Delete |
| 12 | `NetworkworkerSubnet1SubnetF4DF6598` | `AWS::EC2::Subnet` | Delete / Delete |
| 13 | `NetworkworkerSubnet1RouteTable9D2BFAC1` | `AWS::EC2::RouteTable` | Delete / Delete |
| 14 | `NetworkworkerSubnet1RouteTableAssociationA3061155` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete |
| 15 | `NetworkworkerSubnet1DefaultRouteD04A10A4` | `AWS::EC2::Route` | Delete / Delete |
| 16 | `NetworkworkerSubnet2SubnetF1BCAEE3` | `AWS::EC2::Subnet` | Delete / Delete |
| 17 | `NetworkworkerSubnet2RouteTable5BD945D7` | `AWS::EC2::RouteTable` | Delete / Delete |
| 18 | `NetworkworkerSubnet2RouteTableAssociation488C1BFD` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete |
| 19 | `NetworkworkerSubnet2DefaultRouteD90B188F` | `AWS::EC2::Route` | Delete / Delete |
| 20 | `NetworkdatabaseSubnet1SubnetE06A12D6` | `AWS::EC2::Subnet` | Delete / Delete |
| 21 | `NetworkdatabaseSubnet1RouteTable92720FEF` | `AWS::EC2::RouteTable` | Delete / Delete |
| 22 | `NetworkdatabaseSubnet1RouteTableAssociation7461A8DA` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete |
| 23 | `NetworkdatabaseSubnet2Subnet71245F70` | `AWS::EC2::Subnet` | Delete / Delete |
| 24 | `NetworkdatabaseSubnet2RouteTable5DEE142D` | `AWS::EC2::RouteTable` | Delete / Delete |
| 25 | `NetworkdatabaseSubnet2RouteTableAssociationDD50C99E` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete |
| 26 | `NetworkIGW094D9CE3` | `AWS::EC2::InternetGateway` | Delete / Delete |
| 27 | `NetworkVPCGWDA581511` | `AWS::EC2::VPCGatewayAttachment` | Delete / Delete |
| 28 | `NetworkS3C0D10ADE` | `AWS::EC2::VPCEndpoint` | Delete / Delete |
| 29 | `WorkerNetwork4867F29F` | `AWS::EC2::SecurityGroup` | Delete / Delete |
| 30 | `WorkerNetworktoMarathonPhotoDevDatabaseNetworkE4CACEEE5432C7C34177` | `AWS::EC2::SecurityGroupEgress` | Delete / Delete |
| 31 | `DemoApiNetwork965FA5F7` | `AWS::EC2::SecurityGroup` | Delete / Delete |
| 32 | `DemoApiNetworktoMarathonPhotoDevDatabaseNetworkE4CACEEE54326DB86CFD` | `AWS::EC2::SecurityGroupEgress` | Delete / Delete |
| 33 | `DatabaseNetwork56A0AE36` | `AWS::EC2::SecurityGroup` | Delete / Delete |
| 34 | `DatabaseNetworkfromMarathonPhotoDevWorkerNetwork0382E0ED54325DAA256E` | `AWS::EC2::SecurityGroupIngress` | Delete / Delete |
| 35 | `DatabaseNetworkfromMarathonPhotoDevDemoApiNetwork6B32EE3854325032735D` | `AWS::EC2::SecurityGroupIngress` | Delete / Delete |
| 36 | `Originals63BA965B` | `AWS::S3::Bucket` | Retain / Retain |
| 37 | `OriginalsPolicyF3AD4964` | `AWS::S3::BucketPolicy` | Retain / Retain |
| 38 | `Previews34B4C4F9` | `AWS::S3::Bucket` | Retain / Retain |
| 39 | `PreviewsPolicy713A1F85` | `AWS::S3::BucketPolicy` | Retain / Retain |
| 40 | `ProcessingDeadLetter7ECE3777` | `AWS::SQS::Queue` | Retain / Retain |
| 41 | `ProcessingDeadLetterPolicy1EE9E753` | `AWS::SQS::QueuePolicy` | Retain / Retain |
| 42 | `Processing8219A923` | `AWS::SQS::Queue` | Retain / Retain |
| 43 | `ProcessingPolicyB583F103` | `AWS::SQS::QueuePolicy` | Retain / Retain |
| 44 | `DatabaseParameters4609B2CF` | `AWS::RDS::DBParameterGroup` | Delete / Delete |
| 45 | `DatabaseSubnetGroup7D60F180` | `AWS::RDS::DBSubnetGroup` | Delete / Delete |
| 46 | `MarathonPhotoDevDatabaseSecret25E106533fdaad7efa858a3daf9490cf0a702aeb` | `AWS::SecretsManager::Secret` | Retain / Retain |
| 47 | `DatabaseSecretAttachmentE5D1B020` | `AWS::SecretsManager::SecretTargetAttachment` | Retain / Retain |
| 48 | `DatabaseB269D8BB` | `AWS::RDS::DBInstance` | Snapshot / Snapshot |
| 49 | `appLoginEA07F744` | `AWS::SecretsManager::Secret` | Retain / Retain |
| 50 | `identityLoginF78D7171` | `AWS::SecretsManager::Secret` | Retain / Retain |
| 51 | `workerLoginADE03208` | `AWS::SecretsManager::Secret` | Retain / Retain |
| 52 | `publicLogin851F0C1F` | `AWS::SecretsManager::Secret` | Retain / Retain |
| 53 | `DemoApiRole645D9D3A` | `AWS::IAM::Role` | Delete / Delete |
| 54 | `DemoApiRoleDefaultPolicy5BF8A044` | `AWS::IAM::Policy` | Delete / Delete |
| 55 | `UploadRole66CFAE20` | `AWS::IAM::Role` | Delete / Delete |
| 56 | `UploadRoleDefaultPolicy918CA478` | `AWS::IAM::Policy` | Delete / Delete |
| 57 | `WorkerRole8DD27D41` | `AWS::IAM::Role` | Delete / Delete |
| 58 | `WorkerRoleDefaultPolicy1750E153` | `AWS::IAM::Policy` | Delete / Delete |
| 59 | `WorkerLogsC1193B08` | `AWS::Logs::LogGroup` | Delete / Delete |
| 60 | `Worker11F36D0F` | `AWS::Lambda::Function` | Delete / Delete |
| 61 | `WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661` | `AWS::Lambda::EventSourceMapping` | Delete / Delete |
| 62 | `UploadCleanup938E33F2` | `AWS::Lambda::Function` | Delete / Delete |
| 63 | `UploadCleanupSchedule66CEE25C` | `AWS::Events::Rule` | Delete / Delete |
| 64 | `UploadCleanupScheduleAllowEventRuleMarathonPhotoDevUploadCleanupDA273ECA6D61366F` | `AWS::Lambda::Permission` | Delete / Delete |
| 65 | `Alerts91F83244` | `AWS::SNS::Topic` | Retain / Retain |
| 66 | `AlertsPolicy425C338D` | `AWS::SNS::TopicPolicy` | Retain / Retain |
| 67 | `ApprovedAlertSubscription` | `AWS::SNS::Subscription` | Retain / Retain |
| 68 | `DeadLetterVisibleBA204BF6` | `AWS::CloudWatch::Alarm` | Delete / Delete |
| 69 | `QueueAge68CAA7D9` | `AWS::CloudWatch::Alarm` | Delete / Delete |
| 70 | `WorkerErrorsDD2E3D24` | `AWS::CloudWatch::Alarm` | Delete / Delete |
| 71 | `CleanupErrorsA90E0E15` | `AWS::CloudWatch::Alarm` | Delete / Delete |
| 72 | `WorkerThrottles52093378` | `AWS::CloudWatch::Alarm` | Delete / Delete |
| 73 | `DatabaseLowStorage136FF46B` | `AWS::CloudWatch::Alarm` | Delete / Delete |
| 74 | `DatabaseCpuAA74764B` | `AWS::CloudWatch::Alarm` | Delete / Delete |
| 75 | `Operations993AC38D` | `AWS::CloudWatch::Dashboard` | Delete / Delete |

## Appendix B — All 34 lifecycle profile checks

C/R/U/D/L columns count declared create/read/update/delete/list permissions; absence of an update handler means replacement may be required. Their declaration/reference reconciliation passed. These are feature supersets, not calls proved necessary for this model. [AWS publishes provider schemas by region](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html); this review verified cached schema hashes and declarations rather than making DescribeType calls or fetching a live handler.

| Resource type | C / R / U / D / L | Assessment |
|---|---|---|
| `AWS::CloudWatch::Alarm` | 4 / 2 / 5 / 2 / 1 | Seven named alarms; PutMetricAlarm/DescribeAlarms/Tag/Untag/ListTags/DeleteAlarms present on alarm prefix. SNS publish is service resource-policy permission, not an execution-role Publish grant. |
| `AWS::CloudWatch::Dashboard` | 3 / 2 / 4 / 2 / 1 | F1: declared tag/read/untag calls have no dashboard-ARN identity allow despite configured Tags. Put/Get/Delete scope matches. Collection ListDashboards is separately absent. |
| `AWS::EC2::EIP` | 5 / 1 / 5 / 3 / 1 | Allocation tagging is present. AcceptAddressTransfer and instance association are not configured. Do not add address-transfer rights from the schema superset. |
| `AWS::EC2::InternetGateway` | 3 / 1 / 3 / 2 / 1 | Attach/detach apply to tagged VPC and gateway resources. DeleteTags/update retagging are intentionally unavailable. |
| `AWS::EC2::NatGateway` | 3 / 1 / 7 / 2 / 1 | Public NAT with one EIP. Creation/tagging/deletion actions exist; quota, EIP readiness and EC2 multi-resource/tag context remain live checks. Private/multi-address update branches are not configured. |
| `AWS::EC2::Route` | 3 / 1 / 3 / 2 / 1 | IAM scope is the parent tagged route table, not a route ARN. IGW/NAT destination references do not grant destination management. |
| `AWS::EC2::RouteTable` | 3 / 1 / 3 / 2 / 1 | Create and read are covered by action; mutations require project/env tags. Ordinary retagging/DeleteTags are deliberately unavailable. |
| `AWS::EC2::SecurityGroup` | 6 / 1 / 9 / 3 / 1 | Inline egress and separate ingress resources. Description-update APIs and DescribeInstances rollback dependency are absent. Tag conditions must hold on every authorized group. |
| `AWS::EC2::SecurityGroupEgress` | 3 / 1 / 1 / 2 / 1 | Scope is the destination group. UpdateSecurityGroupRuleDescriptionsEgress is absent. Existing TLS and DB-only egress are unchanged. |
| `AWS::EC2::SecurityGroupIngress` | 2 / 2 / 1 / 2 / 1 | Scope is the destination group. UpdateSecurityGroupRuleDescriptionsIngress is absent. No broad ingress or new network changes are introduced. |
| `AWS::EC2::Subnet` | 4 / 2 / 6 / 2 / 2 | VPC/subnet resources and tag context matter. DescribeNetworkAcls is absent. IPv6 association branches are not configured. New tag editing is intentionally not authorized. |
| `AWS::EC2::SubnetRouteTableAssociation` | 4 / 1 / 0 / 3 / 1 | Associate/Disassociate require authorization on parent route table/subnet. ReplaceRouteTableAssociation is declared by create handler but absent; retry/recovery path needs confirmation. No update handler: replacement. |
| `AWS::EC2::VPC` | 6 / 5 / 5 / 2 / 2 | Create-time tags are present. Missing schema-declared DescribeNetworkAcls/DescribeVpcEncryptionControls need handler-path confirmation. VPC encryption-control create and tenancy update are not configured. |
| `AWS::EC2::VPCEndpoint` | 10 / 5 / 10 / 9 / 5 | S3 Gateway endpoint, not Lattice or multi-region service. ec2:DeleteTags is absent; initial/recovery tag reconciliation is not proven. Do not add Lattice/vpce rights blindly. |
| `AWS::EC2::VPCGatewayAttachment` | 4 / 2 / 6 / 4 / 2 | InternetGatewayId is configured; VPN gateway branch permissions are inapplicable. Attach/detach and parent VPC/gateway tag context require live validation. |
| `AWS::Events::Rule` | 5 / 4 / 7 / 5 / 1 | Disabled cleanup rule. PutTargets is exact cleanup Lambda only with ForAllValues:ArnEquals plus non-null TargetArn; AddPermission is separately bounded. EventBridge DLQ send is resource-policy authorized. ListRules is a collection operation, not per-resource stabilization. |
| `AWS::IAM::Policy` | 6 / 0 / 6 / 3 / 0 | Inline policies attached to Roles only, scoped to exact runtime role ARNs. User/group policy branches are not configured. No standalone read/list handler; GetRolePolicy is already present. |
| `AWS::IAM::Role` | 7 / 4 / 11 / 8 / 1 | Exact three runtime names and paths, immutable pre-existing RuntimeBoundary. CreateRole/PutRolePermissionsBoundary require that boundary; PassRole worker-only to Lambda. Attach/Detach managed policies and boundary removal stay denied; this model has no managed role policy attachments. UpdateRoleDescription is absent; description changes need follow-up. Execution role can edit allowed runtime-role trust, so external-access monitoring/change-set review remain mandatory. |
| `AWS::Lambda::EventSourceMapping` | 6 / 3 / 7 / 3 / 1 | Disabled SQS mapping. Create/read/update/delete keep exact worker FunctionArn. Tag/Untag/ListTags use mapping ARN and region only; FunctionArn is not supported on those tag APIs. KMS filter-encryption branch is not configured; ListEventSourceMappings handler is not a normal per-resource read. |
| `AWS::Lambda::Function` | 29 / 6 / 33 / 3 / 1 | Both functions are inline Python shells with reserved concurrency zero. PassRole is worker-only to Lambda; VPC ENIs use the bounded runtime role. Four extra read-handler configuration APIs are absent; whether absent optional properties suppress calls is not proven. No image, layer, EFS, code-signing, customer KMS or capacity-provider feature is configured. |
| `AWS::Lambda::Permission` | 1 / 1 / 0 / 1 / 1 | Cleanup function only; principal events.amazonaws.com and exact rule SourceArn. AddPermission principal condition, GetPolicy and RemovePermission are present. No update handler: replacement. |
| `AWS::Logs::LogGroup` | 14 / 5 / 20 / 3 / 2 | Seven-day group for both functions; no KMS, data-protection, field-index, delivery or resource-policy feature. GetDataProtectionPolicy/DescribeIndexPolicies/DescribeResourcePolicies readback are absent; actual regional handler path is not proven. |
| `AWS::RDS::DBInstance` | 30 / 8 / 30 / 4 / 1 | Private encrypted PostgreSQL 17.11, generated credentials, no managed-master-secret, IAM integration roles, replica, restore-input or customer KMS property. AWSServiceRoleForRDS must pre-exist because CreateServiceLinkedRole is explicitly denied. DescribeAccountAttributes is absent; provider/read-path and default aws/rds key access require live verification. Deletion protection and snapshot/retained-backup rollback must be planned. |
| `AWS::RDS::DBParameterGroup` | 9 / 3 / 8 / 1 / 1 | postgres17 group; DescribeEngineDefaultParameters fix and TLS/privacy parameters remain. Service-linked-role prerequisite is not bypassed. |
| `AWS::RDS::DBSubnetGroup` | 6 / 2 / 5 / 3 / 1 | Private database subnets. RDS service-linked-role creation remains denied; pre-provisioning is a security-operator prerequisite. |
| `AWS::S3::Bucket` | 37 / 22 / 40 / 2 / 1 | Private SSE-S3 buckets with lifecycle/public-block/ownership controls; original CORS is opt-in. Several schema-declared readback APIs are absent even for unconfigured features: actual handler invocation must be resolved. No replication, object lock, tables, website, versioning, customer KMS or automatic object deletion. Account-relative name-prefix grant without ResourceAccount condition is a pre-existing execution-policy exposure. |
| `AWS::S3::BucketPolicy` | 2 / 1 / 2 / 2 / 2 | Own bucket policy Get/Put/Delete grants exist. TLS denies and retention remain. No object-level permission is required to edit the bucket policy. |
| `AWS::SNS::Subscription` | 3 / 1 / 3 / 2 / 1 | Topic-scoped Subscribe/Get/Set/Unsubscribe are valid SAR resource types. Private NoEcho email input and explicit outbound-confirmation approval still required. PendingConfirmation is not delivery proof. No confirmation email is sent by this audit. |
| `AWS::SNS::Topic` | 7 / 4 / 12 / 2 / 1 | Retained operational topic with private email subscription. Create/Get/Set/Tag/Untag/ListTags/ListSubscriptions are present. GetDataProtectionPolicy readback is absent; no data-protection policy or delivery role is configured. |
| `AWS::SNS::TopicPolicy` | 1 / 0 / 1 / 1 / 0 | Set/GetTopicAttributes on exact operational topic prefix; source-account/alarm-prefix CloudWatch publish and TLS deny remain. Security-alert topic is foundation-owned and explicitly protected. |
| `AWS::SQS::Queue` | 5 / 2 / 5 / 2 / 1 | SSE-SQS, fixed source queue and generated DLQ. Create/Get/Set/Delete/Tag/Untag/ListQueueTags are present; validate both queue/DLQ resource names and redrive policy. No customer KMS. |
| `AWS::SQS::QueuePolicy` | 1 / 0 / 1 / 1 / 0 | GetQueueAttributes/SetQueueAttributes act on each queue ARN. TLS policy and DLQ direct-send restriction remain retained. |
| `AWS::SecretsManager::Secret` | 5 / 2 / 7 / 3 / 1 | Five generated named secrets; own prefix plus six-character ARN suffix. Default Secrets Manager key, no replicas or rotation. Plaintext is never fetched by this audit. |
| `AWS::SecretsManager::SecretTargetAttachment` | 8 / 1 / 8 / 2 / 2 | Target type is AWS::RDS::DBInstance; GetSecretValue/PutSecretValue/DescribeDBInstances apply. Redshift, cluster and DocumentDB branches are not configured. Attachment is retained. |

The 28 raw read-handler declaration gaps are:

- `ec2:DescribeAccountAttributes`
- `ec2:DescribeNetworkAcls`
- `ec2:DescribeVpcEncryptionControls`
- `ec2:DescribeVpnGateways`
- `kms:Decrypt`
- `lambda:GetFunctionCodeSigningConfig`
- `lambda:GetFunctionRecursionConfig`
- `lambda:GetFunctionScalingConfig`
- `lambda:GetRuntimeManagementConfig`
- `logs:DescribeIndexPolicies`
- `logs:DescribeResourcePolicies`
- `logs:GetDataProtectionPolicy`
- `s3:GetAccelerateConfiguration`
- `s3:GetAnalyticsConfiguration`
- `s3:GetBucketAbac`
- `s3:GetBucketDefaultStorageClass`
- `s3:GetBucketLogging`
- `s3:GetBucketMetadataTableConfiguration`
- `s3:GetBucketNotification`
- `s3:GetBucketObjectLockConfiguration`
- `s3:GetBucketWebsite`
- `s3:GetIntelligentTieringConfiguration`
- `s3:GetInventoryConfiguration`
- `s3:GetMetricsConfiguration`
- `s3:GetReplicationConfiguration`
- `s3:ListTagsForResource`
- `sns:GetDataProtectionPolicy`
- `vpc-lattice:DescribeServiceNetworkVpcEndpointAssociation`

This includes KMS/VPN/Lattice feature branches and unresolved schema names. Thirteen recognized S3 read actions plus one unresolved S3 name are included; action/resource scope gaps such as the dashboard are additional. This is not a count of 28 confirmed initial-deployment failures.

## Appendix C — Recorded reviewer prompt and independence basis

The user requested an independent senior AWS cloud security engineer/infrastructure QA review, explicitly forbidding action as implementer, on branch `task/P3-002-mapping-tag-resource` at HEAD `0a0c1647edd7d8306bb4e549c62e9de1348ac9c8`. Scope: AGENTS.md; bootstrap-plan source/tests; P3-002; fifth-deployment audit and relevant deployment/bootstrap security documentation; all tracked changes and relevant untracked evidence. Exclude, do not modify/execute the cleanup script.

Security questions: verify the three mapping tag actions' account/region/resource/condition compatibility against official AWS docs; unchanged boundary sufficiency; no unrelated Lambda/resource/account/region access; complete 75-resource lifecycle/rollback inventory review; provider-dependent calls versus assumptions; no admin/PowerUser; preserve PostgreSQL 17.11/RDS fixes, disabled workers, seven alarms and P3-023/P3-024 controls.

QA requested: infra tests/build, synth, restricted plan, comparison against HEAD, repository/frozen integrity, whitespace, dependency audit and positive/negative IAM tests. Independently establish unchanged application/bootstrap/boundary and WorkerMappingTagging-only foundation delta. Inspect past audit/simulations, separating historical results, local results and unverified live behavior.

Restrictions: no AWS API/modification/deployment/bootstrap/change-set/policy/boundary operation, implementation/evidence edits, staging/commit/push/PR/merge. A separate independent report is permitted; no fabricated approval or readiness from test success. Deliver verdicts, severity findings, exact commands/exits, branch/HEAD/hashes, semantic comparison, lifecycle gaps, publication assessment, live blockers and report path, then stop.

This is a recorded scope-equivalent prompt, not a claim to have implemented the original correction. The fresh reviewer session changed only its own new report and ignored verification helpers/artifacts. Any later substantive correction requires fresh delta review and QA and a new exact-head human decision.
