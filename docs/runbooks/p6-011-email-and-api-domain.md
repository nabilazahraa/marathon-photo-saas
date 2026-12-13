# P6-011: login emails from the fotosho.co sender, the Fotosho display name and api.fotosho.co

Owner decisions (nabilazahraa, 12-13 December 2026): runners' sign-in codes come from an address on
`fotosho.co`, shown as "Fotosho"; the API is also reachable at `https://api.fotosho.co`. Staff
inboxes are on Zoho Mail (free plan); the sender is an alias of a staff inbox so replies land there.
As in `p4-006-ses.md`, the sender address itself is never written in source, records or evidence:
it is held in the `marathon-photo/dev/ses-settings` secret and the stacks' NoEcho `SenderAddress`
parameters.

Everything below was done by an administrator (profile `marathon-dev`, us-east-1) outside the
release templates, except the `_dmarc` and CAA rows, which P6-010 created and P6-011 kept. Do not
remove any of it; the stacks reference it by name.

## DNS (Route 53 zone fotosho.co)

| Name | Type | Purpose |
|---|---|---|
| `fotosho.co` | MX `10 mx.zoho.com`, `20 mx2.zoho.com`, `50 mx3.zoho.com` | Zoho inboxes (replace P6-010's null MX) |
| `fotosho.co` | TXT `v=spf1 include:zohomail.com ~all` and the Zoho verification TXT | One SPF string at the apex: merge any new sender into it |
| `zmail._domainkey` | TXT | Zoho DKIM |
| `_dmarc` | TXT `v=DMARC1; p=reject; adkim=s; aspf=s` | Zoho passes by DKIM and SPF; SES passes by DKIM only (`aspf=s` cannot align with the `bounce` MAIL FROM) |
| three `<token>._domainkey` | CNAME to `<token>.dkim.amazonses.com` | SES Easy DKIM (2048-bit, `d=fotosho.co`) |
| `bounce` | MX `10 feedback-smtp.us-east-1.amazonses.com`, TXT `v=spf1 include:amazonses.com -all` | SES custom MAIL FROM |
| `fotosho.co` | CAA, Amazon issuers only | Certificates |
| `api` | A alias to the API Gateway regional domain | api.fotosho.co |

## SES

- Domain identity `fotosho.co`: DKIM 2048, MAIL FROM `bounce.fotosho.co` (reject on MX failure),
  default configuration set `marathon-photo-dev-login`, feedback forwarding off. Created by
  hand: the SES stack's new-domain mode failed (its execution role lacks `ses:TagResource`) and
  rolled back, so `MarathonPhotoDevSes` stays `IdentityMode=existing-email`.
- Email identity for the sender address, verified through the Zoho alias. The API's policies name
  the sender's own identity ARN, so this identity must exist next to the domain one. It has no
  MAIL FROM of its own and inherits `bounce.fotosho.co` from the domain identity.
- The sender address is a NoEcho `SenderAddress` parameter in **three** stacks; change all three
  (UsePreviousTemplate, every other parameter UsePreviousValue), then force a new deployment of
  the API service so it reads the settings secret again:
  - `MarathonPhotoDevSecurityFoundation`: RuntimeBoundary (the permission boundary);
  - `MarathonPhotoDevApplication`: the DemoApi role policy;
  - `MarathonPhotoDevSes`: the `marathon-photo/dev/ses-settings` secret (and the unattached
    sending policy).
  Missing the RuntimeBoundary on 12 December stopped all codes for about seven minutes: the
  boundary's explicit deny of other senders wins over the role policy.
- Sandbox: only `SandboxRecipientAddress` (Application and SecurityFoundation) receives codes
  until production access is granted (requested 12 December 2026). After it is granted, SES
  stops checking recipients: any roster email can receive codes, and the OTP abuse controls
  are the only limit on sends. The recipient statement can stay.
- Display name: the API sends `Fotosho <address>` (`email_sender.SENDER_DISPLAY_NAME`). IAM checks
  `ses:FromAddress`, the address alone (the display name is the separate key
  `ses:FromDisplayName`, which no policy uses), so no policy change.

### After deploying the display name

Request a code to the sandbox recipient. Pass: the code arrives, the sender shows as "Fotosho",
and the message headers show `dkim=pass header.d=fotosho.co` and `dmarc=pass`. If no code arrives,
check the log group for "participant sign-in code delivery failed" and roll back by redeploying the
previous API image (deploy workflow, `source_sha` of the previous main commit, `allow_older`), which
needs the same `hosted-dev` approval (a `production_aws` decision) as any deployment.

Done 12 December 2026, 23:15 UTC (13 December, Pakistan time; run 49038391717, main 4e63476): the
owner received codes showing "Fotosho".

## api.fotosho.co

ACM certificate `api.fotosho.co` (DNS-validated), API Gateway regional custom domain
`api.fotosho.co` (TLS 1.2) mapped to the HTTP API `avz7w6ob2i`, stage `$default`, and the Route 53
alias. The execute-api address of the same stage keeps working. Register `https://api.fotosho.co`
with the payment provider when it is connected.

### P6-012: the website calls api.fotosho.co

The website's server reads `MARATHON_API_BASE_URL` from the Gen3 app's production environment
variables at run time (the pipeline uploads a prebuilt website; nothing is baked in). The API
never builds links from its own host, and the browser never calls the API: the website's cookies
are host-only on fotosho.co (no Domain attribute), so none reach api.fotosho.co. api.fotosho.co
is same-site with the website, so its own pages count as same-site for SameSite cookies; it serves
only the API, and Next.js server actions still refuse a post whose Origin host is not the
website's (no `serverActions.allowedOrigins` in next.config.ts). Keep it that way. (Strictly, it
also serves the development-only payment simulation pages, escaped and without scripts.) deploy.py
checks health through it (`API_URL`).

The live HostedWebSessions stack runs the frozen P6-001 candidate template
(`infra/operations/p6-001/phase4/HostedWebSessions.candidate.template.json`), not main's CDK: its
`ApiOrigin` and `HostedOrigin` patterns still accept only the execute-api and Gen3 addresses, and
it has parameters main's CDK lacks. Main's CDK accepts the new values, but that is not what runs.
So the switch sets the Gen3 variable directly, as P6-010 did for `MARATHON_WEB_ORIGIN`.

Switch, on a recorded `production_aws` decision; both addresses answer throughout, so there is no
gap:

1. Merge; the push run builds and waits at the `hosted-dev` approval gate.
2. `aws amplifygen3 var set MARATHON_API_BASE_URL https://api.fotosho.co --env production --app marathon-photo-dev-web`.
   Like `MARATHON_WEB_ORIGIN` (P6-010), this drifts the HostedWebSessions stack's Gen3App
   variables. Do not update that stack with its live template: its patterns refuse both values,
   and UsePreviousValue would quietly put both variables back to the execute-api and Gen3
   addresses. Any update needs a new reviewed template derived from the candidate, with both
   patterns widened, passing `ApiOrigin=https://api.fotosho.co` and
   `HostedOrigin=https://fotosho.co`.
3. Approve the run: its website deployment reads the new variable, and its health checks go
   through api.fotosho.co.
4. Check: a runner signs in with a code and opens a gallery; staff sign in; a test-mode purchase
   reaches the payment page.

Rollback: set the variable back to `https://avz7w6ob2i.execute-api.us-east-1.amazonaws.com` and
run a website deployment: a manual deploy run with `source_sha` set to the commit the live API
image was built from (deploy.py `plan` reports it as `liveApiSource`) and `allow_older` on, so no
newer API change ships, approved like any deployment. That run also rebuilds the website from
that commit, so website changes merged since then are rolled back too until the next run. If api.fotosho.co itself is down, every
run fails its health checks through `API_URL` and rolls back; moving `API_URL` back is then a
reviewed code change.
