# P5-008 download buttons: website release checklist

After a participant pays, the orders page (`/participant/orders`, "Your downloads") lists each
photo they own with its thumbnail and a Download button. "All my photos" covers every photo
in their gallery. Each click asks the API for a new two-minute link to the original (P5-003
and P5-007), and the API checks ownership again every time. Only the website changes: no
stack, API, database or migration change.

The hosted website is an Amplify Gen3 app (`marathon-photo-dev-web`, environment and alias
`production`) deployed from a prebuilt build. Tooling: `infra/operations/p5-008/frontend_release.py`,
which reuses the reviewed P6-001 publisher. Read [hosted-dev-operations.md](hosted-dev-operations.md)
first for access, the IPv6 stall and the health check.

## Before the window

1. Merge the P5-008 PR. `MERGE` is its merge commit.
2. Build: run the `p5-008-release` workflow (Actions, Run workflow, branch `main`). It builds
   the web app from the run's own commit and seals it. Then check that the run is the
   reviewed workflow on main, at or after the merge:

   ```bash
   RUN=<run id>; MERGE=<P5-008 merge commit>
   HEAD_SHA=$(gh api repos/nabilazahraa/marathon-photo-saas/actions/runs/$RUN --jq '
     select(.path == ".github/workflows/p5-008-release.yml" and .event == "workflow_dispatch"
       and .head_branch == "main" and .conclusion == "success") | .head_sha')
   echo "run commit: ${HEAD_SHA:-NONE}"
   test -n "$HEAD_SHA" && git fetch origin main && \
     git rev-list --first-parent refs/remotes/origin/main | grep -Fqx "$HEAD_SHA" && \
     git merge-base --is-ancestor "$MERGE" "$HEAD_SHA" && echo provenance-ok
   ```

   Stop unless it prints `provenance-ok`. The website is built from this commit, which is in
   main's own history, so everything in it has been through review.
3. Download the artifact and recheck it:

   ```bash
   D=infra/.tools/p5-008-artifacts; mkdir -p $D
   gh run download $RUN -n p5-008-frontend-$RUN -D $D
   uv run --project apps/api python infra/operations/p5-008/frontend_release.py \
     verify --artifacts $D --source-sha "$HEAD_SHA"
   ```

   `verify` refuses a manifest for any other commit (`frontend_source_sha`) and any bytes
   that differ from the seal. It prints the archive and deployment ZIP hashes.
4. Write down the deployment the `production` alias routes to now (the rollback target),
   with the signed request in hosted-dev-operations.md (`$B/aliases`) or the Amplify console.
5. The owner (or Shaheer Tariq, for the hosted development stack) records one
   `production_aws` decision. It names this checklist, the run ID, `HEAD_SHA`, the archive
   and deployment ZIP hashes, the current deployment (rollback target) and a reference
   (`P5-008-...`).
6. Write the private record `infra/.tools/p5-008-record.json` (never committed):

   ```json
   {"reference": "P5-008-...", "sourceSha": "<HEAD_SHA>",
    "frontendArchiveSha256": "<archiveSha256>", "frontendZipSha256": "<deploymentZipSha256>"}
   ```

## Publish

```bash
cd infra/operations/p5-008
eval "$(aws configure export-credentials --profile marathon-dev --format env)"
uv run --project ../../../apps/api python frontend_release.py \
  --record ../../.tools/p5-008-record.json publish --artifacts ../../.tools/p5-008-artifacts
```

It rechecks the archive against the seal and the record, then deploys the exact ZIP to the
existing app and environment. It prints `frontendDeploymentCreated` and the deployment ID.
Stop at the first failure and do not retry. If it reports `operation_failed` with an
`amplify.*` operation and `ProcessTimeout`, the Gen3 CLI stalled over IPv6. Check the hash
of the `frontend-deploy.zip` it wrote next to the artifacts (it must equal
`frontendZipSha256`), then deploy that file with IPv6 off or through the Amplify console, as
in the P6-001 checklist.

Then:
1. Wait until the deployment is `SUCCEEDED`. The `production` alias must route 100% to it
   (`$B/aliases`). If it does not, route it all at once as in hosted-dev-operations.md
   ("Web deployment").
2. Run the health check in hosted-dev-operations.md.

## Smoke check (synthetic or test data only)

1. Sign in as the test participant and open "Your orders". An owner of "all my photos" sees
   a thumbnail and a Download button for every gallery photo.
2. Download one: the original downloads, without a watermark.
3. After two minutes the same link no longer works: in the browser's downloads list, copy
   the download's address (record nothing), wait two minutes and open it; S3 refuses it.
   Clicking Download again works.
4. The P5-007 checks: a photo the participant does not own, or one from another event, is
   refused. In the browser's developer tools, change one Download form's hidden `photoId`
   to such a photo's ID and click it: the page shows an error and nothing downloads (the API
   answers 404). API logs show no `AccessDenied` and no 5xx.

Record the results in `tasks/P5-008.yaml` and `tasks/P5-007.yaml`. Never record links,
object keys, addresses or participant data.

## Rollback

Route the `production` alias back to the deployment written down in step 4, all at once, then
run the health check. This needs its own `production_aws` decision.
