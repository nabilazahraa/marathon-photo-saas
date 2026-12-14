# Branding cleanup: release checklist and operations

When an organizer replaces or removes an event logo or cover, the API deletes the old file from
storage after the database change commits (best effort: a failed delete is logged without the
key or the error, and the request still succeeds). Locally this works with no infrastructure
change. On the hosted development stack (account 089296488629, us-east-1) the API role has only
`s3:GetObject` and `s3:PutObject` on `branding/*`, so every delete is refused and old files
stay. This release lets it delete them. Tooling: `infra/operations/branding-cleanup/`. Read
[hosted-dev-operations.md](hosted-dev-operations.md) first for access and CLI stalls.

## What it is

| Piece | Stack | What it allows |
| --- | --- | --- |
| RuntimeBoundary `BrandingObjects` | SecurityFoundation | Ceiling: `s3:*Object` on `marathonphotodev-originals*/branding/*` only, same region and account condition as before. Worker and upload roles gain nothing (they have no branding grant) |
| DemoApi `BrandingObjects` | Application | The API role may `s3:GetObject`, `s3:PutObject` and `s3:DeleteObject` on `branding/*` in the originals bucket. Nothing outside `branding/*`; the `originals/*` read deny is unchanged |

The API also refuses, in code, to delete any key outside `branding/{organization}/{event}/` of
the event being changed. The buckets are not versioned, so a delete is permanent.

Deleting the file does not purge caches. A versioned image address is sent as
`public, max-age=31536000, s-maxage=86400, immutable`: a shared cache (CDN) drops it within a
day; a browser that already fetched it keeps its own copy. Runner pages stop linking to it as
soon as it is replaced or removed. An image that must disappear sooner (uploaded by mistake)
needs a CDN invalidation of `/events/{eventId}/branding/*`.

Why a wildcard in the boundary: the boundary is close to IAM's 6,144-character managed policy
limit (6,106 live after P6-009). `s3:*Object` is 17 characters shorter than the two actions it
replaces, giving 6,089. The boundary is only a ceiling: the API role's own policy names the
three actions exactly, so the role cannot use the other `*Object` actions (for example
`s3:DeleteObjectVersion` or `s3:RestoreObject`) on `branding/*`. Naming `s3:DeleteObject` in the
boundary instead would also have fitted (about 6,124); the owner chose the wildcard (14 December
2026) to keep room for the next boundary statement.

## What changes

| Step | Stack | Change set must show exactly | How |
| --- | --- | --- | --- |
| SecurityFoundation | `MarathonPhotoDevSecurityFoundation` | `RuntimeBoundary` Modify (new default version) | operator, `cleanup_deploy.py` |
| Application | `MarathonPhotoDevApplication` | `DemoApiRoleDefaultPolicy5BF8A044` Modify | operator, `cleanup_deploy.py` |

HostedRuntime is not touched: its template is the P6-010 one, byte for byte. The templates are
the P6-010 release templates plus only these two action lists (`cleanup_templates.py --check`;
main's CDK synthesizes Application and HostedRuntime to them, `infra/test/p6-001-release.test.ts`).
No parameter changes; every existing value is kept, including the NoEcho sender and sandbox
recipient. The same branch also adds migration 0035 (public branding functions); that ships
through the pipeline's migration step, not through this tool.

## The deploy pipeline pointer

`infra/operations/p6-002/deploy.py` checks the live stacks against `RELEASE` (P6-010 today).
This PR does not move it: the pipeline's tests assume HostedRuntime's base and release templates
differ, and here they are the same, so the move needs its own small pipeline change. Once
SecurityFoundation and Application run these templates, the pipeline refuses every deploy
(`base_template_*`) until `RELEASE` points at `infra/operations/branding-cleanup/release`.
Keep the gap short: have that reviewed PR ready before step 3 below, and merge it right after.

## Order

1. PR reviewed (security review and QA: deploy roles and a migration), hosted CI green,
   exact-head approval.
2. Record the `production_aws` decision for this release (nabilazahraa or Shaheer Tariq), with
   a reference `BRANDING-CLEANUP-YYYYMMDD-XXXX`. Merge, and let the pipeline deploy the API and
   migration 0035 as usual (it still checks P6-010, which the live stacks run).
3. Apply SecurityFoundation, then Application, with your own identity, from main:

   ```bash
   eval "$(aws configure export-credentials --profile marathon-dev --format env)"
   cd infra/operations/branding-cleanup
   uv run --project ../../../apps/api python cleanup_deploy.py --reference BRANDING-CLEANUP-... preflight
   uv run --project ../../../apps/api python cleanup_deploy.py --reference BRANDING-CLEANUP-... changeset SecurityFoundation
   # read the change set: RuntimeBoundary Modify only
   uv run --project ../../../apps/api python cleanup_deploy.py --reference BRANDING-CLEANUP-... execute SecurityFoundation branding-cleanup-securityfoundation-xxxxxxxx
   uv run --project ../../../apps/api python cleanup_deploy.py --reference BRANDING-CLEANUP-... changeset Application
   uv run --project ../../../apps/api python cleanup_deploy.py --reference BRANDING-CLEANUP-... execute Application branding-cleanup-application-xxxxxxxx
   ```

   If your credentials run out while a step waits, CloudFormation carries on; refresh them and
   run `... cleanup_deploy.py --reference BRANDING-CLEANUP-... wait STEP` to finish the read-back.

   Preflight refuses if RuntimeBoundary already has five versions (IAM keeps at most five;
   delete the oldest non-default one first), if the change would exceed the managed policy
   quota, or if any stack differs from the P6-010 templates. The running API is unaffected
   between the steps: until Application is applied it simply cannot delete, as today.
4. Merge the pipeline pointer PR (above).
5. Smoke check, on a synthetic event of a synthetic organization: upload a cover, replace it,
   then remove it. The page updates each time; in S3, `branding/{org}/{event}/` holds no file
   after the removal. Check the API logs for `event branding object cleanup failed`: there
   should be none.

## Rollback

Old files are kept if the permission is taken away (the API logs the failed cleanup and carries
on), so rollback is never urgent. To remove it, apply the P6-010 SecurityFoundation and
Application templates (`infra/operations/p6-010/release`) with a change set of those committed
bytes, and point the pipeline back at that release in a reviewed PR.
