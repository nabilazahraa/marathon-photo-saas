# Approved Stage 3 A execution

**Execution update:** both submissions succeeded; the restore monitor then stopped during an RDS restart. Read-only inspection confirms the restore **available** with its expected infrastructure configuration, while the exact created boundary change set is **AVAILABLE and unexecuted**. Do not rerun the submission script. See [existing-submission inspection and shortest outstanding procedure](p3-stage3-a-inspection-2026-12-06.md). SQL restore verification and boundary EXECUTE approval remain outstanding. The original execution packet remains unchanged.

Nabilazahraa's two production AWS decisions are recorded in [P3-STAGE3-APPROVAL-A](../../tasks/P3-STAGE3-APPROVAL-A.yaml): create the RuntimeBoundary UPDATE change set under manifest `dc7905a1b8fba4f053237dca6a407a5090c226c65251f6fc0325edbc5b7b52c8`, and restore the exact specified encrypted snapshot to `marathonphotodev-restore-20261206` under the existing cost/verification scope. No new approval of boundary execution, SQL migration, source deployment, processing, cleanup activation or restore deletion is inferred.

The consolidated [PowerShell entry point](../../scripts/stage3/execute-approved-a.ps1) uses the actual CLI `E:\marathon\aws.exe` and project Python `E:\marathon\marathon_photo_fix\apps\api\.venv\Scripts\python.exe`. Default mode performs fresh read-only checks. The submission switch consumes the two already recorded approvals; it does not ask for them again. Enter distinct attended operator/verifier labels locally (no passwords), under the previously required attended change freeze and private evidence custody.

Execution manifest SHA-256: `c10d5bf47905a8c53fa41347a530fb67f77bff9ddae0afe7fa1d3c4e062e02aa`. This binds the finalized execution source and approved inputs; it does not replace or alter the already approved boundary manifest. Run locally:

```powershell
Set-Location E:\marathon\marathon_photo_fix
.\scripts\stage3\execute-approved-a.ps1 `
  -ExecutionManifestSha256 c10d5bf47905a8c53fa41347a530fb67f77bff9ddae0afe7fa1d3c4e062e02aa `
  -SubmitApprovedOperations
```

Omit `-SubmitApprovedOperations` for fresh read-only preflight only. The packet is `.storage/stage3-20261206/approval-a/execution-manifest.json`. New-source independent review/QA evidence is retained beside it; no completed Stage1/2 QA is repeated. Child CLI calls ignore configured endpoint overrides and have one SDK attempt. No script was run in submission mode during preparation.

**Independent AI review/QA: GO for these two approved operations only.** A fresh non-author reviewer recorded 35 passing offline checks, PowerShell parsing/gating checks and a focused recheck of the configured-endpoint correction against the final manifest above. Report: `.storage/stage3-20261206/approval-a/independent-execution-review.md`; test results and the earlier pre-correction manifest are preserved alongside it. No AWS/database call was made for QA; live permission/availability failures still stop for inspection.

The script verifies the execution packet hashes, original approved boundary manifest and its child files, live exact stack/template/parameters/v2 policy, account, source RDS and snapshot bindings, and restore target/change-set absence. It creates one immutable attempt directory and separate pre-dispatch intent for each operation. Any ambiguity/failure preserves the receipts and stops; it will not silently retry an earlier submission. Only these two write API names are allowed:

- `cloudformation create-change-set`: exact SecurityFoundation stack, fixed UPDATE name, approved template/parameters, no execute.
- `rds restore-db-instance-from-db-snapshot`: exact snapshot/new target, private existing subnet/security/parameter groups, encrypted PostgreSQL17.11 db.t4g.micro/20GiB gp3, deletion protection.

It waits for the change set, verifies its exact template and sole RuntimeBoundary Modify/nonreplacement, records its ARN, then performs the restore and polls/readbacks its exact configuration. It never launches an ECS task, queries SQL, alters a secret/role/policy directly, enables processing or removes protection. The completion receipt explicitly says `sql_verified: false`: AVAILABLE is not completed restoration-exercise acceptance.

Evidence is kept under `.storage/stage3-20261206/approval-a/attempt/`, including exact change-set ARN, source approval/manifest binding, submission receipts and private restored endpoint/resource metadata for the later sealed verifier request. Do not delete this directory to rerun. A lost response, existing target/name, changed binding or failed readback needs status-specific inspection/recovery, not another creation attempt.

## Restore cost

Read-only AWS Price List Query API quotes saved on 6 December 2026 show PostgreSQL Single-AZ `db.t4g.micro` **$0.016/hour** and gp3 **$0.115/GiB-month** in us-east-1 (effective 1 November). For 20GiB, storage is $2.30/month prorated. Compute plus storage is approximately **$0.0192/hour**, **$0.04 for two hours**, or **$0.15 for eight hours**, using a 730-hour month. Allow a few extra cents for the short private verification task/logging; burst credits/excess backups, tax and unexpectedly long retention are excluded. This is an estimate, not a new budget approval or hard spend cap. Existing account credits/free allowances are not assumed.

If the target is retained, compute/storage continue at about **$0.46/day / $13.98 per 730-hour month**. Cleanup/deletion/protection removal still requires a separate owner decision; the execution script does not perform it automatically. Source snapshot is reused, not copied or recreated. [AWS RDS pricing](https://aws.amazon.com/rds/postgresql/pricing/) explains instance/storage billing; exact quote data is retained in `.storage/stage3-20261206/restore-instance-price.json` and `restore-storage-price.json`.

## Parallel preparation

- [Restore verifier](../../scripts/stage3/restore_verify.py): SELECT-only private-ECS source prepared, with authenticated exact restore metadata, TLS and role/RLS/grant/fixture checks. Actual restored endpoint/resource evidence and source fingerprint, sealing/launch wrapper, independent new-delta review and disposable SQL QA remain before launch. Original initializer guard and IAM unchanged.
- [0017 operator preparation](../../scripts/stage3/migrate_0017.py): offline pinned-source/baseline/chain checks and transactional/temporary-role failure-recovery contract prepared. It deliberately refuses live execution; the actual privileged in-place implementation and protected disposable QA remain outstanding.
- [Hosted throughput preparation](../../scripts/stage3/hosted_throughput.py): offline bounded 10k/five-batch/two-inflight planner and API/S3/authentication/journal/metrics contract prepared. Three unique JPEGs checked in memory; no upload/sign-in. Full resumable live transport/report adapter remains incomplete and refuses execution.

Preparation reports are in `.storage/stage3-20261206/{restore-verifier,migration-operator,hosted-throughput}-preparation.md`. These later sources are not part of the two-operation execution packet and have no live launch authorization. No completed Stage1/2 or merged 019/020/021 QA was repeated. New execution-script checks/review are scoped only to this newly prepared packet.

Return the exact created change-set ARN for the separate boundary EXECUTE decision. Continue restore verification preparation against the returned private target metadata. Preserve **11 December 2026** as the deadline for the completed restoration exercise, not merely resource creation. Lambda, email, payments and biometrics remain disabled.
