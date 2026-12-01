# MS-03–MS-09 implementation specifications v1

25 November 2026. Parent P3-002; base main 396f889f3ff7aa1f0b69cc41b218c3d0d9ae7633. Proposed work packages only, not implementation assignments/approval/authorization. Stop current work after MS-02.

Normative [ADR0001 v1](../architecture/adr/0001-seven-stack-development-architecture-v1.md) and its ownership/export registers govern all tasks. Formal specifications are tasks/P3-002-MS-03.yaml through P3-002-MS-09.yaml. Existing P3-002 implemented status refers to earlier single-stack code, not these packages.

| Task | Dependencies | Deliverable |
|---|---|---|
| [MS-03](../../tasks/P3-002-MS-03.yaml) | Accepted MS-02 design/contracts | Protected local IAM proposal, exactly seven stack ARNs, name/lifecycle/snapshot scopes and quotas; no installation |
| [MS-04](../../tasks/P3-002-MS-04.yaml) | MS-02; reviewed MS-03 | Producers Network35/Storage4/Messaging4/Database9, C1/names/v1 exports |
| [MS-05](../../tasks/P3-002-MS-05.yaml) | MS-04 | Application4/Processing8/Monitoring11, unchanged policy semantics, disabled runtime/eleven-edge graph |
| [MS-06](../../tasks/P3-002-MS-06.yaml) | MS-03–05 | Union regression suite, semantic mapping, export/C1/IAM negative cases and quotas |
| [MS-07](../../tasks/P3-002-MS-07.yaml) | MS-02; final MS-03–06 evidence | Status-specific recovery/migration/custody/sequential runbook, offline exercises only |
| [MS-08](../../tasks/P3-002-MS-08.yaml) | MS-06/07; separate hardening decision | Dedicated execution roles, separate protected security boundary and provisioning approval |
| [MS-09](../../tasks/P3-002-MS-09.yaml) | Released MS-03–07; MS-08 if selected | Future disabled-environment rollout, blocked by exact approvals/AWS authorization |

Sequence MS-02->03->04->05->06->07, then optional08 and separately authorized09. Early runbook drafting may follow02, but07 acceptance requires final contracts/tests. Dedicated-role selection makes08 a09 prerequisite; shared-role path requires explicit risk disposition.

## Common acceptance and evidence

Each future implementation task needs explicit bounded authorization. Record base/head SHA, changed hashes, commands/exits and remaining evidence. Preserve frozen SQL/tests, prior IAM evidence/assessment, untracked scripts and ignored evidence. Do not repeat completed historical IAM investigation; new-name/contract proofs do not close inherited F2.

Protected implementation needs fresh independent security review/full applicable QA, hosted CI and exact-head human approval under confirmed governance. Fresh AI reviewer must not write/edit change; retain prompt/report/head/hashes. MS-02 architecture review is not implementation security approval/full QA. Later substantive changes invalidate affected review/approval.

All seven categories remain: schema_or_security_invariant, product_scope, production_aws, real_participant_data, biometric_policy, payment_provider, retention_deletion. Owner-only decisions remain separately recorded under confirmed authority. F2 stays PARTIALLY_RESOLVED_NOT_CLOSED. Inventory, foundation/bootstrap, asset/change-set preparation, deployment, outbound tests and deletion require applicable separate explicit authorization.

## Verification contract

MS-03–06: pinned infra tests, strict TypeScript build, credential-free synth/restricted bootstrap rendering in new evidence directories, CFN lint with exact warnings disclosed, repository/frozen checks, resolved policy sizes and appropriate dependency audit. Historical 37 tests/1029 cases are a baseline, not fresh results; add meaningful new contract/name/negative coverage. No AWS credential lookup/account operations or worker activation in local tasks.

Normalize semantic diffs only through reviewed explicit before/after mapping for logical IDs, selected fresh names, imports, C1 and metadata. Keep policy conditions/principals/resources, retention/trust/concurrency/routes/alarms/DB properties visible. Union 75 exactly once, no nested stacks; distinguish approved CFN metadata from resource census.

No opportunistic API/web/schema changes. If later explicitly authorized, run their required checks and real isolated PostgreSQL tests. MS-07 uses synthetic offline scenarios; MS-09 needs separately authorized actual readback/restore/notification evidence.

## Remaining blockers

Before MS-09 establish scoped provider snapshot contract, disposition F2 lifecycle risks, independent shared-role review/risk acceptance, authorized fresh inventory/collisions/custody, automated-backup retention decision, orphan subscriptions, billing/alert delivery/cost deadlines and actual foundation readback. No current live state is claimed.

[Delegation/approval amendment](p3-002-ms02-governance-amendment-2026-11-25.md) retains the current user's statement and PR43 approval. Formal confirmation for delegated owner-only/final authority remains outstanding; local planning is expressly authorized.
