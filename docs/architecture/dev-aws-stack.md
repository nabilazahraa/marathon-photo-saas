# Phase 3 development AWS stack

**P3-002: initially implemented locally on 19 November 2026; budget amended locally
on 20 November 2026; security remediation on 20 November 2026. Not deployed or
independently approved. The original independent review verdict is FAIL.** Sources:
[P3-001](../../tasks/P3-001.yaml), the approved
[Phase 3 roadmap](../exec-plans/phase-3-progress.md),
[schema decisions](../database/schema-decisions.md), and
[current architecture](current-architecture.md). Stack: `MarathonPhotoDev`;
region: `us-east-1`; the existing approved development account ID stays outside
the repository. This document does not grant `production_aws` approval.

## Resources and security boundaries

| Component | Development configuration |
|---|---|
| Network | Two AZs; public egress subnets, private worker subnets, isolated database subnets; one NAT gateway; free S3 gateway endpoint |
| Storage | Separate originals and preview buckets; SSE-S3; all public access blocked; bucket-owner-enforced ACL ownership; TLS >=1.2; no notifications, access logs or public delivery |
| Prefix contract | Originals bucket: `originals/` and reserved `branding/`; preview bucket: `thumbnails/`, `previews/`. Server-generated tenant/event suffixes belong to P3-004; no client path segments |
| Lifecycle | Abort incomplete multipart uploads after one day in both buckets; no object-age expiration, versioning or automatic bucket emptying; retain each bucket/queue transport policy on deletion and replacement |
| Queue | Standard SQS, SSE-SQS, TLS-only, 4-day retention, 20-second long poll, 720-second visibility; after 5 receives send to the 14-day DLQ; only this source queue may use that DLQ |
| Worker shell | Python 3.13 ARM64 Lambda, 1 GiB, 120 seconds; private VPC, batch size 1, partial-batch response configuration, maximum concurrency 2 when enabled |
| Safe defaults | Event source disabled; reserved Lambda concurrency 0; inline placeholder raises a generic error; biometrics disabled; no application processing |
| Database | RDS PostgreSQL 17.6 initially, automatic minor upgrades, `db.t4g.micro`, Single-AZ, encrypted gp3 20 GiB, bounded growth to 30 GiB, TLS required, private isolated subnets, no public endpoint access |
| Database protection | Deletion protection, snapshot removal/replacement policy, one-day automated backups retained on deletion; no destructive test access |
| Secrets | Separate generated app, identity, worker and public LOGIN secrets plus privileged bootstrap secret, named under `marathon-photo/dev/`; default AWS-managed encryption; all retained; no password outputs |
| Operations | Seven-day Lambda logs; queue age, DLQ depth, worker errors/throttles and RDS CPU/free-space alarms; three-widget dashboard; retained SNS topic/policy and required approved email subscription |
| Budget | Retained account-wide USD 150/month actual-cost alerts above 50% (USD 75), 80% (USD 120), 100% (USD 150); retained SNS delivery path; no automatic spend cutoff |

Every CloudFormation resource that supports tags has `env=dev`,
`project=marathon-photo`, `task=P3-002`; tag assertions include all such types in
this template. Routes, policies, attachments, security-group rules and the dashboard
do not expose tags in their CloudFormation resource schema. The account-wide budget
intentionally includes NAT/shared/retained costs even where tags do not propagate.

One NAT gateway is a development cost and availability choice, not a production
design. It provides HTTPS egress to SQS, Secrets Manager, CloudWatch and Rekognition
without several paid interface endpoints. The gateway endpoint keeps S3 object
traffic out of NAT. Private workers can reach HTTPS destinations through NAT;
security groups do not provide hostname filtering. Only TCP 5432 from the worker
and future private demo API security groups can enter RDS. The demo API security
group and IAM role are integration hooks; no API compute, bastion, VPN, public DB
rule, ECS service, ALB, CloudFront, WAF or new Cognito pool is provisioned.

The chosen PostgreSQL minor must still be verified as orderable in the approved
account/region before deployment. Do not silently substitute a different major.
Single-AZ, small memory, one-day backups and two worker slots require measurement
before 10k–50k-photo use. Backup and restore evidence remains outstanding.

## IAM and application handoffs

| Identity | Grants |
|---|---|
| Worker execution role | Get original objects only under `originals/*`; put only `thumbnails/*` and `previews/*`; receive/delete/change visibility/get URL/get attributes on its processing queue; read only its worker secret; create streams/write events only in its pre-created Lambda log group; VPC ENI operations; `rekognition:DetectText` in `us-east-1` |
| Future demo API task role | Read app, identity and public secrets; send to its processing queue; assume the upload role. ECS task trust is scoped to the same account; no deployed task uses it yet |
| Upload role | Assumable only by the demo API role; `PutObject`, `AbortMultipartUpload`, `ListMultipartUploadParts` under the originals bucket's `originals/*`; no reads, deletes, list-bucket, preview or branding permissions |
| Bootstrap operator | Not a runtime role. Requires separately approved short-lived SSO permissions and private network access; no runtime role can read the bootstrap secret |

No AWS managed execution policies, IAM users, access keys, collection/face actions,
secret-wide grants or automatic redrive privileges are created. Lambda VPC ENI APIs
need `Resource: *`; a `lambda:SourceFunctionArn` explicit deny prevents function
code using these permissions, while allowing Lambda to manage networking.
`DetectText` also needs `Resource: *` because it has no resource-level ARN support.
These are explicit scoped-action exceptions, covered by assertions.

Runtime roles now have fixed names under `/marathon-photo/dev/` and the separately
managed `RuntimeBoundary` ceiling. Bootstrap and deployment authority is defined
in the [restricted bootstrap design](p3-002-bootstrap-security.md), including
reviewable offline templates, trust, execution policies and both `PassRole` hops.
The foundation/boundaries must be independently approved and provisioned before
this application stack. No default administrator bootstrap is permitted.

S3 uses `s3:PutObject` for initiate, upload-part and complete operations, and also for
single-part writes. IAM cannot make that permission exclusively presigned or
multipart. P3-004/P3-006 must enforce server-generated keys, presigned operation and
<=15-minute expiry, 24-hour session expiry, JPEG/size/part limits, verified Cognito
subject, live active organization/membership and photographer event assignment.
The role's prefix limit is not organization/event authorization. The service must
recheck authorization before completing and enqueueing. No role permits users to
assume it based on a client organization selector.

No browser origins are invented. S3 CORS is disabled by default; the P3-004 storage
slice must add the reviewed dashboard origin allowlist, PUT and ETag/checksum
exposure before browser multipart tests. Branding read/write grants, cleanup
deletion permissions and an operator-reviewed DLQ redrive mechanism belong to
their integrating slices; none are granted speculatively here. Source-to-DLQ
redrive is configured now; replaying from DLQ is an explicit later operation.

Dependency boundaries:

- **P3-003:** migration 0010+, narrowed worker registration grants, worker startup
  principal validation, bib rules and upload window. No SQL or schema changed here.
- **P3-004:** S3 storage adapter, final suffix layout, branding handling, signed URLs,
  reviewed CORS and opt-in synthetic integration checks. Pass the bucket names and
  upload role ARN from stack outputs.
- **P3-005:** packaged `index.handler`, Secrets Manager retrieval, TLS connection,
  transaction-local tenant context and live job verification under RLS, partial-batch
  responses, job leases and idempotent retries. Pass queue URL/ARN, worker secret
  ARN, database host/port/name and bucket names. Current Phase 2 settings do not
  consume these new infrastructure variables automatically.
- **P3-009:** OCR adapter/benchmark; only DetectText IAM is supplied here. No real
  OCR call, face processing, collection creation or participant dataset use occurred.

Do not wire a fixture handler into a deployed stack. Activation needs all relevant
dependencies and real bootstrap evidence, then a new review of the integrated
template and asset. Changing the context flags is not evidence of approval.

## Database bootstrap procedure (future, approved development deployment only)

RDS creates an empty `marathon_photo_dev` database. CloudFormation does not load SQL,
create runtime LOGIN principals, copy local data or run migrations. Creation of a
secret does not provision its PostgreSQL user. An automated privileged custom
resource is deliberately absent; do not place bootstrap credentials in Lambda.

1. Record `production_aws` approval for the exact reviewed code/template in the
   existing non-production account and `us-east-1`. Independent security review,
   full QA, hosted CI and exact-head human approval remain separate release gates.
2. From an approved private operator host/VPN path, establish RDS connectivity with
   an explicitly reviewed temporary SG rule or approved attachment to the private
   client SG. This task creates no operator host or public ingress. Remove temporary
   access after bootstrap. Runtime IAM roles must not acquire bootstrap-secret access.
3. Use short-lived SSO and fetch the bootstrap and four runtime secrets into process
   memory only, without shell history, output, tracing or local files. Connect with
   `sslmode=verify-full` and the AWS RDS CA bundle. Check the account, region,
   endpoint, PostgreSQL major 17 and database name before writes. Verify the
   `marathon` schema and the four runtime LOGIN names do not already exist; stop on
   any mismatch. RDS owns the existing empty database: do not create/drop it again.
4. Verify `docs/database/baseline-sha256.json`. Apply the exact frozen
   `docs/database/marathon_photo_schema_v0_2.sql`, followed by the reviewed numbered
   Alembic chain using `alembic -c alembic.ini upgrade head` and a process-only
   `MARATHON_MIGRATION_DSN`. Suppress SQL/driver error output; report only a safe
   failure code. No `create_all`, autogenerate, replacement baseline, local data
   dump, fixtures or baseline test suite runs against RDS.
5. Provision the same four separate LOGIN principals as local development:
   `marathon_app`, `marathon_identity`, `marathon_worker`, `marathon_public`. Each
   gets its own generated secret password and **only** its matching
   `marathon_<component>_role` NOLOGIN group. Use the quoted-identifier/literal
   provisioning pattern in `scripts/db.py`, including `LOGIN NOSUPERUSER
   NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION`, refusing pre-existing LOGINs.
   Do not grant `rds_superuser`, ownership, unrelated roles or admin options. Do not
   run the local `scripts/db.py bootstrap` command: it intentionally accepts only
   local hosts and creates a database, and its safeguards are unchanged.
6. Verify the Alembic head matches the reviewed local checkout (currently 0009;
   P3-003 must add its approved migration before enabling the worker). Check all
   RLS flags, effective LOGIN memberships, role attributes, ownership, TLS and
   missing-context denial with read-only probes. Worker registration-column denial
   must match P3-003. Do not infer this from secret creation or synth tests. AWS
   `rds_superuser` differs from a local PostgreSQL superuser: role ownership/SET ROLE
   behavior through the existing migrations requires hosted compatibility evidence.
7. Record sanitized bootstrap results and review references. If a step fails,
   keep the worker disabled and reconcile the partial state through a reviewed
   recovery procedure; do not reset/drop a database or reuse roles blindly.

The live procedure has not been executed or validated on AWS. Credential rotation
must update the database password and secret together through a reviewed operator
procedure; no rotation schedule or application refresh implementation is claimed.
Application secrets contain `username`, `password`, `dbname`; host and port come
from stack outputs/Lambda configuration. Runtime credentials never use the bootstrap
secret. The local disposable database harness remains the sole destructive test path.

## Monitoring, privacy and spend response

Only infrastructure metrics and safe codes belong in logs. S3 access logging and
database log export are disabled because they can record keys or SQL. PostgreSQL
statement/duration/parameter logging is suppressed, error verbosity is terse, and
its minimum message/error-statement severity is panic. This sacrifices SQL
diagnostics in development. Verify effective RDS parameters after deployment.
P3-005 must never log the SQS event body, object keys, locator, participant fields,
credentials or SQL exceptions. The shell logs only a generic failure if invoked.
No participant data, tokens or passwords appear in template outputs.

SNS receives metric and budget notifications through one email subscription.
`ApprovedAlertEmail` is a required, syntactically validated, **NoEcho** deployment
parameter without a default. `AlertDestinationApproval` is a separate required
approval-reference parameter; its nonempty value is not itself evidence of owner
approval. No email is invented, hardcoded, put in CDK context, output or a fixture.
NoEcho masks CloudFormation parameter displays; authorized SNS administrators can
still see subscription endpoints. Supply the address privately through the
approved deployment system/CloudFormation console, not a command-line literal,
shell history, committed parameter file or CI log. Only the safe approval reference
is output. Synthetic `.invalid` addresses in format-validation tests are never
subscription values and must never be supplied to a deployment.

**Before the initial cost-incurring deployment**, Shaheer must approve the monitored
destination, its operator, USD 150 budget and confirmation/delivery procedure.
That authorization must explicitly include the outbound SNS subscription
confirmation request; creating the subscription sends that request automatically.
Deploying this disabled stack still starts RDS/NAT charges. A destination parameter
does not prove monitoring is live: SNS confirmation is asynchronous and stack
success does not prove delivery. The initial deployment authorization must include
an attended confirmation window and an already-confirmed independent account
billing notification path covering that window. If that existing path cannot be
verified, do not deploy billable resources; obtain a separately reviewed/authorized
monitoring-first deployment plan. Such a path is not asserted to exist here.

Under separate authorization for outbound messages, the destination owner must
follow the SNS **Confirm subscription** link and an operator must verify an actual
subscription ARN and `PendingConfirmation = false`, not a pending confirmation
placeholder. Check that no unintended subscriptions exist. Then authorize a safe
synthetic topic delivery test and a CloudWatch test-alarm delivery; separately
verify the AWS Budgets publisher policy, all three subscribers and actual budget
delivery using an authorized controlled budget test or observed threshold event.
An SNS test alone does not verify the Budgets service publisher. Do not change the
live USD 75/120/150 thresholds to manufacture evidence, spend money to cross them,
publish a message, set alarm state or resend confirmation without authorization.
Record sanitized timestamps/results, destination approval reference and failures;
keep the email, confirmation token and message contents out of logs/commits.
AWS documents the [SNS confirmation requirement](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-sns-policy.html).

The budget, topic, topic policy and subscription all have **Retain** for deletion
and replacement. This preserves an independent account-wide cost-notification path
after application teardown while retained buckets/queues/secrets/backups incur
charges. A named operator must own and periodically verify that orphaned path;
retention alone does not prove continued delivery. Do not unsubscribe or remove
the budget/topic until retained charges stop or an approved replacement is tested.
No subscriptions, confirmations, test messages or cloud changes occurred locally.
Updates/replacements must inventory any retained old subscriptions and remove an
obsolete destination only under its explicit owner-approved reconciliation plan.
CloudWatch alarms cover DLQ visible count >=1, oldest queue message >=900 seconds,
worker errors/throttles >=1, database free storage <5 GiB and CPU >=80%, each over
five minutes. Partial-batch failures may not increment Lambda Errors: queue age/DLQ
and P3-005 safe application metrics remain necessary. Missing metrics do not alarm.

Shaheer Tariq requested increasing P3-001 #20 from USD 100 to USD 150/month on
**20 November 2026**. The local CDK configuration implements that request. The
19 November owner approval covered the original USD 100 budget; it does not
approve this amendment. The later 20 November Phase 3 ownership decision assigns
the owner-only `production_aws` gate and formal budget acceptance to Shaheer; Nabila
will not participate in Phase 3. Independent security review/QA, hosted CI and
exact-head approval remain required. No bootstrap/deployment approval is recorded
by the budget request or ownership change; see
[Phase 3 governance](../exec-plans/phase-3-governance.md).

Budget alerts are delayed, account-wide warnings, **not a hard USD 150 spending
limit**. At USD 75, inspect queue/DLQ, storage and spend attribution; at USD 120,
pause new benchmark submissions and review projected spend; at USD 150, request
owner direction for authorized shutdown/cleanup. These are operating guidance,
not automated budget actions. Disabling Lambda does not stop RDS/NAT charges.

## Cost estimate (USD, us-east-1, 730 hours/month)

Planning rates checked against public AWS pricing on 19 November 2026; exclude tax,
credits, free tiers and existing account resources. Prices can change. The RDS
instance/storage figures were read from the public regional
[AWS price catalog](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/current/us-east-1/index.json).

| Item | Assumption | Monthly estimate |
|---|---|---:|
| NAT gateway | 1 × 730h × USD 0.045/h | 32.85 |
| NAT public IPv4 | 1 × 730h × USD 0.005/h | 3.65 |
| RDS instance | db.t4g.micro Single-AZ × 730h × USD 0.016/h | 11.68 |
| RDS gp3 | 20 GiB × USD 0.115/GiB-month | 2.30 |
| Secrets Manager | 5 × USD 0.40/month | 2.00 |
| CloudWatch alarms/dashboard | 6 standard alarms + 1 dashboard, conservative no free tier | 3.60 |
| **Idle planning subtotal** | Excludes variable services and retained backups | **56.08** |

Sources: [VPC and public IPv4](https://aws.amazon.com/vpc/pricing/),
[RDS PostgreSQL](https://aws.amazon.com/rds/postgresql/pricing/),
[Secrets Manager](https://aws.amazon.com/secrets-manager/pricing/),
[CloudWatch](https://aws.amazon.com/cloudwatch/pricing/).
The subnet/S3 gateway endpoint itself adds no hourly charge.

A 2,000-photo synthetic OCR exercise illustrates variable spend, not measured
throughput: assume 10 MiB/original + 1 MiB combined variants, stored a full month
(about 21.5 GiB = USD 0.50 S3 Standard at USD 0.023/GB-month), one DetectText call
per photo (about USD 2 at USD 0.001/image), and average 10 seconds/photo at 1 GiB
ARM Lambda (20,000 GB-seconds, about USD 0.27). Allow USD 1–5 for S3/SQS/API
requests, logs, secret reads, NAT processing and small cross-AZ transfers: roughly
**USD 60–65/month total**, given these assumptions. [S3 pricing](https://aws.amazon.com/s3/pricing/),
[Rekognition pricing](https://aws.amazon.com/rekognition/pricing/),
[Lambda pricing](https://aws.amazon.com/lambda/pricing/),
[SQS pricing](https://aws.amazon.com/sqs/pricing/).

50,000 one-pass DetectText calls alone are about USD 50; 50,000 photos at the same
size add roughly USD 12.35/month of storage and about USD 6.67 Lambda at the example
duration, before retries/requests/network costs. Including idle infrastructure,
that example totals about USD 125.10, leaving USD 24.90 under the requested
USD 150 budget before variable costs. This arithmetic uses the existing planning
rates; it is not measured capacity or approval for a 50k run.
The remediation adds no compute/network capacity. Notification requests/deliveries
remain variable costs under [SNS pricing](https://aws.amazon.com/sns/pricing/),
outside the idle subtotal. Retained notification controls do not stop retained
storage, secret or backup charges. The original planning-rate date is unchanged.
Repeated stages, NAT payloads when passing image bytes, RDS CPU credits, storage
growth (30 GiB costs USD 3.45), snapshots/backups and data transfer can increase
cost. Send a permitted S3 object reference to OCR where the adapter supports it,
and measure request/latency/cost in P3-019/P3-020. Interface endpoints, a second NAT,
RDS Proxy and production compute are not included in this stack or estimate.

## Future deployment and teardown (not executed)

Local synth/test requires no credentials or CDK bootstrap. Deploying requires the
separately approved development account, short-lived SSO, owner-recorded
`production_aws` approval, cost/network/IAM review and the release evidence above.
Use `aws sts get-caller-identity` privately and verify the approved account. Never
record its actual ID or credentials in the repository. An operator must review
CDK bootstrap resources and trust separately; use only the reviewed
[restricted bootstrap plan](p3-002-bootstrap-security.md). This task does not run
bootstrap. Required [GitHub protection configuration](p3-002-github-protection.md)
is not enabled by repository files and remains a release blocker until verified.

After approval, an operator can deploy the reviewed disabled stack with the
`ApprovedDevAccount` parameter set to that externally verified ID, the private
`ApprovedAlertEmail` parameter and `AlertDestinationApproval` reference supplied.
The approved runtime boundary must already exist. Do not pass an email in command
arguments or CDK context. Independently review the no-default parameters and
destination/confirmation readiness before authorizing any billable deployment.
The template rules compare the **actual** account and region against the supplied
approved account and `us-east-1`. They prevent accidental mismatch, not a malicious
operator substituting another ID; deployment IAM and the approval record are the
authority. No context flag constitutes approval. Do not point this app at production.

For an authorized teardown:

1. Stop upload submissions and queue producers; disable the event source and set
   concurrency to zero. Record remaining job counts, replay needs and spend.
2. Decide whether to drain or preserve queues and take/verify any needed RDS snapshot.
   Keep the DLQ for investigation; deleting queues loses jobs.
3. Reconcile event/test-data retention, tombstones and deletion deadlines. Buckets,
   queues and secrets are retained; there is no automatic wipe. Backups/snapshots
   also require retention/deletion decisions. Retaining a bucket is not fulfilment
   of the 24-hour deletion or 30-day dataset rule.
4. Explicitly review and disable RDS deletion protection before an authorized
   `cdk destroy`. Removal produces a final snapshot, retains automated backups and
   secrets/buckets/queues and their transport policies, and removes
   Lambda/network/NAT/operational alarms/dashboard. The budget, topic, topic policy
   and approved subscription are retained for continuing cost notifications.
   Verify the final snapshot succeeded before network removal.
5. Inventory retained/orphaned resources, final/automated snapshots, secrets and
   any CDK bootstrap assets. They still incur charges. Recreating the fixed-name
   processing queue after retention needs a reviewed import/reconciliation plan;
   do not blindly redeploy or delete it.
6. Assign custody of the retained budget/topic/policy/subscription, verify actual
   delivery after teardown and reconcile/import them before another deployment of
   the fixed budget name. Do not remove that independent cost-notification path
   while retained resources remain. Delete retained resources only under explicit
   owner-authorized retention/deletion instructions, then verify billing and record
   the sanitized inventory. Retaining TLS policies does not grant data access or
   satisfy deletion deadlines; verify both policies and resource attachments after
   deletion/replacement before declaring teardown complete.
   For replacements, preserve the old resource/policy pair and introduce a new
   logical pair or independently managed policy custody. Do not retarget a retained
   policy in place and assume its old attachment survives: Retain governs deletion,
   not arbitrary update-handler behavior. Review replacement/update change sets
   and verify the old and new policies through separately authorized AWS checks.

No deployment, teardown, AWS account read, live messages, real datasets or payment
activity occurred during implementation. Independent security review, full QA,
hosted CI and exact-head human approval remain outstanding.
