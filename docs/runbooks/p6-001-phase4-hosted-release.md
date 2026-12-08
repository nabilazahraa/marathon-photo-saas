# Hosted Phase 4 release preparation

**Historical preparation proposal, superseded by
[the frozen grouped approval package](p6-001-phase4-grouped-approval.md).**
The build/publication/launcher status, message budget, necessary provider read and
execution sequence below describe the earlier checkpoint, not current readiness.
Use the grouped package and PR #94's final exact-head evidence for execution.

Owner direction, 8 December 2026: prioritize operational Phase 4 on the existing
development environment. This supersedes the earlier drift-repair-first sequence.
Account `089296488629`, region `us-east-1`. **Preparation only: no deployment,
IAM installation, database change, activation or outbound OTP test is authorized.**

## Selected release and carried evidence

Latest merged main selected: `ba196f696d20f092024ed5a1fff34964c851cf1c`.
[Hosted CI](https://github.com/nabilazahraa/marathon-photo-saas/actions/runs/47899012500)
passed all five jobs. The P6 worktree merged it without conflicts. Application,
authentication and migration source were not edited; existing reviews carry forward.

`infra/operations/p6-001/phase4/release.json` seals source and migration hashes.
Full source archive: `0181b2917d01c5ace7e5e61ceaa36040194675d4d7fecc24fbad4a2910f4ad4a`.
Frontend source archive: `c10cc46774bf3cabb463c709b5510110f1d3c3a47d16f4e7a6d040f7c489a69f`.
The existing API task revision 3/image and existing frontend are rollback baselines.
Worker/cleanup deployments, mappings, biometric/provider flags and session stores
stay unchanged. Merged code does not authorize provider use or payments.

Operation R remains DETECTION_FAILED/UNKNOWN: 12 IN_SYNC, seven UNKNOWN, six without
results. Direct reads found no visible discrepancies; the Gen3 renderer reproduced
all 25 deployed resources. The initializer's masked bootstrap ARN was not compared
by value. These limits are documented, not an independent release blocker. Defer
metadata permission repair/retry and non-blocking monitoring/budget improvements.
Recheck only the exact templates, current image/task and IAM/configuration bindings
needed for this deployment; investigate a difference if it affects safety.

## Concrete minimum candidates

`prepare_phase4.py` verifies five private baseline template hashes and the reviewed
SES template hash, then writes local candidates and `phase4/preparation.json`.

| Existing stack | Changes |
|---|---|
| SecurityFoundation | Append SES ceiling guarded by exact API PrincipalArn to shared RuntimeBoundary; preserve existing statements |
| Application | Copy approved existing-email SES restrictions inline into only DemoApi's existing policy |
| HostedSecurity | Exact settings-secret read and CMK decrypt context in TaskExecutionBoundary |
| Ses | Add proxy JSON field to existing encrypted settings; sending stays false |
| HostedRuntime | Exact settings-read inline statements, three ECS secret selectors, exact HTTPS origin, API task revision and staged service reference |
| HostedWebSessions | Add SENSITIVE/ALL proxy and bounded forwarded-hop value to existing production variables |

No stack, secret, key, role, service, app, queue, network or data store is added.
SES still has 17 template definitions/16 active resources in existing-email mode.
Only ApiTask needs physical replacement: an immutable ECS task-definition revision.
UpdateReplacePolicy=Retain preserves revision 3. Phase4ActivateApi=false pins that
old revision while the new task is prepared; true permits rollout after migration.
The initializer definition/image/bootstrap input and all unrelated resources remain
unchanged. No service/app/network/data-store replacement is allowed.

Existing CFN roles deny managed-policy attachment and secret reads. Inline copies
and NoEcho inputs avoid changing those roles or removing denies. Settings names
confirmed against Settings are MARATHON_EMAIL_SENDER_ADDRESS,
MARATHON_SES_CONFIGURATION_SET and MARATHON_PARTICIPANT_PROXY_SECRET. TaskExecution
alone reads the exact settings secret/decrypt context; the API application role
gets sending, not settings-secret access. Shared boundary additions also require
the exact API role, preserving Worker/Upload/Initializer/web effective SES rights.
Check resolved IAM policy sizes privately before installation.

Generate 48 random bytes as a 64-character URL-safe proxy value privately during
approved execution; deliver the same NoEcho input to the existing SES secret and
Gen3. No defaults, outputs, metadata, parameter files, CLI arguments or evidence may
contain it. Preserve sender/configuration fields privately. SENSITIVE/ALL reaches
build and SSR; reads omit the value. Never expose it through NEXT_PUBLIC_/VITE_/
PUBLIC_ or client artifacts. Preserve the existing app, environment entries and
absence of Backend. [AWS variable semantics](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-amplifygen3-app-environmentvariable.html),
[NoEcho limits](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/parameters-section-structure.html),
[role PrincipalArn context](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_condition-keys.html#condition-keys-principalarn).

The proposed P4LoginFeedbackHandling inline policy grants only receive/delete/
visibility/attributes on the exact existing private feedback queue to the named
DeploymentOperator. Its recorded role has no boundary; recheck before installation
and preserve existing policies. Queue contents never enter evidence. Existing
native suppression, encrypted notifications and four alarms carry forward.

## Migration validation

The historical hosted head is 0017; live head/authority still need preflight.
Actual graph: `0017 -> 0018 -> 0021 -> 0020 -> 0019 -> 0022 -> 0026`.
Do not initialize, replay baseline, stamp, autogenerate or downgrade RDS.

`rehearse_phase4.py --pg-bin E:/PostgreSQL/17/bin` uses a new loopback-only disposable
PG17 cluster. Results: missing old-function authority stopped with SQLSTATE 42501;
DDL/head rolled back to 0017. With the narrow grant bridge, upgrade to 0026 passed,
temporary initializer was removed, definer memberships returned to zero, participant
grants/runtime LOGIN attributes survived, and the old contribute_photo_match body,
owner and OID stayed unchanged. No AWS or development database was accessed.

The local supervisor emulates RDS ADMIN. This is not validation of a live launcher.
The final attended launcher must check exact RDS/TLS/head/role attributes, usable
backup/PITR binding and ADMIN capability before any change. It must implement the
reviewed Phase 3 transaction-scoped SET/grant pattern for the exact bib-definer
function: temporary EXECUTE WITH GRANT OPTION to schema owner, intended FaceSearch
grant by real function owner, then removal of the bridge/dependent duplicate.
Public-directory ownership transfer needs temporary initializer authority too.
Bind advisory locking, NOLOGIN on failure, complete cleanup and catalogue checks.
Use a quiescent processing window without disabling the existing pipeline. No
runtime principal receives migration authority or existing initialization rerun.

## Docker-independent artifact preparation

Docker Desktop's Linux engine failed. No alternate local Linux builder/WSL distro
was available. Use the prepared `.github/workflows/phase4-artifacts.yml`, following
the repository's existing native ARM64 GitHub runner approach. It pins source and
archive hashes, imports/verifies ABI/guards without network, exports OCI bytes and
binds the tested image config to its registry manifest digest. Later approved ECR
publication must preserve those manifest bytes; it need not use local Docker.
The frontend job builds Gen3 output on Linux without private runtime settings.

The workflow has read-only contents permission, no AWS credentials/OIDC, no registry
push/deployment/mail or worker build, and seven-day artifact retention. Five new
archive validator tests passed (source/digest/platform/root/path/tamper checks).
It has not run: publishing this P6 branch/draft PR needs the explicit GitHub
instruction required by AGENTS.md. Existing application/SES test suites are reused.

## One final staged approval package

Freeze one manifest after artifact hashes and the attended migration/forwarding
launchers are ready, with security review/QA of new substantive changes, hosted CI
and exact-head human merge. One production_aws decision should conditionally cover:

1. Exact hash/account/stack/IAM/rollback/backup binding, Access Analyzer validation
   with no unresolved findings, then publication to the existing image repository.
2. Owning-stack changes above, sequentially. Keep SES sending false and
   Phase4ActivateApi=false; retain revision 3 while preparing the new task.
3. Exact private in-place migration, verifying target head, ownership/RLS/grants and
   removal/NOLOGIN of temporary authority before allowing rollout.
4. Phase4ActivateApi=true, existing-service circuit-breaker rollout, then exact
   selected frontend deployment to the existing environment. Verify API/database,
   staff frontend/session continuity and unchanged processing configuration.
5. Trusted forwarded-source/hop measurement and spoof resistance without storing
   IPs/secrets. Prepare a bounded private counter probe against a nonexistent
   synthetic registration, not a public diagnostic route. Freeze that launcher and
   its access first. No activation until a unique supported hop value is proven.
6. Existing email identity default/feedback handling, then SES sending-flag update.
   Propose at most two OTP messages to the one existing privately supplied verified
   Gmail recipient, via one synthetic hosted registration and no photos/biometrics/
   payments. Approval must include those fixture writes/messages/cleanup. Test wrong
   code, successful event-bound login/gallery, replay refusal and logout/revocation.
   Codes/cookies/addresses remain private; evidence is fixed pass/fail only. Do not
   repeat the accepted manual sender/inbox test.

No approval per resource/unchanged covered stage. Current preparation authorizes
none of these AWS mutations or hosted tests. Forwarding/launcher/image bindings are
necessary remaining work; formal drift cleanliness is not.

## Cost and rollback

Candidate stack changes add $0/month fixed infrastructure cost; existing SES stays
about $2.80/month plus usage. Freeze variable usage/deadlines for CI/artifacts,
registry storage, one private migration task, brief rollout overlap, frontend build,
API/KMS and at most two messages with the final manifest. No new build service,
domain, secret or key is required.

Keep sending false until safety gates pass; pause it first after an activation
failure. Restore only reviewed prior identity settings. Switch Phase4ActivateApi
false to retained revision 3 and restore the pinned prior frontend/configuration
within approved rollback scope. Preserve stores, session infrastructure and pipeline.
Migrations are forward-only: no automatic database downgrade/restore. Failed
transactions roll back; a committed schema uses the compatible prior application
or reviewed correction. Failed authority cleanup requires NOLOGIN and attended
recovery, never destructive replay. Stop on material baseline differences, health/
IAM failure, unsafe cleanup, unproven forwarding or unapproved data/message scope.

P4-006 stays in progress for dedicated-domain DKIM/SPF/custom MAIL FROM and SES
production-access acceptance. Those do not block verified-email sandbox testing.
