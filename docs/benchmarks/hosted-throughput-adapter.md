# Hosted synthetic throughput adapter

`scripts/stage3/hosted_throughput.py` implements the existing authenticated photographer
batch → session → signed part → checksum-bound S3 PUT → complete → seal workflow.
It observes each batch through the supported pipeline-progress endpoint. It never
activates processing, receives queue messages, changes upload windows, or writes SQL.

Use the existing five-photo pilot before approving additional load. Keep worker
concurrency under the separate activation approval (initially 2); this adapter uses
one in-flight upload to bound API/database admission. Ramping worker concurrency
requires the separately approved live benchmark plan and observed database/quota
headroom. Reported elapsed time starts at the first S3 PUT and ends when every photo is
first observed accepted by validation (up to one 15 s poll late). It still includes
resume gaps and re-sign-in prompts (see `runs`), and it measures validation acceptance,
not variant/OCR processing; take processing latency from worker metrics. Upload-phase,
validation-tail and seal timings are reported separately. Each `/complete` makes the
server queue a validation job; the adapter itself never touches SQS. The existing
P3-020 projection tool remains the tool for scenario projections.

## Portable preparation and execution

Run from the transferred exact-source repository root with its locked Python 3.13
environment. There are no fixed drive paths. No AWS CLI executable is required by
this adapter; Boto3 uses the explicitly selected authenticated profile. The operator
needs existing read access to STS, the dedicated Cognito client secret, ECS service/
task inventory and Lambda configuration; the script changes no IAM permissions.

Copy `scripts/stage3/hosted-load-scope.example.json` to a private evidence directory.
Replace placeholders from verified deployed outputs and the separately verified
synthetic Cognito subject. Record owner approval references for processing, cleanup
and bounded load/cost; `upload_approval_reference` must equal the `--approval-reference`
given at execution. Use UTC expiry within 24 hours; expiry is rechecked before every
mutation and observation pass. Keep the completed scope private;
do not commit identity claims or credentials. The scope must bind the serving API image
digest and deployed worker ZIP SHA-256 (the owner approves the exact scope and source
hashes). Before sign-in,
the script verifies all serving API tasks and worker code against those digests.

```powershell
$Python = (Resolve-Path 'apps/api/.venv/Scripts/python.exe').Path
$Scope = (Resolve-Path '.storage/approved-hosted-load-scope.private.json').Path
$ScopeHash = (Get-FileHash $Scope -Algorithm SHA256).Hash.ToLowerInvariant()
$SourceHash = (Get-FileHash 'scripts/stage3/hosted_throughput.py' -Algorithm SHA256).Hash.ToLowerInvariant()
& $Python scripts/stage3/hosted_throughput.py plan --scope $Scope --scope-sha256 $ScopeHash --source-sha256 $SourceHash
# Only after Nabila approves these exact source/scope hashes and the bounded cost:
& $Python scripts/stage3/hosted_throughput.py execute --scope $Scope --scope-sha256 $ScopeHash --source-sha256 $SourceHash --profile marathon-dev --journal '.storage/hosted-load.enc.json' --approval-reference 'OWNER_APPROVED_REFERENCE'
```

Passwords and journal passphrases are entered privately. A journal passphrase must
have at least 20 characters; retain it outside the handover files. Credentials, tokens
and signed URLs remain in memory. The journal encrypts scope IDs, multipart ETags,
step intents and aggregate observations with Scrypt/AES-GCM bound to the scope hash.
To transfer a paused run, transfer the encrypted journal and exact scope/source bytes;
exchange its passphrase privately. A different Pillow version is rejected because it
could regenerate different image bytes. Renewed sign-in uses the same verified subject
and password flow and refuses any email/SMS or other challenge.

Re-run the same `execute` command to resume confirmed steps. Batch/session creation,
completion and sealing with lost responses are reconciled using supported GET routes.
Unknown S3 PUT outcomes stop without replay; inspect the existing receipt/provider
state before authorizing recovery. Never delete a pending intent to force a retry.
A process crash can leave `*.lock` or encrypted `*.tmp` evidence. Preserve these and
verify that the recorded process is stopped before separately removing only its stale
lock. Never remove another active process's lock. Only local atomic journal renames
are retried briefly for Windows scanner locks; HTTP mutations are never retried.

To collect progress later, use the same arguments with `observe` instead of `execute`.
Re-sign-in (about every 55 minutes, before any step is recorded as pending) prompts for
the password and repeats the ECS/Lambda readbacks, so long uploads and observations
need an attended console; an API rollout during the run stops it safely.
The observer emits counters only; a pending pipeline returns exit code 2 with
`INCOMPLETE_PENDING_PROCESSING`, never a benchmark PASS. The progress route performs
no provider work. No queue receipts, object keys, tokens, personal claims or credentials
appear in output.

## Focused local QA

```powershell
& $Python -m pytest scripts/stage3/test_hosted_throughput.py -q -p no:cacheprovider
& $Python -m ruff check scripts/stage3/hosted_throughput.py scripts/stage3/test_hosted_throughput.py
```

Tests use a local HTTP contract server, synthetic bytes, an encrypted temporary journal
and in-memory AWS readback stubs (no database query results are mocked). They cover
five uploads across three batches, resumption, ambiguous response handling, destination
and redirect rejection, scope-bound encryption, token renewal, exclusive execution and
artifact mismatches. They do not constitute a hosted 10,000-photo result or repeat
completed Stage 1 acceptance checks.
