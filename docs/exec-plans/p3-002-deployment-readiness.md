# P3-002 development deployment readiness

Updated 23 November 2026. These are the real Marathon Photo development stacks:
`MarathonPhotoDevSecurityFoundation`, restricted `CDKToolkit`, `MarathonPhotoDev`.
**No AWS changes are authorized by this checklist.** Record the exact approved
head/template hashes and authorization for each cloud change before its commands.

| Prerequisite | Required evidence / current status |
|---|---|
| GitHub gates | Administrator will configure separately; verify [required protection](../architecture/p3-002-github-protection.md). Not claimed enabled |
| Independent review | Historical FAIL followed by 22 November AI PASS WITH FINDINGS; F1 protection and F5 dependency corrections recorded in P3-002. P3-023/P3-024 fixes are merged. This readiness delta still needs independent review/full QA; notification delivery remains unverified |
| Release approval | Independent remediation re-review/full QA, green new-head hosted `checks`, nabilazahraa's exact-head human approval; none inferred from local tests |
| AWS approval | Separate recorded `production_aws` approval for foundation, bootstrap, asset publication/change-set preparation, application deployment and outbound confirmation/delivery tests |
| Account / region | Match the privately supplied approved development account using `marathon-dev`; all regional commands use `us-east-1`. Account ID stays outside Git |
| Bootstrap | Approve [restricted templates and commands](../architecture/p3-002-bootstrap-security.md); no default AdministratorAccess bootstrap. Exact operator trust, five bounded roles, private encrypted/versioned asset bucket with retained TLS policy; no lookup/image capability |
| AWS permissions | Approved security operator creates the eight foundation policies and bootstrap resources; ordinary operator may assume only file-publishing/deploy roles. Deploy role passes only the exact CFN execution role; execution role passes only the worker role to Lambda. Validate effective policies, boundaries, tag-on-create/rollback, RDS service-linked role and negative IAM cases |
| Notifications / costs | Approve actual monitored destinations and confirmation requests; privately provide required `ApprovedAlertEmail`, `AlertDestinationApproval` and the foundation's `SecurityAlertEmail` (external-access findings, P3-024). Optional `UploadOrigin` (exact approved dashboard origin) enables the originals-bucket CORS rule for browser part uploads; leave it empty for the initial worker-disabled deploy unless the owner approves an origin. Verify independent billing-alert coverage during confirmation window, then actual operational SNS/CloudWatch delivery. No stack budget or budget permissions; separately verify billing-alert coverage |
| Integration | Deploy disabled worker initially. P3-003 database grants/bootstrap, P3-004 storage adapter, P3-005 packaged worker and P3-009 OCR remain reviewed integration work; no route, handler or database migration is invented here |

The [23 November verification report](stage3-deployment-readiness-2026-11-23.md)
records this checkout's baseline, exact template delta and local results. The old
P3-015 checkout was used only as a read-only reference. The 17.11 configuration
is not evidence of live RDS orderability or migration compatibility; verify those
under separate AWS authorization. No existing AWS resource is modified here.

## Expected resources and cost

Offline render: **8 foundation policies + 5 foundation monitoring resources (IAM
Access Analyzer, EventBridge rule, SNS topic/policy/subscription; P3-024) + 8 bootstrap
resources + 75 application resources**. The account analyzer for external access is free; SNS email is
negligible. Application: VPC/two AZs/six subnets, one NAT and S3 endpoint, two
private S3 buckets, SQS/DLQ, disabled ARM64 Python Lambda/mapping, private encrypted
PostgreSQL 17.11 RDS (attached `postgres17` parameters), five generated secrets, three bounded runtime roles, logs,
seven alarms/dashboard, retained operational SNS topic/policy/subscription. No API compute
is created by this task. Review the rendered change sets before executing them.

Existing [cost assumptions](../architecture/dev-aws-stack.md#cost-estimate-usd-us-east-1-730-hoursmonth):
about **USD 56.18/month idle**, **USD 60–65/month** for the documented 2,000-photo
example, before tax/variable changes. They are planning estimates, not measured
capacity or a spend cap. Confirm current rates in the account's pricing estimate
before approval. Retained objects/secrets/backups/assets and notification requests
continue to cost money after teardown; assign custody of retained operational SNS alerts and separate billing alerts.

## Approved operator commands (future only)

From `infra/`, regenerate the reviewed artifacts locally:

```powershell
npm ci
npm test
npm run synth
npm run bootstrap:plan
npm audit --audit-level=moderate --offline=false
Get-FileHash cdk.out/MarathonPhotoDev.template.json,.tools/bootstrap-plan/foundation.json,.tools/bootstrap-plan/bootstrap.json -Algorithm SHA256
$devAccount = Read-Host 'Approved account ID from private approval record'
$actualAccount = aws sts get-caller-identity --profile marathon-dev --region us-east-1 --query Account --output text
if ($LASTEXITCODE -ne 0 -or $actualAccount.Trim() -ne $devAccount) { throw 'Account verification failed' }
# Also verify the caller's assumed-role identity against the approved operator record.
```

After their **separate** approvals, the security operator runs the exact
[foundation/bootstrap commands](../architecture/p3-002-bootstrap-security.md#future-commands-manual-authorization-required-not-executed)
using `marathon-dev`; enable/verify `CDKToolkit` termination protection. Do not
substitute default bootstrap, broad policies or additional trust. Stop on failed
policy validation or unexpected existing resources rather than importing/deleting.

For application deployment, use `marathon-dev` only as the source of short-lived
role sessions. The helper below keeps temporary credentials in process memory,
restores the caller's environment and never prints the AssumeRole response.
Do not use shell tracing/transcription, `--debug` or persist session credentials.

```powershell
function Invoke-CdkRole([string]$Kind, [scriptblock]$Action) {
  $roleArn = "arn:aws:iam::${devAccount}:role/cdk-hnb659fds-${Kind}-role-${devAccount}-us-east-1"
  $session = aws sts assume-role --profile marathon-dev --region us-east-1 `
    --role-arn $roleArn --role-session-name marathon-p3-002 --output json | ConvertFrom-Json
  if ($LASTEXITCODE -ne 0 -or -not $session.Credentials.SessionToken) { throw 'Role assumption failed' }
  $names = @('AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY','AWS_SESSION_TOKEN','AWS_PROFILE','AWS_DEFAULT_PROFILE')
  $saved = @{}
  foreach ($name in $names) { $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
  try {
    $env:AWS_ACCESS_KEY_ID = $session.Credentials.AccessKeyId
    $env:AWS_SECRET_ACCESS_KEY = $session.Credentials.SecretAccessKey
    $env:AWS_SESSION_TOKEN = $session.Credentials.SessionToken
    Remove-Item Env:AWS_PROFILE,Env:AWS_DEFAULT_PROFILE -ErrorAction SilentlyContinue
    & $Action
    if ($LASTEXITCODE -ne 0) { throw 'Approved AWS operation failed; stop and review' }
  } finally {
    foreach ($name in $names) { [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process') }
    $session = $null
  }
}
```

Privately prepare ignored `.tools/private-deployment-parameters.json` as a standard
CloudFormation parameter array with three `ParameterKey`/`ParameterValue` entries:
`ApprovedDevAccount`, `ApprovedAlertEmail`, `AlertDestinationApproval`. Values must
come from the approval record; no example recipient is supplied. Do not commit,
print or pass that file's contents in command arguments. NoEcho masks the email
in CloudFormation parameter displays; authorized SNS administrators can see it.

The initial disabled template has inline Lambda code. Stage that exact reviewed
template, create a **CREATE** change set, inspect its resource-only summary, and
execute only after approval of that exact change set. An existing stack requires
a separately reviewed UPDATE procedure. Do not resolve an unexpected name clash
by deleting retained resources. These commands perform real cloud changes.

```powershell
$head = git rev-parse HEAD # Must equal the exact head in the approval record.
$bucket = "cdk-hnb659fds-assets-${devAccount}-us-east-1"
$key = "p3-002-reviewed-templates/$head.json"
$changeSet = "p3-002-$($head.Substring(0,12))"
$executionRole = "arn:aws:iam::${devAccount}:role/cdk-hnb659fds-cfn-exec-role-${devAccount}-us-east-1"
Invoke-CdkRole 'file-publishing' {
  aws s3 cp cdk.out/MarathonPhotoDev.template.json "s3://$bucket/$key" --region us-east-1 --only-show-errors
}
Invoke-CdkRole 'deploy' {
  aws cloudformation create-change-set --region us-east-1 --stack-name MarathonPhotoDev `
    --change-set-name $changeSet --change-set-type CREATE --capabilities CAPABILITY_NAMED_IAM `
    --role-arn $executionRole --template-url "https://$bucket.s3.us-east-1.amazonaws.com/$key" `
    --parameters file://.tools/private-deployment-parameters.json --tags Key=env,Value=dev Key=project,Value=marathon-photo Key=task,Value=P3-002 --query Id --output text
  if ($LASTEXITCODE -ne 0) { throw 'Change-set creation failed' }
  aws cloudformation wait change-set-create-complete --region us-east-1 --stack-name MarathonPhotoDev --change-set-name $changeSet
  if ($LASTEXITCODE -ne 0) { throw 'Change set not ready' }
  aws cloudformation describe-change-set --region us-east-1 --stack-name MarathonPhotoDev --change-set-name $changeSet --query 'Changes[].ResourceChange.{Action:Action,Type:ResourceType,Replacement:Replacement}'
}
# STOP: record approval of this exact change set and destination/confirmation readiness.
Invoke-CdkRole 'deploy' {
  aws cloudformation execute-change-set --region us-east-1 --stack-name MarathonPhotoDev --change-set-name $changeSet --no-disable-rollback --no-retain-except-on-create
  if ($LASTEXITCODE -ne 0) { throw 'Change-set execution failed' }
  aws cloudformation wait stack-create-complete --region us-east-1 --stack-name MarathonPhotoDev
}
# Remove the private parameter file using its verified literal path after the operation.
```

The retained bootstrap asset key makes this oversized template usable without
inline-body limits. This first deployment does not install the real worker asset;
later packaged-asset publication/activation requires the dependent task reviews.
Commands follow AWS [change-set creation](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/create-change-set.html)
and [execution](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/execute-change-set.html).

## Post-deployment checks (authorized read-only operator session)

Use an approved read-only verifier with `marathon-dev`; ordinary deployment
permissions intentionally do not grant all runtime inspection APIs. Obtain the
bucket names, queue URL, RDS identifier, topic/subscription ARNs and VPC ID privately
from stack outputs/resource metadata; do not query secret values or log events.

```powershell
aws cloudformation describe-stacks --profile marathon-dev --region us-east-1 --stack-name MarathonPhotoDev --query 'Stacks[0].StackStatus'
aws cloudformation describe-stacks --profile marathon-dev --region us-east-1 --stack-name CDKToolkit --query 'Stacks[0].EnableTerminationProtection'
aws ssm get-parameter --profile marathon-dev --region us-east-1 --name /cdk-bootstrap/hnb659fds/version --query Parameter.Value
aws lambda get-function-concurrency --profile marathon-dev --region us-east-1 --function-name marathon-photo-dev-worker --query ReservedConcurrentExecutions
aws lambda list-event-source-mappings --profile marathon-dev --region us-east-1 --function-name marathon-photo-dev-worker --query 'EventSourceMappings[].{State:State,BatchSize:BatchSize,Responses:FunctionResponseTypes}'
aws rds describe-db-instances --profile marathon-dev --region us-east-1 --db-instance-identifier $dbIdentifier --query 'DBInstances[0].{Status:DBInstanceStatus,Engine:EngineVersion,Public:PubliclyAccessible,Encrypted:StorageEncrypted,Protected:DeletionProtection,Backups:BackupRetentionPeriod}'
aws ec2 describe-security-groups --profile marathon-dev --region us-east-1 --filters "Name=vpc-id,Values=$vpcId" --query 'SecurityGroups[].{Ingress:IpPermissions,Egress:IpPermissionsEgress}'
aws s3api get-public-access-block --profile marathon-dev --region us-east-1 --bucket $originalsBucket
aws s3api get-bucket-encryption --profile marathon-dev --region us-east-1 --bucket $originalsBucket
aws s3api get-bucket-ownership-controls --profile marathon-dev --region us-east-1 --bucket $originalsBucket
aws s3api get-bucket-policy --profile marathon-dev --region us-east-1 --bucket $originalsBucket --query Policy --output text
# Repeat the four S3 checks for the previews bucket; verify HTTPS/TLS >=1.2 denies.
aws sqs get-queue-attributes --profile marathon-dev --region us-east-1 --queue-url $queueUrl --attribute-names SqsManagedSseEnabled Policy RedrivePolicy VisibilityTimeout MessageRetentionPeriod
# Repeat for the DLQ, including RedriveAllowPolicy.
aws sns get-subscription-attributes --profile marathon-dev --region us-east-1 --subscription-arn $subscriptionArn --query Attributes.PendingConfirmation
aws cloudwatch describe-alarms --profile marathon-dev --region us-east-1 --alarm-name-prefix marathon-photo-dev- --query 'MetricAlarms[].{State:StateValue,Actions:ActionsEnabled}'
```

Expected worker concurrency **0**, mapping disabled, RDS private/encrypted/protected,
only reviewed network ingress, confirmed operational subscription and all seven
CloudWatch alarms. Verify separately managed billing alerts through their approved
operator; there is no stack-created budget. Inspect all bootstrap/runtime role trust, attached/inline policies
and boundary ARNs against the reviewed templates using IAM read APIs. Confirm
delivery separately under outbound-message authorization; metadata alone proves
neither email delivery nor separate billing coverage. Complete private RDS TLS,
migration/LOGIN/RLS and restore checks through the existing runbook. Keep worker
disabled until those and the application integration reviews pass. Record only
sanitized evidence; no participant data, object keys, credentials or secret values.
