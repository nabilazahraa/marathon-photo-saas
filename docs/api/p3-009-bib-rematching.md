# Bib matching and asynchronous roster re-matching (P3-009)

This additive contract requires migration 0012. It changes no existing roster HTTP
request or response and adds no public route, participant authentication mechanism,
match approval, publication action, biometric provider operation or payment action.
Implementation scope was authorized by Shaheer Tariq on 21 November 2026; independent
security/schema review, independent QA and release/deployment approvals remain separate.

## Logical matches, evidence and validity

One `(organization_id, event_id, photo_id, registration_id)` identifies one logical
`photo_registration_matches` row, regardless of recognition source. PostgreSQL
enforces the key. Raw duplicate INSERTs fail rather than implicitly combining review
history. `contribute_photo_match` is the worker-only atomic entry point for recognition
contributions: it creates a candidate or attaches evidence to an existing logical row.
It never copies an approval to another registration or overwrites a review decision.

`photo_match_evidence` retains distinct bib/face/manual source references and their
original confidence. The primary row's source fields remain compatible with existing
writers; new contributions do not erase earlier evidence. Source identity and confidence
are immutable in this table. `detected_bibs` raw-evidence immutability stays unchanged.

`is_active`, `evaluated_revision` and `validity_reason` are separate from `decision`.
An unsupported association becomes inactive; its candidate/approved/rejected decision,
reviewer, reason and review history remain intact. A supported candidate reactivates
under the same logical ID. A rejected decision remains rejected. An approved row that
has actually been deactivated stays inactive with `review_required` if evidence later
becomes valid: automatic processing does not restore access under that old approval.
The later human match-review workflow must explicitly handle revalidation.

Every initial validity state, validity transition and evaluated-revision change is
recorded in `photo_match_validity_events`, with fixed reasons and no bib text, object
keys or participant personal values. Runtime identities cannot delete history or
write internal validity fields directly.

## Current eligibility versus historical records

Consumers needing current associations must read
`marathon.current_photo_registration_matches`. Its invoker-security view applies
both FORCE RLS and `is_active AND evaluated_revision = event revision`. While a
roster/rule change awaits background evaluation, previously evaluated associations
are conservatively absent from current results. Historical rows and review history
remain available to authorized internal readers through their base tables.

The existing single-photo order-item and download-event database guards use this
view and still require an approved decision and published photograph. An old human
approval alone cannot authorize an outdated association. The view grants no rights
by bib, face match, client event selector or unsigned participant identity.

## Durable asynchronous workflow

Successful registration INSERTs and actual bib/status UPDATEs create durable
requests in the same transaction. Roster imports use one set-based statement, so
one event revision/request is recorded per import, not per imported row. Same-value
updates, failed or rolled-back writes and repeated commit requests create no new
work. Relevant event-rule and OCR correction changes also request re-evaluation;
face-consent withdrawal invalidates associations without rewriting reviews.

The roster commit handler makes one best-effort post-commit queue publication.
It performs no event-wide photo processing or per-photo fanout in HTTP. Provider
failure does not change the successful roster result: the durable publication is
recovered by the existing trusted event-scoped recovery entry point. Rule/correction
writers rely on that same recovery mechanism to publish their persisted requests.
An operational worker deployment must run the existing recovery schedule; no new
infrastructure or activation is included here.

A `bib_rematch` control publication uses the existing identifier-only SQS message:
organization, event and job UUID. The canonical database publication resolves its
purpose and page identity under RLS. A worker transaction schedules at most 100
stale photos and one continuation page. It commits cursor, versioned photo jobs,
revision deduplication and all publication intents together before SQS calls.
Duplicate completed control pages are no-ops. A new edit coalesces into a pending
page and restarts its scan at the latest revision; fresh photos are skipped.
`(event,photo,revision)` is unique in the scheduling ledger.

Lost sends, process death after commit and expired publication leases are recovered
through `job_publications`. The sender stops on its first transport failure rather
than repeatedly contacting an unavailable queue for a whole page. An unrecoverable
control message is marked dead-letter by the existing DLQ entry point; it is never
silently acknowledged as a successful scan or used to reset photo-job attempt budgets.
If publication itself exhausts its existing retry budget before delivery, operators
must invoke the trusted scoped dead-letter reconciliation to close that pending page;
subsequent work must not bypass the exhausted publication budget.

Photo jobs continue through the existing worker's leases, fencing and atomic result
application. A short event-scoped advisory lock coordinates matching with roster,
rule and correction writes. Matching reads committed data while holding that lock;
an editor that follows it invalidates the event revision before committing its write.
No unrestricted roster SELECT, direct roster UPDATE or broad row-lock privilege is
added to worker identities. Registration and logical-match scope IDs cannot be moved.

## Recognition snapshots and security

`photo_bib_snapshots` records the first successful actual DetectText snapshot,
including an empty result, separately from successful re-matching jobs. Re-matching
existing manual evidence cannot accidentally mark an original as already OCRed.
The snapshot marker, raw detections, source evidence, validity audit and job completion
share the photo job's fenced transaction. `photo_bib_evaluations` records freshness
without pretending every re-match performed recognition.

The adapter remains DetectText-only. Normal tests forbid SDK HTTP and use synthetic
provider responses. Face-source regression rows are synthetic stored metadata with
pending enrollment; biometric features remain disabled and no face indexing runs.

Migration 0012 adds a NOLOGIN, NOBYPASSRLS function owner with no memberships,
administrative attributes, DELETE rights or roster PII projection. Its functions have
fixed `pg_catalog,marathon,pg_temp` paths and no PUBLIC execution. Worker startup checks
RLS, owner/role attributes, function ACL/path drift and internal write restrictions.
All added tenant tables enable and force RLS; missing tenant context denies access.

## Upgrade and release evidence

Before uniqueness is installed, the migration checks all legacy logical keys. Any
cross-source conflict raises a fixed error and rolls the whole migration back. It
never deletes or merges legacy match/history rows. Unique rows are backfilled into
source evidence, revalidated and audited while preserving decisions and review fields.
The migration is forward-only and follows 0011; frozen v0.2 and 0001-0011 are unchanged.

A privately authorized operator may review conflict counts before a future upgrade:

```sql
SELECT count(*) AS conflicting_logical_keys
FROM (
  SELECT 1 FROM marathon.photo_registration_matches
  GROUP BY organization_id, event_id, photo_id, registration_id
  HAVING count(*) > 1
) conflicts;
```

No hosted upgrade, real dataset, AWS integration or deployment is authorized by this
contract. See the worker's P3-009 implementation report for exact changed files,
local verification, remaining release gates and separately authorized AWS requirements.
