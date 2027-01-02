# Schema decisions (P0-007)

## P6-039: platform administrator oversight (18 December 2026)

The active conversation requests platform-wide organization/event visibility, operating
and financial totals, staff membership metadata and audit activity, with administrative
edits. The user explicitly authorizes Codex to implement this new slice, push/open its
PR, merge after checks and independent review, and deploy to the existing hosted
development stack. This is a task-specific override of the earlier tool-merge and
advance exact-head human approval restrictions; it does not authorize production,
outbound messages, live payments or real participant-data operations.

Migration 0036 extends the existing S12 NOLOGIN platform-admin resolver with explicit
column grants and role-specific RLS policies. Only six bounded SECURITY DEFINER
functions are executable by the identity LOGIN group, and each checks the verified
actor's live active platform-admin grant. API credentials cannot assume the resolver
or read its underlying event tables. Organizer tenant context, membership and event
assignment checks are unchanged; no admin-to-organizer impersonation or membership
is created.

The read models include organization/event metadata, races/checkpoints, configured
prices, safe face-setting flags (no biometric identifiers), counts, staff display names
and membership/account states (no email or Cognito subject), and audit action/type/time.
Audit metadata and actor identifiers are omitted; resource identifiers are returned
only for explicitly allowed operational resource types. Participant records, session
identifiers, payment-provider references and object keys are excluded.

Financial totals follow the existing platform-collection account rule: paid/partially
refunded/refunded order totals, succeeded refunds, pending refunds and recorded payouts,
per currency with exact minor-unit strings. Test-mode orders are explicitly counted and
identified as simulated; event totals do not allocate organization-level payouts.
These are recorded balances, not a new fee/commission calculation.

The only new cross-organization edit changes event name, location, start instant and
display timezone. It checks and locks the live administrator and app-user rows, locks
the event, rejects a stale metadata fingerprint, and records the actor and changed field
names in platform_audit_events in the same transaction. No-op saves add no audit row.
Status/publication, gallery pricing/mode, face policy, roster and photo operations keep
their existing separate authorization; this slice adds no rights to those operations.
Startup verifies the six functions' ownership, definer/search-path/EXECUTE constraints
and the identity credential's lack of direct event reads. The frozen v0.2 schema and
its original suites remain byte-identical.

**Decided by:** `nabilazahraa`, the schema owner for now, on 17 Nov 2026.
**Input:** [`../api/openapi-v0.1-gap-report.md`](../api/openapi-v0.1-gap-report.md), §1 and §7.
**Scope:** how Marathon Photo reaches tenant data in the cases schema v0.2 does not cover. Schema v0.2 itself is **unchanged** by this record. Any decision that needs SQL becomes a separate task, gated by `schema_or_security_invariant`.

| ID | Decision | Schema change? | Follow-up |
|---|---|---|---|
| S1 | Server-signed locator for lookups before the tenant is known | No | Implemented in Phase 1 (session/challenge stubs), Phase 4 (Magic Link) and Phase 5 (webhooks) |
| S2 | Membership resolver function | **Yes** | **P1-001** (gated) |
| S3 | Client-generated resource IDs instead of `Idempotency-Key` | No | P0-002 removes the header from the API draft |
| S4–S12 | Assigned to the phase that needs them | Decided then | See the table at the end; Phase 2 items decided in P2-001 below |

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
| S10 | Photo deletion (FR-ORG-06) | P3 | Decided in P3-001 #14, under the `retention_deletion` gate |
| S11 | Rate limits not keyed to a registration (FR-AUT-05) | P4 | Per-registration counters already exist |
| S12 | Platform-admin database access across tenants | P2 | Reuse the S2 resolver pattern where it fits. Any change is gated |

---

## Phase 2 decisions (P2-001)

**Decided by:** `nabilazahraa`, as schema owner, on 17 Nov 2026. These record the
owner's acceptance of the Phase 2 plan. Each SQL change is still a separate, numbered
migration under the `schema_or_security_invariant` gate. **Independent review of each
migration is still outstanding** and is recorded in its task file.

Constraints from v0.2 that shape these designs:
- No tenant role has `DELETE`, so lifecycle uses status columns, and personal data is
  purged by `UPDATE … SET column = NULL`.
- `app_users.auth_subject` is `NOT NULL`, so no staff user row can exist before the
  identity provider issues a subject.
- Frozen fixtures create organizations with the `active` default, so the column default
  stays `active`. New organizations become `pending` only through the explicit admin path.

### S8: organization approval state (migration 0002)
- Add `pending` to the `organizations.status` CHECK. The column default stays `active`
  (see above). `admin_create_organization` always inserts `pending`.
- Transitions by a platform admin only: `pending → active` (approve), `active → suspended`,
  `suspended → active`, and any state `→ closed`.
- The S2 resolver already returns only active organizations, so a pending or suspended
  organization's members cannot operate. No API change is needed for this.

### S12: platform-admin access across tenants (migration 0002)
- **Who is a platform admin:** a new table, `platform_admins (user_id, status, granted_at)`.
  A Cognito group or JWT claim alone is never enough. Grants and revocations are made by
  operators through migration credentials only. There is no API to grant admin rights.
- **How admins reach data:** narrow `SECURITY DEFINER` functions owned by a new
  `NOLOGIN NOBYPASSRLS` role, `marathon_platform_admin_resolver`, following the S2
  hardening (fixed `search_path`, no `PUBLIC` execution, ownership transferred with a
  temporary `CREATE` grant). `EXECUTE` goes to `marathon_identity_role` only.
- Every function takes the actor's `app_users.id`, resolved by the API from the verified
  token, and checks that the actor is an active platform admin. A function that changes
  state writes its `platform_audit_events` row in the same statement, so audit is never
  skipped.
- Phase 2 functions: list organizations, create organization (pending), set
  organization status, add the initial owner membership, and create or update an event
  fee contract. Admin views never read rosters, photos or orders.
- **Accepted risk:** like S2, a compromised identity-role connection could call these
  functions with a real admin's ID. That role can already read every `app_users` row, so
  credential separation and secret handling remain the control.

### S13: staff invitations (P2-019; migration 0007, independent review pending)
- An `IdentityProvisioner` adapter creates (or finds) the identity-provider user for an
  email address and returns its subject. The API then inserts `app_users` through the
  identity role and a membership with status `invited`.
- On 17 Nov 2026 the owner withdrew the local OIDC option, then explicitly selected
  the already configured Cognito pool/client for dashboard login in P2-013. The
  [Cognito login adapter](../implementation/cognito-staff-login.md) is implemented for
  local development; it does not provision identities or activate invitations.
- On 18 November 2026 the owner approved P2-019: exact verified Cognito subject plus
  explicit acceptance of each organization invitation is required before activation.
  Email equality alone must never link an identity or grant permissions.
- Migration 0007 adds a positive `invitation_revision`, advanced by a database trigger
  on role changes, revocation and reissue. Acceptance preserves the revision; stale
  consent cannot activate a changed invitation. Membership identity/tenant are immutable.
- Read-only, identity-role-only invitation resolver functions use the existing hardened
  NOLOGIN membership resolver. They expose only the caller's eligible invitations; the
  existing active-membership resolver stays unchanged. API caller IDs are server-resolved,
  never accepted from request bodies (same trusted identity-principal boundary as S2).
- Activation locks the active app user, active organization and membership, sets tenant
  context in the write transaction, and audits the transition once. Repeated acceptance
  of the same active revision is idempotent. Pending/suspended/closed organizations deny.
- Staff writes and acceptance serialize on the organization before membership locks.
  Actor identity and membership remain locked through tenant commit; status/role and
  owner counts are rechecked under these locks. Organization NO KEY UPDATE conflicts
  with staff/status mutations while permitting event/audit FK KEY SHARE, avoiding the
  organization/event lock cycle. Operational SQL writers must follow the same order.
- The uncommitted 0007 upgrade revokes active assignments of invited/revoked memberships,
  which may contain stale pre-0007 grants. Each invalidation has a system audit in the
  migration transaction. Active-membership assignments and already-revoked rows remain
  intact. No membership identity/role/status is changed. Post-upgrade fresh assignments
  survive acceptance. Audit failure must roll back DDL, repair and version stamp.
- P2-020 now reuses this guard for all event workspace mutations. The independent
  review follow-up adds migration 0008 (implementation only; approval pending): restricted
  identity-issued tickets let the tenant transaction lock the active app-user row itself,
  preserving identity/organization/membership/resource lock order and FK compatibility.
  Separate identity-backend locking is superseded because backend loss could release
  authority before tenant commit. Tenant credentials gain no direct app-user privileges.
  Early capability checks, bounded waits and process-local admission accompany this fix.
  Event authority-through-commit hardening is implemented locally; independent security
  review, full QA and release approval remain a Phase 2 blocker. Roster, pricing and
  platform-admin mutations are outside this guarantee; see the
  [scope and lock design](../implementation/event-mutation-authorization.md).
- Revocation, reinvitation and role changes revoke existing active event assignments
  and audit each invalidation in their membership transaction. Assignment writes lock
  the membership too. Fresh assignments require the existing owner/admin authorization.
- Cognito provisioning is implemented separately from login, disabled by default and
  forbidden in development/test except injected test adapters. All task AWS responses
  are mocked; no users or messages were created/sent. Future production enablement,
  delivery and review remain outstanding. Owner product approval is not independent
  security/schema approval; migration 0007 has not been approved by this implementer.

### S9: event branding, races and checkpoints (migration 0003)
- Events get nullable `brand_primary_color` (`#RRGGBB`, uppercase), `logo_object_key` and
  `cover_object_key`. Logo, cover, races and checkpoints satisfy FR-ORG-03 (P0). The colour
  is an early part of a P1 appearance item, kept by owner decision on 17 Nov 2026. It is
  the only branding field shown publicly. Object keys are private and never exposed to the public role.
  Branding images go through a storage adapter (local disk in development, a test fake
  in tests). S3 arrives with Phase 3.
- New tenant tables:
  - `event_races`: code (slug), name, distance in metres, sort order and status
    `active|archived`, with codes unique per event.
  - `event_checkpoints`: belongs to a race in the same event; name, distance in metres,
    sort order, and status.
- Both get FORCE RLS `tenant_isolation`, `SELECT/INSERT/UPDATE` for the app role, and no
  `DELETE`. Roster import checks `registrations.race_category` against active race codes
  when the event has races.

### S7: roster import preview, errors and commit (migration 0004)
- A new tenant table, `registration_import_rows`, keyed by batch and row number. It holds
  the parsed values, which are nullable and purged later, and `error_codes text[]`.
  Errors are codes and field names only. Raw cell values never appear in errors, logs or
  responses beyond the organizer's own preview.
- The existing batch statuses are reused with no CHECK change:
  - A file with no errors stays `uploaded` and awaits commit.
  - Commit inserts all rows into `registrations` in one transaction and marks the batch
    `completed`.
  - Any validation error marks the batch `failed`, and nothing is committed.
  - Discarding a clean batch also marks it `failed`.
- After commit, failure or discard, the personal fields of the staged rows are set to
  `NULL`. Row numbers and error codes are kept as the error report.
- Imports only add rows. A bib that already exists in the event is a row error, and so is
  a bib repeated within the file. Bibs are trimmed text with leading zeros preserved.
- Limits: 5 MB and 20,000 rows per file. The CSV columns follow SRS §6.2, which must be
  read before P2-010 starts.

### S4/S5: public directory (migration 0005)
- `SECURITY DEFINER` functions `public_list_events(...)` and `public_get_event(id)` are
  owned by a narrow `NOLOGIN` resolver role, with `EXECUTE` granted to
  `marathon_public_role` only.
- They return the existing public event columns, plus the organizer's `name` and `slug`
  for **active** organizations only. There is no broad public grant on `organizations`.
- **S5:** only `published` events are public. `archived` stays hidden until the Phase 4
  gallery-status work decides otherwise.

### Event lifecycle and pricing (no schema change)
- In Phase 2, organizers move events between `draft` and `published` and from
  `published` to `archived`. `ingesting` and `review` belong to Phase 3.
- Publishing requires `starts_at`, the event's organization to be active, and an owner or
  admin. The server sets `published_at`.
- Prices use `photo_products`. Changing a price deactivates the old active row and
  inserts a new one in the same transaction, which keeps price history for later order
  snapshots. Currency defaults to `PKR`. No rate values are invented in fixtures.

## Phase 3 decisions (P3-001)
Approved by the project owner (nabilazahraa) on 19 November 2026. The full list, #1 to
#27, is in `tasks/P3-001.yaml`; later tasks cite them as P3-001 #n. Schema-relevant
decisions:

**Ownership update (20 November 2026):** the explicit active-conversation decision
assigns Phase 3 implementation, API/schema decision responsibility, review
coordination and final human approvals to Shaheer Tariq. Nabila does not
participate in Phase 3. Historical attribution above and below remains unchanged;
independent security review/QA, hosted CI, exact-head approval and owner-only gates
are preserved in [Phase 3 governance](../exec-plans/phase-3-governance.md).

- **#13 Upload window (no event status change):** events stay `published` and listed
  (S5 unchanged). A per-event upload window, opened and closed by an owner or admin and
  audited, controls uploads. It is added by migration in P3-003. The v0.2 `ingesting` and
  `review` event statuses stay unused.
- **#5 Worker reads:** a migration narrows the worker's `registrations` access to id,
  event, bib and status. Names and emails stay unreadable to the worker.
- **#9 Bib rules:** a per-event setting for allowed characters, length and an optional
  prefix, with FORCE RLS and tenant keys. The default is digits, 1 to 6 characters.
- **#10 No auto-approval:** every bib and face match starts as a candidate (D-02, D-03). Revised for Phase 4 by owner decision (nabilazahraa, 7 December 2026): a participant's selfie face match at or above the similarity threshold is approved automatically; bib matches are unchanged.
- **#14 / S10 Photo deletion:** v0.2 grants tenants no DELETE, so deletion is a tombstone.
  Originals and variants are removed from storage within 24 hours. Organizer deletion
  keeps usage; an admin reversal for errors writes one `reversed_original`. This is under
  the `retention_deletion` gate together with #15.
  *Implementation (P3-021, migration 0017; owner decisions 3 Dec 2026):* organization
  owners/admins delete (the publication "review" capability); deletion is irreversible
  and idempotent; `marathon.photo_deletions` tombstones are immutable and undeletable;
  restrictive RLS hides deleted photos and photo-scoped rows from the API and public roles
  (usage events and upload validation history stay visible); the worker skips processing
  and purges the original plus all recorded variants through fenced definer functions in
  the existing scheduled recovery invocation (backoff 5/20/80/240 min, dead-letter after 5
  attempts); only a platform admin may reverse usage, exactly once per photo, through
  `admin_reverse_photo_usage`, which also tombstones the photo and writes platform audit;
  no other role may insert `reversed_original`. A deleted photo cannot be re-uploaded to
  the same event (v0.2 unique checksum). Owner decisions 4 Dec 2026 (retention_deletion):
  the preview worker records each variant key in `photo_variant_uploads` before upload so
  the purge removes every copy; each scheduled run sweeps every event with due deletions
  (enabling the schedule remains a deployment step); order items and download
  entitlements/events stay visible after deletion for financial reconciliation. A purge
  stuck behind a preview for 12 hours, or holding a key outside its tenant/event,
  dead-letters with its own code. Independent review and QA done; re-check outstanding.
- **#15 Rights and retention (D-06):** originals are kept 12 months after the event, and
  test datasets are deleted within 30 days. The owner decided (19 Nov 2026) that no legal
  review is needed for now; revisit before a production launch with real participants.
- **#23 / #27 Worker and dev database:** an SQS-triggered Lambda worker connects as its
  own LOGIN principal to a dev RDS PostgreSQL 17 instance. That instance mirrors local
  `marathon_photo_dev` (frozen v0.2 and the same numbered migrations). Destructive tests
  never run against it.
- Phase 3 migrations are numbered from 0010.

P3-003 implements #5, #9 and #13 locally through migration 0010. See the
[worker/event-control implementation and verification record](p3-003-worker-event-controls.md)
for permissions, default/length semantics, identity-ticket setters, integration
dependencies and remaining release evidence. This link records implementation;
it does not grant independent security/schema approval or authorize deployment.

### P3-001 #20 budget amendment requested on 20 November 2026

Shaheer Tariq requested increasing the AWS development budget from **USD 100/month
to USD 150/month**, with unchanged percentage alerts: **50% = USD 75, 80% =
USD 120, 100% = USD 150**. P3-002 implements this request locally; all other
infrastructure settings, short-lived SSO credentials and deferred GitHub OIDC
remain unchanged. No schema change is involved.

The original USD 100 decision was owner-approved on 19 November 2026; that approval
is not extended to the amendment. The later 20 November ownership decision makes
**Shaheer Tariq the Phase 3 owner-only approval authority**. Any formal acceptance
of the USD 150 budget belongs in his separately recorded `production_aws` approval
before cloud changes; Nabila confirmation is no longer required for Phase 3.
The budget request and ownership decision supply no bootstrap/deployment approval,
independent review or exact-head human approval.

### P6-054 paid photos stay downloadable, 29 December 2026

Shaheer Tariq decided that a photo that is paid for, on its own or through the all-photos
package, can be downloaded until the gallery closes unless it is refunded, deleted or marked as
not the runner's. This revises, for paid photos only, the 7 December 2026 decision that viewing,
buying and downloading share one check. Migration 0037 adds `marathon.photo_downloadable` for the
API and the download guard; `marathon.photo_purchasable` is unchanged. Withdrawn face consent
still stops photos that only the runner's face found: changing that is a `biometric_policy`
decision for nabilazahraa and is open. See `tasks/P6-054.yaml`.

### P6-056 withdrawn face consent keeps paid photos, 29 December 2026

`biometric_policy`: nabilazahraa's approval, confirmed by the user in the active conversation.
Withdrawing face consent no longer stops the download of a paid photo that only the runner's
face found, if it was ordered before the withdrawal. The face template is still deleted, unpaid
face matches are still hidden, and an order placed later does not bring them back. After a staff
email correction, photos found by a face enrolled before it stay blocked. Migration 0038
replaces `marathon.photo_downloadable`. See `tasks/P6-056.yaml`.

## P6-067: approval of first events and images, and hidden events (1 January 2027)

Migration 0040 adds `marathon.event_reviews`, one row per event, written only by a trigger on
`marathon.events` and by platform-admin functions. Tenant roles read their own rows and cannot write
them, so an organizer cannot approve its own event. Public reads move to new functions
(`public_directory_page`, `public_visible_event`, `public_approved_branding`,
`public_approved_branding_object`, `participant_visible_event_organization`); the older ones stay for
the API that is still running during a deployment and are not used after it. An event without a row was
last changed before 0040 and keeps what it showed, so nothing was backfilled. The public resolver's
policy on the table lets every row through on purpose: a filtered row would read as an event that needs
no review.

## P6-069: emails that tell runners their photos are ready (2 January 2027)

Migration 0041 adds three tables. `marathon.photo_emails` has one row per event and address, so a
runner is told once even if the registration is added again. Its key is a SHA-256 of the address,
never the address; row security is forced, and the API role may read, insert and update its tenant's
rows but not delete them. A row goes with its registration. Its status `unsure` is an email that was
handed to the provider and whose answer got lost; like a row that a dead server left at `sending`, it
is sent again only when the organizer asks for it. `marathon.photo_email_stops` holds hashed addresses
whose owners used the stop link; it belongs to no organization, and the API can only add to it and ask
about keys it already has, through two functions. `marathon.photo_email_settings` is one row with the
platform's daily limit and today's count. The limit starts at 0, which is off, and only an active
platform admin can change it, through an audited function. A daily limit, rather than a switch,
protects the email account that also sends the sign-in codes.

That row also holds the key that signs the stop links. The migration makes it, and the API reads it
through a function. It is not the API's signing key for sessions, because that one is meant to be
changed from time to time, and a stop link has to work for as long as somebody keeps the email. Whoever
reads it can only make links that stop these emails for an address they already know.
