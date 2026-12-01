# P3-002 multi-stack architecture assessment

24 November 2026, Asia/Karachi. **Recommendation: retain CDK/CloudFormation and use seven independent top-level application stacks, adding a durable Messaging stack to the six proposed boundaries. Finish the independent review of the existing IAM correction and publish it separately before implementing the refactor.** This is an architecture proposal, not implementation, release approval or deployment authorization.

The assessed worktree is `<workspace>`, branch `task/P3-002-mapping-tag-resource`, HEAD `0a0c1647edd7d8306bb4e549c62e9de1348ac9c8`. Existing uncommitted mapping/dashboard/R1 IAM corrections and evidence are preserved. No infrastructure source, task, governance or previous report is edited by this assessment. No AWS API, resource operation, bootstrap, deployment, change set, Git staging/publication/merge, real data or cleanup-script execution occurs. Public AWS documentation was consulted; it is distinct from account inspection. No delegation was used.

## 1. Evidence, authority and present architecture

Inputs include [AGENTS.md](../../AGENTS.md), SRS v1.0 in [requirements](../requirements/Marathon_Photo_SaaS_SRS_v1_0.docx), [current architecture](../architecture/current-architecture.md), [development runbook](../architecture/dev-aws-stack.md), [bootstrap security design](../architecture/p3-002-bootstrap-security.md), [P3-002](../../tasks/P3-002.yaml), [P3-023](../../tasks/P3-023.yaml), [P3-024](../../tasks/P3-024.yaml), the CDK entry point/source and tests, the complete local resource matrix, [independent live review](p3-002-independent-live-aws-security-qa-2026-11-24.md) and its evidence, and [latest R1 implementation report](p3-002-r1-local-implementation-2026-11-24.md). Explicit current decisions override older ownership, budget and deployment-status prose. In particular, there is no application Budget resource; current owner-only/final-approval rules are in AGENTS, not older architecture paragraphs.

`infra/bin/dev.ts` instantiates one top-level `DevStack`, `MarathonPhotoDev`. Its credential-free template has **75 resources, 34 types, 149 distinct resource dependency edges and 181 reference/dependency occurrences**. The dependency extraction includes Ref, GetAtt, implicit Sub references and explicit DependsOn; parameter/pseudo-parameter dependencies are accounted for separately below. This is the same application model used in the R1 verification, not newly deployed infrastructure. Canonical sorted compact JSON SHA-256 is `5b0c520208c0c76a4a626d95b7a85c1b20c88fec6217b40dd9d6437f19ede491`; raw template SHA-256 is `6a5e05c4d5c4d26b825d413e1f52fdccc0b8fe70560fc80150cf0a330f2d4459`.

The model creates one VPC/two AZs/six subnets/one NAT/S3 gateway endpoint, three SGs and four standalone DB connectivity rules, two buckets and two policies, two queues and two policies, one RDS instance with parameter/subnet groups, five secrets and one target attachment, three runtime roles and three inline policies, one shared worker log group, two disabled Lambda shells, disabled SQS mapping and cleanup rule/invoke permission, three retained SNS resources, seven alarms and one dashboard. There is no API/ECS/ALB/ECR/CloudFront/WAF/Cognito resource in these 75.

These stacks are deployment boundaries, not tenant boundaries. Preserve one shared relational source of truth with organization/event isolation: verified Cognito subject plus active user/membership/event assignment, transaction-local `set_config(..., true)` tenant context and fail-closed RLS, separate restricted LOGIN principals, and every P3-023 narrowed column/function grant. Infrastructure role or bucket-prefix access alone grants no organizer/event rights. Preserve P3-024 signed checksum/part-binding and image-validation controls; no S3-trigger replacement for authorized API completion, new participant session issuer, biometric activation or payment entitlement change is included. Frozen schema/baseline tests and reviewed migration history remain byte-for-byte protected; stack extraction is not permission to recreate the database schema or combine credentials.

The monolith simplifies references and gives one change set, but all in-progress application creation shares a rollback transaction. A Lambda tag failure can initiate rollback of an already-created DB/network; DB deletion protection can then stall that rollback. Retain/Snapshot policies preserve data but may leave detached resources and name collisions. Splitting limits automatic CloudFormation rollback to the failing stack; it does **not** make resource-provider calls infallible, eliminate stateful replacement risk or isolate permissions when an execution role is shared.

The previous live review is **historical evidence only**: four deleted application attempts, preserved CDKToolkit/foundation, one retained attempt-4 automated DB backup and three orphan app SNS subscriptions, including two pending and one confirmed. No active application stack was reported then. None of these observations is freshly verified here. Therefore the preferred next deployment is a reviewed fresh multi-stack creation **only if** a separately authorized inventory still confirms no active application ownership. Do not plan a live migration as though the 75 resources currently exist.

## 2. Recommended boundaries and alternatives

All names below have the exact prefix `MarathonPhotoDev`. Short names in tables denote their full stack names. Keep **CDKToolkit** and **MarathonPhotoDevSecurityFoundation** separate, with their existing physical resources, protected policies, security analyzer/rule/topic/subscription and asset storage intact.

| Top-level stack | Existing resources | Ownership / rationale | Required pre-existing application stacks |
|---|---:|---|---|
| MarathonPhotoDevNetwork | 35 | All networking, all three SGs and both directions of all DB connectivity rules; one owner prevents reciprocal SG dependencies | None |
| MarathonPhotoDevStorage | 4 | Original/preview buckets and their retained transport policies; independent data custody | None |
| MarathonPhotoDevMessaging | 4 | Processing queue, DLQ and their retained policies; durable jobs outlive a failed worker rollout | None, using exact cleanup-rule ARN contract C1 |
| MarathonPhotoDevDatabase | 9 | DB, PG/subnet group, bootstrap secret/attachment and four independent LOGIN secrets | Network |
| MarathonPhotoDevProcessing | 8 | Worker role/policy/log group, worker+cleanup functions, mapping, cleanup schedule/invoke permission | Network, Database, Storage, Messaging |
| MarathonPhotoDevApplication | 4 | Existing DemoApi/Upload roles and policies **now**; future compute only after a separate approved task | Database, Storage, Messaging; Network additionally when future compute is introduced |
| MarathonPhotoDevMonitoring | 11 | App SNS topic/policy/subscription, all seven alarms and existing dashboard | Database, Messaging, Processing |
| **Total** | **75** | Each existing resource has exactly one owner | Seven top-level application stacks |

The proposed six-stack variant is feasible if Processing owns all 12 queue/worker resources. It avoids the C1 expression rewrite and has less orchestration, but a failed initial Processing create can retain queues outside a successfully completed owning stack, creating import/custody work. **Prefer the seven-stack model** because durable queues have a different recovery lifecycle from worker code. If the owner declines C1 or a seventh stack, choose the six-stack variant explicitly; never create a Messaging↔Processing cycle.

All SGs stay in Network rather than assigning DB SG to Database and client SGs to Processing/Application. That alternative would require a separate connectivity owner or carefully placed standalone rules to avoid Network/Database/Processing cycles. Thirty-five Network resources are acceptable: they share a coherent low-frequency lifecycle and create no DB/storage rollback coupling. A new API SG still requires a reviewed Network change, not consumer-driven mutation.

Keeping DemoApi and Upload roles/policies together in Application preserves their trust/AssumeRole relationship. Putting Upload in Storage while its trust imports DemoApi and the DemoApi policy imports Upload would create a stack cycle. Application is an existing access scaffold, not a claim that API compute exists or is now authorized. It is not an empty/dummy stack.

## 3. Stack graph and cycle resolution

Arrows point **provider → consumer**. Solid edges are required by the full proposed templates; dashed edges are operational prerequisites or future dependencies. Shared foundation/bootstrap are outside the 75-resource allocation.

```mermaid
flowchart TD
  F[MarathonPhotoDevSecurityFoundation - preserve] -. RuntimeBoundary .-> P
  F -. RuntimeBoundary .-> A
  C[CDKToolkit - preserve] -. assets and restricted deployment .-> N
  C -. same deployment prerequisites apply to every stack .-> P
  N[Network - 35] --> D[Database - 9]
  N --> P[Processing - 8]
  S[Storage - 4] --> P
  Q[Messaging - 4] --> P
  D --> P
  S --> A[Application access scaffold - 4]
  Q --> A
  D --> A
  N -. future compute only .-> A
  Q --> M[Monitoring - 11]
  D --> M
  P --> M
```

The current resource graph is acyclic. A mechanical seven-way split would produce **Messaging → Processing → Messaging**: `ProcessingDeadLetterPolicy1EE9E753` references `UploadCleanupSchedule66CEE25C.Arn`, while the schedule target/mapping/functions refer to queues. Proposed resolution **C1** replaces **both** the DLQ policy's Allow ArnEquals and explicit Deny ArnNotEquals cleanup-rule GetAtt expressions with the same exact account/region-qualified contract:

`arn:${AWS::Partition}:events:us-east-1:${AWS::AccountId}:rule/marathon-photo-dev-upload-cleanup`

Keep the Rule Name fixed, no qualifier/wildcard, the EventBridge service principal, TLS deny, direct-DLQ-send deny, primary-queue RedriveAllowPolicy and all existing conditions. Messaging constructs this ARN from deployment account/region plus the reviewed fixed name, not a Processing output or a free-form caller ARN. Processing creates that exact disabled rule. Contract tests must prove resolved equality in both policy conditions and the actual schedule ARN, including wrong account/region/rule negatives. No broadening is proposed. Retain the same rule name so an unrelated future rule cannot be silently selected; creating that name remains restricted to reviewed templates/operators. This loses a CloudFormation ownership edge, so the deployment gate must validate the contract. Do not remove either condition to break the cycle.

S3 policies remain with their buckets and contain the existing TLS/public-access controls; runtime permissions live in consumer-owned inline policies. Do not add role-principal bucket-policy references back to consumers or use CDK grant helpers without inspecting which stack they mutate. Worker log group and shared worker role remain together in Processing. Lambda invoke permission and EventBridge target stay together there. Monitoring consumes metric identities but no resource consumes Monitoring's SNS topic today; do not introduce upstream topic references while moving alarms.

After the **single resource-pair edge** DLQ-policy→cleanup-rule is replaced by C1 (two GetAtt occurrences), the seven-stack graph has 11 distinct provider/consumer edges and is acyclic. Explicit resource DependsOn on Network routes/associations becomes a stack-level Network prerequisite; a cross-stack DependsOn cannot name another template's logical ID. Wait for Network terminal success and validation before Processing. The complete current graph and its full ownership map are in section 11; it is not inferred merely from component labels.

## 4. Cross-stack contracts, outputs and updates

Use same-account/us-east-1 **explicit versioned CloudFormation exports/imports** for stable producer IDs and metadata. Example namespace: `MarathonPhotoDev:Network:v1:VpcId`; names must be deliberate constants, not resource-dependent export names. Keep typed CDK interfaces between constructs, but assert exact exports in synthesis rather than relying on unstable auto-generated export hashes. CDK assembly dependencies mirror import direction and ordering-only prerequisites. No SSM parameters, lookup custom resources, nested stacks or new runtime configuration service are needed for this split. AWS documents export uniqueness, same-account/region scope and the prohibition on changing/deleting an imported export until consumers release it. [Fn::ImportValue](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/intrinsic-function-reference-importvalue.html).

| Producer contract | Export values / consumers | Security / lifecycle rule |
|---|---|---|
| Network v1 | VpcId; ordered worker and isolated DB subnet IDs with AZ metadata; Worker/DemoApi/DB SG IDs. Database consumes isolated subnets/DB SG; Processing consumes worker subnets/Worker SG. Future Application consumes API SG/subnets | No public DB ingress. Network owns route readiness and all 5432 ingress/egress rules. Export subnet/AZ pairs individually or as a typed ordered contract, not a lossy implicit AZ lookup |
| Database v1 | DB identifier, endpoint address/port, database name; worker secret ARN to Processing; app/identity/public secret ARNs to Application; identifier to Monitoring | Export **ARNs/metadata only**, never SecretString/passwords, dynamic-reference resolutions or bootstrap credentials. Bootstrap secret ARN is restricted operator metadata, not a runtime contract |
| Storage v1 | Originals/previews names and ARNs to Processing; originals name/ARN to Application | Consumers construct only existing reviewed prefixes. No object keys, participant data or policy mutation back to Storage |
| Messaging v1 | Queue URL/ARN/name and DLQ URL/ARN/name to Processing; primary URL/ARN to Application; metric queue names to Monitoring | Queue resource policies remain exclusively in Messaging. C1 is an exact constant contract, not an import from Processing |
| Processing v1 | Two function names/ARNs and worker log group name as needed for operational integration; current Monitoring uses worker/cleanup function names | No activation flag exported as authorization. No consumer grants unreviewed PassRole or changes function policies |
| Application v1 | DemoApi and Upload role ARNs for operator/integration metadata; future compute may consume them locally | Roles and their policies have one owner. Do not recreate these names in a second stack |
| Monitoring | Topic ARN/dashboard name/approval reference for operator handoff | Private email remains NoEcho input in Monitoring. No current upstream import; foundation alert path stays separate |

Do not export every CfnOutput indiscriminately. Private DB endpoints/ARNs must not enter public CI logs; the assessment uses only template expressions. A secret rotation behind an unchanged ARN does not require export replacement or reveal its value. Actual secret retrieval/caching and PostgreSQL LOGIN initialization remain reviewed runtime/bootstrap work, not CloudFormation side effects.

Replicate `ApprovedDevAccount` and the actual-account/us-east-1 rule in **every** top-level stack; do not rely only on CDK's environment. Keep BootstrapVersion contract/version 34 and restricted synthesizer settings. UploadOrigin and BrowserUploadsEnabled belong to Storage, preserving empty-default/no-CORS and originals-only exact-origin PUT/checksum/ETag behavior. CleanupOrganizationId/CleanupEventId belong to Processing with existing synthetic zero defaults and explicit reviewed scopes. ApprovedAlertEmail/AlertDestinationApproval belong to Monitoring. Runtime boundary ARN remains the fixed foundation-owned path. No parameter is a substitute for owner approval.

Independent update means a named consumer stack can update its own code/alarms/policy while unchanged producers already exist; it does not mean every stack can be created/deleted in arbitrary order. Imported values lock producer replacement. Use a versioned additive contract: publish v2 alongside v1, review/migrate each consumer, verify no remaining v1 imports, then retire v1 under the producer's custody plan. Never delete an export in the same change that still has deployed consumers. Do not use a mutable unversioned SSM parameter to bypass these safeguards. IAM policy/trust changes and service-compatible DB/schema rollout still require application coordination even without an import-value change.

## 5. Physical naming and restricted IAM compatibility

**Current IAM does not authorize these new stack names.** DeploymentBoundary's OnlyApplicationStack covers `stack/MarathonPhotoDev/*` only. This policy is both the deploy role's managed identity policy and its permissions boundary in the restricted bootstrap. Neither the bootstrap execution role nor its boundary grants the caller permission to create another stack.

The necessary future local IAM proposal is an explicit same-account/us-east-1 resource list for the seven names below, for the existing bounded create/change-set/update/read/rollback action set. Preserve `aws:RequestedRegion=us-east-1`, exact execution-role PassRole/PassedToService, file publisher scope, disabled lookup/image roles and security-operator separation. Keep legacy stack **read** access separately only as justified for historical recovery; do not keep unnecessary legacy mutation scope. Do not use `stack/MarathonPhotoDev*/*`: it would also cover the protected `MarathonPhotoDevSecurityFoundation` stack.

```text
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevNetwork/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevStorage/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevMessaging/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevDatabase/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevProcessing/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevApplication/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevMonitoring/*
```

Changing construct paths or stack names can change logical IDs and generated physical names; keeping a logical ID string in a new stack alone does not move a resource. [CDK resource preservation guidance](https://docs.aws.amazon.com/cdk/v2/guide/refactor.html). Simply accepting new default stack-derived names would break the existing S3, DLQ, RDS, log-group and SNS patterns. Prefer explicit, reviewed **legacy-compatible physical namespaces for fresh creation**, preserving the runtime boundary without expanding it. Examples below are **design choices**, not implemented names or claims of absence/availability. A future fresh inventory must check collisions/retained resources first. Existing resources, if any, keep their real physical identities through an approved migration; never rename them in place just to fit these examples.

| Name contract | Current behavior / split implication | Recommended fresh-create convention / required review |
|---|---|---|
| N-NET | AWS IDs and Name tags derive from constructs; EC2 scopes use account/region and project/env tags | Keep one VPC, existing CIDR/subnet layout/NAT/endpoint and exact custody tags; no security policy prefix expansion needed merely for new Network stack name |
| N-S3 | Generated originals/previews names currently match `marathonphotodev-originals*` / `marathonphotodev-previews*`; default Storage-derived names may not | For example `marathonphotodev-originals-${AWS::AccountId}-us-east-1-v1` and analogous previews. Preserve globally unique, lower-case names and all prefix policies. RuntimeBoundary and execution identity patterns then remain valid |
| N-Q | Primary name fixed `marathon-photo-dev-processing`; DLQ generated under `MarathonPhotoDev-ProcessingDeadLetter*` | Keep primary name; choose e.g. `MarathonPhotoDev-ProcessingDeadLetter-v1`. Preserve queue URL/ARN handoffs and RedriveAllowPolicy source ARN; new default `MarathonPhotoDevMessaging-...` does not match existing DLQ execution scope |
| N-DB | DB, subnet/parameter groups and snapshots use `marathonphotodev-*` execution patterns; new generated Database stack prefix may not | Explicit reviewed DB/group names within that existing namespace, e.g. `marathonphotodev-database-v1`, `marathonphotodev-subnets-v1`, `marathonphotodev-postgres17-v1`, where supported. Keep DBName `marathon_photo_dev`, PostgreSQL17.11 and all parameter corrections. **Final/rollback snapshot naming is provider-dependent**; do not assume an explicit DB name controls the CloudFormation snapshot name. Establish the actual final/replacement snapshot contract; if needed, propose only its exact new owned namespace in execution identity, not `snapshot:*` |
| N-SEC | Five exact `marathon-photo/dev/{bootstrap,app,identity,worker,public}` names already independent of stack name | Preserve all five names/ARN patterns, generated independent credentials, retain policies and bootstrap attachment ownership. No duplicate secret or adoption by name alone |
| N-IAM | Three fixed role names and `/marathon-photo/dev/` path; generated inline PolicyName strings | Keep role names/path/trust/RuntimeBoundary exactly; keep inline policies with their role owners. Inline policy logical names may change only in a reviewed semantic diff, not as a reason for extra IAM rights |
| N-LOG | Generated group must match `MarathonPhotoDev-WorkerLogs*` in execution/runtime ceilings | Choose a reviewed explicit name such as `MarathonPhotoDev-WorkerLogs-v1`, shared by both functions, same seven-day retention/Delete behavior; do not let new Processing-derived default fall outside the boundary |
| N-LAMBDA | Exact function and rule names already fixed | Preserve `marathon-photo-dev-worker`, `marathon-photo-dev-upload-cleanup`, cleanup rule of the latter name, exact FunctionArn checks and C1. Mapping UUID generated as before; never pin an obsolete mapping UUID |
| N-MON | SNS name currently generated under `MarathonPhotoDev-Alerts*`; seven alarm names and dashboard `MarathonPhotoDev` fixed | Choose e.g. `MarathonPhotoDev-Alerts-v1`, distinct from foundation topic. Keep all seven alarm names and exact global dashboard ARN. Do not rename dashboard to a Monitoring-prefixed default |

Do not introduce new explicit names into an already-deployed stateful resource by ordinary update: named replacements often cannot reuse the old name, and retained queues/buckets/secrets can collide. Naming examples are for the fresh-create branch of the recovery plan only. New contracts must be checked in rendered templates against both execution and runtime ceilings, including read/tag/delete/rollback and snapshot paths; matching an example string is not full lifecycle authorization.

### Required, conditional and unnecessary IAM changes

| Change / actor | Status and justification | Boundaries / limits |
|---|---|---|
| DeploymentBoundary explicit seven-stack ARN set | **Required before any multi-stack deployment**, with current bounded actions; negative tests for foundation/CDKToolkit/unrelated names/accounts/regions | Updates the deploy identity/boundary document; no blanket CloudFormation grant. Recalculate this policy's 6,144-character size independently of ExecutionBoundary |
| Shared execution service actions | **No new service action inherently required by exports or splitting the same 75 resource types** | Identity+boundary intersection remains mandatory; existing lifecycle uncertainties still apply. CloudFormation resolves imports; do not add ListExports to the service role merely because imports exist |
| Generated-name execution scopes | **Avoid most changes through N-* contracts**; if default new names or provider-generated snapshot namespaces are selected, exact service resource patterns need a separate justified proposal | S3/Logs name changes would also affect RuntimeBoundary, so prefer legacy-compatible names. Service-name edits generally affect execution identity; its regional service-action ceiling is already resource `*`. Do not conflate that with authorization for new IAM roles |
| WorkerMappingTagging | **Preserve exactly** three tag APIs on same-account/east-1 mappings | Mapping tagging remains account/region-wide, not worker-only; exact FunctionArn conditions remain separately on create/get/update/delete. No function tag expansion |
| DashboardTagging | **Preserve exactly** three APIs on global `dashboard/MarathonPhotoDev`, request endpoint east-1 | Empty ARN region is intentional; new stack name does not justify dashboard wildcard scope |
| RootRecoveryPolicyReads | **Preserve exactly** two list actions on root Worker/DemoApi in execution identity and ceiling | Those role names remain unchanged in Processing/Application. No Upload-root list permission or additional root mutation; recovery applicability remains unverified after GetRole fix |
| Runtime roles/path/PassRole | **No new role/action required for the existing scaffold** | Fixed path/RuntimeBoundary and current Lambda PassRole stay. No ECS PassRole is warranted until future compute is separately designed |
| Cross-stack inspection by operator/CLI | Establish exact caller needs from the eventual workflow. ListExports/ListImports/ListStackResources may be needed by a separately approved read-only contract checker | These are **conditional tool/operator reads**, not new runtime/CFN execution rights. Confirm action/resource support against [CloudFormation SAR](https://docs.aws.amazon.com/service-authorization/latest/reference/list_cloudformation.html); put Resource `*` reads only in the appropriate bounded inspection role where the API requires it |
| Recovery administration | Existing deploy policy omits DeleteStack, SetStackPolicy and UpdateTerminationProtection | Keep destructive/guardrail administration separate. Propose exact-stack operator permissions only if the approved workflow uses those APIs; do not silently grant teardown to the ordinary deploy role |
| Security foundation / bootstrap / protected resources | **No app privilege to edit them** | Preserve every explicit deny, protected `database-1`, foundation policies, Access Analyzer/security alerts, assets, RuntimeBoundary, both PassRole hops and disabled roles; security/bootstrap operator owns any future policy provisioning |
| Live refactor/import APIs | **Not needed for verified fresh creation**; conditional only if inventory finds managed/retained resources | A separate import/refactor operation needs exact resource/type support, service roles, IAM review and owner approval. Never pre-grant refactoring administration speculatively |

The current ExecutionBoundary is **5,977/6,144**, only **167 characters** spare. EP1=4,124; EP2=4,157; EP3=4,257; DeploymentBoundary=1,602; FilePublishingBoundary=469; RuntimeBoundary=2,687; DisabledBoundary=103. Preserve the R1 Sid-only compaction and every authorization field. Stack-name allowlisting changes DeploymentBoundary, not inherently ExecutionBoundary. Do not budget 167 characters as permission to add the five uncertain reads or future ECS/ECR/ALB permissions. Exact future sizes require the actual reviewed templates and policies.

### Shared versus dedicated execution roles

| Approach | Benefits | Risks / required work | Recommendation |
|---|---|---|---|
| Existing shared CloudFormation execution role, explicit stack allowlist | Smallest new security delta; preserves current bootstrap version/trust/role and R1 evidence; no new execution-role resources | Any allowed stack can invoke the shared service capabilities through its template; stack names isolate rollback, not privilege. Secret/resource-policy/trust edits remain sensitive | **Initial split path**, provided independent reviewers accept retained cross-stack privilege exposure and all controls/naming contracts. Not a least-privilege end state |
| Dedicated service role+boundary per stack | Network can lack IAM/secret mutation; worker failures cannot use DB/S3 administration; independent action quotas/ceilings | Separate security-operator provisioning, exact trust, identities/boundaries, per-stack synthesizer selection, role-to-stack pairing and lifecycle evidence; more IAM resources/maintenance. Shared RuntimeBoundary for application roles remains fixed | **Preferred hardening target after the ownership split**, in a separately approved security task; do not bundle unreviewed role creation into this assessment |

Target dedicated capabilities: Network→existing tagged EC2 lifecycle; Database→exact RDS/groups/snapshots/five secrets and observed dependencies; Storage→exact two buckets/config/security; Messaging→exact queues/policies; Processing→exact worker role/policy and two functions/mapping/logs/schedule; Application scaffold→exact DemoApi/Upload role management only; Monitoring→exact application alarms/dashboard/SNS. Consumer policies containing a secret ARN do not require the Application CloudFormation role to read its secret value. Do not copy the shared full ceiling to every dedicated role and call that least privilege.

The installed CDK synthesizer supports per-stack `cloudFormationExecutionRole` (confirmed in local default-synthesizer.d.ts); this requires no second CDKToolkit. The future deployment identity must pass only approved service roles to CloudFormation, with exact role-to-stack pairing using action-compatible `cloudformation:RoleArn` conditions and separately constrained inspection/execution flows. Every stack/action without RoleArn context needs its own compatible statement, not a blanket condition that breaks reads. [AWS authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_cloudformation.html).

AWS warns that once a stack has a service role, users authorized to operate that stack can use it even without their own PassRole permission. Role pairing and stack-operation access therefore need review together; a service role is not removable from an existing stack simply by omitting it later. [CloudFormation service roles](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-iam-servicerole.html). Keep bootstrap/foundation management with the separate security operator. Dedicated-role onboarding would be a separately approved additive foundation/security deployment; preservation means no destruction/recreation or app-admin access to those assets.

## 6. Sequential deployment and validation plan

This is a future operating design; **no command is authorized or executed here**. Use one explicitly selected top-level stack per step, with a reviewed template/change set and terminal-state gate. Do not run an all-stacks deployment that automatically advances after an unexamined dependency. A successful stack is not automatically destroyed because a later one fails.

| Step | Future operation | Required gate before advancing |
|---|---|---|
| 0 | Finish IAM correction review/CI/exact-head approval; approve architecture/ADR, physical names/contracts, operator and per-stack deployment sequence | Fresh independent security/full QA of applied R1; published exact head only after separate Git authorization; owner-only production_aws decisions cover exact stack/policy/template/account/region; no approval inferred from this design |
| 1 | Separately authorized fresh read-only inventory and custody review | Confirm no active legacy app; identify retained backup/snapshots, exact orphan subscriptions, names and any managed resources. Preserve CDKToolkit/foundation. Confirm billing notifications and monitored destinations before billable resources; historical subscription presence is not delivery evidence |
| 2 | Security operator installs only separately approved IAM/name/stack-allowlist changes and reads back defaults/trust | Restricted bootstrap remains version 34/private assets/disabled unused roles; no Administrator/PowerUser or unreviewed boundary change. Verify both tagging statements/R1 in actual effective documents; no default bootstrap |
| 3 | Network | CREATE_COMPLETE; expected one VPC, CIDR, two AZs, six subnet/route paths, one NAT/EIP, S3 gateway endpoint, no public DB, exact SG ports/source SGs/custody tags; no broad ENI dependencies or partial route assumption. Start time/cost budget; record snapshot of outputs |
| 4 | Database | CREATE_COMPLETE; 17.11/family/postgres17/fatal/privacy/TLS parameters, private encryption, correct groups, deletion protection, Snapshot policies, retained one-day automated backups and five independent retained secrets. Verify secret **metadata only**. SQL bootstrap/migrations/scoped LOGIN and restore evidence are separate approved gates; never run destructive dev tests |
| 5 | Storage | CREATE_COMPLETE; two private encrypted owner-enforced buckets, TLS≥1.2 policies retained, abort-multipart lifecycle, no notifications, CORS only exact approved optional originals origin. Review output and physical-name/boundary compatibility |
| 6 | Messaging | CREATE_COMPLETE; fixed primary/DLQ contracts, encryption/TLS, visibility720s/retention4d+14d/maxReceive20/byQueue, exact C1 allow+deny and retained policies. No test message without separate authorization; readiness/contract validation is not a runtime redrive test |
| 7 | Application access scaffold | CREATE_COMPLETE; only the four existing IAM resources, unchanged trust/path/boundary/secret/queue/Upload prefixes. No ECS/service/task/image role or compute added; verify Upload only trusts DemoApi |
| 8 | Processing | CREATE_COMPLETE; exact two disabled shells, shared log retention/permissions, worker secret only, bucket prefixes/conditional deletion/queue rights/ENI code deny; mapping disabled, both reserved limits0, cleanup DISABLED; C1 rule ARN exact; no bootstrap credentials or biometric capability. No invocation/activation |
| 9 | Monitoring | CREATE_COMPLETE; seven named alarms/thresholds/dimensions/actions, dashboard, retained app SNS TLS policy/destination. Private subscription confirmation and actual delivery test need explicit outbound authorization; approved receipt evidence required before relying on alarms |
| 10 | Final disabled-environment acceptance | Resource census75 with seven owners, export/import inventory, no duplicates/orphans beyond explicitly assigned custody, drift/identity/boundary/trust readback, dependency gates satisfied, billing coverage and recovery contacts. Worker activation remains a separate decision with actual asset/bootstrap/migration/quota evidence |

Network, Storage and Messaging have no application-stack prerequisites and could be provisioned in any order after step2; use the sequential order above initially for simpler evidence/custody. Application and Processing can update independently once their producers exist. Monitoring follows metric producers. Its final template has imports, so it is not independently creatable before them. During initial pre-Monitoring billable gates, rely on separately verified billing/foundation security coverage, bounded elapsed time and direct operator checks; foundation security findings are **not** substitutes for the seven application health alarms. Stop if validation cannot be completed promptly. An early SNS-only Monitoring phase is a possible separately reviewed operating variant, not silently assumed by this graph.

## 7. Failure isolation, replacement and targeted recovery

Do not automate reverse teardown of completed producer stacks. Pause orchestration, retain exact stack events and custody IDs privately, classify authorization versus configuration versus capacity failure, and recover only the affected stack using its actual status. Failed-create, failed-update and failed-rollback states require different operations. Existing [resource custody plan](p3-002-r1-resource-custody-plan-2026-11-24.md) supplies the exact-target/approval principles; its commands remain unexecuted.

| Failure / change | Isolation and response | Preserve / validate |
|---|---|---|
| Network creation fails | Database/Processing have not started. Recover/delete only the failed Network after resource/tag/ENI custody checks; no broad VPC cleanup. Failed NAT/EIP creation can still leave billable resources | Storage/Messaging if already created, foundation/bootstrap, unrelated VPCs. Do not proceed with partial route readiness |
| Database create fails | Only Database rolls back. Deletion protection may still stall DB cleanup; IAM DeleteDBInstance cannot override it. Inventory created secrets/attachment/snapshots/automated backups and obtain explicit data decisions | Network stays CREATE_COMPLETE; preserve private routes/SGs for recovery. Retained secrets require reconciliation/import before same-name retry |
| Storage create fails | Only Storage rolls back. Retained bucket+policy pairs can remain even if stack never completes | Network/Database remain. Do not empty buckets/delete policies or loosen names to retry. Assign custody and exact import/reconciliation plan |
| Messaging create/update fails | Stop consumers. Reconcile retained queues **with** policies and backlog; do not blindly recreate primary queue or replay jobs | All prior stacks. Preserve SQS/byQueue/C1 restrictions, job counts/leases/deduplication and approved retry procedure |
| Application role-scaffold fails | Recover that stack only; inspect trust/policy creation timing and root-role probes; never broaden R1 to Upload automatically | Database/Storage/Messaging/Network and Processing if already deployed. Remove no boundary; exact role-name collision needs custody review |
| Processing fails | Only worker resources roll back; do not destroy producers. Existing successful workers on an update should return to their prior disabled template; verify actual state, not assumed rollback success | Network/DB/buckets/queues remain owned by successful stacks. Worker/logs are Delete by current policy, so logs may vanish; preserve redacted events privately. Recreated functions retain same names/permissions and stay at0; no queue drain or schedule activation |
| Monitoring fails | Only Monitoring creation/update rolls back. Retained topic/policy/subscription may remain orphaned after failed create; separate completed infrastructure keeps running and accruing cost | Never delete foundation alerts. Freeze further use until seven alarms/delivery are restored; use direct operator/billing checks with a bounded recovery window |
| Cross-stack contract changes | Strong imports reject destructive producer/export updates rather than rolling all stacks back. Publish v2/migrate/retire in separate gated operations | Keep v1 resources and exports while any consumer depends on them. Check behavioral/schema/backward compatibility, not just CloudFormation success |
| Stateful resource replacement/deletion | Treat as a data migration, not a routine refactor; require exact owner retention/deletion and restore plan, staged names, backup proof and consumer drain/cutover | Preserve old DB/bucket/queue/secret and policy until rollback window/verification complete. No stack-level rollback can undo an unapproved data delete |

For RDS, preserve source DeletionProtection=true and both Snapshot policies. Any future operational exception must identify the exact failed app DB, pending modifications, final-snapshot intent/retention and automated-backup disposition; disable protection only under separate approval and re-read state before recovery. Do not set broad apply-immediately or skip-final-snapshot defaults. A successful DB stack must not be destroyed merely because Processing fails. Keep Network and required DB/secret context until DB recovery/retention is complete. Final snapshots and retained automated backups have different lifetimes and costs; restore-test evidence and owner custody are required for both.

The historically discovered automated backup is not a new Database stack resource or proof of a name collision. It needs its **own** retention_deletion decision; prior manual snapshot-deletion approval does not cover it. Three orphan application subscriptions likewise need exact-topic/owner verification and approved disposition; do not confirm pending subscriptions or recreate deleted topics to clean them up. SNS unsubscribe can have cancellation-message effects. Keep the foundation subscription/topic/rule separate. No old cleanup script or prefix-based delete loop should be reused for a seven-stack environment.

For eventual intentional teardown, stop producer traffic/keep workers disabled, approve preservation/drain/custody, release Monitoring imports under a verified alternate notification path, release Application/Processing imports, then handle stateful Database/Messaging/Storage under their own retention plans; Network is last after DB/ENIs/dependencies and imports are resolved. RemovalPolicy Retain keeps a physical resource but may remove stack ownership. Do not retarget a retained policy to a replacement and assume the old resource keeps its TLS deny. Never delete CDKToolkit or the security foundation as part of app teardown. Stack termination protection/stack policies are useful separately approved guardrails, not data retention or IAM boundaries; current properties are not changed here.

If fresh inventory finds a live legacy stack, stop the fresh-create path. Standard CDK re-scoping can replace resources. AWS documents retain/remove/import and a native refactoring workflow, with resource-type eligibility, no simultaneous property/create/delete changes, and a documented CLI maximum of five participating stacks; a seven-stack migration would require supported staged batches. [Resource import migration](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/refactor-stacks.html), [native stack refactoring](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stack-refactoring.html). CDK refactor is documented as preview, so do not assume the pinned CLI can safely migrate all 75. Check actual CLI/type support, parameter/pseudo-parameter restrictions, stack-policy constraints and every policy/attachment/resource type before removing ownership. C1/naming changes and migration must be separate reviewed steps. No dummy resources or new SNS topics should be added merely to keep a source stack nonempty without a separate decision.

## 8. Cost assessment

The recommended initial shared-role split allocates **the same 75 resources**: one VPC, one NAT/EIP, one database, two buckets, two queues, five secrets, two disabled functions, one log group, seven alarms and one dashboard. Exports/outputs and additional top-level stack records do not add VPCs, NATs, databases, endpoints or runtime traffic. All resource types are AWS-native; CloudFormation has no additional charge for AWS::* resource providers, while provisioned services and non-native extensions/hooks can carry charges. [CloudFormation pricing](https://aws.amazon.com/cloudformation/pricing/).

| Cost category | Single stack | Recommended split | Delta / caution |
|---|---|---|---|
| VPC/subnets/SGs/routes/S3 gateway endpoint | One shared topology | Same topology | No duplication or new paid interface endpoints |
| NAT and public IPv4 | One each | One each | No stack-count charge; NAT hours/data and IPv4 charge continue while preserved Network remains. Public rates cited by AWS include $0.045/NAT-hour and $0.005/IP-hour; at730h that is $36.50 before NAT data/transfer, unchanged by splitting. [AWS calculation](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/using-instance-addressing.html), [VPC pricing](https://aws.amazon.com/vpc/pricing/) |
| RDS, storage, CPU credits, backups | One private Single-AZ17.11 instance/gp3/retained backups | Same | Same configured capacity; preservation after later failure deliberately retains costs. Snapshots/retained backup storage remain extra |
| S3/SQS/Lambda/Secrets/logs/SNS/alarms/dashboard | Existing counts and usage | Same | No resource-count increase; retries, retained data, requests and notifications remain variable |
| Cross-stack imports | None | Metadata references | No new runtime network hop or image transfer caused by a stack boundary; same-AZ/cross-AZ traffic remains topology-dependent |
| Dedicated-role hardening option | One shared execution role | Additional per-stack IAM roles/policies/boundaries | Additional IAM objects/quota/review burden; no compute duplication. Exact policy count/quotas need separate design; not included in the75 |
| Orchestration/CI | One app deployment | Seven gated deployments | More operator/CI time, possible runner/artifact fees; no invented AWS automation service. Avoid a new Step Functions/pipeline stack unless separately justified |

The runbook's **$56.18 idle subtotal** is a historical 19 November planning estimate, not a new quote or current bill. With unchanged service capacity, its modeled subtotal would be the same for one versus seven stacks; only the packaging delta is zero. Do not reassert all historical RDS/CloudWatch rates as freshly verified. Actual current account charges, credits, taxes, retained backup size, transfer, CPU credits and notification usage were not inspected. The prior $150/month request is not a spending cap and no Budget exists in this application. Verify separately managed billing delivery and owner cost limits before any billable creation. Splitting improves custody but may **increase duration of charges after failure** because successful NAT/RDS stacks deliberately remain up; assign a recovery deadline and cost owner at each gate.

## 9. Implementation roadmap, reviews and PR strategy

The user's architecture direction is accepted as the assessment premise; **these boundaries/contracts, IAM changes, names, migration choices and retention procedures remain proposals**. Do not edit task/governance/architecture/SRS files during this assessment. Proposed work IDs below are planning labels, not newly created tasks or assigned owners.

| Proposed task | Dependencies | Acceptance / tests | Review and release gate |
|---|---|---|---|
| MS-01: Finish current IAM correction | Existing applied R1/tagging work | Fresh independent review of exact source/test/task/audit hashes;37 tests, 1,029 scope cases, full comparisons, lint warnings disclosed; preserve remaining F2/custody findings | Separate reviewer from implementing session; hosted CI/future exact-head human approval. Git publication requires separate request |
| MS-02: Approve stack ADR/contracts/names | This assessment; MS-01 disposition | Approve seven vs six stacks, one-owner75 map, C1, N-* names/snapshot verification, stable exports/deletion order, shared-role risk and dedicated-role follow-up | schema_or_security_invariant independent review; owner decisions for cost/custody; no deployment approval inferred |
| MS-03: Draft least-scope multi-stack deployment IAM | MS-02 | Explicit seven stack ARNs; exact action/condition support; excluded foundation/CDKToolkit/other accounts/regions; current name-pattern probes and quota budgets; no speculative F2 permissions | Protected independent security/full QA; security operator only for eventual policy installation |
| MS-04: Extract Network/Storage/Database/Messaging top-level constructs | MS-02 contracts; MS-03 proposal | Reconcile all producer resources to baseline with an explicit allowlist of only stack/name/reference/metadata changes; no missing or duplicate resources. Private/security/retention/Snapshot properties exact; Network35/Storage4/DB9/Messaging4. No lookups/custom resources | Full infrastructure tests/build/synth/CFN lint/audit; independent review of C1 and stateful resource custody |
| MS-05: Extract Application/Processing/Monitoring | MS-04 | Application4/Processing8/Monitoring11; exact trust/runtime policy semantics, Role paths/RuntimeBoundary, mapping tagging/FunctionArn, S3ResourceAccount/conditional delete, ENI source-function deny, all seven alarms; both workers0/mapping+schedule disabled | Independent protected-change review/full QA; no future ECS/worker activation scope |
| MS-06: Dependency/contract and IAM regression suite | MS-03–05 | Seven top-level templates, no nested-stack resource; union75 IDs through reviewed mapping; graph acyclic; all export/ImportValue pairs and subnet/AZ contracts validated; C1 resolved equality/negative probes; full action/resource/condition matrix across new names and both policy layers; each policy≤6144, no admin policy; no secrets in outputs/assets | Exact-head review/CI. Normalize only approved logical/physical-reference/metadata changes; never strip security properties to force a passing comparison |
| MS-07: Recovery/migration/operations runbook | MS-02–06 | Status-specific recovery; snapshot/final/automated-backup tests and approvals; retained policies/import capability per type; synthetic failure fixtures for each stack and dependency update; output/custody/cost/delivery gates | Separate explicit AWS/read-only/cleanup/outbound decisions; no destructive tests on marathon_photo_dev. Live fault exercises require their own approval |
| MS-08: Optional dedicated execution roles | Stable MS-06 split and evidence | Per-stack CFN-only trust, stack/role pairing, identity+boundary lifecycle simulation/probes, global quotas/policy sizes; preserve common RuntimeBoundary and foundation protections | Separate protected security change and owner-approved additive provisioning, not automatic follow-on |
| MS-09: Disabled-environment phased rollout | All applicable above approvals/evidence | Execute section6 one stack/gate at a time; record exact template/policy hashes and effective role, terminal readback, independent custody, no runtime activation | Explicit production_aws approval for each authorized operation; nabilazahraa owner-only/final exact-head requirements remain per AGENTS |

Testing must distinguish CDK dependency-graph validation, local IAM modeling, public schema/provider evidence, historical live observations and separately authorized real AWS behavior. Neither synth nor37/1029 tests alone validates all regional create/read/update/tag/delete/rollback paths. Preserve the five unresolved F2 actions and conditional update/retry branches in the new per-stack matrix; do not mark them resolved because ownership changed.

**Branch/PR sequence:** finish a bounded IAM-correction PR from the existing task branch after explicit publication authorization; exclude cleanup scripts, raw AWS/generated outputs and private data. Do not fold stack-name grants or architecture extraction into it. Keep this assessment as a separate documentation decision/PR, proposed branch `task/P3-002-multi-stack-assessment`. After the approved IAM change is merged by a human and architecture is accepted, create an authorized refactor branch from that exact merged baseline, e.g. `task/P3-002-multi-stack-refactor`; use reviewable producer/consumer/contract commits or dependent PRs with explicit bases. A stacked PR must name its prerequisite SHA; do not branch from the old HEAD while losing uncommitted R1 changes. IAM deployment-allowlist/dedicated-role work should have its own protected review boundary. No branch was created and no PR operation performed here; never merge automatically.

**Documentation amendments for a later task:** create a versioned ADR for top-level stack ownership, exports/C1/naming, service-role choice and custody. Update current-architecture/dev-aws-stack/bootstrap-security/runbooks and proposed task records to reflect the chosen model and remove stale single-stack/budget/status prose with historical attribution preserved. P3-023 SQL grants/RLS and P3-024 security requirements do not need weakening or reapproval as changed requirements; their invariants must survive tests. SRS does not prescribe one CloudFormation stack, so this split alone needs no functional SRS amendment. Record operational NFR-REL-03/recovery and NFR-CST-01/OBS evidence. Separately reconcile the SRS4.2 object-event wording with already approved API-completion-only queueing (P3-001#24); this assessment does not authorize S3 notifications, alter the SRS, enable faces or bring forward Phase6 ECS. Any new SLO, retention, availability or product scope would require a versioned owner decision rather than being implied by stack splitting.

## 10. Risks, trade-offs and remaining blockers

| Risk / importance | Assessment / required disposition |
|---|---|
| Shared execution privilege / High design consideration | Stack rollback separation is useful but shared role can still administer multiple components. Exact templates/resource policies/trust need independent review; choose explicitly whether initial shared-role exposure is acceptable, with dedicated hardening tracked separately |
| Stateful replacement, name collision and retained policy custody / High | No naive delete/recreate or source move. Verify actual state and import/refactor eligibility before ownership transfer; RDS final-snapshot namespace and restore evidence remain gating uncertainties |
| DLQ cycle resolution / Medium | C1 must be exact in both allow+deny and actual rule; no wildcard or removed deny. Validate SQS redrive/failed-delivery behavior under a separately authorized synthetic integration test |
| Export coupling / Medium | Strong imports deliberately limit arbitrary producer replacement/deletion; versioned rollout/rollback and consumer census needed. Runtime semantic changes can affect consumers even if export strings stay fixed |
| Monitoring created late / Medium | No automatic all-stack run; verify billing/security/direct operator coverage/time limits during construction, and stop use until health alarms/delivery exist. Foundation findings do not prove app health |
| Network single NAT / Existing dev trade-off | Two-AZ network still has one NAT availability/cross-AZ/cost trade-off; splitting neither fixes nor worsens this by itself. No second NAT or VPC is proposed |
| Provider lifecycle authorization / Existing open risk | F2 five uncertainties and conditional paths/R1 handler selection remain. Partition permission ownership without speculatively granting all declared handlers |
| Future compute / Scope risk | Application currently owns only existing IAM scaffold. ECR/image role, ECS/ALB/PassRole/quotas/identity/network changes and real worker assets are separate tasks/gates; no face/collection/payment/data expansion |
| Operational complexity / Low–Medium | Seven change sets/contracts/custodians replace one; a partially deployed environment is intentional and needs inventory/cost ownership. No global atomic rollback is provided |

Proceed with architecture implementation only after the boundary/contract/physical naming decisions and task authorization are recorded. Current applied R1 still needs fresh independent review/QA; hosted CI/future exact-head human approval remain. The delegated local implementation authorization in the prior turn did not grant AWS or owner-only release/custody decisions. AGENTS still reserves owner-only gates/final exact-head approval to nabilazahraa; this assessment changes no rule.

Deployment remains blocked on the separately reviewed stack-ARN/name compatibility changes, actual effective IAM installation/readback, unresolved lifecycle risk disposition, fresh inventory of legacy/retained resources, exact backup/orphan custody decisions, RDS recovery/snapshot/restore plan, approved destinations plus actual authorized notification delivery, billing/cost coverage, required hosted CI and each applicable owner-approved production_aws step. Historical orderability/quota/service-role checks are not current capacity guarantees. No deployment-ready or phase-complete claim is made.

## 11. Complete current resource ownership and dependency inventory

The matrix and complete resource graph below are extracted from the hash-verified 75-resource application, not a hand-picked list. Proposed owners contain each logical ID exactly once; ownership totals are Network 35 / Database 9 / Storage 4 / Messaging 4 / Processing 8 / Application 4 / Monitoring 11. **Current logical IDs are traceability identifiers, not a promise that CDK re-scoping preserves ownership or physical IDs.** A future refactor must provide an explicit before→after mapping.

`#n` points to the row number. Dependencies include both property references and explicit DependsOn; the complete graph uses these149 unique edges. Cross-stack columns name current external references as `#n.Ref`, `#n.Attribute` or `[order]`; `Ref` has the resource's normal CloudFormation return meaning (bucket name, queue URL, secret ARN, Lambda name, role name, subnet ID). `[order]` becomes a producer-stack completion gate, not an import of a route ID. All property references across owners become section4 contracts except row41's two cleanup ARN references replaced by C1. Non-resource inputs/rules/conditions are assigned in section4.

Security codes apply to **each row carrying that code**: NET=exact original private topology/tag restrictions, with all SG rules co-owned; BKT=private/SSE-S3/BPA/owner-enforced/lifecycle/no-notifications/CORS only originals; TLS=existing transport/TLS denies retained with target; MSG=SSE-SQS/retention/visibility/redrive controls, exact C1 exception only for DLQ policy; DB=17.11/private/encrypted/deletion-protected/Snapshot/parameter privacy settings; SEC=independent retained generated LOGIN/bootstrap custody, no runtime bootstrap access; ROLE=fixed path/trust/RuntimeBoundary, policy prefixes/conditions unchanged; LOG=shared pre-created seven-day group/write-only runtime logging; WORK=exact functions/mapping/ENI controls, worker+cleanup concurrency0/mapping disabled; SCHED=exact disabled cleanup rule/target/tenant scope and invoke principal; ALERT=retained owner-approved private app SNS/TLS/scoped CloudWatch publishing; OBS=all original alarm thresholds/dimensions/actions/dashboard, no participant data. Naming contracts N-* are defined in section5. D/R/S are Delete/Retain/Snapshot respectively, shown **DeletionPolicy / UpdateReplacePolicy**; D includes CloudFormation default deletion where no explicit policy is present. Retention does not itself retain stack ownership or authorize data deletion.

| # | Current logical ID | Resource type | Proposed owner | All direct dependencies | Current external references → proposed handling | Physical naming implications | Security/IAM implications | D / Rpl |
|---:|---|---|---|---|---|---|---|---|
| 1 | `Network1C6012B5` | `AWS::EC2::VPC` | Network | — | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 2 | `NetworkegressSubnet1SubnetDD9141E9` | `AWS::EC2::Subnet` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 3 | `NetworkegressSubnet1RouteTable785C18D9` | `AWS::EC2::RouteTable` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 4 | `NetworkegressSubnet1RouteTableAssociation99474F35` | `AWS::EC2::SubnetRouteTableAssociation` | Network | #3, #2 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 5 | `NetworkegressSubnet1DefaultRoute6B128370` | `AWS::EC2::Route` | Network | #26, #27, #3 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 6 | `NetworkegressSubnet1EIP83D80161` | `AWS::EC2::EIP` | Network | — | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 7 | `NetworkegressSubnet1NATGateway471A9240` | `AWS::EC2::NatGateway` | Network | #5, #6, #4, #2 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 8 | `NetworkegressSubnet2Subnet5FB97FE1` | `AWS::EC2::Subnet` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 9 | `NetworkegressSubnet2RouteTable9D1BC20A` | `AWS::EC2::RouteTable` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 10 | `NetworkegressSubnet2RouteTableAssociation38A7DCAA` | `AWS::EC2::SubnetRouteTableAssociation` | Network | #9, #8 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 11 | `NetworkegressSubnet2DefaultRouteC1AA2A20` | `AWS::EC2::Route` | Network | #26, #27, #9 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 12 | `NetworkworkerSubnet1SubnetF4DF6598` | `AWS::EC2::Subnet` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 13 | `NetworkworkerSubnet1RouteTable9D2BFAC1` | `AWS::EC2::RouteTable` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 14 | `NetworkworkerSubnet1RouteTableAssociationA3061155` | `AWS::EC2::SubnetRouteTableAssociation` | Network | #13, #12 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 15 | `NetworkworkerSubnet1DefaultRouteD04A10A4` | `AWS::EC2::Route` | Network | #7, #13 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 16 | `NetworkworkerSubnet2SubnetF1BCAEE3` | `AWS::EC2::Subnet` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 17 | `NetworkworkerSubnet2RouteTable5BD945D7` | `AWS::EC2::RouteTable` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 18 | `NetworkworkerSubnet2RouteTableAssociation488C1BFD` | `AWS::EC2::SubnetRouteTableAssociation` | Network | #17, #16 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 19 | `NetworkworkerSubnet2DefaultRouteD90B188F` | `AWS::EC2::Route` | Network | #7, #17 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 20 | `NetworkdatabaseSubnet1SubnetE06A12D6` | `AWS::EC2::Subnet` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 21 | `NetworkdatabaseSubnet1RouteTable92720FEF` | `AWS::EC2::RouteTable` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 22 | `NetworkdatabaseSubnet1RouteTableAssociation7461A8DA` | `AWS::EC2::SubnetRouteTableAssociation` | Network | #21, #20 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 23 | `NetworkdatabaseSubnet2Subnet71245F70` | `AWS::EC2::Subnet` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 24 | `NetworkdatabaseSubnet2RouteTable5DEE142D` | `AWS::EC2::RouteTable` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 25 | `NetworkdatabaseSubnet2RouteTableAssociationDD50C99E` | `AWS::EC2::SubnetRouteTableAssociation` | Network | #24, #23 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 26 | `NetworkIGW094D9CE3` | `AWS::EC2::InternetGateway` | Network | — | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 27 | `NetworkVPCGWDA581511` | `AWS::EC2::VPCGatewayAttachment` | Network | #1, #26 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 28 | `NetworkS3C0D10ADE` | `AWS::EC2::VPCEndpoint` | Network | #1, #21, #24, #3, #9, #13, #17 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: same private routing/custody tags; no new network | D / D |
| 29 | `WorkerNetwork4867F29F` | `AWS::EC2::SecurityGroup` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: existing443-only client or deny-all DB egress; rules local | D / D |
| 30 | `WorkerNetworktoMarathonPhotoDevDatabaseNetworkE4CACEEE5432C7C34177` | `AWS::EC2::SecurityGroupEgress` | Network | #33, #29 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: TCP5432 to exact DB SG only | D / D |
| 31 | `DemoApiNetwork965FA5F7` | `AWS::EC2::SecurityGroup` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: existing443-only client or deny-all DB egress; rules local | D / D |
| 32 | `DemoApiNetworktoMarathonPhotoDevDatabaseNetworkE4CACEEE54326DB86CFD` | `AWS::EC2::SecurityGroupEgress` | Network | #33, #31 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: TCP5432 to exact DB SG only | D / D |
| 33 | `DatabaseNetwork56A0AE36` | `AWS::EC2::SecurityGroup` | Network | #1 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: existing443-only client or deny-all DB egress; rules local | D / D |
| 34 | `DatabaseNetworkfromMarathonPhotoDevWorkerNetwork0382E0ED54325DAA256E` | `AWS::EC2::SecurityGroupIngress` | Network | #33, #29 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: TCP5432 from exact client SG only | D / D |
| 35 | `DatabaseNetworkfromMarathonPhotoDevDemoApiNetwork6B32EE3854325032735D` | `AWS::EC2::SecurityGroupIngress` | Network | #33, #31 | — | N-NET: generated AWS ID; new stack/path Name tags reviewed | NET: TCP5432 from exact client SG only | D / D |
| 36 | `Originals63BA965B` | `AWS::S3::Bucket` | Storage | — | — | N-S3: generated bucket name; pin legacy-compatible originals/previews prefix | BKT: originals-only optional CORS | R / R |
| 37 | `OriginalsPolicyF3AD4964` | `AWS::S3::BucketPolicy` | Storage | #36 | — | N-S3: attached to its bucket; no independent name | BKT/TLS: deny insecure/minimumTLS1.2; retain with bucket | R / R |
| 38 | `Previews34B4C4F9` | `AWS::S3::Bucket` | Storage | — | — | N-S3: generated bucket name; pin legacy-compatible originals/previews prefix | BKT: no CORS | R / R |
| 39 | `PreviewsPolicy713A1F85` | `AWS::S3::BucketPolicy` | Storage | #38 | — | N-S3: attached to its bucket; no independent name | BKT/TLS: deny insecure/minimumTLS1.2; retain with bucket | R / R |
| 40 | `ProcessingDeadLetter7ECE3777` | `AWS::SQS::Queue` | Messaging | — | — | N-Q: generated DLQ name; pin `MarathonPhotoDev-ProcessingDeadLetter-v1` | MSG: same encrypted queue/redrive model | R / R |
| 41 | `ProcessingDeadLetterPolicy1EE9E753` | `AWS::SQS::QueuePolicy` | Messaging | #40, #63 | #63.Arn (two policy conditions) → exact C1; no Processing import | N-Q: queue attachment, no independent physical name | MSG/TLS/C1: both exact cleanup conditions preserved | R / R |
| 42 | `Processing8219A923` | `AWS::SQS::Queue` | Messaging | #40 | — | N-Q: keep `marathon-photo-dev-processing` | MSG: same encrypted queue/redrive model | R / R |
| 43 | `ProcessingPolicyB583F103` | `AWS::SQS::QueuePolicy` | Messaging | #42 | — | N-Q: queue attachment, no independent physical name | MSG/TLS: retained transport deny | R / R |
| 44 | `DatabaseParameters4609B2CF` | `AWS::RDS::DBParameterGroup` | Database | — | — | N-DB: generated group name; pin reviewed legacy-compatible name | DB: same TLS/private/parameter or Snapshot protections | D / D |
| 45 | `DatabaseSubnetGroup7D60F180` | `AWS::RDS::DBSubnetGroup` | Database | #20, #23 | #20.Ref; #23.Ref | N-DB: generated group name; pin reviewed legacy-compatible name | DB: same TLS/private/parameter or Snapshot protections | D / D |
| 46 | `MarathonPhotoDevDatabaseSecret25E106533fdaad7efa858a3daf9490cf0a702aeb` | `AWS::SecretsManager::Secret` | Database | — | — | N-SEC: keep `marathon-photo/dev/bootstrap` | SEC: unchanged credential/target custody; no values exported | R / R |
| 47 | `DatabaseSecretAttachmentE5D1B020` | `AWS::SecretsManager::SecretTargetAttachment` | Database | #48, #46 | — | N-SEC: bootstrap secret/DB attachment; no second secret | SEC: unchanged credential/target custody; no values exported | R / R |
| 48 | `DatabaseB269D8BB` | `AWS::RDS::DBInstance` | Database | #33, #44, #45, #46 | #33.GroupId | N-DB: generated DB ID; pin legacy prefix; DBName stays `marathon_photo_dev` | DB: same TLS/private/parameter or Snapshot protections | S / S |
| 49 | `appLoginEA07F744` | `AWS::SecretsManager::Secret` | Database | — | — | N-SEC: keep `marathon-photo/dev/app` | SEC: unchanged credential/target custody; no values exported | R / R |
| 50 | `identityLoginF78D7171` | `AWS::SecretsManager::Secret` | Database | — | — | N-SEC: keep `marathon-photo/dev/identity` | SEC: unchanged credential/target custody; no values exported | R / R |
| 51 | `workerLoginADE03208` | `AWS::SecretsManager::Secret` | Database | — | — | N-SEC: keep `marathon-photo/dev/worker` | SEC: unchanged credential/target custody; no values exported | R / R |
| 52 | `publicLogin851F0C1F` | `AWS::SecretsManager::Secret` | Database | — | — | N-SEC: keep `marathon-photo/dev/public` | SEC: unchanged credential/target custody; no values exported | R / R |
| 53 | `DemoApiRole645D9D3A` | `AWS::IAM::Role` | Application | — | — | N-IAM: keep `/marathon-photo/dev/MarathonPhotoDev-DemoApi` | ROLE: same ECS account/source trust | D / D |
| 54 | `DemoApiRoleDefaultPolicy5BF8A044` | `AWS::IAM::Policy` | Application | #53, #42, #55, #49, #50, #52 | #42.Arn; #49.Ref; #50.Ref; #52.Ref | N-IAM: inline `DemoApiRoleDefaultPolicy5BF8A044`; path/name diff requires review | ROLE: exact consumer-owned grants/denies; no back-grant | D / D |
| 55 | `UploadRole66CFAE20` | `AWS::IAM::Role` | Application | #53 | — | N-IAM: keep `/marathon-photo/dev/MarathonPhotoDev-Upload` | ROLE: only DemoApi trusted | D / D |
| 56 | `UploadRoleDefaultPolicy918CA478` | `AWS::IAM::Policy` | Application | #36, #55 | #36.Arn | N-IAM: inline `UploadRoleDefaultPolicy918CA478`; path/name diff requires review | ROLE: exact consumer-owned grants/denies; no back-grant | D / D |
| 57 | `WorkerRole8DD27D41` | `AWS::IAM::Role` | Processing | — | — | N-IAM: keep `/marathon-photo/dev/MarathonPhotoDev-Worker` | ROLE: Lambda service trust; same boundary | D / D |
| 58 | `WorkerRoleDefaultPolicy1750E153` | `AWS::IAM::Policy` | Processing | #36, #38, #42, #59, #57, #51 | #36.Arn; #38.Arn; #42.Arn; #51.Ref | N-IAM: inline `WorkerRoleDefaultPolicy1750E153`; path/name diff requires review | ROLE: exact consumer-owned grants/denies; no back-grant | D / D |
| 59 | `WorkerLogsC1193B08` | `AWS::Logs::LogGroup` | Processing | — | — | N-LOG: generated name; pin `MarathonPhotoDev-WorkerLogs-v1` | LOG: seven-day retention; shared exact group | D / D |
| 60 | `Worker11F36D0F` | `AWS::Lambda::Function` | Processing | #48, #15, #14, #12, #19, #18, #16, #36, #38, #42, #40, #59, #29, #57, #58, #51 | #48.Endpoint.Address; #48.Endpoint.Port; #12.Ref; #16.Ref; #36.Ref; #38.Ref; #42.Arn; #42.Ref; #40.Arn; #40.Ref; #29.GroupId; #51.Ref; #15 [order]; #14 [order]; #19 [order]; #18 [order] | N-LAMBDA: keep `marathon-photo-dev-worker` | WORK: zero concurrency or disabled mapping; fixed IAM conditions | D / D |
| 61 | `WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661` | `AWS::Lambda::EventSourceMapping` | Processing | #15, #14, #19, #18, #42, #60 | #42.Arn; #15 [order]; #14 [order]; #19 [order]; #18 [order] | N-LAMBDA: generated mapping UUID; same fixed function | WORK: zero concurrency or disabled mapping; fixed IAM conditions | D / D |
| 62 | `UploadCleanup938E33F2` | `AWS::Lambda::Function` | Processing | #48, #15, #14, #12, #19, #18, #16, #36, #38, #42, #40, #59, #29, #57, #58, #51 | #48.Endpoint.Address; #48.Endpoint.Port; #12.Ref; #16.Ref; #36.Ref; #38.Ref; #42.Arn; #42.Ref; #40.Arn; #40.Ref; #29.GroupId; #51.Ref; #15 [order]; #14 [order]; #19 [order]; #18 [order] | N-LAMBDA: keep `marathon-photo-dev-upload-cleanup` | WORK: zero concurrency or disabled mapping; fixed IAM conditions | D / D |
| 63 | `UploadCleanupSchedule66CEE25C` | `AWS::Events::Rule` | Processing | #40, #62 | #40.Arn | N-LAMBDA/C1: keep `marathon-photo-dev-upload-cleanup` | SCHED/C1: DISABLED; same tenant/event scope/target/DLQ | D / D |
| 64 | `UploadCleanupScheduleAllowEventRuleMarathonPhotoDevUploadCleanupDA273ECA6D61366F` | `AWS::Lambda::Permission` | Processing | #62, #63 | — | N-LAMBDA: function policy statement, exact rule ARN | SCHED: events principal/exact SourceArn | D / D |
| 65 | `Alerts91F83244` | `AWS::SNS::Topic` | Monitoring | — | — | N-MON: generated topic; pin `MarathonPhotoDev-Alerts-v1` | ALERT: app-only path/destination/TLS; foundation separate | R / R |
| 66 | `AlertsPolicy425C338D` | `AWS::SNS::TopicPolicy` | Monitoring | #65 | — | N-MON: app topic policy attachment; preserve foundation exclusion | ALERT: app-only path/destination/TLS; foundation separate | R / R |
| 67 | `ApprovedAlertSubscription` | `AWS::SNS::Subscription` | Monitoring | #65 | — | N-MON: generated ARN/pending state; private approved email | ALERT: app-only path/destination/TLS; foundation separate | R / R |
| 68 | `DeadLetterVisibleBA204BF6` | `AWS::CloudWatch::Alarm` | Monitoring | #65, #40 | #40.QueueName | N-MON: keep `marathon-photo-dev-DeadLetterVisible` | OBS: exact metric/threshold/action or dashboard preserved | D / D |
| 69 | `QueueAge68CAA7D9` | `AWS::CloudWatch::Alarm` | Monitoring | #65, #42 | #42.QueueName | N-MON: keep `marathon-photo-dev-QueueAge` | OBS: exact metric/threshold/action or dashboard preserved | D / D |
| 70 | `WorkerErrorsDD2E3D24` | `AWS::CloudWatch::Alarm` | Monitoring | #65, #60 | #60.Ref | N-MON: keep `marathon-photo-dev-WorkerErrors` | OBS: exact metric/threshold/action or dashboard preserved | D / D |
| 71 | `CleanupErrorsA90E0E15` | `AWS::CloudWatch::Alarm` | Monitoring | #65, #62 | #62.Ref | N-MON: keep `marathon-photo-dev-CleanupErrors` | OBS: exact metric/threshold/action or dashboard preserved | D / D |
| 72 | `WorkerThrottles52093378` | `AWS::CloudWatch::Alarm` | Monitoring | #65, #60 | #60.Ref | N-MON: keep `marathon-photo-dev-WorkerThrottles` | OBS: exact metric/threshold/action or dashboard preserved | D / D |
| 73 | `DatabaseLowStorage136FF46B` | `AWS::CloudWatch::Alarm` | Monitoring | #65, #48 | #48.Ref | N-MON: keep `marathon-photo-dev-DatabaseLowStorage` | OBS: exact metric/threshold/action or dashboard preserved | D / D |
| 74 | `DatabaseCpuAA74764B` | `AWS::CloudWatch::Alarm` | Monitoring | #65, #48 | #48.Ref | N-MON: keep `marathon-photo-dev-DatabaseCpu` | OBS: exact metric/threshold/action or dashboard preserved | D / D |
| 75 | `Operations993AC38D` | `AWS::CloudWatch::Dashboard` | Monitoring | #48, #42, #40, #60 | #48.Ref; #42.QueueName; #40.QueueName; #60.Ref | N-MON: keep global dashboard `MarathonPhotoDev` | OBS: exact metric/threshold/action or dashboard preserved | D / D |

The complete original resource graph is shown below; edges point provider→consumer. The only edge proposed for expression removal is `#63 → #41` under C1; within the original graph it remains shown. All other original edges stay within their owner or become the explicit cross-stack contracts/order gates above.

<details>
<summary>Complete 75-node / 149-edge current dependency graph</summary>

```mermaid
flowchart TD
  subgraph Network
    r1["1 VPC"]
    r2["2 Subnet"]
    r3["3 RouteTable"]
    r4["4 SubnetRouteTableAssociation"]
    r5["5 Route"]
    r6["6 EIP"]
    r7["7 NatGateway"]
    r8["8 Subnet"]
    r9["9 RouteTable"]
    r10["10 SubnetRouteTableAssociation"]
    r11["11 Route"]
    r12["12 Subnet"]
    r13["13 RouteTable"]
    r14["14 SubnetRouteTableAssociation"]
    r15["15 Route"]
    r16["16 Subnet"]
    r17["17 RouteTable"]
    r18["18 SubnetRouteTableAssociation"]
    r19["19 Route"]
    r20["20 Subnet"]
    r21["21 RouteTable"]
    r22["22 SubnetRouteTableAssociation"]
    r23["23 Subnet"]
    r24["24 RouteTable"]
    r25["25 SubnetRouteTableAssociation"]
    r26["26 InternetGateway"]
    r27["27 VPCGatewayAttachment"]
    r28["28 VPCEndpoint"]
    r29["29 SecurityGroup"]
    r30["30 SecurityGroupEgress"]
    r31["31 SecurityGroup"]
    r32["32 SecurityGroupEgress"]
    r33["33 SecurityGroup"]
    r34["34 SecurityGroupIngress"]
    r35["35 SecurityGroupIngress"]
  end
  subgraph Storage
    r36["36 Bucket"]
    r37["37 BucketPolicy"]
    r38["38 Bucket"]
    r39["39 BucketPolicy"]
  end
  subgraph Messaging
    r40["40 Queue"]
    r41["41 QueuePolicy"]
    r42["42 Queue"]
    r43["43 QueuePolicy"]
  end
  subgraph Database
    r44["44 DBParameterGroup"]
    r45["45 DBSubnetGroup"]
    r46["46 Secret"]
    r47["47 SecretTargetAttachment"]
    r48["48 DBInstance"]
    r49["49 Secret"]
    r50["50 Secret"]
    r51["51 Secret"]
    r52["52 Secret"]
  end
  subgraph Application
    r53["53 Role"]
    r54["54 Policy"]
    r55["55 Role"]
    r56["56 Policy"]
  end
  subgraph Processing
    r57["57 Role"]
    r58["58 Policy"]
    r59["59 LogGroup"]
    r60["60 Function"]
    r61["61 EventSourceMapping"]
    r62["62 Function"]
    r63["63 Rule"]
    r64["64 Permission"]
  end
  subgraph Monitoring
    r65["65 Topic"]
    r66["66 TopicPolicy"]
    r67["67 Subscription"]
    r68["68 Alarm"]
    r69["69 Alarm"]
    r70["70 Alarm"]
    r71["71 Alarm"]
    r72["72 Alarm"]
    r73["73 Alarm"]
    r74["74 Alarm"]
    r75["75 Dashboard"]
  end
  r1 --> r2
  r1 --> r3
  r1 --> r8
  r1 --> r9
  r1 --> r12
  r1 --> r13
  r1 --> r16
  r1 --> r17
  r1 --> r20
  r1 --> r21
  r1 --> r23
  r1 --> r24
  r1 --> r27
  r1 --> r28
  r1 --> r29
  r1 --> r31
  r1 --> r33
  r2 --> r4
  r2 --> r7
  r3 --> r4
  r3 --> r5
  r3 --> r28
  r4 --> r7
  r5 --> r7
  r6 --> r7
  r7 --> r15
  r7 --> r19
  r8 --> r10
  r9 --> r10
  r9 --> r11
  r9 --> r28
  r12 --> r14
  r12 --> r60
  r12 --> r62
  r13 --> r14
  r13 --> r15
  r13 --> r28
  r14 --> r60
  r14 --> r61
  r14 --> r62
  r15 --> r60
  r15 --> r61
  r15 --> r62
  r16 --> r18
  r16 --> r60
  r16 --> r62
  r17 --> r18
  r17 --> r19
  r17 --> r28
  r18 --> r60
  r18 --> r61
  r18 --> r62
  r19 --> r60
  r19 --> r61
  r19 --> r62
  r20 --> r22
  r20 --> r45
  r21 --> r22
  r21 --> r28
  r23 --> r25
  r23 --> r45
  r24 --> r25
  r24 --> r28
  r26 --> r5
  r26 --> r11
  r26 --> r27
  r27 --> r5
  r27 --> r11
  r29 --> r30
  r29 --> r34
  r29 --> r60
  r29 --> r62
  r31 --> r32
  r31 --> r35
  r33 --> r30
  r33 --> r32
  r33 --> r34
  r33 --> r35
  r33 --> r48
  r36 --> r37
  r36 --> r56
  r36 --> r58
  r36 --> r60
  r36 --> r62
  r38 --> r39
  r38 --> r58
  r38 --> r60
  r38 --> r62
  r40 --> r41
  r40 --> r42
  r40 --> r60
  r40 --> r62
  r40 --> r63
  r40 --> r68
  r40 --> r75
  r42 --> r43
  r42 --> r54
  r42 --> r58
  r42 --> r60
  r42 --> r61
  r42 --> r62
  r42 --> r69
  r42 --> r75
  r44 --> r48
  r45 --> r48
  r46 --> r47
  r46 --> r48
  r48 --> r47
  r48 --> r60
  r48 --> r62
  r48 --> r73
  r48 --> r74
  r48 --> r75
  r49 --> r54
  r50 --> r54
  r51 --> r58
  r51 --> r60
  r51 --> r62
  r52 --> r54
  r53 --> r54
  r53 --> r55
  r55 --> r54
  r55 --> r56
  r57 --> r58
  r57 --> r60
  r57 --> r62
  r58 --> r60
  r58 --> r62
  r59 --> r58
  r59 --> r60
  r59 --> r62
  r60 --> r61
  r60 --> r70
  r60 --> r72
  r60 --> r75
  r62 --> r63
  r62 --> r64
  r62 --> r71
  r63 --> r41
  r63 --> r64
  r65 --> r66
  r65 --> r67
  r65 --> r68
  r65 --> r69
  r65 --> r70
  r65 --> r71
  r65 --> r72
  r65 --> r73
  r65 --> r74
```

</details>

## 12. Assessment verification and preserved evidence

Fresh local assessment checks (not AWS tests):

| Check | Result |
|---|---|
| Expected branch/HEAD and prior R1 file manifest | Match; exact source/task/audit/report hashes preserved |
| Application template hash/resource inventory | Canonical hash above; 75 unique resources / 34 types, no omission or duplicate |
| Complete Ref/GetAtt/Sub/DependsOn extraction | 149 distinct dependency edges; 181 occurrences; original resource graph acyclic |
| Proposed seven-stack dependency model | Acyclic after C1 removes the one DLQ-policy→cleanup-rule resource pair; 11 inter-stack edges; one owner per 75 resources |
| Static name/pattern samples | 12 proposed physical-namespace examples match existing relevant identity/runtime resource patterns; **not** full IAM evaluation or a snapshot-name test |
| Static stack ARN scope samples | All 7 new names outside current allowlist; proposed explicit list matches 7 intended and excludes 5 foundation/bootstrap/other-account/region/suffix negatives; **not** policy simulation |
| Current policy-size readback from local template | ExecutionBoundary 5,977 and DeploymentBoundary 1,602; no policy changed |
| Repository integrity | Exit 0; conventions/task YAML/Python AST/frozen baseline check |
| Tracked whitespace / no staging | Both exit 0 |
| File preservation | All 542 starting tracked/untracked exec-plan files byte-identical; no existing task/governance/source/evidence modified |
| Full infra suite / AWS simulation / live validation | **Not rerun for documentation-only assessment**. Prior 37 tests / 1,029 scope cases are R1-session evidence, not fresh validation of proposed stacks |

No new stacks were synthesized, so the proposed split has not passed multi-template tests or deployment lifecycle QA. Extraction scripts/logs and full starting hashes are ignored local assessment notes under `infra/.tools/p3-002-multi-stack-assessment/`, not implementation/publication artifacts. The only new publishable deliverable of this assessment is this Markdown file. The excluded cleanup script was not opened, hashed or executed.

Reviewed working-tree raw-byte SHA-256 values (distinct from canonical template hashes):

| Input | SHA-256 |
|---|---|
| `AGENTS.md` | `e3ad5ea3afda7a820136a3d59445194f217c5452c726d6239aff3df82c109fc8` |
| `docs/requirements/Marathon_Photo_SaaS_SRS_v1_0.docx` | `4ae7a9beda9b2c8465f6d1d457d50662381c5c2a7d9a631f60b219d9c27cd8c8` |
| `docs/architecture/current-architecture.md` | `a57929df5cc5c3126e6b501dffb29820cee96eb39cbd21e5e659f3620cbec8af` |
| `docs/architecture/dev-aws-stack.md` | `f7be2041157a06623015ba39bcc84a99fa3d2a5aa9d0a28a281339cda1f3f2f5` |
| `docs/architecture/p3-002-bootstrap-security.md` | `72bd4fa3ab7a96d462d77e835d354fe3a1362adeceb4644ecc564db7695f1b08` |
| `infra/bin/dev.ts` | `84c9241790887316db5e07a1b95974dc2b1f9618e7ffd871769a6f3675015b1b` |
| `infra/lib/dev-stack.ts` | `49e8a7427ab4df9b566795e3385481c773f128bb538550d0e5e813e0159f429a` |
| `infra/lib/bootstrap-plan.ts` | `851597945ea88b1b1f054c6e054446aef50456723ec66af09d1afa0c42ff3747` |
| `infra/test/bootstrap-plan.test.ts` | `3117b20c9968d855a2df0bfbfc4736d28197ce6972d9a608ff4a0ccd630b8b99` |
| `infra/test/dev-stack.test.ts` | `8de1c70829c7a9616086fc9e497890bc0171ca8164f8a6cbc0f996a7ea2a5ee8` |
| `tasks/P3-002.yaml` | `6050f45716130d170d213fa1fe63091e1f80533110998d0da534951520480890` |
| `tasks/P3-023.yaml` | `4b493be9d06393c8a45d24283030bf7e058c8e1d4e910a131c0f3b5bf85da58a` |
| `tasks/P3-024.yaml` | `5b093983b307398f712d5d62b82b2c2615ebeb2cf1e92bcd5693e9826d4a7320` |
| `docs/exec-plans/p3-002-independent-live-aws-security-qa-2026-11-24.md` | `3d9bf0eddfa94eb5ecb1e8541ef75f74fc00282c90193dd45559602d692a237f` |
| `docs/exec-plans/p3-002-independent-live-aws-evidence-2026-11-24.json` | `e2a5323c947011f68ded034cf86729947a97aa09579f03f6e7d94ac136db3932` |
| `docs/exec-plans/p3-002-r1-local-implementation-2026-11-24.md` | `e011a3e491395b0b3d6a1fc813de664976fd136579b2e23a09db2ca4d068a729` |

This assessment stops at documentation. No proposed stack, IAM change, migration, cleanup, notification or implementation task was executed. Await further instructions.
