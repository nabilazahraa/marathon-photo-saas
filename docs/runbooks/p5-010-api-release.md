# P5-010 API release: photo downloads save as named JPEG files

P5-010 changes only API code. Download links now tell the browser the photo's type and a file
name made from the photo ID (`marathon-photo-<12 hex>.jpg`), so a download saves as a photo
instead of `<random>.bin`. The infrastructure stays exactly as P5-007 left it.

The release replaces the API image and nothing else. The HostedRuntime update reuses the
live P5-007 template (UsePreviousTemplate) and changes one parameter,
`Phase4ApiImageDigest`; CloudFormation registers a new API task revision (the old one is
kept) and moves the service to it. Tooling: `infra/operations/p5-010/`. Read
[hosted-dev-operations.md](hosted-dev-operations.md) first for access and the health check.

Every step stops on the first unexpected state and prints only a fixed label. Do not retry a
failed step: read the label, then the console.

## Before the window

1. Merge the P5-010 PR. `MERGE` is its merge commit.
2. Build: run the `p5-010-release` workflow (Actions, Run workflow, branch `main`). It builds
   the API image from the run's own commit with no AWS credentials and seals it. Check that
   the run is the reviewed workflow on main, at or after the merge:

   ```bash
   RUN=<run id>; MERGE=<P5-010 merge commit>
   HEAD_SHA=$(gh api repos/nabilazahraa/marathon-photo-saas/actions/runs/$RUN --jq '
     select(.path == ".github/workflows/p5-010-release.yml" and .event == "workflow_dispatch"
       and .head_branch == "main" and .conclusion == "success") | .head_sha')
   echo "run commit: ${HEAD_SHA:-NONE}"
   test -n "$HEAD_SHA" && git fetch origin main && \
     git rev-list --first-parent refs/remotes/origin/main | grep -Fqx "$HEAD_SHA" && \
     git merge-base --is-ancestor "$MERGE" "$HEAD_SHA" && echo run-ok
   # Run in bash (zsh does not split $INPUTS). The image's inputs (apps/api/Dockerfile's
   # COPY sources and Docker ignore files; :/ is the repository root, so any directory works):
   P5007_SOURCE=58f81d70e5ac02b5826d6b82eb294b9799beae29
   INPUTS=":/apps/api/Dockerfile :/apps/api/pyproject.toml :/apps/api/uv.lock :/apps/api/src
     :/certs :/alembic.ini :/db/migrations :/docs/database :/scripts/stage3 :/.dockerignore
     :/apps/api/Dockerfile.dockerignore :/docs/exec-plans/p3-rds-bootstrap-guard-hashes.json"
   CHANGED=$(git diff --name-only "$P5007_SOURCE" "$HEAD_SHA" -- $INPUTS | paste -sd ' ' -)
   P5010="apps/api/src/marathon_api/entitlements_routes.py apps/api/src/marathon_api/storage.py"
   test "$CHANGED" = "$P5010" && \
     git diff --quiet "$P5007_SOURCE" "$MERGE^1" -- $INPUTS && \
     git diff --quiet "$MERGE" "$HEAD_SHA" -- $INPUTS :/.github/workflows/p5-010-release.yml && \
     echo provenance-ok
   ```

   Stop unless it prints both `run-ok` and `provenance-ok`. The input checks require that
   main just before the P5-010 merge (`MERGE^1`) still had exactly the deployed P5-007
   image's inputs (`58f81d70`), that the merge changed only the two P5-010 files, and that
   nothing the image or its build workflow is made from changed after the merge. So the image
   is the running P5-007 API plus this fix, and nothing that might need settings or
   infrastructure the reused P5-007 template lacks. If it fails, the other change needs its
   own release task. Base images (`python:3.13.9-slim-bookworm`, `uv:0.9.10`) are pinned by tag,
   not digest, so OS packages may differ from the P5-007 image.
3. Download the artifact and recheck it against that commit:

   ```bash
   D=infra/.tools/p5-010-artifacts; mkdir -p $D
   gh run download $RUN -n p5-010-api-$RUN -D $D
   uv run --project apps/api python infra/operations/p5-010/api_artifacts.py \
     verify --artifacts $D --source-sha "$HEAD_SHA"
   ```

   `verify` rebuilds `git archive` of `HEAD_SHA` from your own clone and requires it to equal
   the sealed source archive (`api_source_archive_binding`), then reseals the image bytes and
   requires the manifest to match (`api_manifest_binding`). That binds the source archive to
   the commit; the image is bound to the commit by the run that built it (step 2) and its
   revision label, not by comparing its contents. It prints the image digest
   (`imageManifestDigest`), config digest and source archive hash.
4. Preflight (read-only). It requires every stack on its P5-007 release template and the API
   steady, and prints the image the API runs now: the rollback target.

   ```bash
   cd infra/operations/p5-010
   eval "$(aws configure export-credentials --profile marathon-dev --format env)"
   uv run --project ../../../apps/api python api_release.py preflight
   ```

5. The owner (or Shaheer Tariq, for the hosted development stack) records one
   `production_aws` decision. It names this checklist, the run ID, `HEAD_SHA`, the new image
   digest, the current image digest (rollback target) and a reference (`P5-010-...`).
6. Write the private record `infra/.tools/p5-010-record.json` (never committed):

   ```json
   {"reference": "P5-010-...", "sourceSha": "<HEAD_SHA>",
    "sourceArchiveSha256": "<sourceArchiveSha256>",
    "imageDigest": "<imageManifestDigest>", "imageConfigDigest": "<imageConfigDigest>",
    "previousImageDigest": "<currentImageDigest from preflight>"}
   ```

## Release

From `infra/operations/p5-010`, with fresh exported credentials before each step:

```bash
cd infra/operations/p5-010
R=../../.tools/p5-010-record.json
eval "$(aws configure export-credentials --profile marathon-dev --format env)"
```

1. `uv run --project ../../../apps/api python api_release.py --record "$R" publish-api --artifacts ../../.tools/p5-010-artifacts`
   rechecks the artifact (as in step 3) and the record, then uploads the exact image bytes
   under the immutable tag `p5-010-api-<commit>`. It prints `apiPublished`.
2. `... --record "$R" changeset` creates the HostedRuntime change set and prints its changes.
   Continue only if it lists exactly `ApiTask` (Modify, replacement True) and `ApiService`
   (Modify), with `unexpected` and `missing` empty. It prints the next command.
3. `... --record "$R" execute p5-010-api-XXXXXXXX` (needs 600 s of credentials) rechecks the
   change set (unchanged template, only the image parameter differs, expected changes only),
   executes it and waits. It reads back `UPDATE_COMPLETE`, the unchanged template, the new
   image on a new task revision, one completed deployment and the download role setting.
   If credentials run out while waiting: refresh, then `... --record "$R" wait`.
   If the update fails (CloudFormation rolls the stack back), every later step stops with
   `stack_not_stable` or `api_not_on_source`. Record the failure and the stack events; do not
   retry. Any tool change or new attempt needs a new decision.
4. Health check (hosted-dev-operations.md): `/health/live`, `/health/ready` and the website
   home page answer 200.

## Smoke check (synthetic or test data only)

1. Sign in as the test participant, open "Your orders" and click Download on a photo you own.
   The browser saves `marathon-photo-<12 hex>.jpg`, which opens as a photo.
2. The P5-007 and P5-008 checks still hold: the link stops working after two minutes, and a
   photo the participant does not own is refused (see the P5-008 runbook's smoke steps).
3. API logs show no `AccessDenied` and no 5xx.

Record the results in `tasks/P5-010.yaml`. Never record links, object keys, addresses or
participant data.

## Rollback

Moves the API back to the image in the record's `previousImageDigest` (the P5-007 image),
with the same checks. It needs its own `production_aws` decision.

```bash
cd infra/operations/p5-010
R=../../.tools/p5-010-record.json
eval "$(aws configure export-credentials --profile marathon-dev --format env)"
uv run --project ../../../apps/api python api_release.py --record "$R" changeset --rollback
# Only if it lists exactly ApiTask and ApiService (unexpected and missing empty):
uv run --project ../../../apps/api python api_release.py --record "$R" execute --rollback p5-010-rollback-XXXXXXXX
# If credentials ran out while waiting: refresh, then
uv run --project ../../../apps/api python api_release.py --record "$R" wait --rollback
```

Then run the health check.
