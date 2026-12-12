# Phases 4-6 shared contract

What every track builds against, so parallel branches do not collide. Part of
[p4-p6-fast-track.md](p4-p6-fast-track.md). The contract PR (Claude, branch
`chore/p4-p6-contract`) merges before any track branches.

## API paths
The participant paths already drafted in `docs/api/marathon_photo_openapi_v0_16.yaml` are
the starting point; tasks implement them and change a path only through this file.
Request and response bodies may change inside a task. P4-001 changes both login
schemas: the request (`requestMagicLink`) returns a server-issued challenge handle, and
consume takes that handle plus the 6-digit code in place of the signed link token.

| Task | Paths |
|---|---|
| P4-001 | `/participant/auth/challenges` (request code), `/participant/auth/consume` (submit code), `/participant/auth/logout`, `/participant/me` |
| P4-002 | `/participant/photos`, public event page paths in `routers/public.py`, privacy request path (new) |
| P4-003 | `/participant/consents`, `/participant/face-enrollments`, `/participant/face-search/*` |
| P4-004 | organizer and admin privacy-request and face-setting paths (new) |
| P5-001 | `/participant/orders`, `/participant/orders/{orderId}`, `/participant/orders/{orderId}/checkout`, gallery mode on the event (new) |
| P5-002 | existing `/webhooks/payments/{provider}/{merchantLocator}` (unauthenticated, signature-verified) |
| P5-003 | `/participant/entitlements`, `/participant/photos/{photoId}/download`, `/organizer/events/{eventId}/orders`, refund path (new) |
| P5-004 | admin and organizer invoice paths (new) |
| P5-005 | organizer merchant account paths (new) |

Paths in this table follow the OpenAPI file, whose server URL ends in `/v1`; in the app
every path carries the `/v1` prefix (for example `/v1/participant/me`).

Found against the draft when the contract PR was written (7 December 2026):
- P4-001's four paths already exist in `routers/participant.py` (challenge returns a
  generic acknowledgement, consume works only in `test` through the synthetic stub). P4-001
  fills that module; it gets no new router.
- P4-003's `face-search/*` in OpenAPI v0.16 is `/participant/face-search/uploads`,
  `/participant/face-search/queries` and `/participant/face-search/requests/{uploadId}`.
- `/organizer/events/{eventId}/orders` already exists as a Phase 2 placeholder in
  `routers/organizer.py` (event billing check, then 503). P5-003 removes that handler from
  `organizer.py` and implements the path in `routers/entitlements.py`; that removal is the
  one edit to `organizer.py` this contract allows.
- The P5-002 webhook path is drafted in OpenAPI only; no route exists on main.

## Shared files
- `main.py`: the contract PR adds one empty router module per task area and registers
  it. Tracks fill their own module and do not edit `main.py`. Modules, all in
  `apps/api/src/marathon_api/routers/`, each with its `APIRouter` prefix:

  | Task | Module | Prefix | Track |
  |---|---|---|---|
  | P4-001 | `participant.py` (existing) | `/v1/participant` | A |
  | P4-002 | `participant_gallery.py` | `/v1/participant` | A |
  | P4-003 | `face.py` | `/v1/participant` | B |
  | P4-004 | `privacy_staff.py` | `/v1` (organizer and admin paths) | A |
  | P5-001 | `orders.py` | `/v1` (participant orders, event gallery mode) | C |
  | P5-002 | `payment_webhooks.py` | `/v1/webhooks/payments` | C |
  | P5-003 | `entitlements.py` | `/v1` (participant and organizer paths) | C |
  | P5-004 | `invoices.py` | `/v1` (admin and organizer paths) | E |
  | P5-005 | `merchant_accounts.py` | `/v1/organizer` | C |

  P4-002 also keeps the public event page paths in the existing `routers/public.py`.
  Staff routes check event scope through `deps.event_scope`; nesting under
  `routers/organizer.py` is not needed. A task may change its own module's prefix.
- `models.py`, `schemas.py`: tracks add new models and schemas in their own new modules
  and leave these two files alone, except P4-001 for the existing participant models.
  Name them after the router module: `models_<module>.py` and `schemas_<module>.py` in
  `marathon_api/` (for example `schemas_face.py`, `models_orders.py`).
- OpenAPI: each task adds a `docs/api/update_<task>_contract.py` script, as in Phase 3.
  The next versioned YAML is generated at the last rebase before merge, taking the next
  free version number, so two PRs never claim the same version.

## Migrations
Latest on main: 0017. Numbers are reserved per task as identifiers only; an unused
number is skipped and numeric order is not merge order. Each migration's parent is the
head on main at its last rebase before merge.

CI check: `scripts/check_migrations.py`, run by `scripts/check_repo.py` in the `checks`
workflow's first step (so `.github/`, owned by track D, is unchanged). It fails when:
- a number is used twice in `db/migrations/*.sql` or `db/migrations/versions/*.py`, a
  file is not named `NNNN_lowercase_words`, or a SQL file and its revision file do not
  share the same name;
- a revision id differs from its file number, a revision file has no `revision` or
  `down_revision` assignment (plain or annotated), or a parent revision is missing;
- the graph has more than one root, a branch point or more than one head (checked from
  the files and again with Alembic's `ScriptDirectory`);
- `initialize_hosted.EXPECTED_HEAD` is not the single head.

`apps/api/src/marathon_api/initialize_hosted.py` hardcodes `EXPECTED_HEAD`. Every
migration PR sets it to its own revision at the last rebase before merge; it is the one
shared line each migration PR must touch. The CI check fails until it does.

| Number | Task |
|---|---|
| 0018 | P4-001 (only if needed; none expected) |
| 0019 | P4-003 |
| 0020 | P4-004 |
| 0021 | P5-001 |
| 0022 | P5-002 |
| 0023 | P5-003 |
| 0024 | P5-005 |
| 0025 | P5-004 |
| 0026 | P4-003 step 2 (selfie search, #88). P4-004 part 2 also chose 0026 on 7 Dec 2026; owner rule: whichever merged first kept it, the second renumbers to 0027, re-parents on the head at its last rebase and re-runs its tests |
| 0027 | P4-004 part 2 (face settings), renumbered from 0026 after #88 merged first |
| 0028 | P4-004 part 3 (face enrollment clearances) |
| 0029 | P4-002 follow-up (public prepaid gallery mode) |
| 0030 | Unused: reserved for P4-010's one-email constraint, which was withdrawn before it reached the hosted database (owner decision, 12 Dec 2026); the rule is checked by the API |
| 0031 | P4-011 face match corrections (staff-cleared faces keep their photos; parent 0024) |
| 0032 | P4-009 (owners and admins upload: lock_validation_scope widened; parent 0031) |
| 0033 | P5-013 organizer coupons (coupons, codes, redemptions, wrong-code log; coupon-aware order, payment and checkout guards; parent 0032) |

Migrations only add tables, columns, grants and policies.
Schema v0.2 and the baseline tests stay byte for byte. Each new migration also needs its
P6-002 pipeline spec, `db/migrations/specs/NNNN.json`.

## Participant session interface
Tracks B and C read the participant through the existing live-session lookup in
`marathon_api/participant.py`, which returns the session bound to organization, event
and registration. P4-001 changes how a session is created, not how it is read. Until
P4-001 merges, tests create sessions with the existing test-only stub.

## Email sender
The API sends through one sender interface with two implementations: an in-memory fake
for tests and SES for the hosted stack. P4-006 supplies the setting values through the
hosted stack.

- Module: `apps/api/src/marathon_api/email_sender.py` (not `email.py`, which would shadow
  the standard library). `EmailMessage(to, subject, text_body)` keeps recipient and body
  out of `repr` and rejects line breaks in `to` and `subject`; `EmailSender` is the
  protocol with `send(message)`; `EmailDeliveryError` is the generic failure.
- `InMemoryEmailSender(config)`: refuses any environment but `test`; records messages in
  `.sent`.
- `SesEmailSender(config)`: stub. Needs a sender address; `send` raises
  `NotImplementedError` until P4-001 implements SES delivery (track A owns this module).
- `configured_email_sender(config)`: the fake in `test`, SES when a sender address is set,
  otherwise `None` (no sender, so nothing can send).
- Wiring: `AppContext.email_sender`, set in `create_app`. Tests inject a sender with
  `create_app(settings, email_sender=...)`, refused outside `test` like the other
  injected adapters. P4-001 reads `context.email_sender` and does not edit `main.py` or
  `context.py`.
- Settings (`Settings` in `settings.py`, environment prefix `MARATHON_`):
  `email_sender_address` (`MARATHON_EMAIL_SENDER_ADDRESS`, a plain address, no display
  name) and `ses_configuration_set` (`MARATHON_SES_CONFIGURATION_SET`, letters, digits,
  `_` and `-`, at most 64; needs a sender address). Both default to empty and are listed
  in `.env.example`.

## Owned paths
See the track table in the fast-track record. A change outside a track's own paths is
requested from the owning track.

## Amendment 1 (7 December 2026)
Raised by Track C while building P5-001.

**Migration version checks in `db/tests`.** Seven older suites listed every allowed
Alembic version, so each migration PR had to append its number to the same lines. They
now check "at least the migration that introduced the feature" (`version_num < 'NNNN'`
fails; revisions are zero-padded four-digit strings, so text comparison is safe). Tracks
drop their own edits to those lines when they rebase. A new suite checks at least its own
migration number in the same way and never lists versions.

**Event gallery mode.** P5-001 stores prepaid as `events.gallery_mode = 'paid'` plus a
prepaid flag in its own table, because schema v0.2 allows only `paid` and `free`. The
gallery-mode endpoint in Track C's code is the only intended writer, but the existing event
edit path can still set `events.gallery_mode` and the event views show only paid or free.
This is fixed in follow-up task P5-006 (Track C), after P5-001 merges, not inside P5-001.
P5-006 is a narrow exception to the shared-file rule:
- remove `gallery_mode` from `EventUpdate` in `schemas.py`, from the event PATCH in
  `routers/events.py` and from the dashboard event form, which links to the gallery-mode
  page instead;
- expose the derived mode (free, prepaid or paid) in `EventView`.

P5-006 touches only those lines in `schemas.py` and `routers/events.py`. The public event
view in `routers/public.py` belongs to Track A (P4-002): Track C adds a helper that returns
the derived mode, and Track A calls it. The removed field is an API contract change and
goes into P5-006's contract update script. Track C adds `tasks/P5-006.yaml` on its P5-001
branch.

## Amendment 2 (7 December 2026)
Raised by Track A while building P4-004, approved by nabilazahraa.

**Feature probes instead of version comparisons in `db/tests`.** Reserved numbers do not
merge in order (0021 merged before 0020), so `version_num < 'NNNN'` can fail on a database
that has every migration. New suites probe the objects their migration adds (for example
`to_regclass(...)`, a constraint name or a trigger) and never compare version numbers. An
existing suite whose check breaks because of merge order is switched to a probe by the PR
that hits it, which tells the owning track.
