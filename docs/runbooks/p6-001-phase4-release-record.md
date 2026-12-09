# P6-001 Phase 4 hosted release: record

Summary of the one-time Phase 4 release to the hosted development stack (account
089296488629, us-east-1), 8-9 December 2026. It replaces the 16 per-amendment runbooks
(R1-R12, grouped approval, hosted release, runtime integration plan, drift assessment), which
remain in git history and in the PRs below. For routine operation of the stack, see
[hosted-dev-operations.md](hosted-dev-operations.md).

## Outcome

| Stage | Result |
| --- | --- |
| prerequisites, publish-api, dormant | Done by the launcher (R1-R9) |
| migrate | Done: one private task on API task definition rev 4, exit 0; the database is on the Phase 4 schema (R11 run, recorded by R12) |
| api | Done: `Phase4ActivateApi=true`, the ECS service is on rev 4, health 200 (R12) |
| frontend | Done: Amplify deployment `3qp7yg46il` (prebuilt artifact) SUCCEEDED and the `production` alias routes 100% to it; launcher read-back timed out, verified by hand |
| forwarding | **Outstanding.** `ParticipantForwardedHops` stays 1; the forwarded-source proof is required before the P4-005 pilot |
| activate | Done by hand: sender on configuration set `marathon-photo-dev-login`, feedback forwarding off, Ses stack `SendingEnabled=true`. SES account is still in the **sandbox** |
| otp | **Not run.** See "Sandbox OTP blocker" |
| acceptance cleanup | **Open.** Synthetic registration `p6-OTP-01` stays in event "OCR test 2"; the product has no way to delete or withdraw a registration |
| cleanup-permissions | Done: temporary inline policy `P6Phase4Release` deleted from `MarathonPhotoDevDeploymentOperator` |

The operator role trust still lists `nabila-admin` and `shaheer-admin`. The rollback frontend
deployment is `hd60e8v4w3`; the rollback API task definition is `rollback.apiTaskArn` in
`infra/operations/p6-001/phase4/operation.json`. The database migration has no rollback.

## Decisions (all `production_aws`)

- `P6-001-PHASE4-20261208`: grouped approval of the frozen package (PR #94).
- Amended decisions per amendment, each recorded on its PR: R1 #105, R2 #110, R3 #111, R4 #112,
  R5 #113, R6 #114, R7 #115, R8 #116, R9 #117, R10 #118, R11 #119, R12 #120.
- `P6-001-phase4-manual-20261209` (nabilazahraa, 9 Dec 2026, in conversation): finish by hand as
  `nabila-admin`, covering the frontend alias, keeping hops at 1, SES sending on in the sandbox,
  one synthetic OTP (at most three sends), registration cleanup and deleting `P6Phase4Release`.
  Nothing else.
- 9 Dec 2026: the owner briefly approved SES production access, then withdrew it before any
  request was submitted. The account stays in the sandbox.

## Why it took twelve amendments

The launcher was frozen: `phase4/operation.json` binds the SHA-256 of every launcher file, and
each approval binds that manifest. Any fix meant a new amendment, an exact-byte patch, a new HMAC
journal and a new decision. The failures, in short:

- IAM boundary warnings, missing diagnostics, and interrupted ECR publication recovery (R1-R3).
- IAM gaps found live: bootstrap-version read, boundary version transition, provider
  intersections, policy size, CloudTrail lookup, and the `ecs:enable-execute-command` condition (R4-R9).
- Operator trust: `nabila-admin` added (R10); IAM returns principals in random order, so the
  read-back compares them sorted (R11).
- `aws login` credentials last 15 minutes and renew at about 300 s, which conflicts with the
  launcher's 600 s floor. The base session now refreshes with a 120 s floor (R12).
- The Amplify Gen3 CLI hangs on this operator machine because IPv6 to
  `amplifygen3.us-east-1.api.aws` times out. This stopped the launcher at frontend and led to
  manual completion.

## Sandbox OTP blocker

No code email was sent: SES recorded zero sends, and the API logged "participant sign-in code
delivery failed". In the sandbox:

1. the recipient must be a verified SES identity, and
2. SES also authorizes `ses:SendEmail` against the recipient identity. Both the API role's inline
   policy and the `RuntimeBoundary` permissions boundary deny every resource except the sender
   identity and the login configuration set (`DenyOtherSendingResources`). IAM simulation with
   the real sender context allows the sender and the configuration set and denies the recipient.

The owner's test address has since been created and verified as an SES identity. Neither policy
was changed. Either SES production access (needed for the pilot anyway), or a reviewed and
temporary recipient exception in both policies, unblocks the OTP test.

## Outstanding before the P4-005 pilot

1. Forwarded-source proof (the launcher's private forwarding task, `phase4_forwarding.py`).
2. One synthetic OTP login end to end.
3. A way to remove synthetic registrations, then remove `p6-OTP-01`.
4. SES production access decision.
5. Decide whether `shaheer-admin` stays in the operator role trust.
6. P6-001's own monitoring, budget and edge acceptance (not part of this release).

The launcher code in `infra/operations/p6-001/` stays for now because item 1 uses it.
