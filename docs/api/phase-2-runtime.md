# Phase 2 runtime contract

The product contract is [marathon_photo_openapi_v0_4.yaml](marathon_photo_openapi_v0_4.yaml),
which builds on v0.3. Phase 1 routes behave as described in
[phase-1-runtime.md](phase-1-runtime.md), with one change: routing errors now use the
problem format (`resource_not_found` 404, `method_not_allowed` 405 with `Allow`). This
file lists only what Phase 2 adds. `/openapi.json` describes the running service.

## Platform admin (P2-007)

Every route below requires a verified staff token. The token only identifies the actor.
Migration 0002's database functions decide whether that actor is an active platform
admin, and anyone else gets a 403. Admin work never sets a tenant context, and every
change writes its `platform_audit_events` row in the same transaction.

| Route | Behaviour |
|---|---|
| `GET /v1/admin/organizations` | All organizations, newest first: id, name, slug, status, creation time |
| `POST /v1/admin/organizations` | Creates the organization as `pending` using a client-supplied UUID. Returns 409 for a duplicate id or slug |
| `POST /v1/admin/organizations/{organizationId}/status` | Approve (`pending→active`), suspend, reactivate or close. Other transitions return 409, and an unknown organization returns 404 |
| `POST /v1/admin/organizations/{organizationId}/owner-invitations` | Resolves the provider's exact subject, then invites an active application user as an `invited` owner. Conflicting identities/duplicates return 409. All email-driven invitations return 503 while provisioning is disabled |
| `PUT /v1/admin/organizations/{organizationId}/events/{eventId}/fee-contract` | Creates or updates a **draft** fee contract. Returns 404 if the event is not in that organization, and 409 once the contract is no longer a draft |
| `GET /v1/admin/organizations/{organizationId}/events/{eventId}/fee-contract` | P2-014: reads the saved contract for the exact pair, including all four statuses and nullable acceptance time. Missing/unknown/mismatched pairs return the same 404 after admin authorization |

**Change from v0.3:** the fee-contract path includes the organization. Admins have no
cross-tenant event lookup, so the database foreign key checks the pairing instead.

**Privacy:** responses contain no roster, photo, order or personal data. An invitation
email is normalized, used for lookup only, and never echoed, logged or audited.

**Readiness:** `GET /health/ready` also confirms the identity principal can run the
admin functions, including migration 0009's read, and cannot read `platform_admins`
or `event_fee_contracts` directly.

**P2-014 protected scope expansion (independent review pending):** migration 0009
reuses S12's existing resolver role, guard, table privileges and RLS policies. Only
the identity group receives EXECUTE on the new function. It filters both identifiers
inside the function and never sets caller-selected tenant context. Like organization
listing, it performs no mutation or audit insert; existing save audits are unchanged.
The response includes contract id, organization/event ids, participant tier limit,
contract registration count, fixed fee, included unique-photo allowance, per-extra-photo
price, currency, status and nullable acceptance time. Monetary values on this new GET
are **decimal strings in minor units** to preserve PostgreSQL bigint precision in
JavaScript. PUT payloads and business rules are unchanged.

The dashboard adds an explicit organization/event lookup using existing design styles.
Saving a draft redirects to that lookup and reads persisted values. Loading, missing
contract, invalid selector and retryable error states are explicit. Reads are uncached;
expired sessions and revoked admin rights use the existing page guards. Contract
acceptance, event discovery, usage and billing mutations remain outside this task.

**Not yet available:**
- Login does not activate invitations or provision users. Explicit P2-019 acceptance
  is implemented below; independent security/schema review remains pending.
- Accepting a fee contract.

The server-only Cognito dashboard adapter is now implemented for explicit single-process
local development. See [configuration and initial admin setup](../implementation/cognito-staff-login.md).
The FastAPI JWT verifier, subject resolution, tenant/event checks and admin functions
are unchanged. Production shared sessions and live browser acceptance remain pending.

## Organizer staff management (P2-008)

These routes are for owners and admins. Photographers, viewers, billing members and
other tenants get 403, or 404 for another tenant's event.
- Admins cannot grant, change or revoke owner or admin memberships.
- Nobody can change their own membership.
- An organization never loses its last active owner.
- Every change writes an `audit_events` row, which never contains an email.

| Route | Behaviour |
|---|---|
| `GET /v1/organizer/organizations/{organizationId}/members` | Members with email, display name, role and status. Capped at 500 |
| `POST /v1/organizer/organizations/{organizationId}/invitations` | `{email, role}`. Provider-resolved subject, never database email linking. Creates an `invited` membership; duplicate/conflicting identity returns 409. All invitations return 503 while provisioning is disabled. Reinvitation advances revision and invalidates old event assignments |
| `PATCH /v1/organizer/organizations/{organizationId}/members/{membershipId}` | Change the role and/or revoke (`status: revoked`). Revocation is final; re-invite instead |
| `GET /v1/organizer/events/{eventId}/staff` | The event's staff assignments |
| `PUT /v1/organizer/events/{eventId}/staff/{membershipId}` | Assign or revoke `{eventRole, status}`. Photographer memberships can only receive the `photographer` event role, and only they can receive it. Returns 404 for an unknown or other-tenant membership |

Revocation and role changes invalidate active event assignments and audit each change
in the membership transaction. Assignment writers lock the same membership row, so a
concurrent assignment cannot survive revocation. Reinvitation also clears legacy active
assignments. Acceptance never restores assignments. Owner/admin restrictions remain intact.

Staff writes serialize on the organization before actor/target membership locks. They
hold an active identity lock and recheck active organization and actor role/status after
waiting, through mutation/audit commit. Owner counts use the same organization lock.
Organization suspension conflicts with that lock: a write that wins commits before
suspension; one waiting behind suspension is denied. This applies to membership edits,
final invitation/reinvitation writes and event staff assignments. The external provider
phase is separate and grants no tenant permission; final authorization is rechecked.
Migration 0008 supersedes the separate-backend identity lock. Restricted identity-issued
tickets bind the verified subject to the tenant transaction; app-only redemption takes
the active-user `SHARE` lock in that same transaction. Issuer backend loss cannot remove
authorization protection; tenant backend loss rolls back state and audit together.
The organization lock is `FOR NO KEY UPDATE`: other staff writes and organization
suspension conflict, while event/audit foreign-key `KEY SHARE` locks remain compatible.

## Own invitation acceptance (P2-019)

These routes require the exact verified Cognito access-token subject mapped to an active
app user, but no active membership. They grant no normal organization permissions.

| Route | Behaviour |
|---|---|
| `GET /v1/staff/invitations` | Only the actor's invited memberships of active organizations: `membershipId`, `organizationId`, `organizationName`, `role`, `invitationRevision` |
| `POST /v1/staff/invitations/{membershipId}/accept` | Strict body `{invitationRevision}`. No role, email, user or organization authority accepted. Activates only the actor's matching current invitation; returns membership id, organization id, stored role, revision and `status: active` |

Unknown/unrelated/revoked/inactive-organization invitations return 404. Stale revisions
return 409; malformed bodies return 422; invalid/expired tokens or inactive identities
return 401. Active repeats of the same revision return 200 without another activation
audit. Concurrent acceptance produces one transition and one `membership.accepted`
audit in the tenant transaction. No platform-admin grants or event assignments are created.

Migration 0007 preserves the active-only resolver and adds restricted self-invitation
resolvers. Acceptance locks active identity/organization and membership; client selectors
never set tenant authority. Multiple organizations are accepted independently.
Acceptance uses migration 0008's same-transaction identity lock, just like staff/event
writes. Own eligibility is checked before blocking locks; final state/revision checks
remain inside the authoritative transaction.
The upgrade revokes/audits legacy active assignments on invited/revoked memberships;
valid active-membership assignments remain. Fresh assignments saved after upgrade are
preserved on acceptance. Migration audit failure rolls back the entire upgrade.

Next.js permits invited-only sessions solely for `/invitations` and sign-out. Dashboard
guards redirect there, and API membership/event checks continue to deny normal access.
The Server Action uses the existing session and Next.js origin/POST protections. After
acceptance it reloads live API access and revalidates navigation; token/session deadlines
are unchanged. See [staff onboarding](../implementation/staff-onboarding.md).

## Event workspace (P2-009)

Writes need the owner/admin `manage` capability and are audited. Assigned staff may read
an event and its races, checkpoints and branding images. Other tenants get 404.

**P2-020 hardening implemented locally; review/release blocker remains.** Creation,
editing (including brand colour), status, logo/cover references, races and checkpoints
reuse P2-019's transaction guard: active identity `SHARE`, organization `NO KEY UPDATE`,
active owner/admin membership `SHARE`, then resource locks. Identity authority remains
locked through tenant mutation/audit commit. Withdrawal that wins causes denial (401
for a disabled identity; 403, or discovery-time 404, for lost tenant/event authority).
A mutation that wins commits before withdrawal. Audit failure rolls back the database
mutation. Tenant context and capability restrictions are unchanged. Independent security
review, full QA, hosted CI and human approval remain required; see
[P2-020](../../tasks/P2-020.yaml) and the [lock design and scope limits](../implementation/event-mutation-authorization.md).
This guarantee does not cover roster, pricing or platform-admin mutations.

For event/staff writes and acceptance, capability/eligibility checks precede blocking
locks. Local timeouts bound lock waits at 2s, statements at 5s and idle transactions at
10s; pool checkout is bounded at 1s. Each API Database instance admits two guarded
transactions per organization/four total before pool checkout. Admission or timeout
failure returns generic 503 and rolls back; a fresh request may be retried. These are
process-local capacity limits, not distributed rate limiting or fairness. The identity
issuer is trusted; tenant credentials cannot mint/rebind tickets or read app_users.
See the design for private-ticket lifecycle, privilege checks and remaining limits.
Tickets are consumed transactionally: raw PostgreSQL savepoint rollback can restore a
ticket and release its lock; re-redemption in the same root transaction rechecks current
identity. Application mutation guards therefore prohibit savepoints/manual transaction
control and reject continued SQL/commit after an attempted escape, including caught
exceptions. They use one root transaction through audit commit.
The shared guard permits one SELECT/INSERT/UPDATE statement using a nested-comment and
quote-aware lexical allowlist; transaction control, multiple statements and unsupported
lexical forms fail closed with generic 503 and whole-mutation rollback, even if caught.
This internal protocol changes no request fields or tenant privileges; see the design
for supported quoting, deliberately unsupported SQL forms and raw-credential limits.
Two organizations can occupy all four admission slots: a third organization's reads
remain available but guarded writes return 503 until a slot is released. No fair
scheduling or guaranteed unrelated-tenant write availability is claimed.

| Route | Behaviour |
|---|---|
| `POST /v1/organizer/events` | Creates a `draft` event in a selected organization the actor manages, using a client-supplied UUID. Returns 409 for a duplicate id or a slug already used in that organization. The timezone must be an IANA name |
| `PATCH /v1/organizer/events/{eventId}` | Edits only the fields present: name, slug, start, timezone, location, gallery mode, brand colour (stored uppercase). Nullable fields accept null |
| `POST /v1/organizer/events/{eventId}/status` | `draft→published` (requires a start time; sets `publishedAt`), `published→draft` (clears it), `published→archived`. Other transitions return 409. `ingesting` and `review` belong to Phase 3 |
| `PUT /v1/organizer/events/{eventId}/branding/{logo\|cover}` | Raw PNG, JPEG or WebP body up to 2 MB. The declared type must match the file signature (415 for other types, 422 for a mismatch, 413 if too large). The server generates the object key, which is never returned. Returns 503 when storage is not configured |
| `GET /v1/organizer/events/{eventId}/branding/{logo\|cover}` | The stored image, with `nosniff` and `no-store` headers |
| `GET /v1/organizer/events/{eventId}/races` | Races, each with its checkpoints |
| `POST /v1/organizer/events/{eventId}/races` | `{code, name, distanceM?, sortOrder?}`. Returns 409 for a code already used in the event. The code cannot be changed later |
| `PATCH /v1/organizer/events/{eventId}/races/{raceId}` | Name, distance, sort order and status (`active\|archived`) |
| `POST /v1/organizer/events/{eventId}/races/{raceId}/checkpoints` | Adds a checkpoint to an active race. Returns 409 for an archived race |
| `PATCH /v1/organizer/events/{eventId}/checkpoints/{checkpointId}` | Name, distance, sort order and status |

The organizer event response adds `publishedAt`, `brandPrimaryColor`, `hasLogo` and
`hasCover`. v0.3's `OrganizerEvent` allows additional properties, so this is compatible.

**Storage:** `MARATHON_BRANDING_STORAGE_DIR` enables local-disk storage for development
and tests only. Production refuses that setting, and S3 arrives with Phase 3. Replaced
images are left in place, because object deletion falls under the retention/deletion
gate (S10). Bytes are stored before the guarded reference save; authorization denial or
database rollback can leave an unreferenced private object, without an event/audit change.

## Roster import (P2-010)

These routes are owner/admin only: photographers get 403 and other tenants get 404. They
follow SRS §6.2 and decision S7.

| Route | Behaviour |
|---|---|
| `POST /v1/organizer/events/{eventId}/registrations/imports` | Raw `text/csv` body, up to 5 MB and 20,000 rows (415 or 413 otherwise). Validates the whole file and returns 201 with the batch. A clean file is `uploaded`, with a 50-row preview. Any error makes it `failed`, with a code-only error report and nothing committed |
| `GET …/imports/{importId}` | The batch's status, counts, error report and (while `uploaded`) preview |
| `POST …/imports/{importId}/commit` | Inserts every row in one transaction (`completed`). Bibs are re-checked against the live roster: any conflict fails the whole batch and returns 409 |
| `POST …/imports/{importId}/discard` | `uploaded → failed` |
| `GET /v1/organizer/events/{eventId}/registrations` | The roster: 100 per page with an opaque UUID cursor |

**CSV columns:** headers are matched case-insensitively, with spaces treated as
underscores.
- Required: `bib`/`bib_number`, `email`/`registered_email`, `status`/`registration_status`
  (`active` or `withdrawn`).
- Optional: `display_name`/`participant_name`, `race_category`/`category`, and
  `event_id`, which must match the selected event.
- Accepted and ignored: `registration_id`, `guardian_reference`, `voucher_code` and
  any `consent*` column. A roster never records consent.
- Any other header fails the file.

**Validation rules:**
- Bibs are trimmed text of 1–32 letters, digits or hyphens. Leading zeros and letters
  are preserved.
- Emails are trimmed and lowercased.
- A bib repeated in the file, or already in the event, is a row error.
- When the event has active races, `race_category` must be one of their codes and is
  normalized to it.

**Error report:**
- Row numbers are spreadsheet lines, so the header is row 1 and file-level problems
  appear there.
- Errors are `field.reason` codes and never contain cell values.
- After commit, failure or discard, the staged rows' personal fields are set to NULL.
  Row numbers, statuses and codes remain.

The import and its commit, discard and failure are audited with counts only.

## Pricing and usage (P2-011)

These routes use the `billing` capability: owners, admins, and billing members assigned
to the event. Photographers and viewers get 403, other tenants 404, and billing members
gain no roster access.

| Route | Behaviour |
|---|---|
| `GET /v1/organizer/events/{eventId}/pricing` | The event's active prices (`single_photo`, `all_event_photos`) |
| `PUT /v1/organizer/events/{eventId}/pricing` | `{singlePhoto?, allEventPhotos?}`, each `{priceMinor, currency}` or `null`. Only the kinds present change, and `null` deactivates one. A changed price deactivates the old row and inserts a new one, keeping history; an unchanged price writes nothing. Every change is audited |
| `GET /v1/organizer/events/{eventId}/usage` | Net accepted unique photos (from the usage ledger), active registrations, the fee contract if any, included photos remaining, overage photos, and the estimated overage in minor units |

Organizers keep all photo sales. The platform fee comes only from the fee contract a
platform admin manages, and no rate is defaulted in code. The usage ledger stays empty
until Phase 3 ingestion writes to it.

## Public event directory (P2-012)

No authentication. These routes connect as the separate public LOGIN principal
(`MARATHON_PUBLIC_DSN`) and call only migration 0005's functions, so they never set a
tenant context or read a table directly. Without that DSN they return 503.

| Route | Behaviour |
|---|---|
| `GET /v1/events` | Published events of **active** organizations, newest start first. Filters: `name` (literal, case-insensitive substring), `startsFrom` (inclusive) and `startsBefore` (exclusive). Pagination: `limit` (1–50, default 50) and an opaque `cursor`. Returns v0.3's `EventPage` |
| `GET /v1/events/{eventId}` | One published event, or 404 |

**Organizer name (S4):** each card adds `organizerName` and `organizerSlug`, which v0.3
had deferred, plus `publishedAt` and `brandPrimaryColor`. It never includes the
organization id, branding object keys, the roster or any staff data.

**Not public (S5):** draft and archived events, and every event of a pending, suspended
or closed organization, return 404 and are absent from lists.

**Readiness:** when the DSN is set, readiness checks that the public principal has
exactly its group, can run the directory functions and cannot read `organizations`.

## Contract v0.4 (P2-018)

[marathon_photo_openapi_v0_4.yaml](marathon_photo_openapi_v0_4.yaml) now documents every
route above. `apps/api/tests/test_contract_v0_4.py` fails if a runtime `/v1` route is
missing from it, and validates real Phase 2 responses against its schemas through the
harness. Changes from v0.3 that affect clients:

| Area | v0.3 | v0.4 |
|---|---|---|
| Create event | `organizationId`, `name`, `slug` | Also requires a client-supplied `id` (S3) |
| Edit event | `name`, `startsAt`, `timezoneName`, `locationLabel` | Adds `slug`, `galleryMode`, `brandPrimaryColor`. Status moves to `POST …/status` |
| Organizer event | — | Adds `publishedAt`, `brandPrimaryColor`, `hasLogo`, `hasCover` |
| Roster import | Gated upload-instruction placeholder and `…/finalize` | Raw `text/csv` upload, then `…/commit` or `…/discard`. `RosterImport` replaces `ImportStatus` |
| Pricing | `PUT` with `PhotoPricing` | `GET` and `PUT` with `PricingUpdate`, both returning `PriceList` |
| Usage | `EventUsage` | `UsageSummary` (includes the fee contract) |
| Public event | No organizer | Adds `organizerName`, `organizerSlug`, `publishedAt`, `brandPrimaryColor`, and the `limit` parameter |
| New routes | — | Event status, branding, races, checkpoints, roster list, members, invitations, member update, event staff |

Update bodies (event, race, checkpoint, member, pricing) reject an empty object with 422,
and the contract states this with `minProperties: 1`.

## P2-018 acceptance corrections (19 November 2026)

Database startup validates the authenticated `session_user`, its entire membership
graph and scoped NOLOGIN group, independently of the effective `current_user`.
Unsafe attributes, administrative grants, unrelated memberships and ownership of
Marathon objects/schema or the connected database are rejected. Catalog references
are qualified to resist startup search-path shadowing. Safe explicit startup role
selection within the intended group, application names and timeouts remain supported.
No role, grant, migration, RLS policy or transaction guard is changed by this fix.

`Price.priceMinor`, `UsageSummary.feeContract.fixedFeeMinor`,
`UsageSummary.feeContract.perExtraPhotoMinor` and `UsageSummary.estimatedOverageMinor`
are exact nonnegative decimal **strings** in JSON. Null estimates remain null. Internal
arithmetic and stored bigint amounts remain integers; a computed estimate can exceed
bigint without loss. Consumers must retain strings or use arbitrary-precision integers.
The dashboard formats minor units using `BigInt`. Existing write schemas, ranges,
fee terms and pricing history are unchanged.

Public `name` has a 100-character bound, and its opaque `cursor` has a 200-character
bound. Organizer event and roster cursors use UUIDs. The v0.4 specification documents
these separate schemas and numeric limits.

Every v0.4 operation has `x-runtime-status`: `implemented` (38), `placeholder` (3),
`test-only` (3), or `future-phase` (26). Future-phase operations are absent from the
runtime. Placeholders are present but do not implement the future capability:
participant challenge is acknowledgement-only, and orders/upload batches return
an authorized 503. Test-only participant session creation remains synthetic, with
no production delivery or client-identity session-minting route. Existing `x-gated`
annotations describe additional product gates and do not imply runtime availability.

Successful web server actions refresh the client router before their flash redirect,
so shared event headings reflect current name/status without a manual browser reload.
Independent security review, full independent QA, hosted CI and exact-head human
approval of these corrections remain outstanding.
