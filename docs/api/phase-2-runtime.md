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
