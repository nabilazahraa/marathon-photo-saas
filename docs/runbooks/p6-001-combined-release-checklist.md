# P6-001 combined release checklist (main 28a3921 to the hosted development stack)

One release of everything merged since the Phase 4 release (ba196f6): P4-003 face indexing,
P4-008 hosted face search, P5 commerce in test mode, migrations 0027, 0023, 0028, 0029 and
0024. Tooling: `infra/operations/p6-001/release_deploy.py`. Read
[hosted-dev-operations.md](hosted-dev-operations.md) first for access and CLI stalls.

## What changes

| Stack or system | Change | Template |
| --- | --- | --- |
| SecurityFoundation | RuntimeBoundary: `FaceCollections` ceiling; sandbox recipient parameter | `release/SecurityFoundation.release.template.json` |
| Application | DemoApi: face enrol/search/delete on `marathon-*` collections; sandbox recipient parameter | `release/Application.release.template.json` |
| HostedRuntime | New API image; `FaceProvider`, `FaceMatchThreshold`, `PaymentTestMode` | `release/HostedRuntime.release.template.json` |
| Database | 0026 to 0024 by the private release operator (`release_migration.py`) | none |
| Processing | Worker and cleanup code from main; worker face permissions; `purge_face_data` | `release/Processing.release.template.json` |
| Web | Frontend built from main | Gen3 deployment |

Each release template is the live template plus only these changes
(`release_templates.py --check`). The Processing template also records the live worker
settings that were set by hand in Phase 3: no concurrency caps, queue link on with at most
8 at once, cleanup schedule on. Without that, the update could switch processing off.
Preflight stops if the live settings differ from these.

The sandbox recipient replaces the console edit made on 9 December: the deployed policy has
the same effect, now managed by CloudFormation. The address is a deploy-time `NoEcho`
parameter, never committed.

Known gap, unchanged by this release: participant downloads answer 503 on the hosted stack
because no download signer exists there yet.

## Before the window

1. The owner records one `production_aws` decision for this release, naming this checklist,
   the release commit, the four templates, the migration, the API image and worker package
   digests, the frontend, test-mode payments on, face provider `rekognition` with threshold
   99, and the sandbox recipient. Note its reference (`P6-001-...`).
2. Build artifacts: run the `release-artifacts` workflow (Actions, `workflow_dispatch` on
   main). Download its three artifacts into one folder under `infra/.tools/`, for example
   `infra/.tools/release-artifacts/`.
3. Write the private record `infra/.tools/release-record.json` (never committed):

   ```json
   {"reference": "P6-001-...", "imageDigest": "sha256:...", "imageConfigDigest": "sha256:...",
    "sourceArchiveSha256": "...", "workerPackageKey": "<sha256>.zip",
    "frontendArchiveSha256": "...", "frontendZipSha256": "...",
    "faceMatchThreshold": "99", "sandboxRecipientAddress": "..."}
   ```

   Digests come from `api-manifest.json`, `worker-manifest.json` and
   `frontend-manifest.json` in the artifacts.
4. Make sure no uploads run during the window. The processing queue must be empty for the
   migration.

## Steps

Before each step (credentials last 15 minutes):

```bash
cd infra/operations/p6-001
eval "$(aws configure export-credentials --profile marathon-dev --format env)"
alias rel='uv run --project ../../../apps/api python release_deploy.py --record ../../.tools/release-record.json'
```

Stop at the first failure. Do not retry; read the label and check the console.

| # | Command | Check before going on |
| --- | --- | --- |
| 0 | `rel preflight` | Every stack `base`; processing state matches; API on revision 4 (1/1); database available, PITR within minutes |
| 1 | `rel publish-api --artifacts ../../.tools/release-artifacts` | `apiPublished` |
| 2 | `rel publish-worker --artifacts ../../.tools/release-artifacts` | `workerPublished` |
| 3 | `rel changeset SecurityFoundation`, then `rel execute SecurityFoundation <name>` | change set lists only `RuntimeBoundary` Modify; `unexpected` is empty |
| 4 | `rel changeset Application`, then `execute` | only `DemoApiRoleDefaultPolicy5BF8A044` |
| 5 | `rel changeset HostedRuntime:dormant`, then `execute` | `ApiTask` replaced, `ApiService` Modify; the service stays on revision 4 |
| 6 | `rel migrate` | `migrated: true`, all evidence true |
| 7 | `rel changeset HostedRuntime:activate`, then `execute` | only `ApiService`; then the health check in hosted-dev-operations.md passes and the service runs the new revision 1/1 |
| 8 | `rel changeset Processing`, then `execute` | the five listed resources only, no replacement; `rel preflight` still shows the same processing state |
| 9 | `rel publish-frontend --artifacts ../../.tools/release-artifacts` | deployment created; alias shows one deployment at weight 100 |

If step 9 hangs (the Gen3 CLI can stall over IPv6), stop it and deploy the
`frontend-deploy.zip` it wrote next to the artifacts through the Amplify console, then check
the alias.

`changeset` creates and describes the change set and changes nothing. Review its output,
then run `execute` with the printed name.

## Smoke tests

Use synthetic fixtures only (`.invalid` addresses, generated photos and faces).

1. Health: `$API/health/live`, `$API/health/ready` and the web home page.
2. Staff sign-in and the dashboard load for the demo organizer.
3. Participant email OTP to the sandbox recipient: code arrives and sign-in works.
4. Upload a few synthetic photos with faces. They process, and previews appear.
5. Turn face search on for the test event (organizer attestation), then enrol a synthetic
   selfie and search. Expect strong matches only, at threshold 99.
6. Test checkout: buy a photo in test mode; the order is paid and an entitlement appears.
   Download answers 503 (known gap).
7. Organizer sales and the platform admin payouts page load.
8. API p95 latency and error count in CloudWatch over the test window look normal.

## Rollback

Each stack has its own path; there is no single "undo".

- **HostedRuntime:** change set with `Phase4ActivateApi=false` (UsePreviousValue for the
  rest): the service returns to revision 4. Old code runs on the migrated database; the new
  migrations only add objects.
- **Database:** forward only. Do not downgrade. If the operator reports cleanup pending,
  stop and inspect; never rerun it blindly. Restore from the automated snapshot named in
  the run only on a separate owner decision.
- **Application / SecurityFoundation:** apply the Phase 4 candidate template again. For
  RuntimeBoundary you can also make the previous version the default again (`v5`).
- **Processing:** apply `release/Processing.live.template.json` with the previous package
  key (`c3bb70b1...zip`). To pause processing, disable the queue link and the cleanup rule
  first, then set both concurrencies to 0.
- **Web:** point the Gen3 `production` alias back to the previous deployment.

## After the window

Record in `tasks/P6-001.yaml` and the private execution log: the decision reference, every
change set name, the migration evidence, the new API revision, the worker package key, the
frontend deployment id and the smoke-test results. Never record addresses, secrets or
participant data.
