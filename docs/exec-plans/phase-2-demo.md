# Phase 2 demo script

One section per observable acceptance item in
[phase-delivery-plan.md](phase-delivery-plan.md#phase-2-organizer-and-event-workspace).
Each item has automated evidence that runs today, and dashboard steps that can only be
demonstrated once staff sign-in is configured against active database identities.

**Prerequisites**
- **Automated evidence** runs through the disposable harness:
  `uv run --project apps/api python scripts/db.py test`. It uses synthetic
  `.invalid` identities and never touches `marathon_photo_dev`.
- **Dashboard steps** need the staff identity-provider adapter. The project owner
  selected the existing Cognito pool/client (see [tasks/P2-013.yaml](../../tasks/P2-013.yaml)).
  Follow [local Cognito setup](../implementation/cognito-staff-login.md) to configure the
  adapter and existing active database identities before attempting authenticated demos.
  There is no development bypass.
- **Public directory steps** need only the API with `MARATHON_PUBLIC_DSN`, and the web app
  with `MARATHON_API_BASE_URL` (see [README.md](../../README.md#web-dashboard)).

## P2-013 authentication acceptance evidence

The owner reported successful live local Cognito login/password change, code exchange
(200), JWKS retrieval, API JWT/database authorization, organizer/admin endpoints (200),
the Platform Admin dashboard, an unauthorized second user's refusal (401), logout,
blank-callback rejection, restart invalidation and fresh-terminal/env setup on
**17 November 2026**. PostgreSQL 17 worked without Docker; both private env files were
ignored. These are owner-supplied live results, not an independent replay of the demo.

The [authentication acceptance checklist](../implementation/cognito-staff-login.md#authentication-acceptance-checklist)
separates those results from the follow-up's 101 web tests and real-PostgreSQL API
verification (140 Python tests and 72 contract subtests). Successful callback replay,
concurrent replay, invalid/expired state, exact server/cookie deadlines and API token
expiry pass under controlled automated clocks. **Live successful-callback replay and
timed browser/session expiry remain unverified.** A blank callback refusal or server
restart does not establish those two live cases. No timeout was extended or weakened.

PR #4 remains Draft. The [local review summary](../implementation/P2-013-pr-4-review-summary.md)
is prepared for independent review; no approval or publication of the uncommitted
follow-up is implied. These authentication results do not mark the event-workspace
acceptance items below or Phase 2 as complete.

## 1. An organizer creates two separate events
- **Automated:** `test_events.py::test_organizer_creates_two_separate_events` creates two
  events, lists both, and checks that ids and slugs stay separate (a duplicate id or slug
  returns 409; the same slug in another organization is allowed).
- **Dashboard (once sign-in exists):**
  1. Sign in as an owner. You land on the organization's **Events** tab.
  2. Under **New event**, create "Synthetic Run 1" with slug `run-1`.
  3. Create "Synthetic Run 2" with slug `run-2`.
  4. Both appear as separate Draft cards. Submitting `run-1` again shows the conflict
     message.

## 2. A photographer reaches assigned-event uploads but not roster or commerce
- **Automated (API):**
  - `test_tenant_matrix.py::test_photographer_has_no_roster_staff_billing_or_manage_access`
    sends every Phase 2 route as an assigned photographer. Only the event, race and
    branding reads and the upload placeholder are authorized. Everything else returns
    403, and no table changes.
- **Automated (web):**
  - `apps/web/tests/roles.test.ts` checks that photographer navigation is only "Assigned
    events", then "Overview" and "Upload".
  - It also checks that roster, staff, billing and manage pages are refused *before* any
    API call (`decideAccess`).
- **Dashboard (once sign-in exists):**
  1. Sign in as a photographer assigned to one event. The tabs show **Assigned events**
     only.
  2. Open the event: the tabs are **Overview** and **Upload**. Upload shows the Phase 3
     placeholder.
  3. Typing `/roster` or `/pricing` onto the event URL shows "not found", and no roster or
     pricing request reaches the API.

## 3. An invalid CSV is reported without partial corruption
- **Automated:** `test_roster.py::test_invalid_csv_reported_without_partial_commit` uploads
  a file with row errors. The batch is `failed` with code-only errors, no registration is
  created, and staged personal fields are cleared.
- **Dashboard (once sign-in exists):**
  1. As an owner, open an event's **Roster** tab and validate a CSV with a bad email on
     row 3.
  2. The page shows "The file has errors. Nothing was imported", with row 3 and the code
     `email.invalid` (no cell value).
  3. The registrations table is unchanged.

## 4. A duplicate bib within an event is rejected
- **Automated:**
  - `test_roster.py::test_duplicate_bib_within_event_rejected` covers a bib already in the
    event, and a bib committed by another import between preview and commit (409, the
    whole batch fails, and only the first import's bib lands).
  - A bib repeated within one file is covered by
    `test_invalid_csv_reported_without_partial_commit`.
- **Dashboard (once sign-in exists):**
  1. Validate a CSV containing bib `0001` twice. Both rows report
     `bib_number.duplicate_in_file`.
  2. Validate a clean file that reuses an existing bib. The row reports
     `bib_number.exists_in_event`.

## 5. The public directory shows published events only
- **Automated (API):** `test_public.py` checks that published events of active
  organizations are listed, and that draft, archived and other-status-organization events
  are absent and return 404.
- **Automated (web):** `apps/web/tests/api.test.ts` checks:
  - The directory sends no Authorization header.
  - Its filters are validated before they reach the API.
- **Browser (works today against a running API):**
  1. Open `/`. Only published events appear, with the organizer name.
  2. Filter by name and dates.
  3. Opening `/events/<draft-event-id>` returns 404.

## 6. Cross-tenant API negative tests pass
- **Automated:**
  - `test_tenant_matrix.py::test_cross_tenant_requests_are_refused_without_side_effects`
    runs both directions (A attacks B, and B attacks A). It sends valid bodies to all 32
    tenant-scoped Phase 2 routes using the victim's real event, race, checkpoint, import
    batch and membership ids.
  - Every request is refused: 404 for event routes, 403 for organization and admin
    routes. A fingerprint of 14 writable tables is unchanged.
  - `test_matrix_covers_every_phase_2_route` fails if a new organizer or admin route is
    added without joining the matrix.
  - `test_member_less_staff_user_is_refused_everywhere` covers a verified user with no
    membership.
- **Dashboard:** the URL organization is only a selector. Opening another organization's
  URL shows "not found" before any API call (`roles.test.ts`).

## Platform admin (capability, not a listed acceptance item)
- **Automated:** `test_admin.py`.
- **Dashboard (once sign-in exists):** as a platform admin, open **Platform admin**:
  1. Create an organization (pending).
  2. **Approve** it, then **Suspend** and **Reactivate** it.
  3. Invite an owner by email.
  4. Save a draft fee contract, entering the event id.

  5. Read the saved contract for the exact organization/event pair. Confirm that all
     terms, status and accepted time match the stored contract. The read route and
     UI are implemented through migration 0009; review remains outstanding (see
     [phase-2-runtime.md](../api/phase-2-runtime.md#platform-admin-p2-007)).
