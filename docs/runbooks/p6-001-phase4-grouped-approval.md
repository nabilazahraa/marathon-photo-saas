# Hosted Phase 4 grouped approval package

Account `089296488629`, region `us-east-1`. Frozen proposal:
`infra/operations/p6-001/phase4/operation.json`. Its SHA-256 and the full final
PR #94 head identify the original approval. PR94 was approved and merged, but its
manual prerequisites attempt stopped before writes. The narrowly scoped
[R1 amendment and manual continuation](p6-001-phase4-amendment-r1.md) supersede the
zero-findings gate and require a new exact-head/hash approval before continuation.
Current assignment authorizes preparation/read-only evidence only.
PR105 subsequently merged; its second prerequisites failure is addressed only by
the [R2 diagnostics/recovery amendment](p6-001-phase4-amendment-r2.md), requiring
another exact-head/hash owner decision before manual continuation.
PR110 then merged and prerequisites succeeded. The interrupted ECR publication and
all remaining paths are covered by the [R3 all-stage amendment](p6-001-phase4-amendment-r3.md).
R3 preserves completed prerequisites and all three journals; its new hash/approval
is mandatory before continuation. CI monitoring is handed to ChatGPT/owner.
PR111 then merged; publication and the first two dormant stack updates succeeded.
The exact bootstrap read grant and continuation from HostedSecurity require the
[R4 amendment](p6-001-phase4-amendment-r4.md), its new hash/head approval, and
authenticated preservation of all four original journals and consumed budgets.
PR112 merged, but its read-only recovery rejected CloudFormation's verified deletion
of RuntimeBoundary v2. The [R5 exact-transition correction](p6-001-phase4-amendment-r5.md)
requires a fresh head/hash decision, preserves the R4 approval, and creates only an
exclusive R5 continuation after all live recovery guards pass.

## Reused release and verification

Application source `ba196f696d20f092024ed5a1fff34964c851cf1c` has
[green application CI](https://github.com/nabilazahraa/marathon-photo-saas/actions/runs/47899012500).
Prior preparation head `4b1cc9fca8999818eb55752ea90ee61546d97820` has
[all five checks green](https://github.com/nabilazahraa/marathon-photo-saas/actions/runs/47919628434):
API 1,981 passed/four skipped/72 subtests; web 391; infrastructure 1,271;
secrets/aggregate passed. Independent security and QA passed there.
Those reviews, the original disposable migration rehearsal and SES verification
carry forward. Application, auth, email sender, worker and migration source have
not changed. PR #94 is the record for new-delta reviews and final hosted checks.

[Native artifact run 47919628465](https://github.com/nabilazahraa/marathon-photo-saas/actions/runs/47919628465)
successfully built the ARM64 API and Linux frontend without AWS credentials.
Both downloaded artifact ZIP hashes and every OCI blob were verified. Local
sealed copies remain under ignored `infra/.tools/phase4-artifacts-47919628465/`;
GitHub retention is seven days. No rebuild is needed or proposed.

| Artifact | SHA-256 |
|---|---|
| API OCI tar | `83f0c6f71aad310947c5666198492e6b2134387f14b8e8f54dbf13518bb9e9cf` |
| API manifest | `fffaa244ae134b9ff13d35869ac0bdc5266ffabf9051b1e0479e7e69ad2438ea` |
| Frontend build tar | `aeb26303c9a9d470e7d867dad150c525b60459b996f5f215d50866d09789b514` |
| Portable prebuilt ZIP | `c6eceadce5572ea6190835fd519f060087fc0f8356ed5b50b76d9e3324ff19a3` |

The deterministic ZIP contains the existing build unchanged, without injected
settings. AWS documents that [prebuilt ZIPs upload without a build](https://docs.aws.amazon.com/cli/latest/reference/amplifygen3/deploy.html).
PR artifact checks verify the historical run and digests; only explicit workflow
dispatch builds again. New checks exercise launcher protocols/failure paths and
the new adapter's six disposable PG17 cases, including real SQL rollback and
counter cleanup. They do not repeat the broad application/SES review cycle.

## Exact resource and IAM scope

| Existing owner | Change |
|---|---|
| SecurityFoundation | Exact API PrincipalArn-bound SES ceiling in RuntimeBoundary |
| Application | Verified-sender/configuration-set constrained SES inline policy on DemoApi only |
| HostedSecurity | Exact settings-secret/KMS-context read in TaskExecutionBoundary |
| Ses | Proxy field in existing encrypted settings; sending false until activation |
| HostedRuntime | Execution settings access, three secret selectors, web origin, retained API revision and staged service switch |
| HostedWebSessions | Existing production SENSITIVE/ALL proxy and bounded forwarded-hop value |
| HostedExecution identity/boundary | One regional ecs:DescribeTaskDefinition provider read |
| DeploymentOperator | Temporary P6Phase4Release inline policy, deleted after acceptance/rollback |

No new stack, role, secret, key, app, service, network, queue or store. Only
ApiTask's immutable revision may be physically replaced; Retain preserves revision
3. Initializer revision 4 stays unchanged. Private tasks reuse the new API revision
with the existing Initializer role override, without another task definition.

Settings names verified against Settings: `MARATHON_EMAIL_SENDER_ADDRESS`,
`MARATHON_SES_CONFIGURATION_SET`, `MARATHON_PARTICIPANT_PROXY_SECRET`.
Read private values only in memory at approved execution. Pass the same private
64-character proxy through NoEcho SDK inputs to SES settings and Gen3. No parameter
files, CLI secrets, client/public variables, outputs or real-address evidence.
TaskExecution reads only the exact settings secret/KMS context; DemoApi gets
constrained sending, not settings access. Other runtime permissions stay intact.

Resolve and Access Analyzer validate all seven exact identity policies before IAM
writes. R1 permits only the reviewed literal-asterisk RuntimeBoundary warning with
exact statement/path/span binding; every unexpected or incomplete result stops.
Check trust/policy hashes, preserved denies, boundaries
and aggregate sizes. Authorize RunTask/PassRole only after verifying the exact new
API task ARN/image; no family wildcard. IAM restricts cluster/ECS Exec; launcher
preflight fixes private subnets/security groups/public-IP-disabled configuration.
RunTask lacks the service-only subnet/public-IP condition keys. DescribeTaskDefinition
requires Resource `*`; its regional read is necessary for the provider's update,
not broader drift repair. [ECS authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecs.html).

## Approval and staged execution

Require final exact-head human review/merge and one recorded `production_aws`
approval covering this manifest, staged operations, bounded synthetic test and
rollback. Previous SES CREATE/drift approvals and AWS login do not cover this.
After human merge, fetch main. The launcher binds both merged ancestry and every
committed package byte to the approved head. A private detached JSON record has
exactly `manifestSha256`, `reference` (P6-001-prefixed owner reference), `approvedBy`
(nabilazahraa or Shaheer Tariq), `approvedHead` (full SHA), `gate` (`production_aws`).
No actual approval record is pre-filled or committed.

Offline verification, using the locked API Python: `python infra/operations/p6-001/phase4_deploy.py`.
After approval, run stages once in order with
`python infra/operations/p6-001/phase4_deploy.py --execute --approval <private-record> --stage <stage>`.

1. `prerequisites`: binding, policy validation and scoped IAM installation.
2. `publish-api`: original OCI bytes to existing immutable repository/tag
   `p6-phase4-ba196f6`; reuse identical digest, reject conflicts.
3. `dormant`: six serialized owning-stack UPDATE change sets, only frozen logical
   IDs. Keep sending false/service on revision 3; verify executed change sets,
   final templates/parameters and sealed task before granting that exact task.
4. `migrate`: owner keeps uploads quiescent; queue visible/inflight/delayed counts
   zero. Require encrypted automated backup under 24 hours and PITR under 15
   minutes. Verify live head 0017, RDS identity/TLS/source/ADMIN/logging first.
   Run pinned in-place graph 0017→0018→0021→0020→0019→0022→0026 with transactional
   DDL, exact temporary authority, cleanup/NOLOGIN/catalogue checks. No replay,
   stamp, downgrade or pipeline toggle.
5. `api`: activate the sealed revision on the existing service after migration
   succeeds; verify liveness/readiness/frontend and unchanged pipeline fingerprints.
6. `frontend`: upload exact prebuilt ZIP to existing app/production, no backend,
   source build/create/destroy/install. Await successful 100% alias and health.
7. `forwarding`: private known-egress probe, two real Next server-action requests
   plus direct-API spoof control, absent random event/nonce `.invalid` addresses.
   Try hops=1 initially; only clean unsuccessful source measurement permits the
   next of at most five values, changing only the bounded web parameter and
   redeploying the same ZIP. Protocol/HTTP, timeout, authority and cleanup failure
   stop. Delete only nonce email counters; retain shared source counters. No email.
8. `activate`: recheck IAM, health, TLS, suppression/four alarms and verified
   sender; set existing configuration-set default, disable identity email feedback
   forwarding, then enable sending through SES stack. Keep sandbox mode.
9. Attended smoke then `acceptance`: existing authorized staff roster UI creates
   one fresh synthetic registration in an owner-designated existing published
   synthetic event without photos. Recipient is the previously verified address,
   entered privately. Run `phase4_otp.py --execute --approval <private-record>`;
   hidden prompts and memory-only cookies. One challenge/no resend; existing SDK
   allows up to three SES submission attempts. Check wrong code, event-bound
   login/gallery, wrong-event/replay rejection, secure cookies, logout/revocation.
   **After success or failure**, replace the registration email through the staff
   roster flow with fresh `.invalid`, revoking auth state. Record only boolean
   cleanup attestation, never addresses/codes/cookies/bodies. Pass private
   `--evidence` JSON exactly
   `{"syntheticRegistrationEmailRemoved":true,"syntheticFixtureOnly":true}` after
   actual cleanup; acceptance also checks authenticated OTP journal evidence.
10. `cleanup-permissions`: remove only temporary P6Phase4Release. Keep minimum
    provider read and runtime settings/sending policies.

HMAC journal records attempts before mutations and private budgets before RunTask.
Unfinished stages fail closed against retry. Maximum six private tasks, 15 minutes
each. Fixed task logs allow bounded delivery lag without task reexecution.
SIGTERM enters cleanup; hard kill/lost database connectivity cannot guarantee it.
Reconcile NOLOGIN/authority before further rollout; recovery outside this finite
package needs separate review/approval. Never fabricate a cleanup attestation.

## Preflights, cost and rollback

AWS authentication expired during final preparation. Execution must refresh live
checks. `log_min_messages` must already be fatal/panic alongside inherited SQL
error privacy checks; its live value could not be refreshed. A mismatch stops
before database writes. No parameter change is included. Backup, authority, masked
bootstrap input and current template/image bindings remain execution preflights.

Existing SES is approximately **$2.80/month plus usage**. Proposed fixed increase
is **$0/month**. Approve **up to $1 incremental release usage** for bounded private
Fargate tasks, brief rollout overlap, existing ECR storage, prebuilt Gen3 uploads/
optimization, API/KMS and one challenge/up to three submissions. Finite operation
counts/deadlines are stop limits; no workaround build or extra infrastructure.

Approved rollback uses `--stage rollback` with the same manifest/record. Qualify
live templates first, including partial dormant failure: disable sending where
SES candidate applied, switch to retained API revision 3, restore production
frontend alias **hd60e8v4w3** at 100%, restore recorded prior identity defaults/
feedback, verify health/pipeline. Missing new parameters/task ARN do not force
installing an unapplied candidate. Unstable/unreviewed stacks stop for inspection.
The same decision covers exact temporary permission reinstall/removal for rollback.
No SQL downgrade/restore/init/replay or store deletion. Committed migrations keep
the compatible old application; failed SQL transactions roll back DDL/head.

Operation R remains DETECTION_FAILED/UNKNOWN: 12 IN_SYNC/seven UNKNOWN/six without
result. Direct comparisons found no visible discrepancy and Gen3 renderer matched
all 25 resources; masked initializer input remains a limit. Formal drift status,
monitoring/budget improvements and broader metadata fixes stay deferred. No worker
deployment, biometric/payment/provider use, DNS/domain work or production-access
request. P4-006 domain authentication/production access and P6 monitoring acceptance
remain outstanding; neither task is marked complete by this release.
