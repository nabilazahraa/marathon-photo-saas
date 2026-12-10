# P5-007 download role: release checklist and operations

Entitled participants download their original photos through short-lived signed links. On
the hosted development stack (account 089296488629, us-east-1) the API's own role cannot
read originals, so it assumes a separate download role, with a session policy for one event.
Until this release is deployed, downloads answer 503. Tooling: `infra/operations/p5-007/download_deploy.py`. Read
[hosted-dev-operations.md](hosted-dev-operations.md) first for access and CLI stalls.

## What it is

| Piece | Where | What it allows |
| --- | --- | --- |
| `MarathonPhotoDev-Download` role, path `/marathon-photo/dev/` | SecurityFoundation | `s3:GetObject` on the originals bucket under `originals/*`, nothing else. Trusts only `MarathonPhotoDev-DemoApi`. Bounded by `RuntimeBoundary`. Sessions last at most 1 hour |
| RuntimeBoundary `OnlyUploadAndDownloadAssumption` | SecurityFoundation | The runtime may assume the upload and download roles, nothing else |
| DemoApi `sts:AssumeRole` | Application | The API role may assume the upload and download roles. Its explicit deny on reading originals stays |
| `MARATHON_DOWNLOAD_ROLE_ARN` | HostedRuntime, API task | Turns download signing on in the API (#128) |

Each download is narrower still. The API assumes the role once per event (the session is
cached and refreshed hourly) with a session policy that allows only `s3:GetObject` on
`originals/{organization}/{event}/*`, then signs a separate link for each download that lasts
120 seconds (the code refuses more than 300). Links and object keys are never logged or
stored.

The role itself can read every organization's originals. The per-event limit is applied by
the API code when it assumes the role, so the API image is what keeps downloads to one event.
That is why step 2 below checks where the image came from. The originals bucket uses S3-managed encryption, so no KMS grant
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
   seals it. The seal checks the source archive, but not that the image layers were built
   from it, so first check that the run is the reviewed workflow on main. `MERGE` is the
   commit that merged the P5-007 PR:

   ```bash
   RUN=<run id>; MERGE=<P5-007 merge commit>
   HEAD_SHA=$(gh api repos/nabilazahraa/marathon-photo-saas/actions/runs/$RUN --jq '
     select(.path == ".github/workflows/p5-007-release.yml" and .event == "workflow_dispatch"
       and .head_branch == "main" and .conclusion == "success") | .head_sha')
   echo "run commit: ${HEAD_SHA:-NONE}"
   test -n "$HEAD_SHA" && git fetch origin main && \
     git rev-list --first-parent refs/remotes/origin/main | grep -qx "$HEAD_SHA" && \
     git merge-base --is-ancestor "$MERGE" "$HEAD_SHA" && \
     git diff --quiet "$MERGE" "$HEAD_SHA" -- .github/workflows/p5-007-release.yml \
       infra/operations/p5-007 infra/operations/p6-001 && echo provenance-ok
   ```

   Stop unless it prints `provenance-ok`; `run commit: NONE` means the run is not a
   successful manual run of the workflow file itself on main. The commit must be on main's
   own history (first parent of the remote-tracking branch, written in full so that a tag
   named `origin/main` cannot stand in for it). It must also be at or after `MERGE`, and
   leave the workflow and the tooling unchanged. The workflow builds the image from the
   pinned source commit, so these files decide what is built. Then download the artifact:

   ```bash
   D=infra/.tools/p5-007-artifacts; mkdir -p $D
   gh run download $RUN -n p5-007-api-$RUN -D $D
   ls $D   # api.oci.tar application-source.tar api-manifest.json tested-image-config.txt
   ```

3. The owner (or Shaheer Tariq, for the hosted development stack) records one
   `production_aws` decision for this release. It names this checklist, the three stacks
   and their template hashes (`infra/operations/p5-007/release/release.json`), the
   workflow run ID and its commit (`HEAD_SHA`) from step 2, the image digest and config digest from
   `api-manifest.json`, and the reference (`P5-007-...`). It also acknowledges three things:
   - The role can read all originals, and the API image applies the per-event limit.
   - The operator identity creates the role with tags, so it needs `iam:TagRole` as well as
     `iam:CreateRole`. Without it the SecurityFoundation update rolls back.
   - A later SecurityFoundation rollback will probably also need the oldest
     non-default `RuntimeBoundary` version deleted (see Rollback).
4. Write the private record `infra/.tools/p5-007-record.json` (never committed):

   ```json
   {"reference": "P5-007-...", "imageDigest": "sha256:...",
    "imageConfigDigest": "sha256:...", "sourceArchiveSha256": "..."}
   ```

   The values come from `api-manifest.json`: `imageDigest` is its `imageManifestDigest`,
   and `imageConfigDigest` and `sourceArchiveSha256` have the same names there.
   `sourceArchiveSha256` must equal the value pinned in `release.json`.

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
| 4 | `dl changeset HostedRuntime`, then `execute` | `ApiTask` replaced and `ApiService` Modify; the service runs the new revision 1/1, and the new revision runs the recorded image digest with `MARATHON_DOWNLOAD_ROLE_ARN`; then run the health check in hosted-dev-operations.md |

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

- **Quickest:** HostedRuntime `Phase4ActivateApi=false`. The service returns to revision 5,
  which has no download role variable, and downloads answer 503 again. This keeps the current
  template, so use the procedure in hosted-dev-operations.md ("Changing a stack parameter")
  with `--use-previous-template`, the stack's own `RoleARN`, `Phase4ActivateApi` set to
  `false` and every other parameter `UsePreviousValue`. Only `ApiService` may change.
- **Remove the variable:** a reviewed HostedRuntime change that drops
  `MARATHON_DOWNLOAD_ROLE_ARN` (CDK and release template together); downloads answer 503.

## Rollback

Roll back in reverse order: HostedRuntime, then Application, then SecurityFoundation.
Deleting the role while the API still uses it only makes downloads fail, but stay in order.
Every rollback needs its own `production_aws` decision, like the deployment.

- **HostedRuntime:** switch off as above (`Phase4ActivateApi=false`). Revision 5 runs the
  P6-001 release code, which needs nothing from this release.
- **Application and SecurityFoundation:** a change set on the P6-001 release template (not
  `--use-previous-template`) with every parameter `UsePreviousValue`. Application keeps its
  execution role. SecurityFoundation has none: leave out `--role-arn`, because its
  `RoleARN` reads back as `None`.

  Start from the repository root. Set `AWS_PROFILE`, `AWS_REGION` and `T` and export
  credentials as at the top of hosted-dev-operations.md.

  ```bash
  cd infra/operations/p6-001/release
  PY=$(command -v python3 || command -v python)
  NAME=Application; CS=p5-007-rollback-application   # then SecurityFoundation, ...-securityfoundation
  STACK=$("$PY" -c "import json;print(json.load(open('release.json'))['stacks']['$NAME']['id'])")
  ROLE=$("$PY" -c "import json;r=json.load(open('release.json'))['stacks']['$NAME']['roleArn'];print('--role-arn '+r if r else '')")
  PARAMS=$("$PY" -c "import json;print(' '.join('ParameterKey=%s,UsePreviousValue=true'%k for k in json.load(open('$NAME.release.template.json')).get('Parameters',{})))")
  aws cloudformation create-change-set $T --stack-name "$STACK" --change-set-name $CS \
    --change-set-type UPDATE --template-body file://$NAME.release.template.json $ROLE \
    --capabilities CAPABILITY_NAMED_IAM ${PARAMS:+--parameters $PARAMS}
  aws cloudformation describe-change-set $T --stack-name "$STACK" --change-set-name $CS \
    --query 'Changes[].ResourceChange.[Action,LogicalResourceId,Replacement]'
  ```

  The change set must show exactly the following, and nothing else:
  - **Application:** `DemoApiRoleDefaultPolicy5BF8A044` Modify.
  - **SecurityFoundation:** `RuntimeBoundary` Modify and `DownloadRole` Remove.

  Then `execute-change-set` and `wait stack-update-complete`.
- **Boundary versions:** before a SecurityFoundation rollback, check that `RuntimeBoundary`
  has at most 4 versions (`aws iam list-policy-versions $T --policy-arn <RuntimeBoundary>`).
  The update adds one, and IAM keeps at most five. If it already has five, deleting the
  oldest non-default version must be part of that rollback decision.
- **Boundary only (emergency):** you can instead make the previous RuntimeBoundary version
  the default again (`aws iam set-default-policy-version`). The API can then no longer
  assume the role, and downloads fail. This change is made outside CloudFormation, so
  SecurityFoundation drifts from its template, and `dl preflight` stops at
  `runtime_boundary_release`. Follow it with a full SecurityFoundation rollback, or set the
  release version back as the default, before any other SecurityFoundation change.

## After the window

Record in `tasks/P5-007.yaml`: the decision reference, every change set name, the new API
revision, the image digest and the smoke-check results.
