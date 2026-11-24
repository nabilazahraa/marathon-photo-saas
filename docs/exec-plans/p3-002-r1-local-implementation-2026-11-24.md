# P3-002 R1 final local implementation

24 November 2026, Asia/Karachi. **R1 is implemented locally and verified against the exact authorized proposal.** This is implementation evidence and implementer QA, not a new independent security approval, independent QA or deployment-ready claim. No subagents were used.

The unchanged branch is `task/P3-002-mapping-tag-resource`; unchanged HEAD is `0a0c1647edd7d8306bb4e549c62e9de1348ac9c8`. The worktree includes uncommitted earlier tagging corrections and this R1 change; HEAD alone does not identify the reviewed candidate.

## Authorization and governance

The user stated, “Nabila has delegated review and approval authority to me,” and explicitly authorized local implementation/testing of [the exact proposed patch](p3-002-r1-recovery-proposal/r1-exact-unapplied.patch), without AWS changes, staging/publication, merge or deployment. This record attributes that statement to the user; it does not manufacture a statement made directly by Nabila or independently verify a delegation outside the conversation.

[AGENTS.md](../../AGENTS.md) has no explicit prohibition on delegated **local implementation/testing**. Its protected-change independent review/full-QA requirements remain. Its explicit restriction is: “Owner-only gates and final exact-head human approval still need nabilazahraa.” The owner-only gates are production_aws, real_participant_data, biometric_policy, payment_provider and retention_deletion; none is exercised by this local patch/test task. Final release approval is not granted here. This session therefore proceeded under the user's explicit local implementation authorization while leaving those reserved decisions and fresh independent review pending. No governance file or approval requirement was weakened or edited.

The [local authorization record](p3-002-r1-implementation-evidence/local-authorization.json), P3-002 task and audit record the scope separately from owner-only or independent approvals. The previous approval-blocked report and proposal evidence remain unchanged historical artifacts; this report supersedes only their local implementation-blocked status.

## Exact patch verification and change

Preflight verified all seven proposal publication artifacts against their previously reported raw-byte SHA-256 hashes and every file in preserved-input-hashes.json. All matched. Expected branch and HEAD matched. The exact patch SHA-256 remains:

`86c53e6c2a1bb7ffefc5783856b63732e17d7409211e299565e47a6dd370171d`

`git apply --check` exited 0; `git apply` exited 0. No hand-edited implementation variant was substituted. `git apply --reverse --check` subsequently exited 0 without reversing anything. Full source/test text equals the proposal's in-memory checked source, and actual generated templates equal the validated proposal. The two implementation paths are only `infra/lib/bootstrap-plan.ts` and `infra/test/bootstrap-plan.test.ts`.

ExecutionPermissions3 now appends `RootRecoveryPolicyReads`, with exactly:

```json
{
  "Effect": "Allow",
  "Action": ["iam:ListRolePolicies", "iam:ListAttachedRolePolicies"],
  "Resource": [
    {"Fn::Sub": "arn:${AWS::Partition}:iam::${AWS::AccountId}:role/MarathonPhotoDev-Worker"},
    {"Fn::Sub": "arn:${AWS::Partition}:iam::${AWS::AccountId}:role/MarathonPhotoDev-DemoApi"}
  ]
}
```

ExecutionBoundary appends the identical authorization, without Sid. Its five pre-existing statements lose only their optional top-level Sid keys. Existing root Worker/DemoApi/Upload GetRole/DeleteRole fallback and canonical path-role permissions remain exact. No Upload-root list action, unrelated role, other account, extra root write, new trust, administrator policy or PowerUser policy is added. IAM role ARNs are global; no invented regional condition is attached to these list actions. Both actions support role-level resource scope in the [AWS IAM authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_iam.html).

No existing statement had exactly the same two-role/no-condition scope. The root fallback includes Upload; merging these actions there would overgrant it. [Optional Sid omission](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_sid.html) avoids that expansion. Appending the identity statement after the existing partition step preserves the three-policy attachment structure and restricted bootstrap template. Tests check the final resolved policy sizes.

## Policy capacity and authorization proof

Counts are compact JSON characters after resolving Partition=aws, a 12-digit development account and Region=us-east-1. No action/resource/condition string is shortened. The managed-policy quota is 6,144 characters per document.

| Policy | Before R1 | Implemented | Remaining |
|---|---:|---:|---:|
| ExecutionPermissions1 | 4,124 | 4,124 | 2,020 |
| ExecutionPermissions2 | 4,157 | 4,157 | 1,987 |
| ExecutionPermissions3 | 4,013 | **4,257** | 1,887 |
| ExecutionBoundary | 5,936 | **5,977** | **167** |
| DeploymentBoundary | 1,602 | 1,602 | 4,542 |
| FilePublishingBoundary | 469 | 469 | 5,675 |
| RuntimeBoundary | 2,687 | 2,687 | 3,457 |
| DisabledBoundary | 103 | 103 | 6,041 |

An uncompacted standalone R1 boundary addition would be 6,148, four over quota. Removing only existing Sids saves 171 characters (5,765); the exact R1 authorization adds 212, yielding 5,977. This describes generated local policy documents, not live IAM installation.

Structural equality proves compaction itself introduces **zero authorization change**: remove only the new exact R1 statement, omit only each original Sid, and the resulting complete boundary objects are equal. Version, statement order, Effect, each action, Resource and Condition remain exact. Restoring the pre-R1 ExecutionPermissions3 and ExecutionBoundary into the complete generated foundation gives exact equality with the pre-R1 foundation. Thus every other resource, attachment, trust, deny and boundary is preserved.

Fresh local evaluation ran **1,029 cases** against actual generated identity/boundary documents: 972 IAM action/role/path/account intersections and 57 preserved mapping/dashboard scope cases. Results equal every previously recorded proposal case. Exactly four before/after decisions change: the two list actions on each of the two intended root roles. Upload root, suffix/unrelated role/path, other account and root write negatives remain denied; canonical path and existing GetRole/DeleteRole cases remain allowed. The exact-object proof establishes the bounded delta; finite local probes are not an exhaustive AWS authorization engine or live-operation test.

## Semantic templates and preserved controls

Whole JSON objects were compared, including metadata/non-resource sections. No properties were removed to obtain equality. The before-R1 candidate equals the independent live review's candidate. Applied output equals the exact validated R1 proposal. The exact HEAD baseline remains the same as the hash-verified proposal comparison; unchanged HEAD is also verified again.

| Artifact | Resources | Against pre-R1 / independently reviewed candidate | Against HEAD |
|---|---:|---|---|
| Application | 75 | Entire template identical | Entire template identical |
| Restricted bootstrap | 8 | Entire template identical | Entire template identical |
| Foundation | 13 | Only ExecutionPermissions3 and ExecutionBoundary | ExecutionPermissions2 existing mapping fix; ExecutionPermissions3 existing dashboard fix plus R1; ExecutionBoundary R1/Sid compaction |

Canonical sorted compact JSON SHA-256 values:

| Artifact | SHA-256 |
|---|---|
| Application, all versions | `5b0c520208c0c76a4a626d95b7a85c1b20c88fec6217b40dd9d6437f19ede491` |
| Bootstrap, all versions | `ef4b3029ca680ad302f3b44d85994093351bf7a9ab3c9a2a99a9c85a6d8552e6` |
| Foundation HEAD | `0a4b221c46fe8369e452c5bb66f28919ce2b15605a95d73919cd10412b0e3d8c` |
| Foundation before R1 / reviewed candidate | `079d13f7f3d416f93a01a83bb1b350b83f5c4f220adc46d6bbd2a3c207ed7973` |
| Foundation implemented / validated proposal | `86dd0c373a6c1ed8ab14aa1ec05ebd2e373e4a0840b4d0992068b1f3611e3a71` |
| ExecutionBoundary implemented | `2c8cf869fec5ebde4e84de5a2060dd5ddfb6bd1dbb6cab15a16a4c31f36ef2cb` |

All application properties and all 75 inventory IDs remain unchanged. Preservation includes WorkerMappingTagging and DashboardTagging, exact FunctionArn mapping lifecycle conditions, every explicit deny, trust, bounded PassRole, protected foundation/security monitoring, the other four boundaries, PostgreSQL 17.11 and prior RDS corrections, encrypted/private/deletion-protected DB and Snapshot policies, both zero-concurrency workers, disabled mapping and cleanup schedule, seven CloudWatch alarms, and P3-023/P3-024 controls. Mapping tagging retains its reviewed scope across mappings in the same account/east-1; worker-only tagging isolation is not claimed. No administrator/PowerUser managed policy was introduced.

## Applicable local verification

Tests run against the applied project source, using the normal build/test commands. Node 24.14.1, npm 11.11.0, pinned TypeScript 5.9.3/CDK dependencies; repository checker used available Python 3.10.8. No dependency versions or lockfiles changed. Unchanged application/API/web/database source does not require unrelated runtime or real-data tests for this delta. Hosted CI on the project's prescribed toolchain remains a later gate.

Commands below are from infra unless noted. Synthesis uses `--no-lookups`; AWS/CDK environment variables were removed, credentials/config point at nonexistent files, metadata/telemetry disabled. The only network operation was a fresh public npm dependency advisory audit. No AWS API or resource operation occurred.

| Command | Exit | Result |
|---|---:|---|
| Root: `python infra/.tools/p3-002-r1-implementation/preflight.py` | 0 | Expected branch/HEAD, exact patch, seven proposal artifacts and all preserved-input hashes match |
| Root: `git apply --check docs/exec-plans/p3-002-r1-recovery-proposal/r1-exact-unapplied.patch` | 0 | Exact patch applicable |
| Root: `git apply docs/exec-plans/p3-002-r1-recovery-proposal/r1-exact-unapplied.patch` | 0 | Exact worktree patch applied; no index operation |
| `npm.cmd test` | 0 | Strict build; **37 passed, 0 failed/skipped/cancelled** |
| `npm.cmd run build` | 0 | TypeScript build passes |
| `npm.cmd run bootstrap:plan` | 0 | Restricted local templates generated |
| `npm.cmd run synth -- --output .tools/p3-002-r1-implementation/assembly --notices false` | 0 | Credential-free 75-resource application |
| `npm.cmd audit --audit-level=moderate --offline=false --json --cache .tools/p3-002-r1-implementation/npm-cache` | 0 | **Zero known vulnerabilities** at every severity |
| cfn-lint runner on generated application/foundation/bootstrap, region east-1 | **4** | **Zero errors; two existing W3005 warnings** for redundant WorkerRole dependencies in the unchanged application |
| Root: `python infra/.tools/p3-002-r1-implementation/verify_implementation.py` | 0 | **1,029/1,029** scope cases; exact proposal/source/template match; semantic/size/equivalence/control checks; ten frozen HEAD/worktree files |
| Root: `python scripts/check_repo.py` | 0 | Repository conventions, task YAML, Python AST and frozen raw-byte checks pass |
| Root: `git diff --check` | 0 | No tracked whitespace errors |
| Root: `git diff --cached --exit-code` | 0 | Nothing staged |
| Root: `git apply --reverse --check docs/exec-plans/p3-002-r1-recovery-proposal/r1-exact-unapplied.patch` | 0 | Applied exact patch is reversible; check only |
| Root: `python infra/.tools/p3-002-r1-implementation/update_audit.py` | 0 | Current policy catalog/sizes/references and authorization refreshed; historical independent evidence untouched |

The [machine-readable verification](p3-002-r1-implementation-evidence/verification-results.json) contains exact commands, paths, exit codes, full comparisons and effective additions. [All scope cases](p3-002-r1-implementation-evidence/local-scope-cases.json) are fresh local results. Final documentation/repository/preservation checks and log hashes are in the artifact inventory. These pass local implementation QA with the disclosed lint warnings; they do not supply independent approval or prove full deployment lifecycle authorization.

## Documentation, file integrity and historical evidence

P3-002 records the explicit local authorization, exact patch/hash, tests, sizes and remaining release gates. Its status, protected risk, acceptance criteria, dependencies, approvals and release gates remain intact. Audit README/inventory/dispositions now distinguish latest R1 state from historical classifications. The matrix contains exact current foundation policies and sizes, refreshed action references, zero-based compact-boundary indexes and an explicit map of historical Sid labels. R1 adds scope to existing list actions; it does not add provider declarations or speculative lifecycle permissions. The original 183 disposition rows/counts are retained as history, with later independent-review refinement and new R1 status clearly linked. Prior AWS/Access Analyzer/simulation results remain historical; this session ran none of them.

Existing files changed in this session are the two patch paths, tasks/P3-002.yaml and six audit files: README.md, inventory-and-matrix.md, permission-matrix.json, validation-results.json, lifecycle-dispositions.md and lifecycle-dispositions.json. The [exact changed-file inventory](p3-002-r1-implementation-evidence/artifact-hashes.json) records their before/after raw SHA-256 values and all new report/evidence/helper/log hashes. [Preimplementation input hashes](p3-002-r1-implementation-evidence/preimplementation-input-hashes.json) identify the starting state, not the updated files.

Key applied raw-byte SHA-256 hashes:

| File | SHA-256 |
|---|---|
| `infra/lib/bootstrap-plan.ts` | `851597945ea88b1b1f054c6e054446aef50456723ec66af09d1afa0c42ff3747` |
| `infra/test/bootstrap-plan.test.ts` | `3117b20c9968d855a2df0bfbfc4736d28197ce6972d9a608ff4a0ccd630b8b99` |
| `tasks/P3-002.yaml` | `6050f45716130d170d213fa1fe63091e1f80533110998d0da534951520480890` |

The starting manifest contains 536 files; the other **527 remain byte-identical**, including all prior independent reports/evidence, original R1 proposal/report/register/custody plan, application source/tests, dependencies and frozen files. Ten frozen files match exact HEAD and their approved byte hashes. The excluded cleanup script was not opened, hashed, modified or executed. Generated templates, local account data and raw AWS evidence remain outside the publication scope. No file was staged, committed, pushed or published. This report's hash is in the artifact manifest, which excludes its own recursive hash.

## Remaining blockers and stopping point

R1 is locally implemented within the authorized scope. Fresh independent review/security QA of this exact applied patch remains pending: this implementing session cannot approve itself. A future committed head, hosted CI, final exact-head human approval and applicable owner-only decisions remain required. No local test result is a deployment approval.

F2 remains **PARTIALLY RESOLVED, NOT CLOSED**. The five uncertainties are ec2:DescribeInstances, ec2:DescribeVpcEncryptionControls, lambda:GetFunctionScalingConfig, logs:GetDataProtectionPolicy and ec2:DescribeAccountAttributes; conditional recovery/retry/update paths remain separately documented in the [residual register](p3-002-r1-residual-risk-register-2026-11-24.md). Historical denied R1 calls predate the GetRole correction; live handler selection/fatality after that correction remains unverified. Historical compact-boundary and recovery simulations are not fresh live-operation proof.

Before any fifth deployment, separately authorize/review installation and live readback of the mapping/dashboard identity corrections and selected R1 identity/boundary change; verify account/region/prerequisites and external policy intersections; resolve or explicitly disposition lifecycle risks; obtain an approved RDS deletion-protection/final-snapshot/recovery plan; give the retained automated backup its own retention/deletion decision; address three orphan app subscriptions while preserving foundation resources; and verify authorized notification delivery and billing coverage. The [custody plan](p3-002-r1-resource-custody-plan-2026-11-24.md) remains a proposal; none of its commands was executed. All live-state statements refer to the preserved independent review, not current AWS inspection.

No stack split or independently deployable-stack design was assessed or implemented. The 75-resource application remains intact, as the user requested deferring that assessment. Work stops after this local implementation report and awaits further instructions.
