# Photo publication and hiding (P3-012)

Local implementation candidate, 21 November 2026 (Asia/Karachi). Requires the
existing schema and migrations through 0013; no migration, privilege or worker
change is introduced. Formal task dependency remains P3-008. The development
branch intentionally stacks on the committed P3-011 base.

## HTTP contract

Both operations use `/v1/organizer/events/{eventId}/photos`:

| Method and suffix | Request | Success |
|---|---|---|
| `PATCH /{photoId}` | `{"publicationStatus":"published"}` | 204, empty body |
| `PATCH /publication` | `{"publicationStatus":"hidden","photoIds":["<UUID>"]}` | 204, empty body |

`publicationStatus` is required and is exactly `hidden`, `review` or `published`.
All six genuine transitions between these states are supported. Review/hiding
needs no preview completion. Publishing has no approved-match prerequisite.
Unknown mutation fields, including timestamps, actor/tenant/event selectors and
object keys, are rejected. Identifiers are parsed as UUIDs. Bulk requests require
1-100 distinct UUID values; alternate spellings of the same UUID are duplicates.
The 100-photo operational bound follows existing 100-row page/recovery work
(P3-009 rematch pages, P3-010 cleanup preparation, organizer pagination) and bounds
photo locks, variant reads, mutations and audit inserts under the existing
2-second lock and 5-second statement timeouts. This is not an event-size limit.

Individual success preserves the existing planned v0.9 204 response exactly. Bulk
also returns 204 without a response model. The static bulk path is registered
before the photo UUID path so it cannot be consumed as a malformed photo UUID.

Missing/invalid identity returns generic 401; unauthorized staff returns 403/404.
A missing, cross-event or cross-tenant photograph returns generic 404. Incomplete
or invalid previews on a genuine publication transition return 409. Invalid
requests return sanitized 422 without input values. Existing admission/timeouts
and unavailable infrastructure return generic 503 with rollback. Unexpected audit
failures use the existing generic 500 handler with rollback; no diagnostics or
private storage identity is returned. Existing `Cache-Control: no-store` applies.
The existing documented 400 error convention is retained in the additive contract.

## Approved timestamp policy

Source: Shaheer Tariq's explicit P3-012 decision in the active conversation on
21 November 2026, approving Option 1. `published_at` is the most recent genuine
transition into `published`, while currently published:

- First publication sets trusted PostgreSQL `clock_timestamp()`.
- Transition to hidden or review clears `published_at` to SQL NULL.
- Republication sets a fresh database timestamp after acquiring the photo locks.
- An identical-state retry leaves the existing timestamp and row version intact,
  with no UPDATE or duplicate audit. This also applies to unchanged members of a
  mixed bulk request. A no-op does not repair historical inconsistent data.

The frozen CHECK requiring a timestamp for published photos remains unchanged.
No client timestamp is accepted. Existing audit history records every genuine
status transition with actor, tenant, event, photo, from/to status and the audit
occurrence time. No new publication-history table is needed.

## Persisted preview readiness

For every photograph actually transitioning to published, require:

1. A same-organization/event/photo `preview` processing job with positive processing
   version, `status=completed` and a non-null finish time. Queued, running, failed,
   dead-letter, wrong-kind and wrong-scope jobs do not authorize publication.
2. Both same-organization/event/photo variant kinds: `thumbnail` and
   `watermarked_preview`.
3. Existing P3-008 `valid_variant` validation: positive dimensions, exact 500/960px
   long edges, watermark version 1 and valid private derivative namespace/key
   grammar bound to the correct organization/event and variant kind.

P3-008 generates stripped JPEG derivatives, commits both variants and completed
job status atomically, and retains first committed v1 variants across reruns.
Consistent with its preview URL route, any successfully completed preview version
can establish readiness for the persisted supported v1 pair; a newer unfinished
rerun does not invalidate an existing successful pair. Whole-photo
`processing_status` includes other pipeline work and is not a preview-ready proxy.
No fresh metadata stripping, storage HEAD/GET, SDK call or S3 existence probe is
performed by publication. Readiness trusts the existing worker's persisted output
and restricted writer protocol; physical object availability remains the existing
preview delivery/storage responsibility. No new watermark/replacement policy is
introduced.

All changes are validated before mutation. A refused publication preserves status,
timestamp, row version and audit. Hidden/review transitions and identical-state
retries require no additional preview work. This API does not change OCR evidence,
background-discovery markers, pipeline progress or upload usage.

## Authorization, atomicity and concurrency

Authorization reuses verified Cognito staff resolution, server-resolved tenant and
`staff_transaction`. Active application identity, organization and owner/admin
membership are checked early and rechecked under the existing transaction-bound
identity ticket/user lock, organization lock and membership lock. Owners/admins
have organization-wide event review authority; they do not require photographer
assignments. Photographers, viewers and billing-only members cannot perform any
of the three mutations. Client identifiers and JWT claims alone grant no rights.

The mutation transaction holds identity, organization and membership authority
through event authorization, state update, audit and commit. Revocation either
precedes and denies the mutation or waits until it commits. Transaction-local
`marathon.organization_id`, FORCE RLS, startup credential checks, restricted
app/identity LOGINs and existing root-transaction protections remain unchanged.

After an event SHARE lock and authorization, require READ COMMITTED. Select only
the requested photos with explicit tenant/event predicates, `ORDER BY id FOR
UPDATE`; UUID sort is independent of client order. Validate exact row count before
any write. The photo lock coordinates with the preview worker's job-then-photo
completion transaction. Read readiness in a separate statement after lock waits
to see committed derivatives and job completion. Never lock processing jobs after
photos: that would invert the worker lock order. No external network request is
made while holding these locks.

One bounded set-based photo read, one set-based readiness read when needed and one
set-based UPDATE cover the batch. Existing `record_audit` inserts one event per
actual change (at most 100), inside the same transaction. `photo.publication_changed`
uses resource type `photo`, actor and tenant/event/photo identifiers and safe
`from`/`to` tokens. Audit failures roll back all photos and all prior audit inserts.
No original key, URL, credential, token, participant value or SQL diagnostic enters
audit metadata. Competing organizer mutations also serialize under the existing
organization guard; bounded contention can require retry with 503.

No publication update takes a match/detection/job lock or writes recognition tables.
The API preserves P3-011's event advisory lock order by never requesting that lock.
Publishing only changes the existing publication eligibility input. Only current,
active, human-approved matches on published photos can be eligible. Hidden/review
photos are ineligible. Candidate/rejected/stale/inactive and invalidated approvals
are not restored by publication. Publication creates no participant session or
download entitlement and never marks unfinished bib discovery complete.

## Contract and release boundaries

`update_p3_012_contract.py` reproducibly generates additive
`marathon_photo_openapi_v0_10.yaml` from preserved v0.9. Previously implemented
operations and schemas remain identical; only the planned individual operation
is marked implemented and the bulk operation is added. Other future routes keep
their availability. Current runtime inventory tests use v0.10; historical contract
protections remain.

Local checks use synthetic fixtures, real PostgreSQL 17 and restricted LOGINs.
Independent review and QA, hosted CI, exact-head human approval and any separately
authorized AWS deployment remain outstanding. This implementing session supplies
no independent approval and performs no Git publishing, cloud call or deployment.
