# P6-001 runtime integration and activation proposal

**Superseded for active preparation on 8 December 2026:** follow
[the minimum hosted Phase 4 release plan](p6-001-phase4-hosted-release.md).
The owner deferred metadata-read repairs and non-blocking monitoring work.
The earlier repair-first sequence below is historical and must not be executed.

Prepared 7 December and updated 8 December 2026 in the separate P6 worktree, incorporating merged main
`f0e9b1aaec086b81fa0b9877245aa3a19d1b7955`. This is a staged proposal, not authority
to reconfigure HostedRuntime or enable sending. The standalone SES operation was
approved under `P4-006-SES-CREATE-20261207` with Revision 1. Operation R was separately
approved under `P6-001-RUNTIME-DRIFT-20261207` and executed as recorded below.
No P6 change set, runtime edit, migration, image publication, IAM/identity mutation,
deployment, service restart or activation has been performed.

## Verified starting point

At 18:46 UTC the SES stack and its 16 resources were CREATE_COMPLETE. Sending is
false, TLS/suppression/encryption/policies match, four alarms are OK and both managed
policies have zero attachments. The original sender/recipient verification and inbox
delivery test remain accepted without repetition. No new mail was sent.

The API, database-readiness endpoint and frontend returned HTTP 200. ECS desired/
running counts are 1/1 with healthy targets; both processing functions are Active/
Successful and the worker mapping is Enabled. All 11 existing stack statuses,
timestamps and templates matched the pre-deployment baseline. These are scoped health
checks, not participant end-to-end acceptance or a processing workload test.

Runtime source can reproduce the existing 25-resource template exactly by selecting
the existing Gen3 renderer and current approved origin. Canonical template hash:
`9973a59bf4f33efa5250149c2c3346ae843668932a0460049cd0d7d6f2a3eaf7`.
Network, integration and runtime-owned role comparisons are recorded in
`p6-001-hosted-runtime-drift.md`. The externally owned RuntimeBoundary also matches
source semantically; its document differs only in statement/action ordering and Sids.
No boundary amendment has been applied.

Current task definition: `marathon-photo-dev-api:3`. Existing API image digest:
`sha256:c9902be1c8980004aace9f14953def37d96d491ad75de71bc4453ad6c187d929`.
Its ECR tag identifies commit `30c2888698ddef71039ecccc3bebddcc6cfdd44e`
(Phase 3 PR #70). The historical owner deployment record links this digest prefix
to task revision 3 and PR #70. That source lacks `email_sender.py`, and P4-001 merge
`da7793bbd8942d0339880cbe5828ca885e807833` is later. Tags are not cryptographic build
attestation, but this corroborated mapping establishes that a P4-capable release is
required; do not activate by wiring variables into the existing Phase 3 image.

## Fixed SES handoff

Account `089296488629`, region `us-east-1`:

| Handoff | Exact value |
|---|---|
| SES stack ID | `arn:aws:cloudformation:us-east-1:089296488629:stack/MarathonPhotoDevSes/e14dad30-f26c-11f1-bc0c-0affd86585ef` |
| Configuration set | `marathon-photo-dev-login`, SendingEnabled=false |
| Sender-settings secret | `arn:aws:secretsmanager:us-east-1:089296488629:secret:marathon-photo/dev/ses-settings-BseFEb` |
| Settings CMK | `arn:aws:kms:us-east-1:089296488629:key/41383b40-e313-4657-8bce-8c9aa981def5` |
| Sending policy | `arn:aws:iam::089296488629:policy/marathon-photo/dev/SesLoginSending` |
| Settings-read policy | `arn:aws:iam::089296488629:policy/marathon-photo/dev/SesLoginSettingsRead` |
| Private feedback queue | `arn:aws:sqs:us-east-1:089296488629:marathon-photo-dev-ses-feedback` |

The sender itself is not an output. Resolve it privately at execution and use NoEcho
parameters or private SDK memory when preparing resource-bound IAM statements. Never
commit the sender, resolved identity ARN, proxy secret, challenge/session or recipient.

## Operation R: complete reconciliation evidence before proposing runtime changes

Approved in the active conversation under `P6-001-RUNTIME-DRIFT-20261207`.
Executed once: detection `84dad970-f270-11f1-a7bc-12ffd452010d`, 7 December
19:00 UTC / 8 December 00:00 Karachi. Result **DETECTION_FAILED / UNKNOWN**,
12 IN_SYNC, seven UNKNOWN, six without a drift result, zero modified/deleted
resources reported. Full scope and reconciliation are in the drift runbook.

- Target only
  `arn:aws:cloudformation:us-east-1:089296488629:stack/MarathonPhotoDevHostedRuntime/f0aaa490-ef60-11f1-b619-12ffc0906c65`.
- Use existing authorized development credentials in us-east-1; no IAM amendment.
- Call `DetectStackDrift` for that exact stack, then read
  `DescribeStackDriftDetectionStatus` for only its returned detection ID and paginate
  `DescribeStackResourceDrifts` for the same stack.
- This updates CloudFormation drift metadata/timestamps. It changes no application
  resource configuration, task/image, DNS, sending flag or processing pipeline.
  It has no planned fixed resource charge. It is distinct from the previously
  authorized read-only describe operations, which left status NOT_CHECKED.
- Record statuses, resource coverage and differing property paths only. Do not
  print/save ExpectedProperties, ActualProperties, environment values, secret values
  or provider status reasons. Mark unsupported/NOT_CHECKED coverage explicitly.
- On differences, prepare a scoped reviewed repair; do not repair automatically.
  IN_SYNC alone does not establish unsupported-resource or image/application parity.
  Carry completed source/network/policy checks forward rather than repeating them.

## One grouped approval package for the remaining work

The owner requested compatible operations be grouped. Prepare **one** final package,
with sequential stages and explicit stop conditions, rather than a permission request
for each role, secret or resource. A final owner decision can authorize all unchanged
stages conditionally; stage transitions do not require fresh approval when already
covered. Outbound messages, DNS and production access remain excluded unless explicitly
and separately specified in that final decision.

The local draft is `infra/operations/p6-001/grouped-package.proposed.json`. It is
marked NOT_APPROVED/NOT_EXECUTABLE and contains a concrete read-repair appendix:

- New proposed inline policy `P6RuntimeDriftMetadataReads` on only
  `MarathonPhotoDev-HostedExecution`, plus a candidate version of its existing
  `HostedExecutionBoundary`. All existing statements/denies are preserved; current
  boundary version is v3, with three versions present. No version was installed,
  made default or deleted. Proposed boundary is 5,616 bytes, below 6,144.
- Five observed missing read actions plus three other read dependencies declared
  by the registered log-group provider: GetDataProtectionPolicy, DescribeIndexPolicies
  and DescribeResourcePolicies. This avoids discovering a second metadata denial
  only after another approval/deployment cycle. No log-event or secret-value read
  is proposed by this appendix.
- Resource `*`, restricted to us-east-1, is required for the regional ECS/log/ELB
  metadata APIs that AWS does not support resource scoping for. ListAttachedRolePolicies
  is limited to the exact two runtime roles; GetDataProtectionPolicy is limited to
  the exact runtime log-group ARN forms. The existing ceiling already covers ELB
  describes and exact-group logs operations; only the missing ceiling entries are added.
- Candidate artifacts are `drift-read-addition.proposed.json` and
  `hosted-execution-boundary-read-repair.proposed.json`; their hashes and the baseline
  boundary hash are in the draft. No Access Analyzer submission, independent final
  review or installation of these new documents is claimed.

The final grouped execution order is:

1. Validate/install the exact reviewed read-repair delta and rerun only the exact
   runtime drift assessment; stop on any substantive drift or failed coverage.
2. Apply the reviewed dormant integration described below, including exact release/
   schema operations, private configuration, narrowly scoped role/boundary wiring,
   edge controls and monitored feedback access. Keep sending false.
3. Verify API/database/frontend/processing health and abuse-control readiness, then
   perform the explicitly included identity-default and conditional SES activation
   stage. Stop on any missing prerequisite; no implicit test send.

One important preparation dependency must be solved in the **same final IAM review**:
the current HostedExecution ceiling explicitly denies AttachRolePolicy,
GetSecretValue and KMS Decrypt. Merely adding allows cannot override those denies.
Do not remove them globally or assume that this read-repair appendix permits runtime
secret wiring. Freeze the precise owning deployment-principal design and scoped
exceptions/alternatives together with the final integration templates.

Sources: [ECS DescribeTaskDefinition authorization](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecs.html),
[log metadata actions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_logs.html),
[ELB metadata actions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_elb-v2.html).

## Stage I: dormant runtime integration within the grouped decision

Prepare one reviewed release bundle after R. Keep SES sending false throughout.
The following is its bounded scope; it is **not executable approval** while the
release digest, migration requirements, private proxy handoff and hop measurement
remain unresolved.

1. **Pin application provenance.** Choose a merged, CI-green API/web release that
   contains P4-001. Record source SHA, immutable ARM64 image digest and web artifact
   digest. Establish required database migration head/plan separately with the
   application owner; no automatic migration or new initializer run is approved here.
   Preserve existing worker code/configuration, biometric state and payment-provider
   state. Do not activate other merged product work merely because it is on main.
2. **API sending role and RuntimeBoundary.** Attach existing `SesLoginSending` only
   to `MarathonPhotoDev-DemoApi` through its owning Application stack. Mirror its
   exact permitted identity/configuration resources, sender/region conditions and
   denial semantics in the boundary, using a private runtime sender input. Because
   RuntimeBoundary is shared with other roles, prove their effective permissions
   stay unchanged: no identity-policy attachment to Worker, Upload, Initializer or web.
   If the shared ceiling cannot preserve that invariant, propose a separate API-only
   boundary for review rather than silently widening the shared boundary.
3. **ECS task execution and TaskExecutionBoundary.** Attach `SesLoginSettingsRead`
   only to `MarathonPhotoDev-TaskExecution`. Extend its ceiling for only the exact
   settings secret and CMK decrypt via Secrets Manager with the exact secret
   encryption context. Inject JSON fields through ECS secret selectors:
   `MARATHON_EMAIL_SENDER_ADDRESS` and `MARATHON_SES_CONFIGURATION_SET`.
   Do not grant the API application role settings-secret reads. Preserve current ECR
   and log permissions and all administration denies.
4. **Private participant proxy secret.** Prepare a separate encrypted secret holding
   at least 32 random bytes, generated privately at execution. Proposed name:
   `marathon-photo/dev/participant-proxy`, JSON key
   `MARATHON_PARTICIPANT_PROXY_SECRET`. Reusing the settings CMK avoids another fixed
   key charge, but requires explicitly scoped new secret-context grants in the
   reviewed P6 policies; do not change the already approved SES execution boundary.
   The proposed extra secret adds approximately $0.40/month plus API/KMS usage.
   Do not create it until its exact template and grants are reviewed/approved.
5. **API/web binding.** Inject that same proxy secret into the API and Next.js
   server, never a browser/NEXT_PUBLIC variable or a plaintext template/context.
   The registered `AWS::AmplifyGen3::App` schema supports SENSITIVE with scope ALL.
   AWS documentation confirms ALL reaches build and server runtime; BACKEND reaches
   neither and must not be used for Next.js SSR. Proposed managed delivery therefore
   uses SENSITIVE/ALL with a private secret reference; the build also receives it,
   which the final review must account for. Never export it via NEXT_PUBLIC_/VITE_/
   PUBLIC_ names or write it into build artifacts. Values are write-only and omitted
   from secret reads. A new approved web deployment is required for changes to take
   effect; updating environment metadata alone is insufficient. Preserve the existing app ID,
   roles, URL, session store and existing environment entries; do not add Backend={}
   or recreate hosting resources. Keep secret values write-only and out of evidence.
6. **Forwarded-source and edge protection.** Measure the actual forwarding chain
   without retaining IP addresses or secrets; pin `MARATHON_FORWARDED_HOPS` in the
   supported 1–5 range. Do not accept the default 1 as deployment evidence. Set the
   exact existing HTTPS web origin on both sides, preserve the current CORS origin
   and private API Gateway/VPC Link/internal ALB path. Default-route explicit burst/
   rate throttles are currently absent; propose reviewed limits and alarm/budget
   coverage within P6-001, with no wildcard origin or extra public ingress.
7. **Freeze artifacts and census.** Produce the smallest owning-stack templates and
   IAM documents, actual resource diff, hashes, costs and rollback instructions.
   Expect a new API task-definition revision and an in-place service rollout;
   IAM/secret/edge/Gen3 environment changes must each be enumerated. Require no
   replacement/removal/import of working compute, frontend, storage, database or
   processing resources. If image or initializer/migration changes are required,
   review and approve them explicitly; do not hide them inside email wiring.
8. **Review and deployment gates.** Obtain independent security review/QA of only the
   substantive P6 delta, hosted CI and exact-head human approval/merge. Request a
   single grouped `production_aws` decision identifying the final artifacts/operations,
   separate from the completed R decision and including conditional activation.
   Prepare change sets only after that decision. Deploy owning stacks one at a time.
   Recheck API/database/frontend/pipeline health without sending afterward.

Permissions required by I include exact role policy attachments and boundary-version
changes, scoped secret creation/read/KMS context grants, exact ECS task/service update,
Gen3 environment update and separately reviewed edge/monitoring configuration. The
standalone SES role has none of these permissions and must not be expanded for them.

Sources for secret delivery: [Amplify environment variables](https://docs.aws.amazon.com/amplify/latest/userguide/environment-variables.html),
[CloudFormation EnvironmentVariable](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-amplifygen3-app-environmentvariable.html).

## Preparation verification (8 December 2026)

The incorporated main SHA `f0e9b1aaec086b81fa0b9877245aa3a19d1b7955` has a
successful [hosted checks run](https://github.com/nabilazahraa/marathon-photo-saas/actions/runs/47889119172):
web, secrets, infrastructure, API/database and the aggregate gate all succeeded.
This verifies that main baseline, not the unpushed P6 proposal.

Local `scripts/check_repo.py` passed: one migration head (0022), repository/task
conventions and the frozen v0.2 baseline. Offline proposal checks passed for both
artifact hashes, the recorded boundary baseline hash, preservation of every existing
boundary statement/deny, all eight finite metadata-read actions and their region/
resource restrictions, policy sizes (5,616-byte boundary and 1,024-byte inline policy),
coverage arithmetic (12 + 7 + 6 = 25), and absence of email literals. These checks
made no AWS calls. `git diff --check` passed. Existing SES tests and independent
reviews were carried forward; no new final-package review or hosted P6 CI is claimed.

Draft package SHA-256:
`2160040bfd7465332af417af9ce3c2e8b19ebd2dd4e96cb078012cc8da2b338f`.
Its status remains `DRAFT_GROUPED_PACKAGE_NOT_APPROVED_NOT_EXECUTABLE`.

## Stage A: conditional identity/default and sending activation in the grouped decision

After I succeeds, execute only the exact activation operations explicitly included
in the final grouped owner decision; do not request approval per individual resource:

1. Read/store privately the temporary identity's prior configuration-set default and
   feedback-forwarding state. Under the new approval only, set its default to
   `marathon-photo-dev-login`; disable feedback forwarding only after the encrypted
   destination is confirmed operational. Never recreate or reverify this identity.
2. Grant the approved same-account feedback operator only the necessary receive/
   delete/visibility actions on the exact private queue, with a documented one-day
   handling process and privacy controls. Its current queue-policy exception is
   deliberately not an identity permission. Verify effective restrictions with
   simulations before permitting any payload read; never export feedback to evidence.
3. Confirm default and explicit configuration agree, account suppression remains
   enabled, quota/verified-recipient constraints are satisfied, and alarms/operator
   coverage and P6 edge controls are ready. IAM cannot require the configuration-set
   parameter's presence; identity default is a required activation invariant.
4. Prepare an UPDATE of **MarathonPhotoDevSes only**, with the previously reviewed
   parameters and private sender retained, changing only SendingEnabled=false→true.
   Inspect the exact change set; do not create it under the current CREATE approval.
   Enable only after the explicit activation decision. This new decision must state
   whether any outbound test is allowed; enabling alone does not authorize a send.
5. Keep sending tests/simulator feedback and participant OTP acceptance in a separate
   explicit outbound-message authorization naming private verified recipients and
   bounded message count. Do not repeat the already accepted manual sender/inbox test.

Future dedicated-domain DKIM/SPF/custom MAIL FROM and SES production-access submission
remain separate P4-006 decisions; no request or DNS operation is included in R/I/A.

## Rollback and stop conditions

During I keep sending false. Stop on health regression, resource replacement,
unexpected permission or boundary expansion, missing private configuration, unresolved
drift or incomplete release/migration provenance. Use CloudFormation automatic rollout
rollback for the exact approved owning stack, preserving the pinned prior task/image
and web artifact. Restore only the specifically changed role attachments/boundary
versions/environment fields under that release's recorded rollback scope. Do not
delete shared stores, keys, feedback, existing roles or the working processing pipeline.

During A, pausing the exact configuration is the first approved rollback action;
restore the recorded identity default/forwarding state privately if included in that
decision. Retain encryption, policies, feedback and secret inventory until separately
approved cleanup. No stage implicitly authorizes DNS, production access, real data,
live payments, biometrics or broad workload tests.

Approval readiness: R is finished, with a failed visibility result recorded honestly.
The single grouped repair/I/A package is still a reviewable preparation draft. Final
source/artifact hashes, image/schema evidence, measured hop value, complete IAM design,
resource census and independent review/QA must exist before its execution approval is
requested. No repeated approval is requested now for the already covered R operation.
