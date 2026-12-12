# Phases 4-6 fast track (7-11 December 2026)

Owner request (nabilazahraa, 7 December 2026, active conversation): deliver Phases 4, 5
and 6 in four days as a complete working product, then improve from there. She gave
permission to change the delivery process (sub-tasks per phase, independent review and
QA on every change). This record sets that lighter process for P4, P5 and P6 only.
Phase 3 records and their rules are unchanged.

## Target
A full participant journey on the hosted development stack with synthetic or
separately authorized test data and sandbox payments: upload, processing, review,
email OTP login, bib and selfie gallery, purchase, clean download. Then the real pilot,
which the owner approved on 7 December 2026 (see decisions below). Live payments and
every AWS deployment still need their own owner decisions (`payment_provider`,
`production_aws`).

## Process
- One task per vertical slice (API, web and tests in one PR): `tasks/P4-001..007`,
  `P5-001..005`, `P6-001..006`. No sub-task or per-review inspection records. Owner gate
  decisions are still recorded separately: the task's `approvals_required` plus the
  owner's dated decision.
- Review by risk, once per PR at its final head, by a fresh subagent of the same tool
  that did not write or edit the change (the 22 November owner rule):
  - `protected` slices (participant login and sessions, biometrics, payment webhook,
    merchant accounts, entitlements and downloads, migrations and RLS, production stack,
    deploy roles and edge rules): one security review plus QA. Fixes land in the same
    PR; only the delta is re-reviewed and the last report names the final head.
  - other slices: hosted CI and `/code-review` or the Codex equivalent.
  - every PR: an exact-head approval from nabilazahraa or Shaheer Tariq before merge.
- This applies to P4-P6 task PRs. A `chore/` change to a protected file such as
  AGENTS.md keeps the standard tier.
- The PR description is the evidence record. One progress section per phase is added
  to this file; no per-review exec-plan documents.
- Mandatory invariants in AGENTS.md stay in force.

## Owner decisions recorded
- 7 December 2026: the process above.
- 7 December 2026: selfie face search is a key feature and is in Phase 4 scope. The
  owner directed that the "Unresolved" list at the end of
  `docs/database/biometric_data_lifecycle.md` does not block building it. The rest of
  that document (two consents, consent ledger, deletion tracking) remains the design.
  The biometrics invariant in AGENTS.md is unchanged; its gates are met by the consent,
  identity-binding and deletion work in P4-003 and P4-004 plus the decisions below.
- 7 December 2026, `biometric_policy` and `retention_deletion` decisions by the owner:
  - Selfie and query images are deleted within 24 hours.
  - Event face data is deleted at gallery close or 90 days after the event, whichever
    is first.
  - Selfie search is open to every registered participant: no age limit and no guardian
    step. (An adults-only rule was recorded earlier the same day and replaced by this.)
  - Strong face matches (at or above the similarity threshold) are shown to the
    enrolled participant right away. Staff do not review face matches at all; matches
    below the threshold are dropped. This revises decision #10 and D-03 for face
    matches only; bib matches keep their staff review.
- 12 December 2026 (active conversation, task P4-012): staff approval of bib matches is
  removed when the number was read on a person in the photo (its text centred inside a
  person the recognition provider found). Numbers read off a person (banners, signs,
  distance markers and other background) still wait for staff, as do photos read before
  P4-012 or whose person detection failed. No OCR confidence floor. Runners may hide any
  photo shown without staff approval with "This isn't me", bib-found ones included. This
  revises decision #10 and D-03 for those bib matches; staff may still reject any match.
  A staff correction of a misread bib read on a person shows the photo to the runner the
  corrected number names at once (same conversation, after QA).
- 7 December 2026, owner override as `biometric_policy` authority: the items in the
  biometric document's "Unresolved" list that her decisions do not settle (jurisdiction
  and lawful basis for indexing, provider deletion proof, external deletion SLAs, legal
  audit retention) do not need to be decided before the pilot or before production
  launch. They stay listed as open, for information only.
- 7 December 2026: Shaheer Tariq may approve as well as the owner. For P4-P6 he may give
  exact-head PR approvals and merge, decide hosted development stack deployments
  (`production_aws`) and approve the throughput-run spend. Production bootstrap or
  deployment, live payments, real participant data and biometric policy stay with
  nabilazahraa (the implementing session's reading of her instruction; she can widen it).
- 7 December 2026: a real pilot will be run (task P4-005). The owner approved it as the
  `real_participant_data` authority and holds the dataset, authorization, consent and
  deletion details herself; they are not recorded in the repository.

- 7 December 2026: participant login uses a one-time code emailed through AWS SES
  instead of a Magic Link (task P4-001). Where AGENTS.md and the delivery plan say
  Magic Link for Phase 4, read email OTP; the session rules are unchanged.

- 7 December 2026: participant identity is the roster email. A code is sent only to the
  email registered for that bib; without it there is no selfie upload and no photo
  viewing. No extra selfie-to-photo matching step and no separate email-recovery flow.

- 7 December 2026: the owner accepted the remaining risk of email-only binding for
  selfie search (a registered participant could enrol a photo of someone else; this departs from
  the SRS FR-AI-05 acceptance text), with
  one enrolled face per registration and recorded searches as limits.

## Implementation defaults (chosen by the implementing session, changeable)
- Face indexing is per event, off by default, turned on by the organizer with a
  recorded attestation.
- Selfie search needs a live OTP-verified session, enrollment consent and search consent.
- Withdrawal triggers provider deletion, confirmed by the provider response.
- The similarity threshold value is set from the measured false-positive rate.

## Open
- Payment provider: the owner will name it later (decision of 7 December 2026). Until
  then P5-001 to P5-003 are built and tested against the adapter's free test mode;
  the real provider integration in P5-002 and the provider-specific part of P5-005
  wait for her choice; the rest of P5-005 is built on 10 December.
- Test faces for development are synthetic or people who agreed.
- Deferred after the fast track: real-image OCR benchmark (P3-019, needs a consented
  dataset) and any move from the current hosted runtime to ECS/ALB.

## Parallel tracks and two tools
Owner decision (nabilazahraa, 7 December 2026): Shaheer Tariq's Codex sessions work
alongside Claude. Each task file names its `assignee`. A task and its branch belong to
one tool only.

| Track | Tool | Tasks | Paths owned |
|---|---|---|---|
| A Participant | Claude | P4-001, P4-002, P4-004, P4-007, P4-005 | apps/api participant code, apps/web participant pages, upload fixes |
| B Face | Claude | P4-003 | apps/api worker and face code |
| C Commerce | Claude | P5-001, P5-002, P5-003, P5-005 | apps/api commerce code, apps/web checkout pages |
| D Operations | Codex | P4-006, P6-001, P6-002, P6-004, P6-006, P5-007 | infra/, .github/, runbooks |
| E Invoices and tests | Codex | P5-004, P6-005 | apps/api invoice code, apps/web admin invoice pages, e2e tests |
| F Acceptance | Claude | P6-003 | acceptance evidence only |

P5-007 (added 9 Dec 2026, requested by P5-003): the download role for entitled original downloads on the hosted
development stack (infra only; the API side is Track C, PR #128). Listed under Track D because it changes infra/;
nabilazahraa names the tool that does it, given the 9 Dec 2026 task transfers (see tasks/P5-007.yaml).

Workflow:
1. Every task waits on the shared-contract PR. Claude writes the shared contract (API paths, one block of migration numbers per
   track, the participant-session interface) and it merges to main first.
2. Every track branches from main as `task/<ID>-<slug>` in its own worktree, rebases
   on main at the start of each day, and touches only its owned paths. A change needed
   in another track's paths is requested from that track, not made directly.
3. Review is by a fresh subagent of the same tool that did not write or edit the
   change: Claude subagents review Claude's PRs, Codex subagents review Codex's. The
   review report goes in the PR. There is no cross-tool review (owner decision,
   7 December 2026).
4. nabilazahraa or Shaheer Tariq gives exact-head approval and merges. A migration's parent is the head
   on main at its last rebase; reserved numbers are identifiers, not a merge order.
5. One person deploys to the hosted development stack at a time, only after merge and
   on a recorded `production_aws` decision for that deployment from nabilazahraa or
   Shaheer Tariq.
6. P6-003 acceptance runs last, using the P6-005 suite.
7. P4-001 and P4-006 run side by side on 8 December. P4-001 is built and tested against
   a fake email sender; P4-006 deploys the SES sender by 9 December so login can be
   checked on the hosted stack with verified test addresses. SES production access is
   needed only for real recipients (the P4-005 pilot).

Added on 7 December because of the extra capacity: P5-004 platform invoices, P6-004
synthetic throughput run, P4-004 staff handling of privacy requests and face settings,
P6-005 automated browser suite.

## Carried over from Phase 3
The owner confirmed Phase 3 exited on 7 December 2026. The hosted worker pipeline is
running. Follow-ups from `phase-3-stage3-completion-2026-12-07.md` are picked up here:

| Item | Where |
|---|---|
| HostedRuntime stack has drifted from the code | P6-001, before any other change to that stack (Codex). P4-006 adds a separate SES stack and may deploy first only if it leaves HostedRuntime untouched |
| P3-002 MS-03 and MS-08, deferred to Phase 4 | P6-002 (Codex) |
| Web uploader sends three uploads against a limit of two (503s); MPO photos rejected; branding upload 503 | P4-007 (Claude, track A), before the P4-005 pilot upload |
| Delete both OCR events' photos and the local dataset by 14 December 2026 | Owner deadline; Claude runs it on her go-ahead |
| OCR scoring deferred (P3-019) | Covered by the bib accuracy numbers in P4-005 |

## Merging
Main is protected: pull request required, the `checks` run must pass on a branch that is
up to date with main, conversations resolved, no force push, rules apply to admins.

- Only nabilazahraa or Shaheer Tariq merges, one PR at a time, in the sequencing order;
  they tell each other before merging so two merges never overlap. No tool merges.
- Before merge: `checks` green on the exact head, the review report names that head,
  the branch is up to date with main, and the approval comment quotes the head SHA.
- Updating a branch from main with no conflicts does not need a new review; CI reruns
  and the approver approves the new head. A conflict resolution is reviewed as a delta.
- After each merge, wait for the `checks` run on main to pass before the next merge.
  The other open PRs then update from main.
- The shared contract registers each track's router, schema module and migration
  numbers up front so tracks do not edit the same shared files. The contract PR adds
  a CI check that fails on more than one migration head or a reused number.
- Migrations in P4-P6 only add (new tables, columns, grants). A bad merge is undone
  with a revert PR; the database stays compatible with the previous code.
- Deploy to the hosted development stack only from main, then run the P6-005 suite.

## Check against the phased delivery plan (7 December 2026)
Added after comparing with `phase-delivery-plan.md`: P5-005 organizer merchant
onboarding, P6-006 production environment definition, later P4-006 SES and P4-007
upload fixes, and extra acceptance lines in
P4-001, P4-002, P4-003, P5-001 to P5-004 and P6-003. Every task also carries the
cross-cutting rules: audit events (FR-OPS-03) and tenant negative tests (NFR-SEC-01).

Second check on 7 December against the SRS text of every Phase 4-6 requirement:
acceptance lines added for FR-AUT-04, FR-AUT-06, FR-AI-03, FR-AI-04, FR-AI-05, FR-GAL-01,
FR-GAL-04, FR-OPS-04, FR-PAY-01, FR-PAY-04, FR-PAY-06, FR-PAY-07, FR-PUB-04, NFR-SEC-02,
NFR-REL-02, NFR-REL-03, NFR-OBS-01, NFR-CST-01, NFR-PER-01 and NFR-PRV-01.

Phase acceptance items the fast track does not meet, by design:
- Phase 6: a 50k-photo, 10k-registration rehearsal; production deployment; approved
  merchant terms.
- Requirements the delivery plan lists as not yet mapped (FR-PUB-05, FR-ORG-08,
  FR-UPL-08, FR-AUT-07, FR-AI-08, FR-AI-09, FR-GAL-06, FR-GAL-07, FR-PAY-08,
  FR-BIL-05, FR-OPS-05) remain unassigned.

## Schedule
| Day | Claude | Codex |
|---|---|---|
| 7 Dec | Decisions, shared contract | Read AGENTS.md and this record; set up worktrees |
| 8 Dec | P4-001, P4-003 indexing, P5-001, P4-007 | P4-006 (first: access request has an AWS wait), P6-001, P5-004, P6-005 skeleton |
| 9 Dec | P4-002, P4-003 selfie search, P5-002 | P6-002, P6-005 flows |
| 10 Dec | P4-004, P5-003, P5-005 | P6-004 run, P6-006 |
| 11 Dec | P6-003 acceptance run, P4-005 pilot, fixes | P6-005 against hosted stack, fixes |

## Review record
- 7 December 2026, PR #77 head 26c67e7: independent AI review (fresh Claude subagent),
  verdict REQUEST CHANGES with 16 findings; fixed in b94c818.
- 7 December 2026, head e178f8f: delta review by a second fresh Claude subagent,
  verdict APPROVE WITH FINDINGS (one Medium, N1; Low items and nits). All are addressed
  in the following commits, which have not themselves been reviewed. N1 is closed by
  the owner override recorded above.
