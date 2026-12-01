# ADR 0001 v1: seven development application stacks

Date: 25 November 2026, Asia/Karachi. Status: selected design for local implementation planning; independent architectural review required before implementation adoption. This is not implementation, human approval of these new bytes, or AWS authorization.

Base: main 396f889f3ff7aa1f0b69cc41b218c3d0d9ae7633 (merged PR #43). The implemented entry point still creates one MarathonPhotoDev stack. PR #43 approval covers its IAM and Gitleaks changes only, not this ADR.

## Evidence and authority

The [preserved assessment](../../exec-plans/p3-002-multi-stack-architecture-assessment.md) supplies the full resource graph and rationale. Its raw SHA-256 is c91f3b2b9cb0f3b2a81b9f5f8b076cb30ebb62e0e245ae21d6b9fdeb4a4822e3. The preserved credential-free application template has canonical sorted compact JSON SHA-256 5b0c520208c0c76a4a626d95b7a85c1b20c88fec6217b40dd9d6437f19ede491, 75 resources and 34 types. MS-02 matched its resource set to the assessment without new synthesis or deployment.

The current user authorizes this planning baseline and a fresh independent design review. Their stated delegation and exact-head approval are attributed in the [governance amendment](../../exec-plans/p3-002-ms02-governance-amendment-2026-11-25.md). No direct Nabila approval is inferred. Existing governance is preserved; absence of separate Nabila approval does not block this expressly authorized local planning.

## Decision and resource ownership

Use seven independent top-level CDK/CloudFormation application stacks in one approved non-production account, us-east-1. Preserve CDKToolkit and MarathonPhotoDevSecurityFoundation, including assets, boundaries, analyzer and security alerts, outside these 75 resources. No nested stacks or additional runtime services.

| Exact stack name | Resources | Owner responsibilities |
|---|---:|---|
| MarathonPhotoDevNetwork | 35 | VPC, six subnets/routes, one NAT/EIP, endpoint, all three SGs and four DB connectivity rules |
| MarathonPhotoDevDatabase | 9 | RDS, parameter/subnet groups, bootstrap secret/attachment and four independent LOGIN secrets |
| MarathonPhotoDevStorage | 4 | Two buckets and their retained transport policies |
| MarathonPhotoDevMessaging | 4 | Primary queue, DLQ and both retained policies |
| MarathonPhotoDevApplication | 4 | DemoApi/Upload roles and inline policies, existing access scaffold only |
| MarathonPhotoDevProcessing | 8 | Worker role/policy/logs, two disabled functions, mapping, disabled rule and invoke permission |
| MarathonPhotoDevMonitoring | 11 | App SNS topic/policy/subscription, seven alarms and dashboard |
| Total | 75 | Exactly one owner per baseline resource |

The normative [v1 ownership register](0001-seven-stack-resource-ownership-v1.csv) assigns every logical ID/type and preserves dependency and deletion/replacement policy traceability. Assessment section 11 retains per-resource security annotations. Logical IDs are traceability keys, not a mechanism for moving deployed ownership. MS-04/05 must provide a bijective before/after map with no additions, omissions or duplicates absent a separately reviewed decision.

Keep all SGs/rules in Network to avoid reciprocal dependencies. Keep DemoApi/Upload together to preserve their trust/AssumeRole relationship. Prefer seven over six stacks so durable queues can remain in a successfully completed owner when Processing fails. Monolith/nested-stack alternatives retain a larger rollback domain.

## Dependency graph and C1

Provider-to-consumer edges are exactly Network->Database, Network->Processing, Database->Application, Database->Processing, Database->Monitoring, Storage->Application, Storage->Processing, Messaging->Application, Messaging->Processing, Messaging->Monitoring, Processing->Monitoring.

~~~mermaid
flowchart TD
  N[Network 35] --> D[Database 9]
  N --> P[Processing 8]
  D --> A[Application 4]
  D --> P
  D --> M[Monitoring 11]
  S[Storage 4] --> A
  S --> P
  Q[Messaging 4] --> A
  Q --> P
  Q --> M
  P --> M
~~~

Foundation RuntimeBoundary and restricted bootstrap/assets are operational prerequisites outside this graph. Network->Application is future compute only. Route/association DependsOn references become explicit Network completion/assembly gates, never cross-template logical IDs.

C1 breaks the mechanical Messaging/Processing cycle. In ProcessingDeadLetterPolicy1EE9E753 replace both cleanup-rule GetAtt occurrences (Allow ArnEquals and explicit Deny ArnNotEquals) with:

    arn:${AWS::Partition}:events:us-east-1:${AWS::AccountId}:rule/marathon-photo-dev-upload-cleanup

Messaging constructs it from pseudo parameters and fixed name, with no Processing import, caller ARN, qualifier or wildcard. Processing creates that exact DISABLED rule on the default bus. Preserve events.amazonaws.com principal, every existing condition, TLS deny, direct-DLQ-send deny and primary-queue byQueue RedriveAllowPolicy. The target DLQ reference remains Messaging->Processing.

Resolve both conditions against the rule ARN in tests across synthetic account/partition fixtures. Test wrong account/region/rule/bus and wildcard negatives, and preserve the full baseline authorization truth table. This removes one resource-pair edge with two references. Assert an acyclic eleven-edge graph. Because the ownership edge is lost, deployment readiness must explicitly verify rule-name/ARN equality.

## Versioned contracts and inputs

The normative [export/import register](0001-seven-stack-exports-v1.csv) defines every exact name, value and current consumer. Names are literal MarathonPhotoDev:<Producer>:v1:<Key>, never CDK-generated hash exports. Each current consumer uses Fn::ImportValue. Network publishes paired subnet/AZ metadata also for validation/future integration; zero-consumer exports intentionally add no graph edge.

Export IDs/names/ARNs/connection metadata only. Never export SecretString, resolved dynamic secrets/passwords, bootstrap credentials, object keys or participant data. Bootstrap metadata stays private operator custody, outside runtime exports. Application and Monitoring have non-exported handoff outputs only; Processing exports only current metric function names. Private endpoints/configuration must not appear in public CI logs.

Publish v2 alongside v1, migrate/validate every consumer, prove no v1 imports remain, then retire v1 under approved custody. Strong imports lock producer removal/value change; do not bypass them with mutable SSM or weak references. Exports/imports are same-account/region. [AWS ImportValue](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/intrinsic-function-reference-importvalue.html).

Every stack retains ApprovedDevAccount and actual-account/us-east-1 assertion, env=dev/project=marathon-photo/task=P3-002 tags, BootstrapVersion minimum 34 and restricted synthesizer. Storage owns UploadOrigin/BrowserUploadsEnabled: empty default, originals-only exact-origin PUT/checksum/ETag, no preview CORS. Processing owns existing zero-default CleanupOrganizationId/CleanupEventId. Monitoring owns NoEcho ApprovedAlertEmail and required AlertDestinationApproval. Inputs are not approvals.

## Exact physical naming contract v1

These target names apply only to separately verified fresh creation. A collision stops that path. Live/retained resources require a separately reviewed migration/import plan preserving physical identities; do not apply names as ordinary stateful replacements.

| Resources | Exact contract |
|---|---|
| VPC/subnets/routes/IGW/NAT/EIP/endpoint/SGs | AWS-generated IDs; baseline 10.42.0.0/16 and subnets 10.42.0.0/24 through 10.42.5.0/24 in egress1/egress2/worker1/worker2/database1/database2 order; preserve AZ pairing and routing |
| Network Name tags/SG descriptions | Preserve baseline MarathonPhotoDev/Network paths including egressSubnet1/2, workerSubnet1/2, databaseSubnet1/2; MarathonPhotoDev/WorkerNetwork, MarathonPhotoDev/DemoApiNetwork, MarathonPhotoDev/DatabaseNetwork descriptions; unchanged baseline tags |
| Originals / previews buckets | marathonphotodev-originals-${AWS::AccountId}-us-east-1-v1 / marathonphotodev-previews-${AWS::AccountId}-us-east-1-v1 |
| Primary queue / DLQ | marathon-photo-dev-processing / MarathonPhotoDev-ProcessingDeadLetter-v1 |
| DB instance / DBName | marathonphotodev-database-v1 / marathon_photo_dev |
| DB subnet / parameter group | marathonphotodev-subnets-v1 / marathonphotodev-postgres17-v1 |
| Secrets | marathon-photo/dev/bootstrap, marathon-photo/dev/app, marathon-photo/dev/identity, marathon-photo/dev/worker, marathon-photo/dev/public |
| Role names / path | MarathonPhotoDev-Worker, MarathonPhotoDev-DemoApi, MarathonPhotoDev-Upload / /marathon-photo/dev/ |
| Inline policy names | WorkerRoleDefaultPolicy1750E153, DemoApiRoleDefaultPolicy5BF8A044, UploadRoleDefaultPolicy918CA478 |
| RuntimeBoundary | arn:${AWS::Partition}:iam::${AWS::AccountId}:policy/marathon-photo/dev/RuntimeBoundary |
| Shared log group | MarathonPhotoDev-WorkerLogs-v1 |
| Worker / cleanup functions | marathon-photo-dev-worker / marathon-photo-dev-upload-cleanup |
| Cleanup rule | marathon-photo-dev-upload-cleanup, default bus, exact C1 ARN |
| Mapping / invoke permission | Provider-generated UUID/statement identity, exact existing function/rule constraints; never reuse obsolete UUID |
| App alert topic | MarathonPhotoDev-Alerts-v1, distinct from foundation topic |
| Alarms | marathon-photo-dev-DeadLetterVisible, marathon-photo-dev-QueueAge, marathon-photo-dev-WorkerErrors, marathon-photo-dev-CleanupErrors, marathon-photo-dev-WorkerThrottles, marathon-photo-dev-DatabaseLowStorage, marathon-photo-dev-DatabaseCpu |
| Dashboard | MarathonPhotoDev; global ARN has empty region |
| Resource policies / attachment / subscription | No new independent name; exact owning target; subscription ARN/pending state provider-generated |
| Final/replacement RDS snapshots | Provider-generated; unresolved lifecycle contract blocking MS-09, not safely derived from explicit DB identifier |

MS-03/06 must establish snapshot namespace/permissions from pinned provider/template evidence before any exact scope proposal; no snapshot:* expansion. Secret suffixes remain provider-generated and credentials independent. Known names do not authorize adoption. All target names require execution identity/boundary and runtime-ceiling compatibility proofs, including rollback/tag/read/delete.

## Deployment IAM and execution roles

Current IAM authorizes legacy MarathonPhotoDev, not the target names. MS-03 must propose the existing bounded stack actions against precisely these seven resource ARNs in deployment identity and boundary:

~~~text
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevNetwork/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevDatabase/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevStorage/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevMessaging/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevApplication/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevProcessing/*
arn:${AWS::Partition}:cloudformation:us-east-1:${AWS::AccountId}:stack/MarathonPhotoDevMonitoring/*
~~~

Never use MarathonPhotoDev*: it covers SecurityFoundation. Exclude CDKToolkit/foundation, unrelated names/accounts/regions and unnecessary legacy mutation; justified historical reads are separate. Preserve requested region, exact execution-role PassRole/PassedToService, publisher scope, disabled lookup/image roles, denies/protected database-1 and security-operator separation. Do not add DeleteStack/SetStackPolicy/UpdateTerminationProtection automatically. Operator inspection reads need separate action/resource-compatible review.

Initially use existing shared restricted cdk-hnb659fds-cfn-exec-role-${AWS::AccountId}-us-east-1 and its identity/ExecutionBoundary intersection. Same 75 types do not inherently need new service actions. Preserve runtime role paths/RuntimeBoundary, WorkerMappingTagging, exact dashboard tagging and R1 Worker/DemoApi root reads. No speculative F2 grants or Upload-root expansion.

This isolates rollback, not privilege: an allowed stack operation can exercise shared capabilities over other components. Independent template/trust/resource-policy review and stack-operation restrictions are mandatory. AWS warns stack operators can use an attached service role without their own PassRole and cannot remove the association by omitting it. [Service-role behavior](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-iam-servicerole.html). Design review is not owner risk acceptance or deployment permission.

MS-08 is the future dedicated-role hardening target: Network EC2; Database RDS/five secrets; Storage two buckets; Messaging two queues; Application two roles/policies; Processing worker IAM/functions/mapping/log/rule; Monitoring app SNS/alarms/dashboard, each plus demonstrated lifecycle dependencies only. Do not clone the shared ceiling. Review CFN-only trust, exact role/stack pairing with action-compatible cloudformation:RoleArn, both PassRole hops, reads lacking that context, per-stack synthesizers and quotas. Provisioning is a separately authorized security-operator action, not a new CDKToolkit or changed runtime boundary.

Historical ExecutionBoundary capacity is 5977/6144 characters (167 spare). Compute new actual resolved sizes separately, especially DeploymentBoundary. Capacity is not scope authorization. F2 remains PARTIALLY_RESOLVED_NOT_CLOSED, including provider applicability and conditional retry/update/recovery branches.

## Sequential future gates

This is an MS-09 operating contract, not execution authorization. Select one exact stack/template/change set and validate terminal state before advancement. No all-stack deployment or automatic producer teardown.

| Gate | Required evidence |
|---|---|
| G0 readiness | Accepted design/contracts, independent implementation security/full QA, green exact-head CI/human approval, confirmed authority and separate production_aws operation decisions; explicit F2 lifecycle-risk disposition |
| G1 inventory/cost/custody | Authorized fresh inventory confirms no legacy active ownership/name collisions; retained backups/subscriptions have owners; billing delivery, spend threshold and recovery deadline approved |
| G2 security prerequisites | Separately approved security-operator IAM installation/readback; bootstrap34, assets/trust/boundaries/denies verified, no default bootstrap |
| G3 Network | 35 resources, terminal success; subnet/AZ/routes/SG/endpoint checks, one NAT/EIP; start cost clock |
| G4 Database | 9 resources;17.11/private/encrypted/privacy settings, deletion protection, Snapshot/Snapshot and retained secrets/automated backups; metadata only; bootstrap/restore separately gated |
| G5 Storage | 4 resources; exact names, private encryption/ownership, retained TLS>=1.2/lifecycle/no notifications, approved optional CORS only |
| G6 Messaging | 4 resources; SSE-SQS/TLS,720s visibility,4d/14d retention,maxReceive20/byQueue and both C1 conditions |
| G7 Application | 4 resources; exact trust/path/boundary/policy semantics; Upload trusts DemoApi only, no compute |
| G8 Processing | 8 resources; exact imports/C1, two functions reserved concurrency0, mapping/rule disabled; correct asset/log/network/worker-secret scope, no invocation/activation |
| G9 Monitoring | 11 resources; seven exact alarms/actions/dashboard and retained app SNS; confirmation/delivery need separate outbound authorization |
| G10 disabled acceptance | Census 75/seven owners; imports/exports, effective policy/drift/custody/cost/recovery evidence; no activation inferred |

Graph roots Network/Storage/Messaging follow this sequential order initially. Monitoring follows metric producers; before G9 require verified billing/foundation security coverage, direct checks and a bounded creation window. Foundation security alerts do not replace application health alarms. An early-monitoring variant needs separate review.

## Recovery, stateful custody and cost

Stop advancement on failure; distinguish failed create/update/rollback, preserve redacted events privately and recover only the failed owner. Completed producers stay owned/running. Retention may leave detached resources/name collisions and rollback can fail.

| Owner | Recovery contract |
|---|---|
| Network | No DB/Processing with incomplete routes; exact NAT/EIP/ENI custody before retry/approved cleanup |
| Database | Keep Network; inventory DB/secrets/attachment/snapshots/automated backups. Protection remains true and Snapshot/Snapshot preserved. Changing protection needs exact approval; never skip final snapshot or destroy successful DB for worker failure |
| Storage | Preserve bucket+TLS policy; no empty/delete/recreate/name-change retry; reconcile custody/import support |
| Messaging | Preserve queues/policies/backlog; stop consumers; separately approve any drain/replay with leases/idempotency/redrive evidence |
| Application | Recover role scaffold only; never remove boundaries or broaden root recovery probes for collisions |
| Processing | Preserve producers; verify both functions0/mapping+rule disabled after rollback. Current functions/logs delete on removal/replacement; preserve redacted events before approved recovery |
| Monitoring | Preserve foundation and retained app notification custody; freeze further use until health alerts restored within cost deadline, with direct checks |
| Export/stateful replacement | Add v2/migrate/release v1 under restore/cutover plan; DB/bucket/queue/secret replacement is a separate data migration |

Test DeletionPolicy and UpdateReplacePolicy separately. Retain does not preserve stack management; Snapshot does not prove restore or authorize deletion. [AWS retention](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-attribute-deletionpolicy.html). Restore tests, snapshot scopes and retention_deletion decisions are prerequisites.

Historical one automated backup/three orphan app subscriptions are not current inventory. Backup disposition needs its own retention_deletion decision. Do not confirm/unsubscribe/recreate topics or run cleanup scripts; message effects need explicit authorization.

If live legacy ownership exists, stop fresh creation and prepare a separately reviewed retain/remove/import or supported staged refactor, preserving identities with per-type eligibility. Do not combine migration with naming/C1/property changes. AWS documents a five-stack CLI refactor limit; seven-way atomic migration cannot be assumed. [Refactoring constraints](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stack-refactoring.html). No dummy resources to bypass limits.

Intentional teardown is separately approved: freeze traffic, custody/drain/restore and alternate alerts; release Monitoring and Application/Processing imports, handle stateful providers under retention plans, Network last after DB/ENI/import release. Never delete CDKToolkit/foundation.

Same 75 resources means no extra NAT/DB/paid endpoint/compute from packaging. No current price/account-cost claim is made. Successful Network/DB and retained data/queues/secrets/backups/SNS keep charging after consumer failure. Require cost owner, spend threshold, recovery deadline and verified billing-alert delivery before creation. Historical USD150 request is not a cap; baseline has no Budget resource.

## Preserved security and functional invariants

All AGENTS and P3-023/P3-024 controls remain mandatory. Staff require verified Cognito subject and active user/organization/membership/event assignment. Tenant queries set transaction-local marathon.organization_id in the same transaction; fail-closed RLS rechecks active membership. Keep distinct restricted LOGIN/NOLOGIN roles, excluding privileged/unrelated inherited credentials. Event authorization remains application responsibility; photographers only assigned-event upload/metadata.

Freeze v0.2 SQL/baseline suites byte-for-byte; numbered reviewed Alembic migrations only. Data-access tests use real isolated PostgreSQL marathon_photo_test_* databases, never destructive dev/production tests. Participant access requires verified signed locator/live bound session; adapters remain synthetic test-only, no client-identity session issuer. Preserve part/checksum binding/image validation, API-completion-only queueing, idempotency, scoped cleanup, same-account S3 restrictions and ENI source-function deny.

No credentials/tokens/participant data/object keys/SQL errors in logs/errors/fixtures/outputs; use .invalid fixtures. Biometrics remain disabled pending authorization/consent/identity/retention/deletion; payments require provider verification. No real data, outbound message, live payment, production change or worker activation. Preserve alarm/privacy/retention/trust/boundary properties exactly.

## Implementation and open decisions

[MS-03–MS-09 specifications](../../exec-plans/p3-002-ms02-implementation-plan-v1.md) remain proposed/unapproved. MS-08 is a separate hardening decision, optional for an expressly accepted initial shared-role rollout. MS-09 remains blocked by applicable release/owner-only gates, snapshot contract, F2 disposition and shared-role risk acceptance.

MS-02 review identifies this uncommitted candidate by base SHA and content hashes. Later publication requires explicit authorization, hosted CI and exact-head human approval. This planning/review does not close Phase3 or approve infrastructure implementation.
