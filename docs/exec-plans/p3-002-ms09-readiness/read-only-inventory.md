# MS09 future read-only inventory procedure

**PROPOSED; NOT EXECUTED; no AWS authorization granted.** Use only after the applicable owner approves the early-inventory contract amendment and exact account/principal/read scope in [the decision sheet](readiness-package.md). Existing `marathon-dev`, `us-east-1`, partition `aws`. This is an independent inventory/security-operator session; many reads are deliberately absent from DeploymentBoundary. Do not expand the deployment role or switch identities silently after denial.

Use the approved AWS CLI version/hash and trusted workstation, verified TLS, no debug/endpoint override, no public transcript. Record CLI version, UTC start/end, authenticated principal, private approved account, every command/result/error and pagination completion in the approved private custody directory. Raw metadata may expose addresses, physical IDs, emails and asset keys; publish only sanitized digests/results. No GetSecretValue, log-event read, participant-object read, SQS receive, delivery, credentials output or write API is included. CLI credential acquisition/SSO login, if needed, requires its explicit authorization; no login is run here.

The snippets below form one procedure, run in order in the same approved PowerShell session. They are documentation, not an executable script in this package. Set placeholders from the private signed decision record, never from test fixtures. No command may be treated as an absence proof merely because it errors. The helper fails on any AWS error; a reviewer may classify documented resource-specific not-found results **after** independently proving complete inventory. Do not catch all errors and return empty arrays.

## Identity and evidence capture

```powershell
$ms09Account = '<owner-approved-12-digit-account>'
$ms09Principal = '<owner-approved-exact-caller-ARN>'
$ms09Private = '<approved-existing-private-evidence-directory>'
$ms09Role = "cdk-hnb659fds-cfn-exec-role-$ms09Account-us-east-1"
$ms09Assets = "cdk-hnb659fds-assets-$ms09Account-us-east-1"
$ms09Cli = @('--profile','marathon-dev','--region','us-east-1','--output','json','--no-cli-pager')
if ($ms09Account -notmatch '^\d{12}$' -or !(Test-Path -LiteralPath $ms09Private -PathType Container)) { throw 'Unbound private approval inputs' }
aws --version
function Read-MS09([string]$label, [string[]]$operation) {
    # Existing directory must already have approved ACLs/backup custody; no public logs.
    $target = Join-Path $ms09Private ($label + '.json')
    $errorTarget = Join-Path $ms09Private ($label + '.stderr')
    if ((Test-Path -LiteralPath $target) -or (Test-Path -LiteralPath $errorTarget)) { throw 'Do not overwrite historical evidence' }
    $result = & aws @operation @ms09Cli 2> $errorTarget
    if ($LASTEXITCODE -ne 0) { throw "Inventory read failed: $label; preserve private error, STOP/UNKNOWN" }
    $json = $result -join "`n"
    [IO.File]::WriteAllText($target, $json + "`n", [Text.UTF8Encoding]::new($false))
    return ($json | ConvertFrom-Json)
}
$identity = Read-MS09 'caller' @('sts','get-caller-identity')
if ($identity.Account -cne $ms09Account -or $identity.Arn -cne $ms09Principal -or $identity.Arn -notlike 'arn:aws:*') { throw 'Target/principal mismatch' }
```

STS identity is authentication evidence, not deployment approval. Profile names alone do not bind accounts. For assumed roles bind the exact approved session/issuer; do not substitute a root or unrelated session. No `aws configure list` or credential helper output is needed.

## CloudFormation: current ownership, security prerequisites and contracts

```powershell
$ms09Names = @('Network','Database','Storage','Messaging','Application','Processing','Monitoring') | ForEach-Object { 'MarathonPhotoDev' + $_ }
$stackInventory = Read-MS09 'all-stack-history' @('cloudformation','list-stacks')
$exports = Read-MS09 'all-exports' @('cloudformation','list-exports')
foreach ($export in $exports.Exports) {
    # Include external importers, not just the known seven. Private labels avoid raw export names.
    $i = [array]::IndexOf($exports.Exports, $export)
    Read-MS09 "export-importers-$i" @('cloudformation','list-imports','--export-name',$export.Name) | Out-Null
}
$liveStacks = @($stackInventory.StackSummaries | Where-Object { $_.StackStatus -ne 'DELETE_COMPLETE' })
foreach ($item in $liveStacks) {
    # All current stacks are needed to reconcile legacy/external owners and bypass writers.
    $i = [array]::IndexOf($liveStacks, $item)
    Read-MS09 "stack-$i" @('cloudformation','describe-stacks','--stack-name',$item.StackId) | Out-Null
    Read-MS09 "resources-$i" @('cloudformation','list-stack-resources','--stack-name',$item.StackId) | Out-Null
    Read-MS09 "template-$i" @('cloudformation','get-template','--stack-name',$item.StackId,'--template-stage','Original') | Out-Null
    Read-MS09 "events-$i" @('cloudformation','describe-stack-events','--stack-name',$item.StackId) | Out-Null
    Read-MS09 "cached-drift-$i" @('cloudformation','describe-stack-resource-drifts','--stack-name',$item.StackId) | Out-Null
}
Read-MS09 'bootstrap-version' @('ssm','get-parameter','--name','/cdk-bootstrap/hnb659fds/version','--no-with-decryption') | Out-Null
Read-MS09 'rds-provider' @('cloudformation','describe-type','--type','RESOURCE','--type-name','AWS::RDS::DBInstance') | Out-Null
Read-MS09 'rds-provider-versions' @('cloudformation','list-type-versions','--type','RESOURCE','--type-name','AWS::RDS::DBInstance') | Out-Null
```

CLI pagination stays enabled; no `--max-items`, `--no-paginate`, truncating pipe or first-page-only capture. For commands exposing a service NextToken/Marker rather than CLI aggregation, follow it until exhausted, bind exact request/target, and stop on repeated tokens, changed identities, deadline/bounds or inconsistent pages. If complete evidence cannot be captured under approved bounds, STOP. Read all32 v1 exports and every importer; reconcile all live physical resources, historical custody and detached service inventories below. Existence of DELETE_COMPLETE history does not clear a current name.

Explicitly identify `MarathonPhotoDevSecurityFoundation`, `CDKToolkit`, legacy `MarathonPhotoDev` and every seven-stack name in the inventory. Compare original templates and installed resources against approved security references (foundation canonical `45401afe75d7a9d341b8b53833336e9a6ebea70734f19a792b0de794787584ae`, bootstrap `ef4b3029ca680ad302f3b44d85994093351bf7a9ab3c9a2a99a9c85a6d8552e6`). Resolve account/region/private inputs before comparing effective policies; pseudo-parameter digests are insufficient.

`describe-stack-resource-drifts` returns only previously checked resources, excluding unsupported resources. It does **not** refresh drift ([official CLI](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/describe-stack-resource-drifts.html)). Treat cached age/coverage honestly. This procedure does not call DetectStackDrift/DetectStackResourceDrift; separately authorize such an observation-start operation if selected. Direct current service comparisons below must cover unsupported/not-checked properties; do not manufacture IN_SYNC.

DescribeType/version/schema cannot prove the missing RDS generator or deployed-handler equivalence. Reuse [pinned snapshot assessment](../p3-002-ms03-proposal/snapshot-lifecycle-assessment.md); do not repeat historical CloudTrail/IAM investigations. Current provider metadata only informs that remaining proof. If exact final/replacement/failed-create snapshot naming and action/resource authorization remain unproved, retain the G0/G3 blocker. No snapshot wildcard, lifecycle/protection change or assumption that explicit DB naming determines snapshot naming.

## Installed IAM, trust and bypass paths

```powershell
$auth = Read-MS09 'account-authorization-metadata' @('iam','get-account-authorization-details')
$ms09Roles = @($ms09Role, "cdk-hnb659fds-deploy-role-$ms09Account-us-east-1", "cdk-hnb659fds-file-publishing-role-$ms09Account-us-east-1", "cdk-hnb659fds-lookup-role-$ms09Account-us-east-1", "cdk-hnb659fds-image-publishing-role-$ms09Account-us-east-1", 'MarathonPhotoDev-DemoApi','MarathonPhotoDev-Upload','MarathonPhotoDev-Worker')
foreach ($roleName in $ms09Roles) {
    # Run only for an observed existing role; classify absence against complete IAM inventory.
    if ($auth.RoleDetailList.RoleName -contains $roleName) {
        $r = Read-MS09 "role-$roleName" @('iam','get-role','--role-name',$roleName)
        $attached = Read-MS09 "attached-$roleName" @('iam','list-attached-role-policies','--role-name',$roleName)
        $inline = Read-MS09 "inline-list-$roleName" @('iam','list-role-policies','--role-name',$roleName)
        foreach ($name in $inline.PolicyNames) {
            Read-MS09 "inline-$roleName-$name" @('iam','get-role-policy','--role-name',$roleName,'--policy-name',$name) | Out-Null
        }
        $arns = @($attached.AttachedPolicies.PolicyArn) + @($r.Role.PermissionsBoundary.PermissionsBoundaryArn)
        foreach ($arn in @($arns | Where-Object { $_ } | Sort-Object -Unique)) {
            $j = [array]::IndexOf($arns, $arn)
            $p = Read-MS09 "managed-$roleName-$j" @('iam','get-policy','--policy-arn',$arn)
            Read-MS09 "managed-version-$roleName-$j" @('iam','get-policy-version','--policy-arn',$arn,'--version-id',$p.Policy.DefaultVersionId) | Out-Null
        }
    }
}
Read-MS09 'account-iam-usage' @('iam','get-account-summary') | Out-Null
```

Decode policy documents correctly; compare complete current identity+boundary intersections, attached policy versions, trust, explicit denies, both PassRole restrictions and preserved WorkerMappingTagging/DashboardTagging/RootRecoveryPolicyReads. Recalculate resolved managed-policy character sizes/attachment counts (historical ExecutionBoundary5977/6144 leaves167; not current evidence). Include the actual caller's user/group/role/permissions-set/session policies and all principals that can mutate target stacks or service resources, not only the eight named roles.

Organization SCPs, permission-set provisioned policies, temporary-session restrictions, resource policies, active privileged sessions and break-glass control require an authorized organization/identity administrator's authenticated current evidence; IAM role reads alone cannot establish them. If applicable and separately authorized for the existing administrator, the read-only commands are `organizations list-parents --child-id <account-or-OU-id>`, `organizations list-policies-for-target --target-id <account-or-OU-or-root-id> --filter SERVICE_CONTROL_POLICY`, then `organizations describe-policy --policy-id <returned-policy-id>` at **each** inherited account/OU/root level. Permission-set administrators supply the exact assigned/provisioned policy and session restriction records. Denied/unavailable evidence leaves the fence/effective-authorization check UNKNOWN. No live IAM simulation or policy mutation is included.

## Service inventories: detached resources, collisions and current configuration

```powershell
foreach ($op in @('describe-vpcs','describe-subnets','describe-route-tables','describe-internet-gateways','describe-nat-gateways','describe-addresses','describe-security-groups','describe-security-group-rules','describe-vpc-endpoints','describe-network-interfaces','describe-availability-zones')) {
    Read-MS09 "ec2-$op" @('ec2',$op) | Out-Null
}
$buckets = Read-MS09 's3-owned-buckets' @('s3api','list-buckets')
Read-MS09 's3-account-public-access' @('s3control','get-public-access-block','--account-id',$ms09Account) | Out-Null
$candidateBuckets = @("marathonphotodev-originals-$ms09Account-us-east-1-v1", "marathonphotodev-previews-$ms09Account-us-east-1-v1", $ms09Assets)
# Also append every legacy/detached project bucket observed in complete account inventory/history.
foreach ($bucket in $candidateBuckets) {
    $j = [array]::IndexOf($candidateBuckets, $bucket)
    Read-MS09 "bucket-head-$j" @('s3api','head-bucket','--bucket',$bucket,'--expected-bucket-owner',$ms09Account) | Out-Null
    if ($buckets.Buckets.Name -contains $bucket) {
        foreach ($op in @('get-bucket-location','get-bucket-policy','get-bucket-encryption','get-public-access-block','get-bucket-ownership-controls','get-bucket-versioning','get-bucket-lifecycle-configuration','get-bucket-cors','get-bucket-notification-configuration','get-bucket-tagging')) {
            Read-MS09 "bucket-$j-$op" @('s3api',$op,'--bucket',$bucket,'--expected-bucket-owner',$ms09Account) | Out-Null
        }
    }
}
foreach ($op in @('describe-db-instances','describe-db-subnet-groups','describe-db-parameter-groups','describe-db-snapshots','describe-db-instance-automated-backups','describe-account-attributes','describe-pending-maintenance-actions')) {
    Read-MS09 "rds-$op" @('rds',$op) | Out-Null
}
Read-MS09 'rds-engine1711' @('rds','describe-db-engine-versions','--engine','postgres','--engine-version','17.11','--include-all') | Out-Null
Read-MS09 'rds-orderable1711' @('rds','describe-orderable-db-instance-options','--engine','postgres','--engine-version','17.11','--db-instance-class','db.t4g.micro','--vpc') | Out-Null
# If the observed project parameter group exists, use its exact observed name:
Read-MS09 'rds-project-parameters' @('rds','describe-db-parameters','--db-parameter-group-name','marathonphotodev-postgres17-v1') | Out-Null
$queues = Read-MS09 'queues' @('sqs','list-queues')
foreach ($url in $queues.QueueUrls) {
    $i = [array]::IndexOf($queues.QueueUrls, $url)
    Read-MS09 "queue-$i-attributes" @('sqs','get-queue-attributes','--queue-url',$url,'--attribute-names','All') | Out-Null
    Read-MS09 "queue-$i-tags" @('sqs','list-queue-tags','--queue-url',$url) | Out-Null
}
$topics = Read-MS09 'topics' @('sns','list-topics')
Read-MS09 'subscriptions' @('sns','list-subscriptions') | Out-Null
foreach ($topic in $topics.Topics) {
    $i = [array]::IndexOf($topics.Topics, $topic)
    Read-MS09 "topic-$i" @('sns','get-topic-attributes','--topic-arn',$topic.TopicArn) | Out-Null
    Read-MS09 "topic-$i-subs" @('sns','list-subscriptions-by-topic','--topic-arn',$topic.TopicArn) | Out-Null
    Read-MS09 "topic-$i-tags" @('sns','list-tags-for-resource','--resource-arn',$topic.TopicArn) | Out-Null
}
$secrets = Read-MS09 'secret-metadata-list' @('secretsmanager','list-secrets','--include-planned-deletion')
foreach ($secret in @($secrets.SecretList | Where-Object { $_.Name -like 'marathon-photo/dev/*' })) {
    $i = [array]::IndexOf($secrets.SecretList, $secret)
    Read-MS09 "secret-$i-metadata" @('secretsmanager','describe-secret','--secret-id',$secret.ARN) | Out-Null
    Read-MS09 "secret-$i-policy" @('secretsmanager','get-resource-policy','--secret-id',$secret.ARN) | Out-Null
}
Read-MS09 'alarms' @('cloudwatch','describe-alarms') | Out-Null
$dashboards = Read-MS09 'dashboards' @('cloudwatch','list-dashboards','--dashboard-name-prefix','MarathonPhotoDev')
if ($dashboards.DashboardEntries.DashboardName -contains 'MarathonPhotoDev') { Read-MS09 'dashboard' @('cloudwatch','get-dashboard','--dashboard-name','MarathonPhotoDev') | Out-Null }
Read-MS09 'log-group-metadata' @('logs','describe-log-groups','--log-group-name-prefix','MarathonPhotoDev') | Out-Null
$functions = Read-MS09 'function-metadata' @('lambda','list-functions')
foreach ($name in @('marathon-photo-dev-worker','marathon-photo-dev-upload-cleanup')) {
    if ($functions.Functions.FunctionName -contains $name) {
        Read-MS09 "function-$name" @('lambda','get-function-configuration','--function-name',$name) | Out-Null
        Read-MS09 "concurrency-$name" @('lambda','get-function-concurrency','--function-name',$name) | Out-Null
        # Worker may legitimately have no resource policy; classify a typed not-found explicitly.
        Read-MS09 "function-policy-$name" @('lambda','get-policy','--function-name',$name) | Out-Null
    }
}
Read-MS09 'all-mappings' @('lambda','list-event-source-mappings') | Out-Null
$rules = Read-MS09 'default-bus-rules' @('events','list-rules','--event-bus-name','default')
foreach ($name in @('marathon-photo-dev-upload-cleanup','marathon-photo-dev-external-access')) {
    if ($rules.Rules.Name -contains $name) {
        Read-MS09 "rule-$name" @('events','describe-rule','--name',$name,'--event-bus-name','default') | Out-Null
        Read-MS09 "targets-$name" @('events','list-targets-by-rule','--rule',$name,'--event-bus-name','default') | Out-Null
    }
}
```

These are inventory reads, not a blind batch deployment prerequisite. Classify absent optional configuration (e.g. no CORS), missing resource, denial and endpoint error separately; do not keep executing after the helper stops until a verifier records the exact disposition. A global [HeadBucket failure](https://docs.aws.amazon.com/cli/latest/reference/s3api/head-bucket.html) cannot distinguish all absence/access cases. Require complete owned-bucket inventory, global-name observation/ownership evidence and an explicit independently reviewed absence determination; unresolved foreign/global collision means STOP. Do not create a bucket as a name probe.

Reconcile every physical-name field in the accepted seven templates, including retained secrets with generated suffixes, DB/subnet/parameter groups, primary/DLQ, topic/subscriptions, seven alarms/dashboard/log groups/functions/rule, three runtime roles and policy attachments. Match all 75 logical IDs to current owning full StackId or a separately identified detached owner. Inventory other project resources found in history rather than assuming only the new v1 names exist. Additional read-only getters use **observed exact IDs**: `lambda get-event-source-mapping --uuid <uuid>`; `sns get-subscription-attributes --subscription-arn <confirmed-ARN>` (PendingConfirmation is not an ARN); `events list-tags-for-resource --resource-arn <rule-ARN>`; `cloudwatch list-tags-for-resource --resource-arn <alarm-or-dashboard-ARN>`; `rds list-tags-for-resource --resource-name <DB/snapshot-ARN>`; `rds describe-db-snapshot-attributes --db-snapshot-identifier <observed-ID>`. No polling or resource-list API authorizes receive/invoke/publish/confirm operations.

RDS acceptance needs current engine availability, class+gp3+20GiB eligibility, two approved AZs, subnet/IP headroom, encryption/key eligibility, actual parameter settings/deletion protection and quota headroom. No version substitution if17.11 is unavailable. Automated-backup inventory deliberately omits a current DB-name filter so it covers retained backups of deleted instances ([AWS CLI](https://docs.aws.amazon.com/cli/latest/reference/rds/describe-db-instance-automated-backups.html)). Record owner/source DbiResourceId/generation/encryption/restore window/retention and cost. No restore/deletion is included. If KMS keys are customer-managed, separately authorized `kms describe-key`, `kms get-key-policy --policy-name default`, and `kms list-grants` on each **observed** key establish custody/eligibility without decrypting data.

## Quotas, immutable assets, cost and existing monitoring

```powershell
foreach ($service in @('vpc','ec2','rds','lambda','iam','s3','sqs','sns','cloudformation','monitoring','logs','events')) {
    Read-MS09 "quotas-$service" @('service-quotas','list-service-quotas','--service-code',$service) | Out-Null
}
Read-MS09 'lambda-capacity' @('lambda','get-account-settings') | Out-Null
Read-MS09 'cloudformation-limits' @('cloudformation','describe-account-limits') | Out-Null
# Private signed asset manifest selects exact bootstrap key/version/expected content hash.
$ms09AssetKey = '<approved-bootstrap-asset-key>'
$ms09AssetVersion = '<approved-immutable-version-id>'
Read-MS09 'asset-head' @('s3api','head-object','--bucket',$ms09Assets,'--key',$ms09AssetKey,'--version-id',$ms09AssetVersion,'--expected-bucket-owner',$ms09Account,'--checksum-mode','ENABLED') | Out-Null
# If exact bytes are not already independently authenticated, separately include this asset-only read in approval:
# aws s3api get-object --bucket $ms09Assets --key $ms09AssetKey --version-id $ms09AssetVersion --expected-bucket-owner $ms09Account --checksum-mode ENABLED @ms09Cli <approved-private-nonexisting-asset-file>
# Repeat for every released template/worker asset. No participant bucket/object read.
Read-MS09 'budgets' @('budgets','describe-budgets','--account-id',$ms09Account) | Out-Null
$analyzers = Read-MS09 'analyzers' @('accessanalyzer','list-analyzers')
# Exact live analyzer ARN comes from inventory; findings remain private.
foreach ($analyzer in $analyzers.analyzers) {
    $i = [array]::IndexOf($analyzers.analyzers, $analyzer)
    Read-MS09 "analyzer-$i" @('accessanalyzer','get-analyzer','--analyzer-name',$analyzer.name) | Out-Null
    Read-MS09 "findings-$i" @('accessanalyzer','list-findings','--analyzer-arn',$analyzer.arn) | Out-Null
}
# Exact approved billing interval, yyyy-MM-dd; End is exclusive. CE endpoint is us-east-1.
$ms09CostStart = '<approved-cost-period-start>'
$ms09CostEnd = '<approved-cost-period-end-exclusive>'
Read-MS09 'actual-cost-by-service' @('ce','get-cost-and-usage','--time-period',"Start=$ms09CostStart,End=$ms09CostEnd",'--granularity','DAILY','--metrics','UnblendedCost','--group-by','Type=DIMENSION,Key=SERVICE') | Out-Null
```

Use actual quota usage, not limits alone: VPC/IGW/NAT-per-AZ/EIP/SG/subnet/ENI, RDS instances/storage/subnets/snapshots, Lambda total/reserved/unreserved/VPC capacity, IAM policies per role/versions/character counts and CloudFormation resources/exports. Some service quotas are not exposed by Service Quotas; unavailable service-code/query is not unlimited capacity. Consult its native account-limits response/official limit and authorized administrator evidence instead of adding permissions or requesting increases implicitly. Account throttling and region/AZ resource eligibility remain live observations.

For each observed budget, run `budgets describe-notifications-for-budget --account-id <approved-account> --budget-name <observed-name>`, then `budgets describe-subscribers-for-notification --account-id <approved-account> --budget-name <observed-name> --notification <exact-observed-notification-JSON>`. Keep subscriber destinations private. CloudWatch alarm, SNS subscription/policy, analyzer and security rule reads above establish configuration, **not delivered notifications**. Obtain existing independent delivery receipts from the destination owner; do not send a test here. Verify foundation/security coverage distinct from application monitoring and assign attended checks before G3. If missing, stop before billable creation and request the exact smallest approved coverage change.

Cost Explorer can itself charge for API requests; its exact read must be approved with its cost before execution, or use a separately supplied current billing export. Inventory reads may incur normal request charges; read-only does not mean free. No cost forecast, budget creation or billing/security mutation is implied. Obtain a saved current official us-east-1 quote for PostgreSQL db.t4g.micro/gp3, NAT/IP, secrets, alarms/dashboard, snapshot/backup/storage/requests, security and selected custody service; include legacy/retained resources, one-off publication/inventory and partial-deployment spend. Do not mistake credits/free-tier eligibility or historical budget discussion for a cap.

Before ending, independently reconcile complete current observations with the approved seven template resource/name register and historical custody. Sign private completeness/absence/collision/effective-policy/quota/asset/cost evidence with freshness limits; produce sanitized public digests only. Any unproved snapshot contract, migration/collision, provider eligibility, fence, alert coverage or quota stops advancement. This observation session grants no authority to fix what it discovers.
