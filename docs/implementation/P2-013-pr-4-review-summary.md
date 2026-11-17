# P2-013: Cognito staff authentication — PR #4 review summary

Prepared locally for [Draft PR #4](https://github.com/nabilazahraa/marathon-photo-saas/pull/4).
Published and local base head: `b7577523f0dec3c050aa67a420504fde56d86828` on
`task/cognito-integration`. The verification updates described below remain
**uncommitted and unpushed**. The PR body/state, reviewer requests and branch refs
were not changed. No independent approval is recorded.

## Implementation

The existing Next.js auth interface now has a server-only Cognito code/PKCE adapter,
single-use state, nonce and RS256 access/ID validation. It exchanges codes and retains
access tokens server-side behind opaque httpOnly cookies. FastAPI independently
verifies access tokens and resolves exact subjects to active database identities;
live memberships/event assignments and explicit database admin grants control rights.
The local initial-admin bootstrap uses separate operator credentials and exact
independently verified subjects; email metadata never grants rights.

This follow-up adds tests and evidence only. No runtime authentication defect was
found in the reviewed callback, expiry, authorization or logout paths. No timeout,
database schema, AWS resource, environment file or unrelated feature changed.

## Automated verification

- **101 web tests passed**, no skips: signed successful callback consumption/replay,
  concurrent replay with delayed authorization, missing/empty/mismatched/duplicate
  state, ten-minute state boundary, token expiry during authorization, earliest token
  deadline, cookie serialization and server-side rejection of captured expired IDs.
- Controlled clocks verify cookie Max-Age/Expires, fractional-second rounding, the
  unchanged eight-hour cap and logout Max-Age=0 plus local store revocation. This is
  automated cookie/store coverage, not live timed browser acceptance.
- **140 Python tests and 72 contract subtests passed**, no skips, through the existing
  disposable harness on a separate PostgreSQL **17.12** cluster, including all six
  frozen SQL suites and migration checks. A signed token reaches real organizer/admin
  routes before expiry and gets 401 at/after expiry using a controlled PyJWT clock;
  a valid token with a revoked admin grant gets 403. Existing tests cover exact
  subject lookup, unknown/disabled users, same-email identities and tenant/event rights.
- TypeScript, production build, API Ruff formatting/lint, strict mypy and
  `git diff --check` passed. No dedicated web lint script exists in this project.
- Both private env files are ignored. The full database run used generated credentials
  and a fresh temporary loopback cluster that was stopped/removed. Existing development
  and legacy databases were not used or modified. No Docker dependency was introduced.
- Root `scripts/check_repo.py` still fails on pre-existing CRLF copies of frozen files.
  All ten committed SHA-256 hashes match and worktree differences are CRLF only;
  no frozen file changed. The normal CI LF checkout remains the required check.

## Owner-reported live verification — 17 November 2026

The owner reports successful Cognito administrator login and first password change,
code exchange (200), JWKS retrieval, FastAPI JWT/database authorization, Platform Admin
dashboard and organizer/admin endpoints (200). A second Cognito user without database
permissions received 401. Logout prevented continued dashboard access, a callback
without auth parameters was rejected, and restarting Next invalidated local sessions.
Fresh PowerShell startup, root `.env`, web `.env.local`, ignored private files and
local PostgreSQL 17 without Docker worked.

These are attributed owner-supplied live results, not this agent's independent live
test. **Live replay of a successful callback and timed session/state expiry are not
verified.** Automated passing cases must not be relabeled as live evidence.

## Security guarantees and limits

State is synchronously consumed before any awaited provider/authorization work, so
replay cannot mint a second session. Cookies do not determine authorization: server
expiry and API JWT expiry are separately enforced. Unknown/member-less identities,
email matches and Cognito groups grant no staff or platform-admin rights. Logout
revokes the local session; it does not globally revoke a copied JWT.

Sessions remain process-local, opt-in and restricted to development with loopback
services. Production/deployed authentication stays disabled. Before deployment:
implement and independently review protected shared sessions with atomic attempt
consumption, TTL cleanup and revocation; verify cross-instance/restart behavior and
HTTPS cookie/proxy logging configuration. Refresh/global provider revocation and
invitation provisioning/activation remain unimplemented. Broader tenant/event role
browser acceptance remains outstanding.

## Review recommendation and gates

Recommend independent security/product review of the integration and prepared
verification patch while retaining Draft status. Review the complete adapter/session
boundary, database authorization and operator bootstrap; this session cannot approve
its own implementation or satisfy independent QA gates.

The published head has a successful hosted `checks` workflow
([run 7](https://github.com/nabilazahraa/marathon-photo-saas/actions/runs/44124852408)).
It does **not** cover these local updates. An explicitly authorized commit/push and
fresh CI at the resulting exact head are needed to make these additions available
through PR #4. Do not merge or mark ready automatically. Merge/production readiness,
independent review and exact-head human approval remain separate gates.

The [acceptance checklist](cognito-staff-login.md#authentication-acceptance-checklist)
and [Phase 2 follow-up evidence](../exec-plans/phase-2-progress.md#p2-013-verification-and-pr-4-review-preparation)
contain the detailed results and remaining live cases.
