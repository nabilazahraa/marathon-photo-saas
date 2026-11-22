# Phase 3 ownership and approval record

## Current owner: nabilazahraa (from 22 November 2026)

On 22 November 2026, in the active conversation, nabilazahraa took over Phase 3
from Shaheer Tariq: implementation ownership, API/schema decisions, review
coordination, owner-only gates and final human approvals for P3-000 to P3-022.
Shaheer Tariq remains project lead. The immediate goal is review, QA and merge of
P3-002 to P3-016 (draft PRs #13 to #29).

- Decisions and approvals recorded before 22 November, including Shaheer's
  P3-014 upload-cleanup retry exception and the USD 150 budget request, stand
  until nabilazahraa revises them. None is re-approved by this handover.
- The `human_owner` fields in the Phase 3 task files still name Shaheer Tariq,
  to avoid conflicts with stacked branches. This record overrides them. A chore
  updates them after the stack merges.
- Independent security review and QA remain required. Owner decision by
  nabilazahraa (22 November 2026): review and QA by a fresh AI subagent that did
  not write or edit the change counts as its independent review/QA, whoever
  implemented it, including Shaheer Tariq's PRs and work by a session acting for
  nabilazahraa. This is an explicit exception to "an implementing session cannot
  supply its own independent approval". Evidence names the change and head SHA
  and keeps the reviewer prompt and report. Owner-only gates and final exact-head
  human approval still need nabilazahraa.
- No review, QA, hosted-CI, exact-head or `production_aws` approval is created
  by this record.

The sections below are the 20 November record, kept as history. Where they name
Shaheer as the current Phase 3 authority, read nabilazahraa from 22 November.

## History: 20 November 2026 assignment

**Decision recorded: 20 November 2026. Scope: P3-000 through P3-022 only.**
Source: the explicit project ownership decision in the active conversation:
Shaheer Tariq takes responsibility for Phase 3 implementation, reviews and final
human approvals; Nabila will not participate in Phase 3. This record implements
that assignment locally. It does not approve a release, bootstrap or deployment.

## Existing rules and transfer authority

Before this update, [AGENTS.md](../../AGENTS.md) named `nabilazahraa` as the API
and interim schema owner, and all 23 Phase 3 tasks named her as `human_owner`.
P3-001 records her 19 November decisions, including the original USD 100 budget.
P3-002 requires `schema_or_security_invariant`, `production_aws`, independent
security review, independent full QA, hosted CI and exact-head human approval.

The reviewed governance consists of AGENTS.md, P3-000 through P3-022, the
[roadmap](../roadmap.md), [delivery plan](phase-delivery-plan.md),
[Phase 3 progress](phase-3-progress.md), engineering quality/collaboration rules,
architecture/schema decision records and the historical handover records.
**No provision requiring the previous owner's approval or consent to transfer
Phase 3 responsibility was found in those records.** The historical handover
identifies Shaheer as project lead and Nabila as the interim collaborator.
AGENTS.md gives explicit project-owner decisions in the active conversation the
highest priority. This explicit ownership decision is the basis for the update;
it is not represented as Nabila's consent or a statement made by her.

The earlier Nabila-confirmation blocker now belongs to Shaheer as Phase 3 owner.
Historical attribution remains unchanged. No new ownership, consent or approval
rule is inferred for Phases 0-2 or Phases 4-6.

## Responsibilities and evidence

Current authority from 22 November 2026 is nabilazahraa for every Shaheer row below.

| Responsibility | Phase 3 authority / requirement (20 November assignment) |
|---|---|
| Implementation and task ownership | Shaheer Tariq; all Phase 3 `human_owner` assignments updated |
| API/schema decisions for Phase 3 | Shaheer; frozen baseline and reviewed numbered migrations remain mandatory |
| Review coordination and disposition | Shaheer arranges reviews, receives evidence and tracks findings |
| Independent security review | Separate reviewer from implementer/session; original P3-002 verdict FAIL (two High, three Medium); remediation needs fresh independent disposition |
| Independent QA | Separate QA from the implementer/implementing session; protected tasks still require full QA |
| Hosted CI | Green required `checks` evidence for the exact reviewed head; local tests do not satisfy this |
| Final human approval | Shaheer, explicitly referencing the exact head SHA after required review/QA/CI; substantive later changes invalidate it |
| Owner-only gates | Shaheer records each applicable `production_aws`, `real_participant_data`, `biometric_policy`, `payment_provider` or `retention_deletion` approval separately |

All seven AGENTS.md approval gates remain. `schema_or_security_invariant` and
`product_scope` retain their independent planner/reviewer/QA path. This record
changes neither task risk/dependencies/acceptance nor any approval/release-gate
list. Shaheer may implement and make the final human decision, but his own review
of that implementation cannot count as independent security review or QA. An
implementing agent cannot approve itself. No independent reviewer is selected or
invoked by this update, and no review outcome is fabricated.

## Budget and AWS readiness

The local development budget remains **USD 150/month**, with actual-cost percentage
alerts at **50% = USD 75, 80% = USD 120 and 100% = USD 150**. Shaheer requested
the change on 20 November 2026. Its local implementation is preserved. Any formal
budget acceptance needed for deployment is now Shaheer's responsibility and must
be recorded with the `production_aws` cost/IAM/network review; Nabila's confirmation
is no longer required for Phase 3. This record supplies no deployment approval.

User-reported readiness, not independently verified in this governance-only turn:
AWS CLI authentication works with profile `marathon-dev` in `us-east-1`; the
development account ID was supplied privately in the conversation; `CDKToolkit`
does not exist and no application infrastructure has been deployed. The account
ID remains outside tracked files, consistent with P3-001 #18. Credentials, profile
contents and AWS session data were neither read nor recorded. No AWS API call was
made in this turn. Authentication establishes access, not permission to bootstrap.

## Outstanding blockers before cloud changes

1. Independent security review and full QA of the P3-002 implementation, including
   the governance/budget amendments and the existing moderate CDK dependency issue.
2. Hosted CI and Shaheer's final human approval referring to the exact head SHA.
   At the ownership decision the worktree was uncommitted. Subsequent review-branch
   commits still need their own exact-head approval; no head is approved here.
3. Explicit Shaheer `production_aws` approval for the development account/region,
   USD 150 budget/cost assumptions, IAM/network posture and intended scope. Review
   CDK bootstrap trust, execution permissions and asset storage separately before
   authorizing `CDKToolkit` creation. Bootstrap and stack deployment are separate
   cloud changes; neither is authorized by this ownership update.
4. Existing P3-003/P3-004/P3-005/P3-009 integration, hosted database readiness and
   notification-delivery evidence remain as recorded in P3-002. The worker stays
   disabled until its own prerequisites are met. Real-data/biometric/retention gates
   remain separate from synthetic infrastructure readiness.

The ownership-only decision authorized no AWS bootstrap, deployment or Git
publishing. A subsequent explicit request authorizes task-branch commits, push
and a draft PR against Nabila's `main` for a P3-002-only diff. That publication
request grants no merge, independent review, QA, human approval or `production_aws`
approval. No AWS bootstrap or deployment is requested or performed.
No production access, real dataset use, outbound message or payment is authorized.
Repository and preservation-check results are recorded in
[P3-002 local verification](p3-002-local-verification.md).

## Security remediation scope (20 November 2026)

The user supplied the independent review of PR #13 at
`1e72a7ac771514496ac5548702e76fc6616b1b85`: **FAIL**, no Critical, two High
(GitHub enforcement, bootstrap permissions) and three Medium (retained transport
policies, alert delivery, minimatch). The original review is not superseded by
local fixes. [Remediation evidence](p3-002-security-remediation.md) distinguishes
code corrections, proposed operator actions and open findings. The user authorized
local remediation/checks only and explicitly prohibited commits, push, merge,
AWS bootstrap and deployment. No repository settings change is authorized. No
independent approval, QA pass, owner risk acceptance or production_aws approval is
created by this record. Subsequent code changes require fresh hosted CI and
exact-head review/approval if publication is later authorized.

The subsequent 20 November 2026 user instruction authorizes committing/pushing
the existing remediation, updating draft PR #13 and monitoring new-head hosted CI,
plus a concise deployment-readiness checklist for the real development stack.
It assigns GitHub protection configuration separately to the administrator. This
publication authority changes no independent review finding, QA requirement,
exact-head human approval or owner-only gate. No repository settings change,
merge, bootstrap, application deployment or outbound message is authorized.
