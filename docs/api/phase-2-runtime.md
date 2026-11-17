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
- An invited membership grants no access until the activation rule exists. That rule
  depends on the open dashboard-login decision (P2-008).
- Accepting a fee contract.
- Platform-admin web views (P2-014).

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

Invited memberships grant no access until the dashboard-login decision defines how an
invitation is accepted.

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
