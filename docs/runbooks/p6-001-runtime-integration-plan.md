# P6-001 runtime integration and activation proposal

Prepared 7 December 2026 in the separate P6 worktree, incorporating merged main
`f0e9b1aaec086b81fa0b9877245aa3a19d1b7955`. This is a staged proposal, not authority
to modify HostedRuntime or enable sending. Only the standalone SES operation was
approved under `P4-006-SES-CREATE-20261207` with Revision 1. No P6 change set, runtime
edit, migration, image publication, identity mutation or activation has been performed.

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
Its presence/push time is verified, but its release-commit provenance and inclusion
of P4 login code are **not established**. Do not assume merged code is hosted.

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

This is the next concrete approval request; **not yet authorized or executed**.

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

## Operation I: dormant runtime integration, a later exact release decision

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
   The live registered `AWS::AmplifyGen3::App` schema supports environment types
   PLAINTEXT/SENSITIVE and scopes ALL/BACKEND. This establishes schema capability,
   not proof that BACKEND reaches Next.js SSR: confirm the supported server-only
   delivery mechanism before freezing this release. Preserve the existing app ID,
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
   separate `production_aws` decision identifying the final artifacts/operations.
   Prepare change sets only after that decision. Deploy owning stacks one at a time.
   Recheck API/database/frontend/pipeline health without sending afterward.

Permissions required by I include exact role policy attachments and boundary-version
changes, scoped secret creation/read/KMS context grants, exact ECS task/service update,
Gen3 environment update and separately reviewed edge/monitoring configuration. The
standalone SES role has none of these permissions and must not be expanded for them.

## Operation A: separate identity/default and sending activation decision

After I succeeds, prepare exact activation operations for a separate owner decision:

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

Approval readiness: R is concrete and can be decided independently now. I/A are
reviewable scope proposals whose final hashes, image/migration evidence, proxy-secret
delivery and measured hop value must be completed before execution approval is sought.
