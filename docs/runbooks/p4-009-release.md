# P4-009 release: roster editing (API image, then website)

P4-009 lets organizers re-import a roster CSV that repeats runners (it updates them instead of
failing), add one runner by hand, and see the roster in bib order with a search. It changes
API code and website code only: no stack, template, database or migration change.

It ships in two releases, **API first, then the website**:
- The website's new import button sends the API's preview token. Against the old API the
  page shows no import button, so imports fail closed.
- The old website works with the new API, with one gap. Its roster page shows the plain
  "Import N rows" button and sends no preview token. A re-import that repeats runners then
  commits their email changes and withdrawals with no confirmation and no stale-roster check.
- So run release 2 straight after release 1 is healthy, and hold organizer roster imports
  between them. The hosted development stack has test data only.
- Rollback goes API first, then the website. With the old API the new page offers no import,
  so nothing is committed without a preview in between.

Both use the reviewed release tools, which name P4-009 as one of their releases:
- **API:** `infra/operations/p5-010/api_release.py`, the P5-010 tool. It publishes a new API
  image on the live P5-007 template, changing only `Phase4ApiImageDigest`. With a
  `P4-009-...` reference, its tag and change sets are named `p4-009-...`.
- **Website:** `infra/operations/p5-008/frontend_release.py`, the P5-008 tool. It deploys a
  prebuilt ZIP to the existing Amplify app.

Read [hosted-dev-operations.md](hosted-dev-operations.md) first for access, the IPv6 stall and
the health check. Every step stops on the first unexpected state and prints only a fixed
label. Do not retry a failed step: read the label, then the console.

## Before the window

Run in bash (zsh does not split `$INPUTS`).

1. **Fix the commits.**
   - `MERGE` is the P4-009 merge commit `fa9d3de`.
   - The deployed API image was built from `e037960` (the P5-010 release, task revision 7).
   - The deployed website from `ac772e4` (the P5-008 release, deployment `9d5rqiwt7d`).
2. **Build both artifacts.** Run the `p5-010-release` and `p5-008-release` workflows (Actions,
   Run workflow, branch `main`). Each builds from its run's own commit with no AWS credentials
   and seals it. Then check both runs:

   ```bash
   MERGE=fa9d3de8a847d218a6a3354ab078f37c58fc5869
   IMAGE_SOURCE=e037960cc6e2f3af07e50f09a8880d8f90483897
   WEB_DEPLOYED=ac772e49d12a61913c54efc14bd17a7dfb93b2fc
   API_RUN=<p5-010-release run id>; WEB_RUN=<p5-008-release run id>
   run_commit() {  # the run's commit, only for the named workflow, manual, on main, green
     gh api repos/nabilazahraa/marathon-photo-saas/actions/runs/$1 --jq "
       select(.path == \".github/workflows/$2\" and .event == \"workflow_dispatch\"
         and .head_branch == \"main\" and .conclusion == \"success\") | .head_sha"
   }
   API_SHA=$(run_commit $API_RUN p5-010-release.yml); WEB_SHA=$(run_commit $WEB_RUN p5-008-release.yml)
   echo "api: ${API_SHA:-NONE} web: ${WEB_SHA:-NONE}"
   git fetch origin main
   on_main() { git rev-list --first-parent refs/remotes/origin/main | grep -Fqx "$1" && \
     git merge-base --is-ancestor "$MERGE" "$1"; }
   INPUTS=":/apps/api/Dockerfile :/apps/api/pyproject.toml :/apps/api/uv.lock :/apps/api/src
     :/certs :/alembic.ini :/db/migrations :/docs/database :/scripts/stage3 :/.dockerignore
     :/apps/api/Dockerfile.dockerignore :/docs/exec-plans/p3-rds-bootstrap-guard-hashes.json"
   P4009_API="apps/api/src/marathon_api/roster.py apps/api/src/marathon_api/routers/privacy_staff.py
     apps/api/src/marathon_api/routers/roster.py apps/api/src/marathon_api/schemas.py"
   P4009_WEB="apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/actions.ts
     apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/roster/page.tsx
     apps/web/src/lib/notices.ts apps/web/src/lib/roster.ts apps/web/src/lib/types.ts"
   # The website build's inputs: the app (not its tests), the build workflow and the tools
   # that seal it (they run from the run's own commit).
   WEB_INPUTS=":(top)apps/web :(top,exclude)apps/web/tests :(top).github/workflows/p5-008-release.yml
     :(top)infra/operations/p5-008/frontend_release.py :(top)infra/operations/p6-001/phase4_publish.py"
   words() { printf '%s' "$1" | tr -s ' \n' '\n' | sort | paste -sd ' ' -; }  # no globbing
   test -n "$API_SHA" && on_main "$API_SHA" && \
     test "$(git diff --name-only "$IMAGE_SOURCE" "$API_SHA" -- $INPUTS | sort | paste -sd ' ' -)" \
       = "$(words "$P4009_API")" && \
     git diff --quiet "$IMAGE_SOURCE" "$MERGE^1" -- $INPUTS && \
     git diff --quiet "$MERGE" "$API_SHA" -- $INPUTS :/.github/workflows/p5-010-release.yml && \
     echo api-provenance-ok
   test -n "$WEB_SHA" && on_main "$WEB_SHA" && \
     test "$(git diff --name-only "$WEB_DEPLOYED" "$WEB_SHA" -- $WEB_INPUTS | sort | paste -sd ' ' -)" \
       = "$(words "$P4009_WEB")" && \
     git diff --quiet "$WEB_DEPLOYED" "$MERGE^1" -- $WEB_INPUTS && \
     git diff --quiet "$MERGE" "$WEB_SHA" -- $WEB_INPUTS && \
     echo web-provenance-ok
   ```

   Stop unless it prints both `api-provenance-ok` and `web-provenance-ok`.
   - **What the API check proves.** The image's inputs differ from the deployed image's
     (`e037960`) in exactly the four P4-009 API files. Main just before the merge still had
     the deployed image's inputs, and nothing the image or its build workflow is made from
     changed after the merge. So the image is the running API plus P4-009, with nothing that
     might need settings or infrastructure the P5-007 template lacks.
   - **What the website check proves.** The website's build inputs (the app except its
     tests, its build workflow and the sealing tools) differ from the deployed website's
     (`ac772e4`) in exactly the P4-009 web files. Main just before the merge still had the
     deployed inputs, and nothing changed after the merge.
   - **Build from the merge commit, before the release-path PR merges.** Start both runs
     while main is still at `fa9d3de`. A website build run after the release-path change
     (PR #134) merged fails the last check, because `frontend_release.py` changed after the
     merge. The runs for this release were started that way: `p5-010-release` 48692234657
     and `p5-008-release` 48692238586, both at `fa9d3de`.
   - **Then release from main after the merge.** Verify, publish and deploy with the tools
     on main once PR #134 has merged: at `fa9d3de` both tools still refuse `P4-009-...`
     references.
   - **If either check fails,** the other change needs its own release review.
   - **Base images** are pinned by tag, not digest.
3. **Download and recheck both artifacts** against their commits:

   ```bash
   A=infra/.tools/p4-009-api-artifacts; W=infra/.tools/p4-009-web-artifacts; mkdir -p $A $W
   gh run download $API_RUN -n p5-010-api-$API_RUN -D $A
   gh run download $WEB_RUN -n p5-008-frontend-$WEB_RUN -D $W
   uv run --project apps/api python infra/operations/p5-010/api_artifacts.py \
     verify --artifacts $A --source-sha "$API_SHA"
   uv run --project apps/api python infra/operations/p5-008/frontend_release.py \
     verify --artifacts $W --source-sha "$WEB_SHA"
   ```

   The API `verify` rebuilds `git archive` of `API_SHA` from your clone, requires it to equal
   the sealed source archive, and reseals the image bytes. It prints `imageManifestDigest`,
   `imageConfigDigest` and `sourceArchiveSha256`. The website `verify` refuses another
   commit or changed bytes. It prints the archive and deployment ZIP hashes.
4. **Write down both rollback targets** (read-only).
   - **API:** the image the API runs now. `preflight` requires every stack on its P5-007
     release template and the API steady, and prints `currentImageDigest`:

     ```bash
     cd "$(git rev-parse --show-toplevel)/infra/operations/p5-010"
     eval "$(aws configure export-credentials --profile marathon-dev --format env)"
     uv run --project ../../../apps/api python api_release.py preflight
     ```

     Stop unless `currentImageDigest` is the P5-010 image built from `e037960`:
     `sha256:94b3ff77b7a903554085687932c92876f32def348b6b05450440e3955ffa5e0c`
     (tasks/P5-010.yaml, deployment). Otherwise the provenance baseline above is not what
     runs.
   - **Website:** the deployment the `production` alias routes to now (`$B/aliases` in
     hosted-dev-operations.md, or the Amplify console). Stop unless it routes 100% to
     `9d5rqiwt7d`, the P5-008 deployment built from `ac772e4` (tasks/P5-008.yaml).
5. **Decisions.** nabilazahraa or Shaheer Tariq records one `production_aws` decision for
   each release: the API, then the website (one decision per deployment, fast-track rule).
   Each names this checklist, its run ID and commit, its digests or hashes, its rollback
   target, and its own reference (`P4-009-...`).
6. **Write the private records** (never committed):

   ```json
   // infra/.tools/p4-009-api-record.json
   {"reference": "P4-009-...", "sourceSha": "<API_SHA>",
    "sourceArchiveSha256": "<sourceArchiveSha256>",
    "imageDigest": "<imageManifestDigest>", "imageConfigDigest": "<imageConfigDigest>",
    "previousImageDigest": "<currentImageDigest from preflight>"}
   // infra/.tools/p4-009-web-record.json
   {"reference": "P4-009-...", "sourceSha": "<WEB_SHA>",
    "frontendArchiveSha256": "<archiveSha256>", "frontendZipSha256": "<deploymentZipSha256>"}
   ```

## Release 1: API

From `infra/operations/p5-010`, with fresh exported credentials before each step:

```bash
cd "$(git rev-parse --show-toplevel)/infra/operations/p5-010"
R=../../.tools/p4-009-api-record.json
eval "$(aws configure export-credentials --profile marathon-dev --format env)"
```

1. **Publish.** `uv run --project ../../../apps/api python api_release.py --record "$R" publish-api --artifacts ../../.tools/p4-009-api-artifacts`
   - Rechecks the artifact and the record, then uploads the exact image bytes under the
     immutable tag `p4-009-api-<commit>`. It prints `apiPublished`.
   - **If it stops part way** (for P5-010 a network error, `ConnectionClosedError`, cut a
     layer upload): stop. Check the registry read-only: which blobs are present, and
     whether a `p4-009-api-` tag exists (if it does, its digest must equal `imageDigest`).
     Report it to whoever made the decision. A second attempt needs their explicit
     go-ahead, recorded with the release. A publish that finishes reuses the blobs already
     uploaded (a cut layer is sent again in full), and the tag is written only after every
     blob is present.
2. **Change set.** `... --record "$R" changeset`
   - Continue only if it lists exactly `ApiTask` (Modify, replacement True) and `ApiService`
     (Modify), with `unexpected` and `missing` empty. It prints the next command.
3. **Execute.** `... --record "$R" execute p4-009-api-XXXXXXXX` (needs 600 s of credentials).
   - Rechecks the change set, executes it and waits.
   - Reads back `UPDATE_COMPLETE`, the unchanged template and the new image on a new task
     revision.
   - **If credentials run out while waiting:** refresh, then `... --record "$R" wait`.
   - **If the update fails** (CloudFormation rolls the stack back): every later step stops
     with `stack_not_stable` or `api_not_on_source`. Record the failure and the stack events;
     do not retry. Any tool change or new attempt needs a new decision.
4. **Health check.** `/health/live`, `/health/ready` and the website home page answer 200.
   The current website keeps working against the new API.

## Release 2: website (straight after release 1 is healthy)

Hold organizer roster imports until it is live (see the top of this page).

```bash
cd "$(git rev-parse --show-toplevel)/infra/operations/p5-008"
eval "$(aws configure export-credentials --profile marathon-dev --format env)"
uv run --project ../../../apps/api python frontend_release.py \
  --record ../../.tools/p4-009-web-record.json publish --artifacts ../../.tools/p4-009-web-artifacts
```

- **What it does:** prints `frontendDeploymentCreated` and the deployment ID.
- **If it stops with `operation_failed` and an `amplify.*` operation** (for P5-008 it was
  `amplify.publish` `CliExitError`: the Gen3 CLI gives each upload attempt about 10 seconds),
  nothing has changed. Check the hash of the `frontend-deploy.zip` it wrote next to the
  artifacts (it must equal `frontendZipSha256`). Then deploy that file through the Amplify
  console (Create deployment, "My file contains built assets", environment `production`), as
  for P5-008.
- **Then:**
  1. Wait for `SUCCEEDED`.
  2. Check that the `production` alias routes 100% to it.
  3. Run the health check.

## Smoke check (synthetic data only: `.invalid` emails, a test event)

The one exception is the SES sandbox recipient in step 2. Write every smoke CSV outside the
repository (for example under `/tmp`), and delete them afterwards.

On the test event's Roster tab, as its owner:
1. **First import.** Import a CSV with four runners, with names and races. Commit it: they
   appear in bib order (numeric bibs by value, then other bibs, `a2` before `B1`).
2. **Re-import, the protected part.** Give runner B, in the first CSV, the one recipient
   the hosted SES sandbox accepts (see the P6-001 checklist; never record it). Sign in as
   B in another browser first, and request one more sign-in code without using it. Then
   import a CSV with only `bib,email,status` columns that repeats three of the runners (B
   with a new email, C as `withdrawn`, D unchanged) plus a new runner.
   - The check shows 1 new, 2 changed, 1 email change and 1 active runner withdrawn. The
     import button asks for confirmation naming both.
   - After import there is no "duplicate" failure. B has the new email and C is withdrawn.
     All three keep their names and races (the file had no such columns), and D is unchanged.
   - The participant signed in as B is signed out, and the unused code no longer works.
     The import itself sends no email.
3. **Stale check.** Import the same file again (nothing changes, 0 changed). Before clicking
   Import, correct one of its runners' email with "Correct email".
   - Clicking Import shows that the roster changed, and nothing is imported.
   - Check the file again: the new check shows the email change and asks for confirmation.
4. **Add a runner.** Add one by hand: it appears, found by its bib. Adding the same bib
   again is refused.
5. **Search and paging.** Import a synthetic CSV of 150 runners, for example:

   ```bash
   { echo bib,email,status,display_name
     for n in $(seq 1001 1150); do echo "$n,smoke$n@example.invalid,active,Smoke $n"; done
   } > /tmp/smoke-roster.csv   # outside the repository
   ```

   - Search `smoke1` (150 matching emails): "Next page" keeps the search and lists the rest in
     bib order.
   - Search by part of a name and part of an email.
6. **Access.** A photographer of the event cannot open the Roster tab.
7. **Logs.** API logs show no 5xx.

A privacy-deleted runner's bib being refused is covered by the hosted CI tests
(`test_deleted_registration_never_reimported`). Record the results in `tasks/P4-009.yaml`.
Never record links, addresses or participant data.

## Rollback (API first, then the website)

Each step needs its own `production_aws` decision.
1. **API.** Run the following, then the health check. With the old API, the new website
   shows no import button.

   ```bash
   cd "$(git rev-parse --show-toplevel)/infra/operations/p5-010"
   R=../../.tools/p4-009-api-record.json
   eval "$(aws configure export-credentials --profile marathon-dev --format env)"
   uv run --project ../../../apps/api python api_release.py --record "$R" changeset --rollback
   # Only if it lists exactly ApiTask and ApiService (unexpected and missing empty):
   uv run --project ../../../apps/api python api_release.py --record "$R" execute --rollback p4-009-rollback-XXXXXXXX
   uv run --project ../../../apps/api python api_release.py --record "$R" wait --rollback   # only if credentials ran out
   ```

2. **Website.** Route the `production` alias back to the deployment written down in step 4,
   all at once, then run the health check.

Between the two steps the new website runs against the old API: it offers no import, its
search is ignored (the old API lists every runner) and "Add a runner" is refused.

## Follow-up: website fix release (import confirm)

The first smoke check found a website defect: Import sent its preview token inside the
request path, the website's API client refuses a path with a query string, and the page
showed "Something went wrong". No request reached the API and nothing was imported. The
fix changes three website files and no API code, so only the website is released again.

1. **Build after the fix merges.** Run `p5-008-release` on `main` (Actions, Run workflow),
   then check the run and its inputs in bash:

   ```bash
   WEB_LIVE=fa9d3de8a847d218a6a3354ab078f37c58fc5869   # deployment bh9m68e8j8
   TOOLS=76c27ca                                       # the release-path merge (PR #134)
   FIX_MERGE=<the fix PR's merge commit>; WEB_RUN=<p5-008-release run id>
   # run_commit, words and WEB_INPUTS as in "Before the window", step 2
   WEB_SHA=$(run_commit $WEB_RUN p5-008-release.yml); echo "web: ${WEB_SHA:-NONE}"
   git fetch origin main
   FIX_WEB="apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/actions.ts
     apps/web/src/lib/api-client.ts apps/web/src/lib/roster.ts
     infra/operations/p5-008/frontend_release.py"
   APPROVED=<the fix PR's approved head>
   test -n "$WEB_SHA" && \
     git rev-list --first-parent refs/remotes/origin/main | grep -Fqx "$WEB_SHA" && \
     git merge-base --is-ancestor "$FIX_MERGE" "$WEB_SHA" && \
     test "$(git diff --name-only "$WEB_LIVE" "$WEB_SHA" -- $WEB_INPUTS | sort | paste -sd ' ' -)" \
       = "$(words "$FIX_WEB")" && \
     git diff --quiet "$TOOLS" "$WEB_SHA" -- :/infra/operations/p5-008/frontend_release.py && \
     git diff --quiet "$APPROVED" "$WEB_SHA" -- $WEB_INPUTS && \
     git diff --quiet "$WEB_LIVE" "$FIX_MERGE^1" -- $WEB_INPUTS \
       ':(top,exclude)infra/operations/p5-008/frontend_release.py' && \
     git diff --quiet "$FIX_MERGE" "$WEB_SHA" -- $WEB_INPUTS && \
     echo web-fix-provenance-ok
   ```

   Stop unless it prints `web-fix-provenance-ok`. It proves the build is the live website
   (`fa9d3de`) plus exactly the three fix files, with the content of the approved head,
   sealed by the release tool as reviewed in PR #134, with nothing else changed before or
   after the fix merged.
2. **Download and verify** the artifact as in "Before the window", step 3 (website lines).
3. **Rollback target** (read-only): stop unless the `production` alias routes 100% to
   `bh9m68e8j8`. The API is not touched: it stays on task revision 8.
4. **Decision and record.** One `production_aws` decision (`P4-009-...`) naming the run,
   commit, hashes and rollback target; then the private `p4-009-web-record.json`.
5. **Publish** as in "Release 2: website", including the console upload if the CLI stalls.
6. **Smoke check.** Run the whole smoke check above. Every Import failed before the fix,
   starting with step 1.
