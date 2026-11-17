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
| `POST /v1/admin/organizations/{organizationId}/owner-invitations` | Invites an existing active staff user by email as an `invited` owner. An ambiguous email returns 409. An unknown email returns 503 until an identity provisioner exists (S13), and nothing is created |
| `PUT /v1/admin/organizations/{organizationId}/events/{eventId}/fee-contract` | Creates or updates a **draft** fee contract. Returns 404 if the event is not in that organization, and 409 once the contract is no longer a draft |

**Change from v0.3:** the fee-contract path includes the organization. Admins have no
cross-tenant event lookup, so the database foreign key checks the pairing instead.

**Privacy:** responses contain no roster, photo, order or personal data. An invitation
email is normalized, used for lookup only, and never echoed, logged or audited.

**Readiness:** `GET /health/ready` also confirms the identity principal can run the
admin functions and cannot read `platform_admins` directly.

**Not yet available:**
- An invited membership grants no access until the separately reviewed P2-008 activation
  rule exists. The Cognito login adapter does not activate invitations or provision users.
- Accepting a fee contract.
- Reading a fee contract back. Admins have no cross-tenant event lookup and there is no
  admin read route, so the dashboard (P2-014) can only create or update a draft and show
  the id the API returns. Organizers see the contract through the usage route.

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
| `POST /v1/organizer/organizations/{organizationId}/invitations` | `{email, role}`. Invites an existing staff user, or a provisioned one (S13), as an `invited` membership. Returns 409 for a duplicate or ambiguous email, and 503 for an unknown email while no provisioner exists. A revoked membership can be re-invited |
| `PATCH /v1/organizer/organizations/{organizationId}/members/{membershipId}` | Change the role and/or revoke (`status: revoked`). Revocation is final; re-invite instead |
| `GET /v1/organizer/events/{eventId}/staff` | The event's staff assignments |
| `PUT /v1/organizer/events/{eventId}/staff/{membershipId}` | Assign or revoke `{eventRole, status}`. Photographer memberships can only receive the `photographer` event role, and only they can receive it. Returns 404 for an unknown or other-tenant membership |

Invited memberships grant no access until the staff identity-provider adapter defines how
an invitation is accepted.

## Event workspace (P2-009)

Writes need the owner/admin `manage` capability and are audited. Assigned staff may read
an event and its races, checkpoints and branding images. Other tenants get 404.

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
gate (S10).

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
