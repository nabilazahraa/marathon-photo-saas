# P3-002 fifth deployment IAM audit

## Current R1 local implementation — 24 November 2026

The user explicitly authorized local application/testing of the exact R1 patch
and stated that Nabila delegated review/approval authority. AGENTS does not
prohibit delegated local implementation; its owner-only gates and final exact-head
approval remain reserved to nabilazahraa. This records local authorization only.

R1 is **implemented locally, pending fresh independent review/QA**: only
ListRolePolicies and ListAttachedRolePolicies on the exact Worker/DemoApi root
roles were added to ExecutionPermissions3 and ExecutionBoundary. Existing boundary
statement Sids alone were omitted for quota capacity. All prior scope/conditions,
denies, trust, other boundaries, mapping/dashboard grants and application controls
remain. Application (75) and restricted bootstrap (8) templates are unchanged.
EP3 is 4,257 characters; the boundary is 5,977, leaving 167. The current matrix
catalog and references use exact boundary statement indexes rather than Sids.

All **37 infrastructure tests and 1,029 scope cases pass**. Strict build,
credential-free synthesis, offline bootstrap-plan generation, repository/frozen,
whitespace and dependency audit pass; lint has zero errors/two existing W3005
warnings (exit 4). See the [final local implementation report](../p3-002-r1-local-implementation-2026-11-24.md)
and [exact evidence](../p3-002-r1-implementation-evidence/verification-results.json).
validation-results.json's `r1_implementation` section is the latest local record;
earlier checks/AWS results remain historical. No AWS or Git publication occurred.

F2 remains **PARTIALLY RESOLVED, NOT CLOSED**. The later independent live review
refines the original 49 outstanding rows; five applicability questions and
conditional recovery/update paths remain in the [residual register](../p3-002-r1-residual-risk-register-2026-11-24.md).
R1's actual early recovery branch after the GetRole fix remains untested. The
retained automated backup and three orphan app subscriptions require separate
[custody decisions](../p3-002-r1-resource-custody-plan-2026-11-24.md).
No new live simulation, independent approval or deployment-ready claim is made.

## Historical F1/F2 local remediation record — 24 November 2026

F1 is **locally remediated, pending fresh independent review/QA**. The new
`DashboardTagging` identity statement grants TagResource, UntagResource and
ListTagsForResource only on the account-specific global `MarathonPhotoDev`
dashboard ARN, through the `us-east-1` endpoint. It changes only
ExecutionPermissions3 relative to the previously reviewed candidate. The earlier
WorkerMappingTagging statement, application, restricted bootstrap and execution
boundary are unchanged.

F2 is **not closed**. All 75 resources, 34 profiles and 28 original read-handler
declaration gaps now have evidence-supported dispositions. The
[permission-by-permission table](lifecycle-dispositions.md) has 183 type/action
rows: 3 current-configuration tag permissions corrected by F1, 16 conditional
update/replacement/rollback rows, 131 inapplicable rows and 33 unresolved rows.
These are row counts, not distinct-action counts or confirmed deployment failures.
The [machine-readable dispositions](lifecycle-dispositions.json) give the exact
missing evidence, validation method and conditional minimum change for each row.
Every application resource also has a request/dependent-resource context assessment
in the [updated matrix](permission-matrix.json).

Pinned archived provider code is supporting historical evidence, not proof of
the deployed regional handler version. In particular, archived SNS code tolerates
denied data-protection reads, while archived RDS updates poll events and may reboot
a pending-reboot parameter group. Neither justifies blindly adding every declared
permission. No boundary expansion or speculative service grant was implemented.

Current tests: 35/35; build, synth, offline plan, repository/frozen checks, whitespace
and fresh online dependency audit pass. CloudFormation lint has zero errors and
two existing warnings (exit 4). Full details, comparisons against both HEAD and
the reviewed candidate, hashes, quota checks and blockers are in the
[separate remediation report](../p3-002-f1-f2-remediation-2026-11-24.md).
The new `remediation` section in validation-results.json records this session;
the prior top-level AWS/simulation/validation results below remain historical.
This remediation made **no AWS API calls** and grants no publication, independent
approval or deployment readiness.

## Historical pre-remediation audit and AWS observations

24 November 2026, Asia/Karachi. Branch: task/P3-002-mapping-tag-resource.
Git baseline and unchanged HEAD: 0a0c1647edd7d8306bb4e549c62e9de1348ac9c8.

**Fifth-deployment readiness: FAIL in the currently inspected live IAM state.**
The execution role's live ExecutionPermissions2 default policy is exactly the
baseline policy and lacks WorkerMappingTagging. The local source correction is
preserved and extended with the documented mapping read/untag permissions.
Applying this reviewed correction to AWS remains outside this task.

**Full lifecycle readiness of the local candidate: UNVERIFIED.** The inventory
and handler-permission audit cover all 75 resources, but published handler
permission lists include optional feature branches. Several declared read/update
permissions are absent, and their applicability has not been established for the
actual regional handler and request context. Passing synthesis, tests, policy
validation or the targeted simulations is not proof that every deployment API
will be authorized.

## Deliverables and evidence

- [All 75 logical resources and 34 resource-type profiles](inventory-and-matrix.md).
- [Full resource-by-resource permission matrix](permission-matrix.json): every
  declared create, read/stabilization, update, delete/rollback and collection-list
  permission; API mappings, supported ARN types and condition keys, identity and
  boundary statement references, deny candidates, model qualifications and
  synthetic primary-resource probes. Tag and tag-read actions are listed
  separately.
- [Validation and comparison results](validation-results.json): test/lint results,
  policy validation, sanitized live IAM observations, per-resource mapping
  simulations, policy sizes and exact generated-template comparisons.
- [Implementation](../../../infra/lib/bootstrap-plan.ts) and
  [regression tests](../../../infra/test/bootstrap-plan.test.ts).

The audit uses the current application template, stack source, foundation and
restricted-bootstrap generator, relevant tests and the exact baseline source.
AWS's [regional resource-provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html)
were retrieved for us-east-1, with all 34 required types present. Current
[AWS authorization data](https://docs.aws.amazon.com/service-authorization/latest/reference/service-reference.html)
was retrieved for the application services and optional dependencies. Schema
hashes, authorization data versions and per-action documentation links are
included in the matrix.

Raw public schemas, reproduction scripts, full policy-validation outputs,
read-only IAM responses, test logs and exact starting copies are ignored under
infra/.tools/p3-002-fifth-deployment-audit/. Tracked evidence uses symbolic or
synthetic account references; no participant data, secret values, credentials or
notification destinations were retrieved or recorded.

## Confirmed permission gaps and source correction

### Mapping tag lifecycle

Affected application resource:
WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661,
AWS::Lambda::EventSourceMapping.

The fourth-failure lambda:TagResource source fix was present at audit start.
CloudFormation's [mapping Tags documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-lambda-eventsourcemapping.html)
also explicitly requires lambda:UntagResource and lambda:ListTags for stack
management. Those actions were allowed on function ARNs but not mapping ARNs.

The existing WorkerMappingTagging statement now allows exactly:

- lambda:TagResource
- lambda:UntagResource
- lambda:ListTags

Its resource is the account-relative Lambda event-source-mapping ARN with only
the UUID portion wildcarded. The aws:RequestedRegion condition remains
us-east-1. It remains separate from WorkerInfrastructure's exact function ARNs.
No lambda:FunctionArn condition is applied: the
[Lambda authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_lambda.html)
supports that key on the mapping lifecycle APIs, but not these three tag APIs.
The mapping create/get/update/delete FunctionArn restrictions are unchanged.

The tag grant necessarily covers mappings in the selected account/region, rather
than identifying the worker by function ARN. The mapping UUID is service-generated.
This residual scope is explicit; no worker-only tag authorization is claimed.
Regression tests cover each new action, exact grant shape, account/region limits,
function/resource separation, prohibited extra actions and boundary deduplication.

### Live role inspection

Read-only STS verified the authorized development account. IAM Get/List calls
inspected bootstrap roles and their attached policy/default-boundary documents:

| Item | Observation |
|---|---|
| CloudFormation execution role | Only ExecutionPermissions1, 2 and 3 attached; no inline policies and no PowerUserAccess attachment |
| ExecutionBoundary | Live default v6 matches the restored restricted local policy |
| ExecutionPermissions1 and 3 | Live defaults match local generated policies |
| ExecutionPermissions2 | Live default v2 is exactly baseline 0a0c164; only WorkerMappingTagging is absent relative to the candidate |
| RuntimeBoundary | Live default document matches the local design |
| Deployment and file-publishing roles | Intended bounded policy attachments, no inline policies; same-account root trust constrained to one exact same-account role ARN |
| Lookup role | DisabledBoundary attached and assumption denied |
| Image-publishing role | Initial read timed out; successful retry confirms DisabledBoundary attachment, no inline policies and denied assumption. The application has no image assets |
| RDS service-linked role | AWSServiceRoleForRDS exists |
| Customer-policy version slots | ExecutionPermissions2 and ExecutionBoundary each have two retained versions; no policy version was created or deleted |

The execution role trusts only CloudFormation. The exact private operator ARN
in deploy/file-publishing trust still needs owner confirmation against the
approved operator record. An exact ARN shape is not proof of that human approval.

Targeted IAM simulation of the live role denied TagResource, UntagResource and
ListTags on a synthetic mapping ARN in the approved account/region; its boundary
allowed the actions. The policy readback independently proves the missing
identity grant. The simulator also reports context keys from other statements;
this is not an exhaustive live request-context test.

With the candidate identity documents and unchanged boundary, per-resource
simulation allowed all three mapping actions on the intended synthetic ARN with
no missing context. Wrong account, wrong resource region, unrelated function and
wrong requested region were denied. Multi-resource simulator summaries can show
implicitDeny when any negative case is included; the stored evidence reports
ResourceSpecificResults, not that misleading aggregate as a positive-case failure.
These [IAM simulations](https://docs.aws.amazon.com/IAM/latest/APIReference/API_SimulateCustomPolicy.html)
do not execute the simulated operations or prove all SCP, session-policy,
resource-policy and service behavior.

Thirteen additional negative safeguard cases denied the simulated database-1
modification/deletion, bootstrap bucket mutation, security topic/rule mutation,
foundation policy-version creation, budget modification and protected-stack
updates. These focused negatives preserve the inspected protections; they do
not exhaust every API or request context against those resources.

## Remaining permission coverage gaps

These are confirmed gaps in the local action lists relative to provider handler
declarations. They are not all confirmed calls for this model. The matrix retains
the exact declarations, phase and applicability qualification for each resource.
No broad action grant was added to make the list disappear.

| Area | Declaration gaps and qualification | Required disposition before claiming full coverage |
|---|---|---|
| Lambda functions | Read handler declares GetFunctionCodeSigningConfig, GetFunctionRecursionConfig, GetRuntimeManagementConfig and GetFunctionScalingConfig; all are absent. No code signing, capacity provider or custom runtime-management property is configured. | Establish which reads the current regional handler performs for these shells, then review narrowly scoped function-ARN grants if required. |
| EC2 VPC/subnets | DescribeNetworkAcls and DescribeVpcEncryptionControls are absent. The VPC has no configured encryption-control feature. | Resolve actual read/stabilization calls; do not add optional encryption-control writes. |
| EC2 associations and security groups | ReplaceRouteTableAssociation, rule-description update APIs and DescribeInstances deletion dependency are absent. Create-time tagging is allowed only through the existing ec2:CreateAction allowlist. General retagging and DeleteTags remain unavailable. | Check recovery/replacement/rollback paths and all parent-resource tag contexts; retain the restriction against arbitrary relabeling. |
| RDS | DescribeAccountAttributes is absent from the DBInstance read/create declarations. CreateServiceLinkedRole is deliberately explicitly denied; that prerequisite is satisfied by the inspected existing role. | Resolve read-path applicability; preserve service-linked-role administration separation. Validate default aws/rds key access, engine orderability, physical name and restore/snapshot behavior separately. |
| S3 | Thirteen recognized readback actions are absent, including logging, notification, analytics/inventory/metrics, replication, website, object-lock, ABAC, intelligent-tiering, metadata-table and resource-tag listing reads. GetBucketDefaultStorageClass appears in the schema but not the retrieved authorization action data. | Confirm actual default-feature read paths. Do not invent an IAM action from an unresolved schema/API name. The full list is in the S3 profile. |
| Logs | Read declarations include GetDataProtectionPolicy, DescribeIndexPolicies and DescribeResourcePolicies, which are absent. None of those features is configured. | Resolve default-feature read behavior before granting extra access. |
| SNS | GetDataProtectionPolicy is absent from the topic read declaration; no DataProtectionPolicy is configured. | Resolve whether the handler reads it unconditionally. |
| IAM roles | UpdateRoleDescription is absent; managed-policy attachment/detachment and boundary removal are deliberately unavailable. Current roles use inline policies and fixed boundaries. | Review description updates if needed; do not weaken boundary removal or managed-policy administration protections. |
| Optional dependencies | KMS filter encryption, ECR images, EFS, S3 Files, Lattice, VPN, replicas, secret replication, Redshift/DocumentDB and S3 table features are not configured. Collection list APIs are not equivalent to per-resource read APIs. | Do not add the provider's entire feature superset. Re-audit if enabling one of these features. |

There are 28 distinct action-name/read-declaration gaps across the full schema
superset, including clearly inapplicable VPN/Lattice branches and unresolved
metadata names. This count is not 28 confirmed initial-deployment blockers.
Some published schema permissions are API aliases: for example, DeleteBucketCors
authorizes s3:PutBucketCORS. The matrix normalizes such aliases using AWS's
operation-to-action data and preserves the raw declarations for traceability.

The remaining gaps require handler evidence, correct-context simulation or
sanitized existing request traces before expanding permissions. No trial
deployment or change set was used to discover them.

## Identity intersection and security restrictions

Effective identity permissions require a matching identity allow and boundary
allow, with matching resources/conditions and no applicable explicit deny.
[AWS boundary rules](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html)
also have resource-policy/session nuances. No reviewed application resource
policy grants the execution role a direct session-based bypass.

The local design preserves:

- Region rules for us-east-1, account-relative ARNs and required approved-account
  deployment inputs. The inspected profile's account was verified privately.
- Exact operator trust, restricted file publishing and application-only deployment
  scope; both restricted PassRole hops.
- RuntimeBoundary on exact runtime-role names/paths, and explicit execution denies
  on policy administration, boundary removal and security monitoring.
- Exact worker mapping lifecycle FunctionArn conditions; cleanup AddPermission
  service-principal restriction; all-target PutTargets ARN and non-null checks.
- Runtime S3 ResourceAccount conditions, conditional ETag deletes, private
  storage/queues, retained transport policies and disabled runtime activation.
- PostgreSQL 17.11, DescribeEngineDefaultParameters, log_min_messages=fatal,
  privacy/TLS parameters, database isolation and deletion protection.

Existing design exposure still needs change-set/security review: the execution
role can edit bounded runtime-role trust and allowed resource policies; the
foundation analyzer is detective. Network creation is account/region scoped,
but required project/env values are enforced on create-time tagging rather than
every untagged create request. Execution S3 lifecycle permissions use project
name prefixes without the runtime boundary's ResourceAccount condition.
These pre-existing exposures were not widened or silently approved.

The tag-only changes cannot grant writes to database-1, CDK bootstrap resources,
the security foundation, monitoring resources or budgets. Focused negative
simulation evidence is recorded in validation-results.json; it does not replace
an actual-context review of every operation or future additional policy.

## Exact generated changes and size limits

The exact baseline was rendered offline with the same pinned CDK dependencies.
The audit-start snapshot includes the prior local TagResource correction.

| Comparison | Complete difference |
|---|---|
| Foundation versus 0a0c164 | Only ExecutionPermissions2 changes: add WorkerMappingTagging with TagResource, UntagResource and ListTags on mapping ARNs and us-east-1 condition |
| Foundation versus audit start | Only add UntagResource and ListTags to the existing local WorkerMappingTagging statement |
| Foundation resources | 13 before and after; zero additions/deletions; all other resource properties and all non-resource content identical |
| ExecutionBoundary | Identical to baseline, audit start and inspected live default; no new action or broader boundary |
| Restricted bootstrap | Eight resources; identical to baseline and audit start |
| Application template | All 75 resource objects and all other content byte-identical to baseline and audit start |

Resolved policy character counts exclude whitespace and resolve CloudFormation
intrinsics before counting. The earlier conservative 6,068-character figure
included Fn::Sub wrapper keys; the actual ExecutionBoundary is 5,936 characters,
leaving 208 against the [6,144-character managed-policy limit](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_iam-quotas.html).

| Managed policy | Baseline | Audit start | Final | Limit |
|---|---:|---:|---:|---:|
| ExecutionPermissions1 | 4,124 | 4,124 | 4,124 | 6,144 |
| ExecutionPermissions2 | 3,897 | 4,116 | 4,157 | 6,144 |
| ExecutionPermissions3 | 3,735 | 3,735 | 3,735 | 6,144 |
| ExecutionBoundary | 5,936 | 5,936 | 5,936 | 6,144 |
| DeploymentBoundary | 1,602 | 1,602 | 1,602 | 6,144 |
| FilePublishingBoundary | 469 | 469 | 469 | 6,144 |
| RuntimeBoundary | 2,687 | 2,687 | 2,687 | 6,144 |
| DisabledBoundary | 103 | 103 | 103 | 6,144 |

The execution role has three attached managed policies. Runtime-role inline totals
are 770, 210 and 2,143 characters; each is below the 10,240-character role aggregate.
Application trust documents are 266, 180 and 130 characters. The source generator
still produces three execution managed policies; no quota exception is assumed.
All resource/action/condition checks are against current metadata, not a claim
that every optional dependency has been authorized.

The pretty application/foundation/bootstrap files are 74,896 / 52,682 / 11,886
bytes; minified equivalents are 50,825 / 29,691 / 7,144. The
[direct TemplateBody limit](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cloudformation-limits.html)
is 51,200 bytes. Use the reviewed URL/asset path or a verified minified body
when later authorized; do not pass an oversized pretty file as TemplateBody.
The existing application runbook already uses TemplateURL. No upload occurred.

## Validation results

| Check | Result and limits |
|---|---|
| npm test | PASS, exit 0: strict TypeScript build, 34/34 tests, zero skips/failures |
| npm run bootstrap:plan | PASS, exit 0: local rendering only |
| npm run synth | PASS, exit 0: no lookups, credentials/config disabled |
| Repository checker | PASS: conventions, YAML and raw frozen baseline hashes |
| git diff --check | PASS; final rerun recorded with the evidence |
| cfn-lint 1.60.1, us-east-1, all three templates | Zero errors; two pre-existing W3005 redundant dependency warnings; exit 4 is warning status, not a clean zero exit |
| CloudFormation ValidateTemplate | PASS, all three templates, exit 0; minified bodies have identical JSON content. Structural validation does not test execution permissions or deploy resources |
| Access Analyzer ValidatePolicy | 26 policy documents validated; zero errors, two existing literal-asterisk warnings |
| IAM metadata checks | No unsupported condition key or resource-scoped grant for a no-resource action found in the foundation allows; required multi-resource/request contexts are not thereby proved |
| Source/baseline preservation | Prior TagResource correction retained; cleanup script, application/DB code and unrelated files unchanged |
| Targeted IAM simulation | Intended mapping cases allowed in the candidate; unrelated account/region/function cases denied. Live mapping permissions remain denied without the identity statement. |

[ValidatePolicy](https://docs.aws.amazon.com/access-analyzer/latest/APIReference/API_ValidatePolicy.html)
used synthetic resource/account examples for semantic validation. The two
WILDCARD_WITHOUT_LIKE_OPERATOR warnings are the existing StringNotEquals
s3:if-match value "*", once in RuntimeBoundary and once in the worker inline policy.
That is a literal wildcard ETag being rejected, not a wildcard matching pattern.
Changing to a Like operator would change the delete protection; no change was made.

No actual API operation represented by the IAM simulations was performed.
Read-only STS/IAM inspection, IAM simulations, policy validation and CloudFormation
ValidateTemplate are the only account API calls in this audit. No stack/change-set operation, resource change,
SNS message, secret fetch, budget operation or database operation occurred.

## Rollback and remaining deployment requirements

1. Independently review/QA this protected IAM delta, run hosted CI on a future
   committed head and obtain the required exact-head human approval. This
   implementing session's audit is not its own independent approval.
2. Obtain a separate owner decision for any security-foundation policy update.
   The execution role cannot update its foundation policies. Review and verify
   the exact ExecutionPermissions2 default version after any later authorized
   update before considering an application retry.
3. Resolve the remaining provider/read/update/rollback applicability gaps.
   Check live physical IDs, resource ownership, all EC2 parent-resource tags and
   action/condition support in the actual request. The matrix's primary ARN
   examples are not a full multi-resource IAM simulation.
4. Confirm operator approval, session policies,
   SCP/RCP/VPC endpoint policies and any other resource policies affecting actual
   requests. A null OrganizationsDecisionDetail does not prove SCP permission.
5. Inventory current failed-stack/retained resources before a future update.
   Retained buckets, queues, secrets, attachments and SNS paths can cause name or
   ownership collisions. Retention preserves data and policies; it does not
   reconcile CloudFormation ownership.
6. Plan RDS deletion-protection/snapshot/retained-backup rollback explicitly.
   Verify default key access, engine/class orderability, TLS, grants and restore
   evidence. The [RDS service-linked-role prerequisite](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.IAM.ServiceLinkedRoles.html)
   is satisfied by the role read, but no DB compatibility test was run.
7. Keep worker concurrency zero, the SQS mapping disabled and cleanup disabled.
   Runtime activation, API upload integration, CORS, real participant data,
   biometrics, retention/deletion and payments retain their existing gates.
8. Obtain approved notification destinations and authorized confirmation/delivery
   evidence, plus separate billing-alert coverage. Operational alarms do not
   establish working email or spending controls.

No commit, push, merge, PR, deployment, change-set creation/execution or deletion
was performed. The known live identity-policy gap makes the fifth deployment
FAIL readiness now; the remaining permission/context work prevents a blanket
PASS for the candidate even after the narrow correction is eventually applied.
