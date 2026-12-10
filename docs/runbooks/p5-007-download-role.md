# P5-007 download role: release checklist and operations

Entitled participants download their original photos through short-lived signed links. On
the hosted development stack (account 089296488629, us-east-1) the API's own role cannot
read originals, so it assumes a separate download role per download. Until this release is
deployed, downloads answer 503. Tooling: `infra/operations/p5-007/download_deploy.py`. Read
[hosted-dev-operations.md](hosted-dev-operations.md) first for access and CLI stalls.

## What it is

| Piece | Where | What it allows |
| --- | --- | --- |
| `MarathonPhotoDev-Download` role, path `/marathon-photo/dev/` | SecurityFoundation | `s3:GetObject` on the originals bucket under `originals/*`, nothing else. Trusts only `MarathonPhotoDev-DemoApi`. Bounded by `RuntimeBoundary`. Sessions last at most 1 hour |
| RuntimeBoundary `OnlyUploadAndDownloadAssumption` | SecurityFoundation | The runtime may assume the upload and download roles, nothing else |
| DemoApi `sts:AssumeRole` | Application | The API role may assume the upload and download roles. Its explicit deny on reading originals stays |
| `MARATHON_DOWNLOAD_ROLE_ARN` | HostedRuntime, API task | Turns download signing on in the API (#128) |

Each download is narrower still. The API assumes the role with a session policy that allows
only `s3:GetObject` on `originals/{organization}/{event}/*` for the runner's own event, then
signs one link that lasts 120 seconds (the code refuses more than 300). Links and object keys
are never logged or stored. The originals bucket uses S3-managed encryption, so no KMS grant
is needed.

**Why the role is in SecurityFoundation.** The CDK execution role that deploys the
Application stack may create only the Worker, DemoApi and Upload roles. Allowing a fourth
would push its `ExecutionBoundary` past the 6,144-character managed policy quota. The
SecurityFoundation stack is deployed by the operator's own identity, so the role sits
outside the CDK execution role's reach, and no Application deployment can widen download
rights (owner decision, 11 December 2026, recorded in `tasks/P5-007.yaml`).

## What changes

| Step | Stack | Change set must show exactly |
| --- | --- | --- |
| SecurityFoundation | `MarathonPhotoDevSecurityFoundation` | `RuntimeBoundary` Modify (new default version), `DownloadRole` Add |
| Application | `MarathonPhotoDevApplication` | `DemoApiRoleDefaultPolicy5BF8A044` Modify |
| HostedRuntime | `MarathonPhotoDevHostedRuntime` | `ApiTask` replaced (new revision; revision 5 is kept), `ApiService` Modify |

The templates are the P6-001 release templates plus only these changes
(`download_templates.py --check`). Every existing parameter keeps its previous value,
including the NoEcho sender and sandbox recipient. HostedRuntime gets the new API image
digest, and its rollback revision `Phase4PreviousApiTaskArn` moves from 4 to 5 (the revision
the service runs before this release). No migration, no Processing change, no web change.

## Before the window

1. Merge the P5-007 PR. A CDK synth is not deployment approval.
2. Build the image: run the `p5-007-release` workflow (Actions, `workflow_dispatch` on
   main). It builds the API from the pinned source commit `58f81d7` (main with #128) and
   seals it. Download its artifact:

   ```bash
   RUN=<run id>; D=infra/.tools/p5-007-artifacts; mkdir -p $D
   gh run download $RUN -n p5-007-api-$RUN -D $D
   ls $D   # api.oci.tar application-source.tar api-manifest.json tested-image-config.txt
   ```

3. The owner (or Shaheer Tariq, for the hosted development stack) records one
   `production_aws` decision for this release. It names this checklist, the three stacks
   and their template hashes (`infra/operations/p5-007/release/release.json`), the image
   digest and config digest from `api-manifest.json`, and the reference (`P5-007-...`).
4. Write the private record `infra/.tools/p5-007-record.json` (never committed):

   ```json
   {"reference": "P5-007-...", "imageDigest": "sha256:...",
    "imageConfigDigest": "sha256:...", "sourceArchiveSha256": "..."}
   ```

   The values come from `api-manifest.json`. `sourceArchiveSha256` must equal the
   manifest's pinned value.

## Steps

Before each step (credentials last 15 minutes):

```bash
cd infra/operations/p5-007
eval "$(aws configure export-credentials --profile marathon-dev --format env)"
alias dl='uv run --project ../../../apps/api python download_deploy.py --record ../../.tools/p5-007-record.json'
```

Stop at the first failure. Do not retry. Read the label, then check the console.

| # | Command | Check before going on |
| --- | --- | --- |
| 0 | `dl preflight` | All three stacks `base`; API on revision 5, 1/1; `runtimeBoundary.versions` at most 4 and `charactersAfterRelease` at most 6,144; download role absent |
| 1 | `dl publish-api --artifacts ../../.tools/p5-007-artifacts` | `apiPublished` |
| 2 | `dl changeset SecurityFoundation`, then `dl execute SecurityFoundation <name>` | `unexpected` and `missing` empty; read back `UPDATE_COMPLETE` and the role exists |
| 3 | `dl changeset Application`, then `execute` | only `DemoApiRoleDefaultPolicy5BF8A044` |
| 4 | `dl changeset HostedRuntime`, then `execute` | `ApiTask` replaced and `ApiService` Modify; the service runs the new revision 1/1, and the new revision has `MARATHON_DOWNLOAD_ROLE_ARN`; then run the health check in hosted-dev-operations.md |

`changeset` creates and describes the change set and changes nothing. `execute` checks the
change set again (template, parameters, changes, reference) before running it. Each step
refuses to run before the previous one has completed. If credentials run out while
CloudFormation is still working, refresh them and run `dl wait <STEP>`. Never rerun
`execute` for that step.

## Smoke check (synthetic data only)

1. Health: `$API/health/live`, `$API/health/ready` and the web home page answer 200.
2. As a synthetic participant (`.invalid` address, or the sandbox OTP recipient) on a paid
   test event, buy a photo in test mode (P5-005 test checkout).
3. Download: the API returns a link and the browser downloads the original.
4. The link stops working after 120 seconds.
5. Asking to download a photo the participant has not bought, or one from another event,
   answers 404. (Behind that, each signing session can read only the runner's own event:
   the session policy is covered by the API tests, because an edited link fails its
   signature before S3 checks the policy.)
6. CloudWatch: no new 5xx errors and no `AccessDenied` from STS or S3 for the API.

Record the results in `tasks/P5-007.yaml`. Never record links, object keys, addresses or
participant data.

## Switching downloads off

- **Quickest:** HostedRuntime `Phase4ActivateApi=false` (every other parameter
  `UsePreviousValue`). The service returns to revision 5, which has no download role
  variable, and downloads answer 503 again. Use the change set procedure in
  hosted-dev-operations.md and check that only `ApiService` changes.
- **Remove the variable:** a reviewed HostedRuntime change that drops
  `MARATHON_DOWNLOAD_ROLE_ARN` (CDK and release template together); downloads answer 503.

## Rollback

Roll back in reverse order. Each stack has its own path.

- **HostedRuntime:** as above (`Phase4ActivateApi=false`). Revision 5 runs the P6-001
  release code, which needs nothing from this release.
- **Application:** a change set on `infra/operations/p6-001/release/Application.release.template.json`
  with every parameter `UsePreviousValue`. Only `DemoApiRoleDefaultPolicy5BF8A044` changes.
- **SecurityFoundation:** a change set on the P6-001 SecurityFoundation release template,
  every parameter `UsePreviousValue`. This deletes the download role and restores the
  previous boundary statement. For the boundary alone, you can instead make the previous
  RuntimeBoundary version (as listed by preflight) the default again. Roll back
  HostedRuntime first, or the API keeps trying to assume a role that no longer exists.

Every rollback needs its own `production_aws` decision, like the deployment.

## After the window

Record in `tasks/P5-007.yaml`: the decision reference, every change set name, the new API
revision, the image digest and the smoke-check results.
