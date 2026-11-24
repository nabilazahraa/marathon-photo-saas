# P3-002 operational recovery and resource custody proposal

24 November 2026. **Commands below are documentation only; none was executed.** All current-state claims come from the preserved [independent live review](p3-002-independent-live-aws-security-qa-2026-11-24.md), not fresh AWS validation. The review found no active application stack, one retained automated RDS backup from attempt four, no manual application snapshot, and three orphan application SNS subscriptions (two pending, one confirmed). CDKToolkit and MarathonPhotoDevSecurityFoundation remain custody assets, including the separate confirmed foundation subscription.

This plan does not authorize cleanup, a foundation update, deployment, a message or a Support case. Before future execution, nabilazahraa must approve the exact operation/targets, data retention/deletion disposition and applicable production_aws decision under [AGENTS.md](../../AGENTS.md). Use a separately authorized operator; application execution permissions are not a general cleanup role. Do not run the excluded cleanup script or broad prefix-based deletion.

## Custody decisions before execution

Record the private evidence's exact attempt-4 backup ARN, immutable DbiResourceId, source DB identifier, account, region, historical stack ARN/logical resource, retention period and restore-window expiry. Correlate immutable IDs to the historical application stack: a project-like name/tag alone is insufficient. Revalidate immediately before any mutation; zero, multiple, mismatching or inaccessible results stop the operation. AccessDenied is not proof of absence. Keep private physical identifiers, subscription endpoints, credentials, DB endpoints and message bodies outside publication.

For the backup, choose retain until a recorded expiry, preserve longer using an independently approved supported backup/snapshot procedure before expiry, or delete the exact backup. State RPO, recovery need, cost, responsible custodian and deadline. Retained automated backups expire according to their retention/restore window and differ from durable manual final snapshots. **Prior manual snapshot-deletion approval does not cover this newly found automated backup.** No backup contents were inspected here. Do not infer absence of sensitive data from the failed deployment.

For future failed deployments, record how to retain/recover data, whether a final snapshot is required, approved unique snapshot identifier and retention/deletion date, pending DB modifications and acceptable availability impact. Preserve source `DeletionProtection=true`, Snapshot deletion/replacement policies, encryption/private settings and PostgreSQL 17.11. A future operational exception to deletion protection must name one exact failed application DB and cannot modify source defaults.

## Read-only verification commands for a future authorized operator

The PowerShell placeholders deliberately fail closed. Replace them only from owner-approved private custody records. Every AWS invocation must check `$LASTEXITCODE`; stop on failure/mismatch. The following commands read service metadata; never add `--debug`, export credentials or print secret values. No command in this section mutates resources.

```powershell
$CustodyAccount = '<OWNER_APPROVED_12_DIGIT_ACCOUNT>'
$CustodyProfile = 'marathon-dev'
$CustodyRegion = 'us-east-1'
$ReviewedStackArn = '<EXACT_FAILED_APPLICATION_STACK_ARN>'
$ReviewedDbId = '<EXACT_ATTEMPT_4_SOURCE_DB_IDENTIFIER>'
$ReviewedDbiResourceId = '<EXACT_ATTEMPT_4_DBI_RESOURCE_ID>'
$ReviewedBackupArn = '<EXACT_RETAINED_AUTOMATED_BACKUP_ARN>'
$ReviewedTopicArn = '<ONE_EXACT_DELETED_APPLICATION_TOPIC_ARN>'
$ReviewedSubscriptionArn = '<ONE_EXACT_CONFIRMED_ORPHAN_SUBSCRIPTION_ARN>'
$FoundationTopicArn = '<EXACT_PRESERVED_FOUNDATION_TOPIC_ARN>'
if ($CustodyAccount -notmatch '^\d{12}$') { throw 'Owner account record required' }
$ActualAccount = aws sts get-caller-identity --profile $CustodyProfile --region $CustodyRegion --query Account --output text --no-cli-pager
if ($LASTEXITCODE -ne 0 -or $ActualAccount -ne $CustodyAccount) { throw 'Account validation failed' }
if ($ReviewedBackupArn -notmatch ('^arn:aws:rds:us-east-1:' + $CustodyAccount + ':auto-backup:[A-Za-z0-9-]+$')) { throw 'Exact backup ARN required' }
if ($ReviewedStackArn -notmatch ('^arn:aws:cloudformation:us-east-1:' + $CustodyAccount + ':stack/MarathonPhotoDev/[^/]+$')) { throw 'Exact application stack ARN required' }
if ($ReviewedDbId.Contains('<') -or $ReviewedDbiResourceId.Contains('<')) { throw 'Exact source DB records required' }
```

Verify preserved stacks, then historical application ownership/status. A DELETE_COMPLETE historical record is evidence, not a rollback/delete target. The current review found no active application stack, so all later failed-stack recovery commands are conditional on a new failure.

```powershell
aws cloudformation describe-stacks --stack-name CDKToolkit --profile $CustodyProfile --region $CustodyRegion --query 'Stacks[].{Name:StackName,Status:StackStatus,Id:StackId}' --output json --no-cli-pager
aws cloudformation describe-stacks --stack-name MarathonPhotoDevSecurityFoundation --profile $CustodyProfile --region $CustodyRegion --query 'Stacks[].{Name:StackName,Status:StackStatus,Id:StackId}' --output json --no-cli-pager
aws cloudformation describe-stacks --stack-name $ReviewedStackArn --profile $CustodyProfile --region $CustodyRegion --query 'Stacks[].{Name:StackName,Status:StackStatus,Id:StackId}' --output json --no-cli-pager
aws cloudformation list-stack-resources --stack-name $ReviewedStackArn --profile $CustodyProfile --region $CustodyRegion --output json --no-cli-pager
aws cloudformation describe-stack-events --stack-name $ReviewedStackArn --profile $CustodyProfile --region $CustodyRegion --query 'StackEvents[].{Time:Timestamp,LogicalId:LogicalResourceId,Type:ResourceType,Status:ResourceStatus,PhysicalId:PhysicalResourceId}' --output json --no-cli-pager
```

For a later failure, privately inspect exact status reasons/template before selecting a recovery operation; redact sensitive details from any report. Do not use Outputs or raw templates as public artifacts.

Use the retained-backup inventory and exact ARN lookup. The source DB may be deleted, so use its immutable ID/backup ARN rather than assuming a live DB instance exists. Confirm `Status=retained`, exact DB identifier, DbiResourceId, engine 17.11 and restore window match the approved record.

```powershell
aws rds describe-db-instance-automated-backups --filters Name=status,Values=retained --profile $CustodyProfile --region $CustodyRegion --query 'DBInstanceAutomatedBackups[].{BackupArn:DBInstanceAutomatedBackupsArn,ResourceId:DbiResourceId,DbId:DBInstanceIdentifier,Engine:Engine,Version:EngineVersion,Status:Status,Retention:BackupRetentionPeriod,RestoreWindow:RestoreWindow}' --output json --no-cli-pager
aws rds describe-db-instance-automated-backups --db-instance-automated-backups-arn $ReviewedBackupArn --profile $CustodyProfile --region $CustodyRegion --query 'DBInstanceAutomatedBackups[].{BackupArn:DBInstanceAutomatedBackupsArn,ResourceId:DbiResourceId,DbId:DBInstanceIdentifier,Status:Status,Retention:BackupRetentionPeriod,RestoreWindow:RestoreWindow}' --output json --no-cli-pager
aws rds describe-db-snapshots --snapshot-type manual --profile $CustodyProfile --region $CustodyRegion --query 'DBSnapshots[].{SnapshotArn:DBSnapshotArn,SnapshotId:DBSnapshotIdentifier,DbId:DBInstanceIdentifier,Status:Status,Created:SnapshotCreateTime,Encrypted:Encrypted}' --output json --no-cli-pager
```

Filter snapshots privately by exact approved source DB/stack evidence; unrelated account snapshots are preserved. If a future live failed DB exists, read deletion protection and pending modifications without emitting connection credentials/endpoints:

```powershell
aws rds describe-db-instances --db-instance-identifier $ReviewedDbId --profile $CustodyProfile --region $CustodyRegion --query 'DBInstances[].{Arn:DBInstanceArn,ResourceId:DbiResourceId,Id:DBInstanceIdentifier,Status:DBInstanceStatus,Protected:DeletionProtection,Pending:PendingModifiedValues,Retention:BackupRetentionPeriod,Encrypted:StorageEncrypted,Public:PubliclyAccessible,Version:EngineVersion}' --output json --no-cli-pager
```

Inventory subscriptions without exposing endpoints. Validate the full confirmed subscription ARN belongs to the exact deleted application topic/account/region and differs from every foundation subscription. Repeat checks for each of the three separately recorded orphan topics; never select targets automatically by prefix. A PendingConfirmation literal is not an unsubscribe ARN. For topic lookups require an actual NotFound result; an authorization failure cannot establish deletion.

```powershell
aws sns list-topics --profile $CustodyProfile --region $CustodyRegion --query 'Topics[].TopicArn' --output json --no-cli-pager
aws sns list-subscriptions --profile $CustodyProfile --region $CustodyRegion --query 'Subscriptions[].{Arn:SubscriptionArn,Topic:TopicArn,Protocol:Protocol,Owner:Owner}' --output json --no-cli-pager
aws sns get-topic-attributes --topic-arn $ReviewedTopicArn --profile $CustodyProfile --region $CustodyRegion --query 'Attributes.{Arn:TopicArn,Owner:Owner,Confirmed:SubscriptionsConfirmed,Pending:SubscriptionsPending}' --output json --no-cli-pager
aws sns get-subscription-attributes --subscription-arn $ReviewedSubscriptionArn --profile $CustodyProfile --region $CustodyRegion --query 'Attributes.{TopicArn:TopicArn,PendingConfirmation:PendingConfirmation}' --output json --no-cli-pager
aws sns get-topic-attributes --topic-arn $FoundationTopicArn --profile $CustodyProfile --region $CustodyRegion --query 'Attributes.{Arn:TopicArn,Owner:Owner,Confirmed:SubscriptionsConfirmed,Pending:SubscriptionsPending}' --output json --no-cli-pager
```

GetSubscriptionAttributes is only for the one confirmed full ARN. Do not pass PendingConfirmation, request confirmation, recreate deleted topics or send messages to remove residuals. AWS guidance describes automatic removal of pending/deleted subscriptions after the documented interval; if they persist, use a separately authorized Support workflow. Do not promise immediate removal or contact Support under this authorization. [AWS SNS guidance](https://repost.aws/knowledge-center/sns-cannot-delete-topic-subscription).

## Proposed targeted mutations: require new explicit approvals, do not execute

These are separate operation recipes, not a batch script. Immediately precede each with fresh account/region/ownership verification and a recorded exact-target owner decision. Preserve every other resource. Use the response/status to verify completion, and record a sanitized audit trail. No name-prefix loops, force-delete, skipped resources or generic catch-and-continue behavior.

**Existing retained automated backup:** only after a new retention_deletion decision explicitly names this ARN, source immutable DbiResourceId, loss of its point-in-time restore capability and retention choice. Recompare the lookup object to those exact values, not merely the regex.

```powershell
aws rds delete-db-instance-automated-backup --db-instance-automated-backups-arn $ReviewedBackupArn --profile $CustodyProfile --region $CustodyRegion --query 'DBInstanceAutomatedBackup.{Arn:DBInstanceAutomatedBackupsArn,Status:Status,ResourceId:DbiResourceId}' --output json --no-cli-pager
```

Follow with the exact read-only backup lookup; require confirmed absence after completion. A previous snapshot-deletion approval is unusable for this command. [AWS command contract](https://docs.aws.amazon.com/cli/latest/reference/rds/delete-db-instance-automated-backup.html).

**Confirmed orphan subscription:** only with its full exact ARN, verified deleted application topic, owner authority and explicit decision covering potential cancellation-message effects. SNS may send a final cancellation message in the documented non-owner/unauthenticated case; this is not guaranteed to be an outbound-message-free operation. Preserve the foundation subscription. [SNS Unsubscribe](https://docs.aws.amazon.com/sns/latest/api/API_Unsubscribe.html).

```powershell
aws sns unsubscribe --subscription-arn $ReviewedSubscriptionArn --profile $CustodyProfile --region $CustodyRegion --no-cli-pager
```

Re-list metadata and verify only this intended orphan disappears; pending entries use the wait/verify/authorized-Support route above.

**Future live failed application DB only:** inspect pending modifications and determine whether failure is deletion protection rather than IAM. After exact DB owner approval, disabling protection is an immediate operational exception. Omit `--apply-immediately` to avoid requesting application of unrelated queued changes; the protection change itself is immediate under RDS's contract. Re-read protection and pending state before stack recovery. [RDS settings](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ModifyInstance.Settings.html).

```powershell
aws rds modify-db-instance --db-instance-identifier $ReviewedDbId --no-deletion-protection --profile $CustodyProfile --region $CustodyRegion --query 'DBInstance.{Arn:DBInstanceArn,Protected:DeletionProtection,Pending:PendingModifiedValues}' --output json --no-cli-pager
```

Then select **one** CloudFormation operation appropriate to the newly verified state, with approved snapshot/backup custody and reviewed execution permissions. No active application stack exists in the cited evidence; do not run these on its DELETE_COMPLETE records.

```powershell
# Only CREATE_FAILED or UPDATE_FAILED, after an explicitly approved rollback choice:
aws cloudformation rollback-stack --stack-name $ReviewedStackArn --profile $CustodyProfile --region $CustodyRegion --no-cli-pager
# Only UPDATE_ROLLBACK_FAILED, approved continuation without skipping resources:
aws cloudformation continue-update-rollback --stack-name $ReviewedStackArn --profile $CustodyProfile --region $CustodyRegion --no-cli-pager
# Only a verified failed application stack selected for approved deletion/retry,
# such as ROLLBACK_FAILED or DELETE_FAILED; never the preserved stacks:
aws cloudformation delete-stack --stack-name $ReviewedStackArn --profile $CustodyProfile --region $CustodyRegion --no-cli-pager
```

Keep monitoring stack events and exact DB/snapshot/backup metadata to terminal state; stop on a new denial or custody mismatch. Prefer CloudFormation custody over direct resource deletion. Do not add `--resources-to-skip`, `--retain-resources` or force deletion without a separately reviewed disposition of the resulting orphans/drift. [RollbackStack](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/rollback-stack.html), [ContinueUpdateRollback](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/continue-update-rollback.html), [DeleteStack](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/delete-stack.html).

If a final snapshot is required, confirm the template Snapshot policy and the actual newly created snapshot's exact ARN/status after recovery, and record its retention/cost custodian. Never select `skip-final-snapshot` by default. This plan proposes no direct DeleteDBInstance command because the current DB is already gone and the future model is CloudFormation-owned. Any exceptional direct deletion needs a separate reviewed plan with explicit final-snapshot and automated-backup retention flags. A future manual snapshot deletion requires another exact-target data-deletion approval:

```powershell
$ReviewedSnapshotId = '<EXACT_OWNER_APPROVED_MANUAL_SNAPSHOT_IDENTIFIER>'
if ($ReviewedSnapshotId.Contains('<')) { throw 'Snapshot-specific approval required' }
aws rds describe-db-snapshots --db-snapshot-identifier $ReviewedSnapshotId --profile $CustodyProfile --region $CustodyRegion --query 'DBSnapshots[].{Arn:DBSnapshotArn,Id:DBSnapshotIdentifier,DbId:DBInstanceIdentifier,Status:Status,Created:SnapshotCreateTime,Encrypted:Encrypted}' --output json --no-cli-pager
# Stop on a failed read or any mismatch with the approved ARN/source DB/status.
aws rds delete-db-snapshot --db-snapshot-identifier $ReviewedSnapshotId --profile $CustodyProfile --region $CustodyRegion --query 'DBSnapshot.{Arn:DBSnapshotArn,Id:DBSnapshotIdentifier,Status:Status}' --output json --no-cli-pager
```

## Preserved infrastructure, costs and notification custody

CDKToolkit (eight resources, bootstrap version 34 in historical readback) and MarathonPhotoDevSecurityFoundation (13 resources) must remain. Preserve their asset bucket, access blocks/encryption/ownership, roles/trust, boundaries, analyzer, external-access rule, security topic and confirmed foundation subscription. Do not use application deletion as permission to mutate foundation policies. Any future approved R1/tagging installation is a separately reviewed foundation change with exact default-version readback; do not bootstrap or deploy as cleanup.

Assign a cost custodian and next-check date now, including the retained backup and any manual snapshot until verified expiry/deletion, and recurring preserved infrastructure costs. Use a separately authorized billing reader for account-specific billing/budget evidence; no budget creation/update is authorized. After an eventual approved deployment, verify the seven exact application alarms and their action destination separately from foundation monitoring. Subscription confirmation is not delivered-alert evidence. Record expected recipient, received confirmation/test receipt and timestamp only after explicit authorization for outbound confirmation/test messages. Do not publish test messages or real participant information in this session. No worker activation or reservation increase is part of recovery; both workers, mapping and cleanup stay disabled.

Completion requires the owner custody decisions, exact-target execution approval, fresh verification, terminal-state readback, preserved-stack verification, residual SNS disposition, cost follow-up and authorized notification-delivery evidence. Until then, report the retained backup/orphans and deployment blockers honestly.
