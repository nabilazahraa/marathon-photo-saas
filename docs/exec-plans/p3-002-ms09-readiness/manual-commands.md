# MS09 exact manual command sequence

Reference commands only. **Do not run until the manual contract is released and the applicable owner approves the exact operation.** Follow [manual-deployment.md](manual-deployment.md); these blocks are not an executable batch. Commands use only the sealed default inline-code templates. No CDK deploy/bootstrap, external worker asset, application UPDATE or cleanup command is provided.

## Local sealing and private inputs

From the exact released checkout, build/synthesize without AWS credentials or lookups, using the locked dependencies and no workerAsset context. Reuse that reviewed assembly; do not substitute a new synthesis after approval. Compact JSON changes formatting only. Every compact template must be <=51,200 UTF-8 bytes. Canonical hashes must equal the reviewed verification evidence; foundation remains45401afe75d7a9d341b8b53833336e9a6ebea70734f19a792b0de794787584ae. Any mismatch stops before a cloud call.

```powershell
# Local preparation only; no AWS command in this block.
npm.cmd run build
npm.cmd run synth
npm.cmd run bootstrap:plan
```

The verifier seals each cdk.out/MarathonPhotoDev*.template.json and .tools/bootstrap-plan/foundation.json as compact UTF-8 JSON in the existing protected `$Release` directory. Keep the assembly, canonical/raw SHA-256, byte size and exact Git head in two approved private copies. Require all seven restored-historical-rule hashes to match MS05 and both security-template hashes unchanged. Do not upload template assets: compact template bodies and inline function code need none.

Populate these variables from the **approved private operation record**, never a fixture. `$SecurityProfile` is the separately approved existing security operator; `$DeployProfile` uses the existing deployment role route. Inventory approval of marathon-dev does not grant either mutation role. A distinct verifier uses its explicitly approved read route. No credential acquisition, profile switch fallback or trust change is implied.

```powershell
$Cli = (Get-Command aws).Source  # Verify approved binary SHA-256 first.
$Private = '<existing owner-approved protected evidence directory>'
$Release = Join-Path $Private 'sealed-release'
$Approval = Get-Content -LiteralPath (Join-Path $Private 'approved-operation.json') -Raw | ConvertFrom-Json
$Account = $Approval.expected_account
$SecurityProfile = $Approval.security_profile
$DeployProfile = $Approval.deployment_profile
$ExecutionRole = "arn:aws:iam::${Account}:role/cdk-hnb659fds-cfn-exec-role-${Account}-us-east-1"
$Base = @('--region','us-east-1','--output','json','--no-cli-pager','--no-cli-auto-prompt')
$env:AWS_MAX_ATTEMPTS = '1'
$env:AWS_RETRY_MODE = 'standard'
$env:AWS_CLI_AUTO_PROMPT = 'off'
$env:AWS_PAGER = ''
```

Before each operation privately compare a fresh STS account AND exact principal with its approved record, expiry, change freeze, current stack association and sealed inputs. Do not print identity. Create separate nonempty unique change-set names, create client tokens and execute request tokens in the private intent **before** the attempt; bind them to that one operation. Do not regenerate a token on uncertainty.

Each sealed `<Stack>.parameters.json` contains ApprovedDevAccount=`$Account`; retain the reviewed BootstrapVersion default. Storage uses UploadOrigin empty unless an exact separate origin is approved. Monitoring additionally requires private ApprovedAlertEmail and AlertDestinationApproval. All other inputs must be exactly reviewed template defaults; reject unreviewed keys. Seal `tags.json` as `[{"Key":"env","Value":"dev"},{"Key":"project","Value":"marathon-photo"},{"Key":"task","Value":"P3-002"}]`. No secret value is an input.

## Install exactly the four accepted IAM corrections

Use the **observed full** existing SecurityFoundation StackId, fresh inventory and security-operator approval. The captured stack had no associated service RoleARN: recheck and STOP if that changed. Do not use the restricted application execution role or silently rebind a security service role. Seal `foundation-parameters.json` as `[{"ParameterKey":"ApprovedDevAccount","UsePreviousValue":true},{"ParameterKey":"SecurityAlertEmail","UsePreviousValue":true}]`.

```powershell
# $FoundationStackId, $FoundationChangeSetName and tokens come from the approved intent.
& $Cli cloudformation create-change-set --profile $SecurityProfile @Base --stack-name $FoundationStackId --change-set-name $FoundationChangeSetName --change-set-type UPDATE --template-body "file://$Release/foundation.compact.json" --parameters "file://$Release/foundation-parameters.json" --capabilities CAPABILITY_NAMED_IAM --no-include-nested-stacks --no-import-existing-resources --client-token $FoundationCreateToken > "$Private/foundation-create.json"
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain security CREATE; no retry' }
$FoundationIds = Get-Content -LiteralPath "$Private/foundation-create.json" -Raw | ConvertFrom-Json
& $Cli cloudformation describe-change-set --profile $SecurityProfile @Base --stack-name $FoundationIds.StackId --change-set-name $FoundationIds.Id > "$Private/foundation-plan.json"
```

Read/poll all DescribeChangeSet pages under the approved deadline. Require CREATE_COMPLETE/AVAILABLE and exactly four Modify entries: DeploymentBoundary, ExecutionBoundary, ExecutionPermissions2, ExecutionPermissions3; Replacement must be False, no dynamic/unknown replacement. No other resource/parameter/trust/subscription change. Obtain distinct verifier sign-off and **owner approval of these returned full IDs**, then:

```powershell
& $Cli cloudformation execute-change-set --profile $SecurityProfile @Base --stack-name $FoundationIds.StackId --change-set-name $FoundationIds.Id --no-retain-except-on-create --client-request-token $FoundationExecuteToken
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain security EXECUTE; no retry' }
```

Observe UPDATE_COMPLETE; read back the four default policy versions/documents and compare exact accepted resolved documents; compare the other four policies, all role attachments/boundaries/trust/denies and both PassRole restrictions unchanged. Before-images and nondefault versions remain private evidence. Owner authorization must cover normal CloudFormation policy-version management for these four resources, including any obsolete nondefault version rotation needed by IAM's version limit; no ad-hoc DeletePolicyVersion command or default-policy deletion is authorized. No bootstrap operation is needed.

## Seven fresh stacks, one at a time

For **each** CREATE block below: confirm current name absence/collisions, producers, owner gates and fresh private identity; seal intent; execute that single block; STOP on a nonzero exit, missing/invalid IDs or uncertain response. Do not paste all blocks into a shell. CREATE reserves a stack and is a separately approved mutation.

After CREATE, capture full returned IDs, poll DescribeChangeSet by those IDs with bounded approved reads, exhaust all pages and verify exactly the stated number of Add-only resources, zero Remove/Modify/import/nested changes, exact template/input/tag hashes and original approved execution-role provenance from the authenticated create request. DescribeChangeSet has no RoleARN: never fabricate it. The verifier signs the complete plan; the owner separately approves the **returned exact IDs**. Only then run its EXECUTE block. ExecuteChangeSet has no RoleARN input.

### MarathonPhotoDevNetwork: 35 Add resources

```powershell
& $Cli cloudformation create-change-set --profile $DeployProfile @Base --stack-name MarathonPhotoDevNetwork --change-set-name $NetworkChangeSetName --change-set-type CREATE --template-body "file://$Release/MarathonPhotoDevNetwork.template.json" --parameters "file://$Release/MarathonPhotoDevNetwork.parameters.json" --tags "file://$Release/tags.json" --role-arn $ExecutionRole --on-stack-failure DO_NOTHING --no-include-nested-stacks --no-import-existing-resources --client-token $NetworkCreateToken > "$Private/Network-create.json"
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Network CREATE; no retry' }
$NetworkIds = Get-Content -LiteralPath "$Private/Network-create.json" -Raw | ConvertFrom-Json
& $Cli cloudformation describe-change-set --profile $DeployProfile @Base --stack-name $NetworkIds.StackId --change-set-name $NetworkIds.Id > "$Private/Network-plan.json"
```

After complete independent plan review and owner exact-ID EXECUTE approval:

```powershell
& $Cli cloudformation execute-change-set --profile $DeployProfile @Base --stack-name $NetworkIds.StackId --change-set-name $NetworkIds.Id --no-retain-except-on-create --client-request-token $NetworkExecuteToken
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Network EXECUTE; no retry' }
```

### MarathonPhotoDevDatabase: 9 Add resources

```powershell
& $Cli cloudformation create-change-set --profile $DeployProfile @Base --stack-name MarathonPhotoDevDatabase --change-set-name $DatabaseChangeSetName --change-set-type CREATE --template-body "file://$Release/MarathonPhotoDevDatabase.template.json" --parameters "file://$Release/MarathonPhotoDevDatabase.parameters.json" --tags "file://$Release/tags.json" --role-arn $ExecutionRole --on-stack-failure DO_NOTHING --no-include-nested-stacks --no-import-existing-resources --client-token $DatabaseCreateToken > "$Private/Database-create.json"
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Database CREATE; no retry' }
$DatabaseIds = Get-Content -LiteralPath "$Private/Database-create.json" -Raw | ConvertFrom-Json
& $Cli cloudformation describe-change-set --profile $DeployProfile @Base --stack-name $DatabaseIds.StackId --change-set-name $DatabaseIds.Id > "$Private/Database-plan.json"
```

After complete independent plan review and owner exact-ID EXECUTE approval:

```powershell
& $Cli cloudformation execute-change-set --profile $DeployProfile @Base --stack-name $DatabaseIds.StackId --change-set-name $DatabaseIds.Id --no-retain-except-on-create --client-request-token $DatabaseExecuteToken
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Database EXECUTE; no retry' }
```

### MarathonPhotoDevStorage: 4 Add resources

```powershell
& $Cli cloudformation create-change-set --profile $DeployProfile @Base --stack-name MarathonPhotoDevStorage --change-set-name $StorageChangeSetName --change-set-type CREATE --template-body "file://$Release/MarathonPhotoDevStorage.template.json" --parameters "file://$Release/MarathonPhotoDevStorage.parameters.json" --tags "file://$Release/tags.json" --role-arn $ExecutionRole --on-stack-failure DO_NOTHING --no-include-nested-stacks --no-import-existing-resources --client-token $StorageCreateToken > "$Private/Storage-create.json"
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Storage CREATE; no retry' }
$StorageIds = Get-Content -LiteralPath "$Private/Storage-create.json" -Raw | ConvertFrom-Json
& $Cli cloudformation describe-change-set --profile $DeployProfile @Base --stack-name $StorageIds.StackId --change-set-name $StorageIds.Id > "$Private/Storage-plan.json"
```

After complete independent plan review and owner exact-ID EXECUTE approval:

```powershell
& $Cli cloudformation execute-change-set --profile $DeployProfile @Base --stack-name $StorageIds.StackId --change-set-name $StorageIds.Id --no-retain-except-on-create --client-request-token $StorageExecuteToken
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Storage EXECUTE; no retry' }
```

### MarathonPhotoDevMessaging: 4 Add resources

```powershell
& $Cli cloudformation create-change-set --profile $DeployProfile @Base --stack-name MarathonPhotoDevMessaging --change-set-name $MessagingChangeSetName --change-set-type CREATE --template-body "file://$Release/MarathonPhotoDevMessaging.template.json" --parameters "file://$Release/MarathonPhotoDevMessaging.parameters.json" --tags "file://$Release/tags.json" --role-arn $ExecutionRole --on-stack-failure DO_NOTHING --no-include-nested-stacks --no-import-existing-resources --client-token $MessagingCreateToken > "$Private/Messaging-create.json"
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Messaging CREATE; no retry' }
$MessagingIds = Get-Content -LiteralPath "$Private/Messaging-create.json" -Raw | ConvertFrom-Json
& $Cli cloudformation describe-change-set --profile $DeployProfile @Base --stack-name $MessagingIds.StackId --change-set-name $MessagingIds.Id > "$Private/Messaging-plan.json"
```

After complete independent plan review and owner exact-ID EXECUTE approval:

```powershell
& $Cli cloudformation execute-change-set --profile $DeployProfile @Base --stack-name $MessagingIds.StackId --change-set-name $MessagingIds.Id --no-retain-except-on-create --client-request-token $MessagingExecuteToken
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Messaging EXECUTE; no retry' }
```

### MarathonPhotoDevApplication: 4 Add resources

```powershell
& $Cli cloudformation create-change-set --profile $DeployProfile @Base --stack-name MarathonPhotoDevApplication --change-set-name $ApplicationChangeSetName --change-set-type CREATE --template-body "file://$Release/MarathonPhotoDevApplication.template.json" --parameters "file://$Release/MarathonPhotoDevApplication.parameters.json" --tags "file://$Release/tags.json" --role-arn $ExecutionRole --on-stack-failure DO_NOTHING --no-include-nested-stacks --no-import-existing-resources --client-token $ApplicationCreateToken --capabilities CAPABILITY_NAMED_IAM > "$Private/Application-create.json"
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Application CREATE; no retry' }
$ApplicationIds = Get-Content -LiteralPath "$Private/Application-create.json" -Raw | ConvertFrom-Json
& $Cli cloudformation describe-change-set --profile $DeployProfile @Base --stack-name $ApplicationIds.StackId --change-set-name $ApplicationIds.Id > "$Private/Application-plan.json"
```

After complete independent plan review and owner exact-ID EXECUTE approval:

```powershell
& $Cli cloudformation execute-change-set --profile $DeployProfile @Base --stack-name $ApplicationIds.StackId --change-set-name $ApplicationIds.Id --no-retain-except-on-create --client-request-token $ApplicationExecuteToken
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Application EXECUTE; no retry' }
```

### MarathonPhotoDevProcessing: 8 Add resources

```powershell
& $Cli cloudformation create-change-set --profile $DeployProfile @Base --stack-name MarathonPhotoDevProcessing --change-set-name $ProcessingChangeSetName --change-set-type CREATE --template-body "file://$Release/MarathonPhotoDevProcessing.template.json" --parameters "file://$Release/MarathonPhotoDevProcessing.parameters.json" --tags "file://$Release/tags.json" --role-arn $ExecutionRole --on-stack-failure DO_NOTHING --no-include-nested-stacks --no-import-existing-resources --client-token $ProcessingCreateToken --capabilities CAPABILITY_NAMED_IAM > "$Private/Processing-create.json"
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Processing CREATE; no retry' }
$ProcessingIds = Get-Content -LiteralPath "$Private/Processing-create.json" -Raw | ConvertFrom-Json
& $Cli cloudformation describe-change-set --profile $DeployProfile @Base --stack-name $ProcessingIds.StackId --change-set-name $ProcessingIds.Id > "$Private/Processing-plan.json"
```

After complete independent plan review and owner exact-ID EXECUTE approval:

```powershell
& $Cli cloudformation execute-change-set --profile $DeployProfile @Base --stack-name $ProcessingIds.StackId --change-set-name $ProcessingIds.Id --no-retain-except-on-create --client-request-token $ProcessingExecuteToken
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Processing EXECUTE; no retry' }
```

### MarathonPhotoDevMonitoring: 11 Add resources

```powershell
& $Cli cloudformation create-change-set --profile $DeployProfile @Base --stack-name MarathonPhotoDevMonitoring --change-set-name $MonitoringChangeSetName --change-set-type CREATE --template-body "file://$Release/MarathonPhotoDevMonitoring.template.json" --parameters "file://$Release/MarathonPhotoDevMonitoring.parameters.json" --tags "file://$Release/tags.json" --role-arn $ExecutionRole --on-stack-failure DO_NOTHING --no-include-nested-stacks --no-import-existing-resources --client-token $MonitoringCreateToken > "$Private/Monitoring-create.json"
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Monitoring CREATE; no retry' }
$MonitoringIds = Get-Content -LiteralPath "$Private/Monitoring-create.json" -Raw | ConvertFrom-Json
& $Cli cloudformation describe-change-set --profile $DeployProfile @Base --stack-name $MonitoringIds.StackId --change-set-name $MonitoringIds.Id > "$Private/Monitoring-plan.json"
```

After complete independent plan review and owner exact-ID EXECUTE approval:

```powershell
& $Cli cloudformation execute-change-set --profile $DeployProfile @Base --stack-name $MonitoringIds.StackId --change-set-name $MonitoringIds.Id --no-retain-except-on-create --client-request-token $MonitoringExecuteToken
if ($LASTEXITCODE -ne 0) { throw 'STOP: failed or uncertain Monitoring EXECUTE; no retry' }
```

## Terminal checks before advancing

Use the independently approved read profile to poll DescribeStacks by the returned StackId until CREATE_COMPLETE or a STOP condition/deadline; no automatic mutation retry. Capture complete ListStackResources, current exports/importers and the stage's direct service readbacks privately. The counts are35/9/4/4/4/8/11, totaling75; final exports32 and graph11. Neither cached drift nor stack status alone proves configuration.

Verify Network topology/ordered subnets/SGs/routes/NAT; Database17.11/encryption/privacy/deletion protection/backup and five secret metadata entries without values; Storage TLS/encryption/public blocks/ownership/retention and approved CORS; Messaging encryption/TLS/visibility/redrive/C1; Application runtime roles/boundaries/trust; Processing both reserved concurrency0, mappingfalse, cleanup ruleDISABLED; Monitoring exact alarms/dashboard/topic/subscription and authorized delivery receipts. Use the accepted MS06 ownership/export contracts, not a new resource model.

No Lambda list/configuration/code download, object body, secret value, log event or message read is implicitly permitted. Configuration coverage not directly observable is explicitly UNKNOWN under the limited manual-mode acceptance, not IN_SYNC. A full live-configuration/restore guarantee remains deferred until the accepted deadline before activation; any actual restore or notification test needs its separate exact operation approval.

After a failed/uncertain call or postcheck, stop all downstream mutations. Preserve producers and evidence; observe cost/credits as approved; obtain separate recovery authorization. There is no automatic rollback, recovery or teardown command here. After successful Monitoring, perform independent limited G10 reconciliation and leave runtime disabled.
