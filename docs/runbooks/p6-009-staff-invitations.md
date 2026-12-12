# P6-009 staff invitations: release checklist and operations

Organization owners and admins invite staff from the dashboard (Staff and invitations). On
the hosted development stack (account 089296488629, us-east-1) the API answered 503 for every
invitation, because it could not create the invitee in the dashboard's Cognito user pool. This
release lets it do that, and lets Cognito email the invitee a temporary password. Tooling:
`infra/operations/p6-009/`. Read [hosted-dev-operations.md](hosted-dev-operations.md) first
for access and CLI stalls.

## What it is

| Piece | Where | What it allows |
| --- | --- | --- |
| RuntimeBoundary `StaffProvisioning` | SecurityFoundation | Ceiling: `cognito-idp:AdminGetUser` and `AdminCreateUser` on pool `us-east-1_EDbCcjuDb` only. Worker and upload roles gain nothing (they have no grant) |
| DemoApi `StaffProvisioning` | Application | The API role may call those two actions on that pool. Nothing else in Cognito: no delete, disable, password set or attribute change |
| `MARATHON_STAFF_PROVISIONING=cognito`, `MARATHON_STAFF_INVITE_EMAIL=cognito` | HostedRuntime, API task | Turn provisioning on in the API, and let Cognito send its invitation email |

What happens on an invitation (apps/api `cognito_provisioner.py`): the API looks the email up
in the pool. An existing user is reused, and nothing is sent. Otherwise it creates the user
(email as username, `email_verified=true`) and Cognito emails a temporary password from its
own sender (`no-reply@verificationemail.com`, the pool's `COGNITO_DEFAULT` email setting). The
API itself sends nothing, and SES is not involved, so the SES sandbox does not apply.
The invitee signs in on the dashboard, sets a new password (Cognito's managed login asks), then
accepts the invitation under Invitations.

The same adapter serves platform-admin organization creation (`admin.py`): a new
organization owner who is not yet in the pool also gets Cognito's temporary-password email.

Limits to know:
- Cognito's own sender allows about 50 emails a day per account. Enough for staff; for
  production, configure the pool to send through SES from our domain with a custom message.
- The temporary password expires after 7 days (`UnusedAccountValidityDays`). Inviting the
  person again does not resend it (the user already exists). Until a resend is built, an
  operator can resend with `aws cognito-idp admin-create-user --user-pool-id us-east-1_EDbCcjuDb
  --username <their email> --message-action RESEND` (type the address; never put it in a file).
- Invitations can only email addresses an owner or admin types in, capped by the daily limit.
- The dashboard offers only Owner, Admin and Photographer for new invitations and role changes
  for now; Billing and Viewer are paused (owner decision, 12 December 2026). Members who already
  have those roles keep them and can still be changed or removed.

## What changes

| Step | Stack | Change set must show exactly | How |
| --- | --- | --- | --- |
| SecurityFoundation | `MarathonPhotoDevSecurityFoundation` | `RuntimeBoundary` Modify (new default version) | operator, `staff_deploy.py` |
| Application | `MarathonPhotoDevApplication` | `DemoApiRoleDefaultPolicy5BF8A044` Modify | operator, `staff_deploy.py` |
| HostedRuntime | `MarathonPhotoDevHostedRuntime` | `ApiTask` replaced, `ApiService` Modify | the P6-002 pipeline, with the new API image |

The templates are the P4-007 branding release templates (the newest on main) plus only the
staff changes (`staff_templates.py --check`; main's CDK synthesizes Application and HostedRuntime
to them, `infra/test/p6-001-release.test.ts`). No parameter changes; every existing value is
kept, including the NoEcho sender and sandbox recipient. No migration, no Processing change.

**This release also deploys two merged but undeployed permission changes**, because the live
stacks still run P6-002 and the templates are one cumulative line (the same resources change):

| Release | Stack | Adds |
| --- | --- | --- |
| P4-012 | SecurityFoundation | RuntimeBoundary `PersonLabels`: `rekognition:DetectLabels` (worker person detection) |
| P4-007 branding | SecurityFoundation, Application | `BrandingObjects`: `s3:GetObject` and `s3:PutObject` on `branding/*` in the originals bucket |

The `production_aws` decision for this release covers them; the P4-012 and branding
SecurityFoundation and Application templates are then superseded (the tool also accepts a stack
already on one of them). P4-012's Processing template is separate and unaffected.

**Boundary size.** IAM limits a managed policy to 6,144 characters. The live RuntimeBoundary is
5,680; P4-012, branding and staff together add 606, which would not fit. So `OriginalReads` and
`VariantReads`, both `s3:GetObject` under the same region and account condition, become one
statement, `ObjectReads`, with both resource lists: identical permissions, 180 fewer characters.
After the release: 6,106 of 6,144 (owner decision, 12 December 2026). There is no room left for
another boundary statement: the next one needs a separate boundary for the API role.

After this PR merges, the deploy pipeline (`infra/operations/p6-002/deploy.py`) checks the live
stacks against the P6-009 release. SecurityFoundation and Application must already run their
P6-009 templates, or the deploy stops before changing anything (`base_template_*`). While
HostedRuntime still runs its P6-002 template, the next API change set sends the P6-009 one with
the image (plan shows `hostedRuntimeTemplate: previous_moves_with_next_api`).

## Order

The pipeline refuses every deploy while the live stacks and main disagree, in either
direction: after merge, until SecurityFoundation and Application run their P6-009 templates;
and if those are applied before merge, main's deploys (still checking P6-002) stop until this
PR merges. Both fail closed, before any change. Keep the gap short: apply step 3 right before
merging, then approve the deploy.

1. PR reviewed (security review and QA: deploy roles), hosted CI green, exact-head approval.
2. Record the `production_aws` decision for this release (nabilazahraa or Shaheer Tariq), with
   a reference `P6-009-YYYYMMDD-XXXX`.
3. Apply SecurityFoundation, then Application, with your own identity, from the approved head
   (the same bytes main will have), right before merging:

   ```bash
   eval "$(aws configure export-credentials --profile marathon-dev --format env)"
   cd infra/operations/p6-009
   uv run --project ../../../apps/api python staff_deploy.py --reference P6-009-... preflight
   uv run --project ../../../apps/api python staff_deploy.py --reference P6-009-... changeset SecurityFoundation
   # read the change set: RuntimeBoundary Modify only
   uv run --project ../../../apps/api python staff_deploy.py --reference P6-009-... execute SecurityFoundation p6-009-securityfoundation-xxxxxxxx
   uv run --project ../../../apps/api python staff_deploy.py --reference P6-009-... changeset Application
   uv run --project ../../../apps/api python staff_deploy.py --reference P6-009-... execute Application p6-009-application-xxxxxxxx
   ```

   If your credentials run out while a step waits, CloudFormation carries on; refresh them and
   run `... staff_deploy.py --reference P6-009-... wait STEP` to finish the read-back.

   Preflight refuses if RuntimeBoundary already has five versions (IAM keeps at most five;
   delete the oldest non-default one first) or the change would exceed the 6,144-character
   managed policy quota. The running API is unaffected: it has the permission but does not use it.
4. Merge. Approve the `deploy` job in `hosted-dev` (the deployment's production_aws decision).
   The pipeline deploys the new API image together with the P6-009 HostedRuntime template.
5. Smoke check: invite a synthetic address you control (`.invalid` will not receive mail; use a
   real inbox you own, never a participant's) as Photographer. Expect the Cognito email, sign in,
   set a password, accept under Invitations, and see the organization. An invitation to an email
   already in the pool sends nothing and still succeeds.

## Switching it off

- Every switch-off is a reviewed HostedRuntime or Application template change (a new
  release); none is a console toggle:
  - Invitations off: remove the DemoApi `StaffProvisioning` statement, or drop the two
    variables from the API task. Without the permission, invitations answer 503 and nothing is
    created.
  - Emails only: set `MARATHON_STAFF_INVITE_EMAIL` to anything but `cognito`. Users are then
    created silently, and someone must set their password in the Cognito console.
- Fastest in an emergency: the pipeline's manual run of an older main commit (allow_older)
  puts back an image without hosted provisioning (it ignores the variables).

## Rollback

The pipeline's own rollback (back to the previous image) keeps the P6-009 HostedRuntime
template; the older image ignores the two variables (hosted provisioning stays off there).
SecurityFoundation and Application can be returned to their P6-002 templates with a change set
of those committed bytes (`infra/operations/p6-002/release`), but then the pipeline must be
pointed back at that release too (`deploy.py` `RELEASE`), in a reviewed PR.
