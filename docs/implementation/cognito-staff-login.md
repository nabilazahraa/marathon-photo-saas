# Cognito staff login (P2-013)

Implemented on `task/cognito-integration`, 17 November 2026. This connects the existing
dashboard to the manually configured us-east-1 user pool. No AWS resources are created
or changed. The owner reported successful local Cognito sign-in, authorization and
logout on 17 November 2026; see the evidence below. Successful-callback replay and
timed browser expiry have deterministic automated coverage, but no verified live pass.
Independent security review remains outstanding. Phase 2 is not complete.

## In-page email and password sign-in (11 December 2026)

Owner request, 11 December 2026: staff type their email and password on `/login` itself,
in the existing page design, instead of being sent to Cognito managed login. Branch
`chore/staff-inline-sign-in`. Status: the request shape of the first call was checked against
the development pool with a made-up address (no real sign-in observed by this session yet);
exact-head approval is outstanding.

- The form posts to a Server Action. The server calls the user pool's public API on the
  fixed issuer host (`InitiateAuth` with `USER_AUTH`, `PREFERRED_CHALLENGE=PASSWORD` and the
  password in that same call, which the pool requires; `RespondToAuthChallenge` only for a
  new-password step), adding `SECRET_HASH` from the existing client secret.
  No AWS credentials and no new environment variables are used. The app client already
  allows `ALLOW_USER_AUTH`, so no Cognito change is needed.
- Returned access and ID tokens get the same RS256, issuer, client, expiry and equal-subject
  checks as the callback flow, then the same API authorization check, before any session
  exists. Sessions, cookies, lifetimes and the access-token-only storage are unchanged.
- Every refusal (wrong password, unknown user, disabled user, unexpected challenge, provider
  or API error) returns the same fixed message. The email is never echoed back.
- A staff member with a temporary password gets a "Choose a new password" step on the same
  page. The Cognito challenge session is held in the existing server-side pending store
  behind the existing pending cookie, is consumed before each provider call, and is re-held
  under its original ten-minute deadline when the new password is rejected: by the provider
  for policy reasons, or locally (no provider call) when it is empty or over 256 characters.
  Cognito's own challenge session is shorter (three minutes by default). When the attempt
  is gone or the provider no longer accepts it, the page says the step timed out; when the
  provider saved the password but the API check then refused or failed, it says the
  password was saved and to sign in with it. Neither uses the wrong-password message.
- Opening the new-password or code step without a held attempt shows "That step has ended.
  Start again." over the sign-in form. The page checks only that a pending cookie exists;
  the server refuses a submission whose held attempt is of another kind.
- MFA is off in this pool. Any other challenge is refused; turning MFA on needs a new step.
- "Forgot your password?" is also on `/login`. The server calls `ForgotPassword`, and Cognito
  emails the 6-digit code itself (the same email managed login sends). The page then asks
  for the code and a new password and calls `ConfirmForgotPassword`. The email is held in
  the server-side pending store for 30 minutes behind the pending cookie; a wrong code or a
  rejected password may be retried under that original deadline. The request step answers
  the same whether or not the account exists; only an unreachable provider is reported.
  A completed reset creates no session: the user signs in with the new password.
  Code guessing and repeated code requests are limited by Cognito's own per-user limits.
- The managed-login redirect flow described below can no longer be started: its Server
  Action is removed. Its adapter code and callback route remain, unreachable without a
  started attempt, pending a separate removal.
- Sign-out deletes the local session and attempt state and returns straight to `/login`
  with "You are signed out." It no longer passes through Cognito's logout endpoint, because
  sign-in no longer creates a managed-login session.
- The password crosses the web server once, in memory. Server Function argument logging
  stays disabled. Repeated wrong passwords are limited by Cognito's per-user lockout; the
  web server adds no limiter of its own.
- Tokens from this flow carry the `aws.cognito.signin.user.admin` scope instead of
  `openid email`. They stay server-side as before; the API does not check scope.

## Existing implementation and changes

The existing adapter interface, server actions, callback route, hashed opaque session
IDs, membership navigation and FastAPI authorization remain in place. Previously only
the synthetic test adapter existed. The new server-only adapter:

1. Redirects to the configured `/oauth2/authorize` with authorization code flow, S256
   PKCE, independent random state and OIDC nonce, requesting `openid email`.
2. Keeps the verifier, state and nonce in the existing ten-minute server-side attempt
   store. The browser receives only a random pending cookie. Attempts are consumed
   once, including on failure. State is compared in constant time; missing/duplicate
   fields, provider errors and changed callback URLs fail closed.
3. Exchanges the code at `/oauth2/token` using a five-second timeout, no redirects and
   no caching. Confidential clients use HTTP Basic authentication. No AWS access key
   or IAM SDK is needed. Public clients work only if the actual client has no secret.
4. Uses Node crypto to verify RS256 signatures against the fixed issuer's JWKS,
   including distinct access/ID signing keys. It checks issuer, expiry, issuance and
   not-before times, access token use/client ID, ID token use/audience/nonce, equal
   subjects, OpenID scope and `at_hash` when supplied. JWKS are cached five minutes;
   unknown-key refresh is throttled to ten seconds. Unknown keys fail closed during
   that cooldown; retry after it if Cognito rotates a key at exactly that time.
5. Calls the existing organizer membership and platform-admin APIs with the access
   token before creating a session. Unknown/disabled app users, identities without
   active memberships, a database admin grant or their own eligible invitation, and API
   failures get a fixed generic sign-in failure. P2-019 invited-only sessions are limited
   to `/invitations` and sign-out; dashboard guards require active access. Login does not
   create users, link emails, activate invitations or
   assign roles during login.
6. Stores only the access token server-side. ID and refresh tokens are discarded.
   Sessions end at the earliest of access expiry, ID expiry, `expires_in`, or eight
   hours. There is no silent refresh. Sign-out deletes local session/attempt state and
   redirects to Cognito `/logout` with the configured `/login` return URL.

FastAPI still verifies the access token independently, resolves `auth_subject` to an
active `app_users` row and rechecks live memberships, organizations and event
assignments under the existing transaction/RLS rules. Platform-admin functions still
check the active database grant. Neither token email nor Cognito groups confer rights.
The adapter and bootstrap tests use synthetic identities only.

Sources: AWS [authorization endpoint](https://docs.aws.amazon.com/cognito/latest/developerguide/authorization-endpoint.html),
[PKCE](https://docs.aws.amazon.com/cognito/latest/developerguide/using-pkce-in-authorization-code.html),
[token endpoint](https://docs.aws.amazon.com/cognito/latest/developerguide/token-endpoint.html),
[JWT validation](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-tokens-verifying-a-jwt.html),
and [logout](https://docs.aws.amazon.com/cognito/latest/developerguide/logout-endpoint.html).

## Local sessions and deployment boundary

`memory-local` requires explicit `MARATHON_ENVIRONMENT=development`, loopback web/API
origins and the configured session option. This works for `next dev` and for a local
`next build`/`next start`. `NODE_ENV=production` describes the Next build; it does not
make this local storage suitable for deployment. Deployed origins or a production
Marathon environment disable the adapter. Restarting Node loses every session and
pending attempt; multiple processes/replicas cannot share them.

A reviewed shared session implementation is required before deployment, with bounded
TTLs, atomic single-use attempts, immediate revocation, protected tokens at rest and
cross-instance behavior. No new session database schema is introduced here.

HTTP on loopback in explicit development uses `mp_session_local` and
`mp_signin_local` cookies: httpOnly, SameSite=Lax, Path=/, Secure=false. HTTPS and all
other configurations retain Secure `__Host-` cookies with no Domain. Always use
`http://localhost:3000` for the existing Cognito callback; mixing 127.0.0.1 and
localhost loses the pending cookie.

Next request and Server Function argument logging are disabled; callback/login
responses use no-store and no-referrer. Configure the Cognito domain **before build**:
the CSP permits that origin for Server Action redirects. Restart/rebuild after changes.
Any future proxy or hosted access logs must redact callback queries and cookies too.
Logout clears this application session and Cognito managed-login cookies; it is not
global revocation of a copied JWT. Existing API signature checks do not introspect
Cognito revocation. Database disable/revocation continues to take effect on requests.

## Exact local PowerShell configuration

Use the existing pool ID, app client ID, managed-login domain and secret from Cognito.
Do not send them to chat or put secrets in command arguments/history. Complete the
existing test user's temporary-password challenge in managed login when prompted.
No AWS resources or users need to be created by these commands.

In an API terminal:

```powershell
Set-Location E:\marathon\marathon_photo_app
$poolId = Read-Host 'Existing us-east-1 User Pool ID (us-east-1_...)'
$env:MARATHON_COGNITO_ISSUER = "https://cognito-idp.us-east-1.amazonaws.com/$poolId"
$env:MARATHON_COGNITO_CLIENT_ID = Read-Host 'Existing app client ID'
$env:MARATHON_ENVIRONMENT = 'development'
$env:MARATHON_ALLOWED_ORIGIN = 'http://localhost:3000'
# Existing root .env supplies the scoped API DSNs and locator key.
# If absent, follow README Local setup; never put migration credentials in API DSNs.
.\apps\api\.venv\Scripts\python.exe -m uvicorn marathon_api.main:create_app --factory --app-dir apps/api/src --reload --no-access-log
```

In a **separate web terminal**, enter the same pool and client values:

```powershell
Set-Location E:\marathon\marathon_photo_app\apps\web
$poolId = Read-Host 'Same existing us-east-1 User Pool ID'
$env:MARATHON_COGNITO_ISSUER = "https://cognito-idp.us-east-1.amazonaws.com/$poolId"
$env:MARATHON_COGNITO_CLIENT_ID = Read-Host 'Same existing app client ID'
$env:MARATHON_COGNITO_DOMAIN = Read-Host 'Full managed-login HTTPS origin (no path)'
$secret = Read-Host 'App client secret (empty only if client has no secret)' -AsSecureString
$env:MARATHON_COGNITO_CLIENT_SECRET = [System.Net.NetworkCredential]::new('', $secret).Password
Remove-Variable secret
$env:MARATHON_ENVIRONMENT = 'development'
$env:MARATHON_WEB_SESSION_STORE = 'memory-local'
$env:MARATHON_WEB_ORIGIN = 'http://localhost:3000'
$env:MARATHON_API_BASE_URL = 'http://127.0.0.1:8000'
npm run dev
```

These variables affect only their current terminal and child processes. Keep the web
secret out of the API terminal. For persistence, copy `apps/web/.env.example` to
`apps/web/.env.local` and enter values privately; the API instead reads the root `.env`.
Next does not load the root `.env` when launched in apps/web. Both files are ignored;
never use `NEXT_PUBLIC_` for secrets or tokens, and never commit private env files.

For a local production-build check, stop `next dev`, then run these commands in the
same configured web terminal:

```powershell
npm run typecheck
npm test
npm run build
npm run start
```

## Initial platform-admin identity (local operator only)

S12 already requires grants through migration/operator credentials. There is no
email allowlist, bootstrap HTTP endpoint, environment admin identity or runtime
privilege escalation. The new script follows that existing decision without DDL.

An authorized operator must independently verify the exact user pool, test staff user
and its **sub** attribute in the Cognito console. Do not use the email, Cognito username,
app client ID, user-pool ID or a self-decoded unverified JWT in place of the subject.
The bootstrap tool trusts that operator attestation; it makes no AWS lookup itself.

The local database must already have migrations 0001–0006. In a **third, operator-only
terminal**, set a separate privileged local DSN using a hidden prompt:

```powershell
Set-Location E:\marathon\marathon_photo_app
$env:MARATHON_ENVIRONMENT = 'development'
$dsn = Read-Host 'Local migration DSN for marathon_photo_dev (postgresql://...)' -AsSecureString
$env:MARATHON_MIGRATION_DSN = [System.Net.NetworkCredential]::new('', $dsn).Password
Remove-Variable dsn
try {
    .\apps\api\.venv\Scripts\python.exe scripts\bootstrap_platform_admin.py
} finally {
    Remove-Item Env:MARATHON_MIGRATION_DSN -ErrorAction SilentlyContinue
}
```

Enter the independently verified sub twice at the hidden prompts. If it is a new app
identity, enter its verified staff email as metadata. Existing users are resolved by
exact subject only, never by email; email metadata does not select or upgrade a user.
The tool refuses disabled identities, remote/non-development databases, and any
existing admin row (including revoked ones). It serializes first-grant attempts and
commits the grant and a privacy-safe audit together, rolling everything back on error.
It creates no tenant membership. API/web principals have no grant authority.

No bootstrap was executed on your development database in this implementation session.
Subsequent grants, revocations and nonlocal bootstrap require the existing reviewed
operator process. Do not work around this guard by deleting previous grants.

P2-019 implements invitation provisioning and explicit acceptance separately from login;
see [staff-onboarding.md](staff-onboarding.md). Provisioning stays disabled during this task.
Login deliberately does not activate invitations. For a tenant demo, use an existing
operator-provisioned active staff identity, active organization/membership and, for a
photographer, an active assignment. Do not load the synthetic test fixtures into dev.

## Complete login acceptance procedure

1. Start migrated PostgreSQL and FastAPI with the scoped LOGIN roles. Check
   `http://127.0.0.1:8000/health/ready` returns 200. Ensure the two services use exactly
   the same Cognito issuer and client ID. Prepare a subject-linked active app user and
   active tenant membership, or perform the initial local admin bootstrap above.
2. Open `http://localhost:3000/login` in a fresh/private browser. Click Continue to
   sign-in. Confirm managed login uses the existing client and exact callback URI.
3. Sign in as the manually created test user, completing a new password if required.
   The browser should return through `/auth/callback` and then `/dashboard`.
   Platform admin navigation appears only with a database grant; tenant navigation
   appears only for live active memberships. A new Cognito user alone must fail.
4. Inspect browser storage privately: only opaque local auth cookies, marked
   httpOnly/SameSite=Lax; no access, ID or refresh tokens in local/session storage,
   HTML or application cookies. An authorization code briefly traverses the callback
   URL as required by OAuth. Do not copy it, cookie values or network bodies to logs,
   screenshots, issues or chat.
5. Check the assigned photographer can open only assigned metadata/upload pages,
   cannot open roster/billing/admin paths, and cannot select another organization.
   Check a tenant owner cannot open platform administration. The API must refuse
   direct unauthorized calls as well; navigation alone is not the security control.
6. Sign out. Confirm managed login returns to `/login` and the previous application
   cookie no longer opens the dashboard. Start a new sign-in and cancel/deny it:
   the callback must return only a generic failure, with no new session.
7. In a fresh sign-in attempt, wait over ten minutes before completion: it must fail.
   A callback without its pending cookie, with altered state, or replayed after use
   must fail. Perform these without recording the actual callback URL or secrets.
8. Let the configured access-token lifetime elapse: protected navigation must return
   to login. Restarting the web process also invalidates local sessions. No refresh
   should occur. In the local test dataset, disabling a user/revoking an assignment
   or grant must be reflected by the API on the next protected request.

Record browser/DB evidence privately using result codes and synthetic labels only.
Automated tests do not prove Cognito domain/client configuration, first-password
behavior, browser cookie handling, outbound connectivity, CSP redirects or live JWKS.

## Live evidence supplied by the owner

The following local results were reported by the project owner for **17 November
2026** and recorded during the verification follow-up. They are live-test evidence
from the owner, not tests independently observed or repeated by this agent. No
credentials, authorization codes, token bodies, subject identifiers or private logs
are reproduced here.

| Live behavior | Owner-reported result |
|---|---|
| Cognito administrator login and first-time password change | Passed |
| OAuth authorization-code exchange | HTTP 200 |
| Cognito JWKS retrieval | Succeeded |
| FastAPI JWT validation and database-backed authorization | Succeeded |
| Platform Admin dashboard | Loaded |
| Organizer and administrator authorization endpoints | HTTP 200 |
| Second Cognito user without database permissions | Denied with HTTP 401 |
| Logout followed by continued dashboard access | Access prevented |
| Callback without authentication parameters | Rejected |
| Restarting Next.js with an existing local session | Session invalidated |
| FastAPI and Next.js startup from fresh PowerShell terminals | Succeeded |
| Root `.env` and `apps/web/.env.local` | Configuration worked; Git ignored both |
| Local PostgreSQL 17 without Docker | Worked |

Git ignore rules were also checked directly during the follow-up without reading or
changing either private file. The owner report does not establish a live pass for
successful-callback replay, timed pending-state/session expiry, every tenant/event
role, cross-browser cookie behavior or global token revocation. Do not mark those
items as live-tested based on an automated result or on rejecting a blank callback.

## Authentication acceptance checklist

P2-019 adds own-invitation admission and explicit acceptance outside the dashboard.
Its automated and built-app HTTP evidence is in [staff-onboarding.md](staff-onboarding.md).
No live P2-019 browser/Cognito provisioning result is claimed. The 17 November results
below remain attributed historical login evidence.

| Requirement | Evidence and current status |
|---|---|
| Live Cognito sign-in, exchange, JWKS, API authorization, admin dashboard | Passed locally, owner report dated 17 November 2026 |
| Unauthorized second Cognito user | Live HTTP 401 per owner; automated API and web refusal coverage |
| Successful callback consumes its state | Automated signed-adapter flow: exactly one session/exchange/authorization; no live replay pass claimed |
| Replay, including a concurrent replay | Automated: captured pending ID cannot create a second session, even while the first callback awaits authorization |
| Missing, empty, mismatched, duplicate or expired state | Automated: fail closed, consume the attempt, never create a session; expiry tested at 599999/600000/600001 ms |
| Cookie and server session expiry | Automated controlled clock: actual Next cookie serialization, conservative whole-second Max-Age, token deadline and eight-hour cap; replayed expired cookie ID rejected |
| Access/ID token and token-response lifetime | Automated signed-token flow: earliest deadline wins; expiry during API authorization creates no session |
| Expired access token at FastAPI | Real PostgreSQL + signed JWT, controlled PyJWT clock: organizer/admin routes return 200 before expiry, 401 at/after expiry |
| Admin authorization and revocation | Real PostgreSQL admin functions grant only an active database admin; revoked grant returns 403 with a valid token |
| Email matching alone | Real PostgreSQL same-email identity has no tenant/platform rights; web refuses identities without API permissions |
| Logout | Live continued dashboard access prevented per owner; automated store revocation and Max-Age=0 serialization; global JWT revocation not claimed |
| Restart and fresh-terminal configuration | Passed live per owner; both env files directly confirmed ignored |
| Production remains disabled | Automated configuration refusal for production/deployed origins; shared sessions still required |
| Independent review, eventual-head CI and human approval | Pending for this uncommitted follow-up; PR #4 remains Draft |

The existing ten-minute sign-in-attempt limit and eight-hour session cap are unchanged
and asserted explicitly in tests. Test-only clocks advance immediately; no security
timeout or production clock is adjusted. Cookie tests exercise the existing server
options with Next's serializer; they do not establish a real browser's timed behavior.
The native Node test runner resolves `next/headers` to its real `.js` entry point in
one isolated test file; no Next implementation, authentication adapter or SQL query
result is replaced in that cookie test.

## Automated verification and remaining evidence

See the current run results in [Phase 2 progress](../exec-plans/phase-2-progress.md)
and [P2-013](../../tasks/P2-013.yaml). Web tests use locally generated RSA key pairs,
the real adapter and synthetic HTTP responses. Those authorization-response tests
are web unit tests, not database integration tests. API tests use real PostgreSQL
through the existing disposable harness; they do not use SQLite or mocked SQL.

Run the full database suite only through the documented `scripts/db.py test` harness
with a local privileged bootstrap DSN. It creates/removes its own
`marathon_photo_test_*` database. Never point destructive tests at development.
Independent security/product review, focused/full QA as applicable, hosted CI and
human review of the exact committed head remain required. This session approves none
of those gates and does not commit, push or merge.

The verification follow-up passed **101 web tests**, TypeScript, the production build,
API Ruff formatting/lint, strict mypy, and the disposable PostgreSQL harness (**140
Python tests, 72 contract subtests, all six frozen SQL suites and migration checks**).
No runtime defect was found in the reviewed replay/expiry/authorization paths, so the
follow-up changes only tests and documentation. The synthetic provider fixture now
tracks each authorization nonce through the real `beginSignIn` flow instead of
replacing an attempt manually.

Root `scripts/check_repo.py` still fails on this checkout's pre-existing CRLF copies
of the frozen baseline. All ten committed baseline hashes match, worktree differences
are LF-to-CRLF only, and no frozen file was modified. The existing PR head
`b7577523f0dec3c050aa67a420504fde56d86828` has a successful hosted `checks` workflow
([run 7](https://github.com/nabilazahraa/marathon-photo-saas/actions/runs/44124852408));
that result does not cover these uncommitted follow-up changes. No independent PR
review is recorded. See the [prepared review summary](P2-013-pr-4-review-summary.md).

## Changed files

Original integration manifest at PR #4 head `b757752`:

- `.env.example`
- `README.md`
- `apps/api/src/marathon_api/identity.py`
- `apps/api/tests/test_cognito_login.py`
- `apps/web/.env.example`
- `apps/web/next.config.ts`
- `apps/web/package.json`
- `apps/web/src/app/auth/callback/route.ts`
- `apps/web/src/app/auth/expired/route.ts`
- `apps/web/src/app/login/page.tsx`
- `apps/web/src/lib/auth/adapter.ts`
- `apps/web/src/lib/auth/authorize.ts`
- `apps/web/src/lib/auth/cognito-config.ts`
- `apps/web/src/lib/auth/cognito.ts`
- `apps/web/src/lib/auth/cookies.ts`
- `apps/web/src/lib/auth/flow.ts`
- `apps/web/src/lib/auth/session-store.ts`
- `apps/web/src/lib/notices.ts`
- `apps/web/src/server/auth-actions.ts`
- `apps/web/src/server/session.ts`
- `apps/web/tests/auth.test.ts`
- `apps/web/tests/cognito.test.ts`
- `apps/web/tests/setup.mjs`
- `docs/api/phase-2-runtime.md`
- `docs/database/schema-decisions.md`
- `docs/exec-plans/phase-2-demo.md`
- `docs/exec-plans/phase-2-progress.md`
- `docs/implementation/cognito-staff-login.md`
- `scripts/bootstrap_platform_admin.py`
- `tasks/P2-013.yaml`

Follow-up verification changes (not yet committed/pushed):

- `apps/api/tests/test_cognito_login.py`
- `apps/web/tests/cognito.test.ts`
- `apps/web/tests/session-cookies.test.ts`
- `docs/implementation/cognito-staff-login.md`
- `docs/implementation/P2-013-pr-4-review-summary.md`
- `docs/exec-plans/phase-2-demo.md`
- `docs/exec-plans/phase-2-progress.md`
- `tasks/P2-013.yaml`
