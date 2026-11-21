# Match review and bib correction (P3-011)

Local implementation candidate, 21 November 2026. Requires migrations through
0013. The additive v0.9 OpenAPI contract describes these operations; v0.8 and all
previously implemented operations are preserved. Historical future-phase routes
remain plans, with their runtime availability unchanged.

All paths below have `/v1/organizer/events/{eventId}` as their prefix. Only an
active organization owner or admin may use them. Event assignments do not grant
review capability to photographers, viewers or billing members. Owners/admins
have organization-wide event authority under the existing authorization model.

| Method and path | Behavior |
|---|---|
| `GET /matches` | All review states, including inactive and historical associations. UUID cursor, limit 1–100 (default 50), optional `photoId`. |
| `GET /matches/{matchId}/history` | Append-only database-trigger review history, including initial creation; UUID cursor and the same limit bounds. |
| `POST /matches/{matchId}/approve` | Human approval of a currently supported candidate. |
| `POST /matches/{matchId}/reject` | Reject an existing candidate or approval. |
| `POST /matches/{matchId}/reset` | Return an approval/rejection to candidate and evaluate its existing evidence. |
| `POST /matches/manual` | Create a human-attributed manual candidate; never auto-approve it. |
| `GET /detected-bibs/{detectedBibId}` | Authorized OCR/correction text, original confidence, correction reason/time and current correction token. |
| `POST /detected-bibs/{detectedBibId}/correction` | Correct OCR and safely create/reuse the target runner's logical association. |

Match and history pages use ascending UUID order, with an exclusive UUID cursor.
History timestamps allow chronological presentation. There are no total counts,
participant names/emails, original keys, storage URLs, provider payloads, Cognito
subjects or membership identifiers in the responses. `detectedBibId` identifies
the primary bib evidence; immutable provider evidence stays in PostgreSQL.

`decision` is separate from `isActive`, `validityReason`, `outdated` and
`revalidationRequired`. `outdated` means the match's evaluated revision differs
from the event revision. `revalidationRequired` marks approvals that are inactive
or outdated. `currentEligibility` additionally requires an approved, active,
current-revision match and a published photograph. It is an organizer display
field, not participant authentication, a purchase or a download entitlement.

Review requests contain `expectedDecision`, `reviewToken` and `reason`. Reasons
are nonblank text, at most 500 characters, without ASCII control characters.
Unknown mutation fields are rejected. Obtain the token from the latest match
page. The token binds the displayed decision, validity, event revision,
publication, timestamp and append-only review count. A reject/reset cycle cannot
restore an earlier token. Tokens are optimistic concurrency markers and confer
no authority. No token is logged.

An approval requires candidate state, an active same-event registration, completed
full OCR/roster discovery at the current revision and valid evidence. A pending or
missing discovery marker returns 409. Primary bib evidence must agree with the
registration. Face approval returns 409; biometric processing/activation is excluded. A rejected
match must first be reset. An already invalidated approval must be explicitly
reset, then approved as a fresh candidate; re-matching does not revive it.
An identical same-reviewer/same-reason decision retry returns the existing state
without writes. In particular, repeating an old approve does not revalidate it.
Other stale or conflicting decisions return 409. Callers must inspect the returned
validity fields even on a successful no-op response.

At an already fully evaluated revision, reset reasserts the existing primary source
with `source_kind=source_kind` using 0012's explicitly retained source-column UPDATE
grant. Its existing `capture_source_evidence` trigger idempotently preserves source
evidence and evaluates validity. If full discovery is pending, reset records only
the human decision/history/audit and leaves validity outdated; it never invokes
that trigger. Approval evaluates an already-current candidate through the same
guarded trigger. The guard and refresh share the event advisory lock, so a roster
change cannot intervene. No API code writes internal validity
columns, calls worker-only functions, changes a source reference, changes logical
identity or impersonates a worker. This use of the existing trigger is an explicit
security review item.

Correction requests contain `registrationId`, `correctedBibNumber`,
`expectedCorrectedBibNumber` (required, nullable), `correctionToken` and `reason`.
Use the token from the authorized detection GET. Bibs are exact strings: leading
zeros, literal alphabet, prefix, case and full-length rules are preserved. Missing
rule state fails closed. The target must be an active registration in that exact
event and its bib must equal the corrected string. Invalid formats return 422;
missing/ineligible registrations return 404; stale correction state returns 409.

Every conflicting approval attached to that detection, including secondary
recognition evidence, must first be reset or rejected. The API enforces this in
the locked transaction because 0012 made `validate_bib_correction()` a no-op.
No correction overwrites raw OCR, confidence, bounding boxes or existing source
evidence. Corrector membership, database time and reason are stored in correction
fields. Existing review and audit history stays intact.

Correction never inserts a logical association or invokes the source-evidence
refresh trigger in HTTP. That trigger also advances `photo_bib_evaluations`, which
would falsely complete discovery and make the scheduler skip other OCR bindings.
For a new target, the 200 response has `match: null` and `rematchPending: true`.
The existing worker discovers and inserts the new candidate during its complete
photo evaluation, with database-trigger initial history. Correction attribution
remains on `detected_bibs` and in the correction audit, rather than representing
the worker's candidate insertion as another human review.

For an existing target, return its unchanged logical match; its source, reviewer,
decision and evidence remain intact. `rematchPending` indicates incomplete full
discovery for that photo. The correction revision invalidates current freshness,
and the worker asynchronously attaches bib evidence and discovers all other
associations. The old runner's identity and review history are preserved. An
invalidated target approval stays inactive until human revalidation. There is no
synchronous photo scan or provider call in the HTTP transaction.

Correction revision triggers create durable re-matching/publication intent in the
same transaction. The existing trusted event-scoped publication/recovery worker
must run for every correction's asynchronous evaluation. Callers poll the match
page for the target registration and inspect its current validity before review.
The API does not contact AWS or initialize a queue/provider adapter for correction.
A repeated original correction request has a stale token and returns 409 with no
side effects. Current correction fields represent the latest correction; no new
general-purpose correction-history table is introduced.

Manual requests contain `photoId`, `registrationId` and `reason`. Both resources
must be in the authorized event, and the registration must be active. The server
supplies source `manual`, candidate state, reviewer and time. A duplicate logical
association, including a bib/face association, returns 409 atomically. Creation
also returns 409 while full photo discovery is missing or stale; retry after the
worker completes it. The mandatory insertion trigger cannot consume unfinished
discovery. Creation and later approval remain separate human actions. Manual
creation never calls `contribute_photo_match()`, which accepts only machine sources.

All eight operations reuse the existing identity-ticket `staff_transaction`:
verified Cognito identity, active user lock, organization lock, active membership
lock, event authorization, matching advisory lock and then resource locks.
Tenant context is transaction-local. Permissions are rechecked under RLS, and
authority remains locked through domain writes, trigger history, audit and commit.
Only restricted app/identity LOGIN principals are used. FORCE RLS and existing
startup credential checks are preserved.

The matching advisory key exactly matches 0012's event key. Recognition workers,
roster/rule edits and corrections participate in that lock. Registrations/rules
are read without row locks after taking it, avoiding inversion with their existing
BEFORE triggers; a subsequent editor invalidates freshness before its own commit.
READ COMMITTED is required. Existing admission, lock/statement/idle timeouts and
root-transaction guards apply. Reads also use this strong authority guard and
therefore serialize within an organization; contention may return generic 503.

`photo_match_review_history` supplies decision history; the API never synthesizes
decision-history rows. Audit actions are `match.approved`, `match.rejected`,
`match.reset`, `match.manual_created` and `match.bib_corrected`. Audits contain
identifiers and actor only. Correction audits identify the detection and target
registration even before its association exists. They contain no free-text reasons,
bibs or raw participant values. Mutation and audit failures roll back all effects, including revisions
and durable work. Responses and request logs retain the existing sanitized error
format and `Cache-Control: no-store` behavior.

This implements no participant login/gallery, publication workflow, biometric
activation, payment, email delivery or AWS deployment. Independent schema/security
review, independent QA, hosted CI and exact-head human approval remain outstanding.
