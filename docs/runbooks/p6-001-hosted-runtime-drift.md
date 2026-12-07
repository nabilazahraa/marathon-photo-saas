# P6-001 HostedRuntime reconciliation assessment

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

The fresh deployed-template versus source comparison reproduces the single
`HttpApi` CORS-origin difference, with no additions/removals or parameter/rule
differences for stage1. The actual HTTP API has two CORS origins and matches the
deployed template. This establishes a source/deployed-template discrepancy; it does
not establish an out-of-band CORS change to the live resource.

The ECS service is `ACTIVE` with desired/running counts 1/1, no pending task and a
completed deployment. It uses the CloudFormation-managed API task definition,
revision 3; its image matches the stack image-digest parameter. The task is ARM64,
`awsvpc`, read-only filesystem, uid 10001, matching CPU/memory, no ECS Exec and no
public IP. The application load balancer is active and internal. Neither SES settings
nor the participant proxy secret is present in the observed container environment;
there are no ECS-injected secret fields. This confirms those runtime handoffs remain
pending; no values were printed or changed.

These are scoped spot checks, not a complete resource-drift audit. Security-group
rules, policy/boundary bodies, integrations and stage throttle values still need
direct comparison; existing drift metadata supplies no coverage for them. No claim
of `IN_SYNC`, reconciliation, release readiness or completed P6-001 acceptance follows.

## Remaining read-only and review steps

1. Keep the authenticated account/region and exact stack scope fixed. Refresh the
   evidence before any later proposal or approval; do not treat this snapshot as a
   permanent statement of current state.
2. Continue comparing actual security-group rules, integration/stage details and
   attached role/boundary metadata against the template. Keep raw inputs private and
   print only sanitized findings. Do not read application logs, secret values,
   participant records, message payloads or original objects.
3. Separate three comparisons: current source versus deployed template, deployed
   template versus actual resources, and latest application release versus image/task
   revision. Record freshness and unsupported/not-checked resource gaps explicitly.
   Do not initiate `DetectStackDrift` or `DetectStackResourceDrift` under the current
   no-mutation instruction; those operations update drift status/check timestamps.
4. Prepare the smallest reconciliation proposal preserving the live approved origin,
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
