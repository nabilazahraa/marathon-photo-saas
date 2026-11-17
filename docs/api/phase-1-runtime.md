# Phase 1 runtime contract

Phase 0 was completed before this implementation. The v0.2 design remains an
unchanged record of reconciliation. v0.3 records delivery of the separately approved
P1-001 resolver and its organization-list success response. The full design includes
future phases; only the routes below run today. `/openapi.json` describes the running
service. Path parameters use snake_case in generated OpenAPI and camelCase in the
product contract; the actual URLs are identical.

| Route | Current behavior |
|---|---|
| `GET /health/live` | Process liveness |
| `GET /health/ready` | Database access, scoped role safety and resolver availability |
| `GET /v1/organizer/organizations` | Verified Cognito subject → active memberships, rechecked under RLS |
| `GET /v1/organizer/events?organizationId=<uuid>` | Selector checked against server-resolved memberships; only assigned events for non-owner/admin roles |
| `GET /v1/organizer/events/{eventId}` | Resolves through verified memberships; checks event assignment |
| `POST /v1/organizer/events/{eventId}/registrations/imports` | Real owner/admin authorization, then 503; Phase 2 |
| `GET /v1/organizer/events/{eventId}/orders` | Real billing authorization, then 503; Phase 5 |
| `POST /v1/organizer/events/{eventId}/upload-batches` | Real upload authorization, then 503; Phase 3 |
| `POST /v1/participant/auth/challenges` | Generic 202 acknowledgement only; sends no email and performs no participant lookup |
| `POST /v1/participant/auth/consume` | Test environment only; atomically consumes synthetic challenge, sets Secure/HttpOnly/SameSite=strict cookie. Other environments return 503 |
| `GET /v1/participant/me` | Validates HMAC, secret hash, expiry, revocation and active registration under RLS |
| `POST /v1/participant/auth/logout` | Requires matching configured Origin, revokes session and clears cookie |

Event lists use an opaque UUID cursor and return up to 100 rows with `nextCursor`.
An unknown cursor's UUID is an ordering boundary, never an authorization capability.
No endpoint accepts user IDs, tenant context or registration IDs as authentication.
Session responses add `registrationId` to the design's participant context. Face
features are unavailable and `hasFaceEnrollment` is false for these synthetic sessions.
No personal gallery, public directory, CRUD workspace, payment or media pipeline is
implemented in Phase 1.

Cognito verification accepts RS256 **access** tokens only, verifies issuer, expiry,
issued-at, client_id and token_use, then resolves the subject in app_users. Keys come
only from the configured issuer's JWKS endpoint. Synthetic verifiers are injectable
only with environment=test. Local startup without Cognito is supported for health
checks; staff routes return 503 until Cognito is configured. Existing app_users rows
must be provisioned by an authorized administrative path; a JWT does not auto-enroll staff.

The API logs request ID, method, status and duration only. Disable Uvicorn access logs
as shown in README so raw URLs and query strings are not recorded. Errors use
application/problem+json with generic, stable codes and generated request IDs.
