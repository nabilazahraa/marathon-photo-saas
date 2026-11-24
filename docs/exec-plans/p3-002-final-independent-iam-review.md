# P3-002 MS-01 final independent IAM review

24 November 2026. Reviewer: **fresh independent AI subagent `/root/ms01_independent_reviewer`**, acting as senior AWS security engineer and infrastructure QA reviewer. I did not implement or edit the reviewed source, tests, tasks, governance or earlier evidence. No further delegation occurred.

**Security verdict: PASS WITH FINDINGS for the exact local IAM correction. Applicable local infrastructure QA: PASS WITH FINDINGS. Publication: NO-GO for the complete current package because of MS-01-L1 below. Deployment/bootstrap: NO-GO; F2 remains PARTIALLY RESOLVED, NOT CLOSED.** This review does not approve a stack split, multi-stack IAM, production AWS operations, resource deletion, notifications or final release.

## Identity, authority and evidence

Reviewed branch: `task/P3-002-mapping-tag-resource`. Unchanged HEAD: `0a0c1647edd7d8306bb4e549c62e9de1348ac9c8`. HEAD alone does not identify this uncommitted candidate. Raw-byte SHA-256 values:

| Applied input | SHA-256 |
|---|---|
| `infra/lib/bootstrap-plan.ts` | `851597945ea88b1b1f054c6e054446aef50456723ec66af09d1afa0c42ff3747` |
| `infra/test/bootstrap-plan.test.ts` | `3117b20c9968d855a2df0bfbfc4736d28197ce6972d9a608ff4a0ccd630b8b99` |
| `tasks/P3-002.yaml` | `6050f45716130d170d213fa1fe63091e1f80533110998d0da534951520480890` |
| Exact R1 proposal patch | `86c53e6c2a1bb7ffefc5783856b63732e17d7409211e299565e47a6dd370171d` |

The [sanitized review companion](p3-002-final-independent-iam-review-evidence.json) records my prompt/scope, commands and exits, comparisons, controls, publication candidates and exact hashes. Fresh helpers, logs, generated templates and all 1,029 independently reconstructed decisions remain ignored under `infra/.tools/p3-002-ms01-independent-review/`; they are excluded from publication.

I read AGENTS.md first and assessed the implementation authorization record as authorization for **local implementation/testing only**. The user's statement that Nabila delegated authority is recorded as that user's statement, not independently authenticated delegation or an owner-only decision. AGENTS.md explicitly reserves owner-only gates and final exact-head human approval to nabilazahraa. The user explicitly authorized this fresh AI review. This report supplies independent AI security review and applicable local QA evidence under the existing Phase 3 exception; it supplies no owner-only or exact-head human approval. The older independent reports assessed earlier candidates and are historical evidence, not independent approval of R1.

## Findings and disposition

| ID / severity | Finding and disposition |
|---|---|
| **MS-01-L1 / Low / publication blocker** | `infra/test/bootstrap-plan.test.ts:163`, `:167`, `:168`, `:179`, `:180` contain five occurrences of the actual development-account literal. I verified the same five occurrences exist at HEAD; none was added by this IAM delta. The owner decision in `tasks/P3-001.yaml` says the account ID is not recorded in the repository, and `infra/README.md` excludes local account settings from commits. Republishing the complete changed test file carries those bytes forward. Account IDs are identifiers, not credentials; this is a project publication/privacy issue, not privilege escalation. Do not publish the current complete correction package. Use a separately authorized synthetic substitution and repeat affected tests/hash review before publication. I made no fix and intentionally omit the value. |
| **MS-01-L2 / Low / capacity** | ExecutionBoundary has 167 characters of remaining managed-policy capacity. It meets the hard quota, but later additions need explicit resolved-size checks; no speculative grants or redesign is approved. This is disclosed, not a current quota failure. |
| **F2 / existing Medium lifecycle risks / remains open** | Five unresolved applicability questions and conditional update/retry/recovery branches remain in the preserved residual-risk register. Local policy evaluation cannot establish current regional handler selection, tolerated versus fatal denial, external policy intersections or successful deployment/recovery. R1's observed denials predate the GetRole correction; this review does not assert that the corrected handler still selects or fatally fails that branch. |

No new Critical, High or Medium privilege-expansion defect was found in the applied correction. The findings above do not authorize partial publication without the test file. Historical proposal/register wording such as “unapplied” is retained as dated evidence; the later local implementation report explicitly supersedes the local blocked/unapplied status. Task/audit pending-independent-review statements describe their earlier recording point; this report adds later evidence without editing them or granting release approval.

## Independent authorization analysis

`WorkerMappingTagging` in ExecutionPermissions2 adds exactly `lambda:TagResource`, `lambda:UntagResource`, `lambda:ListTags` on `arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:event-source-mapping:*`, with `aws:RequestedRegion=us-east-1`. The existing boundary already enumerates these actions. UUIDs are generated; this grants tagging across mappings in the same account/region. **Worker-only mapping tagging isolation is not claimed.** The Lambda action-specific authorization table supports event-source-mapping resources for these actions and does not list `lambda:FunctionArn` for them. Mapping creation and get/update/delete remain separately restricted by the exact worker FunctionArn. [AWS Lambda authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_lambda.html).

`DashboardTagging` in ExecutionPermissions3 adds exactly `cloudwatch:TagResource`, `cloudwatch:UntagResource`, `cloudwatch:ListTagsForResource` on the account-specific **global** `dashboard/MarathonPhotoDev` ARN, with the approved us-east-1 request endpoint. It grants no unrelated dashboard/alarm scope or metric mutation. The existing regional boundary already lists the three actions. AWS documents dashboard tagging support and the ARN without a region segment. `aws:RequestedRegion` restricts the requested endpoint, not the physical location of a global resource. [CloudWatch authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_cloudwatch.html), [AWS global condition keys](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_condition-keys.html#condition-keys-requestedregion).

`RootRecoveryPolicyReads` in ExecutionPermissions3 adds only `iam:ListRolePolicies` and `iam:ListAttachedRolePolicies` on the two exact account-local root-path role ARNs `MarathonPhotoDev-Worker` and `MarathonPhotoDev-DemoApi`. ExecutionBoundary contains the identical authorization without Sid. Both list actions support role-level resource scope. There is no Upload-root list grant, wildcard role, other account, new root write, trust change, attachment change or PassRole expansion. Existing GetRole/DeleteRole fallback for three root names and canonical `/marathon-photo/dev/` role permissions remain exact. [AWS IAM authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_iam.html).

I independently proved Sid compaction by comparing complete generated objects: removing the exact new R1 statement from the applied boundary leaves precisely the original five statements with only their top-level Sid keys omitted, preserving Version, order, Effect, actions, resources and conditions. No action/resource/condition shortening or merging occurred. IAM Sids are optional identifiers. [AWS Sid documentation](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_sid.html).

My new evaluator consumes actual generated identity/boundary documents, resolves only synthetic account/partition/region values, checks explicit denies plus the identity/boundary intersection and fails on an unsupported applicable condition operator. It independently recomputed **1,029/1,029 cases** from the recorded request vectors: 972 IAM intersections and 57 mapping/dashboard cases. It did not call the earlier evaluator or trust its decisions. Exactly four decisions change from denied to allowed: the two R1 actions on each intended root role. Upload-root lists, other accounts/paths/suffixes and root-write negatives remain denied; preserved tag cases are unchanged. These finite local tests are not AWS simulation or a complete authorization engine. The complete-object delta proof supplies the stronger bound on unchanged authorization.

## Semantic comparison and protected controls

Fresh current synthesis and fresh HEAD-source synthesis, using matching CDK metadata context, compare as **whole JSON objects**, including metadata and non-resource sections. No fields were stripped for equality. Fresh foundation/bootstrap rendering imports the pinned local CDK template and directs output to the new review folder; it performs no AWS calls and does not overwrite old bootstrap evidence. Applied output also equals the previously validated proposal templates.

| Template | Count | Result / canonical sorted compact JSON SHA-256 |
|---|---:|---|
| Application | 75 | Entire template identical to fresh HEAD, pre-R1 and proposal: `5b0c520208c0c76a4a626d95b7a85c1b20c88fec6217b40dd9d6437f19ede491` |
| Restricted bootstrap | 8 | Entire template identical to HEAD and proposal: `ef4b3029ca680ad302f3b44d85994093351bf7a9ab3c9a2a99a9c85a6d8552e6` |
| Foundation | 13 | HEAD `0a4b221c46fe8369e452c5bb66f28919ce2b15605a95d73919cd10412b0e3d8c`; pre-R1 `079d13f7f3d416f93a01a83bb1b350b83f5c4f220adc46d6bbd2a3c207ed7973`; applied/proposal `86dd0c373a6c1ed8ab14aa1ec05ebd2e373e4a0840b4d0992068b1f3611e3a71` |

Against HEAD only ExecutionPermissions2, ExecutionPermissions3 and ExecutionBoundary differ. Against pre-R1 only ExecutionPermissions3 and ExecutionBoundary differ. Restoring these original policy objects yields exact complete foundation equality. Therefore existing explicit denies, the other four boundaries, trust documents, attachments, security monitoring and all other foundation/bootstrap properties remain preserved.

I separately inspected the protected controls: exact bounded PassRole hops; RuntimeBoundary required for canonical runtime-role creation; explicit denies on boundary removal, foundation policy/user/key/service-linked-role administration, Access Analyzer and foundation alert modification; exact operator trust and disabled lookup/image roles; no AdministratorAccess/PowerUserAccess. P3-024's account-bound S3 ceiling and retained detective monitoring remain; a boundary still does not prevent trust-policy changes, so deploy-time trust/resource-policy diff review remains necessary.

P3-023/P3-024 tasks, application source/tests and AGENTS.md have no HEAD diff and retain the recorded raw hashes. PostgreSQL 17.11, encrypted/private/deletion-protected DB and Snapshot deletion/replacement policies, both zero-concurrency functions, disabled mapping/cleanup schedule, seven alarms, account/region rules, no budget and opt-in originals-only CORS are preserved. Full application equality also preserves the remaining 75-resource configuration. No stack split or multi-stack permission was implemented or approved. The accepted architecture direction remains a separate proposal and is excluded from this publication package.

## Quotas and fresh local QA

Each managed-policy count below is compact JSON **after** resolving `aws`, a 12-digit synthetic account and `us-east-1`; all eight meet the non-adjustable 6,144-character limit. [AWS IAM quotas](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_iam-quotas.html).

| Policy | Characters | Remaining |
|---|---:|---:|
| ExecutionPermissions1 | 4,124 | 2,020 |
| ExecutionPermissions2 | 4,157 | 1,987 |
| ExecutionPermissions3 | 4,257 | 1,887 |
| ExecutionBoundary | 5,977 | 167 |
| DeploymentBoundary | 1,602 | 4,542 |
| FilePublishingBoundary | 469 | 5,675 |
| RuntimeBoundary | 2,687 | 3,457 |
| DisabledBoundary | 103 | 6,041 |

The pre-R1 boundary is 5,936; an uncompacted standalone R1 addition without Sid would be 6,148. Omitting only five existing Sids saves 171, then the exact new authorization adds 212: 5,977. Execution attachments remain three, other bootstrap roles one each. Application inline-policy template sizes are 541/228/2,213 characters; trust templates range 125–337. These unchanged intrinsic-containing template lengths are not claimed as exact live resolved sizes. They introduce no quota delta; exact private operator ARN/resource substitutions, current policy-version headroom and live account/service quotas still require separately authorized pre-installation readback. No live quota check occurred here.

The commands below ran fresh in this reviewer session, from infra unless marked root. AWS/CDK environment variables were removed by the runner; credentials/config pointed at absent files, metadata disabled, synthesis used `--no-lookups`. Public official AWS documentation browsing and the public npm advisory audit were the only network checks. No AWS CLI/API, role assumption, change set, bootstrap or deployment occurred.

| Command | Exit / outcome |
|---|---|
| `npm.cmd test` | 0; **37 passed**, zero failed/skipped/cancelled; includes TypeScript build |
| `npm.cmd run build` | 0 |
| `node .tools/p3-002-ms01-independent-review/render.cjs` | 0; current/HEAD foundation/bootstrap and fresh HEAD application; matching CLI metadata context |
| `npm.cmd run synth -- --output .tools/p3-002-ms01-independent-review/assembly --notices false` | 0; credential-free application synth |
| `npm.cmd audit --audit-level=moderate --offline=false --json --cache .tools/p3-002-ms01-independent-review/npm-cache` | 0; zero vulnerabilities at every severity |
| `python -c "from cfnlint.runner import main; main()" -t <fresh application> <fresh foundation> <fresh bootstrap> -r us-east-1 -f json` | **4**; zero errors, only two unchanged W3005 redundant WorkerRole dependencies |
| Root: `python infra/.tools/p3-002-ms01-independent-review/verify.py` | 0; 1,029 independent decisions, template/delta/equivalence/sizes and ten frozen files |
| Root: `python infra/.tools/p3-002-ms01-independent-review/reconcile.py` | 0; complete current audit policy/role catalogs equal generated documents, protected controls and publication finding |
| Root: `python scripts/check_repo.py` | 0; conventions, task YAML and frozen baseline |
| Root: `git diff --check`; `git diff --cached --exit-code` | Both 0; whitespace clean, nothing staged |
| Root: `git apply --reverse --check docs/exec-plans/p3-002-r1-recovery-proposal/r1-exact-unapplied.patch` | 0; check only, no reversal/mutation |

The initial sandbox test invocation exited 1 because Node could not spawn workers (`EPERM`), before test execution. The same credential-free local runner succeeded with local sandbox escalation. During reviewer-helper development I corrected default-empty request contexts, UUID false positives in the identifier scan, and CDK metadata context; final verifiers pass. No implementation fix was made. Ten frozen manifest files independently match approved raw hashes and exact HEAD bytes. Unchanged API/web/database runtime suites were not rerun for this IAM-only change; their prior results remain historical. Hosted CI on the eventual committed head is still required.

## Task/audit accuracy, publication boundary and remaining gates

I reconciled the complete foundation policy catalog, bootstrap role catalog, application role catalog and application policy catalog against fresh generated objects; they match exactly. Current size tables agree. The 75-resource/34-profile inventory and original 183-row disposition counts remain clearly historical, with later live-review refinement linked and F2 open. No current audit/task claim was found that turns implementer QA into independent or owner approval. The account-literal publication issue qualifies broader sanitized-publication claims; it must not be silently accepted as cleared.

The companion's **exact candidate publication allowlist** contains only the IAM source/test correction, P3-002 task and supporting audit/remediation/review/provenance files, with raw hashes. Every path outside it is excluded. The test entry is explicitly HOLD under MS-01-L1; this list identifies a bounded candidate, **not authorization to publish it**. Architecture assessment, cleanup scripts, raw AWS responses, generated templates, ignored tools/logs/cache, credentials, private destinations/endpoints and unrelated files are excluded. Do not stage a partial correction to bypass the blocker. Any byte-changing correction creates a new candidate requiring affected verification and renewed review of its hashes.

F2's five unresolved actions remain `ec2:DescribeInstances`, `ec2:DescribeVpcEncryptionControls`, `lambda:GetFunctionScalingConfig`, `logs:GetDataProtectionPolicy`, `ec2:DescribeAccountAttributes`; conditional retry/update branches remain separately documented. The historical live review supports the earlier inspected state only. This review performs no fresh AWS validation and does not claim those policies are installed, current prerequisites hold, external policy intersections permit the requests or the fifth deployment will succeed.

Before release: resolve MS-01-L1, obtain review/hosted CI on the resulting exact committed head and nabilazahraa's final exact-head human approval. Before AWS work: separately obtain applicable production_aws approval, authorized foundation installation/readback, private operator/account/region/prerequisite and quota verification, explicit lifecycle-risk disposition and an approved RDS recovery/final-snapshot/deletion-protection plan. The retained automated backup needs its own retention_deletion decision; three historical orphan app subscriptions and notification/billing delivery/custody remain unresolved. No cleanup, message, payment, biometric or real-participant authorization is inferred.

I changed only new reviewer report/evidence files and new ignored tooling/generated outputs. I did not open, hash, execute or edit `infra/cleanup-marathon-photo-rollback-third.ps1`; did not edit prior evidence or application/task/governance source; and did not stage, commit, push, open a PR, merge or make AWS changes. Review work stops here.
