# Marathon Photo SaaS — PostgreSQL security model (v0.2)

## Security boundaries

1. **Tenant:** `organization_id` on every organizer-owned table. `marathon.organizations` uses `id`. RLS is enabled and **FORCED** on all 37 tenant/privileged tables. The global `app_users` table is serviced by a separate identity role.
2. **Event:** `event_id` is always constrained to an event in the same organization by composite FKs. Staff assignments also bind event + organization membership, preventing a member of another organization from being assigned.
3. **Participant:** `registration_id` is event-scoped; session, consent, enrollment, order item and entitlement composite keys prevent participant crossover.
4. **Public:** `marathon_public_role` can read **only selected columns of published events**, via a specific SELECT policy. No attendee, image, payment or merchant columns are granted.
5. **Platform audit:** dedicated `marathon_platform_auditor` group policy for `platform_audit_events`, separate from tenant-scoped `audit_events`.

## Database roles and permissions

| PostgreSQL group role | Intended principal | Privileges and limitations |
|---|---|---|
| `marathon_app_role` | Trusted tenant API service | RLS-filtered reads/approved writes to tenant tables. No access to global users or platform audit; INSERT-only consent, financial webhook ledger, match review, download and audit/usage ledgers. No tenant DELETE. |
| `marathon_worker_role` | Photo-processing worker | Selectively SELECT photos/config/evidence/assignments and INSERT/UPDATE photo jobs, detections, photos and matches. INSERT-only photo usage and match-review trail. No payment or participant-session writes. |
| `marathon_public_role` | Unauthenticated event resolver service | Selected columns of published `events`, no other table grants. |
| `marathon_identity_role` | Cognito staff identity bridge | SELECT/INSERT/UPDATE on global `app_users` only; never used for tenant data transactions. |
| `marathon_platform_auditor` | Restricted platform auditing service | SELECT/INSERT on platform audit table, no tenant records. |

Each is `NOLOGIN NOBYPASSRLS`, non-superuser, and does not own the schema/tables. Assign one group role to a separate LOGIN principal **outside this DDL** with only the necessary group membership. For testing, a privileged owner may use `SET ROLE` explicitly; never use an owner/superuser connection for the application.

## Transaction-local organization context

After a trusted service has validated the Cognito/magic-link identity and authorized the requested organization:

```sql
BEGIN;
SELECT set_config('marathon.organization_id', '10000000-0000-4000-8000-000000000001', true);
SELECT id, slug FROM marathon.events WHERE organization_id =
  '10000000-0000-4000-8000-000000000001';
COMMIT;
```

The **third argument must be `true`**, so connection-pool reuse cannot inherit the previous request's organization. Do not use session-wide `SET`/`set_config(..., false)` in the API pool. A missing/empty setting compares against `NULL`, so tenant reads return zero rows and tenant writes fail the RLS `WITH CHECK` predicate. In SQL, RLS does not interpret the setting as a verified identity: **a compromised trusted DB connection can set any custom value**. That is why the service must authenticate, check active memberships/event permissions and set context from server-owned data, not from untrusted request parameters.

## Event-level permissions

- `organization_memberships` stores organization-wide `owner`, `admin`, `billing`, `photographer`, `viewer` roles and activation/revocation.
- `event_staff_assignments` stores per-event `manager`, `editor`, `photographer`, `viewer` permissions, linked to a valid organization membership via composite FK.
- **RLS isolates organizations, not individual events inside an organization.** The future service must authorize every event operation using active membership plus assignment. Photographer users do not automatically receive staff roster/payment permissions. A blanket application-role query can see all rows of its current tenant; event roles are authorization data, not separate PostgreSQL DB users.

## Public event resolution

Lookup is scoped to `marathon.events.status='published'` using the public DB group, only on columns granted to it. Public role has no SELECT on registrations, photo metadata, access tokens, session hashes or orders. The public endpoint should map `(organization slug,event slug)` through an authorized read path: this particular public role **cannot read `organizations.slug`**, so resolve opaque event ID/organization through a trusted server resolver, or explicitly review and grant a safe public organization-slug lookup before implementing slugs. Never grant broad organization or private-table access merely to simplify discovery.

## Consent and processing trust

- Consent events use append-only app grants. A row cannot be rewritten to turn `withdrawn` into `granted`. Latest action/version and current session are checked at authorization time.
- All biometric DB actions remain subject to tenant RLS. Rekognition is external: check current consent **again immediately before invoking the provider**, under appropriate concurrency controls; a database trigger alone cannot retract a call already sent.
- The service must validate payment webhooks cryptographically, then set `signature_verified=true`. DB prohibits `processed` when false but does not possess the provider secret or validate a signature itself.
- S3 keys and provider IDs are private operational metadata. Do not expose them in public API responses or audit metadata.

## Operational DB privileges and limitations

- Table owner/migration account must be a non-login owner in production, separate from app/worker logins. PostgreSQL superusers and roles with `BYPASSRLS` can circumvent policies; **never use them as service credentials**. `FORCE ROW LEVEL SECURITY` also subjects normal table owners, but it does not defeat a superuser/BYPASSRLS account. See the [official PostgreSQL RLS documentation](https://www.postgresql.org/docs/16/ddl-rowsecurity.html).
- PostgreSQL's default function `EXECUTE` grants to `PUBLIC` do not grant table rights. For stronger hardening, revoke unused function EXECUTE grants for any future callable privileged functions; all v0.2 trigger functions are default `SECURITY INVOKER`, not `SECURITY DEFINER`.
- Avoid `TRUNCATE`, `ALTER TABLE`, `CREATE`, `REFERENCES` grants to service roles; RLS does not govern `TRUNCATE` or DDL. Do not expose DB access or PostgreSQL session controls to customer clients.
- `SET ROLE` tests require the test DB superuser/role administrator or appropriate role membership.

## Tests

`tests/20_rls.sql` verifies missing tenant context denial, Org A/Org B read-write isolation, and public event filtering/private table permission rejection. `tests/00_schema_smoke.sql` verifies RLS coverage and unsafe role attributes. Run against PostgreSQL 16+ as documented in `tests/README.md`.

**Remaining risk:** tenant context is settable by SQL at the same DB privilege level; RLS is **defense in depth**, not a substitute for authenticated connection ownership and per-operation authorization. No external database audit has yet been performed in this workspace.
