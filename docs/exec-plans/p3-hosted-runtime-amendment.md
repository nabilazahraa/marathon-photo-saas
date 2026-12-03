# Phase 3 hosted development runtime amendment

The later [generated HTTPS endpoint amendment](p3-generated-https-endpoints.md)
supersedes this snapshot's custom API certificate/public ALB and mandatory
Amplify/session-stack deployment assumptions. Stage 1 is localhost plus HTTP API
private integration; all deployment/activation guards remain in force.

3 December 2026. Local uncommitted implementation on
`task/P3-RUNTIME-hosted-development`, base
`d4f65746f721f2bff02fda42c5b36d48d31a56b1`. Owner: nabilazahraa.
No AWS operation, independent approval or phase completion is implied.

The frontend API query fix remains isolated in the original worktree/branch.
Its reviewed integration is a release dependency; do not deploy this worktree's
unchanged frontend query helpers alone. Local demo data/files are preserved.

## Runtime implementation

Amplify Next.js SSR calls an HTTPS ALB. ARM64 ECS Fargate API tasks use existing
private subnets, no public task IP and the database client security group. Only
the ALB reaches port 8000. API and Lambda use the same existing private RDS
database with separate scoped LOGINs. Existing private buckets/SQS are reused.
No new VPC, database, EC2 connector or temporary local SQS consumer is needed.

Hosting adds immutable ECR, ECS API and one-off initializer task, HTTPS ALB,
scoped security groups, locator secret and retained logs. API count defaults to
zero. New templates and opt-in Application changes have a constant failing
LOCAL_ONLY release rule; removing it requires reviewed source changes.
Processing source is unchanged: Lambda reserved concurrencies zero, SQS mapping
false and recovery rule DISABLED. Biometrics remain disabled.

Completion metadata uses ListObjectsV2 with the complete server-held key as
Prefix and MaxKeys=1, requiring exact key equality. AccessDenied is an error.
API/Upload retain explicit original GetObject/GetObjectVersion denies.
Refreshable event-scoped STS upload clients are separate from ambient ECS
preview-signing clients. Runtime-boundary deltas are opt-in; default seven-stack
policy output is preserved. The exact-origin renderer supplies matching Storage
and Hosted parameters and PUT/checksum/ETag CORS; no wildcard/public access.

## RDS PostgreSQL 17 compatibility resolved locally

PostgreSQL 17 gives non-superuser role creators implicit ADMIN membership. Six
historical zero-membership guards rejected it before later migrations could
repair it. Persistent bootstrap authority would also fail worker startup.

The owner explicitly approved **“Approve these six local source changes”** for
the exact [guard-only patch](p3-rds-bootstrap-guard-changes.patch). See the
[approval](p3-rds-bootstrap-source-approval.md) and
[hash contract](p3-rds-bootstrap-guard-hashes.json): migrations 0008, 0010, 0011,
0012, 0013 and 0014. Frozen baseline/six original suites remain unchanged. Only
membership predicates change; no schema, RLS, definer body or runtime grant.
Raw proposal hashes are retained; canonical LF hashes and six explicit Git
attributes make verification portable across checkouts.

The initializer verifies account, exact private RDS PostgreSQL 17 endpoint/dbname,
verify-full TLS, frozen release, approved source hashes and Alembic head 0016.
It serializes execution, refuses nonempty/pre-existing state, and requires the
authenticated NOSUPERUSER/NOBYPASSRLS/CREATEROLE bootstrap operator. It precreates
baseline groups, a stable NOLOGIN schema owner and a random-password temporary
`marathon_initializer`. That identity replays the baseline and every migration
through 0016, using set/inherit self-grants for legitimate ownership transfers.
The six exceptions accept only this authenticated temporary creator's two exact
grant shapes, never runtime or persistent operators.

The operator reassigns ordinary objects to `marathon_schema_owner`, removes
temporary grants and drops the initializer before creating runtime LOGINs.
Definer roles must again have zero incoming/outgoing memberships; API and all
worker startup checks remain unchanged. Each runtime LOGIN has only its intended
NOLOGIN group. Failure disables the temporary LOGIN and preserves partial state
for explicit recovery. No reset, guard bypass, migration stamping or destructive
retry exists. Credentials and migration DSNs stay in memory; no demo seed or
authentication grant is silently created.

A real non-superuser PostgreSQL 17 test passed (1 passed, 5 warnings, 2.38s):
replay through 0016, initializer deletion, actual API/worker validation, cleanup
and bib-matching startup, isolated principals and modified-source refusal before
writes. This proves local compatibility, not execution on actual RDS.

The private ECS initialization task is the preferred connector alternative. It
uses the digest-pinned API image and existing private network. Its distinct role
reads only exact bootstrap/service secrets and describes the exact RDS instance.
Runtime roles cannot read the bootstrap secret. Default verify mode and an empty
approval reference refuse unapproved execution.

## Shared Amplify sessions implemented

Session/OAuth contracts are asynchronous throughout login, callback, expiry and
logout. Localhost retains its async memory adapter. Hosted HTTPS requires the
shared adapter and fails closed when unavailable, with no memory fallback.

DynamoDB stores hashed opaque IDs under session#/pending#. Each item uses
AES-256-GCM and a distinct KMS-wrapped key bound to table/key/expiry. Tokens stay
server-side. Strongly consistent reads enforce expiry independently of TTL;
atomic DeleteItem/ALL_OLD consumes OAuth state once. No plaintext cache permits
stale cross-instance logout. Secure HttpOnly SameSite __Host cookies and existing
Cognito/PKCE/nonce checks remain. Tests cover separate SSR instances, concurrent
state consumption, expiry, logout, tampering and store failures.

The new session stack defines retained deletion-protected on-demand DynamoDB,
TTL, rotating envelope key and SSR role. Trust pins the selected Amplify app and
account. Inline grants allow only Get/Put/Delete for the two namespaces and
GenerateDataKey/Decrypt for the exact key/context, with a separate boundary.
SSR gets no relational database, S3 or Secrets Manager rights.

Amplify build wiring validates and writes only allowlisted server configuration
to its build-only ignored .env.production, never dumping values or overwriting
a supplied file. No local environment file was written. Required configuration:
MARATHON_ENVIRONMENT=development, MARATHON_WEB_SESSION_STORE=dynamodb, exact table
and key ARN, web/API origins and existing Cognito issuer/client/domain (client
secret only when required). Bind the released SSR compute role and approve exact
Cognito callback/logout origins. No live authentication settings were changed.

## Deployment policies and artifacts

Security fragments add TaskExecution, Initializer and WebSession ceilings plus
bounded runtime deltas. `hosted-provisioning` renders literal documents scoped
to an exact account/VPC/two private subnets/Amplify app/worker asset key. It
prepares two finite hosting execution policy shards, resource ceiling, exact
two-stack CloudFormation operator, new-boundary operator, asset/image publisher
and Amplify role-binding grants. Existing shared ceilings are not broadened.

The ceiling intersects finite identity policies; it is not a standalone grant.
Size assertions passed (example minified shards 5887/5067 bytes, ceiling 6086;
limit 6144). Role creation pins required boundaries; service mutations constrain
private subnets, no public IP/exec and API family. Initializer RunTask/PassRole
is separately scoped to an exact task revision. Hosting operators receive no
administrator runtime credentials, original-image access or worker activation.

Local preparation commands (placeholders need approved real release inputs):

```powershell
# Runtime root, locked Python 3.13 environment:
python scripts/package_worker.py --output .storage/worker-release
docker build --platform linux/arm64 --target hosted -f apps/api/Dockerfile -t marathon-photo-api:dev .
# infra directory after npm run build:
npm run synth -- --app "node dist/bin/hosted.js" --output ../.storage/hosted-release
node dist/bin/hosted-security-plan.js
node dist/bin/hosted-provisioning.js <reviewed-scope.json>
node dist/bin/hosted-delivery.js <approved-account> <exact-initializer-task-revision-arn>
node dist/bin/runtime-origin.js <approved-dashboard-origin>
npm run synth -- --output ../.storage/processing-release -c workerAsset=../.storage/worker-release/asset -c enableWorker=false
```

Security-plan output contains CloudFormation fragments; provisioning/delivery
output is literal IAM input. These render locally and install no policies.
The FastAPI image runs as uid 10001 with locked dependencies, CA, release SQL and
approved hash manifest. Hosted target selects scoped secret/RDS startup; default
target preserves Compose. Pin base/tool and final OCI manifest digests at release.

The worker builder installs hash-locked Python 3.13 ARM64 manylinux binary wheels,
checks ELF machine 183 and writes fixed ZIP metadata/canonical LF sources.
Two final builds are identical: SHA256
`9af13d0fbae44def9db5bc55b9af328208aeccab2ea31286efd1e2fd431e497a`.
No local data, environment files or credentials enter the artifacts.

Docker Linux execution is unavailable: the Windows Docker service is stopped
and this account cannot start it. The unpublished ARM64 GitHub workflow prepares
repeatability, native imports, image build/release-hash verification and actual
Lambda-runtime import/event parsing with no execution network/credentials.
A separate isolated PostgreSQL 17 CI job replays the approved initializer as a
non-superuser and checks unchanged worker startup; full checkout includes the
base commit needed by its tamper test. The existing checks workflow runs the
complete database suite separately. Both workflows remain unpublished.
Cross-packaging does not prove Linux execution or an end-to-end photo job.

## Verification and essential release sequence

The [verification manifest](p3-hosted-runtime-verification.json) records final
results/source hashes. Frontend: 319 tests, typecheck and production build passed.
Backend: offline 101 passed/1 Windows skip, strict mypy 63 modules and Ruff passed.
Earlier affected database tests passed 152. The captured full-run error was a
fresh teardown ConnectionTimeout at test_events.py:33 after the backend-loss
assertion passed (700 passed/1 skipped/1 error). Its focused rerun passed 26.
Precise OS/transport cause was not established. The final full run also failed:
**557 passed, 1 skipped, 9 warnings, 1 error in 731.29s**. Match-review invalid-bib
correction passed its assertion, then teardown failed creating a fresh socket
(OperationalError/SOCKET_RESOURCE at test_upload_workflow.py:25). This does not
establish a green full suite. Later socket counts did not prove persistent port
exhaustion; no exact native-resource cause is asserted.
The latest failed-case rerun passed all 8 cases (1659 deselected, 30.02s) in a
fresh disposable cluster. This does not replace a successful full run.
Disposable QA explicitly
uses loopback without SSL/GSS; RDS still
requires verify-full TLS. No application retries or error suppression were added.

Earlier full infra assertions passed 1245, later focused hosted checks passed 5
and then 3 for shared sessions/provisioning. These are not a final full-infra
rerun. Latest hosted/actual-asset syntheses are recorded separately. Implementing
session results are not independent review or independent QA approval.

Remaining essential sequence:

1. Obtain a complete green database suite on a stable host (existing Linux CI
   includes it), independent protected security review/full QA, prepared Linux CI after
   authorized publication, then exact-head human approval after an authorized
   commit. Changes remain uncommitted; no release approval is fabricated.
2. Explicitly approve bounded development AWS operations: boundary/operator
   updates, hosting/session resources, Application/Storage/Processing updates,
   artifacts and private initialization. Existing approvals do not cover this
   amendment. Release LOCAL_ONLY rules only through reviewed source change.
3. Supply approved real Amplify app/origins, DNS/certificate, Cognito entries and
   sealed image digest. Deploy API count zero/workers disabled, publish the sealed
   image and verify its digest before initialization.
4. Run only the approved initializer task revision with existing private network
   JSON and assignPublicIp=DISABLED. A reviewed container override chooses
   `python -m marathon_api.initialize_hosted --mode initialize --approval-reference
   <approval>` for the empty database; later runs use verify. Command shape:
   `aws ecs run-task --cluster marathon-photo-dev --task-definition <exact-arn>
   --launch-type FARGATE --network-configuration file://<reviewed-network.json>
   --overrides file://<reviewed-override.json>`.
   Operator RunTask/DescribeTasks/PassRole stays separate from runtime rights.
   Check exit code/fixed success result; preserve failures for explicit recovery.
5. Verify API/worker share RDS/head 0016, create approved synthetic hosted fixtures,
   start one API task, configure Amplify SSR and a genuine Cognito photographer
   with active membership, event assignment and organizer upload window.
6. Obtain separate worker activation approval before bounded synthetic multipart,
   validation, preview/watermark, DetectText bib matching and review/replay/denial
   tests. Production restore/retention/scaling acceptance remains separate.

No PostgreSQL 17 role-guard compatibility blocker remains demonstrated locally.
Actual RDS initialization/ECS deployment remain unperformed, pending Linux
artifact verification, independent review and the specific release inputs above.
Biometrics, real participant data and payments stay disabled.
