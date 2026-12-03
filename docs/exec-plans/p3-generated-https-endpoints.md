# Development endpoints without a product domain

Scope: uncommitted local amendment on `task/P3-RUNTIME-deployment-release`, base
`e4892f9bc597acd73b20e78cb0010f6090902d4a`. It supersedes the older runtime
amendment's public HTTPS ALB/custom certificate and mandatory Amplify assumptions.
No AWS operation, commit, push, merge or release approval is performed here.

## Topology and security

Stage 1: browser → Next.js at **http://localhost:3000** → server-side bearer call
to **https://{apiId}.execute-api.us-east-1.amazonaws.com** → private VPC Link →
internal ALB:80 → private Fargate:8000 → existing private RDS. The API's default
HTTPS endpoint supplies AWS-managed TLS; neither API DNS ownership nor ACM is
required. The private HTTP hop is explicit; it is not end-to-end TLS. Database
connections retain verify-full TLS.

The VPC Link ENIs and ALB use the existing two worker subnets. Link SG egress is
only ALB:80; ALB ingress is only the link SG, egress only task:8000; task ingress
is only the ALB SG. No public task IP, public ALB ingress, new NAT/VPC, public
database/bucket or runtime administrator credential is introduced.

API Gateway has a `$default` HTTP proxy route, with payload format1.0, ANY method
and explicit overwrite:path=$request.path. This forwards canonical `/v1/...`
and `/health/...` paths without a stage prefix, including query strings, headers
and raw bodies. Gateway AuthorizationType NONE delegates authentication to the
existing FastAPI verified Cognito subject plus active membership/event checks;
it does not grant application access. Authorization/Cookie headers are not
overwritten, and proxy-header trust stays disabled. No request/access payload
logging is enabled. Public health and existing public routes retain their
existing behavior; unknown routes still reach FastAPI's 404 handler.

The single Stage1 API/S3 origin is `http://localhost:3000` (not a wildcard,
127.0.0.1, arbitrary port or comma-separated list). The API parameter restricts
that exact value. `runtime-origin` generates matching API and existing Storage
parameters and S3 PUT/checksum/ETag CORS. API CORS permits only that origin and
authorization/content-type headers, without cross-origin credential cookies.
Staff requests remain server-side; browser photo parts go **directly to S3**.
Original GetObject denies, scoped refreshable upload-role sessions and separate
preview signers are unchanged.

Local authentication still requires development mode, memory-local sessions,
verified Cognito tokens, PKCE/state/nonce and API staff authorization. The only
configuration exception permits the regional AWS-generated HTTPS API target
when the browser/session server is at localhost:3000. Arbitrary remote APIs or
hosted memory sessions remain refused. Tokens remain server-side; local HTTP
cookies retain existing HttpOnly/SameSite behavior. No auth setting is changed
automatically. The running local installation may need its normal locked
dependency synchronization before starting the merged runtime frontend (not
performed here to preserve its existing dependency directory).

Stage 2: select `hostingStage=stage2`, use one approved generated Amplify HTTPS
origin, create the existing encrypted DynamoDB/KMS session stack, bind its
app-scoped SSR role and existing Cognito callback/logout configuration, then
update the API and S3 origins together. Secure hosted cookies and asynchronous
shared sessions are unchanged. Stage1 assemblies omit that stack and the
WebSession boundary; Stage1 provisioning policies need no Amplify app ID or
session resources. No branding/product name or custom domain decision is needed.

## API compatibility and limits

AWS HTTP APIs allow **10MB payloads**, **10,240-byte request-line/headers** and a
maximum **30-second integration timeout**. The integration uses30000ms; the
existing Next server client still times out after10seconds. API Gateway timeout
does not cancel an already-running backend transaction. No async refactor or
change to existing application limits is included.

| Existing operation | Compatibility / acceptance requirement |
|---|---|
| Staff/admin/event, photo library, match review, failed jobs and upload control JSON | Default proxy preserves method/path/query/bearer and response status; live denial/tenant checks remain required |
| Roster import (5MiB cap), branding (2MiB cap) | Raw CSV/image bodies remain below10MB; no API Gateway base64 envelope is passed to FastAPI |
| Roster commit and larger JSON responses | Confirm real dev request/response stays below10MB and completes within the existing10s client/30s gateway budgets; do not assume worst-case synchronous operations fit |
| Multipart photo upload | Originals up to50MiB, parts up to10MiB go directly to S3; only metadata/sign/complete/status requests cross Gateway |
| Upload completion and recovery | Existing storage SDK reads/retries and transaction settlement can exceed30s under faults; verify bounded dev latency and existing receipt-based recovery after a lost response, never interpret504 as successful completion |
| Preview display / OCR / watermarking | Preview URLs reference S3; processing stays asynchronous through SQS/Lambda and is not run inside an HTTP integration |

This verifies forwarding/configuration statically, not live load/latency.
Long synchronous import/commit or storage fault behavior is a deployment
acceptance limitation, not silently fixed by increasing a non-adjustable quota.
References: [HTTP API quotas](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-quotas.html)
and [private integration/path mapping](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-develop-integrations-private.html).

## Scoped deployment IAM

API Gateway child routes/integrations in the V2 API do not inherit parent API
tags for ABAC. The implementation does **not** grant `/apis/*/routes/*` or assume
tag inheritance. A foundation-only change set creates the tagged, fixed-name
HTTP API and VPC Link plus private hosting at API count0, without routes,
integration or stage. Deployment IAM initially permits tagged root creation and
tag-scoped root reads/lifecycle only. Once IDs exist, the security operator
rerenders the policy with `gatewayIds.apiId` and `gatewayIds.vpcLinkId`; child
GET/POST/PATCH/DELETE then target only those exact API paths. Root lifecycle is
also pinned. Missing/malformed IDs fail closed for child-resource permissions.
Before pinning, an explicit identity-policy deny covers every API/VPC Link child
path, including directly tagged stages; IAM root wildcards alone also match
slashes. This deny leaves foundation collection creation/root reads intact.

The role's finite identity statements remain the effective allowed operations.
Its resource ceiling consolidates existing ECS/ELB/ECR allowances and uses compact
named-log/table service ceilings to fit the6144-character IAM boundary quota in
Stage2; those do not add effective rights beyond the finite identity statements.
Stage1 identity grants omit DynamoDB/KMS/session-role/Amplify operations entirely.
API/worker/upload/initializer runtime policies and original-image restrictions
are unchanged. A separate foundation-operator statement permits only creation
of `AWSServiceRoleForAPIGateway`, with `iam:AWSServiceName=ops.apigateway.amazonaws.com`,
if needed; runtime/hosting task roles get no ENI or administrator grants. Do not
attach that foundation statement to a runtime role or broaden old shared ceilings.

References: [V2 IAM resource types](https://docs.aws.amazon.com/service-authorization/latest/reference/list_apigatewayv2.html),
[tag inheritance is V1-only](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-tagging-supported-resources.html),
[API Gateway service-linked role](https://docs.aws.amazon.com/apigateway/latest/developerguide/using-service-linked-roles.html).

## Verification and costs

Targeted TypeScript compilation and6 new infrastructure assertions passed;
2 new auth-origin tests passed. Root web dependencies lacked the already merged
AWS SDK packages, so auth tests used an isolated exact-source snapshot and the
existing worktree's identical-lock installed dependencies; no local dependency
directory/environment file was replaced. Offline CDK syntheses passed for
Stage1 complete, Stage1 foundation and Stage2 complete. Generated assemblies are
ignored under .storage; they are not release authorization. No full database
tests, infrastructure audit or unrelated successful suite was rerun.

Increment over the previously prepared ALB/Fargate topology: HTTP API metered
requests are approximately **$1/million** for the first300million/month in
us-east-1, or **$0.01/10k / $0.10/100k small requests**, plus applicable data
transfer. Request metering uses512KB increments, so large CSV bodies cost more
than one small-request unit. No custom domain purchase, certificate dependency,
Amplify hosting or DynamoDB/KMS session charges apply to Stage1. No interface VPC
endpoint resource is added; do not apply the pricing example for a private REST
API endpoint to this public HTTP API/private backend topology. Existing RDS,
NAT, ECS, S3 and queue usage remain separately billed.

The planned ALB is still about **$16.43/month** at730hours, plus **$0.008 per
LCU-hour** (about$5.84 for continuous1LCU). That is an existing hosting-plan cost,
not a second load balancer added by this amendment. Actual network/transfer/log
usage and free-tier credits are excluded. Sources:
[API Gateway pricing](https://aws.amazon.com/api-gateway/pricing/),
[AWS us-east-1 ALB example](https://docs.aws.amazon.com/solutions/latest/prebid-server-deployment-on-aws/cost1.html).

## Exact Stage1 sequence after approval

**Stop at preparation now:** all existing constant LOCAL_ONLY rules remain.
There is no deployment bypass flag. Independent protected review/QA, hosted CI,
new exact-head human approval and bounded AWS authorization are still required.
Only a later reviewed source release may remove these rules. Prior runtime
reviews do not approve the new edge/IAM/config delta.

1. Supply the approved us-east-1 account, existing VPC/two private worker subnet
   IDs and compatible AZs, Cognito issuer/client and approved localhost callback
   `/auth/callback` plus logout `/login`, exact bootstrap secret ARN and sealed
   ARM64 API image digest. Reuse the same private RDS/service secrets for API and
   worker. No app ID, domain, certificate or new DB connector is an input.
   VPC Link subnets/security groups are immutable; confirm selected AZ support
   before approval. See [VPC Link behavior](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-vpc-links-v2.html).
2. From `infra`, run the following preparation commands. Keep real scoped files
   ignored/private; never put credentials or the secret value in a command/file.
   Scope JSON: account, vpcId, privateSubnets(two), workerAssetKey(exact sealed
   code asset key), frontendStage=stage1; omit amplifyAppId and gatewayIds.

   ```powershell
   npm run build
   node dist/bin/hosted-security-plan.js stage1
   node dist/bin/hosted-provisioning.js ../.storage/stage1-scope.json
   node dist/bin/runtime-origin.js http://localhost:3000 stage1
   npm run synth -- --app "node dist/bin/hosted.js" --output ../.storage/stage1-foundation -c hostingStage=stage1 -c gatewayPhase=foundation
   npm run synth -- --app "node dist/bin/hosted.js" --output ../.storage/stage1-complete -c hostingStage=stage1 -c gatewayPhase=complete
   ```

3. After the separate security release, the security operator installs only the
   reviewed Stage1 runtime delta, TaskExecution/Initializer/HostedExecution
   ceilings and finite identity shards. Provision the API Gateway service-linked
   role if absent, under the separate exact foundation grant. Apply the approved
   Application runtime-policy update and existing Storage UploadOrigin parameter
   update using the rendered exact-origin fragment; preserve all other existing
   parameters and resources. Review/execute each change set; no stack recreation.
4. Create the HostedRuntime foundation change set with its foundation template,
   reviewed parameter file (ApprovedDevAccount, DashboardOrigin, CognitoIssuer,
   CognitoClientId, ApiImageDigest, BootstrapSecretArn, ApiDesiredCount=0), and the
   exact HostedExecution role. The API image may be built/sealed beforehand;
   foundation creates its ECR repository, then publish/verify that same digest.

   ```powershell
   aws cloudformation create-change-set --region us-east-1 --stack-name MarathonPhotoDevHostedRuntime --change-set-name marathon-photo-hosted-stage1-foundation --change-set-type CREATE --template-body file://.storage/stage1-foundation/MarathonPhotoDevHostedRuntime.template.json --parameters file://.storage/stage1-parameters.json --capabilities CAPABILITY_NAMED_IAM --role-arn $HostingExecutionRoleArn
   aws cloudformation describe-change-set --region us-east-1 --stack-name MarathonPhotoDevHostedRuntime --change-set-name marathon-photo-hosted-stage1-foundation
   # Execute only the approved change set, then wait for CREATE_COMPLETE.
   aws cloudformation execute-change-set --region us-east-1 --stack-name MarathonPhotoDevHostedRuntime --change-set-name marathon-photo-hosted-stage1-foundation
   aws cloudformation wait stack-create-complete --region us-east-1 --stack-name MarathonPhotoDevHostedRuntime
   aws cloudformation describe-stacks --region us-east-1 --stack-name MarathonPhotoDevHostedRuntime --query 'Stacks[0].Outputs'
   ```

   Commands use repository-root paths after synthesis. If the stack already
   exists, use an approved UPDATE/reuse plan, not CREATE or replacement.
5. Read HttpApiId/VpcLinkId outputs and add them to gatewayIds in the reviewed
   scope. Rerender/install the pinned HostingExecution identity shards/ceiling;
   verify all child ARNs contain the exact ID. Then create/review/execute an
   UPDATE change set using the complete template and API count0. It adds only
   the proxy integration, default route and auto-deployed `$default` stage to
   the same generated API. Confirm VPC Link AVAILABLE; ApiEndpoint output is the
   final server API base URL, with no stage/domain suffix.

   ```powershell
   # Run the renderer from infra, then review/install its pinned policy output.
   node dist/bin/hosted-provisioning.js ../.storage/stage1-pinned-scope.json
   # Run these from repository root after that security-operator update.
   aws cloudformation create-change-set --region us-east-1 --stack-name MarathonPhotoDevHostedRuntime --change-set-name marathon-photo-hosted-stage1-complete --change-set-type UPDATE --template-body file://.storage/stage1-complete/MarathonPhotoDevHostedRuntime.template.json --parameters file://.storage/stage1-parameters.json --capabilities CAPABILITY_NAMED_IAM --role-arn $HostingExecutionRoleArn
   aws cloudformation describe-change-set --region us-east-1 --stack-name MarathonPhotoDevHostedRuntime --change-set-name marathon-photo-hosted-stage1-complete
   aws cloudformation execute-change-set --region us-east-1 --stack-name MarathonPhotoDevHostedRuntime --change-set-name marathon-photo-hosted-stage1-complete
   aws cloudformation wait stack-update-complete --region us-east-1 --stack-name MarathonPhotoDevHostedRuntime
   ```
6. Generate the exact-revision initializer operator grants using
   `node dist/bin/hosted-delivery.js <account> <InitializationTaskDefinitionARN>`.
   Run its private task only under the separately approved initialization step:

   ```powershell
   aws ecs run-task --region us-east-1 --cluster marathon-photo-dev --task-definition $InitializerTaskArn --launch-type FARGATE --network-configuration file://.storage/stage1-initializer-network.json --overrides file://.storage/stage1-initializer-override.json
   aws ecs wait tasks-stopped --region us-east-1 --cluster marathon-photo-dev --tasks $InitializerRunArn
   aws ecs describe-tasks --region us-east-1 --cluster marathon-photo-dev --tasks $InitializerRunArn --query 'tasks[].containers[].exitCode'
   ```

   Network JSON: existing two private subnets, InitializationSecurityGroupId
   output, assignPublicIp=DISABLED. Override container `initialize` command:
   `[-m, marathon_api.initialize_hosted, --mode, initialize, --approval-reference,
   <exact-approval-reference>]`; entrypoint is already Python. Existing initialized
   DBs use verify mode. Require exit0/fixed verified result and migration0016;
   failure preserves partial state, never resets. No SQL0017 or P3-021 branch
   modification is included; coordinate any later migration separately.
7. Review/apply a final HostedRuntime UPDATE using the complete template and
   ApiDesiredCount=1. Wait for ECS service stability and generated HTTPS
   `/health/ready` success; unauthenticated staff endpoints must deny. Configure
   the local Next process privately (do not write over existing env files):
   MARATHON_ENVIRONMENT=development, MARATHON_WEB_SESSION_STORE=memory-local,
   MARATHON_WEB_ORIGIN=http://localhost:3000,
   MARATHON_API_BASE_URL=ApiEndpoint output and existing approved Cognito values.
   Restart only when authorized to transition the existing local UI.
8. Exercise synthetic Cognito login/logout, active membership/event denials,
   library/review/failed-job query forwarding and direct S3 presigned PUT/checksum/
   ETag CORS from localhost:3000. Confirm other origins fail CORS. Validate small
   roster/branding payloads and bounded completion/receipt recovery. Processing
   remains queued: Lambda concurrency0, SQS mapping/recovery disabled and
   biometrics off. Worker activation and full synthetic photo E2E need separate
   authorization; they are not prerequisites to release this endpoint amendment.

Remaining blockers are approvals/guard release, real deployment inputs, actual
private initialization/service startup and bounded hosted timeout acceptance.
No custom domain, ACM certificate, Amplify app ID or DynamoDB stack blocks Stage1.

## Changed files

- `infra/lib/hosted-runtime-stack.ts`: HTTP API/private integration, internal ALB,
  Stage1 origin and foundation phase.
- `infra/lib/hosted-provisioning.ts`: optional Stage2 inputs, exact generated-ID
  grants, scoped service-linked-role proposal and quota-sized resource ceiling.
- `infra/lib/hosted-security.ts`, `infra/bin/hosted-security-plan.ts`: omit web
  session boundary in Stage1; retain Stage2 implementation.
- `infra/bin/hosted.ts`: explicit frontend stage/gateway phase assemblies.
- `infra/lib/runtime-origin.ts`, `infra/bin/runtime-origin.ts`: exact Stage1
  localhost origin and matching S3/API parameter renderer.
- `infra/test/generated-endpoints.test.ts`:6 scoped topology/IAM/origin tests.
- `apps/web/src/lib/auth/cognito-config.ts`, `apps/web/tests/stage1-origin.test.ts`:
  minimal local-session/generated-API config and2 targeted acceptance/denial tests.
- `docs/architecture/current-architecture.md`,
  `docs/exec-plans/p3-hosted-runtime-amendment.md`, this runbook and
  `tasks/P3-RUNTIME-ENDPOINTS.yaml`: current decision, supersession, evidence and
  approvals still outstanding.

Measured with17-character VPC IDs and generated-shape API/link IDs: Stage1
boundary5014 bytes / identity shards5947 and4451; Stage2 boundary6128 / shards
5947,5830,538. The renderer enforces6144-byte managed-policy quotas against the
actual scope; do not install a policy that fails the renderer's quota guard.
