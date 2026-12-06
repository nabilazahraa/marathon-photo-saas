# Stage 3 next approval commands — 6 December 2026

**Subsequent owner decision:** both boundary change-set creation and the exact isolated restore are approved. Use the consolidated [approved execution entry point and scope](p3-stage3-approval-a-2026-12-06.md). The raw proposals below remain historical preparation evidence; do not run them in addition to the consolidated script. Boundary EXECUTE, SQL migration and processing activation remain separate gates.

See the [consolidated plan](p3-stage3-consolidated-plan-2026-12-06.md). These commands were **prepared, not executed**. Completed AWS readbacks and merged QA need not be repeated. The local candidate is not an approved release commit. No new branch merge/publication is authorized.

Review the two prepared manifests locally now:

```powershell
Set-Location E:\marathon\marathon_photo_fix
$aws = 'E:\marathon\aws.exe'
$py = 'E:\marathon\marathon_photo_fix\apps\api\.venv\Scripts\python.exe'
$source = '.storage\stage3-20261206\candidate-406fc78\source-manifest.json'
$boundary = '.storage\stage3-20261206\runtime-boundary-v2\boundary-manifest.json'
if ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -ne '4598168707302a2b83c8f6338c76a4dfcf5aa25443074213c43a7f66e678c413') { throw 'source_manifest_changed' }
if ((Get-FileHash -LiteralPath $boundary -Algorithm SHA256).Hash -ne 'dc7905a1b8fba4f053237dca6a407a5090c226c65251f6fc0325edbc5b7b52c8') { throw 'boundary_manifest_changed' }
Get-Content -LiteralPath $boundary
Get-Content -LiteralPath '.storage\stage3-20261206\preflight-20261206\summary.json'
```

Next request to nabilazahraa: approve the **boundary change-set creation** for that exact manifest, and separately the exact **restore target/snapshot** and its cost/custody/operator/verifier scope. Execution of the boundary change set needs another returned-ARN approval. Operator implementation/QA and final backend release remain separate gates; this sheet does not claim those are ready.

After boundary **creation** approval only, in the attended change window, verify the live template/default policy version still matches the saved binding and that no concurrent operation is running. Then use the current approved profile/principal; account/region selection alone grants no approval:

```powershell
$account = & $aws sts get-caller-identity --profile marathon-dev --query Account --output text --no-cli-pager
if ($LASTEXITCODE -ne 0 -or $account -ne '089296488629') { throw 'session_or_account_mismatch' }
# Record the dated approval reference and a private pre-submission intent before sending.
# Do not retry on a lost response; inspect the fixed name and preserve the attempt evidence.
& $aws cloudformation create-change-set `
  --stack-name 'arn:aws:cloudformation:us-east-1:089296488629:stack/MarathonPhotoDevSecurityFoundation/994c1860-e735-11f1-a5d6-0affe74ca1b1' `
  --change-set-name marathon-photo-stage3-runtime-boundary-20261206 `
  --change-set-type UPDATE `
  --template-body file://.storage/stage3-20261206/runtime-boundary-v2/foundation-runtime-boundary.template.json `
  --parameters file://.storage/stage3-20261206/runtime-boundary-v2/foundation-use-previous-parameters.json `
  --capabilities CAPABILITY_NAMED_IAM `
  --description 'P3-021 RuntimeBoundary VariantDeletes only; all other template content and parameters preserved' `
  --profile marathon-dev --region us-east-1 --output json --no-cli-pager
if ($LASTEXITCODE -ne 0) { throw 'boundary_creation_stopped_inspect_without_retry' }
& $aws cloudformation wait change-set-create-complete `
  --stack-name MarathonPhotoDevSecurityFoundation `
  --change-set-name marathon-photo-stage3-runtime-boundary-20261206 `
  --profile marathon-dev --region us-east-1
if ($LASTEXITCODE -ne 0) { throw 'boundary_creation_wait_failed_inspect' }
& $aws cloudformation describe-change-set `
  --stack-name MarathonPhotoDevSecurityFoundation `
  --change-set-name marathon-photo-stage3-runtime-boundary-20261206 `
  --profile marathon-dev --region us-east-1 --output json --no-cli-pager
if ($LASTEXITCODE -ne 0) { throw 'boundary_readback_failed' }
# STOP. Verify exact template binding and only RuntimeBoundary Modify, Replacement False.
# Return the exact ARN for separate owner execution approval; do not execute here.
```

The compact template is 51,200 bytes or less; no S3 publication is required for this creation. Fresh hash checks must cover the actual template and UsePreviousValue file using `files_sha256` in the approved boundary manifest, not just the manifest itself. If v2/template binding or any file differs, stop/reseal before approval rather than submit stale inputs. No direct `create-policy-version` command is proposed.

After separate restore approval, target-absence and finite permission verification, the **proposed** exact restore request is:

```powershell
# Precondition: recorded production_aws restore approval, named operator/verifier,
# current available encrypted snapshot, target absent and approved validation/custody plan.
# Preserve a private intent before the sole submission; inspect, never blindly retry.
& $aws rds restore-db-instance-from-db-snapshot `
  --db-instance-identifier marathonphotodev-restore-20261206 `
  --db-snapshot-identifier 'arn:aws:rds:us-east-1:089296488629:snapshot:rds:marathonphotodev-database-v1-2026-12-06-07-08' `
  --db-instance-class db.t4g.micro `
  --db-subnet-group-name marathonphotodev-subnets-v1 `
  --vpc-security-group-ids sg-06289334fd0b60523 `
  --db-parameter-group-name marathonphotodev-postgres17-v1 `
  --storage-type gp3 --no-multi-az --no-publicly-accessible --deletion-protection `
  --tags Key=project,Value=marathon-photo Key=env,Value=dev Key=purpose,Value=stage3-restore-drill `
  --profile marathon-dev --region us-east-1 `
  --query 'DBInstance.{Id:DBInstanceIdentifier,Status:DBInstanceStatus,Encrypted:StorageEncrypted,Public:PubliclyAccessible}' `
  --output json --no-cli-pager
if ($LASTEXITCODE -ne 0) { throw 'restore_stopped_inspect_without_retry' }
& $aws rds wait db-instance-available `
  --db-instance-identifier marathonphotodev-restore-20261206 `
  --profile marathon-dev --region us-east-1
if ($LASTEXITCODE -ne 0) { throw 'restore_wait_failed_inspect' }
& $aws rds describe-db-instances `
  --db-instance-identifier marathonphotodev-restore-20261206 `
  --query 'DBInstances[0].{Id:DBInstanceIdentifier,Status:DBInstanceStatus,Version:EngineVersion,Class:DBInstanceClass,Encrypted:StorageEncrypted,Key:KmsKeyId,Public:PubliclyAccessible,DeletionProtection:DeletionProtection,SubnetGroup:DBSubnetGroup.DBSubnetGroupName,SecurityGroups:VpcSecurityGroups,ParameterGroups:DBParameterGroups}' `
  --profile marathon-dev --region us-east-1 --output json --no-cli-pager
if ($LASTEXITCODE -ne 0) { throw 'restore_readback_failed' }
# STOP for exact private SQL verification/rehearsal through the reviewed operator.
# No source database update, endpoint switch, cleanup, protection removal or delete is authorized here.
```

Waiters are operator-local instructions, not commands run by the assistant in this preparation. If a waiter times out, inspect the exact resource and continue only under the status-specific approved recovery procedure. Snapshot retention is one day: do not run this request on a later day without fresh availability/expiry review and approval of the actual snapshot.

There is deliberately no migration/activation command with guessed code hashes, task revision, image digest or change-set ARN. Once the new operator is reviewed and artifacts exist, seal those exact values and produce one stop-on-error execution sheet for B then C. Preserve the source initializer's local/empty-database guards and the default disabled processing configuration.
