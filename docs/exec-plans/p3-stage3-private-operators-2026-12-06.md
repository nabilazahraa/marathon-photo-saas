# Stage 3 private restore and in-place migration preparation

Prepared on 6 December 2026. No boundary execution, ECS task launch, hosted SQL,
image build/publication, runtime deployment or processing activation occurred.
The RDS restoration exercise deadline remains **11 December 2026**.

## Existing resources and evidence

The successful restore `marathonphotodev-restore-20261206` is available. The new
read-only AWS preflight confirmed its exact ARN/resource ID, endpoint, engine,
encryption, private network, deletion protection and parameter-group state. It
also confirmed that the existing initializer task definition is unchanged.
Evidence: `.storage/stage3-20261206/operator-implementation/fresh-readback.json`.
Hosted SQL/RLS/fixture verification remains pending an approved task launch.

The sole RuntimeBoundary change set remains CREATE_COMPLETE / AVAILABLE:

`arn:aws:cloudformation:us-east-1:089296488629:changeSet/marathon-photo-stage3-runtime-boundary-20261206/0250afc5-4638-4f3e-bf66-9143a59d96c4`

Its full template, parameters, installed policy and single nonreplacement Modify
are checked again by the new launcher. Original creation/restore approvals,
submission receipts, attempt markers and manifests are preserved. Do not rerun
`execute-approved-a.ps1`, recreate the change set or resubmit the restore.

## Implemented operations

- `restore_verify.py` and `private_restore_task.py`: actual source -> restore ->
  source comparisons over TLS, in SELECT-only transactions. Compare roles,
  memberships, owners, grants, RLS flags/policies, functions/defaults, runtime
  principal isolation, schema 0016 and the existing synthetic organization/event,
  assigned photographer, five completed uploads and queued/unattempted jobs.
  Return only fixed labels/booleans. Two additional read-only booleans report
  whether the schema owner and bootstrap have the function grant option needed
  by 0017; false does not fail restore verification.
- `complete-existing.ps1` / `complete_existing.py`: default read-only preflight;
  independently gated restore task launch and exact-ARN boundary execution.
  Uses the existing private Fargate initializer, immutable image, roles, subnets
  and security group. Public IP and ECS Exec remain disabled. HKDF/AES-GCM binds
  the short-lived request, exact source and restored resource. The full compressed
  override must fit ECS's 8192-byte limit before submission.
- `migrate_0017.py`: actual in-place Alembic core, initializer advisory lock,
  exact 0016 guard, temporary migration principal, 0017 transaction, ownership
  reassignment and cleanup. Setup, migration and cleanup have distinct commit
  boundaries; this is not one atomic transaction. SQL failure rolls back DDL and
  version together. Cleanup interruption disables the temporary LOGIN and clears
  its password where connectivity permits; it stops for attended recovery.
  Existing role memberships and policies are compared with their prior state.
- `private_migration_task.py`: authenticated exact-source/target/image entry
  point for the new image, with separate restore-rehearsal and original-migration
  scopes. Original migration additionally requires rehearsal and backup evidence.
- API Dockerfile: one COPY adds the two operator files to `/app/operators`.
  Existing runtime command, credentials, IAM, RLS and migration SQL are unchanged.
- `prepare_integrated.py`: offline immutable overlay of the previously exported
  Stage 2 + approved main candidate; preserves the previous source manifest.

## Focused verification and remaining migration blocker

Evidence is under `.storage/stage3-20261206/operator-implementation/`.
The real disposable PostgreSQL/TLS restore tests, independent restore checks and
launcher transport/approval tests are recorded separately from migration tests.
No Stage 1/2 regression suites were repeated.

Results: seven original restore cases and four independent TLS cases passed;
eight focused grant-option SELECT cases passed. The launcher passed 21 focused
checks plus the new false-diagnostic/readback cases; its complete override is
7708 bytes. The private migration entry point passed 89 author checks and the
independent validation cases. Real migration rollback/cleanup cases exposed the
authority blocker below; final preflight QA confirms no setup, catalog/ACL drift
or schema change when authority is absent. These are not a successful 0017 run.

Independent migration QA identified and reproduced SQLSTATE 42501: 0017 grants
EXECUTE on `assert_platform_admin(uuid)`, which is owned by the separate,
zero-membership `marathon_platform_admin_resolver`. In a faithful initialized
0016 database, neither schema owner nor bootstrap has its EXECUTE grant option.
Schema ownership alone cannot grant that function. No test permissions were
invented to force a successful rehearsal.

The core now detects this through pg_catalog before creating a temporary role.
The hosted restore verifier reports the actual hosted grant-option booleans in
the same approved task. If absent, a narrowly scoped, independently reviewed
authority solution and owner approval are required before rehearsal. Do not
grant broad definer membership, rewrite 0017 or replay initialization.

The current initializer image contains only 0016. Rehearsal also requires a new
immutable integrated API image and separately approved initializer task revision
using the existing roles/network. Those artifacts have not been built, published
or registered. A successful 0017 rehearsal has **not** been claimed.

## Consolidated approval procedure

1. Review the new execution manifest and independent reports. The original
   boundary creation approval does not authorize EXECUTE. Obtain Nabila's two
   separate decisions: exact-ARN boundary execution, and this exact-source
   SELECT-only private restore task. Neither decision authorizes migration.
2. Run `complete-existing.ps1 -ManifestSha256 <reviewed SHA-256>` for read-only
   preflight. The owner-facing handoff supplies the literal reviewed hash.
3. After both decisions are recorded, use the same command with
   `-ApproveRestoreVerification -RestoreApprovalReference P3-RESTORE-SQL-20261206`
   and `-ApproveBoundaryExecution -BoundaryApprovalReference P3-BOUNDARY-EXECUTE-20261206`.
   These reference labels are proposed audit identifiers, not existing approvals.
   Supply attended labels such as `Shaheer_Tariq` and `Nabila_Zahra`; spaces are
   disallowed. Each switch may be omitted until its separate approval exists.
   Restore verification runs first; any error stops before the boundary action.
4. Retain task ARN, sanitized verification booleans, exact change-set receipt and
   final policy readback. A prior uncertain attempt cannot be resubmitted by
   clearing its marker. Inspect existing task/stack status instead.
5. Once the hosted authority evidence is available, resolve only any proven
   function-grant gap; finish exact integrated commit/hosted CI and Nabila's
   exact-head approval, then obtain artifact-publication/task-revision approval.
   Rehearse 0017 on the restore under its own approval, verify SQL/RLS/fixtures
   afterward, then request separate live migration/runtime deployment approval.
   The frontend application has no integrated-main source delta requiring
   redeployment. Keep processing and cleanup disabled through these steps.

Restore deletion/cleanup remains separately approved after verification evidence
is retained. Real email, payments, biometrics, production acceptance and later
processing/cleanup activation remain gated.
