# Stage 1 restricted synthetic development release

Prepared from merged main `3b75d5824cdcdaa233c3ad80fe84a4ff0118a4cc` on
4 December 2026. This is a local release candidate, not an executed deployment.
The current instruction prohibits AWS mutations, commits, pushes and merges.
All implementation PRs and post-merge CI are reported complete by the owner;
those tests and historical infrastructure audits are not repeated here.

## Approval and revised G10 restriction

The active conversation reports **Nabila's approval of restricted synthetic-data
development deployment and temporary deferral of the RDS restoration test**.
Record that decision as an owner approval of that bounded operational scope;
do not mislabel it as a passed restoration test, production acceptance, approval
of an unseen final release delta, or permission to execute in this turn.

For this Stage 1 release, the former G10 prohibition on all runtime/data use
until restoration proof is amended to permit the controlled private initializer
and localhost-facing development API with synthetic data only. G10 remains
**RESTRICTED_SYNTHETIC_DEVELOPMENT_ACCEPTANCE_WITH_RESTORATION_OUTSTANDING**.
Full recovery/operational acceptance is incomplete. Existing backup custody,
encryption, retention and RDS deletion protection are unchanged. This decision
does not authorize restore, replacement, deletion, production/non-synthetic data,
outbound messaging, payments, biometrics, or worker activation. Restoration
proof is still required before any claim of complete recovery acceptance;
production or expansion beyond the approved synthetic development scope needs
its own review and owner decision. The original restoration deadline remains
**11 December 2026**; no revised deadline was approved. **Shaheer is the proposed
execution operator, not an approved assignment**. Nabila is responsible for
approval and acceptance. The test remains outstanding and does not block this
release preparation; the temporary synthetic-only deferral does not close it.

This dated amendment supersedes the conflicting restoration/runtime sentence
in the historical [MS09 manual contract](p3-002-ms09-readiness/manual-deployment.md)
only for this release. It does not reopen seven-stack creation or override other
manual-operation, distinct-verifier, evidence-custody and STOP requirements.
The earlier [generated-endpoint proposal](p3-generated-https-endpoints.md) remains
the topology/route-limit reference; its LOCAL_ONLY status is superseded only for
the Stage 1 source delta reviewed here. Stage 2 and legacy prohibitions remain.

## Minimum source change

- Release the Stage 1 HostedRuntime target rule while retaining exact approved
  account and us-east-1 assertions. Stage 2 remains LOCAL_ONLY.
- Release the two Stage 1 HostedSecurity boundaries; the WebSession/Stage 2
  variant remains LOCAL_ONLY.
- Release Application's runtime-policy rule only for explicit frontendStage
  stage1. Its resources, roles, trust, policies and original-image denies are
  otherwise identical to the reviewed runtime integration.
- Add a repository phase to the existing HostedRuntime stack. It contains only
  the same retained, immutable, scan-on-push ECR repository logical ID used by
  later phases. It has no API image parameter, secret, task definition, service,
  ALB or Gateway. This resolves image publication without a placeholder digest
  or an unverified task run. Foundation still permits only desired count zero;
  complete still defaults to zero.
- Add three focused release assertions and update the two affected existing
  guard expectations. No API, database, SQL, authentication or worker source
  changes are included. P3-021 and planned migration 0017 are untouched.

## Private preparation and inputs

Private files are under `.storage/stage1-release-20261204/`, ignored by Git.
The offline `prepare.cjs` creates a new candidate directory and refuses existing
destinations. It synthesizes repository/foundation/complete templates and the
existing Processing stack with the approved ZIP. It writes exact account/VPC/
subnet-scoped hosting policies, service-linked-role grant, CFN-role trust and
installer permissions, runtime boundary update, origin fragment and parameters.
It never executes AWS calls. Read-only account/exports, bootstrap-secret ARN
metadata and the four affected deployed templates bind the release to existing
resources; no secret value is retrieved.

The worker ZIP seal is
`9af13d0fbae44def9db5bc55b9af328208aeccab2ea31286efd1e2fd431e497a`.
CDK's asset key is derived from the synthesized manifest, not assumed to equal
the raw ZIP SHA256. The staged ZIP bytes must match that seal before exact-key
S3 publication/read policies are emitted. Both functions stay concurrency zero,
their SQS mapping false and cleanup rule DISABLED; biometrics remain false.

The verified Linux ARM64 image from the approved main commit is still being
prepared. No placeholder is used: foundation/complete parameter files are not
emitted until its published digest is privately bound. No desired-count-one
parameter file is emitted by this preparation. Generated Gateway IDs and the
verified-image initializer revision do not exist yet; child policies and
RunTask permissions must be pinned after the relevant deployment outputs exist.
Keep all real identities, inputs, plans, receipts, package keys and artifacts
outside Git. Re-seal each refreshed candidate; never silently overwrite evidence.

## Attended executable sequence after final release authorization

The following commands are a future attended sequence, not instructions to run
now. Use the existing authenticated `marathon-dev` profile/us-east-1. Bind a
distinct verifier and approved operation window; retain two private evidence
copies. At each mutation: seal the exact input/template/policy bytes, create one
change set, inspect the full returned plan, then execute only its returned ID
after review. STOP on denied/uncertain calls, replacement, unexpected changes,
identity/hash mismatch or failed postcheck. Do not retry, destroy or recover
automatically. Never deploy all stacks or bootstrap CDK.

1. The security operator installs the prepared exact hosting boundary and
   managed identity shards on the new CFN-only HostedExecution role, with the
   prepared trust and exact boundary. Use managed shards, not an oversized
   aggregate inline role policy. Install the two TaskExecution/Initializer
   boundaries through the Stage 1 HostedSecurity template. Update only the
   existing RuntimeBoundary policy document using the sealed deployed foundation
   template; preserve all other foundation resources/properties. Install only
   the separate exact `AWSServiceRoleForAPIGateway` creation grant for the
   foundation operator, then create that missing service-linked role:

   ```powershell
   aws iam create-service-linked-role --aws-service-name ops.apigateway.amazonaws.com --profile marathon-dev --region us-east-1
   ```

   Do not put IAM/administrator/service-linked-role grants on API, initializer,
   worker or upload runtime roles. Re-read installed versions/trust/boundaries
   and require exact reviewed matches before continuing.

2. CREATE `MarathonPhotoDevHostedRuntime` with the repository template and only
   ApprovedDevAccount, passing the exact HostedExecution role. Require the plan
   to add just one ECR repository and terminal CREATE_COMPLETE. The following
   illustrates the common create/review/execute protocol (private variables
   come from the sealed release bundle):

   ```powershell
   aws cloudformation create-change-set --stack-name MarathonPhotoDevHostedRuntime --change-set-name marathon-photo-hosted-stage1-repository --change-set-type CREATE --template-body "file://$Release/repository/MarathonPhotoDevHostedRuntime.template.json" --parameters "file://$Release/parameters.repository.private.json" --capabilities CAPABILITY_NAMED_IAM --role-arn $HostedExecutionRoleArn --on-stack-failure DO_NOTHING --profile marathon-dev --region us-east-1 > "$Private/repository-create.json"
   $RepositoryChange = Get-Content "$Private/repository-create.json" -Raw | ConvertFrom-Json
   aws cloudformation wait change-set-create-complete --stack-name $RepositoryChange.StackId --change-set-name $RepositoryChange.Id --profile marathon-dev --region us-east-1
   aws cloudformation describe-change-set --stack-name $RepositoryChange.StackId --change-set-name $RepositoryChange.Id --profile marathon-dev --region us-east-1 > "$Private/repository-plan.json"
   # Inspect and approve the complete returned plan/ID before this separate call.
   aws cloudformation execute-change-set --stack-name $RepositoryChange.StackId --change-set-name $RepositoryChange.Id --profile marathon-dev --region us-east-1
   aws cloudformation wait stack-create-complete --stack-name $RepositoryChange.StackId --profile marathon-dev --region us-east-1
   ```

3. Under the repository-only ImagePublisher grant, authenticate Docker to the
   exact repository registry and push the sealed Linux ARM64 image. Check its
   source commit, build/import evidence, final manifest platform and immutable
   tag/digest; the Docker image config ID is not its registry manifest digest.
   Bind the observed matching ECR digest privately. Do not rebuild from a dirty
   workspace or silently change the approved API source.

   ```powershell
   aws ecr get-login-password --profile marathon-dev --region us-east-1 | docker login --username AWS --password-stdin $Registry
   docker tag $VerifiedLocalImage "$RepositoryUri`:$ImmutableTag"
   docker push "$RepositoryUri`:$ImmutableTag"
   aws ecr describe-images --repository-name marathon-photo-dev-api --image-ids imageTag=$ImmutableTag --profile marathon-dev --region us-east-1 > "$Private/published-image.json"
   # Verify manifest platform/digest and provenance before binding apiImageDigest.
   docker logout $Registry
   ```

4. Rerun the offline preparation with the verified published image digest in
   private inputs and a fresh destination. UPDATE HostedRuntime using the
   foundation template, complete exact parameters and ApiDesiredCount=0. This
   retains the same ECR logical ID and adds private hosting, generated-ID roots
   and task definitions referencing the verified digest. No task runs. Require
   nonreplacement of ECR and all existing stateful resources.
5. Capture HttpApiId/VpcLinkId outputs. Rerender/install exact generated-ID
   hosting policies before UPDATE to the complete template, still count zero.
   Unpinned children remain explicitly denied. Require VPC Link AVAILABLE and
   the intended default route/integration/stage only.
6. Apply the reviewed Application runtime-policy UPDATE and Storage UploadOrigin
   `http://localhost:3000` UPDATE, preserving all existing parameters/resources.
   Keep the scoped original-read denies and exact PUT/checksum/ETag CORS.
7. Capture the verified-image InitializationTaskDefinition revision, generate
   its exact-revision RunTask/PassRole grant, and run one private Fargate
   initializer task in the existing two worker subnets and initialization SG,
   assignPublicIp DISABLED. Its override is `initialize` only for a database not
   initialized; otherwise `verify`. Bind the real approval reference, not a new
   migration stamp or client-supplied database identity.

   ```powershell
   aws ecs run-task --cluster marathon-photo-dev --task-definition $InitializerTaskArn --launch-type FARGATE --network-configuration "file://$Release/initializer-network.private.json" --overrides "file://$Private/initializer-override.json" --profile marathon-dev --region us-east-1 > "$Private/initializer-run.json"
   # Require an empty failures array and the exact returned task ARN; no retry.
   aws ecs wait tasks-stopped --cluster marathon-photo-dev --tasks $InitializerRunArn --profile marathon-dev --region us-east-1
   aws ecs describe-tasks --cluster marathon-photo-dev --tasks $InitializerRunArn --profile marathon-dev --region us-east-1 > "$Private/initializer-result.json"
   ```

   Require exit zero and fixed `hosted_database_verified` result through the
   approved private verification path, migrations through 0016, verify-full TLS
   and startup checks under the separate real LOGIN principals. API and worker
   use the same existing private RDS endpoint/service credentials. Preserve
   partial state on failure; no reset/replacement or SQL 0017 is permitted.
8. Publish the sealed worker ZIP to the exact synthesized asset key and UPDATE
   the existing Processing stack with its prepared template and existing
   parameters. Require exactly the intended code changes and unchanged function
   identities/configuration, concurrency [0,0], mapping false and rule DISABLED.
   No invocation or activation is part of this release. The existing restricted
   processing CFN role already has reviewed asset-read permissions; no broader
   bootstrap/image role or AdministratorAccess is required.
9. Only after the verified image and successful private initialization receipts
   are checked by the distinct verifier, prepare/review a complete-template
   UPDATE with ApiDesiredCount=1. Never invoke the API task directly or reuse a
   pre-publication initializer revision. Require ECS stability and HTTPS
   readiness, unauthenticated staff denial and synthetic tenant/event denials.
   Privately configure/restart localhost Next with the generated API endpoint,
   existing Cognito settings and memory-local sessions. The verified Cognito
   logout correction is preserved, not repeated. Test paths/queries/raw bodies,
   login/logout, exact S3 CORS/checksum/ETag and bounded 10s-client/30s-Gateway
   behavior. Original multipart bytes go directly to S3. Processing stays off.

For each UPDATE use the same returned-ID protocol as step 2 with
`--change-set-type UPDATE`, no CREATE-only on-stack-failure option, and preserved
previous parameters where appropriate. The prepared private sequence supplies
the complete concrete file/role bindings; missing dynamic inputs are explicit
STOP conditions, not guessed ARNs or runnable placeholder files.

## Verification and release limits

TypeScript build and the 13 affected existing infrastructure assertions passed;
the three new release regressions passed. Private offline repository, foundation,
complete and packaged-disabled Processing syntheses passed. The preparation
checks the approved ZIP and disabled activation invariants. Deployed-template
comparisons, private policy quotas and exact candidate review are recorded with
the private release manifest. No full local database tests, historical audits,
AWS mutations, commits, pushes, merges, P3-021 edits or data changes were run.

Independent protected review/QA of this new delta and final exact-candidate
human release remain separate from prior merged-main reviews and the synthetic
deployment/restore-deferral decision. The restoration test remains outstanding.
