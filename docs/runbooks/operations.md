# Operations: deploy, roll back, restore, recover

The hosted development stack (account 089296488629, us-east-1). Task P6-002. For reading the
stack's components and changing a stack parameter by hand, see
[hosted-dev-operations.md](hosted-dev-operations.md).

Every change to AWS needs a recorded `production_aws` decision (AGENTS.md). For a deploy
through the pipeline, approving the run in the GitHub `hosted-dev` environment **is** that
decision (owner decision, nabilazahraa, 11 December 2026). Everything else in this runbook
needs its own decision, recorded in the task or PR. Production is not covered here (P6-006).

## 1. Deploy

The pipeline is `.github/workflows/deploy.yml`; its tool is `infra/operations/p6-002/deploy.py`.

| When | What runs | AWS access |
| --- | --- | --- |
| Pull request | Deploy tool checks; build of the API image, worker package and website | None |
| Merge to `main` | Build and seal all three from the merge commit, then the `deploy` job **waits** | None until approved |
| Approval in `hosted-dev` | Plan, API, health, worker, health, website, health; automatic rollback on failure | Deploy role through OIDC, 2 hours |

**To deploy:** GitHub → Actions → the `deploy` run for the merge → *Review deployments* →
tick `hosted-dev` → *Approve and deploy*. nabilazahraa or Shaheer Tariq may approve (owner
decision, 7 December 2026). Before approving, check that the run's commit is the merge you
expect and its `checks`, `api`, `worker` and `web` jobs are green.

- Only the newest commit on `main` deploys (unless `allow_older` is set on a manual run), so
  neither the API nor the website can move backwards. If several merges wait, reject the
  older runs and approve the newest; an older run approved later refuses with
  `not_newest_main_use_allow_older`.
- A merge that changes only `tasks/`, root Markdown files or `docs/` (except `docs/database`
  and the bootstrap guard hashes, which the API image copies) starts no run. To deploy anyway,
  use a manual run. If such a merge lands while an earlier run waits for approval, that run is
  no longer the newest main commit and stops with `not_newest_main_use_allow_older`: reject it
  and start a manual run with an empty `source_sha` (it deploys main's tip, which has the same
  deploy inputs).
- Only one deployment runs at a time (concurrency group `hosted-dev-deploy`). How GitHub
  queues runs that wait for approval is to be confirmed on the first runs; record it here.
- If you do not approve, nothing happens. An unapproved run expires after 30 days.
- "Re-run failed jobs" on a failed `deploy` job reuses the run's build artifacts.
- The role session lasts 2 hours. The tool starts the API or website step only if that step
  and a full rollback still fit (`too_little_session_time_*` otherwise; nothing changed).
- The API is updated only when its build inputs changed since the running image
  (`API_INPUTS` in the tool); the website is deployed every time.
- **The worker** (the photo worker and the upload cleanup, both Lambda functions of
  `MarathonPhotoDevProcessing`, one package) is built on every run, twice, and must come out
  byte-identical. Its ZIP is uploaded to the CDK assets bucket as
  `p6-002-worker/<SHA-256>.zip` (upload first with `If-None-Match`, never over an existing
  object; an existing object with that name is reused only if its size and SHA-256 checksum
  match, so an object stored without a checksum is refused). The pipeline roles can write and
  read only under `p6-002-worker/`, never CDK's own assets. If that name differs from the stack's `WorkerPackageKey`, the
  tool moves only that parameter with a `deploy-worker-*` change set run by the
  `MarathonPhotoDev-WorkerDeployExecution` role (it can change only those two functions'
  code), then reads back that both functions run the new code. The worker moves after the API
  (and its migrations) and before the website. Added 15 December 2026 after worker changes
  merged on 12 December never reached the functions (owner decision, nabilazahraa).
- The run summary shows the result: the plan, the old and new API image and website
  deployment, and any rollback.

**The pipeline refuses, and changes nothing, when:**

| Label | Meaning | Do |
| --- | --- | --- |
| `existing_migration_changed`, `migration_path`, `migration_module_required`, `migration_spec_*` (incl. `*_twice`), `migration_graph_binding`, `single_migration_head_required` | A migration change the pipeline does not accept: an edited existing file, an unknown file, a spec without its module, a missing or invalid spec, an object named in two specs, a non-linear history | Section 3; fix in a reviewed PR |
| `live_tree`, `live_head_binding` | The running image's commit or its migration head cannot be read from this checkout | Ask the owner; the running image came from outside the pipeline |
| `migrations_deploy_from_the_newest_main_only`, `older_schema_refused` | A manual run of an older commit that would add or cross migrations | Deploy the newest main commit |
| `processing_not_quiet_retry_later` | Photo processing is busy, and a migration needs it idle | Pause uploads, wait, re-run |
| `not_newest_main_use_allow_older` | A newer commit is on main | Approve the newest run instead |
| `older_than_live_use_allow_older` | The commit is older than the running API | Use a manual run with `allow_older` (section 2) |
| `source_not_on_main` | Not a commit on main's first-parent history | Deploy a merge commit on main |
| `live_api_source_unknown` | The running image has no tag that names its commit | Ask the owner; the image came from outside the release tools |
| `stack_not_stable` | A stack is mid-update or failed outside a clean rollback | Wait, or inspect it in the console; `UPDATE_ROLLBACK_COMPLETE` after a failed deploy is fine |
| `base_template_*`, `live_parameters` | A stack no longer runs its reviewed release template (`infra/operations/branding-cleanup/release`: the P6-010 templates with the API allowed to delete replaced event logos and covers) | An infrastructure change happened; update the release in a reviewed PR first. Right after the branding cleanup PR merges, SecurityFoundation and Application must already run its templates ([branding-cleanup.md](branding-cleanup.md)); HostedRuntime must run the P6-010 template (the P6-009 one is no longer accepted) |
| `hosted_runtime_switch_pending` | An API change while HostedRuntime runs a previous template that a release lets only the operator apply | Not reachable with the branding cleanup release (HostedRuntime has no previous template). For a future release: apply its HostedRuntime with its operator tool first, then rerun |
| `api_not_active` | `Phase4ActivateApi` is false: a run stopped between its dormant and activation steps (section 3, "Stuck dormant") | Recover as in section 3 before any new run |
| `migration_needs_new_image` | The commit adds migrations but builds the image that is already running | Ask the owner; the build is not reproducible from this commit |
| `change_set_not_as_expected` | The image update would change more than the API task and service (or, for a dormant step, would move the service) | Inspect the change set in the console; do not execute it |
| `processing_release_pending_use_attended_release` | The worker changes, but `MarathonPhotoDevProcessing` does not run the reviewed Processing release template named in `infra/operations/p6-002/worker.json` (an infrastructure change for the worker, such as a new permission, is waiting) | Apply that Processing release as an attended step under its own decision (as on 15 December 2026, see P6-002 record), then rerun. The pipeline never changes the template |
| `worker_source_binding`, `worker_manifest_binding`, `existing_worker_package_differs` | The worker package does not match its seal for this commit, or another object already has its name | Ask the owner; do not delete the object |
| `worker_change_set_*`, `change_set_template`, `change_set_parameter_value` (worker) | The worker change set would change more than the two functions' code | Inspect it in the console; do not execute it |
| `worker_package_upload` | The package upload failed for another reason than an existing object (for example access denied) | Check the role stack is updated (section 9.6b); rerun |
| `worker_functions_differ`, `live_worker_key`, `worker_not_on_source` | The two functions run different code, or the stack's package key is not a pipeline-style name | An attended change happened; ask the owner, apply the Processing release (section 9.6a) |
| `worker_stack_busy` (rollback) | The Processing stack stayed mid-update during a rollback | Wait; if it ends `UPDATE_ROLLBACK_FAILED`, continue the rollback in the console (skip no resources) and redeploy the previous run |

Infrastructure changes (new stacks, roles, settings, SES) are never made by the pipeline.
They stay attended steps with their own decisions.

## 2. Roll back

**Automatic.** If health fails after the API or website update, or a step fails after
something changed, the tool moves the website alias back to the previous deployment (after
waiting for a still-running new deployment to finish, because Amplify would otherwise route
to it when it does), the worker back to the previous package (`previousWorkerPackageKey`)
and the API back to the previous image, checks health and fails the run. A change set that
fails its checks is deleted and nothing moves.

**A new API image that keeps crashing** is the one case the pipeline cannot undo by itself:
the ECS service has no deployment circuit breaker, so the HostedRuntime update stays
`UPDATE_IN_PROGRESS` (CloudFormation waits hours for the service to stabilise). The run
fails with `stack_update_deadline` and its rollback with `stack_not_stable`. Then, with your
own identity and a recorded decision:
`aws cloudformation cancel-update-stack --stack-name MarathonPhotoDevHostedRuntime`
(CloudFormation returns the stack and the service to the previous image), wait for
`UPDATE_ROLLBACK_COMPLETE`, run health. The deploy role cannot cancel updates. The summary's `rolledBack`
says what was restored. A failed CloudFormation update rolls itself back.

**On request** (a problem found later): Actions → `deploy` → *Run workflow* on `main`, with
`source_sha` = the last good main commit and `allow_older` ticked. It rebuilds that commit and
deploys it with the same approval. It refuses if migrations changed in between (the database
is forward-only).

**If GitHub or the pipeline is unavailable:**

- Worker: an UPDATE change set on `MarathonPhotoDevProcessing` with the previous template
  and only `WorkerPackageKey` set to the summary's `previousWorkerPackageKey` (every other
  parameter `UsePreviousValue`, `CAPABILITY_NAMED_IAM`), under a recorded decision; check it
  lists only the two functions' `Code.S3Key` before executing.

- Website: in the Amplify console route the `production` alias 100% to the previous
  deployment ID (the summary's `previousWebDeployment`), or `update-alias-routing` as in
  [hosted-dev-operations.md](hosted-dev-operations.md#web-deployment).
- API: `infra/operations/p5-010/api_release.py` with a private record whose
  `previousImageDigest` is the image to return to ([p5-010-api-release.md](p5-010-api-release.md)),
  under a recorded decision.

## 3. Database migrations

Migrations run from the pipeline (P6-002 part 2; owner decision, 11 December 2026: a starter
in AWS runs them, so the deploy job never handles the database password). They are
forward-only. **Trust:** the starter runs the image the approved deploy job pushed, so
approving a `hosted-dev` run is trusting it at the database master level (owner decision,
11 December 2026). Review migrations and the deploy job like that.

**Writing one.** In the same PR, add:
- `db/migrations/NNNN_name.sql` and `db/migrations/versions/NNNN_name.py` (as before), with
  `EXPECTED_HEAD` in `apps/api/src/marathon_api/initialize_hosted.py` moved to `NNNN`;
- `db/migrations/specs/NNNN.json`, reviewed with the SQL:

  ```json
  {"revision": "NNNN", "newRoles": [], "definers": [], "newTables": [], "definerFunctions": {}}
  ```

  `newRoles`: NOLOGIN definers it creates. `definers`: existing definers that receive objects
  (the bootstrap must hold ADMIN on them, as for 0029/0024). `newTables`: new `marathon`
  tables (must have forced RLS and be owned by `marathon_schema_owner`).
  `definerFunctions`: `"marathon.f(argtypes)": "owner"` for each SECURITY DEFINER function
  (no EXECUTE for PUBLIC).

The migration must be **additive**: the old API keeps running on the migrated database until
the new one takes over, and after a failed deploy. Existing migration files and
`alembic.ini` never change (the pipeline refuses). A migration that grants another definer's
existing function (the old core's "function-owner bridge") is not supported by the pipeline;
it stays an attended release (below).

**What the pipeline does** (`deploy.py`, after the `hosted-dev` approval; only for the newest
main commit):
1. Plan: only added migration files, a valid spec for each, a linear history from the
   running image's head (`plan` output `migrations`).
2. The processing queue must be empty (`processing_not_quiet_retry_later` otherwise; pause
   uploads and re-run).
3. Dormant step: a `deploy-api-*` change set registers the new image (`Phase4ActivateApi`
   false, `Phase4PreviousApiTaskArn` = the running task definition); the service keeps
   running the old one.
4. Migration: the `MarathonPhotoDev-MigrationStarter` state machine runs one task of that new
   task definition with the fixed command `/app/operators/pipeline_migration_task.py` and the
   Initializer role. Inside the private network it reads the bootstrap secret, requires a
   point-in-time restore within the last 15 minutes, and runs the reviewed Phase 3 engine
   (temporary NOINHERIT initializer, Alembic in one transaction, cleanup, catalog checks
   against the specs). Its one result line is in `MarathonPhotoDev-HostedRuntime-v1`,
   stream `runtime/api/<task id>`.
5. Activation: a second change set moves the service; then health, the website, health.

**If it fails.** The API parameters go back to the previous image and the service runs it;
the run report says `database: migrated_forward` (the migration committed and stays) or
`check_migration`. Never re-run blindly after `check_migration`, `migration_failed_*`,
`migration_still_running_inspect_without_retry` or `migration_result_missing_*`: read the
task's result line first. A failure after the commit with `catalog_verified: false`
(`migration_stopped_inspect_without_retry`) means the database differs from its spec; stop
deploys and treat it as an incident (section 8). `migration_task_not_started` means the
starter refused the input (nothing ran; fix and re-run). `migration_task_unknown_*` means the
execution ended without a task to inspect: check the starter's execution history and the
database head before anything else.

**Re-running after a migration committed.** If the database is already at the image's head,
the run stops with `database_already_at_head_check_then_rerun_with_migration_checked`: read
the earlier task's result line (all evidence true, the expected revisions), then start a
manual run of the same main commit with `migration_checked` ticked (its run name shows the
inputs; approvers: approve a run with `migration_checked=true` only after that check). It applies nothing and
continues with activation.

**Stuck dormant.** If a run is killed between the dormant and activation steps (job
timeout, cancelled job, lost runner), it cannot roll back: `Phase4ActivateApi` stays `false`
and every later run stops with `api_not_active`. The service still runs the previous task
definition. Under a `production_aws` decision, update `MarathonPhotoDev-HostedRuntime` with
a change set that reuses the current template and sets the three API parameters back:
`Phase4ApiImageDigest` = the digest the service's running task definition uses,
`Phase4ActivateApi` = `true`, `Phase4PreviousApiTaskArn` = its value before the run (the
stack's previous change set shows it). The change set must not replace or move `ApiService`
to another image; then re-run.

**Attended fallback** (a function-owner bridge, or the pipeline unavailable): the private
migration task of the P6-001 tool
([p6-001-combined-release-checklist.md](p6-001-combined-release-checklist.md)), under its
own decision: migrate first, then deploy the API.

## 4. Backups and restore

Automated RDS backups with point-in-time restore, kept for **7 days** (owner decision,
nabilazahraa, 29 December 2026, P6-060; 1 day before that). Data deleted under the
retention rules or by staff, including face data, may remain in these backups for up to about
7 days, and a restore can go back at most 7 days (less until 7 days after the change). Originals and previews in S3 are **not** in these
backups (section 5).

**Restore drill** (timed; under its own decision; a temporary db.t4g.micro costs cents):

```bash
eval "$(aws configure export-credentials --profile marathon-dev --format env)"
cd infra/operations/p6-002
python database_backup.py drill-start     # restore latest restorable time to marathonphotodev-drill-<time>
python database_backup.py drill-status    # repeat every few minutes until "available"
python database_backup.py drill-delete    # deletes only the drill instance it created
```

Record the `restoreMinutes`, `engineVersionMatches`, `storageEncrypted` and
`publiclyAccessible: false` from `drill-status` in the task record. The drill instance is
private, in the same subnets and security group, has no deletion protection and is never
the source; delete it the same day. The drill proves a restore completes and how long it
takes; it does not compare table contents (that needs a private task in the VPC, see the
task record).

**Real restore (data lost or corrupted)**, not rehearsed beyond the drill; owner decision
first:

1. Stop writes: HostedRuntime `Phase4ActivateApi=false` (hosted-dev-operations.md).
2. `drill-start`-style restore to a time **before** the damage
   (`aws rds restore-db-instance-to-point-in-time ... --restore-time <UTC>`), same settings.
3. Rename the damaged instance (`modify-db-instance --new-db-instance-identifier
   marathonphotodev-database-v1-damaged --apply-immediately`), then rename the restored one to
   `marathonphotodev-database-v1`. The endpoint follows the name, so the secrets keep working.
4. **Re-apply deletions made after the restore point** before anyone uses the data: photos
   deleted by staff, cleared face enrollments, roster email corrections, and the selfie
   (24 h) and face-data (gallery close / 90 days) retention sweeps. Run the retention sweep
   at once and compare the audit log since the restore time; a restore must never bring back
   deleted participant or face data.
5. Turn deletion protection on for the restored instance, activate the API, run health.
6. Record it; the Database stack now has drift until reconciled. Keep the damaged instance
   until the owner decides, then delete it (it holds data deleted since the restore point).

## 5. S3 files: what can and cannot be recovered

- The originals and previews buckets are **not versioned** and have no replication. A
  deleted or overwritten object cannot be recovered by us or AWS.
- Photo deletion (staff, or the purge after a photo is deleted) removes the object
  permanently; that is the intended privacy behaviour.
- After a database restore to an earlier time, rows may point at objects deleted since then;
  those photos show as missing and must be uploaded again by the photographer.
- Upload failures leave nothing behind beyond one day (incomplete multipart uploads are
  aborted after 1 day).
- Recovery for lost originals is therefore: the photographer uploads the photos again.

## 6. Alerts and failed jobs

### Website and API alerts

Five alarms email the owner through `MarathonPhotoDev-Alerts-v1` when fotosho.co has a problem,
and again when it is over (P6-058, stack `MarathonPhotoDevMonitoring`). Each name starts with
`marathon-photo-dev-`.

| Alarm | Rings when | First thing to check |
| --- | --- | --- |
| `ApiDown` | no healthy API copy for 3 minutes | a running deploy or maintenance; else the ECS service events and the API log; roll back (section 2) |
| `ApiErrors` | 3 or more API server errors in 5 minutes | the API log at that time; a recent deploy → roll back |
| `ApiSlow` | slowest 5% of API requests at 2 s or more, in 2 of 3 five-minute periods | `DatabaseCpu`, then one slow request in the API log |
| `WebsiteErrors` | 3 or more website server errors in 5 minutes | the Amplify log; a recent deploy → roll back |
| `WebsiteSlow` | slowest 5% of website requests at 5 s or more, in 2 of 3 five-minute periods | `ApiSlow` first, since pages wait for the API |

What they do not see: a problem before the request reaches AWS, such as an expired domain or a DNS
fault, or a site that answers only 4xx. All except `ApiDown` need visitors: a fault with fewer than
3 failed requests in 5 minutes does not ring. A new alarm sends one "OK" email when its data starts.
Health: `curl` the three addresses in [hosted-dev-operations.md](hosted-dev-operations.md).

The website deploy does not touch this stack. To change an alarm, merge the change, record a
`production_aws` decision, then from `infra/` run `npm run build` and `npx cdk synth
MarathonPhotoDevMonitoring --no-lookups`, and update the stack with a change set as in "Changing a
stack parameter", with
`--template-body file://cdk.out/MarathonPhotoDevMonitoring.template.json` in place of `--use-previous-template`. Keep
`ApprovedAlertEmail` and the other parameters with `UsePreviousValue=true`; never print the email.
If the API, its load balancer or its target group is ever recreated, read the new values and pass them:

```bash
aws apigatewayv2 get-apis $T --query "Items[?Name=='marathon-photo-dev-api'].ApiId" --output text   # HostedApiId
aws elbv2 describe-load-balancers $T --names marathon-photo-dev-api --query 'LoadBalancers[0].LoadBalancerArn' --output text   # HostedApiLoadBalancer: after "loadbalancer/"
aws elbv2 describe-target-groups $T --names marathon-photo-dev-api --query 'TargetGroups[0].TargetGroupArn' --output text   # HostedApiTargetGroup: from "targetgroup/"
```

### Failed jobs and failed indexing

Photo processing (preview, bib OCR, face indexing) runs from the processing queue. A message
that fails 20 times goes to the dead-letter queue `MarathonPhotoDev-ProcessingDeadLetter-v1`
(kept 14 days). Alarms `DeadLetterVisible`, `QueueAge` (15 min), `WorkerErrors`,
`WorkerThrottles` and `CleanupErrors` email the owner through `MarathonPhotoDev-Alerts-v1`.

1. Open the platform admin page **Dashboard → Admin → Jobs** (`/dashboard/admin/jobs`). It
   lists failed jobs by category with their error category (never the photo or the runner).
2. Fix the cause first: a worker error after a deploy → roll back (section 2); Rekognition
   throttling (`WorkerThrottles`) → wait, then retry fewer at a time; a bad photo file → no
   retry, the photographer re-uploads.
3. Retry from the same page (one job at a time; each retry is audited).
4. Face indexing only runs for events whose organizer recorded the attestation, and stops at
   the event's face-data deadline; a job refused for those reasons is not an error.
5. Messages left in the dead-letter queue expire after 14 days. Do not redrive them in bulk;
   retry through the admin page so the database state is checked.

## 7. Deletion requests

Participants have no self-service withdrawal or deletion request (owner decision, 7 December
2026, recorded in P4-002/P4-004). What exists:

| Request | Who | How |
| --- | --- | --- |
| Remove a photo | Organizer staff of the event | Event → Photos → delete; the object and its matches are purged |
| Replace or remove a runner's enrolled face | Organizer staff with event management rights | Event → Roster → the runner → clear face enrollment (audited) |
| Wrong email on the roster | Organizer staff who may edit the roster | Event → Roster → edit email; revokes sessions and face enrollment (audited) |
| Selfies | Automatic | Deleted within 24 hours |
| Event face data | Automatic | Deleted at gallery close or after 90 days |

Any other request (a participant asking to delete everything about them, a legal request):
do not act on it from the console; forward it to nabilazahraa, who decides and records it.
Never copy the requester's details into issues, logs or the repository.

## 8. Incidents

| Who | Role |
| --- | --- |
| nabilazahraa | Owner: decides production, real participant data, biometrics, payments; receives alarms |
| Shaheer Tariq | Project lead: may approve development deploys and roll back |

1. Check health (hosted-dev-operations.md) and the alarm that fired.
2. If a deploy caused it, roll back (section 2) before investigating.
3. Participant data, face data, payments or a security problem: tell nabilazahraa at once;
   do not delete evidence; do not post details in public places.
4. Record what happened, when, what was done and the result in the task or PR. No
   participant data, credentials or object keys in the record.

## 9. One-time setup of the pipeline

Each AWS step under a recorded `production_aws` decision by nabilazahraa or Shaheer Tariq.
**Order matters:** GitHub creates a missing environment with no protection the first time a
job names it, and the role trusts any job in `hosted-dev`. So the environment is protected
before this pipeline merges and before the role exists.

1. **Create and protect the GitHub environment** `hosted-dev` (Settings → Environments),
   before merging the P6-002 PR: required reviewers nabilazahraa and shaheertariq0111;
   deployment branches: selected branches, `main` only; **turn off** "Allow administrators to
   bypass configured protection rules"; no environment secrets. Read it back:
   `gh api repos/nabilazahraa/marathon-photo-saas/environments/hosted-dev` must show the
   reviewers, the branch policy and `can_admins_bypass: false`.
2. **Check the account** (read-only): `aws iam list-open-id-connect-providers`. If a
   `token.actions.githubusercontent.com` provider exists, pass its ARN as
   `ExistingGitHubOidcProviderArn`; otherwise leave it empty and the stack creates one.
3. **Deploy the role stack** `MarathonPhotoDevDeployPipeline` (role
   `marathon-photo/dev/MarathonPhotoDev-GitHubDeploy`): from `infra/`, `npm run build`, then
   `npx cdk synth --app "node dist/bin/deploy-pipeline.js" --no-lookups`; review the template;
   create it with a change set (`--change-set-type CREATE`, `CAPABILITY_NAMED_IAM`,
   parameters `ApprovedDevAccount`, `DeploymentApprovalReference` and the provider ARN). Read
   back the role's trust policy, and check the permissions with the IAM policy simulator
   (change set ARNs, Amplify Gen3 deployment and alias ARNs).
4. **First run:** merge the next change, approve its run, and record the run ID, the plan,
   the result and health in the P6-002 record. (Done 11 December 2026: run 48785445339.)
5. **P6-002 part 2, after merge:**
   a. **HostedRuntime template:** no separate step. The P6-002 template differs from the
      P5-007 one only in `Phase4PreviousApiTaskArn` (only revision 5 was allowed; now any
      `marathon-photo-dev-api` revision is), and CloudFormation refuses a change set with no
      resource changes ("didn't contain changes", seen 11 December 2026). The first approved
      deploy run that changes the API sends the reviewed template with the image change (run
      report `template: p6-002_applied`, now `release_applied`; on a migration run, in the `dormant` step); later
      change sets reuse it. The change is one-way: an API rollback restores the parameters
      and keeps the P6-002 template.
   b. **Migration starter** (`production_aws` decision), before the first run that carries a
      migration: update the role stack from the
      merged main the same way as step 3 (an UPDATE change set). First check the synthesized
      definition (`MigrationStarter` `DefinitionString`) with
      `aws stepfunctions validate-state-machine-definition --type STANDARD`: CloudFormation
      does not check it until the update runs. It adds `MarathonPhotoDev-MigrationStarter`, its role, and the
   deploy role's rights to start it and read its result. The change set must list only those
   two additions and a Modify of `GitHubDeployRole`. Read back the state machine definition
   (fixed command, Initializer role, the API family only). (5a done 11 December 2026 with
   run 48811671278; 5b done the same day on the retry.)

After the pipeline deployed successfully (runs 48785445339 and 48811671278), the older
workflows were removed on 11 December 2026 (owner request): `p5-007-release`,
`p5-008-release`, `p5-010-release`, `phase4-artifacts`, `phase4-launchers`,
`runtime-artifacts`, `stage2-frontend` and `stage3-release`. Their runbooks and tools stay as
history and no longer run as they are (for example `scripts/stage2/manifest.py` hashes
the removed `stage2-frontend.yml`; `scripts/stage3/rehearse_0017.py` needs a `stage3-release`
run); using one needs its workflow restored from git history in a reviewed PR.
`release-artifacts` stays for the attended migration fallback (section 3). Since 15 December
2026 the pipeline builds and deploys the worker package itself (section 1).

6. **Worker deploys (P6-002, 15 December 2026)**, each AWS step under a recorded
   `production_aws` decision:
   a. **Processing release template.** The pipeline only swaps the package; the stack must run
      the template `worker.json` names (now `operations/p6-002/worker-release`: the P4-012
      template with `WorkerPackageKey` limited to `p6-002-worker/<sha256>.zip`, generated by
      `worker_templates.py`). On 15 December 2026 the P4-012 template was applied by hand with
      the worker of main `e293784` (change set `worker-release-202612151732`; P6-002 record).
      **Before the first run** that release must be applied once more, attended, under its
      own decision: upload the same package as `p6-002-worker/<sha256>.zip` (with
      `If-None-Match` and its SHA-256 checksum) and apply the worker-release template with
      that key, every other parameter `UsePreviousValue`, with the CDK execution role.
      Until then every worker run refuses with
      `processing_release_pending_use_attended_release`.
   b. **Role stack update, before approving the first run after the worker PR merges** (the
      plan step reads the Processing stack): update `MarathonPhotoDevDeployPipeline` from the
      merged main as in step 3 (UPDATE change set). The change set must list only the new
      `WorkerDeployExecutionRole` and a Modify of `GitHubDeployRole`. Read back the execution
      role's trust (CloudFormation only) and policy (the two functions, the existing worker
      role, reads only under `p6-002-worker/` in the assets bucket).
   c. **First run:** approve it and record the run ID and its `worker` result. Its package
      differs from the one applied by hand, so it moves the worker through the new path.
   After a pipeline worker deploy the Processing stack's stored role is the worker execution
   role (CloudFormation keeps the role of the last change set). An attended Processing
   release must pass the CDK execution role explicitly (`--role-arn
   arn:aws:iam::089296488629:role/cdk-hnb659fds-cfn-exec-role-089296488629-us-east-1`, as on
   15 December 2026). The historical P6-001 tool refuses that stack with
   `stack_execution_role_changed`; a new Processing release needs its own reviewed steps
   anyway.
