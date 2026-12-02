> MS-07 operational addendum (2 December 2026): the accepted seven-stack baseline and current supported operational contract are in the [MS-07 runbook](../exec-plans/p3-002-ms07/operational-runbook.md), [controlled CREATE/recovery protocol](../exec-plans/p3-002-ms07/controlled-change-set-and-recovery-contract.md) and [scope proposal](../exec-plans/p3-002-ms07/ms07-scope-and-adapter-proposal.md).
> The dated monolithic/client/command sections below are preserved historical guidance, not authorization or the current seven-stack client. Accepted MS03v2/MS06 evidence controls current IAM/templates. Do not execute these historical deploy/destroy/rollback examples or bypass the seven deployment prohibitions. This update grants no AWS/publication/executable-adapter authority; IR02/IR03 remain operationally OPEN and AWS NO-GO.

# P3-002 restricted CDK bootstrap design

20 November 2026. F2 remediation design, **not deployed, approved or live-validated**.
The independent review of `1e72a7ac771514496ac5548702e76fc6616b1b85`
identified the default administrator execution policy and account-wide trust as
a High deployment blocker. Plain/default `cdk bootstrap` is prohibited for this
project. AWS documents both the [administrator default and customization contract](https://docs.aws.amazon.com/cdk/v2/guide/bootstrapping-customizing.html).

## Reviewable offline artifacts

From `infra/`, run `npm ci`, `npm test`, `npm run synth`, then
`npm run bootstrap:plan`. The final command **only reads the pinned CLI's local
version-34 bootstrap template and writes JSON** under ignored
`.tools/bootstrap-plan/`. It never reads credentials, performs SDK calls or
executes bootstrap/deployment. The renderer deliberately fails on a different
upstream contract version. Review the TypeScript source in
[`bootstrap-plan.ts`](../../infra/lib/bootstrap-plan.ts) and the rendered files:

| File | Purpose / authority |
|---|---|
| `foundation.json` | Eight retained, customer-managed IAM policies owned by a separate security operator; never managed by the application execution role |
| `bootstrap.json` | Restricted `CDKToolkit` proposal using those policies; default qualifier `hnb659fds`, version parameter/output 34, custom bootstrap variant |

The generated artifacts contain pseudo-parameters, not a real account ID, role
ARN, email address or credential. They are reproducible review artifacts, not
files to commit. Pin their SHA-256 hashes in the eventual approval record.

## Identities, trust and permissions

| Identity | Trust / effective permissions |
|---|---|
| Security/bootstrap operator | Separately approved short-lived SSO security role with MFA enforced by the identity provider. Creates/reviews foundation and bootstrap only; this authority is not delegated to ordinary deployment or hosted CI |
| Approved deployment principal | Exact same-account role ARN supplied privately as `ApprovedDeploymentPrincipalArn`; its identity policy permits `sts:AssumeRole` and `sts:TagSession` only on the two active bootstrap roles below |
| `cdk-hnb659fds-deploy-role-ACCOUNT-us-east-1` | Account-root principal **plus exact `aws:PrincipalArn` condition**, not unconstrained account trust. Can change only `MarathonPhotoDev`; read its asset bucket and version parameter; pass only the exact CloudFormation execution role to `cloudformation.amazonaws.com` |
| `cdk-hnb659fds-file-publishing-role-ACCOUNT-us-east-1` | Same exact operator condition. Read/write only the versioned bootstrap asset bucket and its objects; no delete, application object access, cross-account bucket grants or KMS wildcard permissions |
| `cdk-hnb659fds-cfn-exec-role-ACCOUNT-us-east-1` | Trusted only by `cloudformation.amazonaws.com`; three split, resource-scoped execution policies plus an execution boundary. No human assume-role trust. Can create/update/rollback this stack's enumerated service resources |
| Lookup / image publishing roles | Preserved names for the bootstrap contract, but explicit assume-role deny and deny-all boundary/policy. No `ReadOnlyAccess`, ECR repository or image publishing. This app performs no lookups and uses no container assets |
| Runtime roles | Three fixed names under `/marathon-photo/dev/`: `MarathonPhotoDev-Worker`, `MarathonPhotoDev-DemoApi`, `MarathonPhotoDev-Upload`. Separate `RuntimeBoundary` ceiling plus their existing narrow inline policies and service/role trust |

Trust applies the operator ARN condition to both `AssumeRole` and `TagSession`;
external-ID deputization is not permitted. Account-root trust remains constrained
to that ARN, so a cross-account ARN cannot satisfy it. The approved account is a
required parameter compared to the actual account, and region must be `us-east-1`.
No extra trusted accounts, wildcard principal allow, GitHub OIDC provider, access
key, administrator policy or hosted deployment workflow is introduced.

The security operator must grant the approved deployment principal exactly:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["sts:AssumeRole", "sts:TagSession"],
    "Resource": [
      "arn:aws:iam::ACCOUNT:role/cdk-hnb659fds-deploy-role-ACCOUNT-us-east-1",
      "arn:aws:iam::ACCOUNT:role/cdk-hnb659fds-file-publishing-role-ACCOUNT-us-east-1"
    ]
  }]
}
```

`ACCOUNT` is an explicit placeholder to replace privately after approval, never
an ID to copy into Git. The operator also needs read-only `DescribeStacks` for
`CDKToolkit` and `ssm:GetParameter` on its bootstrap version for CLI discovery.
Do not grant direct service mutation, `iam:PassRole`, foundation modification or
bootstrap update to the ordinary deployment principal. Existing unrelated
permissions on that principal require separate inspection and removal/restriction;
this design cannot erase privileges granted elsewhere.

## Boundaries and escalation review

The 23 November 2026 readiness correction removes the budget service grant and
its derived execution-boundary actions. No policy grants `budgets:*` actions or
access to a budget ARN; billing monitoring is separately managed. P3-023/P3-024
trust, mapping, target, account-scoping and external-access controls remain.

`ExecutionPermissions1` through `3` enumerate service actions and development
resource prefixes. Read/list APIs and generated Lambda mapping UUIDs have explicit
exceptions. EC2 creation is account/region scoped; tag-on-create requires the
approved project/environment tags and `ec2:CreateAction`. Subsequent network
mutation/rollback requires those resource tags. Arbitrary retagging of existing
networks is not granted. Name prefixes are derived from this exact stack name;
changing names, adding assets/services or increasing scope requires policy review.

The **22 November 2026 N1 follow-up** separates `CreateEventSourceMapping`
(`Resource: "*"`, because creation has no resource-level authorization) from
`GetEventSourceMapping`, `UpdateEventSourceMapping` and `DeleteEventSourceMapping`
(the same account/region's `event-source-mapping:*` ARN). Both grants require
`aws:RequestedRegion = us-east-1` and `ArnEquals` on `lambda:FunctionArn` to the
exact unqualified `marathon-photo-dev-worker` ARN in the current account/region.
No wildcard function, qualifier suffix or `IfExists` condition is permitted.
AWS's [service authorization action table](https://docs.aws.amazon.com/service-authorization/latest/reference/list_lambda.html)
documents the resource model and FunctionArn support for all four actions; it is
more specific than the broader examples in the
[Lambda user permissions guide](https://docs.aws.amazon.com/lambda/latest/dg/permissions-user-function.html).
The [follow-up report](../exec-plans/p3-002-security-followup-2026-11-22.md)
records exact policy assertions and compatibility evidence. These are offline
structure checks; service-side authorization/CloudFormation validation still
requires independent review and separately authorized AWS testing.

`ExecutionBoundary` caps the regional service action set, while its identity
administration statements retain the exact runtime role ARNs and boundary
conditions. The service ceiling uses `Resource: *`; the three attached execution
policies provide the narrower resource restrictions. A boundary grants nothing by
itself. All bootstrap roles have their respective immutable pre-existing boundary.
The generated policies fit the 6,144-character managed-policy quota after resolving
pseudo-parameters; splitting avoids an oversized execution policy.

Only these delegation hops are allowed:

1. Deployment role -> exact bootstrap execution role, with
   `iam:PassedToService = cloudformation.amazonaws.com`.
2. Execution role -> exact `/marathon-photo/dev/MarathonPhotoDev-Worker` role,
   with `iam:PassedToService = lambda.amazonaws.com`.

No ECS task is deployed, so no ECS `PassRole` is granted. Runtime role creation or
boundary replacement requires the exact `RuntimeBoundary` ARN. Removing a boundary,
creating IAM users/keys, attaching managed policies, creating policy versions or
altering foundation policies is denied/not granted. Runtime ceilings exclude the
database bootstrap secret, identity administration, face/collection APIs and
arbitrary role assumption. Existing inline permissions still narrow each runtime
identity. AWS documents [boundary intersection](https://docs.aws.amazon.com/cdk/v2/guide/customize-permissions-boundaries.html)
and [resource/service-scoped PassRole](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_use_passrole.html).

The five generated secret names are fixed under `marathon-photo/dev/` as
`bootstrap`, `app`, `identity`, `worker`, `public`. This removes reliance on
CloudFormation's generated-name algorithm for the permission ceilings. Execution
secret permissions enumerate those names with Secrets Manager's six-character
ARN suffix wildcard; the runtime ceiling lists only the four runtime names.
Password generation, separate principals, secret contents and retention are
unchanged. Never import/reuse an existing same-named secret without a reviewed
reconciliation; no secret or database is created by this offline renderer.

This is bounded deployment authority, not an assertion that deploying arbitrary
code is harmless: execution can update the worker and its inline policy, and
can resolve generated database secrets. The runtime boundary caps the runtime
roles' *permissions* only. It does **not** limit who a role's trust policy admits,
nor what bucket, queue or topic resource policies grant, so a deployed template
could make a runtime role assumable by, or grant data access to, an external
account (P3-002 N1). Two controls cover that gap. First, the foundation creates an account
IAM Access Analyzer (`MarathonPhotoDev-ExternalAccess`). An EventBridge rule
(`marathon-photo-dev-external-access`) forwards every ACTIVE external-access
finding to the foundation-owned `MarathonPhotoDev-SecurityAlerts` SNS topic, whose
email destination is the private `SecurityAlertEmail` parameter. The execution
role is explicitly denied `access-analyzer:*` and any change to that topic or
rule. This is detective, not preventive. Second, review every trust and
resource-policy diff in each change set before execution. Runtime-boundary S3
grants also require `s3:ResourceAccount` = this account (N2), so bucket-name
wildcards cannot match another account's bucket. Review exact templates,
assets, trust changes and secret handling at each deployment. The
security operator must establish/verify the RDS service-linked role separately;
the execution role cannot create it or remove its AWS-managed protections.

## Asset controls

The sole bootstrap asset bucket uses SSE-S3, block-all-public-access,
bucket-owner-enforced ownership, versioning, one-day abandoned multipart cleanup
and 30-day noncurrent-version expiration. HTTPS and TLS >=1.2 deny policies are
retained alongside the bucket on deletion/replacement. No new customer KMS key,
ECR, public policy or cross-account asset permission exists. Publishing does not
grant deletion/garbage-collection permissions. Review later garbage collection
separately. Asset contents must exclude secrets, data, environment files and local
tools before publication. This local task publishes no assets.

## Future commands: manual authorization required, not executed

Before any cloud command: obtain independent security review/full QA of the
rendered templates and source, green hosted CI on the new head, nabilazahraa's exact-head
approval and explicit `production_aws` approval for each foundation, bootstrap and
application change. Approval must name the account privately, region, operator
ARN, resource/policy scope, separately verified billing coverage, notification destination and template
hashes. Cloud authentication is not approval. Run with short-lived SSO sessions,
tracing disabled. Verify caller/account privately, without recording credentials.

The security administrator's **future** PowerShell procedure, from `infra/`:

```powershell
# Private process values supplied from the approval record; no values are invented.
$devAccount = Read-Host 'Approved development account ID'
$deploymentPrincipalArn = Read-Host 'Approved deployment role ARN'
$securityAlertEmail = Read-Host 'Approved monitored security-alert address'
aws sts get-caller-identity --profile marathon-dev --region us-east-1
# Stop unless caller/account/role exactly match the independently approved record.

# Security-operator credentials must be used for both commands, never the ordinary deploy role.
aws cloudformation deploy --profile marathon-dev --region us-east-1 `
  --stack-name MarathonPhotoDevSecurityFoundation `
  --template-file .tools/bootstrap-plan/foundation.json `
  --capabilities CAPABILITY_NAMED_IAM `
  --parameter-overrides "ApprovedDevAccount=$devAccount" "SecurityAlertEmail=$securityAlertEmail" `
  --tags env=dev project=marathon-photo task=P3-002
# Confirm the SNS email subscription, then verify a test finding or archived
# finding reaches the security destination before relying on N1 monitoring.

# This CloudFormation deployment IS bootstrap; execute only under separate bootstrap approval.
# Direct CloudFormation is deliberate: do not reintroduce default CLI policy/trust options.
aws cloudformation deploy --profile marathon-dev --region us-east-1 `
  --stack-name CDKToolkit --template-file .tools/bootstrap-plan/bootstrap.json `
  --capabilities CAPABILITY_NAMED_IAM `
  --parameter-overrides "ApprovedDevAccount=$devAccount" `
    "ApprovedDeploymentPrincipalArn=$deploymentPrincipalArn" `
  --tags env=dev project=marathon-photo task=P3-002
aws cloudformation update-termination-protection --profile marathon-dev `
  --region us-east-1 --stack-name CDKToolkit --enable-termination-protection
```

Do not run `cdk bootstrap` without the approved custom template, and do not pass
`--trust`, `--trust-for-lookup`, `AdministratorAccess`, default example boundaries
or unrelated execution policies. The custom variant protects against accidental
replacement by a later default CLI bootstrap. The template maintains the default
synthesizer's role names, asset bucket, SSM parameter and version outputs.

The security operator's own access must be separately time-bound and scoped to
these two stacks, exact managed-policy paths, exact bootstrap role names,
bootstrap bucket/SSM parameter and tag operations. It must have no participant-data
or production access. Its stronger ability to define boundaries cannot be safely
delegated to the identities constrained by those boundaries. Its identity, trust,
permissions and any SCP/session restrictions require independent approval before
the example commands; **no specific security-operator ARN or effective policy has
been verified in AWS**.

After approval, use IAM Access Analyzer policy validation and simulated positive/
negative tests on the privately resolved policy documents, then verify effective
policies/trust/boundaries in AWS. Exercise denied other-stack/cross-account access,
other-region writes, boundary removal/replacement, policy alteration, arbitrary
retagging, extra `PassRole`, lookup/image assumption and unapproved operator
assumption. Check CloudFormation resource-provider permissions, EC2 tag-on-create/
rollback behavior and RDS service-linked-role compatibility. Local template tests
and lint do not prove these service-side behaviors. Fail closed; missing permission
means review a narrow amendment, never attach an administrator policy.

Application deployment and notification confirmation remain governed by the
[stack runbook](dev-aws-stack.md). Teardown/bootstrap destruction is separately
authorized, uses separate narrowly reviewed permissions and must preserve asset,
data and cost-monitoring retention obligations. Ordinary deploy permissions do not
include `DeleteStack`. No bootstrap command, deployment or AWS validation was run.
