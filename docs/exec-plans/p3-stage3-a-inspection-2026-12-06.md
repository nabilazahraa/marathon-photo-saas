# Existing Stage 3 A submissions: read-only inspection and next approval

The restore submission succeeded at **08:55:34 UTC**. Its local monitor stopped at **09:03:29 UTC**, not at submission. RDS events record snapshot restoration, backup and parameter-group application, followed by shutdown at09:03:23 and restart at09:03:41. The monitor's allowlist omits `rebooting`; this is the likely transient state it rejected. The error proves only that the observed state was outside the five listed values, because the script did not save that value. No failed restore API response was observed.

Final readback at **09:07:50 UTC, 6 December 2026**: `marathonphotodev-restore-20261206` is **available**. Seven infrastructure checks PASS: exact target ARN, PostgreSQL17.11, db.t4g.micro/20GiB gp3, private/encrypted/expected KMS key, deletion protection/SingleAZ, exact subnet/security group, parameter group in-sync. Private endpoint/resource metadata is saved for the later sealed verifier. **SQL/RLS/principal/fixture verification is still pending.**

No repair, restore resubmission, parameter change, reboot or other mutation is needed. Do not rerun the original consolidated script or clear its attempt directory. It correctly prevents another submission. Original scripts, dc7905 boundary manifest, c10d5 execution manifest and every previous intent/receipt remain unchanged.

## Verified exact change set

`arn:aws:cloudformation:us-east-1:089296488629:changeSet/marathon-photo-stage3-runtime-boundary-20261206/0250afc5-4638-4f3e-bf66-9143a59d96c4`

Read-only verification: **CREATE_COMPLETE / AVAILABLE**, exact stack/approved template and unchanged parameters, exactly one `RuntimeBoundary` Modify with Replacement False, no additions/deletions. Installed RuntimeBoundary remains v2; nothing executed. The complete template still matches boundary manifest `dc7905a1b8fba4f053237dca6a407a5090c226c65251f6fc0325edbc5b7b52c8`.

Evidence and exact-ARN approval request: `.storage/stage3-20261206/restore-inspection-20261206T090511983648Z/`. The request JSON binds the exact ARN, stack, approved template hash and inspection evidence. It is a request, not an owner execution approval.

## Shortest outstanding procedure

1. **No restore infrastructure recovery.** Continue only the prepared private read-only SQL restore verifier: independently capture the source catalog/fixture expectations, bind the returned restored endpoint/resource metadata, complete the minimal sealing/launch wrapper and new-delta review/disposable SQL QA, then run under its specific approved verification scope. Never repoint the API or run initialize/migration for this check. Complete that evidence by **11 December 2026**.
2. **Obtain nabilazahraa's separate production_aws approval**: EXECUTE only the exact change-set ARN above, under approved boundary manifest dc7905..., sole RuntimeBoundary nonreplacement modification. No restore repeat, migration, deployment, activation or deletion included.
3. Only after that approval, record the dated approval and a private pre-dispatch intent; freshly recheck the exact ARN is still AVAILABLE, its template/diff and installed v2 binding. In the existing attended change window, use the following single execution and completion readback. Do not retry an ambiguous execution; inspect the exact ARN/stack instead.

```powershell
Set-Location E:\marathon\marathon_photo_fix
$aws = 'E:\marathon\aws.exe'
$stack = 'arn:aws:cloudformation:us-east-1:089296488629:stack/MarathonPhotoDevSecurityFoundation/994c1860-e735-11f1-a5d6-0affe74ca1b1'
$change = 'arn:aws:cloudformation:us-east-1:089296488629:changeSet/marathon-photo-stage3-runtime-boundary-20261206/0250afc5-4638-4f3e-bf66-9143a59d96c4'
# ONLY after the separately recorded exact-ARN owner EXECUTE approval and fresh checks.
& $aws cloudformation execute-change-set --stack-name $stack --change-set-name $change `
  --client-request-token P3-STAGE3-BOUNDARY-EXECUTE-20261206 `
  --profile marathon-dev --region us-east-1 --no-cli-pager
if ($LASTEXITCODE -ne 0) { throw 'boundary_execution_stopped_inspect_without_retry' }
& $aws cloudformation wait stack-update-complete --stack-name $stack `
  --profile marathon-dev --region us-east-1
if ($LASTEXITCODE -ne 0) { throw 'boundary_wait_incomplete_inspect_exact_stack' }
& $aws cloudformation describe-change-set --stack-name $stack --change-set-name $change `
  --query '{Arn:ChangeSetId,Status:Status,ExecutionStatus:ExecutionStatus}' `
  --profile marathon-dev --region us-east-1 --output json --no-cli-pager
if ($LASTEXITCODE -ne 0) { throw 'boundary_execution_readback_failed' }
# Independently compare the installed RuntimeBoundary document with the approved
# rendered candidate; retain its new version and stack UPDATE_COMPLETE receipt.
# STOP: no SQL migration, deployment, processing, cleanup or restore deletion here.
```

These execution commands are prepared only; they were not run. No new creation command or restore command is provided. Restore runtime/storage costs continue until separately approved cleanup. Existing production gates, disabled processing/email/payments/biometrics and final Phase3 deferrals remain unchanged. [Inspection task](../../tasks/P3-STAGE3-A-INSPECTION.yaml).
