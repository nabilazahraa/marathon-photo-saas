# Schema decisions (P0-007)

**Decided by:** `nabilazahraa`, the schema owner for now, on 17 Nov 2026.
**Input:** [`../api/openapi-v0.1-gap-report.md`](../api/openapi-v0.1-gap-report.md), §1 and §7.
**Scope:** how Marathon Photo reaches tenant data in the cases schema v0.2 does not cover. Schema v0.2 itself is **unchanged** by this record. Any decision that needs SQL becomes a separate task, gated by `schema_or_security_invariant`.

| ID | Decision | Schema change? | Follow-up |
|---|---|---|---|
| S1 | Server-signed locator for lookups before the tenant is known | No | Implemented in Phase 1 (session/challenge stubs), Phase 4 (Magic Link) and Phase 5 (webhooks) |
| S2 | Membership resolver function | **Yes** | **P1-001** (gated) |
| S3 | Client-generated resource IDs instead of `Idempotency-Key` | No | P0-002 removes the header from the API draft |
| S4–S12 | Assigned to the phase that needs them | Decided then | See the table at the end |

---

## S1: lookups before the tenant is known use a server-signed locator

**Problem.** Every tenant table is FORCE RLS on `marathon.organization_id`. Magic-Link redemption, the participant session cookie and payment webhooks arrive carrying only a secret, so their rows cannot be found until context is set.

**Decision.** Each of these credentials carries its tenant locator, **sealed with a server-held HMAC key**:

```
v1.<kid>.<base64url(organization_id, event_id, record_id)>.<base64url(secret)>.<base64url(HMAC-SHA256(key[kid], v1|kid|locator|secret))>
```

**Server procedure, identical for all three credentials:**
1. **Parse and verify the HMAC** in constant time. If it fails, return the same generic response as any other failure, with no detail.
2. **Set tenant context** with `set_config('marathon.organization_id', <org from locator>, true)` inside the transaction.
3. **Look up the record** under RLS by `id = record_id AND event_id = <event> AND token_hash = sha256(secret)`, then apply expiry, `consumed_at`/`revoked_at` and attempt checks.

**Per credential:**
- **Magic link:** `record_id` is `participant_auth_challenges.id`. Only `sha256(secret)` is stored, in `token_hash` (32 bytes, as the schema already requires).
- **Session cookie:** `record_id` is `participant_sessions.id`, matched against `session_token_hash`. The cookie stays Secure, HttpOnly and SameSite.
- **Webhooks:** each merchant integration is configured with its own URL, `/webhooks/payments/{provider}/{signed locator for (organization_id, merchant_account_id)}`. After step 2, the provider signature check is still mandatory before any state change.

**Why this satisfies the security rules:**
- **Context comes from server-owned data.** `database_security.md` requires context "from server-owned data, not from untrusted request parameters". Only the server can produce a valid HMAC, so the locator is server-owned. The secret-hash lookup then authenticates the participant inside that context.
- **No enumeration and no leakage.** A forged or altered locator fails at step 1. A valid locator with the wrong secret returns zero rows under RLS.
- **Works whatever the event's state.** Archived and unpublished events still resolve, so downloads within `valid_until` and late refund webhooks keep working.

**Operational requirements (Phase 1 implements them):**
- **Keys:** stored in settings, and in Secrets Manager in AWS. They are never logged.
- **Rotation:** the key ID (`kid`) allows rotation, with old keys kept only for verification until their tokens expire.
- **Comparison:** constant time.
- **Logging:** tokens, secrets and locators never appear in logs or errors.

**If the key leaks:** an attacker can choose a tenant context, but still cannot pass the secret-hash lookup or a provider signature. Rotate the key at once.

**Open item (payment gate, Phase 5):** if the chosen provider cannot send webhooks to per-merchant URLs, revisit webhooks only. The fallback is a resolver function using the S2 pattern.

**Rejected:**
- **Plain event ID through the public role.** It only works for published events, does not work for webhooks, and sets context from a client value before authentication.
- **Resolver functions for S1.** They would mean a schema change, which the signed locator avoids.

## S2: staff membership listing uses a resolver function (schema change, P1-001)

**Problem.** After Cognito login, `GET /organizer/organizations` needs the user's active memberships across organizations. But `organization_memberships` is tenant-isolated, and `marathon_identity_role` can read only `app_users`.

**Decision.** Add one narrowly scoped `SECURITY DEFINER` function:
- **Signature:** `marathon.list_user_memberships(p_user_id uuid) RETURNS TABLE (organization_id uuid, organization_name text, role text)`. It returns **active** memberships in **active** organizations only.
- **Owner:** a new `NOLOGIN NOBYPASSRLS` role, `marathon_membership_resolver`. It has `SELECT` on `organization_memberships` and `organizations`, plus a `FOR SELECT TO marathon_membership_resolver USING (true)` policy on each. It has no other rights.
- **Hardening:**
  - `SET search_path = marathon, pg_temp`.
  - `REVOKE EXECUTE … FROM PUBLIC`.
  - `GRANT EXECUTE … TO marathon_identity_role` only.
  - Extend the existing `role_safety` check to the new role.
- **Use:** the staff-auth service calls the function with the user ID it resolved from the verified Cognito subject. For each organization the user then selects, the backend sets that organization's context and re-checks membership and assignment under RLS, as normal.

**Accepted risk:** a compromised identity-role connection could list any user's memberships. That role can already read every `app_users` row, so the exposure is equivalent.

**Rejected:**
- **A Cognito organization claim:** it must be kept in sync, and it goes stale.
- **A user-scoped RLS context:** it would add a second context setting that every code path must manage.

**Delivery:** **P1-001**, as reviewed, versioned SQL plus database tests. Approval for `schema_or_security_invariant` must be recorded before work starts. The function does not exist until that task is merged.

## S3: retries are safe through client-generated IDs (no idempotency table)

**Problem.** The draft API requires an `Idempotency-Key` header on order creation, checkout and upload batches, but nothing stores the keys.

**Decision:** drop the header (P0-002), and use the schema's own uniqueness:
- **Orders:** the client generates the order UUID (v4) and sends it. The server inserts with that `id`. On a primary-key conflict it loads the existing order: if the registration and line items match, it returns that order (200); otherwise it returns 409. An invisible conflict under RLS (another tenant's ID, which is practically impossible with random UUIDv4) also returns 409, with no detail.
- **Upload batches:** the same pattern, with a client-generated `photo_upload_batches.id`. Individual uploads are already deduplicated by `UNIQUE (organization_id, event_id, object_key)` and `UNIQUE (organization_id, event_id, original_sha256)`.
- **Checkout:** this reuses the order's open (`initiated`/`pending`) payment attempt instead of creating another. The existing `validate_payment_attempt` trigger locks the order row (`FOR UPDATE`), so concurrent checkouts are serialized. `one_successful_capture_per_order` still guarantees at most one capture.
- **Validation:** client IDs must be well-formed UUIDs. The server never trusts any other field in a replayed request.

**Rejected:** an idempotency-key table. It would need a schema change and a cleanup job for no extra safety at this scope.

---

## S4–S12: assigned to the phase that needs them

| ID | Topic | Phase | Notes |
|---|---|---|---|
| S4 | Organizer name on public pages (FR-PUB-01) | P2 | Follow `database_security.md`: a trusted server resolver, or a reviewed narrow public grant. Never broad organization access |
| S5 | Whether archived events are public (FR-PUB-03) | P2 | Decide with the public directory. Gallery status display is P4 |
| S6 | Keyed verifier for bib/email (FR-AUT-04) | P4 | With the Magic Link implementation. Phase 1 stubs do not depend on it |
| S7 | Roster row-level error report storage | P2 | With CSV import (preview, errors, commit) |
| S8 | Organization approval state (FR-ORG-01) | P2 | With platform-admin onboarding |
| S9 | Event branding, races and checkpoints (FR-ORG-03) | P2 | With the event workspace |
| S10 | Photo deletion (FR-ORG-06) | P3 | Also under the `retention_deletion` gate |
| S11 | Rate limits not keyed to a registration (FR-AUT-05) | P4 | Per-registration counters already exist |
| S12 | Platform-admin database access across tenants | P2 | Reuse the S2 resolver pattern where it fits. Any change is gated |
