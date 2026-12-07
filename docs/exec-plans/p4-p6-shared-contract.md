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

## Shared files
- `main.py`: the contract PR adds one empty router module per task area and registers
  it. Tracks fill their own module and do not edit `main.py`.
- `models.py`, `schemas.py`: tracks add new models and schemas in their own new modules
  and leave these two files alone, except P4-001 for the existing participant models.
- OpenAPI: each task adds a `docs/api/update_<task>_contract.py` script, as in Phase 3.
  The next versioned YAML is generated at the last rebase before merge, taking the next
  free version number, so two PRs never claim the same version.

## Migrations
Latest on main: 0017. Numbers are reserved per task as identifiers only; an unused
number is skipped and numeric order is not merge order. Each migration's parent is the
head on main at its last rebase before merge. The contract PR adds a CI check that
fails on more than one head or a reused number; no such check exists today.

`apps/api/src/marathon_api/initialize_hosted.py` hardcodes `EXPECTED_HEAD`. Every
migration PR sets it to its own revision at the last rebase before merge; it is the one
shared line each migration PR must touch.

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

Migrations only add tables, columns, grants and policies. Schema v0.2 and the baseline
tests stay byte for byte.

## Participant session interface
Tracks B and C read the participant through the existing live-session lookup in
`marathon_api/participant.py`, which returns the session bound to organization, event
and registration. P4-001 changes how a session is created, not how it is read. Until
P4-001 merges, tests create sessions with the existing test-only stub.

## Email sender
The API sends through one sender interface with two implementations: an in-memory fake
for tests and SES for the hosted stack. Setting names for the sender address and the SES
configuration set are added to `settings.py` by the contract PR; P4-006 supplies the
values through the hosted stack.

## Owned paths
See the track table in the fast-track record. A change outside a track's own paths is
requested from the owning track.
