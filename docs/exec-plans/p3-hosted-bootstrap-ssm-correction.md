# Stage 1 bootstrap version read correction

Local correction based on merged main
`f58db2c6a6c5180bc91b543167ec57df33a13955`, 4 December 2026.
The active instruction authorizes implementation, targeted checks, independent
review and scoped read-only AWS inspection only. No AWS mutation, deployment
retry, commit, push or merge is authorized in this turn.

The repository-only CloudFormation template still resolves CDK's existing SSM
bootstrap version parameter using HostedExecution. Its identity policies and
permissions boundary omitted the required `ssm:GetParameters`. Correct both
with one Allow on exactly
`arn:aws:ssm:us-east-1:<approved-account>:parameter/cdk-bootstrap/hnb659fds/version`.
No `ssm:*`, parameter wildcard, path enumeration, writes, decryption or other
SSM action is granted. This is a Stage 1 renderer correction; Stage 2 output and
all unrelated permissions/restrictions remain unchanged.

## Prepared versions and verification

Private evidence and requests are in `.storage/p3-ssm-bootstrap-fix-20261204/`.
They bind the actual role boundary/attachments and current default documents;
real account/role/policy identifiers are kept outside Git. Complete baseline
renderer comparisons prove no other output change, with and without Gateway
IDs, and prove Stage 2 output unchanged.

| Deployed managed policy | Observed default / versions | Corrected characters |
|---|---|---:|
| HostedExecutionBoundary | v1 / 1 | 4,972 |
| HostedExecutionPermissions2 | v1 / 1 | 4,287 |
| HostedExecutionPermissions1 | v1 / 1; unchanged | 5,947 |

Each is below the 6,144-character managed-policy limit. The two prepared
`*.create-version.request.private.json` files contain the exact existing
PolicyArn, complete corrected PolicyDocument and SetAsDefault=true. Only one
statement is appended to each observed document. Existing v1 versions are kept;
no role recreation, attachment change, trust change or version deletion is
prepared. The actual newly returned version IDs must be recorded, not guessed.

TypeScript compilation and four focused regressions passed: exact action/ARN
in both policy layers, denial of broader resource selection, Stage 1 quotas,
unchanged Stage 2 scope and existing provisioning restrictions. No database
tests, full infrastructure suite or historical audit was repeated.

## Read-only failure-state observation and safe continuation

Scoped DescribeStacks returned that MarathonPhotoDevHostedRuntime does not
exist. The exact repository change-set lookup also returned not found; the
prior create receipt is empty. No executable change set or existing target
stack was observed. Do not label this CREATE_FAILED/ROLLBACK_COMPLETE, invent
an ARN, delete a stack/role or run recovery. These are time-bound observations,
not authorization or a guarantee of state at the next operation.

After independent review, required release checks and separately authorized
execution:

1. Recheck exact account, role boundary/attachments, both policy defaults/full
   documents and version slots against the private snapshots. Stop on changes.
2. Create a new default version of HostedExecutionBoundary using its prepared
   CLI-input JSON; record/read back the returned version and exact document.
3. Do the same for HostedExecutionPermissions2. Verify both layers now contain
   only the exact bootstrap read grant and Permissions1 remains unchanged.
   On failure/uncertainty stop; do not retry or roll back defaults automatically.
4. Recheck the exact stack/change-set state. If still absent, a separately
   approved new repository-only CREATE change set may use the existing sealed
   template/parameters, same role, fresh reviewed name/token and DO_NOTHING.
   If any stack/change set now exists, inspect it and stop for the appropriate
   status-specific decision; do not blindly submit another CREATE.
5. Inspect the complete returned plan and separately approve its exact ID before
   execution. Require only the retained immutable ECR repository addition.
   API desired count stays zero in later phases until image publication and
   successful private initialization. Stage 2, worker activation and biometrics
   remain restricted. RDS restoration remains outstanding under its existing
   synthetic-only deferral; this correction does not alter that decision.

The private inert `commands.ps1.txt` supplies the exact version-update requests
and readback commands. No command from that sequence has been executed here.
