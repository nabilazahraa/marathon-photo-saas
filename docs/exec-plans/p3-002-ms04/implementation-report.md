# MS-04 local producer-stack implementation

The current user explicitly authorized bounded local MS-04 implementation after merged baseline checks. The prior delegation statement remains attributed to that user; no direct Nabila approval or owner-only decision is inferred. Standing governance is unchanged. No publication, staging, commit, push, PR, merge or AWS operation is authorized by this implementation record.

The baseline is `9d15ef17ca839e97fe5974b4fce9ad9b18e2f716`. PRs #44/#45 are merged at their expected heads; their five checks each and all five checks in [post-merge run 46708177036](https://github.com/nabilazahraa/marathon-photo-saas/actions/runs/46708177036) passed before implementation. A new clean `task/P3-002-ms04-producer-stacks` worktree was created. The original assessment and both publication worktrees remain preserved; raw verification and command logs stay in ignored local custody.

## Scope and count correction

| Current top-level owner | Resources | Role |
|---|---:|---|
| MarathonPhotoDevNetwork | 35 | VPC, six subnets/routing, one NAT/EIP, S3 endpoint, all three SGs and four connectivity rules |
| MarathonPhotoDevDatabase | 9 | RDS, subnet/parameter groups, five independent retained secrets and attachment |
| MarathonPhotoDevStorage | 4 | Two retained buckets and their separately retained TLS policies |
| MarathonPhotoDevMessaging | 4 | Two retained queues and their separately retained policies |
| MarathonPhotoDev | 23 | Temporary combined Application4/Processing8/Monitoring11 owner until MS-05 |
| Total | 75 | Exactly one owner per normative baseline resource |

The normative ownership register and actual frozen75 template agree: 35+9+4+4=52 producers. The MS-04 task's single verification reference to56 was erroneous and is corrected to52. No additional resources were invented. MS-05/06 specifications and the approved ADR/registers remain unchanged.

Native CDK producer classes implement the four exact stack identities. `infra/bin/dev.ts` instantiates those four and the temporary consumer owner. `transitional-consumer-stack.ts` is an additional implementation path needed for the task's explicit coherent temporary ownership requirement. It uses immutable imports, never live producer constructs. The original `dev-stack.ts` and both existing test files remain unchanged as the45-test baseline oracle; that monolith is not instantiated by the application entry point. No Application/Processing/Monitoring stack extraction is implemented.

All five transition templates contain the intentionally always-false `MS04TransitionalDeploymentProhibited` CloudFormation rule. This local transition cannot deploy as generated. Removing that barrier needs separately authorized later implementation and review. All stacks retain account/region guards, required tags and the restricted canonical synthesizer; the template rule and stack artifact both require bootstrap34. Canonical bootstrap/foundation source and all accepted MS-03 IAM policies are unchanged.

## Resource and contract evidence

[Resource reconciliation](resource-reconciliation.json) maps all75 baseline logical IDs/types to their unique current and eventual owners, compares every resource's complete properties and deletion/replacement policies, and lists every raw difference. Stable traceability logical IDs are retained, including explicit peer-rule, bootstrap-secret, subnet-group and event-mapping IDs where CDK path changes would otherwise rename them.

The only semantic comparison allowances are six exact ADR physical-name additions; actual versioned-import expansion; exactly two C1 source-condition substitutions; removal of four producer-local Network readiness DependsOn references from each affected consumer, replaced by explicit Network assembly completion dependency; and the `aws:cdk:path` metadata field. No security property, policy action/principal/condition, retention setting, parameter or resource type is silently discarded. All raw deltas remain inspectable.

[Contract evidence](contract-evidence.json) records all30 exact producer exports and actual rendered imports. Network publishes ordered subnet IDs paired with GetAtt AvailabilityZone exports. Database imports only its two isolated subnet IDs and database SG ID. All Network SG/rule ownership remains local and imported SGs are immutable. Unused AZ metadata adds no rendered dependency. The transitional graph has five edges: Network to Database, and all four producers to the temporary combined consumer. The final32 exports/eleven edges await separately authorized MS-05/MS-06.

Database retains private encrypted PostgreSQL17.11, capacity/storage/privacy parameters, backup settings, deletion protection, Snapshot/Snapshot and all five retained independent secrets plus retained attachment. No secret values/bootstrap credentials are exported. Storage retains encryption, public blocking, ownership, originals-only optional exact-origin PUT/checksum/ETag CORS, both TLS policies and no notifications. Messaging retains SSE-SQS,720-second visibility,4/14-day retention,maxReceive20,byQueue restrictions and TLS/direct-send denies. Both functions remain concurrency0; the mapping and cleanup rule remain disabled, including when an asset is supplied. Activation is rejected in this transition.

C1 replaces only the allow ArnEquals and explicit-deny ArnNotEquals cleanup-rule source expressions with the deterministic default-bus ARN. Messaging imports nothing from the consumer. Focused actual-policy tests compare original and candidate decisions across960 contexts: four partition/account fixtures, ten source cases, three principals, TLS on/off, two actions and two target-resource cases. Wrong account, region, partition, rule, bus, wildcard, missing source, principal, transport, action and resource contexts are included. This finite local model is not live SQS/provider proof.

## Verification and limitations

[Verification evidence](verification-evidence.json) binds source hashes, complete generated-template hashes, command exits, counts and warnings. All56 infrastructure tests pass (45 original unchanged plus11 new), zero failures/skips. TypeScript build, credential-isolated no-lookup synthesis, disposable restricted-bootstrap rendering, current dependency audit, repository/frozen-file checks and Git whitespace checks pass. Audit reports zero vulnerabilities. Complete foundation13 and bootstrap8 templates match accepted MS-03 v2 canonical hashes, preserving boundaries, both PassRole restrictions, trust, denies and WorkerMappingTagging/DashboardTagging/RootRecoveryPolicyReads.

CloudFormation lint exits4 with zero errors and seven warnings: five W8003 warnings identify the intentional deployment prohibitions; two W3005 warnings are the preserved redundant WorkerRole dependencies. CDK reports four imported-subnet routeTableId warnings because the v1 contract exports subnet/AZ IDs, not route table IDs; no consumer route mutation is performed, and Network completion dependencies are explicit. No warning, scanner rule or finding was suppressed. The pinned CLI also reports existing unconfigured feature flags. Initial build/test attempts and corrections remain in private command evidence; final checks cover the exact current candidate.

Independent implementation security review and full applicable execution QA are recorded separately in [security review](independent-security-review.md) and [execution QA](independent-execution-qa.md), with exact candidate/template bindings and actual reviewer access limitations. Their verdicts are independent artifacts, not supplied by this implementing session. Final publication hygiene and detached manifest evidence bind the resulting file set without self-hash assertions.

F2 remains PARTIALLY_RESOLVED_NOT_CLOSED. Snapshot lifecycle authorization, shared execution-role risk disposition, IR-02/IR-03 operational implementations, enforceable custody, owner-only/exact-operation approvals, later MS-05/MS-06 evidence and future hosted CI/exact-head human approval remain outstanding. AWS remains NO-GO. Offline verification does not establish live AWS lifecycle behavior or authorize deployment, migration, import, deletion, worker activation, credentials, real data or outbound messages. The excluded historical cleanup script remains unread, unhashed, unexecuted and unmodified; only its size/mtime stability is checked.
