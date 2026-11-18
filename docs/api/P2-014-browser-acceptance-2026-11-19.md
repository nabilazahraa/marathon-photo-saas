# P2-014 authenticated browser acceptance - 19 November 2026

**Browser acceptance: PASS after correcting one browser-discovered redirect defect.**
All 16 scenarios in the final run passed against actual Next.js, FastAPI and isolated
PostgreSQL 17.12. This report is execution evidence, not independent approval of the
correction. P2-014 remains in progress for review/release gates.

The prior [independent full QA report](P2-014-independent-qa-2026-11-19.md) remains PASS
for its original snapshot. It is unchanged. Its browser-tooling limitation is superseded
by this report. Its result does not automatically cover the new redirect correction.

## Browser mechanism and isolation

- Playwright **1.65.1**, installed from the official npm registry in ignored disposable
  `.storage/p2-014-browser`, used its normal `chromium.launch` API with installed Chrome
  **157.0.8103.79** at `C:/Program Files/Google/Chrome/Application/chrome.exe`.
- Chrome ran headless with fresh temporary profiles/isolated browser contexts. It did
  not attach to existing user Chrome sessions. Browser actions used real locators,
  clicks, form submissions, keyboard input, navigation, reload and screenshots.
- Computer Use browser inventory still returned `The browser access host is unavailable`.
  That inventory was closed without attempting native input. The user explicitly
  authorized inspecting and using Playwright; no Computer Use restriction was bypassed.
- Ordinary sandbox attempts could not install an uncached package or launch Chrome.
  Scoped automatic approval allowed registry installation and the local test processes.
  No approval rejection remained. Project dependency manifests/lockfiles were unchanged.
- Fresh loopback cluster on **57614**, random `marathon_photo_test_browser_*` database,
  frozen v0.2 schema and migrations **0001-0009**. Only synthetic organizations, events,
  staff and contracts were seeded; no participant rows were needed. Separate random
  restricted app/identity/public LOGIN principals were provisioned through `scripts/db.py`.
  The application's normal credential/readiness verification ran successfully.
- Actual FastAPI ran on **57615** using `create_app()` with its original Cognito verifier.
  The actual production Next.js build ran on **57617**; browser origin **57616** was a
  streaming loopback gateway. Synthetic OIDC ran on **57618**. All binds were loopback.

The disposable synthetic issuer used an in-memory 2048-bit RSA key, RS256/JWKS,
single-use authorization codes, checked callback/client, S256 PKCE, nonce, state,
expiry and ID-token `at_hash`. Its identity selection screen offered only synthetic
staff. Browser users started at the actual `/login` form and used the real callback.
The issuer granted identity only; PostgreSQL granted all application rights.

Because web configuration pins a Cognito HTTPS issuer, external QA transport mapped
only the exact synthetic token/JWKS endpoints to the local issuer. Node's preload
forwarded real HTTP requests; Python's urllib URL/opener transport forwarded real JWKS
requests. Other non-loopback fetches were blocked in the corrected environment. The
gateway translated only the synthetic authorization redirect origin in redirect headers;
it forwarded application bodies and streamed responses. Browser routing continued local
requests and aborted external requests; it never fulfilled/mock-returned an API response.
No app auth adapter, token verifier, pending/session store, authorization service, query
result or business rule was replaced. TLS verification was not globally disabled.

## Authentication and authorization observed

Final issuer counters: **5 authorization requests, 5 successful single-use token
exchanges, 5 verified PKCE exchanges and 2 real JWKS fetches** (web/API consumers).
Identities were admin, organizer, photographer, billing and a fresh short-lived admin.
Each browser callback returned **303** to `/dashboard`, with `no-store`; ordinary
admin landing redirected to `/dashboard/admin`. The browser session cookie was opaque,
httpOnly and SameSite=Lax under the application's explicit local HTTP cookie policy.
No session or token value is retained in evidence.

An external ASGI observer recorded actual API paths/statuses, role labels and fixed
error envelopes without altering requests/responses. The final run recorded **98 x 200,
3 x 404, 1 x 503, 18 x 403 and 4 x 401**. Exact route/result/request-id correlation is in
[server evidence](P2-014-browser-evidence-2026-11-19/server-evidence.json).

Organizer, photographer and billing sign-ins succeeded using their active database
memberships. Their admin page returned **404** and displayed no contract. Actual web
authorization probes received **403**. Supplemental server-side HTTP probes, using
the same locally issued tokens, also received **403** from the exact fee-contract GET.
Those supplemental API probes are explicitly distinct from browser observations.

Revoking the admin's database grant caused the next protected browser navigation to
land at `/invitations`, with no contract and API admin denial **403**. Disabling the
identity produced API **401**, `/auth/expired`, and sign-in without contract data.
For expiry, the synthetic provider issued normally signed **12-second** tokens; after
**13.5 seconds**, full reload redirected to sign-in. A supplemental expired-token fee
GET returned **401**. No application clock/session deadline was altered.

## Actual pages and results

Exact navigation and browser HTTP records, with OAuth parameters redacted, are in
[browser results](P2-014-browser-evidence-2026-11-19/browser-results.json).
The primary origin was `http://127.0.0.1:57616`. Synthetic selectors were:

| Selector | UUID |
|---|---|
| Organization A | `10000000-0000-4000-8000-000000000001` |
| Organization B | `10000000-0000-4000-8000-000000000002` |
| Existing accepted contract event | `13000000-0000-4000-8000-000000000001` |
| Browser-created draft event | `13000000-0000-4000-8000-000000000002` |
| Existing event without a contract | `13000000-0000-4000-8000-000000000003` |
| Unknown event | `13000000-0000-4000-8000-000000000099` |

Visited `/login`, local synthetic `/oauth2/authorize`, `/auth/callback`, `/dashboard`,
`/dashboard/admin`, and `/dashboard/admin?organizationId=<organization>&eventId=<event>`
for accepted, saved draft, empty, unknown and mismatched selectors. Also visited malformed,
incomplete and duplicate-selector URLs, the role landing `/dashboard/o/<organization>`,
`/invitations` and `/auth/expired`. The latter's sign-in redirect used the loopback
upstream origin `http://localhost:57617/login?notice=session_ended`; this actual URL is
retained in evidence. No deployment proxy-origin behavior is inferred from this local test.

| Browser scenario | Final result and observation |
|---|---|
| Admin authenticates | PASS; normal login, synthetic provider, signed exchange, callback and live database authorization |
| Initial/empty lookup | PASS; explicit instructions, no protected contract table |
| Existing contract and keyboard navigation | PASS; Tab reached lookup organization selector with visible solid focus outline; Tab/type/Tab/Enter submitted the form and loaded actual data |
| Persisted fields and acceptance instant | PASS; all 11 displayed rows checked; fixed fee `9223372036854775807` remained exact; tier 1000, registered 432, included 75, overage `123456789`, PKR, Accepted; timestamp `2026-11-18T12:34:56.123456+05:00` matched PostgreSQL/UTC instant and all six fractional digits |
| Full-page refresh | PASS; existing accepted values retained |
| Save draft, navigate and refresh | PASS after fix; real browser server-action PUT 200, correct save-to-read redirect, subsequent navigation and full refresh retained draft values |
| Saved draft fields | PASS; tier 1500, registered 625, fixed `123456`, included 90, overage `250`, USD, Draft, Not recorded for NULL accepted_at; PostgreSQL rows and one `fee_contract.saved` audit confirmed |
| Empty/missing/mismatched | PASS; real GET 404 for empty event, unknown event and other-organization/event pair; fixed empty-state message, no details |
| Invalid/incomplete/duplicate selectors | PASS; fixed validation message, no contract rendered |
| Loading | PASS; operator held an ACCESS EXCLUSIVE lock on the disposable contract table; browser visibly rendered streamed `Loading saved fee contract...`; releasing lock loaded actual contract |
| 503 and retry | PASS; operator temporarily renamed only the disposable read function, causing actual API/DB failure mapped to safe 503; UI showed fixed retry message; original function name restored and View saved contract succeeded |
| Organizer/photographer/billing denial | PASS; each authenticated, page 404 with no terms, real authorization 403 |
| Revoked admin | PASS; database revoke prevented next protected read; invitations page, API 403 |
| Disabled admin | PASS; live API 401 ended access and returned sign-in |
| Expired session | PASS; natural signed-token/session expiry; refresh returned sign-in, supplemental API 401 |
| Mobile layout | PASS; real Chrome viewports 390x844 and 320x844; document width equaled viewport, all form bounds fit, tables used local horizontal scrolling; screenshots inspected |
| URL/error privacy | PASS in final run; no JWTs/credential/contract-value query fields, no browser Authorization header or outgoing token body, no external browser requests or page errors; all 26 observed API errors contained only status/title/code/requestId with no-store |

Fourteen final screenshots accompany the JSON evidence, including
[accepted terms](P2-014-browser-evidence-2026-11-19/02-accepted-contract.png),
[saved draft](P2-014-browser-evidence-2026-11-19/03-saved-draft.png),
[loading](P2-014-browser-evidence-2026-11-19/05-loading.png),
[503](P2-014-browser-evidence-2026-11-19/06-service-unavailable.png),
[320px mobile](P2-014-browser-evidence-2026-11-19/07-mobile-320.png),
[billing denial](P2-014-browser-evidence-2026-11-19/08-denied-billing.png) and
[expired sign-in](P2-014-browser-evidence-2026-11-19/11-expired-session.png).

## Failed cases and correction

The first meaningful application failure was **post-save viewing**. PostgreSQL persisted
the draft and PUT returned 200, but the shared `withFlash` helper appended a second `?`:

```text
/dashboard/admin?organizationId=<uuid>&eventId=<uuid>?notice=saved
```

The browser consequently received an invalid event selector instead of the saved terms.
[Before-fix browser evidence](P2-014-browser-evidence-2026-11-19/before-fix-browser-results.json)
and [API evidence](P2-014-browser-evidence-2026-11-19/before-fix-server-evidence.json)
retain that failure separately. The only application correction is in
`apps/web/src/lib/notices.ts`: append `&` when the path already has a query. The
regression in `apps/web/tests/fee-contract.test.ts` checks that the generated save
redirect preserves both usable selectors and the Saved notice. The corrected browser
redirect ends with `&notice=saved`, and actual database-backed viewing/navigation/refresh
passed. No API, migration, permission, authentication, fee or session code changed.

Test-harness failures were resolved separately:

- **Constraint deviation in initial setup:** the first Python transport covered `urlopen`
  but this installed PyJWT uses `OpenerDirector.open`. Its first synthetic login therefore
  attempted an outbound JWKS read at the fabricated AWS-format issuer URL; the API returned
  safe 401 and no session was established. The remote response was not retained, so no
  claim is made that the initial attempt was loopback-only. No real pool/client/account
  credentials were configured or AWS administration performed. Routing both urllib entry
  points fixed the QA environment; all final JWKS requests reached the local provider.
- Initial DOM assertions used `innerText` for CSS-uppercase table headers and did not
  match expected title-case labels. Reading header `textContent` corrected that harness
  assertion; no UI change was needed. Timestamp comparison checked the actual stored
  timezone-aware instant/microseconds rather than assuming a UTC display suffix.
- An initial privacy scanner matched the harmless value `notice=session_ended`. It now
  checks credential/contract query parameter names and JWT patterns, preserving the
  harmless fixed notice. A complete subsequent browser run passed.
- Disposable streaming gateway threads emitted local connection-aborted diagnostics when
  role contexts closed prefetched pages. They contained no tokens, cookies or SQL details;
  target navigation, screenshots and actual API responses remained verifiable.

There are **no failing requested browser cases in the final run**. The earlier application
failure is retained as a corrected defect, not erased or relabeled as a tooling failure.

## Unverified scope and remaining approvals

No requested browser case remains unverified in the final Chrome/local synthetic scope.
Live Cognito/AWS integration, physical mobile devices, other browser engines, deployed
shared sessions and hosted CI were not exercised. Browser status fixtures covered draft
and accepted; billed/closed remain covered by prior automated suites, without new browser
claims for those additional variants. No manual owner walkthrough is needed to establish
the tested local browser result.

The original independent full QA PASS applies to its recorded 26-file snapshot. Before
the correction, all 26 hashes matched. This run additionally changes `notices.ts` and adds
one regression to the existing fee-contract test. Web typecheck, **119 tests** (18 suites,
no skips/failures) and production build passed after that change. The full PostgreSQL/API
suite was not rerun: its source, SQL and permissions are unchanged; actual browser tests
exercise those unchanged paths on a newly migrated database. Repository/frozen-baseline,
YAML and whitespace checks are recorded with final cleanup evidence.

The new application fix still requires independent human review and QA confirmation.
No self-approval or replacement independent full-QA approval is claimed. Hosted CI,
exact-head approval, and any outstanding original review conditions remain release gates.
The base HEAD is `4a07b7a0ad23e28b0eb617b27290b6b6b99970a3`; the uncommitted tested runtime
is identified by [the browser snapshot](P2-014-browser-evidence-2026-11-19/runtime-snapshot.json).

## Cleanup

Each disposable run closed Playwright contexts/browser, stopped Next.js/FastAPI and the
gateway/provider, dropped only its generated test database and LOGIN roles, then stopped
its private PostgreSQL cluster. Final server evidence confirms **zero test databases and
zero generated browser LOGIN roles remaining**. A separate port-bind check and deletion
verification are retained in
[cleanup evidence](P2-014-browser-evidence-2026-11-19/cleanup-verification.json).
The ignored test cluster, helper scripts, transient keys, DSNs, npm package/cache and logs
were removed after resolving and verifying the workspace path boundary. No real user data,
development/production database, outbound message, payment, commit, push, PR change, merge
or deployment was used. The initial failed synthetic JWKS network attempt is disclosed
above rather than asserting that every preparation attempt was free of outbound traffic.

**Browser acceptance verdict: PASS.**
