# P3-002 final R1 recovery remediation: approval-blocked proposal

24 November 2026, Asia/Karachi. Prepared by the current Codex session acting as the requested local implementation engineer. This session drafted the patch; its verification is implementer QA, **not independent security approval or independent QA of this new patch**. No delegation was used.

**Outcome: exact proposal prepared and validated; implementation deliberately stopped.** The owner's attached request says, “If required owner authorization for the boundary change is absent, produce the exact proposed patch and stop before implementing it.” The preserved [independent live review](p3-002-independent-live-aws-security-qa-2026-11-24.md) calls the boundary proposal uninstalled and subject to separate protected-change review/QA and owner approval. Its companion records `PROPOSAL_ONLY_NOT_INSTALLED_NOT_APPROVED`. No separate owner authorization was located in the task/governance/review evidence. [AGENTS.md](../../AGENTS.md) requires protected-change review/full QA, records that ownership does not grant gate approval, and reserves applicable owner-only decisions/final exact-head approval to nabilazahraa. This is a project/user approval gate, not an automatic tool-review rejection.

No infrastructure source, test, task record, prior report or existing audit evidence was changed in this session. No patch was applied, even temporarily. No AWS API, deployment, bootstrap execution, change set, cleanup, live IAM update, Git staging, commit, push, PR or merge occurred. Public AWS documentation was read and npm's public dependency advisory endpoint was queried. The excluded rollback cleanup script was not opened, hashed, edited or executed.

## Exact deliverables and reviewed state

- Branch: `task/P3-002-mapping-tag-resource`.
- HEAD: `0a0c1647edd7d8306bb4e549c62e9de1348ac9c8`, unchanged. HEAD alone does not identify the existing uncommitted tagging corrections.
- [Exact unapplied source/test patch](p3-002-r1-recovery-proposal/r1-exact-unapplied.patch).
- [Machine-readable comparisons, policy sizes, commands and exit codes](p3-002-r1-recovery-proposal/verification-results.json).
- [All 1,029 local scope cases](p3-002-r1-recovery-proposal/local-scope-cases.json).
- [Preserved input byte hashes](p3-002-r1-recovery-proposal/preserved-input-hashes.json).
- [Residual F2/recovery risk register](p3-002-r1-residual-risk-register-2026-11-24.md).
- [Separate operational recovery and custody plan](p3-002-r1-resource-custody-plan-2026-11-24.md), including documented but unexecuted read-only and targeted mutation commands.
- [New artifact inventory and raw SHA-256 hashes](p3-002-r1-recovery-proposal/artifact-hashes.json), including this report. The manifest excludes its own recursive hash; this report does not embed a self-hash.

The current working tree's key preserved raw-byte SHA-256 values are:

| File | SHA-256 |
|---|---|
| `infra/lib/bootstrap-plan.ts` | `757c8098466731b1c7ca107e21fc80056ca927e200d14857331c344bdc845af1` |
| `infra/test/bootstrap-plan.test.ts` | `8cacc0d3de52357cd6a9c19ceb66f916da606b74eb94841c32c780d746639059` |
| `tasks/P3-002.yaml` | `6c8da0dd82237b7ba173b8717d33b83bb8996d99451ea6d8e0f8a2a511c0b12f` |
| `infra/lib/dev-stack.ts` | `49e8a7427ab4df9b566795e3385481c773f128bb538550d0e5e813e0159f429a` |
| `infra/test/dev-stack.test.ts` | `8de1c70829c7a9616086fc9e497890bc0171ca8164f8a6cbc0f996a7ea2a5ee8` |

All 528 files in the pre-proposal manifest (tracked files plus pre-existing untracked exec-plan evidence) were rehashed and remain byte-identical. Ten frozen baseline files match both their approved manifest and exact HEAD bytes. The complete relevant source/dependency/task/report/audit hash inventory is in preserved-input-hashes.json. Original tracked changes remain limited to the already changed bootstrap source, its tests and P3-002 task record. Existing untracked remediation/audit and independent-review artifacts remain. New publication artifacts are only the three R1 Markdown reports and four files in the proposal directory plus its hash manifest; no generated template or raw AWS evidence is proposed for publication. Ignored helper scripts/logs under `infra/.tools/p3-002-r1-proposal/` reproduce the offline verification and have separate hashes in that inventory.

## Proposed identity and boundary delta

The historical independent evidence records eight AccessDenied calls for `ListRolePolicies` and `ListAttachedRolePolicies` against Worker/DemoApi root roles during attempt-1 rollback and explicit deletion (23 November 2026 at approximately 16:33:40Z and 17:33:34Z). They predate the GetRole correction; their fatality or selection after that correction remains unverified. This is a recovery gap, not proof of another mandatory initial-create action.

The patch would append this statement to **ExecutionPermissions3 only**:

```json
{
  "Sid": "RootRecoveryPolicyReads",
  "Effect": "Allow",
  "Action": ["iam:ListRolePolicies", "iam:ListAttachedRolePolicies"],
  "Resource": [
    {"Fn::Sub": "arn:${AWS::Partition}:iam::${AWS::AccountId}:role/MarathonPhotoDev-Worker"},
    {"Fn::Sub": "arn:${AWS::Partition}:iam::${AWS::AccountId}:role/MarathonPhotoDev-DemoApi"}
  ]
}
```

The boundary would receive exactly the same authorization object with `Sid` omitted. Its five existing statements would retain every effect, action, resource and condition, with only their top-level optional `Sid` fields removed. There are no new deny exceptions, wildcard action compressions, trust changes, managed administrator policies, boundary splitting or unrelated grants. IAM is global; no fabricated regional ARN or request-region condition is introduced for these root-role reads. The [AWS IAM authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_iam.html) supports `role` resource scope for both list actions, with no dependent operation needed for this proposal. The account token resolves only to the stack's account; no other account ARN is added.

No existing statement has exactly the required two-resource, no-condition scope. In particular, the root GetRole/DeleteRole fallback also includes **Upload**. Adding the list actions there would overgrant Upload. Path-role statements have different resources/operations/conditions; merging would alter scope. The safe compact option is removal of optional statement identifiers, as [AWS documents Sid](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_sid.html), plus the separate exact R1 allow.

The proposed addition occurs **after** the existing execution-policy partitioning. This preserves the reviewed three managed-policy attachments and bootstrap template; inserting the statement into the input array could trigger a fourth partition under the unresolved-JSON heuristic. Exact final resolved quota tests still check all eight policies. Both existing tag grants remain in their original policies. Existing root GetRole/DeleteRole permissions for Worker/DemoApi/Upload and all canonical path-role permissions remain exact. Upload root list reads, unrelated roles, different accounts and additional root IAM writes remain denied in the tested intersection.

## Capacity and authorization equivalence

Counts are compact JSON characters after resolving Partition=`aws`, a 12-digit development account and Region=`us-east-1`; whitespace is excluded, strings are unchanged. Managed-policy quota is 6,144 characters per policy, not an aggregate allowance.

| Managed policy | Current | Proposed | Proposed headroom |
|---|---:|---:|---:|
| ExecutionPermissions1 | 4,124 | 4,124 | 2,020 |
| ExecutionPermissions2 | 4,157 | 4,157 | 1,987 |
| ExecutionPermissions3 | 4,013 | 4,257 | 1,887 |
| ExecutionBoundary | 5,936 | 5,977 | **167** |
| DeploymentBoundary | 1,602 | 1,602 | 4,542 |
| FilePublishingBoundary | 469 | 469 | 5,675 |
| RuntimeBoundary | 2,687 | 2,687 | 3,457 |
| DisabledBoundary | 103 | 103 | 6,041 |

Current boundary plus a Sidless standalone R1 statement would be 6,148 (four over). Sid-only compaction removes 171 characters, yielding 5,765; the exact R1 authorization adds 212, yielding 5,977. The current installed/source boundary is still 5,936: these proposed sizes do not describe a modification already made.

Proof is structural, not solely a sampled simulation: remove the one exact proposed R1 statement and compare each original boundary statement after deleting only its `Sid` key. Full policy equality holds, preserving Version, order, effects, action arrays, resources and all conditions. Restore the current ExecutionPermissions3 and ExecutionBoundary objects into the proposed full foundation and it equals the current foundation completely. This also proves trust, attachments, all explicit denies, four other boundaries and other resources remain exact. The proposal tests pin the compact baseline JSON hash to detect any additional authorization change.

The local evaluator runs the complete identity/boundary intersection for 972 IAM action/role/account/path cases plus 57 preserved mapping/dashboard scope cases. Only four before/after decisions change: each of the two read actions on each of the two exact root roles. Positive canonical path-role cases and negative Upload-root, suffix, unrelated path/role, other-account and root-write cases pass. Finite probes supplement the exact-object proof; they do not model every AWS policy layer. No AdministratorAccess or PowerUserAccess appears in generated policy/template content. Existing broad regional service ceiling statements remain as reviewed; the identity intersection is unchanged apart from R1.

## Full semantic template comparison

Whole JSON documents were compared, including metadata and non-resource sections; no normalization hides a property change. Exact HEAD source was obtained using `git show`, transpiled and rendered in memory. Application synthesis used matching CDK metadata context. The independently reviewed candidate is the preserved live-review candidate, not an invented baseline.

| Template | Resources | Current vs reviewed candidate | Proposed vs current/reviewed | Proposed vs HEAD |
|---|---:|---|---|---|
| Application | 75 | Exact equality | Exact equality | Exact equality |
| Restricted bootstrap | 8 | Exact equality | Exact equality | Exact equality |
| Foundation | 13 | Exact equality | Only ExecutionPermissions3 and ExecutionBoundary | ExecutionPermissions2 (existing mapping fix), ExecutionPermissions3 (existing dashboard fix plus R1), ExecutionBoundary (R1/Sid proposal) |

Canonical SHA-256 is sorted compact UTF-8 JSON, distinct from raw file hashes:

| Artifact | Canonical SHA-256 |
|---|---|
| Application, every compared version | `5b0c520208c0c76a4a626d95b7a85c1b20c88fec6217b40dd9d6437f19ede491` |
| Bootstrap, every compared version | `ef4b3029ca680ad302f3b44d85994093351bf7a9ab3c9a2a99a9c85a6d8552e6` |
| Foundation HEAD | `0a4b221c46fe8369e452c5bb66f28919ce2b15605a95d73919cd10412b0e3d8c` |
| Foundation current/reviewed candidate | `079d13f7f3d416f93a01a83bb1b350b83f5c4f220adc46d6bbd2a3c207ed7973` |
| Foundation virtual proposal | `86dd0c373a6c1ed8ab14aa1ec05ebd2e373e4a0840b4d0992068b1f3611e3a71` |
| Current ExecutionBoundary | `9eb17cce2c4040cda086e49c39bb28e3f2d069154e64b64d0579e7492bca853f` |
| Proposed ExecutionBoundary | `2c8cf869fec5ebde4e84de5a2060dd5ddfb6bd1dbb6cab15a16a4c31f36ef2cb` |

All 75 inventory logical IDs and properties remain unchanged by full equality. This preserves PostgreSQL 17.11 and prior RDS parameter/default-read fixes, encrypted/private/deletion-protected DB and Snapshot policies, both zero-concurrency workers, disabled event-source mapping and cleanup schedule, seven CloudWatch alarms, P3-023/P3-024 controls and runtime storage/security rules. WorkerMappingTagging, DashboardTagging and exact FunctionArn mapping lifecycle conditions are unchanged. The existing tagging scope remains all mappings in the same account/east-1, not only mappings for the worker; no narrower isolation is claimed. No application-template or bootstrap-template source change is in the patch.

## Fresh local verification and exact exit codes

Node 24.14.1, npm 11.11.0 and pinned TypeScript 5.9.3/CDK dependencies; repository verification used available Python 3.10.8. Project runtime versions remain recorded in the repository; hosted CI on the required toolchain is still outstanding. Current-source tests compile to ignored dist as normal. Proposal checking overrides the two TypeScript source texts only in a process-local compiler host/module cache, using strict `noEmit`; project files are never replaced. Proposal bootstrap/foundation JSON is written only to ignored evidence. The application source is identical, so the ordinary credential-free synthesis is also its proposed application template. No unrelated API/web/database/data tests were needed or run for this unchanged application delta.

Commands are from `infra` unless stated otherwise. Full command strings, cwd, environment overrides and exit codes are in verification-results.json; logs are ignored under `infra/.tools/p3-002-r1-proposal/`.

| Command/check | Exit | Exact result |
|---|---:|---|
| `npm.cmd test` | 0 | Current strict build and **35/35** tests; 0 failed/skipped/cancelled |
| `npm.cmd run build` | 0 | Current TypeScript build passes |
| `npm.cmd run bootstrap:plan` | 0 | Offline restricted templates generated |
| `npm.cmd run synth -- --output .tools/p3-002-r1-proposal/current-assembly --notices false` | 0 | `--no-lookups`, no credentials/config/metadata access; 75 resources |
| `node .tools/p3-002-r1-proposal/virtual-check.cjs` | 0 | Strict noEmit check of exact proposal source/tests; offline policy rendering |
| `node .tools/p3-002-r1-proposal/virtual-check.cjs tests` | 0 | **37/37** virtual proposal tests, including two added R1/equivalence tests; 0 failed/skipped/cancelled |
| `npm.cmd audit --audit-level=moderate --offline=false --json --cache .tools/p3-002-r1-proposal/npm-cache` | 0 | Fresh public registry response: **0 vulnerabilities at every severity** |
| Initial cfn-lint invocation with misspelled tools path | 1 | Could not import cfnlint; no template evaluated |
| Corrected cfn-lint runner, current application/bootstrap/foundation and proposed foundation, region east-1 | **4** | **0 errors, 2 existing W3005 warnings**, both redundant WorkerRole DependsOn entries in the unchanged application; no proposal/foundation/bootstrap warning |
| Root: `python scripts/check_repo.py` | 0 | Repository conventions, task YAML, Python AST and frozen raw-byte checks pass |
| Root: `git diff --check` | 0 | No tracked whitespace errors |
| Root: `git diff --cached --exit-code` | 0 | No staged changes |
| Root: `git apply --check --ignore-space-change docs/exec-plans/p3-002-r1-recovery-proposal/r1-exact-unapplied.patch` | 0 | Check only; patch not applied |
| Root: `git apply --check docs/exec-plans/p3-002-r1-recovery-proposal/r1-exact-unapplied.patch` | 0 | Strict check also passes; no patch applied |
| `node .tools/p3-002-r1-proposal/render-head.cjs` | 0 | Fresh exact-HEAD foundation/bootstrap and matching-context application |
| Root: `python infra/.tools/p3-002-r1-proposal/verify_proposal.py` | 0 | Whole-template/authorization/size comparisons; **1,029/1,029** scope cases; ten frozen HEAD/worktree files; all **528** starting files preserved |

During initial helper setup, strict virtual compilation exited 1 because the helper inherited the root cwd and could not locate Node types; setting its cwd to infra fixed the harness. It was not an implementation/source diagnostic and no source was changed to remedy it. The completed command ledger records the final strict run. The lint tools-path error and corrected warning exit above are retained rather than presented as a clean zero. The final artifact-reader helper initially exited 1 on Windows cp1252 decoding of UTF-8 prose; explicit UTF-8 fixed that. A second exit 1 detected the forward link to the not-yet-generated hash manifest; construction now permits only that expected output. New report whitespace and final repository/preservation checks, including these helper exits, are recorded in the artifact inventory.

## Historical evidence versus unverified live behavior

The preserved independent review—not this session—queried AWS and simulated policies. Its original/compact-boundary simulations have **18 identical resource decisions** (6 allowed, 12 implicitDeny); this session rechecked those recorded decisions. Its current R1 model has **10 implicitDeny** results; proposed model has **4 allowed and 6 implicitDeny**. These are historical model results, not fresh simulator calls or successful live IAM operations. They support scope but cannot prove the current handler will select/succeed in the early recovery branch, nor include every SCP/RCP/session/endpoint/resource-policy intersection. The earlier omitted-region simulator result used service request context; it is not a missing-context fail-closed proof. Local mapping/dashboard cases separately test missing context and deny it.

The five remaining F2 questions and conditional retry/update paths remain open as detailed in the residual register. No speculative permissions were added. Historical successful create/fallback following a denied getter does not prove all future read, drift, update, replacement or rollback paths. Current public schema declarations do not expose full deployed provider behavior. R1's selection/fatality after GetRole correction and prospective Upload-root recovery remain unverified.

## Publication, review and deployment blockers

The proposal is concrete enough for owner disposition and a fresh independent review. **It is not approved for implementation and is not a completed R1 remediation candidate for release.** The earlier local tagging candidate retains its prior bounded-publication recommendation; that is not approval of this new boundary delta. Do not publish or apply this patch under the current stopping instruction. No GitHub action was performed. Once selected/authorized, apply the exact reviewed patch, rerun canonical tests/synthesis/comparisons, update the task/audit with new evidence, obtain fresh independent review/QA, hosted CI on the future committed head and nabilazahraa's exact-head human approval. Substantive changes require new hashes/review. Existing task/audit files were deliberately left untouched on this approval-blocked path.

Remaining deployment blockers are: explicit boundary-change owner authorization; independent approval of the new patch; unresolved lifecycle risk disposition; a separately approved foundation installation of the existing mapping/dashboard statements and any selected R1 change with live default-policy/boundary readback; fresh account/region/prerequisite checks; approved deletion-protection, final-snapshot, automated-backup and orphan-subscription custody; authorized notification-delivery/cost evidence; and explicit applicable production_aws decisions before execution. The retained automated backup needs its own retention_deletion decision, not reuse of prior snapshot approval. Future worker activation/quota changes remain separate; all workers stay disabled.

This session stops at the approval-blocked proposal. No deployment-ready, phase-complete, independent-approval or fabricated human-approval claim is made.
