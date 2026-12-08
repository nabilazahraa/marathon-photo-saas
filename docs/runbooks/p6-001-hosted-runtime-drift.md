# P6-001 HostedRuntime reconciliation assessment

Owner direction, 8 December 2026: retain the uncertainty below and defer metadata
permission repair/retry. Formal clean drift status is not an independent release
gate. Investigate only differences material to the
[minimum hosted Phase 4 release](p6-001-phase4-hosted-release.md).

Started 7 December 2026 on `task/P6-001-monitoring-drift`, from main
`a3c07816681b5d9df0969f97ac886acc21809c96`. This is an initial read-only
assessment, not a deployment proposal or a claim that drift is reconciled.

No AWS mutation, deployment, new drift-detection operation, change set, DNS change,
email or application-data access is authorized by this record. Do not modify or
deploy HostedRuntime before reconciliation evidence and the applicable reviews and
dated `production_aws` decision exist. Prior Phase 3 approvals do not authorize P6.

## Evidence and limits

- The Phase 3 Stage 3 completion record reports that releases use the previous
  HostedRuntime template with only the image digest changed. The fast-track plan
  assigns reconciliation to P6-001 before further runtime changes.
- The locally saved preflight snapshot from 6 December contains a CloudFormation
  template with 25 resources and a saved stack status of `UPDATE_COMPLETE`.
  Template-file SHA-256:
  `c53c52945b9f7c27989c4d3eb61334b3de0bf73aba6958c46d2b81ac76901857`.
  This is historical evidence, not a fresh AWS read or proof of current state.
- Current source was rendered locally for complete gateway stage1 and stage2. The
  existing locked CDK installation/compiled module was reused after byte comparison
  of the current runtime source and its local helper modules; no SES testing was
  repeated. No source code or runtime configuration was changed.
- Initial AWS access was blocked by invalid/expired sessions. The user subsequently
  reauthenticated `marathon-dev`, and the live read-only inspection below succeeded.
  No credential or token was printed. The saved snapshot remains historical evidence.

## Initial offline comparison

Comparison emits resource identifiers and property paths only; private parameter,
environment and secret values are not included in this record.

| Candidate compared to saved template | Result |
|---|---|
| Complete gateway, stage1 | 25 resources; no resource additions/removals; one resource-property difference |
| Resource-property difference | `HttpApi`, `AWS::ApiGatewayV2::Api`, `/Properties/CorsConfiguration/AllowOrigins/1` |
| Stage1 parameters, rules and outputs | Identical to saved template |
| Complete gateway, stage2 | Same resource-property difference; also changes DashboardOrigin validation/default and adds an ApprovedTarget assertion |

`HostedRuntimeProps.additionalDashboardOrigin` can supply an additional reviewed
origin, but `infra/bin/hosted.ts` currently does not pass it. Investigate whether the
saved additional CORS origin is the intended approved hosted-dashboard origin before
preparing a source change. Do not remove it, broaden to a wildcard, or assume the
stage2 candidate is deployable. Its constant-failing approval guard remains in force.
The offline mismatch is between source and a saved template; it is distinct from
CloudFormation's resource drift relative to its deployed template.

## Fresh read-only inspection

At 16:44 UTC (21:44 Karachi) on 7 December 2026, the exact development stack was
`UPDATE_COMPLETE`, last updated at 08:47 UTC. CloudFormation reports `NOT_CHECKED`,
with no existing resource-drift records. No new drift-detection operation was initiated.

The deployed Original and Processed templates are identical, with 25 resources;
the paginated inventory also has 25 resources (21 `CREATE_COMPLETE`, four
`UPDATE_COMPLETE`). Canonical deployed-template SHA-256:
`9973a59bf4f33efa5250149c2c3346ae843668932a0460049cd0d7d6f2a3eaf7`.
Raw responses stay in ignored private storage; only sanitized findings are recorded.

The generic `infra/bin/hosted.ts` deployed-template versus source comparison reproduces the single
`HttpApi` CORS-origin difference, with no additions/removals or parameter/rule
differences for stage1. The actual HTTP API has two CORS origins and matches the
deployed template. This alone does not establish an out-of-band CORS change or a
need to modify the stack: renderer selection must also be accounted for.

The existing `infra/bin/gen3-cors.ts` already supplies
`additionalDashboardOrigin`, validated with `gen3Origin`. Rendering its runtime
construction with the privately observed current origin reproduces the **entire**
deployed template exactly: canonical SHA-256 `9973a59b...a3eaf7`, 25 resources,
zero changes. This used current source from merged main
`9fc3c94b781037cb636165e29a1f77e075d82f5c`, after a successful locked build.
No infrastructure source edit or AWS change was needed to establish this parity.
The earlier single-origin difference is explained by the generic entry point's
configuration, rather than by unavoidable source drift. Preserve the existing
approved additional origin. `gen3-cors.ts` also constructs Storage; this assessment
renders only runtime and authorizes no deployment of either stack.

The ECS service is `ACTIVE` with desired/running counts 1/1, no pending task and a
completed deployment. It uses the CloudFormation-managed API task definition,
revision 3; its image matches the stack image-digest parameter. The task is ARM64,
`awsvpc`, read-only filesystem, uid 10001, matching CPU/memory, no ECS Exec and no
public IP. The application load balancer is active and internal. Neither SES settings
nor the participant proxy secret is present in the observed container environment;
there are no ECS-injected secret fields. This confirms those runtime handoffs remain
pending; no values were printed or changed.

At 17:16 UTC the three runtime security groups (`ApiIngress`, `AlbNetwork`,
`VpcLinkNetwork`) had matching VPCs and complete ingress/egress rule sets. No extra
rule was found. The two runtime-owned roles have matching trust, paths, boundary
ARNs and inline-policy names, with no unexpected attached managed policies. The
TaskExecution inline policy matches after resolving ECR/log resource ARNs. The
Initializer inline policy matches all visible statements; comparison of its
BootstrapSecretArn remains unverified because CloudFormation masks the NoEcho
parameter. Do not retrieve its secret value to close this metadata gap. Both live
TaskExecutionBoundary and InitializerBoundary documents match the existing stage1
source generator exactly. The runtime-owned locator policy on the external API role
also matches. This does not audit every other policy on that external role.

The API integration is VPC_LINK/HTTP_PROXY, payload 1.0, 30-second timeout, with
`overwrite:path=$request.path`, matching the deployed template. The single stage is
auto-deployed and has DetailedMetricsEnabled=false; no explicit burst/rate throttle
limits are configured in its default route settings. The `$default` route uses
AuthorizationType=NONE; application authentication remains responsible for access.
P6-001 edge protection acceptance is therefore pending, irrespective of template parity.

These are scoped comparisons, not a complete resource-drift audit or frontend/
processing acceptance test. Existing CloudFormation drift metadata still says
NOT_CHECKED. No claim of `IN_SYNC`, release readiness or completed P6-001 acceptance
follows. No application requests, processing jobs, logs, messages, secret values or
original objects were accessed; frontend/backend/processing source and configuration
were left untouched.

## Authorized Operation R result and reconciliation

Owner decision: `production_aws`, reference `P6-001-RUNTIME-DRIFT-20261207`,
account `089296488629`, region `us-east-1`, exact HostedRuntime stack only.
Authorization covered drift-metadata updates and result retrieval, with no resource
configuration changes, stack updates, IAM changes, deployments or service restarts.

Detection ID: `84dad970-f270-11f1-a7bc-12ffd452010d`, requested at 19:00:50 UTC
on 7 December 2026 (00:00:50 Karachi on 8 December). Result retrieved at 19:01 UTC:
**DETECTION_FAILED**, stack drift **UNKNOWN**, zero modified/deleted resources
reported. This is not a clean stack-wide drift result.

| Coverage | Count | Meaning |
|---|---:|---|
| IN_SYNC | 12 | Includes HTTP API/current CORS, routes/stage, service/cluster, three security groups, repository, locator secret, listener and VPC Link |
| UNKNOWN | 7 | Load balancer, target group, log group, both task definitions and both runtime-owned IAM roles |
| No resource-drift result | 6 | Three inline IAM policies, two standalone ingress resources and HTTP integration; no new coverage claimed |

Sanitized failure diagnostics identify five denied metadata reads in the execution
role: `elasticloadbalancing:DescribeCapacityReservation`,
`elasticloadbalancing:DescribeTargetHealth`, `logs:DescribeLogGroups`,
`ecs:DescribeTaskDefinition` and `iam:ListAttachedRolePolicies`. The role's existing
ARN-scoped DescribeTaskDefinition grant is ineffective because AWS defines no
resource-level authorization for that action. No permission was changed to fix this.

Direct read-only comparison at 19:04 UTC covered all seven UNKNOWN resources against
the unchanged deployed template. All visible declared properties match: ALB attributes,
private networking and tags; target-group health-check settings; seven-day log
retention/tags; task/container settings; and role trusts/boundaries/tags. The sole
unverified field is the initializer environment's masked BootstrapSecretArn parameter;
its value was not read. Earlier comparisons of inline policies, ingress and HTTP
integration carry forward as scoped manual evidence; they do not become CFN IN_SYNC.

The existing Gen3 runtime renderer was rendered again locally. It still reproduces
all 25 resources and the complete deployed template exactly, canonical SHA-256
`9973a59bf4f33efa5250149c2c3346ae843668932a0460049cd0d7d6f2a3eaf7`.
Renderer/helper source was byte-compared against the earlier reviewed source and is
unchanged. No CORS edit or corrective deployment is indicated by these comparisons.
The service role's missing visibility is distinct from configuration drift.

Stack status remained UPDATE_COMPLETE, and template/last-update timestamp were
unchanged. Only approved drift metadata was updated. No repair, IAM mutation,
deployment, restart, secret/log/message read or drift retry was performed. The failed
check must be retained honestly until an authorized visibility repair and successful
rerun; no claim of complete reconciliation or completed P6-001 acceptance follows.

## Remaining read-only and review steps

Before Operation R, after the separately approved standalone SES creation at 18:46 UTC on 7 December,
all 11 existing stack templates/statuses/timestamps still matched their preflight
baseline; API live/ready and frontend HTTP checks were 200, with healthy ECS/ALB and
active processing functions/mapping. HostedRuntime remained unchanged and its drift
metadata remained NOT_CHECKED. The deployed API digest was identified without pulling
the image. Its corroborated Phase 3 provenance and the need for a new P4-capable
release are now recorded in the integration proposal. Further read-only
comparison confirms RuntimeBoundary matches source semantically, differing only in
ordering/Sids. No IAM change to that boundary occurred.

The next grouped operations, exact SES outputs and remaining image/schema/hop gates
are prepared in `p6-001-runtime-integration-plan.md`. The approved R operation is
finished; its read-permission repair will be part of the grouped future package,
not a new resource-by-resource approval request.

1. Keep the authenticated account/region and exact stack scope fixed. Refresh the
   evidence before any later proposal or approval; do not treat this snapshot as a
   permanent statement of current state.
2. Carry forward completed network, integration and runtime-owned policy comparisons;
   do not repeat them without a new change/freshness need. Continue remaining resource
   coverage and externally owned runtime-policy review. Keep raw inputs private and
   print only sanitized findings. The masked bootstrap-parameter comparison needs
   approved metadata provenance, not secret-value retrieval.
3. Separate three comparisons: current source versus deployed template, deployed
   template versus actual resources, and latest application release versus image/task
   revision. Record freshness and unsupported/not-checked resource gaps explicitly.
   Operation R supplied one authorized DetectStackDrift assessment. Do not repair IAM
   or run repeat checks under an inferred expansion of that decision. Carry its failed
   coverage into the grouped repair/retry proposal; avoid repeating an unchanged failure.
4. Use the existing Gen3 renderer/configuration as the zero-change runtime baseline;
   avoid a CORS source edit or redeployment merely to match the generic renderer.
   Prepare the smallest remaining proposal preserving the live approved origin,
   private networking, role boundaries and task/image settings. Obtain independent
   security review/QA of substantive changes and exact-head human approval. Deployment
   needs a separate recorded decision after review; do not create a change set now.

After reconciliation, P6-001 also owns the monitoring/budget/edge work and coordinated
runtime handoffs: P4-006 SES policies/settings and identity default, P4-001 private
proxy secret and measured forwarded-hop configuration, and P4-007 scoped branding
permissions in both the API role and RuntimeBoundary. These are follow-up scope,
not authorized live changes. Do not infer hosted acceptance from merged app code.

AWS references: [drift semantics and coverage](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-stack-drift.html),
[existing drift results](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_DescribeStackResourceDrifts.html),
[resource drift operations update status/timestamps](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/detect-drift-resource.html).
